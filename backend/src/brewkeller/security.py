"""Secure password hashing (scrypt), JWT token logic (HS256), secret encryption & login rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from collections import deque
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from brewkeller.config import settings

logger = logging.getLogger(__name__)

MIN_SECRET_KEY_LENGTH = 32
KNOWN_INSECURE_SECRETS = frozenset(
    {
        "brewkeller-dev-secret-change-in-production-please",
        "change-me-in-production-to-a-long-random-secret",
        "bitte-durch-ein-langes-zufaelliges-geheimnis-ersetzen",
        "replace-with-a-random-string",
        "dev",
        "secret",
        "changeme",
    }
)

_active_secret_key: str = ""
_dummy_password_hash: str | None = None


def is_insecure_secret_key(secret: str) -> bool:
    """Return True if the provided secret key is empty, too short, or a known public placeholder."""
    cleaned = (secret or "").strip()
    if len(cleaned) < MIN_SECRET_KEY_LENGTH:
        return True
    return cleaned.lower() in KNOWN_INSECURE_SECRETS


def set_active_secret_key(secret: str) -> None:
    global _active_secret_key
    _active_secret_key = secret


def get_active_secret_key() -> str:
    """Return the active runtime secret key, lazily generating a strong ephemeral one if unset."""
    global _active_secret_key
    if _active_secret_key:
        return _active_secret_key
    configured = (settings.secret_key or "").strip()
    if configured:
        return configured
    _active_secret_key = secrets.token_hex(32)
    return _active_secret_key


def _secret_key_storage_path(database_url: str) -> Path | None:
    """Locate a writable persistent path for an auto-generated secret key, if available."""
    try:
        parsed = make_url(database_url)
        if parsed.get_backend_name() == "sqlite" and parsed.database not in (None, "", ":memory:"):
            db_path = Path(parsed.database)
            parent = db_path.parent
            if parent.exists() or parent != Path():
                return parent / ".brewkeller_secret_key"
    except (ArgumentError, ValueError, TypeError) as exc:
        logger.debug("Could not derive SQLite directory from database_url: %s", exc)

    data_dir = Path("/data")
    if data_dir.is_dir() and os.access(data_dir, os.W_OK):
        return data_dir / ".brewkeller_secret_key"
    return None


def resolve_runtime_secret_key(
    configured_secret: str | None = None,
    *,
    database_url: str | None = None,
    auth_enabled: bool = True,
) -> str:
    """Validate or auto-generate & persist a strong runtime secret key.

    Refuses known default placeholders or short keys when authentication is enabled.
    When no key is configured, loads or creates a 256-bit random key in the data directory.
    """
    raw = (configured_secret if configured_secret is not None else settings.secret_key).strip()
    db_url = database_url or settings.database_url

    if raw:
        if auth_enabled and is_insecure_secret_key(raw):
            raise RuntimeError(
                "BREWKELLER_SECRET_KEY is insecure (known default placeholder or shorter than "
                f"{MIN_SECRET_KEY_LENGTH} characters). Set a strong random secret (e.g. "
                "`openssl rand -hex 32`) or leave it unset to auto-generate a persisted key."
            )
        set_active_secret_key(raw)
        return raw

    # No explicit secret configured: try persistent key file next to SQLite DB or in /data
    storage_path = _secret_key_storage_path(db_url)
    if storage_path is not None:
        try:
            if storage_path.is_file():
                existing = storage_path.read_text(encoding="utf-8").strip()
                if not is_insecure_secret_key(existing):
                    set_active_secret_key(existing)
                    return existing
            generated = secrets.token_hex(32)
            storage_path.parent.mkdir(parents=True, exist_ok=True)
            storage_path.write_text(generated + "\n", encoding="utf-8")
            try:
                os.chmod(storage_path, 0o600)
            except OSError:
                pass
            logger.info("Generated and persisted random BrewKeller secret key at %s", storage_path)
            set_active_secret_key(generated)
            return generated
        except OSError as exc:
            logger.warning("Could not persist auto-generated secret key at %s: %s", storage_path, exc)

    if ":memory:" in db_url or not auth_enabled:
        ephemeral = secrets.token_hex(32)
        set_active_secret_key(ephemeral)
        return ephemeral

    raise RuntimeError(
        "BREWKELLER_SECRET_KEY is not set and no writable data directory is available to persist "
        "an auto-generated secret. Please set BREWKELLER_SECRET_KEY to a random string (>= 32 chars)."
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_b64, dk_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64.encode())
        expected = base64.b64decode(dk_b64.encode())
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def verify_dummy_password(password: str) -> None:
    """Burn equivalent scrypt CPU time for unknown usernames to prevent timing enumeration."""
    global _dummy_password_hash
    if _dummy_password_hash is None:
        _dummy_password_hash = hash_password(secrets.token_urlsafe(24))
    verify_password(password, _dummy_password_hash)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def create_access_token(
    user_id: int,
    username: str,
    is_admin: bool = True,
    role: str = "braumeister",
    secret_key: str | None = None,
    expire_hours: int | None = None,
    token_version: int = 1,
) -> str:
    key = (secret_key or get_active_secret_key()).encode("utf-8")
    now = int(time.time())
    exp = now + (expire_hours or settings.token_expire_hours) * 3600
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url_encode(
        json.dumps(
            {
                "sub": str(user_id),
                "username": username,
                "is_admin": is_admin,
                "role": role,
                "ver": int(token_version),
                "iat": now,
                "exp": exp,
            },
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = _b64url_encode(hmac.new(key, signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def decode_access_token(token: str, secret_key: str | None = None) -> dict[str, Any] | None:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts
        key = (secret_key or get_active_secret_key()).encode("utf-8")
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = _b64url_encode(hmac.new(key, signing_input, hashlib.sha256).digest())
        if not hmac.compare_digest(sig_b64, expected_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except (ValueError, TypeError, json.JSONDecodeError):
        return None


def _derive_subkey(secret: str, purpose: bytes) -> bytes:
    return hmac.new(secret.encode("utf-8"), purpose, hashlib.sha256).digest()


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    chunks: list[bytes] = []
    counter = 0
    produced = 0
    while produced < length:
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(4, "big")).digest()
        chunks.append(block)
        produced += len(block)
        counter += 1
    return b"".join(chunks)[:length]


def encrypt_secret(plaintext: str, secret_key: str | None = None) -> str:
    """Encrypt a secret string for at-rest DB storage (Encrypt-then-MAC, stdlib only)."""
    if not plaintext:
        return ""
    key_material = secret_key or get_active_secret_key()
    enc_key = _derive_subkey(key_material, b"brewkeller-secret-enc-v1")
    mac_key = _derive_subkey(key_material, b"brewkeller-secret-mac-v1")
    nonce = secrets.token_bytes(16)
    plain_bytes = plaintext.encode("utf-8")
    stream = _keystream(enc_key, nonce, len(plain_bytes))
    ciphertext = bytes(a ^ b for a, b in zip(plain_bytes, stream, strict=True))
    mac = hmac.new(mac_key, b"enc1" + nonce + ciphertext, hashlib.sha256).digest()
    return f"enc1${_b64url_encode(nonce)}${_b64url_encode(ciphertext)}${_b64url_encode(mac)}"


def decrypt_secret(stored: str, secret_key: str | None = None) -> str:
    """Decrypt a secret previously created by `encrypt_secret`. Returns '' on empty/invalid input."""
    if not stored:
        return ""
    try:
        scheme, nonce_b64, ct_b64, mac_b64 = stored.split("$", 3)
        if scheme != "enc1":
            return ""
        nonce = _b64url_decode(nonce_b64)
        ciphertext = _b64url_decode(ct_b64)
        mac = _b64url_decode(mac_b64)
        key_material = secret_key or get_active_secret_key()
        enc_key = _derive_subkey(key_material, b"brewkeller-secret-enc-v1")
        mac_key = _derive_subkey(key_material, b"brewkeller-secret-mac-v1")
        expected_mac = hmac.new(mac_key, b"enc1" + nonce + ciphertext, hashlib.sha256).digest()
        if not hmac.compare_digest(mac, expected_mac):
            return ""
        stream = _keystream(enc_key, nonce, len(ciphertext))
        plain_bytes = bytes(a ^ b for a, b in zip(ciphertext, stream, strict=True))
        return plain_bytes.decode("utf-8")
    except (ValueError, TypeError, UnicodeDecodeError):
        return ""


class LoginRateLimiter:
    """Bounded in-memory brute-force protection for /api/auth/login."""

    MAX_TRACKED_KEYS = 4096

    def __init__(
        self,
        max_per_account: int = 8,
        max_per_ip: int = 25,
        window_seconds: int = 15 * 60,
    ) -> None:
        self.max_per_account = max_per_account
        self.max_per_ip = max_per_ip
        self.window_seconds = window_seconds
        self._account_failures: dict[tuple[str, str], deque[float]] = {}
        self._ip_failures: dict[str, deque[float]] = {}

    def reset(self) -> None:
        self._account_failures.clear()
        self._ip_failures.clear()

    def _evict_if_full(self, store: dict[Any, deque[float]], now: float) -> None:
        if len(store) < self.MAX_TRACKED_KEYS:
            return
        cutoff = now - self.window_seconds
        stale = [k for k, q in store.items() if not q or q[-1] < cutoff]
        for k in stale:
            store.pop(k, None)
        while len(store) >= self.MAX_TRACKED_KEYS:
            store.pop(next(iter(store)))

    def _prune_deque(self, store: dict[Any, deque[float]], key: Any, now: float) -> deque[float] | None:
        q = store.get(key)
        if q is None:
            return None
        cutoff = now - self.window_seconds
        while q and q[0] < cutoff:
            q.popleft()
        if not q:
            store.pop(key, None)
            return None
        return q

    def check_retry_after(self, client_ip: str, username: str) -> int:
        """Return seconds to wait if rate-limited, or 0 if allowed."""
        now = time.monotonic()
        acc_q = self._prune_deque(self._account_failures, (client_ip, username), now)
        if acc_q is not None and len(acc_q) >= self.max_per_account:
            return max(1, int(acc_q[0] + self.window_seconds - now) + 1)
        ip_q = self._prune_deque(self._ip_failures, client_ip, now)
        if ip_q is not None and len(ip_q) >= self.max_per_ip:
            return max(1, int(ip_q[0] + self.window_seconds - now) + 1)
        return 0

    def record_failure(self, client_ip: str, username: str) -> None:
        now = time.monotonic()
        self._evict_if_full(self._account_failures, now)
        self._evict_if_full(self._ip_failures, now)
        self._account_failures.setdefault((client_ip, username), deque()).append(now)
        self._ip_failures.setdefault(client_ip, deque()).append(now)

    def clear_account(self, client_ip: str, username: str) -> None:
        self._account_failures.pop((client_ip, username), None)


login_limiter = LoginRateLimiter()
