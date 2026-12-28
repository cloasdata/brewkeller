"""Pluggable backup storage targets (Local Directory, WebDAV, S3-compatible Object Storage).

Uses only Python standard library HTTP/crypto/XML primitives so it works identically in
Docker, Linux VPS, and Windows Portable builds without extra runtime dependencies.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import logging
import os
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from brewkeller.config import settings

logger = logging.getLogger(__name__)

BACKUP_FILENAME_RE = re.compile(r"^brewkeller_backup_[0-9A-Za-z._-]+\.json(\.gz)?$")
DEFAULT_TIMEOUT_SEC = 30
_BLOCKED_METADATA_HOSTS = frozenset(
    {
        "169.254.169.254",
        "169.254.170.2",
        "metadata",
        "metadata.google.internal",
        "metadata.goog",
        "fd00:ec2::254",
    }
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_UNSAFE_XML_BYTES_RE = re.compile(rb"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


class BackupTargetError(RuntimeError):
    """Raised when a backup target operation fails with a user-actionable reason."""


def is_valid_backup_filename(filename: str) -> bool:
    return bool(BACKUP_FILENAME_RE.match(filename)) and "/" not in filename and "\\" not in filename


# ---------------------------------------------------------------------------
# 1. Local Directory Target
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class LocalTargetConfig:
    path: str


def _resolve_local_dir(path_str: str) -> Path:
    cleaned = (path_str or "").strip()
    if not cleaned:
        raise BackupTargetError("Local backup path cannot be empty.")
    base_dir_setting = (settings.backup_base_dir or "").strip()
    if base_dir_setting:
        base = Path(base_dir_setting).expanduser().resolve()
        candidate = Path(cleaned).expanduser()
        if not candidate.is_absolute():
            candidate = base / candidate
        resolved = candidate.resolve()
        if resolved != base and base not in resolved.parents:
            raise BackupTargetError(
                f"Local backup path must stay inside {base}."
            )
        return resolved
    return Path(cleaned).expanduser()


def local_test(cfg: LocalTargetConfig) -> str:
    directory = _resolve_local_dir(cfg.path)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".brewkeller_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Local backup directory write test failed (%s): %s", directory, exc)
        raise BackupTargetError(
            "Backup directory is not writable. Check folder permissions and path configuration."
        ) from exc
    return f"Directory is writable: {directory.resolve()}"


def local_upload_and_prune(
    cfg: LocalTargetConfig,
    filename: str,
    payload: bytes,
    retention_count: int,
) -> tuple[str, int]:
    if not is_valid_backup_filename(filename):
        raise BackupTargetError("Invalid backup filename.")
    directory = _resolve_local_dir(cfg.path)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        target_file = directory / filename
        tmp_file = directory / f".{filename}.tmp"
        tmp_file.write_bytes(payload)
        os.replace(tmp_file, target_file)
    except OSError as exc:
        logger.warning("Local backup write failed (%s): %s", directory, exc)
        raise BackupTargetError("Could not write local backup file. Check folder permissions and disk space.") from exc

    pruned = 0
    try:
        backups = sorted(
            [p for p in directory.iterdir() if p.is_file() and is_valid_backup_filename(p.name)],
            key=lambda p: p.name,
            reverse=True,
        )
        for old in backups[max(1, retention_count) :]:
            old.unlink(missing_ok=True)
            pruned += 1
    except OSError:
        pass

    return str(target_file.resolve()), pruned


def local_list_files(cfg: LocalTargetConfig) -> list[dict[str, Any]]:
    directory = _resolve_local_dir(cfg.path)
    if not directory.exists() or not directory.is_dir():
        return []
    files: list[dict[str, Any]] = []
    for entry in directory.iterdir():
        if entry.is_file() and is_valid_backup_filename(entry.name):
            stat = entry.stat()
            files.append(
                {
                    "filename": entry.name,
                    "size_bytes": stat.st_size,
                    "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                }
            )
    files.sort(key=lambda item: item["filename"], reverse=True)
    return files


def local_read_file(cfg: LocalTargetConfig, filename: str) -> bytes:
    if not is_valid_backup_filename(filename):
        raise BackupTargetError("Invalid backup filename.")
    directory = _resolve_local_dir(cfg.path).resolve()
    target = (directory / filename).resolve()
    if directory not in target.parents or not target.is_file():
        raise BackupTargetError("Backup file not found.")
    return target.read_bytes()


# ---------------------------------------------------------------------------
# 2. WebDAV Target (Nextcloud, ownCloud, Hetzner Storage Box, Synology, etc.)
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class WebDavTargetConfig:
    url: str
    username: str = ""
    password: str = ""
    remote_path: str = ""


def _webdav_auth_headers(cfg: WebDavTargetConfig) -> dict[str, str]:
    headers: dict[str, str] = {"User-Agent": "BrewKeller-Backup/1.0"}
    if cfg.username or cfg.password:
        raw = f"{cfg.username}:{cfg.password}".encode()
        headers["Authorization"] = f"Basic {base64.b64encode(raw).decode('ascii')}"
    return headers


def _webdav_base_url(cfg: WebDavTargetConfig) -> str:
    base = (cfg.url or "").strip().rstrip("/")
    if not base or not base.lower().startswith(("http://", "https://")):
        raise BackupTargetError("WebDAV URL must start with http:// or https://.")
    sub = (cfg.remote_path or "").strip().strip("/")
    if sub:
        encoded_sub = "/".join(urllib.parse.quote(seg, safe="") for seg in sub.split("/") if seg)
        return f"{base}/{encoded_sub}"
    return base


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Block cloud metadata / link-local / unspecified addresses while permitting self-hosted LAN NAS."""
    if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
        return True
    return str(ip_obj) in _BLOCKED_METADATA_HOSTS


def _validate_remote_url(url: str) -> urllib.parse.SplitResult:
    parsed = urllib.parse.urlsplit((url or "").strip())
    if parsed.scheme.lower() not in ("http", "https"):
        raise BackupTargetError("Target URL must start with http:// or https://.")
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise BackupTargetError("Target URL has no valid hostname.")
    if hostname in _BLOCKED_METADATA_HOSTS:
        raise BackupTargetError("Access to cloud metadata endpoints is blocked.")
    try:
        ip_obj = ipaddress.ip_address(hostname)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        if _is_blocked_ip(ip_obj):
            raise BackupTargetError("Target IP address is blocked for security reasons.")
    else:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
            for info in infos:
                addr_str = info[4][0]
                try:
                    resolved_ip = ipaddress.ip_address(addr_str)
                except ValueError:
                    continue
                if _is_blocked_ip(resolved_ip):
                    raise BackupTargetError("Target hostname resolves to a blocked address.")
        except OSError:
            # DNS resolution errors are surfaced cleanly by urlopen
            pass
    return parsed


class _SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Allow only same-origin redirects and re-validate target URLs to block SSRF / credential leaks."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        orig = urllib.parse.urlsplit(req.full_url)
        dest = _validate_remote_url(newurl)
        orig_port = orig.port or (443 if orig.scheme.lower() == "https" else 80)
        dest_port = dest.port or (443 if dest.scheme.lower() == "https" else 80)
        if (
            orig.scheme.lower() != dest.scheme.lower()
            or (orig.hostname or "").lower() != (dest.hostname or "").lower()
            or orig_port != dest_port
        ):
            raise BackupTargetError(
                "Cross-origin redirect blocked for security reasons."
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _http_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: int = DEFAULT_TIMEOUT_SEC,
) -> tuple[int, bytes]:
    _validate_remote_url(url)
    opener = urllib.request.build_opener(_SameOriginRedirectHandler())
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)  # noqa: S310 - scheme & SSRF validated above
    try:
        with opener.open(req, timeout=timeout) as resp:
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as exc:
        body = b""
        try:
            body = exc.read(512)
        except OSError:
            body = b""
        raw_snippet = body.decode("utf-8", errors="ignore")
        snippet = " ".join(_HTML_TAG_RE.sub(" ", raw_snippet).split())
        detail = f"HTTP {exc.code} {exc.reason}"
        if snippet:
            detail = f"{detail}: {snippet[:120]}"
        raise BackupTargetError(detail) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, BackupTargetError):
            raise exc.reason from exc
        logger.warning("Remote backup connection error (%s): %s", url, exc.reason)
        raise BackupTargetError("Connection failed. Check the target URL and network access.") from exc
    except TimeoutError as exc:
        raise BackupTargetError("Connection timed out.") from exc


def _webdav_ensure_remote_dir(cfg: WebDavTargetConfig) -> None:
    sub = (cfg.remote_path or "").strip().strip("/")
    if not sub:
        return
    base = cfg.url.strip().rstrip("/")
    headers = _webdav_auth_headers(cfg)
    current = base
    for seg in [s for s in sub.split("/") if s]:
        current = f"{current}/{urllib.parse.quote(seg, safe='')}"
        try:
            _http_request("MKCOL", current + "/", headers=headers)
        except BackupTargetError as exc:
            # 405 Method Not Allowed / 301 / 409 usually means collection already exists
            if not any(code in str(exc) for code in ("HTTP 405", "HTTP 301", "HTTP 302")):
                raise


def webdav_test(cfg: WebDavTargetConfig) -> str:
    url = _webdav_base_url(cfg)
    headers = _webdav_auth_headers(cfg)
    headers["Depth"] = "0"
    try:
        status, _ = _http_request("PROPFIND", url + "/", headers=headers)
        return f"WebDAV connection succeeded (HTTP {status})."
    except BackupTargetError as first_err:
        # Some servers require OPTIONS or don't have the optional subfolder created yet
        if cfg.remote_path.strip() and "HTTP 404" in str(first_err):
            root_headers = _webdav_auth_headers(cfg)
            root_headers["Depth"] = "0"
            status, _ = _http_request(
                "PROPFIND", cfg.url.strip().rstrip("/") + "/", headers=root_headers
            )
            return (
                f"WebDAV server reachable (HTTP {status}). "
                f"Subfolder '{cfg.remote_path.strip()}' will be created on the first backup."
            )
        raise


def _parse_webdav_filenames(xml_bytes: bytes) -> list[str]:
    names: set[str] = set()
    if _UNSAFE_XML_BYTES_RE.search(xml_bytes):
        return []
    try:
        root = ET.fromstring(xml_bytes)  # noqa: S314 - DOCTYPE/ENTITY declarations rejected above
    except ET.ParseError:
        return []
    for elem in root.iter():
        if elem.tag.lower().endswith("href") and elem.text:
            href_path = urllib.parse.unquote(urllib.parse.urlparse(elem.text.strip()).path)
            candidate = href_path.rstrip("/").rsplit("/", 1)[-1]
            if is_valid_backup_filename(candidate):
                names.add(candidate)
    return sorted(names, reverse=True)


def webdav_upload_and_prune(
    cfg: WebDavTargetConfig,
    filename: str,
    payload: bytes,
    retention_count: int,
) -> tuple[str, int]:
    if not is_valid_backup_filename(filename):
        raise BackupTargetError("Invalid backup filename.")
    _webdav_ensure_remote_dir(cfg)
    base_url = _webdav_base_url(cfg)
    file_url = f"{base_url}/{urllib.parse.quote(filename, safe='')}"
    headers = _webdav_auth_headers(cfg)
    headers["Content-Type"] = "application/gzip"
    _http_request("PUT", file_url, headers=headers, data=payload)

    pruned = 0
    try:
        prop_headers = _webdav_auth_headers(cfg)
        prop_headers["Depth"] = "1"
        _, xml_body = _http_request("PROPFIND", base_url + "/", headers=prop_headers)
        existing = _parse_webdav_filenames(xml_body)
        for old_name in existing[max(1, retention_count) :]:
            old_url = f"{base_url}/{urllib.parse.quote(old_name, safe='')}"
            _http_request("DELETE", old_url, headers=_webdav_auth_headers(cfg))
            pruned += 1
    except BackupTargetError:
        # Upload succeeded; don't fail the whole backup if server restricts PROPFIND/DELETE
        pass

    return file_url, pruned


# ---------------------------------------------------------------------------
# 3. S3-Compatible Target (AWS Signature Version 4, stdlib only)
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class S3TargetConfig:
    endpoint_url: str
    bucket: str
    region: str = "auto"
    prefix: str = "brewkeller-backups/"
    access_key_id: str = ""
    secret_access_key: str = ""
    path_style: bool = True


def _s3_sign_key(secret_key: str, date_stamp: str, region: str, service: str = "s3") -> bytes:
    k_date = hmac.new(f"AWS4{secret_key}".encode(), date_stamp.encode(), hashlib.sha256).digest()
    k_region = hmac.new(k_date, region.encode(), hashlib.sha256).digest()
    k_service = hmac.new(k_region, service.encode(), hashlib.sha256).digest()
    return hmac.new(k_service, b"aws4_request", hashlib.sha256).digest()


def _s3_validate(cfg: S3TargetConfig) -> tuple[str, str, str, str]:
    endpoint = (cfg.endpoint_url or "").strip().rstrip("/")
    bucket = (cfg.bucket or "").strip().strip("/")
    region = (cfg.region or "auto").strip() or "auto"
    if not endpoint or not endpoint.lower().startswith(("http://", "https://")):
        raise BackupTargetError("S3 endpoint must start with http:// or https://.")
    if not bucket:
        raise BackupTargetError("S3 bucket cannot be empty.")
    if not cfg.access_key_id.strip() or not cfg.secret_access_key.strip():
        raise BackupTargetError("S3 Access Key ID and Secret Access Key are required.")
    prefix = (cfg.prefix or "").strip().lstrip("/")
    if prefix and not prefix.endswith("/"):
        prefix = f"{prefix}/"
    return endpoint, bucket, region, prefix


def _s3_build_url(
    endpoint: str,
    bucket: str,
    object_key: str,
    *,
    path_style: bool,
    query_params: dict[str, str] | None = None,
) -> tuple[str, str, str, str]:
    parsed = urllib.parse.urlparse(endpoint)
    scheme = parsed.scheme
    netloc = parsed.netloc
    base_path = parsed.path.rstrip("/")

    encoded_key = urllib.parse.quote(object_key.lstrip("/"), safe="/-_.~")
    if path_style:
        host = netloc
        canonical_uri = f"{base_path}/{urllib.parse.quote(bucket, safe='-_.~')}"
        if encoded_key:
            canonical_uri = f"{canonical_uri}/{encoded_key}"
    else:
        host = f"{bucket}.{netloc}"
        canonical_uri = f"{base_path}/{encoded_key}" if encoded_key else f"{base_path}/"

    if not canonical_uri.startswith("/"):
        canonical_uri = "/" + canonical_uri

    canonical_qs = ""
    if query_params:
        pairs = sorted(
            (urllib.parse.quote(k, safe="-_.~"), urllib.parse.quote(v, safe="-_.~"))
            for k, v in query_params.items()
        )
        canonical_qs = "&".join(f"{k}={v}" for k, v in pairs)

    full_url = f"{scheme}://{host}{canonical_uri}"
    if canonical_qs:
        full_url = f"{full_url}?{canonical_qs}"
    return full_url, host, canonical_uri, canonical_qs


def _s3_signed_request(
    cfg: S3TargetConfig,
    method: str,
    object_key: str = "",
    *,
    query_params: dict[str, str] | None = None,
    payload: bytes = b"",
    content_type: str | None = None,
) -> tuple[int, bytes]:
    endpoint, bucket, region, _ = _s3_validate(cfg)
    full_url, host, canonical_uri, canonical_qs = _s3_build_url(
        endpoint,
        bucket,
        object_key,
        path_style=cfg.path_style,
        query_params=query_params,
    )

    now = datetime.now(tz=UTC)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload).hexdigest()

    canonical_headers_map = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        canonical_headers_map["content-type"] = content_type

    sorted_header_keys = sorted(canonical_headers_map)
    canonical_headers = "".join(f"{k}:{canonical_headers_map[k]}\n" for k in sorted_header_keys)
    signed_headers = ";".join(sorted_header_keys)

    canonical_request = (
        f"{method.upper()}\n{canonical_uri}\n{canonical_qs}\n"
        f"{canonical_headers}\n{signed_headers}\n{payload_hash}"
    )
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
    request_hash = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    string_to_sign = f"AWS4-HMAC-SHA256\n{amz_date}\n{credential_scope}\n{request_hash}"
    signing_key = _s3_sign_key(cfg.secret_access_key.strip(), date_stamp, region)
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    headers: dict[str, str] = {
        "Host": host,
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload_hash,
        "Authorization": (
            f"AWS4-HMAC-SHA256 Credential={cfg.access_key_id.strip()}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        ),
        "User-Agent": "BrewKeller-Backup/1.0",
    }
    if content_type:
        headers["Content-Type"] = content_type

    return _http_request(
        method.upper(),
        full_url,
        headers=headers,
        data=payload if method.upper() in ("PUT", "POST") else None,
    )


def _parse_s3_keys(xml_bytes: bytes) -> list[str]:
    keys: list[str] = []
    if _UNSAFE_XML_BYTES_RE.search(xml_bytes):
        return []
    try:
        root = ET.fromstring(xml_bytes)  # noqa: S314 - DOCTYPE/ENTITY declarations rejected above
    except ET.ParseError:
        return []
    for elem in root.iter():
        if elem.tag.lower().endswith("key") and elem.text:
            key = elem.text.strip()
            filename = key.rsplit("/", 1)[-1]
            if is_valid_backup_filename(filename):
                keys.append(key)
    keys.sort(key=lambda k: k.rsplit("/", 1)[-1], reverse=True)
    return keys


def s3_test(cfg: S3TargetConfig) -> str:
    _, bucket, _, prefix = _s3_validate(cfg)
    params = {"list-type": "2", "max-keys": "1"}
    if prefix:
        params["prefix"] = prefix
    status, _ = _s3_signed_request(cfg, "GET", "", query_params=params)
    return f"S3 bucket '{bucket}' reachable and credentials valid (HTTP {status})."


def s3_upload_and_prune(
    cfg: S3TargetConfig,
    filename: str,
    payload: bytes,
    retention_count: int,
) -> tuple[str, int]:
    if not is_valid_backup_filename(filename):
        raise BackupTargetError("Invalid backup filename.")
    _, bucket, _, prefix = _s3_validate(cfg)
    object_key = f"{prefix}{filename}"
    _s3_signed_request(
        cfg,
        "PUT",
        object_key,
        payload=payload,
        content_type="application/gzip",
    )

    pruned = 0
    try:
        params = {"list-type": "2", "max-keys": "1000"}
        if prefix:
            params["prefix"] = prefix
        _, xml_body = _s3_signed_request(cfg, "GET", "", query_params=params)
        existing_keys = _parse_s3_keys(xml_body)
        for old_key in existing_keys[max(1, retention_count) :]:
            _s3_signed_request(cfg, "DELETE", old_key)
            pruned += 1
    except BackupTargetError:
        pass

    return f"s3://{bucket}/{object_key}", pruned
