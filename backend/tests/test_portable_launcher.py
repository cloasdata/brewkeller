"""Unit tests for the BrewKeller Windows portable & system-tray launcher."""

from __future__ import annotations

import os
import socket
from pathlib import Path

from sqlalchemy.engine import make_url

from brewkeller.desktop_launcher import (
    _SafeLogStream,
    apply_portable_environment,
    build_sqlite_url,
    detect_ui_language,
    ensure_env_file,
    find_available_port,
    get_tray_strings,
    parse_env_file,
    resolve_portable_paths,
)


def test_ensure_env_file_creates_valid_defaults_and_preserves_existing(tmp_path: Path) -> None:
    env_file = tmp_path / "data" / "brewkeller.env"

    created = ensure_env_file(env_file)
    assert created is True
    assert env_file.is_file()

    parsed = parse_env_file(env_file)
    assert parsed["BREWKELLER_AUTH_ENABLED"] == "false"
    assert parsed["BREWKELLER_HOST"] == "127.0.0.1"
    assert parsed["BREWKELLER_PORT"] == "8000"
    assert parsed["BREWKELLER_OPEN_BROWSER"] == "true"
    assert len(parsed["BREWKELLER_SECRET_KEY"]) == 64

    # Subsequent calls must never overwrite user edits
    env_file.write_text("BREWKELLER_AUTH_ENABLED=true\nBREWKELLER_PORT=9090\n", encoding="utf-8")
    created_again = ensure_env_file(env_file)
    assert created_again is False
    parsed_again = parse_env_file(env_file)
    assert parsed_again["BREWKELLER_AUTH_ENABLED"] == "true"
    assert parsed_again["BREWKELLER_PORT"] == "9090"


def test_parse_env_file_handles_quotes_exports_and_comments(tmp_path: Path) -> None:
    env_file = tmp_path / "custom.env"
    env_file.write_text(
        "# comment\n"
        "export BREWKELLER_HOST='0.0.0.0'\n"
        'BREWKELLER_PUBLIC_BASE_URL="http://192.168.178.10:8000"\n'
        "BREWKELLER_PORT=8123 # inline comment\n"
        "INVALID_LINE_WITHOUT_EQUALS\n",
        encoding="utf-8",
    )

    parsed = parse_env_file(env_file)
    assert parsed["BREWKELLER_HOST"] == "0.0.0.0"
    assert parsed["BREWKELLER_PUBLIC_BASE_URL"] == "http://192.168.178.10:8000"
    assert parsed["BREWKELLER_PORT"] == "8123"
    assert "INVALID_LINE_WITHOUT_EQUALS" not in parsed


def test_build_sqlite_url_handles_spaces_umlauts_and_special_chars(tmp_path: Path) -> None:
    tricky_dir = tmp_path / "Bräu Keller #1" / "data"
    tricky_dir.mkdir(parents=True)
    db_file = tricky_dir / "brewkeller.sqlite3"

    url_str = build_sqlite_url(db_file)
    parsed = make_url(url_str)
    assert parsed.drivername == "sqlite+aiosqlite"
    assert parsed.database == str(db_file.resolve())


def test_apply_portable_environment_sets_defaults_without_clobbering_process_env(
    tmp_path: Path,
    monkeypatch,
) -> None:
    static_dir = tmp_path / "static"
    static_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text("<html>BrewKeller</html>", encoding="utf-8")

    # Clear relevant env vars before testing
    for key in (
        "BREWKELLER_DATABASE_URL",
        "BREWKELLER_STATIC_DIR",
        "BREWKELLER_AUTH_ENABLED",
        "BREWKELLER_SEED_DEMO_DATA",
        "BREWKELLER_SECRET_KEY",
        "BREWKELLER_HOST",
        "BREWKELLER_PORT",
        "BREWKELLER_OPEN_BROWSER",
        "BREWKELLER_TRAY_LANG",
    ):
        monkeypatch.delenv(key, raising=False)

    monkeypatch.setenv("BREWKELLER_TRAY_LANG", "de")
    paths = resolve_portable_paths(tmp_path)
    cfg = apply_portable_environment(paths)

    assert cfg.host == "127.0.0.1"
    assert cfg.port == 8000
    assert cfg.open_browser is True
    assert cfg.language == "de"
    assert os.environ["BREWKELLER_AUTH_ENABLED"] == "false"
    assert os.environ["BREWKELLER_STATIC_DIR"] == str(static_dir.resolve())
    assert make_url(os.environ["BREWKELLER_DATABASE_URL"]).database == str(paths.db_file.resolve())


def test_find_available_port_skips_occupied_port() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        occupied_port = sock.getsockname()[1]

        chosen = find_available_port("127.0.0.1", occupied_port, max_scan=10)
        assert chosen > occupied_port
    finally:
        sock.close()


def test_bilingual_tray_strings_and_safe_log_stream(tmp_path: Path) -> None:
    assert detect_ui_language("de-DE") == "de"
    assert detect_ui_language("en-US") == "en"

    de = get_tray_strings("de")
    en = get_tray_strings("en")
    assert set(de.keys()) == set(en.keys())
    assert "öffnen" in de["open_app"]
    assert "Open" in en["open_app"]

    log_path = tmp_path / "test.log"
    with log_path.open("w", encoding="utf-8") as fh:
        wrapped = _SafeLogStream(fh)
        assert wrapped.isatty() is False
        assert wrapped.write("BrewKeller gestartet\n") > 0
        wrapped.flush()
    assert "BrewKeller gestartet" in log_path.read_text(encoding="utf-8")
