from typing import Any, ClassVar, cast

from litestar import Controller, Request, Response, get, patch, post
from litestar.exceptions import ClientException
from litestar.status_codes import HTTP_200_OK, HTTP_400_BAD_REQUEST, HTTP_409_CONFLICT
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.db.seed import clear_demo_and_domain_data, seed_demo_data_if_empty
from brewkeller.db.session import DatabaseManager
from brewkeller.models import AppSettings, BackupRun
from brewkeller.schemas import (
    AppSettingsRead,
    AppSettingsUpdate,
    BackupConfigRead,
    BackupConfigUpdate,
    BackupRestoreResponse,
    BackupRunRead,
    BackupRunRequest,
    BackupTestRequest,
    BackupTestResponse,
    LocalBackupFileRead,
)
from brewkeller.schemas.backup import BackupTargetKind
from brewkeller.services.backup_service import (
    apply_backup_config_update,
    create_snapshot_bytes,
    execute_backup,
    get_or_create_backup_config,
    list_local_backup_files,
    read_local_backup_file,
    restore_snapshot_bytes,
    serialize_backup_config,
    serialize_backup_run,
    test_backup_target,
)
from brewkeller.services.backup_targets import BackupTargetError


async def get_or_create_app_settings(session: AsyncSession) -> AppSettings:
    row = (await session.execute(select(AppSettings).limit(1))).scalar_one_or_none()
    if row is None:
        row = AppSettings(crm_enabled=False, mcp_enabled=False, wizard_completed=False)
        session.add(row)
        await session.flush()
        await session.refresh(row)
    return row


class SystemController(Controller):
    path = "/api/system"
    tags: ClassVar[list[str]] = ["System"]

    @get("/settings")
    async def get_settings(self, session: AsyncSession) -> AppSettingsRead:
        row = await get_or_create_app_settings(session)
        return AppSettingsRead.model_validate(row)

    @patch("/settings")
    async def update_settings(
        self, session: AsyncSession, data: AppSettingsUpdate
    ) -> AppSettingsRead:
        row = await get_or_create_app_settings(session)
        updates = data.model_dump(exclude_unset=True)
        if "brew_number_start" in updates and updates["brew_number_start"] is not None:
            requested = int(updates.pop("brew_number_start"))
            if row.brew_number_start_locked:
                if requested != row.brew_number_start:
                    raise ClientException(
                        status_code=HTTP_409_CONFLICT,
                        detail="Die Start-Sudnummer wurde bereits einmalig festgelegt und kann nicht erneut geändert werden.",
                    )
            else:
                row.brew_number_start = requested
                row.brew_number_start_locked = True
        for k, v in updates.items():
            setattr(row, k, v)
        await session.flush()
        await session.refresh(row)
        return AppSettingsRead.model_validate(row)

    @post("/demo-data/load", status_code=HTTP_200_OK)
    async def load_demo_data(self, session: AsyncSession) -> dict[str, Any]:
        seeded = await seed_demo_data_if_empty(session)
        if not seeded:
            return {
                "seeded": False,
                "message": "Es sind bereits Rezepte oder Brauanlagen vorhanden. Bitte zuerst zurücksetzen, um Beispieldaten neu zu laden.",
            }
        return {
            "seeded": True,
            "message": "Beispieldaten (Brauanlagen, Lieferanten, Rohstoffe, Rezepte, Sude, Braukalender & Verkostung) wurden geladen.",
        }

    @post("/demo-data/reset", status_code=HTTP_200_OK)
    async def reset_demo_data(self, session: AsyncSession) -> dict[str, Any]:
        await clear_demo_and_domain_data(session)
        return {
            "reset": True,
            "message": "Alle Braudaten wurden gelöscht (Benutzerkonto, Einstellungen & Brauerei-Profil blieben erhalten).",
        }

    # --- In-App Backup & Restore (Local / WebDAV / S3-Compatible) ---

    @get("/backup/config")
    async def get_backup_config(self, session: AsyncSession) -> BackupConfigRead:
        cfg = await get_or_create_backup_config(session)
        return serialize_backup_config(cfg)

    @patch("/backup/config")
    async def update_backup_config(
        self,
        session: AsyncSession,
        data: BackupConfigUpdate,
    ) -> BackupConfigRead:
        cfg = await get_or_create_backup_config(session)
        apply_backup_config_update(cfg, data)
        await session.flush()
        await session.refresh(cfg)
        return serialize_backup_config(cfg)

    @post("/backup/test/{target:str}", status_code=HTTP_200_OK)
    async def test_backup(
        self,
        session: AsyncSession,
        target: str,
        data: BackupTestRequest | None = None,
    ) -> BackupTestResponse:
        if target not in ("local", "webdav", "s3"):
            raise ClientException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Ungültiges Backup-Ziel. Erlaubt: local, webdav, s3.",
            )
        return await test_backup_target(session, cast(BackupTargetKind, target), data)

    @post("/backup/run", status_code=HTTP_200_OK)
    async def run_backup_now(
        self,
        request: Request[Any, Any, Any],
        data: BackupRunRequest | None = None,
    ) -> BackupRunRead:
        manager: DatabaseManager = request.app.state.db_manager
        requested = data.targets if data else None
        return await execute_backup(manager, trigger="manual", requested_targets=requested)

    @get("/backup/history")
    async def get_backup_history(
        self,
        session: AsyncSession,
        limit: int = 20,
    ) -> list[BackupRunRead]:
        clamped = max(1, min(limit, 100))
        rows = (
            await session.execute(
                select(BackupRun).order_by(BackupRun.started_at.desc(), BackupRun.id.desc()).limit(clamped)
            )
        ).scalars().all()
        return [serialize_backup_run(r) for r in rows]

    @get("/backup/local-files")
    async def get_local_backup_files(
        self,
        session: AsyncSession,
    ) -> list[LocalBackupFileRead]:
        try:
            items = await list_local_backup_files(session)
        except BackupTargetError:
            return []
        return [LocalBackupFileRead.model_validate(item) for item in items]

    @get("/backup/download")
    async def download_snapshot_now(
        self,
        request: Request[Any, Any, Any],
        session: AsyncSession,
    ) -> Response[bytes]:
        manager: DatabaseManager = request.app.state.db_manager
        filename, payload, _ = await create_snapshot_bytes(
            session, dialect_name=manager.dialect_name
        )
        return Response(
            content=payload,
            media_type="application/gzip",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    @get("/backup/local-files/{filename:str}/download")
    async def download_local_backup(
        self,
        session: AsyncSession,
        filename: str,
    ) -> Response[bytes]:
        try:
            payload = await read_local_backup_file(session, filename)
        except BackupTargetError as exc:
            raise ClientException(status_code=HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        media_type = "application/gzip" if filename.endswith(".gz") else "application/json"
        return Response(
            content=payload,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    @post("/backup/local-files/{filename:str}/restore", status_code=HTTP_200_OK)
    async def restore_local_backup(
        self,
        request: Request[Any, Any, Any],
        session: AsyncSession,
        filename: str,
    ) -> BackupRestoreResponse:
        manager: DatabaseManager = request.app.state.db_manager
        try:
            payload = await read_local_backup_file(session, filename)
            return await restore_snapshot_bytes(manager, payload, source_label=filename)
        except (BackupTargetError, ValueError) as exc:
            raise ClientException(status_code=HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @post("/backup/restore", status_code=HTTP_200_OK)
    async def restore_uploaded_backup(
        self,
        request: Request[Any, Any, Any],
    ) -> BackupRestoreResponse:
        manager: DatabaseManager = request.app.state.db_manager
        raw_bytes = await request.body()
        label = request.headers.get("x-backup-filename", "upload.json.gz").strip() or "upload.json.gz"
        try:
            return await restore_snapshot_bytes(manager, raw_bytes, source_label=label)
        except ValueError as exc:
            raise ClientException(status_code=HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
