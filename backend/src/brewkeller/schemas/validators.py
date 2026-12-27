"""Shared security-oriented Pydantic validators for BrewKeller schemas."""

from __future__ import annotations

import re

MAX_IMAGE_DATA_URL_LEN = 2_000_000  # ~1.5 MB decoded image max

_ALLOWED_IMAGE_DATA_URL_RE = re.compile(
    r"^data:image/(?:jpeg|jpg|png|webp|gif);base64,[A-Za-z0-9+/=\s]+$",
    re.IGNORECASE,
)


def validate_image_url(value: str | None) -> str | None:
    """Validate label/logo image URLs: allow empty, http(s) URL, or bounded raster Data URL."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return ""
    if len(cleaned) > MAX_IMAGE_DATA_URL_LEN:
        raise ValueError(
            "Image URL or Data URL is too large (maximum about 1.5 MB)."
        )
    lower = cleaned.lower()
    if lower.startswith(("http://", "https://")):
        if len(cleaned) > 2048:
            raise ValueError("External image URL must be 2048 characters or fewer.")
        return cleaned
    if lower.startswith("data:"):
        if not _ALLOWED_IMAGE_DATA_URL_RE.match(cleaned):
            raise ValueError(
                "Only JPEG, PNG, WebP, or GIF Base64 Data URLs are allowed."
            )
        return cleaned
    raise ValueError("Image URL must start with http://, https://, or data:image/.")


def validate_http_url(value: str | None) -> str | None:
    """Validate optional external web URLs: allow empty string or http(s) URL."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return ""
    lower = cleaned.lower()
    if not lower.startswith(("http://", "https://")):
        raise ValueError("URL must start with http:// or https://.")
    if len(cleaned) > 500:
        raise ValueError("URL must be 500 characters or fewer.")
    return cleaned
