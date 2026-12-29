"""Database-agnostic full snapshot backup, restore, and target orchestration."""

from __future__ import annotations

import asyncio
import base64
import gzip
import io
import json
import urllib.parse
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, DateTime, Integer, delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.config import settings
from brewkeller.db.base import Base
from brewkeller.db.session import DatabaseManager
from brewkeller.models.backup import BackupConfig, BackupRun
from brewkeller.schemas.backup import (
    BackupConfigRead,
    BackupConfigUpdate,
    BackupRestoreResponse,
    BackupRunRead,
    BackupTargetKind,
    BackupTargetResult,
    BackupTestRequest,
    BackupTestResponse,
)
from brewkeller.security import decrypt_secret, encrypt_secret
from brewkeller.services.backup_targets import (
    BackupTargetError,
    LocalTargetConfig,
    S3TargetConfig,
    WebDavTargetConfig,
    local_list_files,
    local_read_file,
    local_test,
    local_upload_and_prune,
    s3_test,
    s3_upload_and_prune,
    webdav_test,
    webdav_upload_and_prune,
)

BACKUP_FORMAT_ID = "brewkeller-backup"
BACKUP_FORMAT_VERSION = 1
EXCLUDED_BACKUP_TABLES = frozenset({"backup_config", "backup_runs"})
MAX_BACKUP_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB compressed upload cap
MAX_BACKUP_DECOMPRESSED_BYTES = 100 * 1024 * 1024  # 100 MB decompressed JSON cap (gzip-bomb guard)

_backup_run_lock = asyncio.Lock()


def _same_origin(url_a: str, url_b: str) -> bool:
    """Return True if two HTTP(S) URLs share identical scheme, hostname, and effective port."""
    pa = urllib.parse.urlsplit((url_a or "").strip())
    pb = urllib.parse.urlsplit((url_b or "").strip())
    if not pa.scheme or not pa.hostname or not pb.scheme or not pb.hostname:
        return False
    sa = pa.scheme.lower()
    sb = pb.scheme.lower()
    if sa != sb:
        return False
    default_port = 443 if sa == "https" else 80
    return (pa.hostname.lower(), pa.port or default_port) == (
        pb.hostname.lower(),
        pb.port or default_port,
    )


def _decompress_bounded(raw_bytes: bytes) -> bytes:
    """Safely read raw or gzipped backup bytes with strict size caps against gzip bombs."""
    if len(raw_bytes) > MAX_BACKUP_UPLOAD_BYTES:
        raise ValueError(
            f"Backup file is too large (maximum {MAX_BACKUP_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if raw_bytes[:2] != b"\x1f\x8b":
        if len(raw_bytes) > MAX_BACKUP_DECOMPRESSED_BYTES:
            raise ValueError("Backup file exceeds maximum allowed size.")
        return raw_bytes

    chunks: list[bytes] = []
    total = 0
    with gzip.GzipFile(fileobj=io.BytesIO(raw_bytes)) as gz:
        while True:
            chunk = gz.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_BACKUP_DECOMPRESSED_BYTES:
                raise ValueError(
                    "Decompressed backup file exceeds maximum allowed size "
                    f"({MAX_BACKUP_DECOMPRESSED_BYTES // (1024 * 1024)} MB)."
                )
            chunks.append(chunk)
    return b"".join(chunks)


# ---------------------------------------------------------------------------
# Config helpers & scheduling math
# ---------------------------------------------------------------------------


async def get_or_create_backup_config(session: AsyncSession) -> BackupConfig:
    row = (await session.execute(select(BackupConfig).limit(1))).scalar_one_or_none()
    if row is None:
        row = BackupConfig(
            schedule_mode="disabled",
            schedule_hour=3,
            schedule_minute=0,
            schedule_weekday=6,
            retention_count=14,
            local_enabled=True,
            local_path=(settings.backup_base_dir or "").strip() or "./backups",
            webdav_enabled=False,
            s3_enabled=False,
            s3_region="auto",
            s3_prefix="brewkeller-backups/",
            s3_path_style=True,
        )
        session.add(row)
        await session.flush()
        await session.refresh(row)
    return row


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def compute_next_scheduled_run(
    cfg: BackupConfig,
    now_local: datetime | None = None,
) -> datetime | None:
    if cfg.schedule_mode == "disabled":
        return None
    now = now_local or datetime.now().astimezone()

    if cfg.schedule_mode == "daily":
        candidate = now.replace(
            hour=cfg.schedule_hour,
            minute=cfg.schedule_minute,
            second=0,
            microsecond=0,
        )
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate.astimezone(UTC)

    if cfg.schedule_mode == "weekly":
        days_ahead = (cfg.schedule_weekday - now.weekday()) % 7
        candidate = (now + timedelta(days=days_ahead)).replace(
            hour=cfg.schedule_hour,
            minute=cfg.schedule_minute,
            second=0,
            microsecond=0,
        )
        if candidate <= now:
            candidate += timedelta(days=7)
        return candidate.astimezone(UTC)

    return None


def is_scheduled_backup_due(
    cfg: BackupConfig,
    now_local: datetime | None = None,
) -> bool:
    if cfg.schedule_mode == "disabled":
        return False
    if not (cfg.local_enabled or cfg.webdav_enabled or cfg.s3_enabled):
        return False

    now = now_local or datetime.now().astimezone()
    if cfg.schedule_mode == "daily":
        slot = now.replace(
            hour=cfg.schedule_hour,
            minute=cfg.schedule_minute,
            second=0,
            microsecond=0,
        )
        if now < slot:
            slot -= timedelta(days=1)
    elif cfg.schedule_mode == "weekly":
        days_back = (now.weekday() - cfg.schedule_weekday) % 7
        slot = (now - timedelta(days=days_back)).replace(
            hour=cfg.schedule_hour,
            minute=cfg.schedule_minute,
            second=0,
            microsecond=0,
        )
        if now < slot:
            slot -= timedelta(days=7)
    else:
        return False

    slot_utc = slot.astimezone(UTC)
    watermark = _ensure_utc(cfg.last_scheduled_run_at) or _ensure_utc(cfg.updated_at)
    if watermark is None:
        return False
    return watermark < slot_utc


def serialize_backup_config(cfg: BackupConfig) -> BackupConfigRead:
    return BackupConfigRead(
        id=cfg.id,
        schedule_mode=cfg.schedule_mode,  # type: ignore[arg-type]
        schedule_hour=cfg.schedule_hour,
        schedule_minute=cfg.schedule_minute,
        schedule_weekday=cfg.schedule_weekday,
        retention_count=cfg.retention_count,
        last_scheduled_run_at=_ensure_utc(cfg.last_scheduled_run_at),
        next_scheduled_run_at=compute_next_scheduled_run(cfg),
        local_enabled=cfg.local_enabled,
        local_path=cfg.local_path,
        webdav_enabled=cfg.webdav_enabled,
        webdav_url=cfg.webdav_url,
        webdav_username=cfg.webdav_username,
        webdav_password_set=bool(cfg.webdav_password_enc),
        webdav_remote_path=cfg.webdav_remote_path,
        s3_enabled=cfg.s3_enabled,
        s3_endpoint_url=cfg.s3_endpoint_url,
        s3_bucket=cfg.s3_bucket,
        s3_region=cfg.s3_region,
        s3_prefix=cfg.s3_prefix,
        s3_access_key_id=cfg.s3_access_key_id,
        s3_secret_access_key_set=bool(cfg.s3_secret_access_key_enc),
        s3_path_style=cfg.s3_path_style,
    )


def apply_backup_config_update(cfg: BackupConfig, data: BackupConfigUpdate) -> None:
    updates = data.model_dump(exclude_unset=True)

    webdav_password = updates.pop("webdav_password", None)
    clear_webdav_password = updates.pop("clear_webdav_password", False)
    s3_secret = updates.pop("s3_secret_access_key", None)
    clear_s3_secret = updates.pop("clear_s3_secret_access_key", False)

    for key, val in updates.items():
        if val is not None:
            setattr(cfg, key, val)

    if clear_webdav_password:
        cfg.webdav_password_enc = ""
    elif webdav_password:
        cfg.webdav_password_enc = encrypt_secret(webdav_password)

    if clear_s3_secret:
        cfg.s3_secret_access_key_enc = ""
    elif s3_secret:
        cfg.s3_secret_access_key_enc = encrypt_secret(s3_secret)

    # Touch updated_at explicitly so newly enabled schedules wait for their next slot
    cfg.updated_at = datetime.now(tz=UTC)


def serialize_backup_run(run: BackupRun) -> BackupRunRead:
    try:
        raw_targets = json.loads(run.targets_json or "[]")
        targets = [BackupTargetResult.model_validate(item) for item in raw_targets]
    except (ValueError, TypeError):
        targets = []
    return BackupRunRead(
        id=run.id,
        started_at=_ensure_utc(run.started_at) or datetime.now(tz=UTC),
        finished_at=_ensure_utc(run.finished_at),
        trigger=run.trigger,
        status=run.status,
        filename=run.filename,
        size_bytes=run.size_bytes,
        targets=targets,
        error_message=run.error_message,
    )


# ---------------------------------------------------------------------------
# Portable Snapshot & Restore Engine
# ---------------------------------------------------------------------------


def _encode_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return {"__b64__": base64.b64encode(bytes(value)).decode("ascii")}
    return value


def _decode_value(value: Any, col_type: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, dict) and "__b64__" in value:
        return base64.b64decode(value["__b64__"])
    if isinstance(col_type, DateTime) and isinstance(value, str):
        parsed = datetime.fromisoformat(value)
        expects_tz = bool(getattr(col_type, "timezone", False))
        if expects_tz and parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        if not expects_tz and parsed.tzinfo is not None:
            return parsed.astimezone(UTC).replace(tzinfo=None)
        return parsed
    if isinstance(col_type, Date) and not isinstance(col_type, DateTime) and isinstance(value, str):
        return date.fromisoformat(value[:10])
    return value


async def create_snapshot_bytes(
    session: AsyncSession,
    dialect_name: str = "sqlite",
) -> tuple[str, bytes, dict[str, int]]:
    """Serialize all domain/user/settings tables into a portable gzipped JSON snapshot."""
    now_utc = datetime.now(tz=UTC)
    tables_payload: dict[str, list[dict[str, Any]]] = {}
    row_counts: dict[str, int] = {}

    for table in Base.metadata.sorted_tables:
        if table.name in EXCLUDED_BACKUP_TABLES:
            continue
        result = await session.execute(select(table))
        rows: list[dict[str, Any]] = []
        for mapping in result.mappings():
            rows.append({col: _encode_value(val) for col, val in mapping.items()})
        tables_payload[table.name] = rows
        row_counts[table.name] = len(rows)

    envelope = {
        "format": BACKUP_FORMAT_ID,
        "format_version": BACKUP_FORMAT_VERSION,
        "app_version": settings.app_version,
        "created_at": now_utc.isoformat(),
        "source_dialect": dialect_name,
        "tables": tables_payload,
    }
    raw_json = json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    compressed = gzip.compress(raw_json, compresslevel=6)
    filename = f"brewkeller_backup_{now_utc.strftime('%Y-%m-%d_%H%M%S')}.json.gz"
    return filename, compressed, row_counts


async def restore_snapshot_bytes(
    manager: DatabaseManager,
    raw_bytes: bytes,
    source_label: str = "upload",
) -> BackupRestoreResponse:
    """Restore a `.json.gz` or `.json` BrewKeller snapshot atomically across any SQL dialect."""
    if not raw_bytes:
        raise ValueError("Uploaded backup file is empty.")

    try:
        decoded_bytes = _decompress_bounded(raw_bytes)
        payload = json.loads(decoded_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Backup file is unreadable (invalid JSON or GZIP archive).") from exc

    if (
        not isinstance(payload, dict)
        or payload.get("format") != BACKUP_FORMAT_ID
        or payload.get("format_version") != BACKUP_FORMAT_VERSION
        or not isinstance(payload.get("tables"), dict)
    ):
        raise ValueError("Invalid backup format. Expected BrewKeller Backup v1.")

    tables_data: dict[str, Any] = payload["tables"]
    if not any(isinstance(rows, list) and len(rows) > 0 for rows in tables_data.values()):
        raise ValueError("Backup contains no table data to restore.")

    # Prevent wiping existing accounts and re-opening anonymous first-run setup
    users_table = Base.metadata.tables.get("users")
    if users_table is not None:
        async with manager.engine.connect() as check_conn:
            existing_users = int(
                (await check_conn.execute(select(func.count()).select_from(users_table))).scalar_one()
                or 0
            )
        if existing_users > 0:
            raw_users = tables_data.get("users")
            has_master = isinstance(raw_users, list) and any(
                isinstance(u, dict)
                and str(u.get("username") or "").strip()
                and str(u.get("password_hash") or "").strip()
                and (str(u.get("role") or "").strip().lower() == "braumeister" or bool(u.get("is_admin")))
                for u in raw_users
            )
            if not has_master:
                raise ValueError(
                    "Backup cannot be restored because it does not contain a Master Brewer user "
                    "account. Existing accounts were preserved."
                )

    tables_restored = 0
    rows_restored = 0

    started_at = datetime.now(tz=UTC)

    async with manager.engine.begin() as conn:
        dialect = conn.dialect.name
        # 1. Clear existing domain/user/settings tables in reverse FK order
        for table in reversed(Base.metadata.sorted_tables):
            if table.name in EXCLUDED_BACKUP_TABLES:
                continue
            await conn.execute(delete(table))

        # 2. Insert restored rows in topological FK order
        for table in Base.metadata.sorted_tables:
            if table.name in EXCLUDED_BACKUP_TABLES:
                continue
            raw_rows = tables_data.get(table.name)
            if not isinstance(raw_rows, list) or not raw_rows:
                continue
            valid_cols = {c.name: c.type for c in table.columns}
            prepared_rows: list[dict[str, Any]] = []
            for raw_row in raw_rows:
                if not isinstance(raw_row, dict):
                    continue
                cleaned = {
                    col_name: _decode_value(val, valid_cols[col_name])
                    for col_name, val in raw_row.items()
                    if col_name in valid_cols
                }
                if cleaned:
                    prepared_rows.append(cleaned)
            if prepared_rows:
                await conn.execute(table.insert(), prepared_rows)
                tables_restored += 1
                rows_restored += len(prepared_rows)

        # 3. Reset PostgreSQL sequences so subsequent inserts get fresh IDs
        if dialect == "postgresql":
            for table in Base.metadata.sorted_tables:
                if table.name in EXCLUDED_BACKUP_TABLES:
                    continue
                for col in table.primary_key.columns:
                    if isinstance(col.type, Integer):
                        await conn.execute(
                            text(
                                f"SELECT setval(pg_get_serial_sequence('{table.name}', '{col.name}'), "  # noqa: S608 - trusted ORM metadata identifiers
                                f"COALESCE((SELECT MAX({col.name}) FROM {table.name}), 1), "
                                f"(SELECT COUNT(*) > 0 FROM {table.name}))"
                            )
                        )

    # Record restore event in backup_runs (outside restored tables)
    async with manager.session_factory() as session:
        run = BackupRun(
            started_at=started_at,
            finished_at=datetime.now(tz=UTC),
            trigger="restore",
            status="success",
            filename=source_label[:200],
            size_bytes=len(raw_bytes),
            targets_json="[]",
            error_message="",
        )
        session.add(run)
        await session.commit()

    return BackupRestoreResponse(
        ok=True,
        tables_restored=tables_restored,
        rows_restored=rows_restored,
        source_dialect=str(payload.get("source_dialect", "")),
        created_at=str(payload.get("created_at", "")),
        message=(
            f"Restore complete: {rows_restored} records restored in "
            f"{tables_restored} tables."
        ),
    )


# ---------------------------------------------------------------------------
# Target config builders, testing & execution
# ---------------------------------------------------------------------------


def _build_local_cfg(cfg: BackupConfig, override: BackupTestRequest | None = None) -> LocalTargetConfig:
    path = (override.local_path if override and override.local_path is not None else cfg.local_path)
    return LocalTargetConfig(path=path)


def _build_webdav_cfg(
    cfg: BackupConfig,
    override: BackupTestRequest | None = None,
) -> WebDavTargetConfig:
    url = override.webdav_url if override and override.webdav_url is not None else cfg.webdav_url
    username = (
        override.webdav_username
        if override and override.webdav_username is not None
        else cfg.webdav_username
    )
    url_changed = (
        override is not None
        and override.webdav_url is not None
        and not _same_origin(override.webdav_url, cfg.webdav_url)
    )
    if override and override.webdav_password:
        password = override.webdav_password
    elif url_changed:
        # Never forward stored WebDAV Basic-Auth credentials to a different host/origin!
        password = ""
    else:
        password = decrypt_secret(cfg.webdav_password_enc)
    remote_path = (
        override.webdav_remote_path
        if override and override.webdav_remote_path is not None
        else cfg.webdav_remote_path
    )
    return WebDavTargetConfig(
        url=url,
        username=username,
        password=password,
        remote_path=remote_path,
    )


def _build_s3_cfg(cfg: BackupConfig, override: BackupTestRequest | None = None) -> S3TargetConfig:
    endpoint = (
        override.s3_endpoint_url
        if override and override.s3_endpoint_url is not None
        else cfg.s3_endpoint_url
    )
    bucket = override.s3_bucket if override and override.s3_bucket is not None else cfg.s3_bucket
    region = override.s3_region if override and override.s3_region is not None else cfg.s3_region
    prefix = override.s3_prefix if override and override.s3_prefix is not None else cfg.s3_prefix
    access_key = (
        override.s3_access_key_id
        if override and override.s3_access_key_id is not None
        else cfg.s3_access_key_id
    )
    endpoint_changed = (
        override is not None
        and override.s3_endpoint_url is not None
        and not _same_origin(override.s3_endpoint_url, cfg.s3_endpoint_url)
    )
    if override and override.s3_secret_access_key:
        secret_key = override.s3_secret_access_key
    elif endpoint_changed:
        # Never sign requests to a different S3 endpoint using stored credentials
        secret_key = ""
    else:
        secret_key = decrypt_secret(cfg.s3_secret_access_key_enc)
    path_style = (
        override.s3_path_style
        if override and override.s3_path_style is not None
        else cfg.s3_path_style
    )
    return S3TargetConfig(
        endpoint_url=endpoint,
        bucket=bucket,
        region=region,
        prefix=prefix,
        access_key_id=access_key,
        secret_access_key=secret_key,
        path_style=path_style,
    )


async def test_backup_target(
    session: AsyncSession,
    target: BackupTargetKind,
    override: BackupTestRequest | None = None,
) -> BackupTestResponse:
    cfg = await get_or_create_backup_config(session)
    try:
        if target == "local":
            msg = await asyncio.to_thread(local_test, _build_local_cfg(cfg, override))
        elif target == "webdav":
            msg = await asyncio.to_thread(webdav_test, _build_webdav_cfg(cfg, override))
        elif target == "s3":
            msg = await asyncio.to_thread(s3_test, _build_s3_cfg(cfg, override))
        else:
            raise BackupTargetError(f"Unknown backup target: {target}.")
        return BackupTestResponse(target=target, ok=True, message=msg)
    except BackupTargetError as exc:
        return BackupTestResponse(target=target, ok=False, message=str(exc))


async def list_local_backup_files(session: AsyncSession) -> list[dict[str, Any]]:
    cfg = await get_or_create_backup_config(session)
    return await asyncio.to_thread(local_list_files, _build_local_cfg(cfg))


async def read_local_backup_file(session: AsyncSession, filename: str) -> bytes:
    cfg = await get_or_create_backup_config(session)
    return await asyncio.to_thread(local_read_file, _build_local_cfg(cfg), filename)


async def execute_backup(
    manager: DatabaseManager,
    *,
    trigger: str = "manual",
    requested_targets: list[BackupTargetKind] | None = None,
) -> BackupRunRead:
    """Create a database snapshot and distribute it to all enabled (or requested) targets."""
    async with _backup_run_lock:
        started_at = datetime.now(tz=UTC)
        async with manager.session_factory() as session:
            cfg = await get_or_create_backup_config(session)
            filename, payload, _ = await create_snapshot_bytes(
                session, dialect_name=manager.dialect_name
            )
            retention = max(1, cfg.retention_count)

            if requested_targets is not None:
                active_targets = list(dict.fromkeys(requested_targets))
            else:
                active_targets = []
                if cfg.local_enabled:
                    active_targets.append("local")
                if cfg.webdav_enabled:
                    active_targets.append("webdav")
                if cfg.s3_enabled:
                    active_targets.append("s3")

            local_cfg = _build_local_cfg(cfg)
            webdav_cfg = _build_webdav_cfg(cfg)
            s3_cfg = _build_s3_cfg(cfg)

        results: list[BackupTargetResult] = []
        errors: list[str] = []

        if not active_targets:
            errors.append("No backup target enabled.")
        else:
            for target in active_targets:
                try:
                    if target == "local":
                        loc, pruned = await asyncio.to_thread(
                            local_upload_and_prune, local_cfg, filename, payload, retention
                        )
                    elif target == "webdav":
                        loc, pruned = await asyncio.to_thread(
                            webdav_upload_and_prune, webdav_cfg, filename, payload, retention
                        )
                    elif target == "s3":
                        loc, pruned = await asyncio.to_thread(
                            s3_upload_and_prune, s3_cfg, filename, payload, retention
                        )
                    else:
                        raise BackupTargetError(f"Unknown target: {target}.")
                    results.append(
                        BackupTargetResult(
                            target=target,
                            status="success",
                            message="Backup saved.",
                            location=loc,
                            pruned=pruned,
                        )
                    )
                except BackupTargetError as exc:
                    err_text = str(exc)
                    errors.append(f"{target}: {err_text}")
                    results.append(
                        BackupTargetResult(
                            target=target,
                            status="failed",
                            message=err_text,
                        )
                    )

        succeeded = sum(1 for r in results if r.status == "success")
        failed = sum(1 for r in results if r.status == "failed")
        if succeeded > 0 and failed == 0:
            status = "success"
        elif succeeded > 0 and failed > 0:
            status = "partial"
        else:
            status = "failed"

        finished_at = datetime.now(tz=UTC)
        async with manager.session_factory() as session:
            if trigger == "scheduled":
                cfg = await get_or_create_backup_config(session)
                cfg.last_scheduled_run_at = finished_at
            run = BackupRun(
                started_at=started_at,
                finished_at=finished_at,
                trigger=trigger,
                status=status,
                filename=filename,
                size_bytes=len(payload),
                targets_json=json.dumps([r.model_dump() for r in results], ensure_ascii=False),
                error_message=" | ".join(errors),
            )
            session.add(run)
            await session.commit()
            await session.refresh(run)
            return serialize_backup_run(run)
