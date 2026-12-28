"""Portable desktop & Windows system-tray launcher for BrewKeller.

Designed for the self-contained Windows Embedded-Python portable ZIP package:
- Zero external prerequisites (runs directly on local SQLite + bundled SPA).
- Directly usable out of the box (`BREWKELLER_AUTH_ENABLED=false` by default,
  configurable via `data/brewkeller.env`).
- Single-instance guard (second click opens the running browser URL).
- Automatic free-port fallback, health-check wait, and browser auto-open.
- Bilingual (DE/EN) Windows system tray icon (`pystray` + `Pillow`) with clean
  graceful shutdown of Uvicorn and SQLite.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import hashlib
import json
import logging
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.engine import URL

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
MAX_LOG_BYTES = 2 * 1024 * 1024
PORT_SCAN_LIMIT = 25
HEALTH_TIMEOUT_SECONDS = 25.0

logger = logging.getLogger("brewkeller.launcher")


@dataclass(frozen=True)
class PortablePaths:
    """Resolved paths inside a portable BrewKeller installation."""

    root: Path
    app_dir: Path
    data_dir: Path
    static_dir: Path
    env_file: Path
    db_file: Path
    log_file: Path
    runtime_file: Path
    icon_file: Path


@dataclass(frozen=True)
class LauncherConfig:
    """Runtime settings for the portable desktop launcher."""

    host: str
    port: int
    open_browser: bool
    tray_enabled: bool
    language: str


class _SafeLogStream:
    """Minimal text stream wrapper safe under pythonw.exe (where stdio is None)."""

    encoding = "utf-8"

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    def write(self, data: str) -> int:
        if not data:
            return 0
        try:
            written = self._stream.write(data)
            self._stream.flush()
            return int(written)
        except (OSError, ValueError):
            return len(data)

    def flush(self) -> None:
        with contextlib.suppress(OSError, ValueError):
            self._stream.flush()

    def isatty(self) -> bool:
        return False


def resolve_portable_paths(root: Path) -> PortablePaths:
    """Build standard directory layout relative to the portable root folder."""
    resolved = root.resolve()
    app_dir = resolved / "app"
    data_dir = resolved / "data"
    static_dir = resolved / "static"
    return PortablePaths(
        root=resolved,
        app_dir=app_dir,
        data_dir=data_dir,
        static_dir=static_dir,
        env_file=data_dir / "brewkeller.env",
        db_file=data_dir / "brewkeller.sqlite3",
        log_file=data_dir / "brewkeller.log",
        runtime_file=data_dir / "runtime.json",
        icon_file=app_dir / "brewkeller.ico",
    )


def build_sqlite_url(db_path: Path) -> str:
    """Build a portable SQLAlchemy async SQLite URL safe for spaces & Unicode paths."""
    return URL.create(
        "sqlite+aiosqlite",
        database=str(db_path.resolve()),
    ).render_as_string(hide_password=False)


def render_default_env_file(secret_key: str) -> str:
    """Generate the initial `data/brewkeller.env` template on first run."""
    return (
        "# =============================================================================\n"
        "# BrewKeller Windows Portable Configuration\n"
        "# Changes take effect after restarting BrewKeller from the system tray.\n"
        "# =============================================================================\n"
        "\n"
        "# Directly usable on this PC without login.\n"
        "# Set to true to enable password login (recommended when sharing on Wi-Fi/LAN).\n"
        "BREWKELLER_AUTH_ENABLED=false\n"
        "\n"
        "# Network binding:\n"
        "#   127.0.0.1 = this PC only (no Windows Firewall prompt)\n"
        "#   0.0.0.0   = reachable from phones/tablets on your Wi-Fi / LAN\n"
        "BREWKELLER_HOST=127.0.0.1\n"
        "BREWKELLER_PORT=8000\n"
        "\n"
        "# Automatically open BrewKeller in your default browser on startup\n"
        "BREWKELLER_OPEN_BROWSER=true\n"
        "\n"
        "# Auto-generated signing key for sessions (keep private)\n"
        f"BREWKELLER_SECRET_KEY={secret_key}\n"
        "\n"
        "# Optional: set your PC's LAN URL when BREWKELLER_HOST=0.0.0.0 so QR codes\n"
        "# work from smartphones on the same Wi-Fi (example: http://192.168.178.50:8000)\n"
        "# BREWKELLER_PUBLIC_BASE_URL=\n"
        "\n"
        "# Optional: set tray menu language (de or en). Leave empty to follow Windows\n"
        "# BREWKELLER_TRAY_LANG=\n"
    )


def ensure_env_file(env_file: Path) -> bool:
    """Create `data/brewkeller.env` on first start without overwriting existing configs."""
    env_file.parent.mkdir(parents=True, exist_ok=True)
    if env_file.exists():
        return False
    secret_key = secrets.token_hex(32)
    env_file.write_text(render_default_env_file(secret_key), encoding="utf-8")
    return True


def parse_env_file(env_file: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE `.env` file with comments and optional quotes."""
    values: dict[str, str] = {}
    if not env_file.is_file():
        return values

    for raw_line in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, raw_value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = raw_value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        values[key] = value
    return values


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None or raw.strip() == "":
        return default
    lowered = raw.strip().lower()
    if lowered in ("1", "true", "yes", "on"):
        return True
    if lowered in ("0", "false", "no", "off"):
        return False
    return default


def _parse_port(raw: str | None, default: int = DEFAULT_PORT) -> int:
    if raw is None or raw.strip() == "":
        return default
    try:
        port = int(raw.strip())
        if 1 <= port <= 65535:
            return port
    except ValueError:
        pass
    return default


def detect_ui_language(override: str | None = None) -> str:
    """Return `'de'` or `'en'` based on explicit override or Windows UI locale."""
    if override:
        norm = override.strip().lower()
        if norm.startswith("de"):
            return "de"
        if norm.startswith("en"):
            return "en"

    if sys.platform == "win32":
        with contextlib.suppress(AttributeError, OSError):
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            primary_lang = lang_id & 0x3FF
            return "de" if primary_lang == 0x07 else "en"

    for env_key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(env_key, "").lower()
        if val.startswith("de"):
            return "de"
    return "en"


def get_tray_strings(language: str) -> dict[str, str]:
    """Return localized tray menu and notification strings (DE / EN)."""
    if language == "de":
        return {
            "open_app": "BrewKeller öffnen",
            "status_running": "Läuft auf {url}",
            "open_lan": "Im WLAN/LAN öffnen ({url})",
            "copy_lan": "WLAN/LAN-Adresse kopieren",
            "open_data": "Datenordner öffnen (Backup)",
            "edit_config": "Konfiguration bearbeiten (brewkeller.env)",
            "open_log": "Protokoll anzeigen (brewkeller.log)",
            "quit": "Beenden",
            "started_title": "BrewKeller gestartet",
            "started_body": "Erreichbar unter {url}. Klick auf das Symbol öffnet die App.",
            "started_port_fallback": (
                "Port {preferred} ist belegt. BrewKeller läuft auf {url}."
            ),
            "copied_title": "Adresse kopiert",
            "copied_body": "{url} wurde in die Zwischenablage kopiert.",
            "error_title": "BrewKeller: Startfehler",
            "error_body": (
                "BrewKeller konnte nicht gestartet werden:\n\n{error}\n\n"
                "Details stehen im Protokoll:\n{log_file}"
            ),
        }
    return {
        "open_app": "Open BrewKeller",
        "status_running": "Running at {url}",
        "open_lan": "Open LAN URL ({url})",
        "copy_lan": "Copy LAN URL",
        "open_data": "Open Data Folder (Backup)",
        "edit_config": "Edit Configuration (brewkeller.env)",
        "open_log": "View Log (brewkeller.log)",
        "quit": "Quit BrewKeller",
        "started_title": "BrewKeller Started",
        "started_body": "Running at {url}. Click the tray icon to open the app.",
        "started_port_fallback": (
            "Port {preferred} is in use. BrewKeller is running on {url}."
        ),
        "copied_title": "Address Copied",
        "copied_body": "Copied {url} to the clipboard.",
        "error_title": "BrewKeller: Startup Error",
        "error_body": (
            "BrewKeller failed to start:\n\n{error}\n\n"
            "See the log file for details:\n{log_file}"
        ),
    }


def apply_portable_environment(
    paths: PortablePaths,
    *,
    host_override: str | None = None,
    port_override: int | None = None,
    open_browser_override: bool | None = None,
    tray_enabled: bool = True,
) -> LauncherConfig:
    """Create/load `data/brewkeller.env` and populate `os.environ` before app import."""
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    ensure_env_file(paths.env_file)

    file_env = parse_env_file(paths.env_file)
    for key, value in file_env.items():
        if key not in os.environ:
            os.environ[key] = value

    # Portable defaults (only applied if not already set in brewkeller.env or process env)
    if not os.environ.get("BREWKELLER_DATABASE_URL"):
        os.environ["BREWKELLER_DATABASE_URL"] = build_sqlite_url(paths.db_file)

    if not os.environ.get("BREWKELLER_STATIC_DIR") and (paths.static_dir / "index.html").is_file():
        os.environ["BREWKELLER_STATIC_DIR"] = str(paths.static_dir)

    if "BREWKELLER_AUTH_ENABLED" not in os.environ:
        os.environ["BREWKELLER_AUTH_ENABLED"] = "false"

    if "BREWKELLER_SEED_DEMO_DATA" not in os.environ:
        os.environ["BREWKELLER_SEED_DEMO_DATA"] = "false"

    if not os.environ.get("BREWKELLER_SECRET_KEY"):
        os.environ["BREWKELLER_SECRET_KEY"] = secrets.token_hex(32)

    host = (host_override or os.environ.get("BREWKELLER_HOST") or DEFAULT_HOST).strip() or DEFAULT_HOST
    if (
        host not in ("127.0.0.1", "localhost", "::1")
        and not _parse_bool(os.environ.get("BREWKELLER_AUTH_ENABLED"), False)
        and not _parse_bool(os.environ.get("BREWKELLER_ALLOW_UNAUTHENTICATED_LAN"), False)
    ):
        logging.getLogger(__name__).warning(
            "BREWKELLER_HOST=%s exposes BrewKeller beyond localhost. Enforcing "
            "BREWKELLER_AUTH_ENABLED=true (set BREWKELLER_ALLOW_UNAUTHENTICATED_LAN=true to override).",
            host,
        )
        os.environ["BREWKELLER_AUTH_ENABLED"] = "true"
    port = (
        port_override
        if port_override is not None
        else _parse_port(os.environ.get("BREWKELLER_PORT"), DEFAULT_PORT)
    )
    open_browser = (
        open_browser_override
        if open_browser_override is not None
        else _parse_bool(os.environ.get("BREWKELLER_OPEN_BROWSER"), True)
    )
    language = detect_ui_language(os.environ.get("BREWKELLER_TRAY_LANG"))

    return LauncherConfig(
        host=host or DEFAULT_HOST,
        port=port,
        open_browser=open_browser,
        tray_enabled=tray_enabled,
        language=language,
    )


def configure_logging(log_file: Path, *, mirror_console: bool = False) -> Any:
    """Configure UTF-8 file logging and safe stdio streams for pythonw.exe."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        if log_file.is_file() and log_file.stat().st_size > MAX_LOG_BYTES:
            backup = log_file.with_suffix(".log.1")
            if backup.exists():
                backup.unlink()
            log_file.rename(backup)
    except OSError:
        pass

    stream = log_file.open("a", encoding="utf-8", errors="replace")
    safe_stream = _SafeLogStream(stream)

    if sys.stdout is None:
        sys.stdout = safe_stream  # type: ignore[assignment]
    if sys.stderr is None:
        sys.stderr = safe_stream  # type: ignore[assignment]

    handlers: list[logging.Handler] = [logging.StreamHandler(safe_stream)]
    if mirror_console and sys.__stderr__ is not None:
        handlers.append(logging.StreamHandler(sys.__stderr__))

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    return stream


def _is_port_available(host: str, port: int) -> bool:
    """Return True if a TCP socket can bind exclusively to `(host, port)`."""
    probe_host = "0.0.0.0" if host in ("", "0.0.0.0", "*") else host  # noqa: S104 - bind-mode check only
    family = socket.AF_INET6 if ":" in probe_host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((probe_host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def find_available_port(host: str, preferred_port: int, max_scan: int = PORT_SCAN_LIMIT) -> int:
    """Return `preferred_port` if free, otherwise the next available port nearby."""
    for offset in range(max_scan + 1):
        candidate = preferred_port + offset
        if candidate > 65535:
            break
        if _is_port_available(host, candidate):
            return candidate
    raise RuntimeError(
        f"No free TCP port found between {preferred_port} and {preferred_port + max_scan}."
    )


def detect_lan_ip() -> str | None:
    """Best-effort detection of the primary local LAN IPv4 address (zero packets sent)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith(("127.", "169.254.")):
            return str(ip)
    except OSError:
        pass
    finally:
        sock.close()
    return None


def probe_health(url: str, timeout: float = 1.5) -> bool:
    """Check whether BrewKeller's `/api/health` endpoint responds with HTTP 200."""
    health_url = f"{url.rstrip('/')}/api/health"
    if not health_url.startswith(("http://", "https://")):
        return False
    req = urllib.request.Request(health_url, method="GET")  # noqa: S310 - scheme validated above
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - local health probe
            return int(getattr(resp, "status", 0)) == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _read_running_url(runtime_file: Path) -> str | None:
    if not runtime_file.is_file():
        return None
    try:
        data = json.loads(runtime_file.read_text(encoding="utf-8"))
        url = str(data.get("url") or "").strip()
        return url or None
    except (OSError, ValueError):
        return None


def _write_runtime_info(
    runtime_file: Path,
    *,
    url: str,
    lan_url: str | None,
    host: str,
    port: int,
    version: str,
) -> None:
    payload = {
        "pid": os.getpid(),
        "url": url,
        "lan_url": lan_url,
        "host": host,
        "port": port,
        "version": version,
    }
    try:
        runtime_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except OSError as exc:
        logger.warning("Could not write runtime metadata: %s", exc)


def _remove_runtime_info(runtime_file: Path) -> None:
    try:
        if runtime_file.is_file():
            runtime_file.unlink()
    except OSError:
        pass


class _SingleInstanceGuard:
    """Per-directory Windows named mutex preventing duplicate tray instances."""

    def __init__(self, root: Path) -> None:
        self._handle: int | None = None
        self.already_running = False
        if sys.platform != "win32":
            return
        digest = hashlib.sha256(str(root.resolve()).lower().encode("utf-8")).hexdigest()[:16]
        mutex_name = f"Local\\BrewKellerPortable_{digest}"
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.GetLastError.restype = ctypes.c_uint32
        handle = kernel32.CreateMutexW(None, False, mutex_name)
        last_error = kernel32.GetLastError()
        self._handle = int(handle) if handle else None
        # ERROR_ALREADY_EXISTS = 183
        self.already_running = last_error == 183

    def release(self) -> None:
        if sys.platform == "win32" and self._handle:
            with contextlib.suppress(AttributeError, OSError):
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self._handle))
            self._handle = None


def _show_error_dialog(title: str, message: str) -> None:
    if sys.platform == "win32":
        with contextlib.suppress(AttributeError, OSError):
            mb_iconerror = 0x10
            ctypes.windll.user32.MessageBoxW(None, message, title, mb_iconerror)
            return
    print(f"{title}: {message}", file=sys.stderr)


def _copy_to_clipboard(text: str) -> bool:
    """Copy Unicode text to the Windows clipboard without spawning a console."""
    if sys.platform != "win32":
        return False
    cf_unicodetext = 13
    gmem_moveable = 0x0002
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_bool
    user32.EmptyClipboard.restype = ctypes.c_bool
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.restype = ctypes.c_bool

    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_bool

    data = text.encode("utf-16-le") + b"\x00\x00"
    if not user32.OpenClipboard(None):
        return False
    try:
        user32.EmptyClipboard()
        hmem = kernel32.GlobalAlloc(gmem_moveable, len(data))
        if not hmem:
            return False
        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            return False
        try:
            ctypes.memmove(ptr, data, len(data))
        finally:
            kernel32.GlobalUnlock(hmem)
        return bool(user32.SetClipboardData(cf_unicodetext, hmem))
    finally:
        user32.CloseClipboard()


def _open_path_in_explorer(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]  # noqa: S606 - opens local BrewKeller data folder


def _open_file_in_notepad(file_path: Path) -> None:
    if not file_path.exists():
        file_path.touch()
    if sys.platform == "win32":
        subprocess.Popen(["notepad.exe", str(file_path)])  # noqa: S603, S607 - opens local config file


def _load_tray_image(paths: PortablePaths) -> Any:
    """Load the BrewKeller tray icon image with a crisp programmatic fallback."""
    from PIL import Image, ImageDraw

    if paths.icon_file.is_file():
        with Image.open(paths.icon_file) as img:
            return img.convert("RGBA")

    logo_jpg = paths.static_dir / "brewkeller-logo.jpg"
    if logo_jpg.is_file():
        with Image.open(logo_jpg) as img:
            rgba = img.convert("RGBA")
            width, height = rgba.size
            margin_x = int(width * 0.16)
            margin_y = int(height * 0.14)
            cropped = rgba.crop((margin_x, margin_y, width - margin_x, height - margin_y))
            return cropped.resize((64, 64), Image.Resampling.LANCZOS)

    # Programmatic fallback: dark rounded tile with amber malt drop
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((2, 2, 62, 62), radius=14, fill=(17, 17, 20, 255))
    draw.arc((16, 24, 48, 56), start=180, end=360, fill=(244, 244, 245, 255), width=4)
    draw.polygon([(32, 34), (40, 47), (32, 53), (24, 47)], fill=(245, 158, 11, 255))
    return image


def _build_uvicorn_log_config() -> dict[str, Any]:
    """Route Uvicorn logs cleanly to the configured root logger without TTY checks."""
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "loggers": {
            "uvicorn": {"handlers": [], "level": "INFO", "propagate": True},
            "uvicorn.error": {"handlers": [], "level": "INFO", "propagate": True},
            "uvicorn.access": {"handlers": [], "level": "INFO", "propagate": True},
        },
    }


def _create_server(host: str, port: int, *, threaded: bool) -> Any:
    import uvicorn

    from brewkeller.main import create_app

    app = create_app()
    config = uvicorn.Config(
        app=app,
        host=host,
        port=port,
        log_config=_build_uvicorn_log_config(),
        access_log=False,
    )

    if threaded:
        class _ThreadedUvicornServer(uvicorn.Server):
            def install_signal_handlers(self) -> None:
                return

        return _ThreadedUvicornServer(config)

    return uvicorn.Server(config)


def _wait_for_server_ready(
    local_url: str,
    server_thread: threading.Thread,
    server_errors: list[BaseException],
    timeout: float = HEALTH_TIMEOUT_SECONDS,
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server_errors:
            raise RuntimeError(str(server_errors[0])) from server_errors[0]
        if not server_thread.is_alive():
            raise RuntimeError("Server exited unexpectedly during startup.")
        if probe_health(local_url, timeout=1.0):
            return
        time.sleep(0.15)
    raise TimeoutError(f"BrewKeller did not become ready at {local_url} within {timeout:.0f}s.")


def _patch_pystray_win32_uipi() -> None:
    """Guard pystray's optional ChangeWindowMessageFilterEx call against WinError 5."""
    if sys.platform != "win32":
        return
    try:
        from pystray._util import win32 as pystray_win32
    except ImportError:
        return

    original = getattr(pystray_win32, "ChangeWindowMessageFilterEx", None)
    if original is None or getattr(original, "_brewkeller_guarded", False):
        return

    def _safe_change_filter(*args: Any, **kwargs: Any) -> Any:
        try:
            return original(*args, **kwargs)
        except OSError as exc:
            logger.debug("Skipping optional ChangeWindowMessageFilterEx: %s", exc)
            return True

    _safe_change_filter._brewkeller_guarded = True  # type: ignore[attr-defined]
    pystray_win32.ChangeWindowMessageFilterEx = _safe_change_filter


def _run_with_tray(
    paths: PortablePaths,
    config: LauncherConfig,
    actual_port: int,
    version: str,
) -> int:
    import pystray

    _patch_pystray_win32_uipi()
    strings = get_tray_strings(config.language)
    local_url = f"http://127.0.0.1:{actual_port}"
    lan_ip = detect_lan_ip() if config.host in ("0.0.0.0", "*") else None  # noqa: S104 - bind-mode check
    lan_url = f"http://{lan_ip}:{actual_port}" if lan_ip else None

    server = _create_server(config.host, actual_port, threaded=True)
    server_errors: list[BaseException] = []

    def _serve() -> None:
        try:
            server.run()
        except BaseException as exc:
            logger.exception("Uvicorn server crashed")
            server_errors.append(exc)

    server_thread = threading.Thread(target=_serve, name="brewkeller-uvicorn", daemon=False)
    server_thread.start()

    try:
        _wait_for_server_ready(local_url, server_thread, server_errors)
        _write_runtime_info(
            paths.runtime_file,
            url=local_url,
            lan_url=lan_url,
            host=config.host,
            port=actual_port,
            version=version,
        )
        logger.info("BrewKeller v%s ready at %s (LAN: %s)", version, local_url, lan_url or "off")

        if config.open_browser:
            webbrowser.open(local_url)

        def _safe(fn: Any) -> Any:
            def _wrapped(icon: Any, item: Any) -> None:
                try:
                    fn(icon, item)
                except Exception:
                    logger.exception("Tray menu action failed")

            return _wrapped

        def _on_open_local(_icon: Any, _item: Any) -> None:
            webbrowser.open(local_url)

        def _on_open_lan(_icon: Any, _item: Any) -> None:
            if lan_url:
                webbrowser.open(lan_url)

        def _on_copy_lan(icon: Any, _item: Any) -> None:
            if lan_url and _copy_to_clipboard(lan_url):
                with contextlib.suppress(NotImplementedError, OSError, RuntimeError):
                    icon.notify(
                        strings["copied_body"].format(url=lan_url),
                        strings["copied_title"],
                    )

        def _on_open_data(_icon: Any, _item: Any) -> None:
            _open_path_in_explorer(paths.data_dir)

        def _on_edit_config(_icon: Any, _item: Any) -> None:
            ensure_env_file(paths.env_file)
            _open_file_in_notepad(paths.env_file)

        def _on_open_log(_icon: Any, _item: Any) -> None:
            _open_file_in_notepad(paths.log_file)

        def _on_quit(icon: Any, _item: Any) -> None:
            logger.info("Quit requested from system tray.")
            server.should_exit = True
            with contextlib.suppress(NotImplementedError, OSError, RuntimeError):
                icon.remove_notification()
            icon.stop()

        menu_items: list[Any] = [
            pystray.MenuItem(strings["open_app"], _safe(_on_open_local), default=True),
            pystray.MenuItem(
                strings["status_running"].format(url=local_url),
                lambda _i, _m: None,
                enabled=False,
            ),
        ]
        if lan_url:
            menu_items.append(
                pystray.MenuItem(
                    strings["open_lan"].format(url=lan_url),
                    _safe(_on_open_lan),
                )
            )
            menu_items.append(pystray.MenuItem(strings["copy_lan"], _safe(_on_copy_lan)))

        menu_items.extend(
            [
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(strings["open_data"], _safe(_on_open_data)),
                pystray.MenuItem(strings["edit_config"], _safe(_on_edit_config)),
                pystray.MenuItem(strings["open_log"], _safe(_on_open_log)),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(strings["quit"], _safe(_on_quit)),
            ]
        )

        tooltip = f"BrewKeller v{version} ({local_url})"
        icon = pystray.Icon(
            name="BrewKeller",
            icon=_load_tray_image(paths),
            title=tooltip[:127],
            menu=pystray.Menu(*menu_items),
        )

        def _setup_tray(tray_icon: Any) -> None:
            tray_icon.visible = True
            try:
                if actual_port != config.port:
                    body = strings["started_port_fallback"].format(
                        preferred=config.port,
                        url=local_url,
                    )
                else:
                    body = strings["started_body"].format(url=local_url)
                tray_icon.notify(body, strings["started_title"])
            except (NotImplementedError, OSError, RuntimeError):
                logger.debug("Tray notification not supported on this desktop.")

        icon.run(setup=_setup_tray)
        return 0
    finally:
        server.should_exit = True
        server_thread.join(timeout=6.0)
        _remove_runtime_info(paths.runtime_file)
        logger.info("BrewKeller stopped.")


def _run_headless(
    paths: PortablePaths,
    config: LauncherConfig,
    actual_port: int,
    version: str,
) -> int:
    local_url = f"http://127.0.0.1:{actual_port}"
    lan_ip = detect_lan_ip() if config.host in ("0.0.0.0", "*") else None  # noqa: S104 - bind-mode check
    lan_url = f"http://{lan_ip}:{actual_port}" if lan_ip else None

    server = _create_server(config.host, actual_port, threaded=False)

    def _post_start_helper() -> None:
        deadline = time.monotonic() + HEALTH_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if probe_health(local_url, timeout=1.0):
                _write_runtime_info(
                    paths.runtime_file,
                    url=local_url,
                    lan_url=lan_url,
                    host=config.host,
                    port=actual_port,
                    version=version,
                )
                logger.info(
                    "BrewKeller v%s ready at %s (LAN: %s)",
                    version,
                    local_url,
                    lan_url or "off",
                )
                if config.open_browser:
                    webbrowser.open(local_url)
                return
            time.sleep(0.15)

    helper = threading.Thread(target=_post_start_helper, name="brewkeller-ready", daemon=True)
    helper.start()

    try:
        server.run()
        return 0
    finally:
        _remove_runtime_info(paths.runtime_file)
        logger.info("BrewKeller stopped.")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="brewkeller-portable",
        description="BrewKeller Windows Portable & System-Tray Launcher",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Root directory of the portable BrewKeller installation.",
    )
    parser.add_argument("--host", type=str, default=None, help="Bind host (e.g. 127.0.0.1 or 0.0.0.0).")
    parser.add_argument("--port", type=int, default=None, help="Preferred TCP port (default: 8000).")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the web browser on startup.",
    )
    parser.add_argument(
        "--no-tray",
        action="store_true",
        help="Run directly in the console without a system tray icon.",
    )
    parser.add_argument(
        "--console",
        action="store_true",
        help="Alias for --no-tray (keep server logs attached to the console).",
    )
    return parser


def main(argv: list[str] | None = None, *, default_root: Path | None = None) -> int:
    """Entry point for the Windows portable desktop launcher."""
    args = build_arg_parser().parse_args(argv)
    root = args.root or default_root or Path(os.environ.get("BREWKELLER_PORTABLE_ROOT") or Path.cwd())
    paths = resolve_portable_paths(root)

    headless = bool(args.no_tray or args.console)
    log_handle = configure_logging(paths.log_file, mirror_console=headless)
    guard = _SingleInstanceGuard(paths.root)

    try:
        config = apply_portable_environment(
            paths,
            host_override=args.host,
            port_override=args.port,
            open_browser_override=False if args.no_browser else None,
            tray_enabled=not headless,
        )
        strings = get_tray_strings(config.language)

        if guard.already_running:
            existing_url = _read_running_url(paths.runtime_file)
            if existing_url:
                for _ in range(10):
                    if probe_health(existing_url, timeout=0.6):
                        logger.info("Existing instance is active at %s. Opening browser.", existing_url)
                        if not args.no_browser:
                            webbrowser.open(existing_url)
                        return 0
                    time.sleep(0.3)
            logger.info("Another instance holds the startup lock. Exiting duplicate launch.")
            return 0

        actual_port = find_available_port(config.host, config.port)
        if actual_port != config.port:
            logger.warning(
                "Configured port %d is already in use. Falling back to port %d.",
                config.port,
                actual_port,
            )

        # Import settings AFTER apply_portable_environment populated os.environ
        from brewkeller.config import settings

        os.chdir(paths.root)
        if config.tray_enabled:
            try:
                return _run_with_tray(paths, config, actual_port, settings.app_version)
            except ImportError:
                logger.warning("pystray/Pillow not available. Falling back to console mode.")
                return _run_headless(paths, config, actual_port, settings.app_version)
        return _run_headless(paths, config, actual_port, settings.app_version)

    except Exception as exc:  # noqa: BLE001
        logger.error("Fatal startup error:\n%s", traceback.format_exc())
        if not headless:
            lang = detect_ui_language(os.environ.get("BREWKELLER_TRAY_LANG"))
            strings = get_tray_strings(lang)
            _show_error_dialog(
                strings["error_title"],
                strings["error_body"].format(error=str(exc), log_file=paths.log_file),
            )
        return 1
    finally:
        guard.release()
        with contextlib.suppress(OSError, ValueError):
            log_handle.close()


if __name__ == "__main__":
    raise SystemExit(main())
