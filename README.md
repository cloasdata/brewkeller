# BrewKeller

<p align="center">
  <img src="frontend/public/brewkeller-logo.jpg" alt="BrewKeller Logo" width="120" style="border-radius: 20px;" />
</p>

<p align="center">
  <strong>Self-hosted brewing workbench for homebrewers, brew clubs, and nanobreweries.</strong><br/>
  Client/Server architecture inspired by <a href="https://kleiner-brauhelfer.de/">Kleiner Brauhelfer</a>, built with Python Litestar, SQLAlchemy 2.0 Async, and React 19 + TypeScript.
</p>

<p align="center">
  <a href="https://github.com/cloasdata/brewkeller/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/cloasdata/brewkeller/ci.yml?branch=main&style=flat-square&label=CI" alt="CI Status" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-18181b?style=flat-square" alt="License: MIT" /></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/backend-Litestar%20%2B%20SQLAlchemy%202.0-18181b?style=flat-square" alt="Litestar + SQLAlchemy" />
  <img src="https://img.shields.io/badge/frontend-React%2019%20%2B%20Tailwind%20v4-2563eb?style=flat-square&logo=react&logoColor=white" alt="React 19 + Tailwind v4" />
  <img src="https://img.shields.io/badge/deploy-Single%20Docker%20Container-2496ed?style=flat-square&logo=docker&logoColor=white" alt="Docker Ready" />
</p>

---

## Screenshots

<table>
  <tr>
    <td width="50%">
      <strong>Dashboard: Light Mode (Stainless Monochrome)</strong><br/>
      <img src="docs/screenshots/dashboard-light.png" alt="BrewKeller Dashboard (Light Mode)" />
    </td>
    <td width="50%">
      <strong>Recipe Editor: Dark Mode (Dual OG/IBU, Carbonation &amp; Fermentation Schedule)</strong><br/>
      <img src="docs/screenshots/recipe-editor-dark.png" alt="BrewKeller Recipe Editor (Dark Mode)" />
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>Mash Plan &amp; Water: Decoction &amp; Dual Temperature Curve (Amylase Bands)</strong><br/>
      <img src="docs/screenshots/mash-plan-light.png" alt="BrewKeller Mash Plan and Dual Temperature Profile" />
    </td>
    <td width="50%">
      <strong>Brew Calendar: Projected Brew Day, Bottling &amp; Ready Milestones</strong><br/>
      <img src="docs/screenshots/calendar-light.png" alt="BrewKeller Brew Calendar" />
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>Public QR Beer Profile: Carbonation, Highlights &amp; Bottle Verification</strong><br/>
      <img src="docs/screenshots/public-beer-profile.png" alt="BrewKeller Public QR Beer Profile" />
    </td>
    <td width="50%">
      <strong>Public Landing Page: Configurable Brewery Page</strong><br/>
      <img src="docs/screenshots/landing-welcome.png" alt="BrewKeller Public Landing Page" />
    </td>
  </tr>
</table>

---

## Why BrewKeller?

BrewKeller focuses on recipe design, brewing math, brew tracking, and tasting notes for small-scale brewers without subscriptions or wholesale ERP overhead.

- Runs in a single Docker container on a home server, Raspberry Pi, or cloud VPS with SQLite, PostgreSQL, or MariaDB/MySQL. Incremental startup migrations preserve existing tables and rows.
- Separates reusable `Recipe` templates (1:N) from numbered `Brew` records. Models underlet water (*Vorlagewasser*), whirlpool isomerization, infusion and decoction mash schedules, cylindrical vessel geometry, 2-water blending, and an automated 0–100 brewing review.
- Includes a configurable public landing page, seasonal brew calendar with lead-time reminders, public QR Beer Profiles (`/p/<token>`) with Open Graph previews and Bottle-in-Hand rating checks, and blind or open tasting sessions (`/t/<token>`) with printable A4 paper ballots.
- Supports **Master Brewer (`Braumeister`)** and read-only **Apprentice (`Braugeselle`)** roles, optional CRM/Orders, and an opt-in MCP endpoint (`POST /mcp`, disabled by default). Ships with five color palettes in Light and Dark modes and a bilingual German/English UI.

---

## Key Features

### Recipe Design & Normalized Brew Tracking
- Separate reusable, lockable recipe templates (`Recipe`, with JSON import/export) from numbered brews (`Brew #1, #2, …`) with automatic volume scaling.
- Configure a one-time starting brew number in Settings when migrating an existing brew log. Override individual brew numbers when backfilling historical brews, with duplicate checks.
- Switch between dual calculation modes with automatic value carry-over:
  - Gravity: `Target OG (°P & %)` or `Free Grain Bill (kg)`.
  - Bitterness: `Target IBU (% share)` or `Free Hop Dosage (g or g/L)` using Tinseth or Rager formulas and whirlpool isomerization (`temp °C` and `stand time`).
- Configure target CO₂ (g/L) and priming method in the recipe with live priming math. Set fermentation and maturation schedules manually or apply yeast-based guidelines with one click.
- Promote highlights from recipe or brew notes to the public Beer Profile with `[[Text]]` or `[[Label: Value]]` syntax. Surrounding private notes stay hidden.
- Track min/max specification ranges for malt color (EBC), hop alpha acid (%), and yeast attenuation (%), plus yeast aroma profiles and notes.
- Drag ingredients from the filterable stock palette into recipes with auto-save and live recalculation.

### Mash Physics, Vessel Geometry, Water & Energy
- Models underlet water (foundation water below the false bottom treated as negative sparge water), grain absorption, trub loss, boil and decoction evaporation, infusion sparge balance, and cooling shrinkage.
- Build KBH2-style mash schedules with temperature rests, infusion steps, and decoction pulls (*Thick Mash*, *Thin Mash*, *Lauter Mash*), plus staged late malt additions.
- View the interactive Dual Temperature Profile chart plotting the Main Mash and Partial Decoction Mash across Protein (45–55 °C), β-Amylase (60–65 °C), and α-Amylase (70–75 °C) bands.
- Enter cylindrical mash tun and boil kettle dimensions (diameter and height) to enable overflow warnings, a printable Dipstick Table (*Peiltabelle*), and a chronological Volume & Fill-Height Timeline.
- Blend primary water with a second water profile or RO/distilled water (`0 mg/L`). Calculates mash/sparge split volumes, residual alkalinity, SO₄²⁻/Cl⁻ balance, and mash pH.
- Runs an automated 0–100 brewing review checking enzymatic power, kettle overflow risk, and CO₂ bottle limits. Estimates heating energy and cost per brew (`Electricity`, `LPG`, `Solid Fuel`) with optional meter logging.

### Brew Day, Calendar, Tastings & Public QR Experience
- Track live brew days with step timers, persistent checklists, timestamped fermentation readings (Plato, Brix with refractometer correction, SG), and print-ready A4 brew sheets.
- Project Brew Day, Planned/Actual Bottling, and Ready-to-Drink milestones automatically from fermentation and maturation schedules. Schedule events with lead-time reminders (for example, 16 weeks before a Bock tasting) and log consumption and guest feedback.
- Configure the public landing page (`/`) with brewery branding, optional BrewKeller project info, and an optional list of public brews before sign-in.
- Share public QR Beer Profiles (`/p/<token>`) showing dates, ABV, OG, EBC color gradient, IBU scale, carbonation, serving temperature, water description, dynamic ingredient categories, and `[[...]]` highlights. Grain bills, hop weights, schedules, and costs are never exposed.
- Generate server-rendered Open Graph tags and PNG preview images (`/api/public/brews/{token}/og-image`, `/api/public/landing/og-image`) for link previews in WhatsApp, Signal, and Telegram.
- Protect guest ratings with optional 2-step bottle verification (Lot code, Best Before / MHD, Bottling Date, custom label question, or Bottle QR scan) and 5-attempt lockout protection. Pause or close ratings with one click while keeping the profile readable.
- Run blind and open tastings with anonymous sample codes (`Sample A/B/C`), 1-click reveal, QR smartphone voting (`/t/<token>`, zero beer-name leaks before reveal), and printable A4 paper ballots (`/verkostungen/:id/zettel`).
- Store brewery branding and logos, and generate CSV/GitHub submissions for [Open Brewery DB](https://www.openbrewerydb.org/).

### Operations, Access Control & AI Integration
- Protects private routes with `scrypt` password hashing and HS256 JWT tokens, first-run admin setup, and an optional guided Setup Wizard.
- **Master Brewer (`Braumeister`):** Full read/write access, user and role management, password resets, and immediate session revocation when accounts change or are deleted.
- **Apprentice (`Braugeselle`):** Read-only access to recipes, brews, calendar, tastings, ingredients, equipment, standalone calculators (`/rechner`), and print sheets, plus own theme, language, and password settings. Blocked from CRM, MCP, JSON export, admin settings, and rating verification secrets.
- Switch live between German and English (including public QR pages) and five color palettes (*Stainless Monochrome*, *Graphite & Copper*, *Nordic Steel & Gold*, *Bordeaux & Slate*, *Sage & Limestone*) in Light, Dark, or System mode.
- Installable as a PWA on desktop, Android, or iOS over HTTPS.
- Opt-in MCP server (`POST /mcp`) is disabled by default (`403 Forbidden`). When enabled by a Master Brewer in Settings, AI assistants can query recipes, inventory, and brews or run calculations over JSON-RPC with Bearer auth.

---

## Architecture

```text
┌───────────────────────────────────────────────────────────────────┐
│                      Single Docker Container                      │
│                                                                   │
│  ┌──────────────────────────────┐  ┌───────────────────────────┐  │
│  │  React 19 + TypeScript SPA   │  │  Python Litestar API      │  │
│  │  Vite • Tailwind v4 • PWA    │◄►│  Pydantic v2 • JWT • MCP  │  │
│  │  TanStack Query • Recharts   │  │  SQLAlchemy 2.0 Async     │  │
│  └──────────────────────────────┘  └─────────────┬─────────────┘  │
└──────────────────────────────────────────────────┼────────────────┘
                                                   ▼
                           SQLite (default) │ PostgreSQL │ MariaDB/MySQL
```

| Layer | Technology |
| :--- | :--- |
| **Backend API** | Python 3.11+, [Litestar](https://litestar.dev/), Pydantic v2, Uvicorn |
| **Database Layer** | SQLAlchemy 2.0 Async + Alembic (SQLite via `aiosqlite`, PostgreSQL via `asyncpg`, MySQL/MariaDB via `aiomysql`) |
| **Frontend Client** | React 19, TypeScript, Vite 6, Tailwind CSS v4, TanStack Query, Recharts, `qrcode.react` |
| **Deployment** | Multi-stage single-container `Dockerfile`, `docker-compose.yml`, production VPS stack (`docker-compose.prod.yml` + Caddy automatic HTTPS) |

---

## Quick Start

> For step-by-step GitHub, Linux VPS, and local setup instructions, read the **[GitHub & Deployment Guide (docs/DEPLOYMENT.md)](docs/DEPLOYMENT.md)**.

### Option 1: Windows Portable ZIP (No Docker, Python, or Node.js Required)

Download the latest **`BrewKeller-vX.Y.Z-windows-x64.zip`** from [GitHub Releases](https://github.com/cloasdata/brewkeller/releases), extract it to a folder, and double-click **`Start-BrewKeller.bat`**:

- Bundles official Embedded Python, SQLite, and the built React UI. Local sign-in is disabled by default and configurable in `data\brewkeller.env`.
- Runs from the Windows System Tray. Left-click opens BrewKeller. Right-click opens Data Folder / Backup, Configuration, Log, LAN URL, or Quit.
- To update, quit BrewKeller from the tray, back up `data/`, and extract the new ZIP over the folder. The ZIP archive does not include a `data/` folder.

*(Developers can build the ZIP locally on Windows with `.\packaging\windows\build_portable.ps1`.)*

### Option 2: Single-Container Docker (Local / Home Server)

```bash
git clone https://github.com/cloasdata/brewkeller.git
cd brewkeller
./deploy.sh local          # Linux / macOS  (Windows: .\deploy.ps1 -Mode local)
```

Open **http://localhost:8000** in your browser. On first visit, create your Master Brewer account and optionally load sample recipes, equipment, and ingredients.

### Option 3: Production Linux VPS (Docker + PostgreSQL + Automatic HTTPS)

1. Point a DNS `A` record (for example `brew.yourdomain.com`) to your VPS IP address.
2. Clone the repository on your VPS and run the installer:

```bash
git clone https://github.com/cloasdata/brewkeller.git /opt/brewkeller
cd /opt/brewkeller
chmod +x deploy.sh
./deploy.sh vps
```

The script installs Docker if missing, generates random secrets in `.env`, optionally configures UFW (`80`/`443`), checks out the latest stable GitHub Release, and starts BrewKeller, PostgreSQL 16, and Caddy (automatic Let's Encrypt HTTPS). Run `./deploy.sh update` for release updates (with automatic pre-update database backups), `./deploy.sh update main` for optional direct `main` pulls, and `./deploy.sh backup` for manual database backups.

### Option 4: Local Development (Windows / Linux / macOS)

One-command dev launchers create the Python `.venv`, install dependencies, start backend and frontend, and stop both on `Ctrl+C`:

```powershell
# Windows (PowerShell)
.\start.ps1
```

```bash
# Linux / macOS
./start.sh
```

Or run manually:

```bash
# Backend API (http://127.0.0.1:8000, OpenAPI docs at /schema/swagger)
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
uvicorn brewkeller.main:app --reload

# Frontend Dev Server (http://localhost:5173)
cd frontend
npm install
npm run dev
```

---

## Configuration

Configure backend settings via environment variables or a `.env` file. Legacy `BREWFORGE_*` variables work as fallbacks when the matching `BREWKELLER_*` variable is unset.

| Variable | Default | Description |
| :--- | :--- | :--- |
| `BREWKELLER_DATABASE_URL` | `sqlite+aiosqlite:///./brewkeller.sqlite3` | SQLAlchemy async URL (`sqlite+aiosqlite://`, `postgresql+asyncpg://`, `mysql+aiomysql://`) |
| `BREWKELLER_AUTH_ENABLED` | `true` | Require sign-in for private endpoints. Public landing page, `/p/*`, and `/t/*` remain accessible |
| `BREWKELLER_SECRET_KEY` | *(auto-generated)* | Secret key (>= 32 chars) for JWT signing and backup credential encryption. Auto-generated and persisted in `/data/.brewkeller_secret_key` when empty. Known placeholder values are rejected |
| `BREWKELLER_SETUP_TOKEN` | *(unset)* | Optional secret token required during first-run admin setup (`POST /api/auth/setup`) on public servers |
| `BREWKELLER_TOKEN_EXPIRE_HOURS` | `336` (14 days) | Session token lifetime. Tokens are revoked on password or role changes |
| `BREWKELLER_PUBLIC_BASE_URL` | *(auto)* | External base URL embedded in generated QR codes and Open Graph metadata (for example `https://brew.yourdomain.com`) |
| `BREWKELLER_ALLOWED_HOSTS` | *(auto)* | Optional JSON array of allowed `Host` headers. When auth is disabled, localhost and LAN IPs are enforced against DNS rebinding |
| `BREWKELLER_EXPOSE_OPENAPI` | *(auto)* | Expose `/schema` without sign-in (`false` when auth is enabled, `true` in unauthenticated mode) |
| `BREWKELLER_BACKUP_BASE_DIR` | `/data/backups` *(Docker)* | Optional base directory restricting local backup target paths |
| `BREWKELLER_UPDATE_CHANNEL` | `release` | Default update source for `deploy.sh` and `deploy.ps1` (`release` for latest stable `vX.Y.Z` GitHub Release tag, or `main` for direct pulls from `main`) |
| `BREWKELLER_SEED_DEMO_DATA` | `false` | Load sample recipes and brews automatically on an empty database |
| `BREWKELLER_STATIC_DIR` | *(unset)* | Path to built `frontend/dist` for single-container serving |
| `BREWKELLER_CORS_ORIGINS` | `["http://localhost:5173", ...]` | JSON array of allowed CORS origins |
| `BREWKELLER_HOST` / `BREWKELLER_PORT` | `127.0.0.1` / `8000` | Windows Portable bind address and preferred port (`data\brewkeller.env`). Non-loopback hosts enforce sign-in unless `BREWKELLER_ALLOW_UNAUTHENTICATED_LAN=true` |
| `BREWKELLER_OPEN_BROWSER` | `true` | Open the default browser automatically when starting the Windows Portable launcher |
| `BREWKELLER_TRAY_LANG` | *(auto)* | Override Windows system tray menu language (`de` or `en`) |

---

## Repository Layout

```text
brewkeller/
├── backend/                  # Python Litestar API, SQLAlchemy models, brewing math & tests
│   ├── alembic/              # Database migration setup
│   ├── src/brewkeller/       # api/, db/, models/, schemas/, services/
│   └── tests/                # Pytest API, RBAC, migration, brewing physics & review test suite
├── frontend/                 # React 19 + TypeScript + Tailwind v4 PWA client
│   ├── public/               # Logo, favicon, PWA manifest & service worker
│   └── src/                  # api/, components/, context/, i18n/, pages/, utils/
├── docs/
│   ├── DEPLOYMENT.md         # Step-by-step GitHub Push, VPS, Upgrade & Local Deployment Guide
│   └── screenshots/          # README UI screenshots
├── packaging/windows/        # Self-contained Windows Portable ZIP builder, launcher & README
├── .claude/skills/           # AI contributor skill (brewkeller-dev/SKILL.md)
├── AGENTS.md / CLAUDE.md     # Architecture & engineering conventions for contributors & AI agents
├── deploy.sh / deploy.ps1    # One-command VPS, local Docker, update, backup & push helpers
├── Dockerfile                # Multi-stage single-container production build
├── docker-compose.yml        # Local / LAN quickstart (SQLite or optional PostgreSQL)
├── docker-compose.prod.yml   # VPS production stack (BrewKeller + PostgreSQL 16 + Caddy)
├── Caddyfile                 # Automatic HTTPS reverse proxy config
├── start.ps1 / start.sh      # Local dev launcher scripts
└── .github/workflows/        # CI (Ruff, Pytest, Vite, Docker) & Windows Portable Release ZIP workflow
```

---

## Testing & Quality Checks

```bash
# Backend linting
ruff check backend/src backend/tests

# Backend unit, migration, RBAC & API tests
pytest backend -v

# Frontend strict type-check & production bundle
npm --prefix frontend run build
```

---

## License

Released under the [MIT License](LICENSE).
