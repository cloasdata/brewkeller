#!/usr/bin/env python3
"""Verify that BrewKeller version metadata is consistent across backend, frontend, and release tags."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$")


def read_config_version() -> str:
    text = (ROOT / "backend" / "src" / "brewkeller" / "config.py").read_text(encoding="utf-8")
    match = re.search(r'app_version:\s*str\s*=\s*"([^"]+)"', text)
    if not match:
        raise RuntimeError("Could not find app_version in backend/src/brewkeller/config.py")
    return match.group(1)


def read_pyproject_version() -> str:
    text = (ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, flags=re.MULTILINE)
    if not match:
        raise RuntimeError("Could not find version in backend/pyproject.toml")
    return match.group(1)


def read_frontend_version() -> str:
    data = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    version = data.get("version")
    if not isinstance(version, str) or not version:
        raise RuntimeError("Could not find version in frontend/package.json")
    return version


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify BrewKeller version parity.")
    parser.add_argument(
        "--tag",
        default="",
        help="Optional Git tag (for example v0.4.0) to compare against repository version files.",
    )
    args = parser.parse_args()

    versions = {
        "backend/src/brewkeller/config.py": read_config_version(),
        "backend/pyproject.toml": read_pyproject_version(),
        "frontend/package.json": read_frontend_version(),
    }

    unique = set(versions.values())
    if len(unique) != 1:
        print("Version mismatch detected:", file=sys.stderr)
        for path, ver in versions.items():
            print(f"  {path}: {ver}", file=sys.stderr)
        return 1

    resolved = next(iter(unique))
    if not SEMVER_RE.match(resolved):
        print(f"Version '{resolved}' is not valid SemVer (X.Y.Z).", file=sys.stderr)
        return 1

    if args.tag:
        tag_raw = args.tag.strip()
        if not tag_raw.startswith("v"):
            print(f"Release tag '{tag_raw}' must start with 'v' (for example v{resolved}).", file=sys.stderr)
            return 1
        tag_version = tag_raw[1:]
        if not SEMVER_RE.match(tag_version):
            print(f"Release tag '{tag_raw}' is not valid SemVer.", file=sys.stderr)
            return 1
        if tag_version != resolved:
            print(
                f"Release tag '{tag_raw}' does not match repository version '{resolved}'.",
                file=sys.stderr,
            )
            return 1

    print(f"Version check passed: {resolved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
