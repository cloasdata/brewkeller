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
            "Bild-URL / Data-URL ist zu groß (maximal ca. 1,5 MB zulässig)."
        )
    lower = cleaned.lower()
    if lower.startswith(("http://", "https://")):
        if len(cleaned) > 2048:
            raise ValueError("Externe Bild-URL darf maximal 2048 Zeichen lang sein.")
        return cleaned
    if lower.startswith("data:"):
        if not _ALLOWED_IMAGE_DATA_URL_RE.match(cleaned):
            raise ValueError(
                "Nur Raster-Bilder (JPEG, PNG, WebP, GIF) als Base64 Data-URL sind zulässig."
            )
        return cleaned
    raise ValueError("Bild-URL muss mit http://, https:// oder data:image/... beginnen.")
