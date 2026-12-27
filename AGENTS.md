# BrewKeller: Agent & Contributor Guide

This file is the canonical engineering reference for human contributors and AI coding agents working on **BrewKeller**.

## 1. Architecture Overview

BrewKeller is a self-hosted Client/Server brewing workbench built as a monorepo:

- **Backend (`backend/src/brewkeller/`):** Python 3.11+, [Litestar](https://litestar.dev/), SQLAlchemy 2.0 Async, Pydantic v2, Alembic.
  - **Database-agnostic by design:** Must work identically on **SQLite (`aiosqlite`)**, **PostgreSQL (`asyncpg`)**, and **MariaDB/MySQL (`aiomysql`)**. Never use dialect-specific SQL or column types when portable SQLAlchemy constructs exist.
  - **Normalized core domain:** `Recipe` (reusable, lockable 1:N template) → `Brew` (numbered batch with snapshots, live brew-day measurements, fermentation readings, and public QR token).
- **Frontend (`frontend/src/`):** React 19, TypeScript (strict), Vite 6, Tailwind CSS v4, TanStack Query, Recharts, `qrcode.react`.
  - **Bilingual UI (DE / EN):** All user-facing UI text uses `useI18n()` (`dict` + `tr("Deutsch", "English")`).
  - **5 Live Color Palettes + Dark Mode:** Controlled via CSS custom properties on `html[data-palette="..."]` (`mono` default, `copper`, `nordic`, `bordeaux`, `sage`) and `html.dark`.
- **Single-Container Production Delivery:** Multi-stage `Dockerfile` builds `frontend/dist` and serves it inline (`content_disposition_type="inline"`) from Litestar via `BREWKELLER_STATIC_DIR=/app/static`.

## 2. Repository Map

```text
backend/src/brewkeller/
├── api/          # Litestar Controllers (recipes, brews, ingredients, equipment, calendar, crm, tastings, public, auth, mcp, system, dashboard, health)
├── db/           # Async engine/session factory, DeclarativeBase, optional demo seeding
├── models/       # SQLAlchemy 2.0 ORM models
├── schemas/      # Pydantic v2 request/response DTOs
├── services/     # Pure brewing physics (brewing_math.py), brewing_review.py, calculation_service.py, recipe/brew/dashboard services
├── config.py     # Pydantic Settings (BREWKELLER_* env vars with legacy BREWFORGE_* fallback)
├── main.py       # App factory, auth middleware, SPA static handler
└── security.py   # scrypt password hashing + HS256 JWT helpers

frontend/src/
├── api/          # Typed fetch wrapper (client.ts), TypeScript interfaces (types.ts), TanStack Query hooks (hooks.ts)
├── components/   # Layout.tsx, SetupWizardModal.tsx, ui/primitives.tsx, workspace/* tabs
├── context/      # AuthContext, I18nContext (DE/EN), PwaContext, ThemeContext (Light/Dark + 5 palettes)
├── i18n/         # de.ts, en.ts
├── pages/        # Route-level pages (including public /p/:token and /t/:token)
└── utils/        # brewing.ts (EBC hex, locale-aware formatNum/formatDate), image.ts (client-side resize to Data URL)
```

## 3. Non-Negotiable Engineering Invariants

1. **English Code, Bilingual UI:**
   - All source code, identifiers, comments, docstrings, OpenAPI tags, scripts, and docs MUST be written in **English**.
   - All React UI text MUST support both German and English via `useI18n()` (`dict` + `tr(de, en)`).
   - Keep existing API JSON field names and enum string literals backwards-compatible unless doing a planned migration.
2. **Database Agnosticism & Production Data Preservation:**
   - All models inherit from `Base` (`backend/src/brewkeller/db/base.py`).
   - Avoid SQLite-only or Postgres-only SQL functions. Check that new schemas work with both `sqlite+aiosqlite` and `postgresql+asyncpg` (covered automatically by CI).
   - **Live production databases exist:** Never drop/reset user data on upgrade. Every new column or table MUST include a portable, idempotent incremental migration in `backend/src/brewkeller/db/session.py` (`_ensure_incremental_columns`) with safe defaults and coverage in `backend/tests/test_migrations.py`.
3. **Brewing Physics Integrity (`services/brewing_math.py`):**
   - Preserve dual calculation modes: `target_og` ↔ `free_grain` and `target_ibu` ↔ `grams` (with automatic value carry-over on mode switches).
   - Underlet water (`underlet_water_l`) acts as negative sparge water in mash/sparge balance.
   - Whirlpool hops account for stand time and temperature isomerization (`whirlpool_temp_c`).
   - Every math change MUST include unit tests in `backend/tests/test_brewing_math.py`.
4. **Security & Privacy Guarantees:**
   - **Public Beer Profiles (`/api/public/brews/{token}`, `/p/:token`)** MUST NEVER expose grain bills, hop weights, schedules, or costs.
   - **Blind Tastings (`/api/public/tastings/{token}`, `/t/:token`)** MUST NEVER leak beer names or brew numbers while `is_blind=True` and `is_revealed=False`.
   - **Locked Recipes (`is_locked=True`)** reject mutations with HTTP `423 Locked` (except unlocking via `{"is_locked": false}`).
   - **MCP Endpoint (`/mcp`)** stays disabled by default (`AppSettings.mcp_enabled=False` → `403 Forbidden`) until explicitly enabled by the user.
5. **Theming & Printing:**
   - Primary buttons and active sidebar items MUST use palette CSS variables (`var(--bk-primary)`, `var(--bk-primary-fg)`, `var(--bk-sidebar-*)`). Never hardcode brand colors.
   - Always pair light-mode text/backgrounds with readable `dark:` classes.
   - Printable routes (`/sude/:id/bericht`, `/sude/:id/steckbrief`, `/verkostungen/:id/zettel`) must stay high-contrast light-on-white under `@media print` and hide interactive controls with `print:hidden`.
6. **Mobile-First & Responsive Parity (Portrait & Landscape):**
   - Every new or updated view MUST work without unintended horizontal page overflow on smartphone portrait (`360–430 px`) and landscape (`667–932 × 360–430 px`) viewports.
   - Keep the persistent desktop sidebar at `lg:` (`1024 px`) and above. Below `lg:`, use the mobile top bar and slide-over drawer.
   - Pair multi-column data or editor tables with mobile card layouts (`md:hidden` or `lg:hidden`) so users do not scroll sideways to read or edit rows.
   - Use responsive widths (`w-full sm:w-...`), `min-w-0` on flex/grid containers, and `max-h-[92dvh]` scrollable modal bodies so landscape phones never clip actions.
   - Reserve drag-and-drop side palettes for wide desktop viewports (`xl:`) and keep them collapsible. Every action must remain reachable via direct buttons on touch screens.
   - Keep form inputs at `text-base sm:text-sm` to prevent mobile browser zoom on focus and maintain comfortable touch targets.

## 4. Development & Verification Commands

Run all four checks before opening a Pull Request:

```bash
# 1. Version parity check
python scripts/check_version.py

# 2. Backend linting (must pass with 0 errors)
ruff check backend/src backend/tests

# 3. Backend unit & API tests (SQLite in-memory)
pytest backend -v

# 4. Frontend strict TypeScript check & production build
npm --prefix frontend run build
```

Local dev launcher:
- Windows: `.\start.ps1`
- Linux / macOS: `./start.sh`

GitHub Actions CI (`.github/workflows/ci.yml`) runs `backend`, `frontend`, and a full `docker` build + live smoke test against both **SQLite** and **PostgreSQL 16**.

## 5. Git, Branching & Release Rules (GitHub Flow)

1. **Protected `main` Branch (No Direct Pushes):**
   - Never commit or push directly to `main`.
   - Create a short-lived branch from `main` using a clear prefix (`feat/<slug>`, `fix/<slug>`, `docs/<slug>`, `refactor/<slug>`, or `chore/<slug>`).
   - Open a Pull Request into `main` and merge only after all CI checks (`backend`, `frontend`, `docker`) pass.
2. **Commits & Repository Hygiene:**
   - Never commit `.env`, `*.sqlite3`, `.venv/`, `node_modules/`, or `frontend/dist/`.
   - Use specific Conventional Commits in English (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`). Do not use generic messages like `Update BrewKeller`.
   - Update `CHANGELOG.md` (`[Unreleased]`) for user-visible changes, and update `docs/DEPLOYMENT.md` or `README.md` whenever adding environment variables (`BREWKELLER_*`) or deployment requirements.
3. **GitHub Releases as Primary Distribution Source:**
   - Users install and update from GitHub Release tags (`vX.Y.Z`) by default (`BREWKELLER_UPDATE_CHANNEL=release`). Tracking `main` (`BREWKELLER_UPDATE_CHANNEL=main`) is opt-in.
   - To publish a release:
     1. Bump the version consistently in `backend/src/brewkeller/config.py`, `backend/pyproject.toml`, and `frontend/package.json`.
     2. Move entries from `[Unreleased]` to `[X.Y.Z]` in `CHANGELOG.md` and run `python scripts/check_version.py`.
     3. Merge the release-prep PR into `main` with green CI.
     4. Create and push an annotated SemVer tag on `main`: `git tag -a vX.Y.Z -m "Release vX.Y.Z" && git push origin vX.Y.Z`.
   - The release workflow verifies that the tag is on `main`, matches all version files, passes tests, builds the Windows Portable ZIP, and publishes the GitHub Release.
4. **Copy-Paste Git Handoff Instructions:**
   - Whenever code changes remain uncommitted at the end of a task, always include a step-by-step Git handoff section with ready-to-copy PowerShell code blocks.
   - Cover branch creation (`feat/...`, `fix/...`, etc.), status check, staging, a concrete Conventional Commit message, pushing to `origin`, opening a Pull Request, and cleaning up locally after merge.

## 6. Copy & Technical Writing Rules (ASD-STE100 & Anti-Slop)

All documentation, UI strings, backend messages, and scripts MUST follow these five rules:

1. **Verifiable Facts Only (No Hardcoded Claims or Absolutes):**
   - Never hardcode unverified product claims (such as static allergen/ingredient lists or "unfiltered"), absolute promises ("zero data loss", "never overwritten"), or OS-specific dev commands in production error messages.
   - Derive public beer profile ingredients dynamically from actual brew ingredients without exposing weights, percentages, or recipe secrets.
2. **Strict Language Boundaries & Full Bilingual Parity:**
   - Keep backend code, OpenAPI metadata, MCP schemas, `.env.example`, and scripts in English.
   - Localize every user-facing string in both German and English (`useI18n()`, bilingual backend fields, or frontend enum maps). Never expose untranslated German acronyms (`SHA`, `T`), raw backend enums (`success`, `Basismalz`), or raw Python exceptions to end users.
3. **One Canonical Term per Concept:**
   - Use one fixed term across UI, backend, and docs: `Sud`/`Brew` (reserve `Batch Volume` for volume only), `Brauanlage`/`Equipment`, `Braumeister`/`Master Brewer`, `Peilhilfe`/`Dipstick`, `Anmelden`/`Sign in`, `Seitenleiste`/`Sidebar`, `Einrichtungsassistent`/`Setup Wizard`, `Wiederherstellen`/`Restore`.
   - Use direct `du` in German UI text and active imperative in English.
4. **ASD-STE100 Clarity (Short Active Sentences, No Semicolons):**
   - Keep procedural sentences at or under 20 words (one action per sentence) and descriptive sentences at or under 25 words.
   - Prefer active voice, split clauses with periods instead of semicolons (`;`), avoid noun stacks longer than three words, and spell out ambiguous abbreviations (`T`, `ca.`, `ggf.`, `Pkg`, `WCF`).
5. **Anti-Slop Hygiene (No Em Dashes, Buzzwords, Shouting, or Filler):**
   - Do not use em dashes (`—`), ALL-CAPS emphasis, exclamation marks on neutral notices, generic CTAs (`Get Started`), decorative emojis/arrows in controls (`✨`, `→`), straw-man setups, or empty AI vocabulary (`modern`, `seamless`, `cleanly`, metaphorical `unlock`, `showcase`, `ideal`).
   - Preserve authentic brewing terminology and specific technical detail instead of over-sterilizing copy.
