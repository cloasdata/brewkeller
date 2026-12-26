"""Tests for in-app backup & restore (Local, WebDAV, S3-compatible, Scheduler & RBAC)."""

from __future__ import annotations

import gzip
import json
import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from litestar.testing import AsyncTestClient

from brewkeller.db.session import DatabaseManager
from brewkeller.models.backup import BackupConfig
from brewkeller.security import decrypt_secret, encrypt_secret
from brewkeller.services import backup_targets
from brewkeller.services.backup_scheduler import BackupScheduler
from brewkeller.services.backup_service import (
    compute_next_scheduled_run,
    is_scheduled_backup_due,
)
from brewkeller.services.backup_targets import (
    LocalTargetConfig,
    S3TargetConfig,
    WebDavTargetConfig,
    local_upload_and_prune,
    s3_test,
    s3_upload_and_prune,
    webdav_test,
    webdav_upload_and_prune,
)


def test_secret_encryption_roundtrip_and_tamper_detection() -> None:
    enc = encrypt_secret("super-geheimes-passwort-123!", secret_key="unit-test-key")
    assert enc.startswith("enc1$")
    assert "super-geheimes" not in enc
    assert decrypt_secret(enc, secret_key="unit-test-key") == "super-geheimes-passwort-123!"
    # Wrong key or tampered MAC returns empty string
    assert decrypt_secret(enc, secret_key="wrong-key") == ""
    assert decrypt_secret(enc[:-2] + "AA", secret_key="unit-test-key") == ""
    assert encrypt_secret("") == ""
    assert decrypt_secret("") == ""


def test_local_retention_pruning(tmp_path: Path) -> None:
    cfg = LocalTargetConfig(path=str(tmp_path))
    for i in range(1, 5):
        name = f"brewkeller_backup_2026-12-0{i}_030000.json.gz"
        _, pruned = local_upload_and_prune(cfg, name, b"data", retention_count=2)
        if i <= 2:
            assert pruned == 0
        else:
            assert pruned == 1
    remaining = sorted(p.name for p in tmp_path.iterdir())
    assert remaining == [
        "brewkeller_backup_2026-12-03_030000.json.gz",
        "brewkeller_backup_2026-12-04_030000.json.gz",
    ]


def test_webdav_target_upload_test_and_prune(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[str, bytes] = {}
    auth_seen: list[str] = []

    def fake_http(
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        data: bytes | None = None,
        timeout: int = 30,
    ) -> tuple[int, bytes]:
        del timeout
        auth_seen.append((headers or {}).get("Authorization", ""))
        path = urllib.parse.urlparse(url).path
        if method == "PROPFIND":
            items = "".join(
                f"<d:response><d:href>{p}</d:href></d:response>" for p in sorted(store)
            )
            xml = f'<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">{items}</d:multistatus>'
            return 207, xml.encode("utf-8")
        if method == "MKCOL":
            return 201, b""
        if method == "PUT":
            store[path] = data or b""
            return 201, b""
        if method == "DELETE":
            store.pop(path, None)
            return 204, b""
        raise AssertionError(f"Unexpected method {method}")

    monkeypatch.setattr(backup_targets, "_http_request", fake_http)

    cfg = WebDavTargetConfig(
        url="https://cloud.example.com/dav",
        username="brewer",
        password="app-password",
        remote_path="BrewKeller",
    )
    msg = webdav_test(cfg)
    assert "207" in msg
    assert any(h.startswith("Basic ") for h in auth_seen)

    for i in range(1, 4):
        fname = f"brewkeller_backup_2026-12-0{i}_030000.json.gz"
        webdav_upload_and_prune(cfg, fname, b"payload", retention_count=2)

    assert sorted(store.keys()) == [
        "/dav/BrewKeller/brewkeller_backup_2026-12-02_030000.json.gz",
        "/dav/BrewKeller/brewkeller_backup_2026-12-03_030000.json.gz",
    ]


def test_s3_target_sigv4_upload_test_and_prune(monkeypatch: pytest.MonkeyPatch) -> None:
    objects: dict[str, bytes] = {}
    auth_headers: list[str] = []

    def fake_http(
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        data: bytes | None = None,
        timeout: int = 30,
    ) -> tuple[int, bytes]:
        del timeout
        auth_headers.append((headers or {}).get("Authorization", ""))
        path = urllib.parse.urlparse(url).path
        if method == "GET":
            contents = "".join(
                f"<Contents><Key>{k}</Key></Contents>" for k in sorted(objects)
            )
            xml = f'<?xml version="1.0"?><ListBucketResult>{contents}</ListBucketResult>'
            return 200, xml.encode("utf-8")
        if method == "PUT":
            key = path.lstrip("/").split("/", 1)[1]
            objects[key] = data or b""
            return 200, b""
        if method == "DELETE":
            key = path.lstrip("/").split("/", 1)[1]
            objects.pop(key, None)
            return 204, b""
        raise AssertionError(f"Unexpected method {method}")

    monkeypatch.setattr(backup_targets, "_http_request", fake_http)

    cfg = S3TargetConfig(
        endpoint_url="https://s3.example.com",
        bucket="my-bucket",
        region="eu-central-1",
        prefix="bk/",
        access_key_id="AKIAEXAMPLE",
        secret_access_key="SECRETEXAMPLE",
        path_style=True,
    )
    msg = s3_test(cfg)
    assert "my-bucket" in msg
    assert any(h.startswith("AWS4-HMAC-SHA256 Credential=AKIAEXAMPLE/") for h in auth_headers)

    for i in range(1, 4):
        fname = f"brewkeller_backup_2026-12-0{i}_030000.json.gz"
        loc, _ = s3_upload_and_prune(cfg, fname, b"s3-data", retention_count=2)
        assert loc == f"s3://my-bucket/bk/{fname}"

    assert sorted(objects.keys()) == [
        "bk/brewkeller_backup_2026-12-02_030000.json.gz",
        "bk/brewkeller_backup_2026-12-03_030000.json.gz",
    ]


def test_schedule_due_and_next_run_math() -> None:
    now = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
    cfg = BackupConfig(
        schedule_mode="daily",
        schedule_hour=3,
        schedule_minute=0,
        schedule_weekday=6,
        retention_count=7,
        local_enabled=True,
        local_path="./backups",
        webdav_enabled=False,
        s3_enabled=False,
        last_scheduled_run_at=datetime(2026, 12, 25, 3, 5, tzinfo=UTC),
    )
    assert is_scheduled_backup_due(cfg, now_local=now) is True
    next_run = compute_next_scheduled_run(cfg, now_local=now)
    assert next_run == datetime(2026, 12, 27, 3, 0, tzinfo=UTC)

    cfg.last_scheduled_run_at = datetime(2026, 12, 26, 3, 1, tzinfo=UTC)
    assert is_scheduled_backup_due(cfg, now_local=now) is False


@pytest.mark.asyncio
async def test_backup_api_roundtrip_and_restore(
    client: AsyncTestClient, tmp_path: Path
) -> None:
    backup_dir = tmp_path / "bk_local"

    # 1. Read default config
    r_cfg = await client.get("/api/system/backup/config")
    assert r_cfg.status_code == 200
    assert r_cfg.json()["local_enabled"] is True

    # 2. Update config with local path & encrypted secrets
    r_upd = await client.patch(
        "/api/system/backup/config",
        json={
            "schedule_mode": "daily",
            "schedule_hour": 4,
            "schedule_minute": 30,
            "retention_count": 5,
            "local_enabled": True,
            "local_path": str(backup_dir),
            "webdav_enabled": False,
            "webdav_password": "secret-dav-password",
            "s3_enabled": False,
            "s3_secret_access_key": "secret-s3-key",
        },
    )
    assert r_upd.status_code == 200
    upd = r_upd.json()
    assert upd["webdav_password_set"] is True
    assert upd["s3_secret_access_key_set"] is True
    assert "secret-dav-password" not in r_upd.text
    assert "secret-s3-key" not in r_upd.text
    assert upd["next_scheduled_run_at"] is not None

    # 3. Test local target
    r_test = await client.post(
        "/api/system/backup/test/local",
        json={"local_path": str(backup_dir)},
    )
    assert r_test.status_code == 200
    assert r_test.json()["ok"] is True

    # 4. Run manual backup
    r_run = await client.post("/api/system/backup/run", json={})
    assert r_run.status_code == 200
    run_data = r_run.json()
    assert run_data["status"] == "success"
    assert run_data["size_bytes"] > 100
    assert run_data["targets"][0]["target"] == "local"
    assert run_data["targets"][0]["status"] == "success"
    filename = run_data["filename"]

    # 5. Verify local file listing & download snapshot excludes credentials
    r_files = await client.get("/api/system/backup/local-files")
    assert r_files.status_code == 200
    assert any(f["filename"] == filename for f in r_files.json())

    r_dl = await client.get("/api/system/backup/download")
    assert r_dl.status_code == 200
    snap = json.loads(gzip.decompress(r_dl.content).decode("utf-8"))
    assert snap["format"] == "brewkeller-backup"
    assert "recipes" in snap["tables"]
    assert "backup_config" not in snap["tables"]
    assert "backup_runs" not in snap["tables"]

    # 6. Reset all domain data, then restore from local backup
    before_recipes = (await client.get("/api/recipes")).json()
    assert len(before_recipes) > 0

    r_reset = await client.post("/api/system/demo-data/reset")
    assert r_reset.status_code == 200
    assert (await client.get("/api/recipes")).json() == []

    r_restore = await client.post(f"/api/system/backup/local-files/{filename}/restore")
    assert r_restore.status_code == 200
    assert r_restore.json()["ok"] is True
    assert r_restore.json()["rows_restored"] > 0

    after_recipes = (await client.get("/api/recipes")).json()
    assert len(after_recipes) == len(before_recipes)

    # Backup config credentials were preserved across restore
    r_cfg_after = await client.get("/api/system/backup/config")
    assert r_cfg_after.json()["webdav_password_set"] is True
    assert r_cfg_after.json()["s3_secret_access_key_set"] is True

    # 7. Restore via raw file upload endpoint
    r_upload_restore = await client.post(
        "/api/system/backup/restore",
        content=r_dl.content,
        headers={"Content-Type": "application/octet-stream", "X-Backup-Filename": "upload.json.gz"},
    )
    assert r_upload_restore.status_code == 200
    assert r_upload_restore.json()["ok"] is True

    # History contains backup & restore entries
    r_hist = await client.get("/api/system/backup/history")
    assert r_hist.status_code == 200
    triggers = [h["trigger"] for h in r_hist.json()]
    assert "manual" in triggers
    assert "restore" in triggers


@pytest.mark.asyncio
async def test_scheduler_tick_executes_due_backup(tmp_path: Path) -> None:
    db_file = tmp_path / "sched.sqlite3"
    backup_dir = tmp_path / "sched_backups"
    dm = DatabaseManager(database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}")
    await dm.create_tables()
    try:
        async with dm.session_factory() as session:
            now_local = datetime.now().astimezone()
            cfg = BackupConfig(
                schedule_mode="daily",
                schedule_hour=now_local.hour,
                schedule_minute=now_local.minute,
                schedule_weekday=6,
                retention_count=5,
                local_enabled=True,
                local_path=str(backup_dir),
                last_scheduled_run_at=datetime.now(tz=UTC) - timedelta(days=2),
            )
            session.add(cfg)
            await session.commit()

        scheduler = BackupScheduler(dm, poll_interval_sec=60.0)
        executed = await scheduler.tick()
        assert executed is True
        # Second immediate tick should NOT run again
        executed_again = await scheduler.tick()
        assert executed_again is False
        assert len(list(backup_dir.glob("brewkeller_backup_*.json.gz"))) == 1
    finally:
        await dm.dispose()


@pytest.mark.asyncio
async def test_backup_endpoints_blocked_for_braugeselle(auth_client: AsyncTestClient) -> None:
    # Setup initial master user
    r_setup = await auth_client.post(
        "/api/auth/setup",
        json={"username": "master", "display_name": "Master", "password": "password123"},
    )
    assert r_setup.status_code in (200, 201)
    master_token = r_setup.json()["access_token"]
    master_headers = {"Authorization": f"Bearer {master_token}"}

    # Create braugeselle user
    r_create = await auth_client.post(
        "/api/auth/users",
        json={
            "username": "geselle",
            "display_name": "Geselle",
            "password": "password123",
            "role": "braugeselle",
        },
        headers=master_headers,
    )
    assert r_create.status_code in (200, 201)

    r_login = await auth_client.post(
        "/api/auth/login",
        json={"username": "geselle", "password": "password123"},
    )
    assert r_login.status_code == 200
    geselle_headers = {"Authorization": f"Bearer {r_login.json()['access_token']}"}

    # Braugeselle must be denied all backup endpoints
    for method, path in [
        ("GET", "/api/system/backup/config"),
        ("POST", "/api/system/backup/run"),
        ("GET", "/api/system/backup/download"),
        ("POST", "/api/system/backup/restore"),
    ]:
        resp = await auth_client.request(method, path, headers=geselle_headers)
        assert resp.status_code == 403, f"Expected 403 for {method} {path}, got {resp.status_code}"
