import ipaddress
import urllib.parse
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from litestar import HttpMethod, Litestar, Request, Response, route
from litestar.config.cors import CORSConfig
from litestar.di import Provide
from litestar.exceptions import (
    ClientException,
    NotAuthorizedException,
    NotFoundException,
    PermissionDeniedException,
)
from litestar.openapi import OpenAPIConfig
from litestar.openapi.plugins import ScalarRenderPlugin, SwaggerRenderPlugin
from litestar.response import File
from litestar.status_codes import HTTP_415_UNSUPPORTED_MEDIA_TYPE
from sqlalchemy.ext.asyncio import AsyncSession

from brewkeller.api import (
    AuthController,
    BreweryController,
    BrewsController,
    CalculatorsController,
    CalendarController,
    CrmController,
    DashboardController,
    EquipmentController,
    HealthController,
    IngredientsController,
    McpController,
    ProcurementController,
    PublicController,
    RecipesController,
    SuppliersController,
    SystemController,
    TastingsController,
)
from brewkeller.config import settings
from brewkeller.db.seed import seed_demo_data_if_empty
from brewkeller.db.session import DatabaseManager, db_manager
from brewkeller.models import User
from brewkeller.security import (
    INSECURE_SECRET_KEY_MESSAGE,
    decode_access_token,
    is_insecure_secret_key,
    resolve_runtime_secret_key,
)
from brewkeller.services.backup_scheduler import BackupScheduler
from brewkeller.services.og_preview import build_og_metadata, inject_og_tags

PUBLIC_PREFIXES = (
    "/api/health",
    "/api/auth/status",
    "/api/auth/setup",
    "/api/auth/login",
    "/api/public/",
)

_SIMPLE_CSRF_CONTENT_TYPES = frozenset(
    {
        "text/plain",
        "application/x-www-form-urlencoded",
        "multipart/form-data",
    }
)

_APP_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: https: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


def _is_protected_path(path: str, *, expose_openapi: bool = False) -> bool:
    if path == "/schema" or path.startswith("/schema/"):
        return not expose_openapi
    if not path.startswith(("/api", "/mcp")):
        return False
    return not any(path == p or path.startswith(p) for p in PUBLIC_PREFIXES)


def _extract_hostname(host_header: str) -> str:
    raw = (host_header or "").strip()
    if not raw:
        return ""
    parsed = urllib.parse.urlsplit(f"//{raw}")
    return (parsed.hostname or "").lower()


def _is_ip_literal(hostname: str) -> bool:
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        return False


def _enforce_host_guard(request: Request[Any, Any, Any], *, enforce_auth: bool) -> None:
    """Prevent DNS rebinding via arbitrary Host headers (always active when auth is disabled or allowlist is set)."""
    raw_host = request.headers.get("host", "").strip()
    if not raw_host:
        return
    hostname = _extract_hostname(raw_host)
    if not hostname:
        raise PermissionDeniedException(detail="Invalid Host header.")

    configured_allowed = [h.strip().lower() for h in settings.allowed_hosts if h.strip()]
    if configured_allowed:
        if "*" in configured_allowed or hostname in configured_allowed:
            return
        raise PermissionDeniedException(detail="Host header is not allowed.")

    if enforce_auth:
        return

    # Unauthenticated / desktop mode: allow localhost, literal IPs (LAN/loopback), mDNS .local,
    # testserver, and any host explicitly configured via PUBLIC_BASE_URL or CORS_ORIGINS.
    if hostname in ("localhost", "127.0.0.1", "::1", "testserver", "testserver.local"):
        return
    if _is_ip_literal(hostname) or hostname.endswith(".local"):
        return

    trusted_hosts: set[str] = set()
    if settings.public_base_url:
        pub_host = urllib.parse.urlsplit(settings.public_base_url).hostname
        if pub_host:
            trusted_hosts.add(pub_host.lower())
    for origin in settings.cors_origins:
        origin_host = urllib.parse.urlsplit(origin).hostname
        if origin_host:
            trusted_hosts.add(origin_host.lower())

    if hostname in trusted_hosts:
        return
    raise PermissionDeniedException(detail="Unknown Host header blocked in local mode.")


def _enforce_csrf_guard(request: Request[Any, Any, Any]) -> None:
    """Block cross-site browser requests against mutating endpoints when auth is disabled."""
    if request.method.upper() not in ("POST", "PUT", "PATCH", "DELETE"):
        return
    path = request.url.path
    if not path.startswith(("/api", "/mcp")):
        return

    sec_fetch_site = request.headers.get("sec-fetch-site", "").strip().lower()
    if sec_fetch_site and sec_fetch_site not in ("same-origin", "none"):
        raise PermissionDeniedException(detail="Cross-site request blocked.")

    origin = request.headers.get("origin", "").strip()
    if origin:
        origin_parsed = urllib.parse.urlsplit(origin)
        origin_norm = f"{origin_parsed.scheme.lower()}://{origin_parsed.netloc.lower()}"
        req_host = request.headers.get("host", "").strip().lower()
        req_scheme = (getattr(request.url, "scheme", None) or "http").lower()
        allowed_origins = {o.strip().rstrip("/").lower() for o in settings.cors_origins if o.strip()}
        if req_host:
            allowed_origins.add(f"{req_scheme}://{req_host}")
            allowed_origins.add(f"http://{req_host}")
            allowed_origins.add(f"https://{req_host}")
        if settings.public_base_url:
            pub = urllib.parse.urlsplit(settings.public_base_url)
            if pub.scheme and pub.netloc:
                allowed_origins.add(f"{pub.scheme.lower()}://{pub.netloc.lower()}")
        if origin_norm not in allowed_origins:
            raise PermissionDeniedException(detail="Cross-origin request blocked.")

    # Reject CORS "simple request" content types on mutating calls (e.g. text/plain JSON smuggling)
    raw_ct = request.headers.get("content-type", "").strip()
    if raw_ct:
        media_type = raw_ct.split(";", 1)[0].strip().lower()
        if media_type in _SIMPLE_CSRF_CONTENT_TYPES:
            raise ClientException(
                status_code=HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Content-Type is not allowed. Use application/json.",
            )


def _is_braugeselle_allowed(method: str, path: str) -> bool:
    """Strict read-only & privacy policy for the `braugeselle` role."""
    norm = path.rstrip("/") or "/"
    upper_method = method.upper()

    # Blocked areas: CRM, MCP, user management, recipe JSON export, OpenBreweryDB & system mutations
    if norm == "/api/crm" or norm.startswith("/api/crm/"):
        return False
    if norm == "/mcp" or norm.startswith("/mcp/"):
        return False
    if norm == "/api/auth/users" or norm.startswith("/api/auth/users/"):
        return False
    if norm.startswith("/api/recipes/") and norm.endswith("/export"):
        return False
    if norm.startswith("/api/brewery/openbrewerydb"):
        return False
    if norm.startswith("/api/system/") and norm != "/api/system/settings":
        return False

    if upper_method in ("GET", "HEAD", "OPTIONS"):
        return True

    # Stateless calculators, read-only procurement views & self-service password change are permitted for Braugeselle
    if upper_method == "POST":
        if norm.startswith("/api/calculators/"):
            return True
        if norm in (
            "/api/procurement/shopping-list",
            "/api/procurement/labels",
            "/api/procurement/labels/export",
        ):
            return True
        if norm == "/api/auth/change-password":
            return True

    return False


_STATIC_MIME_TYPES: dict[str, str] = {
    ".html": "text/html",
    ".js": "application/javascript",
    ".mjs": "application/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".woff2": "font/woff2",
}


def _build_spa_handlers(static_dir: Path) -> list[Any]:
    root = static_dir.resolve()
    index_html = root / "index.html"

    async def _serve_spa_impl(
        request: Request[Any, Any, Any],
        session: AsyncSession,
        clean_path: str,
    ) -> File | Response[str]:
        if clean_path == "api" or clean_path.startswith(("api/", "mcp", "schema")):
            raise NotFoundException(detail="Resource not found.")
        if clean_path:
            candidate = (root / clean_path).resolve()
            if candidate.is_file() and (root == candidate or root in candidate.parents):
                mime = _STATIC_MIME_TYPES.get(candidate.suffix.lower())
                return File(
                    path=candidate,
                    media_type=mime,
                    content_disposition_type="inline",
                )

        # Inject rich Open Graph / WhatsApp link previews for landing, beer profiles & tastings
        if clean_path in ("", "login") or clean_path.startswith(("p/", "t/")):
            meta = await build_og_metadata(session, request, clean_path)
            if meta is not None:
                rendered = inject_og_tags(index_html.read_text(encoding="utf-8"), meta)
                return Response(
                    content=rendered,
                    media_type="text/html",
                    headers={
                        "Content-Disposition": "inline",
                        "Cache-Control": "no-cache",
                    },
                )

        return File(
            path=index_html,
            media_type="text/html",
            content_disposition_type="inline",
        )

    @route(
        "/",
        http_method=[HttpMethod.GET, HttpMethod.HEAD],
        include_in_schema=False,
    )
    async def serve_spa_root(
        request: Request[Any, Any, Any],
        session: AsyncSession,
    ) -> File | Response[str]:
        return await _serve_spa_impl(request, session, "")

    @route(
        "/{path:path}",
        http_method=[HttpMethod.GET, HttpMethod.HEAD],
        include_in_schema=False,
    )
    async def serve_spa_path(
        request: Request[Any, Any, Any],
        session: AsyncSession,
        path: str,
    ) -> File | Response[str]:
        return await _serve_spa_impl(request, session, path.lstrip("/"))

    return [serve_spa_root, serve_spa_path]


def create_app(
    database_url: str | None = None,
    seed_demo_data: bool | None = None,
    auth_enabled: bool | None = None,
    static_dir: str | None = None,
    enable_backup_scheduler: bool | None = None,
    secret_key: str | None = None,
    expose_openapi: bool | None = None,
) -> Litestar:
    """Factory for the Litestar application (production, single-container Docker & tests)."""
    manager = DatabaseManager(database_url=database_url) if database_url else db_manager
    should_seed = settings.seed_demo_data if seed_demo_data is None else seed_demo_data
    enforce_auth = settings.auth_enabled if auth_enabled is None else auth_enabled
    resolved_static = settings.static_dir if static_dir is None else static_dir
    run_scheduler = (
        (":memory:" not in manager.database_url)
        if enable_backup_scheduler is None
        else enable_backup_scheduler
    )
    configured_secret = (secret_key if secret_key is not None else settings.secret_key).strip()
    if configured_secret and enforce_auth and is_insecure_secret_key(configured_secret):
        raise RuntimeError(INSECURE_SECRET_KEY_MESSAGE)
    secret_holder: list[str] = [configured_secret]
    if expose_openapi is not None:
        openapi_public = expose_openapi
    elif settings.expose_openapi is not None:
        openapi_public = settings.expose_openapi
    else:
        openapi_public = settings.debug or not enforce_auth

    async def auth_before_request(request: Request[Any, Any, Any]) -> None:
        _enforce_host_guard(request, enforce_auth=enforce_auth)

        if not enforce_auth:
            _enforce_csrf_guard(request)
            request.state.auth_role = "braumeister"
            return

        if not _is_protected_path(request.url.path, expose_openapi=openapi_public):
            return
        header = request.headers.get("authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        active_secret = secret_holder[0] or getattr(request.app.state, "secret_key", None)
        payload = decode_access_token(token, secret_key=active_secret) if token else None
        if payload is None or not payload.get("sub"):
            raise NotAuthorizedException(detail="Sign-in required.")

        try:
            user_id = int(payload["sub"])
            token_ver = int(payload.get("ver", 1))
        except (TypeError, ValueError) as exc:
            raise NotAuthorizedException(detail="Invalid session token.") from exc

        async with manager.session_factory() as auth_session:
            user = await auth_session.get(User, user_id)

        if user is None:
            raise NotAuthorizedException(detail="User account is no longer active.")
        if int(user.token_version) != token_ver:
            raise NotAuthorizedException(detail="Session expired. Sign in again.")

        effective_role = (
            "braumeister"
            if (user.role == "braumeister" or user.is_admin)
            else "braugeselle"
        )
        request.state.auth_user = payload
        request.state.auth_user_id = user.id
        request.state.auth_role = effective_role

        if effective_role != "braumeister" and not _is_braugeselle_allowed(
            request.method, request.url.path
        ):
            raise PermissionDeniedException(
                detail="Access denied. This action requires the Master Brewer role."
            )

    def security_headers_after_request(response: Response[Any]) -> Response[Any]:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if "Content-Security-Policy" not in response.headers:
            # Skip strict script-src 'self' only on rendered OpenAPI Swagger/Scalar HTML docs
            content = getattr(response, "content", None)
            is_openapi_ui = False
            if isinstance(content, (bytes, str)):
                head_sample = content[:2000].decode("utf-8", errors="ignore") if isinstance(content, bytes) else content[:2000]
                is_openapi_ui = ("swagger-ui" in head_sample or "@scalar" in head_sample)
            if not is_openapi_ui:
                response.headers["Content-Security-Policy"] = _APP_CSP
        return response

    @asynccontextmanager
    async def lifespan(app: Litestar) -> AsyncGenerator[None, None]:
        runtime_secret = resolve_runtime_secret_key(
            secret_key,
            database_url=manager.database_url,
            auth_enabled=enforce_auth,
        )
        secret_holder[0] = runtime_secret
        app.state.db_manager = manager
        app.state.auth_enabled = enforce_auth
        app.state.secret_key = runtime_secret
        await manager.create_tables()
        if should_seed:
            async with manager.session_factory() as session:
                await seed_demo_data_if_empty(session)
                await session.commit()
        scheduler: BackupScheduler | None = None
        if run_scheduler:
            scheduler = BackupScheduler(manager)
            scheduler.start()
        app.state.backup_scheduler = scheduler
        try:
            yield
        finally:
            if scheduler is not None:
                await scheduler.stop()
            await manager.dispose()

    cors_config = CORSConfig(
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        allow_credentials=True,
    )

    openapi_config = OpenAPIConfig(
        title="BrewKeller API",
        version=settings.app_version,
        description=(
            "Self-hosted REST API for BrewKeller. Manages recipes, brews, inventory, "
            "fermentation logs, public beer profiles, blind tastings, and optional MCP access."
        ),
        render_plugins=[ScalarRenderPlugin(), SwaggerRenderPlugin()],
    )

    handlers: list[Any] = [
        HealthController,
        AuthController,
        PublicController,
        SystemController,
        BreweryController,
        SuppliersController,
        DashboardController,
        EquipmentController,
        IngredientsController,
        ProcurementController,
        RecipesController,
        BrewsController,
        CalculatorsController,
        CalendarController,
        CrmController,
        TastingsController,
        McpController,
    ]

    if resolved_static:
        static_path = Path(resolved_static)
        if static_path.is_dir() and (static_path / "index.html").is_file():
            handlers.extend(_build_spa_handlers(static_path))

    return Litestar(
        route_handlers=handlers,
        dependencies={"session": Provide(manager.session_dependency)},
        before_request=auth_before_request,
        after_request=security_headers_after_request,
        cors_config=cors_config,
        openapi_config=openapi_config,
        lifespan=[lifespan],
        debug=settings.debug,
    )


app = create_app()
