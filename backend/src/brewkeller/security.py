"""Secure password hashing (scrypt) and JWT token logic (HS256) without native dependencies."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from brewkeller.config import settings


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
) -> str:
    key = (secret_key or settings.secret_key).encode("utf-8")
    exp = int(time.time()) + (expire_hours or settings.token_expire_hours) * 3600
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url_encode(
        json.dumps(
            {
                "sub": str(user_id),
                "username": username,
                "is_admin": is_admin,
                "role": role,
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
        key = (secret_key or settings.secret_key).encode("utf-8")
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
    key_material = secret_key or settings.secret_key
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
        key_material = secret_key or settings.secret_key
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
