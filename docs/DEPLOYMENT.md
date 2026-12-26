# BrewKeller: GitHub & Deployment Guide

This guide covers four workflows:
1. Pushing your local BrewKeller repository to GitHub without secrets or local databases (manually or via `.\deploy.ps1 -Mode push`).
2. Deploying BrewKeller onto a Linux VPS with Docker, PostgreSQL 16, and Caddy HTTPS (`./deploy.sh vps`), plus updates (`./deploy.sh update`) and backups (`./deploy.sh backup`).
3. Running BrewKeller locally on a desktop PC, home server, or Raspberry Pi (`./deploy.sh local`, `.\deploy.ps1 -Mode local`, Windows Portable ZIP, or dev mode).
4. Upgrading an existing BrewForge VPS or Docker instance to BrewKeller while keeping existing volumes and data intact.

---

## Quick Script Cheat Sheet

| Goal | Linux / macOS (`deploy.sh`) | Windows PowerShell (`deploy.ps1`) |
| :--- | :--- | :--- |
| Push feature branch to GitHub | `git push -u origin <branch>` | `.\deploy.ps1 -Mode push -CommitMessage "feat: ..."` |
| Deploy to Linux VPS (HTTPS) | `./deploy.sh vps` | *(run on VPS via SSH)* |
| Deploy locally (Docker + LAN QR) | `./deploy.sh local` | `.\deploy.ps1 -Mode local` |
| Update to latest GitHub Release | `./deploy.sh update` | `.\deploy.ps1 -Mode update` |
| Update from `main` (opt-in) | `./deploy.sh update main` | `.\deploy.ps1 -Mode update -Ref main` |
| Pin or roll back to a tag | `./deploy.sh update v0.3.0` | `.\deploy.ps1 -Mode update -Ref v0.3.0` |
| Backup database | `./deploy.sh backup` | `.\deploy.ps1 -Mode backup` |
| Show status / logs | `./deploy.sh status` / `./deploy.sh logs` | `.\deploy.ps1 -Mode status` |

---

## Part 1: Pushing BrewKeller to GitHub

### 1.1 Check `.gitignore` and remove local test files

Check that no local SQLite database, `.env` file, `.venv`, or `node_modules` folder will be committed. BrewKeller's `.gitignore` already excludes `*.sqlite3`, `.env`, `.venv/`, `node_modules/`, and `frontend/dist/`.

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

Check `git status` and confirm that no `.env`, `.venv`, `node_modules`, or `*.sqlite3` files appear. Then commit:

```bash
git add .
git commit -m "Initial release of BrewKeller"
```

### 1.3 Create the repository on GitHub and push

1. Open [github.com/new](https://github.com/new).
2. Name the repository `brewkeller` (Public or Private. Both work for VPS deployment).
3. Leave **"Add a README"**, **".gitignore"**, and **"License"** unchecked because these files already exist locally.
4. Click **Create repository**, then add the remote and push:

```bash
git remote add origin https://github.com/cloasdata/brewkeller.git
git push -u origin main
```

> **Tip (SSH instead of HTTPS):** If you use SSH keys with GitHub, set `git@github.com:cloasdata/brewkeller.git` as your remote URL.

After pushing, `.github/workflows/ci.yml` runs `ruff`, `pytest`, `tsc -b`, `vite build`, and Docker smoke tests on SQLite and PostgreSQL 16.

### 1.4 Branching, Pull Requests, and Releases (GitHub Flow)

Protect `main` on GitHub under **Settings > Rules > Rulesets** (or **Branches > Branch protection rules**):
- Require a pull request before merging into `main`.
- Require status checks to pass (`backend`, `frontend`, and `Docker Build & Smoke Test (SQLite + PostgreSQL 16)`).
- Block force pushes and branch deletion.

Work on short-lived branches and open a Pull Request for every change:

```bash
git checkout -b feat/your-change
git status
git add .
git commit -m "feat: describe your change"
git push -u origin feat/your-change
```

To publish a new GitHub Release after merging to `main`:

```bash
# 1. Update version in backend/src/brewkeller/config.py, backend/pyproject.toml,
#    frontend/package.json, and CHANGELOG.md via Pull Request to main.
# 2. Verify version parity locally:
python scripts/check_version.py

# 3. Pull the merged main branch and push an annotated SemVer tag:
git checkout main
git pull --ff-only origin main
git tag -a v0.4.0 -m "Release v0.4.0"
git push origin v0.4.0
```

Pushing `v*` triggers `.github/workflows/release-windows.yml`, which verifies that the tag is on `main`, checks version parity, runs backend tests, builds the Windows Portable ZIP, and publishes the GitHub Release.

---

## Part 2: Deploying from GitHub to a Linux VPS (Docker + Automatic HTTPS)

This setup serves BrewKeller at `https://brew.yourdomain.com` with:
- Automatic Let's Encrypt TLS certificates via Caddy
- Persistent PostgreSQL 16 database
- Installable PWA on phones and tablets
- Public QR beer profiles (`/p/<token>`) and QR tasting ballots (`/t/<token>`)

### Prerequisites
- A Linux VPS (Ubuntu 22.04/24.04 or Debian 12, at least 1 GB RAM and 1 vCPU).
- A domain or subdomain (for example `brew.yourdomain.com`) with an `A` record (and optional `AAAA` record) pointing to your VPS IP address.
- Ports 80 and 443 open on your VPS firewall.

### 2.1 Install Docker & Git on the VPS

Connect via SSH:

```bash
ssh root@<YOUR_VPS_IP>
```

Install Docker Engine, the Docker Compose plugin, and Git on Ubuntu or Debian:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git ufw

# Install official Docker Engine
curl -fsSL https://get.docker.com | sudo sh

# Allow your user to run docker without sudo (optional if non-root)
sudo usermod -aG docker $USER
newgrp docker
```

Configure the UFW firewall:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 443/udp
sudo ufw enable
```

### 2.2 Clone BrewKeller from GitHub

For a public repository:

```bash
sudo mkdir -p /opt/brewkeller
sudo chown $USER:$USER /opt/brewkeller
git clone https://github.com/cloasdata/brewkeller.git /opt/brewkeller
cd /opt/brewkeller
```

For a private repository, create a read-only Deploy Key on the VPS:

```bash
ssh-keygen -t ed25519 -C "brewkeller-vps" -f ~/.ssh/brewkeller_deploy -N ""
cat ~/.ssh/brewkeller_deploy.pub
```

Add that public key under **GitHub > Repository > Settings > Deploy keys > Add deploy key** (read-only access is enough). Then clone:

```bash
GIT_SSH_COMMAND="ssh -i ~/.ssh/brewkeller_deploy" git clone git@github.com:cloasdata/brewkeller.git /opt/brewkeller
cd /opt/brewkeller
git config core.sshCommand "ssh -i ~/.ssh/brewkeller_deploy"
```

### 2.3 Create the production `.env` file

Generate random secrets on the VPS:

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

Check your domain name in `.env`:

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

Within about 30 seconds, Caddy gets a TLS certificate from Let's Encrypt. Open `https://brew.yourdomain.com` in your browser and create the initial Master Brewer account.

> **Already running Caddy, Nginx, or Traefik on ports 80/443?**
> Add `BREWKELLER_PROXY_NETWORK=<your_proxy_docker_network>` (for example `matrix_default`) to `/opt/brewkeller/.env`.
> Then `./deploy.sh` uses `docker-compose.proxy.yml` without the bundled Caddy container. It keeps the PostgreSQL volumes and exposes `brewkeller:8000` (and the legacy alias `brewforge:8000`) on that Docker network.
> Add this block to your existing Caddyfile:
> ```caddyfile
> brew.yourdomain.com {
>     encode zstd gzip
>     reverse_proxy brewkeller:8000
> }
> ```

### 2.5 Updating BrewKeller on the VPS (GitHub Releases & Optional `main`)

By default, `./deploy.sh update` uses the latest stable **GitHub Release tag** (`vX.Y.Z`):

```bash
cd /opt/brewkeller
./deploy.sh update
```

What `./deploy.sh update` does:
1. Creates an automatic database backup in `./backups/` before changing containers (skip with `BREWKELLER_SKIP_BACKUP=1`).
2. Fetches tags and branches from GitHub and checks out the latest stable release tag (skips automatic downgrades if your checkout is already newer than the latest release).
3. Rebuilds and restarts the active Docker Compose stack.
4. Waits for `/api/health` inside the container and prints a rollback command if the check fails.

Optional update targets:
- **Pin or roll back to a specific release tag:** `./deploy.sh update v0.3.0`
- **Pull directly from `main` (development preview):** `./deploy.sh update main` (or set `BREWKELLER_UPDATE_CHANNEL=main` in `.env` to make `main` the default).

PostgreSQL (`brewkeller_pg`) and uploaded data (`brewkeller_data`) are stored in named Docker volumes and persist across rebuilds.

### 2.6 Backups & Restore (PostgreSQL)

Create a timestamped backup:

```bash
cd /opt/brewkeller
./deploy.sh backup
```

Automate daily backups at 03:00 via cron (`crontab -e`):

```cron
0 3 * * * cd /opt/brewkeller && ./deploy.sh backup && find /opt/brewkeller/backups -name "*.sql.gz" -mtime +30 -delete
```

Restore from a backup:

```bash
gunzip -c /opt/brewkeller/backups/brewkeller_pg_2026-11-28_0300.sql.gz | \
  docker compose -f /opt/brewkeller/docker-compose.prod.yml exec -T postgres \
  psql -U brewkeller brewkeller
```

---

## Part 3: Local Machine / Home Server / Raspberry Pi Deployment

### Option A: Windows Portable ZIP (Desktop Quickstart)

Docker, Python, and Node.js are not required:

1. Download `BrewKeller-vX.Y.Z-windows-x64.zip` from GitHub Releases and extract it (for example to `C:\BrewKeller`).
2. Double-click `Start-BrewKeller.bat`.
3. BrewKeller adds a Windows System Tray icon and opens `http://127.0.0.1:8000` in your default browser with `BREWKELLER_AUTH_ENABLED=false`.

- To back up data, quit BrewKeller from the tray and copy the `data/` folder (`data\brewkeller.sqlite3` and `data\brewkeller.env`).
- To update, quit BrewKeller, back up `data/`, and extract the new ZIP over the folder. The ZIP archive does not include a `data/` folder, and migrations run on startup.
- For LAN access or sign-in, right-click the tray icon, choose **Edit Configuration (`brewkeller.env`)**, set `BREWKELLER_HOST=0.0.0.0` (and optionally `BREWKELLER_AUTH_ENABLED=true` and `BREWKELLER_PUBLIC_BASE_URL=http://<LAN-IP>:8000`), then restart BrewKeller.
- Build or publish a new Windows release:
  ```powershell
  # Build & smoke-test locally on Windows:
  .\packaging\windows\build_portable.ps1

  # Or trigger automatic GitHub Release build via an annotated Git tag on main:
  git tag -a v0.4.0 -m "Release v0.4.0"
  git push origin v0.4.0
  ```

### Option B: Local Docker (Single Container + SQLite, Recommended for Home Servers)

```bash
git clone https://github.com/cloasdata/brewkeller.git
cd brewkeller
./deploy.sh local
```

`./deploy.sh local` asks for the host port (default `8000`) and your LAN base URL for QR codes, writes `.env`, and starts the container.

#### Configuring or Changing the Host Port Manually

If port `8000` is in use on your host, or if you want another port later, edit `.env` in the repository root:

```env
BREWKELLER_PORT=8085
BREWKELLER_SECRET_KEY=replace-with-a-random-string
# Use your home server's LAN IP and chosen port so phones on the same Wi-Fi can scan QR codes:
BREWKELLER_PUBLIC_BASE_URL=http://192.168.178.50:8085
```

Start or recreate the container (no rebuild is required when only `.env` changed):

```bash
docker compose up -d --build   # first run
# or, when only changing the port in .env later:
docker compose up -d
```

Open **http://localhost:8085** (or **http://192.168.178.50:8085** on your LAN). Inside the container, BrewKeller still listens on port `8000`, so host port `8000` stays free.

> **Raspberry Pi / ARM Requirements:**
> Building the Docker image requires a 64-bit OS (`aarch64` / `arm64`). Check your architecture with `uname -m`:
> - `aarch64` (64-bit Raspberry Pi OS): Supported. Keep at least 2–3 GB of free disk space. The first `docker compose up -d --build` takes several minutes on a Raspberry Pi 4.
> - `armv7l` (32-bit Raspberry Pi OS): Not supported for local Docker builds because `node:22-alpine` and native Tailwind CSS v4 binaries require 64-bit ARM.

> **Local PostgreSQL option:**
> Run `docker compose --profile postgres up -d --build` and set `BREWKELLER_DATABASE_URL=postgresql+asyncpg://brewkeller:brewkeller_secret@postgres:5432/brewkeller` in `.env`.

> **Backup local SQLite data:**
> `docker cp brewkeller:/data/brewkeller.sqlite3 ./brewkeller_backup_$(date +%F).sqlite3`

### Option C: Native Local Installation (Without Docker)

Requires Python 3.11+ and Node.js 20+.

- Windows (PowerShell):
  ```powershell
  .\start.ps1
  ```
- Linux / macOS:
  ```bash
  chmod +x start.sh
  ./start.sh
  ```

Both scripts create the Python virtual environment, install dependencies on first run, start the Litestar API (`:8000`) and Vite UI (`:5173`), and stop both when you press `Ctrl + C`.

---

## Part 4: Upgrading an Existing BrewForge VPS or Docker Instance

If your server runs an earlier BrewForge deployment (for example in `/opt/brewforge`), `./deploy.sh update` migrates your configuration and reuses your existing volumes:

```bash
cd /opt/brewforge
./deploy.sh backup      # 1. Create a manual backup before upgrading
./deploy.sh update      # 2. Pull BrewKeller, migrate .env & reuse existing volumes
./deploy.sh status      # 3. Check container health
```

What `./deploy.sh update` does on a BrewForge installation:
1. Saves `.env` to `.env.brewforge.bak.<timestamp>` and writes a pre-migration PostgreSQL or SQLite backup to `./backups/`.
2. Copies all `BREWFORGE_*` variables in `.env` to `BREWKELLER_*`. Keeping the same `SECRET_KEY` and domain keeps active sessions valid, and the frontend migrates `localStorage` keys automatically.
3. Sets `POSTGRES_DB=brewforge`, `POSTGRES_USER=brewforge`, and `BREWKELLER_LEGACY_*_VOLUME` in `.env`, then attaches `docker-compose.legacy-pg.yml` (or `docker-compose.legacy-sqlite.yml`) to mount existing volumes in place.
4. Exposes the legacy network alias `brewforge:8000` when `docker-compose.proxy.yml` is active, so existing reverse proxy rules keep routing until updated to `brewkeller:8000`.
5. Keeps existing bottle lot codes (`BF-01-XXXX`), QR URLs (`/p/<token>`, `/t/<token>`), and `.brewforge.json` recipe exports working.

After renaming the repository on GitHub (`cloasdata/brewforge` to `cloasdata/brewkeller`):
```bash
cd /opt/brewforge
git remote set-url origin https://github.com/cloasdata/brewkeller.git
```
*(GitHub also redirects the old remote URL.)*

---

## Troubleshooting

| Symptom | Fix |
| :--- | :--- |
| **Caddy fails to get TLS certificate** | Check that your DNS `A` record matches the VPS IP (`dig +short brew.yourdomain.com`). Confirm ports `80` and `443` are open in UFW and your cloud firewall. |
| **`Bind for 0.0.0.0:80 failed: port is already allocated`** | Another reverse proxy already uses ports `80` and `443`. Set `BREWKELLER_PROXY_NETWORK=<proxy_docker_network>` in `.env` and forward your domain to `brewkeller:8000`. |
| **`Bind for 0.0.0.0:8000 failed: port is already allocated`** | Another service already uses host port `8000`. Set `BREWKELLER_PORT=8085` and update `BREWKELLER_PUBLIC_BASE_URL` in `.env`, then run `docker compose up -d`. |
| **Domain contains umlauts / non-ASCII characters (IDN)** | Use the Punycode form (`xn--...`) for `BREWKELLER_DOMAIN` and your DNS `A` record. `./deploy.sh vps` converts IDN domains automatically. |
| **`permission denied` on `/var/run/docker.sock`** | Run `sudo usermod -aG docker $USER && newgrp docker`, or log out and back in. `./deploy.sh` also falls back to `sudo docker`. |
| **QR codes point to `localhost` instead of domain/LAN IP** | Set `BREWKELLER_PUBLIC_BASE_URL=https://brew.yourdomain.com` (or `http://<LAN-IP>:8000`) in `.env` and run `./deploy.sh update`. |
| **PWA install button does not appear** | Browsers require HTTPS (or `localhost`) for PWA installation. Use the Caddy VPS setup or a local HTTPS reverse proxy (for example Tailscale Serve or Caddy). |
| **MCP endpoint returns `403 Forbidden`** | MCP is disabled by default. Enable it under **Settings > Optional Modules > MCP Interface**. |
