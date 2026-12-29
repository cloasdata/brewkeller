"""Security regression tests covering audit findings H1-H3, M1-M5, L1-L8 & backup hardening."""

from __future__ import annotations

import gzip
from pathlib import Path
from types import SimpleNamespace

import pytest
from litestar.testing import AsyncTestClient

from brewkeller.config import settings
from brewkeller.desktop_launcher import apply_portable_environment, resolve_portable_paths
from brewkeller.main import create_app
from brewkeller.security import create_access_token, login_limiter
from brewkeller.services import backup_service, backup_targets
from brewkeller.services.og_preview import resolve_public_origin
from brewkeller.services.rating_guard import rating_limiter, tasting_limiter

# ---------------------------------------------------------------------------
# H1: Secret key guard & auto-persisted random key
# ---------------------------------------------------------------------------


def test_h1_rejects_known_default_or_short_secret_when_auth_enabled() -> None:
    with pytest.raises(RuntimeError, match="BREWKELLER_SECRET_KEY is insecure"):
        create_app(
            database_url="sqlite+aiosqlite:///:memory:",
            auth_enabled=True,
            secret_key="brewkeller-dev-secret-change-in-production-please",
        )

    with pytest.raises(RuntimeError, match="BREWKELLER_SECRET_KEY is insecure"):
        create_app(
            database_url="sqlite+aiosqlite:///:memory:",
            auth_enabled=True,
            secret_key="too-short-secret",
        )


async def test_h1_auto_persists_random_secret_and_blocks_forged_default_jwt(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "prod.sqlite3"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    app1 = create_app(database_url=db_url, auth_enabled=True, secret_key="")
    async with AsyncTestClient(app=app1) as client1:
        r_setup = await client1.post(
            "/api/auth/setup",
            json={
                "username": "master",
                "password": "StrongMasterPassword1!",
                "display_name": "Master",
                "load_demo_data": False,
            },
        )
        assert r_setup.status_code == 201
        valid_token = r_setup.json()["access_token"]

        # Forged tokens signed with historical default secrets must be rejected
        for leaked_key in (
            "brewkeller-dev-secret-change-in-production-please",
            "change-me-in-production-to-a-long-random-secret",
        ):
            forged = create_access_token(1, "master", secret_key=leaked_key)
            r_forged = await client1.get(
                "/api/auth/users", headers={"Authorization": f"Bearer {forged}"}
            )
            assert r_forged.status_code == 401

    key_file = tmp_path / ".brewkeller_secret_key"
    assert key_file.is_file()
    persisted = key_file.read_text(encoding="utf-8").strip()
    assert len(persisted) == 64

    # Restarting app reuses the persisted secret so existing sessions stay valid
    app2 = create_app(database_url=db_url, auth_enabled=True, secret_key="")
    async with AsyncTestClient(app=app2) as client2:
        r_ok = await client2.get(
            "/api/auth/users", headers={"Authorization": f"Bearer {valid_token}"}
        )
        assert r_ok.status_code == 200


# ---------------------------------------------------------------------------
# H2: CSRF & DNS-rebinding guards in unauthenticated mode + launcher LAN guard
# ---------------------------------------------------------------------------


async def test_h2_blocks_csrf_and_dns_rebinding_when_auth_disabled(
    client: AsyncTestClient,
) -> None:
    before = (await client.get("/api/recipes/")).json()
    assert len(before) >= 1

    # 1. Cross-origin bodyless POST must be blocked (403)
    r_origin = await client.post(
        "/api/system/demo-data/reset",
        headers={"Origin": "https://evil.example"},
    )
    assert r_origin.status_code == 403

    # 2. Sec-Fetch-Site: cross-site must be blocked (403)
    r_sfs = await client.post(
        "/api/system/demo-data/reset",
        headers={"Sec-Fetch-Site": "cross-site"},
    )
    assert r_sfs.status_code == 403

    # 3. text/plain JSON smuggling must be rejected (415)
    r_plain = await client.post(
        "/api/recipes/import",
        content='{"name": "csrf-injected"}',
        headers={"Content-Type": "text/plain"},
    )
    assert r_plain.status_code == 415

    # Data must remain intact
    after = (await client.get("/api/recipes/")).json()
    assert len(after) == len(before)

    # 4. DNS rebinding via arbitrary external Host header must be blocked (403)
    r_rebind = await client.get(
        "/api/recipes/",
        headers={"Host": "attacker-rebind.example"},
    )
    assert r_rebind.status_code == 403

    # 5. Localhost and LAN IP literal Host headers remain allowed
    r_local = await client.get("/api/recipes/", headers={"Host": "127.0.0.1:8000"})
    assert r_local.status_code == 200
    r_lan = await client.get("/api/recipes/", headers={"Host": "192.168.178.42:8000"})
    assert r_lan.status_code == 200


def test_h2_desktop_launcher_enforces_auth_when_binding_lan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in (
        "BREWKELLER_DATABASE_URL",
        "BREWKELLER_STATIC_DIR",
        "BREWKELLER_AUTH_ENABLED",
        "BREWKELLER_ALLOW_UNAUTHENTICATED_LAN",
        "BREWKELLER_SECRET_KEY",
        "BREWKELLER_HOST",
    ):
        monkeypatch.delenv(key, raising=False)

    paths = resolve_portable_paths(tmp_path)
    cfg = apply_portable_environment(paths, host_override="0.0.0.0")
    assert cfg.host == "0.0.0.0"
    assert paths.env_file.is_file()
    import os

    assert os.environ["BREWKELLER_AUTH_ENABLED"] == "true"


# ---------------------------------------------------------------------------
# H3: Bottle challenge answers are not leaked in public profile / landing
# ---------------------------------------------------------------------------


async def test_h3_public_profile_hides_active_challenge_date(client: AsyncTestClient) -> None:
    rating_limiter.reset()
    brews = (await client.get("/api/brews/")).json()
    brew_id = brews[0]["id"]
    token = brews[0]["public_token"]

    # Case 1: best_before challenge hides best_before_date from public profile
    await client.patch(
        f"/api/brews/{brew_id}",
        json={
            "is_public_profile": True,
            "rating_verification_mode": "label_or_qr",
            "rating_challenge_type": "best_before",
            "best_before_date": "2027-09-20",
        },
    )
    pub_mhd = (await client.get(f"/api/public/brews/{token}")).json()
    assert pub_mhd["rating_challenge_type"] == "best_before"
    assert pub_mhd["best_before_date"] is None

    # Legitimate holder with bottle still verifies successfully
    r_ok = await client.post(
        f"/api/public/brews/{token}/verify",
        json={"challenge_answer": "20.09.2027"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["verified"] is True

    # Case 2: bottled_date challenge hides bottled_at on both profile and landing
    await client.patch(
        "/api/system/settings",
        json={"landing_show_brews": True},
    )
    await client.patch(
        f"/api/brews/{brew_id}",
        json={
            "status": "abgefuellt",
            "rating_challenge_type": "bottled_date",
            "bottled_at": "2026-06-15T12:00:00",
        },
    )
    pub_bot = (await client.get(f"/api/public/brews/{token}")).json()
    assert pub_bot["rating_challenge_type"] == "bottled_date"
    assert pub_bot["bottled_at"] is None

    landing = (await client.get("/api/public/landing")).json()
    matching = [b for b in landing["ready_brews"] if b["public_token"] == token]
    assert matching and matching[0]["bottled_at"] is None


# ---------------------------------------------------------------------------
# M1 & L3: Spoofed X-Forwarded-For does not bypass lockouts; tasting rate limit
# ---------------------------------------------------------------------------


async def test_m1_xff_rotation_cannot_bypass_rating_lockout(client: AsyncTestClient) -> None:
    rating_limiter.reset()
    brews = (await client.get("/api/brews/")).json()
    token = brews[0]["public_token"]

    statuses = []
    for i in range(6):
        r = await client.post(
            f"/api/public/brews/{token}/verify",
            json={"challenge_answer": f"WRONG-{i}"},
            headers={"X-Forwarded-For": f"203.0.113.{i + 1}"},
        )
        statuses.append(r.status_code)

    assert statuses[:4] == [403, 403, 403, 403]
    assert 429 in statuses[4:]


async def test_l3_public_tasting_submissions_rate_limited(client: AsyncTestClient) -> None:
    tasting_limiter.reset()
    ts_res = await client.post(
        "/api/tastings/",
        json={
            "title": "Rate Limit Tasting",
            "tasted_at": "2026-07-01",
            "is_blind": True,
            "allow_public_submissions": True,
        },
    )
    assert ts_res.status_code == 201
    token = ts_res.json()["public_token"]

    got_429 = False
    for i in range(20):
        r = await client.post(
            f"/api/public/tastings/{token}/entries",
            json={"sample_code": "A", "taster_name": f"Guest {i}", "overall_score": 8},
        )
        if r.status_code == 429:
            got_429 = True
            break
        assert r.status_code == 201
    assert got_429 is True


# ---------------------------------------------------------------------------
# M2, M3, M4: Login brute-force limit, token revocation, setup token
# ---------------------------------------------------------------------------


async def test_m2_login_rate_limiting_and_password_min_length(
    auth_client: AsyncTestClient,
) -> None:
    login_limiter.reset()
    # Password shorter than 10 characters rejected
    r_short = await auth_client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "short", "load_demo_data": False},
    )
    assert r_short.status_code == 400

    r_setup = await auth_client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "ValidPassword123!", "load_demo_data": False},
    )
    assert r_setup.status_code == 201

    statuses = []
    for _ in range(10):
        r = await auth_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "WrongPassword999!"},
        )
        statuses.append(r.status_code)

    assert 401 in statuses
    assert 429 in statuses
    login_limiter.reset()


async def test_m3_password_and_role_change_revoke_previous_tokens(
    auth_client: AsyncTestClient,
) -> None:
    login_limiter.reset()
    r_setup = await auth_client.post(
        "/api/auth/setup",
        json={"username": "master", "password": "MasterPassword123!", "load_demo_data": False},
    )
    assert r_setup.status_code == 201
    old_master_token = r_setup.json()["access_token"]

    # Create a Braugeselle account and sign in
    r_user = await auth_client.post(
        "/api/auth/users",
        json={"username": "geselle", "password": "GesellePassword123!", "role": "braugeselle"},
        headers={"Authorization": f"Bearer {old_master_token}"},
    )
    assert r_user.status_code == 201
    geselle_id = r_user.json()["id"]

    r_glogin = await auth_client.post(
        "/api/auth/login",
        json={"username": "geselle", "password": "GesellePassword123!"},
    )
    geselle_token = r_glogin.json()["access_token"]

    # Master changes own password -> old token revoked, returned new token works
    r_cpw = await auth_client.post(
        "/api/auth/change-password",
        json={
            "current_password": "MasterPassword123!",
            "new_password": "NewMasterPassword456!",
        },
        headers={"Authorization": f"Bearer {old_master_token}"},
    )
    assert r_cpw.status_code == 200
    new_master_token = r_cpw.json()["access_token"]

    r_old_check = await auth_client.get(
        "/api/auth/users", headers={"Authorization": f"Bearer {old_master_token}"}
    )
    assert r_old_check.status_code == 401

    r_new_check = await auth_client.get(
        "/api/auth/users", headers={"Authorization": f"Bearer {new_master_token}"}
    )
    assert r_new_check.status_code == 200

    # Admin resets geselle password -> geselle's prior token is revoked immediately
    r_reset = await auth_client.patch(
        f"/api/auth/users/{geselle_id}",
        json={"password": "ResetGesellePass789!"},
        headers={"Authorization": f"Bearer {new_master_token}"},
    )
    assert r_reset.status_code == 200

    r_geselle_old = await auth_client.get(
        "/api/recipes/", headers={"Authorization": f"Bearer {geselle_token}"}
    )
    assert r_geselle_old.status_code == 401


async def test_m4_setup_token_protects_first_run_setup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "setup_token", "super-secret-setup-token-99")
    app = create_app(
        database_url="sqlite+aiosqlite:///:memory:",
        seed_demo_data=False,
        auth_enabled=True,
    )
    async with AsyncTestClient(app=app) as c:
        st = (await c.get("/api/auth/status")).json()
        assert st["setup_token_required"] is True

        r_missing = await c.post(
            "/api/auth/setup",
            json={"username": "admin", "password": "AdminPassword123!", "load_demo_data": False},
        )
        assert r_missing.status_code == 403

        r_wrong = await c.post(
            "/api/auth/setup",
            json={
                "username": "admin",
                "password": "AdminPassword123!",
                "load_demo_data": False,
                "setup_token": "wrong-token",
            },
        )
        assert r_wrong.status_code == 403

        r_ok = await c.post(
            "/api/auth/setup",
            json={
                "username": "admin",
                "password": "AdminPassword123!",
                "load_demo_data": False,
                "setup_token": "super-secret-setup-token-99",
            },
        )
        assert r_ok.status_code == 201


# ---------------------------------------------------------------------------
# M5, L1, L2, L4 & locked recipe delete
# ---------------------------------------------------------------------------


async def test_m5_l1_l2_locked_delete_and_og_origin(
    auth_client: AsyncTestClient,
    client: AsyncTestClient,
) -> None:
    # M5: Security headers present
    r_health = await auth_client.get("/api/health")
    assert r_health.headers.get("x-content-type-options") == "nosniff"
    assert r_health.headers.get("x-frame-options") == "DENY"
    assert r_health.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in (r_health.headers.get("content-security-policy") or "")

    # L1: /schema/openapi.json requires auth when auth_enabled=True
    r_schema_anon = await auth_client.get("/schema/openapi.json")
    assert r_schema_anon.status_code == 401

    # L2: Oversized or SVG data URLs rejected on brew/brewery updates
    brews = (await client.get("/api/brews/")).json()
    brew_id = brews[0]["id"]
    huge_data_url = "data:image/png;base64," + ("A" * 2_100_000)
    r_huge = await client.patch(f"/api/brews/{brew_id}", json={"label_image_url": huge_data_url})
    assert r_huge.status_code == 400

    r_svg = await client.patch(
        f"/api/brews/{brew_id}",
        json={"label_image_url": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="},
    )
    assert r_svg.status_code == 400

    # Locked recipe cannot be deleted without unlocking first (423 Locked)
    recipes = (await client.get("/api/recipes/")).json()
    rid = recipes[0]["id"]
    await client.patch(f"/api/recipes/{rid}", json={"is_locked": True})
    r_del_locked = await client.delete(f"/api/recipes/{rid}")
    assert r_del_locked.status_code == 423
    await client.patch(f"/api/recipes/{rid}", json={"is_locked": False})

    # L4: Malicious X-Forwarded-Proto / X-Forwarded-Host sanitized
    fake_req = SimpleNamespace(
        headers={
            "x-forwarded-proto": "javascript",
            "x-forwarded-host": "evil.example/path@bad",
            "host": "brew.local:8000",
        },
        url=SimpleNamespace(scheme="http", netloc="brew.local:8000"),
    )
    origin = resolve_public_origin(fake_req)
    assert origin == "http://brew.local:8000"


# ---------------------------------------------------------------------------
# Backup hardening: credential leak fix, gzip bomb, path jail, SSRF metadata block
# ---------------------------------------------------------------------------


async def test_backup_test_does_not_leak_stored_webdav_password_to_foreign_url(
    client: AsyncTestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Store legitimate WebDAV credentials
    r_cfg = await client.patch(
        "/api/system/backup/config",
        json={
            "webdav_enabled": True,
            "webdav_url": "https://cloud.trusted.example/remote.php/dav/files/brewer",
            "webdav_username": "brewer",
            "webdav_password": "TopSecretWebDavPassword!",
        },
    )
    assert r_cfg.status_code == 200

    captured_headers: list[dict[str, str]] = []

    def fake_http(method: str, url: str, *, headers=None, data=None, timeout=30):
        captured_headers.append(dict(headers or {}))
        return 207, b"<multistatus/>"

    monkeypatch.setattr(backup_targets, "_http_request", fake_http)

    # Call test endpoint with a foreign URL and NO password override
    r_test = await client.post(
        "/api/system/backup/test/webdav",
        json={"webdav_url": "https://attacker.example/steal"},
    )
    assert r_test.status_code == 200
    assert len(captured_headers) == 1
    auth_hdr = captured_headers[0].get("Authorization", "")
    # Must NOT contain the stored password (Base64 of "brewer:TopSecretWebDavPassword!")
    assert "VG9wU2VjcmV0" not in auth_hdr
    import base64

    if auth_hdr.startswith("Basic "):
        decoded = base64.b64decode(auth_hdr[6:]).decode("utf-8")
        assert "TopSecretWebDavPassword!" not in decoded


async def test_backup_restore_rejects_gzip_bomb(
    client: AsyncTestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Lower decompressed cap for a fast unit test and send a compressed payload exceeding it
    monkeypatch.setattr(backup_service, "MAX_BACKUP_DECOMPRESSED_BYTES", 1024)
    bomb = gzip.compress(b"A" * 100_000)

    r_bomb = await client.post(
        "/api/system/backup/restore",
        content=bomb,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert r_bomb.status_code == 400
    assert "maximum allowed size" in r_bomb.text


def test_backup_local_base_dir_jail_and_ssrf_metadata_block(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    jail = tmp_path / "backups_root"
    jail.mkdir()
    monkeypatch.setattr(settings, "backup_base_dir", str(jail))

    # Subdirectory inside jail works
    msg = backup_targets.local_test(backup_targets.LocalTargetConfig(path="daily"))
    assert str(jail.resolve()) in msg

    # Escape attempt outside jail is blocked
    with pytest.raises(backup_targets.BackupTargetError, match="must stay inside"):
        backup_targets.local_test(backup_targets.LocalTargetConfig(path="../../etc"))

    with pytest.raises(backup_targets.BackupTargetError, match="must stay inside"):
        backup_targets.local_test(backup_targets.LocalTargetConfig(path=str(tmp_path)))

    # Cloud metadata endpoint is blocked against SSRF
    with pytest.raises(backup_targets.BackupTargetError):
        backup_targets._validate_remote_url("http://169.254.169.254/latest/meta-data/")

    with pytest.raises(backup_targets.BackupTargetError):
        backup_targets._validate_remote_url("http://metadata.google.internal/computeMetadata/v1/")


# ---------------------------------------------------------------------------
# Release v0.5.0 blockers: R1 (ReDoS), R2 (Restore wipe), R3 (Import), R4 (CSV)
# ---------------------------------------------------------------------------


def test_r1_product_lookup_resists_redos_on_1mb_digits() -> None:
    import json
    import time

    from brewkeller.services.product_lookup import parse_product_html

    huge_digits = "9" * 1_000_000
    payload = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Pilsner Malz",
            "description": f"Farbe {huge_digits} ohne Einheit",
        }
    )
    html = f'<html><head><script type="application/ld+json">{payload}</script></head><body></body></html>'

    t0 = time.monotonic()
    parsed = parse_product_html("https://shop.example.com/malz", html)
    elapsed = time.monotonic() - t0

    assert elapsed < 0.5, f"Product lookup parsing took too long ({elapsed:.2f}s)"
    assert parsed.name == "Pilsner Malz"


async def test_r2_backup_restore_rejects_empty_and_account_wiping_snapshots(
    auth_client: AsyncTestClient,
) -> None:
    import json

    r_setup = await auth_client.post(
        "/api/auth/setup",
        json={"username": "master", "password": "MasterPassword123!", "load_demo_data": False},
    )
    assert r_setup.status_code == 201
    hdr = {"Authorization": f"Bearer {r_setup.json()['access_token']}"}

    # 1. Empty tables snapshot must be rejected (400)
    empty_snap = json.dumps(
        {"format": "brewkeller-backup", "format_version": 1, "tables": {}}
    ).encode("utf-8")
    r_empty = await auth_client.post(
        "/api/system/backup/restore",
        content=empty_snap,
        headers={**hdr, "Content-Type": "application/octet-stream"},
    )
    assert r_empty.status_code == 400

    # 2. Snapshot without a Master Brewer user must be rejected without wiping accounts
    no_users_snap = json.dumps(
        {
            "format": "brewkeller-backup",
            "format_version": 1,
            "tables": {
                "users": [],
                "app_settings": [{"id": 1, "crm_enabled": False, "mcp_enabled": False, "wizard_completed": True}],
            },
        }
    ).encode("utf-8")
    r_no_users = await auth_client.post(
        "/api/system/backup/restore",
        content=no_users_snap,
        headers={**hdr, "Content-Type": "application/octet-stream"},
    )
    assert r_no_users.status_code == 400

    # Existing account and initialized state must remain intact (anonymous setup stays closed)
    status = (await auth_client.get("/api/auth/status")).json()
    assert status["initialized"] is True
    r_users = await auth_client.get("/api/auth/users", headers=hdr)
    assert r_users.status_code == 200
    assert len(r_users.json()) == 1


async def test_r3_recipe_import_blocks_nan_inf_overflow_and_svg_label(
    client: AsyncTestClient,
) -> None:
    # 1. NaN target volume rejected with 400 (not 500)
    r_nan = await client.post(
        "/api/recipes/import",
        json={"name": "Bad NaN Recipe", "target_volume_l": "NaN"},
    )
    assert r_nan.status_code == 400

    # 2. SVG data URL bypassed validation before; must be rejected with 400
    r_svg = await client.post(
        "/api/recipes/import",
        json={
            "name": "SVG Import Recipe",
            "label_image_url": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=",
        },
    )
    assert r_svg.status_code == 400

    # 3. BeerXML with 400-digit BOIL_TIME must not crash with 500
    huge_boil = "9" * 400
    beerxml = (
        "<RECIPES><RECIPE><NAME>Overflow BeerXML</NAME>"
        f"<BATCH_SIZE>20</BATCH_SIZE><BOIL_TIME>{huge_boil}</BOIL_TIME>"
        "</RECIPE></RECIPES>"
    )
    r_xml = await client.post(
        "/api/recipes/import-file",
        json={"content": beerxml, "format": "beerxml"},
    )
    assert r_xml.status_code == 201
    assert r_xml.json()["boil_time_min"] == 60

    # 4. Raw JSON Infinity constant rejected with 400 and generic error detail
    r_inf = await client.post(
        "/api/recipes/import-file",
        json={"content": '{"name": "Inf", "target_volume_l": Infinity}', "format": "brewkeller"},
    )
    assert r_inf.status_code == 400
    assert "Traceback" not in r_inf.text


def test_r4_csv_label_export_neutralizes_formula_injection() -> None:
    from datetime import UTC, datetime

    from brewkeller.schemas.procurement import (
        IngredientLabelDocumentRead,
        IngredientLabelItemRead,
    )
    from brewkeller.services.label_plugins import CsvMailMergeLabelPlugin

    doc = IngredientLabelDocumentRead(
        generated_at=datetime.now(tz=UTC),
        source_type="inventory",
        source_reference="test",
        items=[
            IngredientLabelItemRead(
                label_id="=1+1",
                ingredient_type="malt",
                ingredient_id=1,
                title='=HYPERLINK("http://evil.example","Click")',
                subtitle="+cmd|' /C calc'!A0",
                lot_number="-2+3",
                storage_location="@SUM(A1:A2)",
                supplier_name=" =EVIL()",
                supplier_sku="\t=TAB",
                quantity=25.0,
                unit="kg",
                qr_payload="brewkeller://malt/1",
            )
        ],
    )
    result = CsvMailMergeLabelPlugin().render(doc, lang="en", options={"delimiter": ","})
    text = result.content.decode("utf-8-sig")
    lines = text.splitlines()
    assert len(lines) == 2
    row = lines[1]
    assert "'=1+1" in row
    assert "'=HYPERLINK" in row
    assert "'+cmd|" in row
    assert "'-2+3" in row
    assert "'@SUM(A1:A2)" in row
    assert "' =EVIL()" in row
    assert "'\t=TAB" in row
