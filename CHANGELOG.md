# Changelog

All notable changes to BrewKeller are documented in this file.

This project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.4.0] - 2026-12-26

### Added
- Release-first update channel (`BREWKELLER_UPDATE_CHANNEL=release`) in `deploy.sh` and `deploy.ps1` with optional `main` tracking, explicit tag pinning/rollback, automatic pre-update database backups, and post-update health checks.
- Version consistency check (`scripts/check_version.py`), pull request template, and release workflow checks for GitHub Flow on `main`.
- Configurable automated backups (local, WebDAV, and S3-compatible targets) with backup settings UI and encrypted target credentials.
- Interactive Gantt timeline view in the Brew Calendar and expanded event planning workflows.
- Expanded security hardening, including host validation, backup path controls, token revocation checks, and dedicated security test coverage.

### Changed
- Aligned version metadata across backend config, `backend/pyproject.toml`, and `frontend/package.json`.
- Updated `deploy.ps1 -Mode push` to block direct pushes to `main` and push only from feature branches with explicit commit messages.
- Improved brewing math, brewing review checks, water treatment calculations, and mobile/print layouts.

## [0.3.0] - 2026-12-22

### Added
- Windows Portable ZIP build with embedded Python and system tray launcher (`packaging/windows/`).
- Automated GitHub Release workflow for Windows Portable ZIP packages on `v*` tags.
- BrewKeller branding, logo, favicon, and refreshed documentation screenshots.
- In-place VPS and local Docker migration path from legacy BrewForge deployments.
