# Changelog

All notable changes to BrewKeller are documented in this file.

This project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed
- Replaced the crowded mobile top navigation with a slide-over drawer below `1024px` (`lg:`), keeping full content width on portrait and landscape smartphones and adding mobile sign-out access.
- Fixed horizontal viewport overflow caused by browser default `<fieldset>` minimum widths and fixed-width filter inputs.
- Added responsive card layouts for malt and hop editors, water treatment rows, recent brews, ingredients, tastings, CRM orders, and user management on small viewports.
- Made the drag-and-drop ingredient palette desktop-only (`xl:`) and collapsible so editors use the full width by default.
- Improved Brew Calendar mobile usability with a sticky timeline label column and a tappable daily agenda in monthly view.
- Made modals, the Setup Wizard, and the Brew Sheet screen preview fit portrait and landscape smartphone viewports while preserving A4 print layouts.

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
