# Changelog

All notable changes to BrewKeller are documented in this file.

This project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.5.0] - 2026-12-29

### Added
- Automated GitHub Actions security job (`ruff --select S` SAST, `pip-audit`, and `npm audit --omit=dev --audit-level=high`) with weekly scheduled runs, plus non-root UID and security header assertions in the Docker smoke test.
- Bavarian Beer Calendar template (`GET /api/calendar/templates`, `POST /api/calendar/templates/{template_id}/apply`, and `CalendarTemplateModal` in Brew Calendar) with 12 seasonal Bavarian beer styles across the year, automatic movable-feast calculation (Carnival, Easter, Pentecost, Oktoberfest, Kirchweih), brew-window previews, duplicate detection, and automatic recipe matching.
- Supplier search URL templates (`search_url_template`), default supplier fallback (`is_default`), shop presets (including Braupartner, Hobbybrauerversand, Braumarkt, Brouwland, brauen.de, MashCamp, Hopfen der Welt, Hopfenhandel Resch, and Brau- und Rauchshop), and Braupartner as a preconfigured demo supplier.
- Ingredient procurement and storage metadata (`supplier_sku`, `product_url`, `storage_location`, `lot_number`, `best_before_date`, `received_date`, and malt milling form `malt_form`) with best-before status badges, filtering, and direct shop links.
- Shopping List and Goods Receipt Inspection workflow (`/einkaufsliste` and `/api/procurement/*`) aggregating empty, low, expiring, and recipe/brew shortages grouped by supplier, with delivery inspection checkpoints and automatic stock and master-data updates.
- Abstract, printer-agnostic ingredient label format (`IngredientLabelDocument`, schema v1.0) with QR codes, JSON export for future printer plugins, and a neutral print view (`/rohstoffe/etiketten`).
- SSRF-safe, user-initiated product URL lookup (`POST /api/procurement/product-lookup` and ingredient modal import) with Braupartner `JSON-LD` and brewing-spec parsing plus generic `schema.org/Product` fallback.
- Extensible label printer plugin architecture (`GET /api/procurement/label-plugins`, `POST /api/procurement/labels/export`, Python entry-point discovery `brewkeller.label_plugins`) with built-in plugins for A4 label sheets (2×4, 2×5, 3×7), 62 mm thermal roll (Brother QL / Dymo), Zebra ZPL II (203/300 DPI with native QR), Brother P-touch / mail-merge CSV, and Label JSON v1.0.
- MaischeMalzundMehr (MMuM JSON) and BeerXML 1.0 recipe import and export (`GET /api/recipes/{id}/export?format=brewkeller|mmum|beerxml`, `POST /api/recipes/import-file`, automatic format detection, XXE protection, and multi-format UI controls in Recipes and Recipe Detail).

### Security
- Prevented ReDoS in product URL lookup parsing by capping extracted specification text and bounding regular-expression quantifiers (`product_lookup.py`).
- Blocked empty and account-wiping backup restores when user accounts exist, requiring at least one Master Brewer account in the snapshot (`backup_service.py`).
- Hardened recipe JSON, MMuM, and BeerXML imports against non-finite numbers (`NaN`/`Infinity`), integer overflow, oversized lists, invalid image data URLs (such as `image/svg+xml`), and raw exception leakage (`recipe_exchange.py`, `recipe_service.py`, `api/recipes.py`).
- Neutralized CSV formula injection in the label mail-merge exporter by prefixing formula-triggering cells (`label_plugins.py`).
- Upgraded all GitHub Actions workflow actions to Node 24 major versions (`v7` / `v3`).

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
