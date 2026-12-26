# BrewKeller — GitHub & Deployment Guide

This guide walks you step-by-step through:
1. **Pushing your local BrewKeller repository to GitHub** (cleanly, without secrets or local databases — manually or via `.\deploy.ps1 -Mode push`).
2. **Deploying BrewKeller from GitHub onto a Linux VPS** in one command (`./deploy.sh vps`) with Docker, PostgreSQL 16, and automatic HTTPS via Caddy — including 1-command updates (`./deploy.sh update`) and backups (`./deploy.sh backup`).
3. **Running BrewKeller locally** on a home server, Raspberry Pi, or desktop machine (`./deploy.sh local`, `.\deploy.ps1 -Mode local`, or native dev mode).
4. **Upgrading an existing live BrewForge VPS or Docker instance to BrewKeller** with zero data loss.

---

## Quick Script Cheat Sheet

| Goal | Linux / macOS (`deploy.sh`) | Windows PowerShell (`deploy.ps1`) |
| :--- | :--- | :--- |
| **Push to GitHub** | `git push origin main` | `.\deploy.ps1 -Mode push -RepoUrl "https://github.com/cloasdata/brewkeller.git"` |
| **Deploy to Linux VPS (HTTPS)** | `./deploy.sh vps` | *(run on VPS via SSH)* |
| **Deploy locally (Docker + LAN QR)** | `./deploy.sh local` | `.\deploy.ps1 -Mode local` |
| **Pull & rebuild update** | `./deploy.sh update` | `.\deploy.ps1 -Mode update` |
| **Backup database** | `./deploy.sh backup` | `.\deploy.ps1 -Mode backup` |
| **Show status / logs** | `./deploy.sh status` / `./deploy.sh logs` | `.\deploy.ps1 -Mode status` |

---

## Part 1: Pushing BrewKeller to GitHub

### 1.1 Verify `.gitignore` and clean local artifacts

Before initializing Git, make sure no local SQLite database, `.env` file, `.venv`, or `node_modules` will be committed. BrewKeller's `.gitignore` already excludes all of these (`*.sqlite3`, `.env`, `.venv/`, `node_modules/`, `frontend/dist/`).

Open a terminal in your project root (`c:\projects\brewkeller`):

```powershell
# Optional: remove any local SQLite test database before first commit
Remove-Item -ErrorAction SilentlyContinue backend\brewkeller.sqlite3
```

### 1.2 Initialize Git and create the first commit

```bash
git init -b main
git status
```

Inspect `git status` and confirm that **no** `.env`, `.venv`, `node_modules`, or `*.sqlite3` files are listed. Then commit:

```bash
git add .
git commit -m "Initial release of BrewKeller"
```

### 1.3 Create the repository on GitHub and push

1. Go to [github.com/new](https://github.com/new).
2. Name the repository **`brewkeller`** (Public or Private — both work for VPS deployment).
3. Leave **"Add a README"**, **".gitignore"**, and **"License"** **unchecked** (they already exist in your local repo).
4. Click **Create repository**, then link and push:

```bash
git remote add origin https://github.com/cloasdata/brewkeller.git
git push -u origin main
```

> **Tip (SSH instead of HTTPS):** If you use SSH keys with GitHub, use `git@github.com:cloasdata/brewkeller.git` as your remote URL.

Once pushed, the included **GitHub Actions CI workflow** (`.github/workflows/ci.yml`) automatically runs `ruff`, `pytest`, `tsc -b`, `vite build`, and full Docker smoke tests (SQLite + PostgreSQL 16) on every push and pull request.

### 1.4 Pushing future changes

```bash
git status
git add .
git commit -m "Describe your change"
git push
```

---

## Part 2: Deploying from GitHub to a Linux VPS (Docker + Automatic HTTPS)

This setup gives you a production-ready instance at `https://brew.yourdomain.com` with:
- Automatic Let's Encrypt TLS certificates (via **Caddy**)
- Persistent **PostgreSQL 16** database
- Installable **PWA** on smartphones & tablets
- Public **QR beer profiles** (`/p/<token>`) and **QR tasting ballots** (`/t/<token>`)

### Prerequisites
- A Linux VPS (Ubuntu 22.04/24.04 or Debian 12, 1 GB RAM / 1 vCPU is plenty).
- A domain or subdomain (e.g. `brew.yourdomain.com`) with an **A-Record** (and optional `AAAA` record) pointing to your VPS public IP address.
- Ports **80** and **443** open on your VPS firewall.

### 2.1 Install Docker & Git on the VPS

SSH into your VPS:

```bash
ssh root@<YOUR_VPS_IP>
```

Install Docker Engine + Docker Compose plugin + Git (Ubuntu/Debian):

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git ufw

# Install official Docker Engine
curl -fsSL https://get.docker.com | sudo sh

# Allow your user to run docker without sudo (optional if non-root)
sudo usermod -aG docker $USER
newgrp docker
```

Configure the firewall (UFW):

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 443/udp
sudo ufw enable
```

### 2.2 Clone BrewKeller from GitHub

For a **public** repository:

```bash
sudo mkdir -p /opt/brewkeller
sudo chown $USER:$USER /opt/brewkeller
git clone https://github.com/cloasdata/brewkeller.git /opt/brewkeller
cd /opt/brewkeller
```

For a **private** repository, create a **read-only Deploy Key** on the VPS:

```bash
ssh-keygen -t ed25519 -C "brewkeller-vps" -f ~/.ssh/brewkeller_deploy -N ""
cat ~/.ssh/brewkeller_deploy.pub
```

Add that public key under **GitHub → Repository → Settings → Deploy keys → Add deploy key** (read-only is sufficient), then clone using:

```bash
GIT_SSH_COMMAND="ssh -i ~/.ssh/brewkeller_deploy" git clone git@github.com:cloasdata/brewkeller.git /opt/brewkeller
cd /opt/brewkeller
git config core.sshCommand "ssh -i ~/.ssh/brewkeller_deploy"
```

### 2.3 Create the production `.env` file

Generate strong random secrets right on the VPS:

```bash
cat <<EOF > /opt/brewkeller/.env
BREWKELLER_DOMAIN=brew.yourdomain.com
BREWKELLER_SECRET_KEY=$(openssl rand -hex 32)
POSTGRES_PASSWORD=$(openssl rand -hex 24)
# Optional: protect initial admin creation on internet-facing VPS
# BREWKELLER_SETUP_TOKEN=$(openssl rand -hex 16)
EOF

chmod 600 /opt/brewkeller/.env
```

Double-check your domain name inside `.env`:

```bash
cat /opt/brewkeller/.env
```

### 2.4 Build and start the production stack

```bash
cd /opt/brewkeller
docker compose -f docker-compose.prod.yml up -d --build
```

Check container status and logs:

```bash
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f caddy brewkeller
```

Within ~30 seconds, Caddy automatically obtains a TLS certificate from Let's Encrypt. Open **`https://brew.yourdomain.com`** in your browser and complete the initial admin account setup.

> **Already running Caddy, Nginx, or Traefik on ports 80/443?**  
> Add `BREWKELLER_PROXY_NETWORK=<your_proxy_docker_network>` (e.g. `BREWKELLER_PROXY_NETWORK=matrix_default`) to `/opt/brewkeller/.env`. `./deploy.sh vps`, `update`, `backup`, `logs`, and `status` will then automatically use `docker-compose.proxy.yml` (omitting the bundled Caddy container, preserving the same PostgreSQL volumes, and exposing `brewkeller:8000` on that Docker network — plus the legacy alias `brewforge:8000` for seamless upgrades). In your existing Caddyfile, add:
> ```caddyfile
> brew.yourdomain.com {
>     encode zstd gzip
>     reverse_proxy brewkeller:8000
> }
> ```

### 2.5 Updating BrewKeller on the VPS (from GitHub)

Whenever you push new commits to GitHub, updating your VPS takes one command:

```bash
cd /opt/brewkeller
./deploy.sh update
```

Your PostgreSQL database (`brewkeller_pg`) and uploaded data (`brewkeller_data`) live in named Docker volumes and remain completely untouched across rebuilds.

### 2.6 Backups & Restore (PostgreSQL)

**Create a timestamped backup:**

```bash
cd /opt/brewkeller
./deploy.sh backup
```

**Automate daily backups at 03:00 via cron (`crontab -e`):**

```cron
0 3 * * * cd /opt/brewkeller && ./deploy.sh backup && find /opt/brewkeller/backups -name "*.sql.gz" -mtime +30 -delete
```

**Restore from a backup:**

```bash
gunzip -c /opt/brewkeller/backups/brewkeller_pg_2026-11-28_0300.sql.gz | \
  docker compose -f /opt/brewkeller/docker-compose.prod.yml exec -T postgres \
  psql -U brewkeller brewkeller
```

---

## Part 3: Local Machine / Home Server / Raspberry Pi Deployment

If you prefer running BrewKeller on your own PC, NAS, or Raspberry Pi inside your local network (LAN) without renting a VPS:

### Option A: Windows Portable ZIP (Zero Prerequisites — Easiest for Windows Desktop)

No Docker, Python, or Node.js installation is required:

1. Download **`BrewKeller-vX.Y.Z-windows-x64.zip`** from the repository's **GitHub Releases** page and extract it anywhere (e.g. `C:\BrewKeller`).
2. Double-click **`Start-BrewKeller.bat`**.
3. BrewKeller starts with a **Windows System Tray icon** and automatically opens in your default browser at `http://127.0.0.1:8000` (ready to use immediately with `BREWKELLER_AUTH_ENABLED=false`).

- **Backup:** Copy the `data/` folder (`data\brewkeller.sqlite3` and `data\brewkeller.env`).
- **Update:** Quit BrewKeller from the tray icon and extract the newer ZIP over the same folder — `data/` is untouched and migrated automatically on startup.
- **LAN / Login:** Right-click the tray icon → **Edit Configuration (`brewkeller.env`)**, set `BREWKELLER_HOST=0.0.0.0` (and optionally `BREWKELLER_AUTH_ENABLED=true` / `BREWKELLER_PUBLIC_BASE_URL=http://<LAN-IP>:8000`), then restart from the tray.
- **Building & publishing a new Windows release:**
  ```powershell
  # Build & smoke-test locally on Windows:
  .\packaging\windows\build_portable.ps1

  # Or trigger automatic GitHub Release build via Git tag:
  git tag v0.3.0
  git push origin v0.3.0
  ```

### Option B: Local Docker (Single Container + SQLite — Recommended for Home Servers)

```bash
git clone https://github.com/cloasdata/brewkeller.git
cd brewkeller
./deploy.sh local
```

`./deploy.sh local` interactively asks for the host port (default `8000`) and your LAN base URL for QR codes, generates `.env`, and starts the container.

#### Configuring or Changing the Host Port Manually

If port `8000` is already in use on your host (for example by another Uvicorn/API service) or you want to change the port later, edit `.env` in the repository root:

```env
BREWKELLER_PORT=8085
BREWKELLER_SECRET_KEY=replace-with-a-random-string
# Use your home server's LAN IP and chosen port so phones on the same Wi-Fi can scan QR codes:
BREWKELLER_PUBLIC_BASE_URL=http://192.168.178.50:8085
```

Then start or recreate the container (no image rebuild is needed when only changing `.env`):

```bash
docker compose up -d --build   # first run
# or, when only changing the port in .env later:
docker compose up -d
```

Access BrewKeller at **http://localhost:8085** (or **http://192.168.178.50:8085** from phones/tablets on your LAN). Inside the container, BrewKeller continues to listen on port `8000`, so your host's port `8000` remains untouched. If you already run `nginx` on the host, you can optionally forward a subdomain or path to `http://127.0.0.1:8085`.

> **Raspberry Pi / ARM Requirements:**
> Building the Docker image requires a **64-bit OS (`aarch64` / `arm64`)**. Check your architecture with `uname -m` before installing:
> - `aarch64` (64-bit Raspberry Pi OS): Supported out of the box. Ensure at least **2–3 GB** of free disk space; the initial `docker compose up -d --build` will take a few minutes on a Raspberry Pi 4.
> - `armv7l` (32-bit Raspberry Pi OS): Not supported for local Docker builds, as the `node:22-alpine` frontend build stage and native Tailwind CSS v4 binaries require 64-bit ARM.

> **Want PostgreSQL locally too?**  
> Run `docker compose --profile postgres up -d --build` and set `BREWKELLER_DATABASE_URL=postgresql+asyncpg://brewkeller:brewkeller_secret@postgres:5432/brewkeller` in `.env`.

> **Backup local SQLite data:**  
> `docker cp brewkeller:/data/brewkeller.sqlite3 ./brewkeller_backup_$(date +%F).sqlite3`

### Option C: Native Local Installation (Without Docker)

Requires **Python 3.11+** and **Node.js 20+**.

- **Windows (PowerShell):**
  ```powershell
  .\start.ps1
  ```
- **Linux / macOS:**
  ```bash
  chmod +x start.sh
  ./start.sh
  ```

Both scripts automatically create the Python virtual environment, install backend and frontend dependencies on first run, start the Litestar API (`:8000`) and Vite UI (`:5173`), and stop both cleanly when you press `Ctrl + C`.

---

## Part 4: Upgrading an Existing Live BrewForge VPS / Docker Instance (Zero Data Loss)

If your VPS is already running an earlier **BrewForge** deployment (e.g. in `/opt/brewforge`), **`./deploy.sh update` handles the upgrade automatically without touching or wiping your database**:

```bash
cd /opt/brewforge
./deploy.sh backup      # 1. Extra manual backup (always good practice)
./deploy.sh update      # 2. Pulls BrewKeller, migrates .env & reuses existing volumes
./deploy.sh status      # 3. Verify all containers are healthy
```

**What `./deploy.sh update` does automatically on an existing BrewForge VPS:**
1. Saves a copy of your existing `.env` as `.env.brewforge.bak.<timestamp>` and creates an automatic pre-migration PostgreSQL/SQLite backup in `./backups/`.
2. Copies all `BREWFORGE_*` settings in `.env` to `BREWKELLER_*` (keeping your exact `SECRET_KEY` and domain so logged-in users stay signed in — the frontend also migrates `localStorage` keys automatically).
3. Sets `POSTGRES_DB=brewforge` and `POSTGRES_USER=brewforge` plus `BREWKELLER_LEGACY_PG_VOLUME` / `BREWKELLER_LEGACY_DATA_VOLUME` in `.env`, and automatically attaches `docker-compose.legacy-pg.yml` (or `docker-compose.legacy-sqlite.yml` in local mode) so your existing Docker volumes are mounted **in-place with zero data loss**.
4. If you use an external reverse proxy (`docker-compose.proxy.yml`), the `brewkeller` container also exposes the legacy network alias `brewforge:8000`, so your existing reverse proxy config keeps routing without downtime until you update it to `brewkeller:8000`.
5. Existing bottle lot codes (`BF-01-XXXX`), QR URLs (`/p/<token>`, `/t/<token>`), and exported `.brewforge.json` recipe files all remain 100% valid.

**After renaming the repository on GitHub (`cloasdata/brewforge` → `cloasdata/brewkeller`):**
```bash
cd /opt/brewforge
git remote set-url origin https://github.com/cloasdata/brewkeller.git
```
*(GitHub also keeps permanent redirects for the old remote URL, so `git pull` continues to work either way.)*

---

## Troubleshooting

| Symptom | Fix |
| :--- | :--- |
| **Caddy fails to get TLS certificate** | Verify your DNS `A` record matches the VPS IP (`dig +short brew.yourdomain.com`) and ports `80`/`443` are open in both UFW and your VPS provider's cloud firewall. |
| **`Bind for 0.0.0.0:80 failed: port is already allocated`** | Another reverse proxy already uses ports `80`/`443`. Set `BREWKELLER_PROXY_NETWORK=<proxy_docker_network>` in `.env` so `./deploy.sh` uses `docker-compose.proxy.yml` without the bundled Caddy container, and forward your domain to `brewkeller:8000`. |
| **`Bind for 0.0.0.0:8000 failed: port is already allocated`** | Another service already uses host port `8000`. Set `BREWKELLER_PORT=8085` (or any free port) and update `BREWKELLER_PUBLIC_BASE_URL` in `.env`, then apply with `docker compose up -d`. |
| **Domain contains umlauts / non-ASCII characters (IDN)** | Use the Punycode form (`xn--...`) for `BREWKELLER_DOMAIN` and your DNS `A` record. `./deploy.sh vps` automatically converts IDN domains (e.g. `hirtabräu.example.de`) to Punycode. |
| **`permission denied` on `/var/run/docker.sock`** | Run `sudo usermod -aG docker $USER && newgrp docker` (or log out and back in). `./deploy.sh` also falls back to `sudo docker` automatically. |
| **QR codes point to `localhost` instead of domain/LAN IP** | Set `BREWKELLER_PUBLIC_BASE_URL=https://brew.yourdomain.com` (or `http://<LAN-IP>:8000`) in `.env` and restart with `./deploy.sh update`. |
| **PWA install button does not appear** | Browsers require **HTTPS** (or `localhost`) for PWA installation. Use the Caddy VPS setup or a local HTTPS reverse proxy (e.g. Tailscale Serve / Caddy) on LAN. |
| **MCP endpoint returns `403 Forbidden`** | By design, MCP is disabled until explicitly enabled under **Settings → Optional Modules → MCP Interface**. |
