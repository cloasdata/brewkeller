<#
.SYNOPSIS
    BrewKeller Deployment & GitHub Helper for Windows (PowerShell).
.DESCRIPTION
    Runs local Docker deployment, backups, release-based updates, and feature-branch pushes.
.EXAMPLE
    .\deploy.ps1 -Mode local
    .\deploy.ps1 -Mode update
    .\deploy.ps1 -Mode update -Ref main
    .\deploy.ps1 -Mode update -Ref v0.3.0
    .\deploy.ps1 -Mode backup
    .\deploy.ps1 -Mode push -CommitMessage "feat: add release channel support"
#>
param(
    [ValidateSet("local", "update", "backup", "push", "status")]
    [string]$Mode = "local",
    [int]$Port = 8000,
    [string]$Ref = "",
    [switch]$SkipBackup,
    [string]$RepoUrl = "",
    [string]$CommitMessage = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$EnvFile = Join-Path $Root ".env"

function New-RandomHex([int]$Bytes = 32) {
    $buf = New-Object byte[] $Bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buf)
    return ($buf | ForEach-Object { $_.ToString("x2") }) -join ""
}

function Get-EnvValue([string]$Key) {
    if (-not (Test-Path $EnvFile)) { return "" }
    foreach ($line in Get-Content -Path $EnvFile -Encoding UTF8) {
        if ($line -match "^${Key}=(.*)$") {
            return $Matches[1].Trim()
        }
    }
    return ""
}

function Resolve-UpdateTarget {
    if ($Ref) { return $Ref.Trim() }
    if ($env:BREWKELLER_UPDATE_CHANNEL) { return $env:BREWKELLER_UPDATE_CHANNEL.Trim() }
    $fromEnv = Get-EnvValue "BREWKELLER_UPDATE_CHANNEL"
    if ($fromEnv) { return $fromEnv }
    return "release"
}

function Get-CurrentRefLabel {
    if (-not (Get-Command git -ErrorAction SilentlyContinue) -or -not (Test-Path (Join-Path $Root ".git"))) {
        return "unknown"
    }
    $exactTag = git describe --tags --exact-match HEAD 2>$null
    if ($LASTEXITCODE -eq 0 -and $exactTag) {
        return $exactTag.Trim()
    }
    $branch = (git rev-parse --abbrev-ref HEAD 2>$null)
    $sha = (git rev-parse --short HEAD 2>$null)
    return "$branch ($sha)"
}

function Get-LatestReleaseTag {
    $tags = git tag -l "v[0-9]*.[0-9]*.[0-9]*" --sort=-v:refname 2>$null
    foreach ($t in $tags) {
        if ($t -match '^v[0-9]+\.[0-9]+\.[0-9]+$') {
            return $t.Trim()
        }
    }
    return ""
}

function Sync-RepoTarget([bool]$Strict, [string]$Target) {
    if ($env:BREWKELLER_SKIP_PULL -eq "1") { return }
    if (-not (Get-Command git -ErrorAction SilentlyContinue) -or -not (Test-Path (Join-Path $Root ".git"))) {
        if ($Strict) { throw "This folder is not a Git repository. Clone the repository with Git to enable updates." }
        return
    }

    $dirty = git status --porcelain --untracked-files=no
    if ($dirty) {
        if ($Strict) {
            throw "Working tree has uncommitted changes to tracked files. Commit or stash them before updating."
        }
        Write-Host "Working tree has local modifications. Skipping Git sync." -ForegroundColor Yellow
        return
    }

    $prevRef = Get-CurrentRefLabel
    Write-Host "Fetching releases and branches from origin..." -ForegroundColor Cyan
    git fetch --tags --prune origin
    if ($LASTEXITCODE -ne 0) {
        if ($Strict) { throw "git fetch from origin failed." }
        Write-Host "Could not fetch from origin. Continuing with local files." -ForegroundColor Yellow
        return
    }

    if ($Target -eq "release") {
        $latestTag = Get-LatestReleaseTag
        if (-not $latestTag) {
            Write-Host "No stable release tag (vX.Y.Z) found. Falling back to origin/main." -ForegroundColor Yellow
            $Target = "main"
        } else {
            $headSha = (git rev-parse HEAD).Trim()
            $tagSha = (git rev-parse "${latestTag}^{commit}").Trim()
            if ($headSha -eq $tagSha) {
                Write-Host "Already on latest stable release $latestTag." -ForegroundColor Green
                return
            }
            git merge-base --is-ancestor $tagSha $headSha 2>$null
            if ($LASTEXITCODE -eq 0) {
                Write-Host "Current checkout ($prevRef) is newer than the latest stable release ($latestTag)." -ForegroundColor Yellow
                Write-Host "Skipping automatic downgrade. Run '.\deploy.ps1 -Mode update -Ref main' to track main, or '-Ref $latestTag' to switch explicitly." -ForegroundColor Yellow
                return
            }
            git checkout --quiet $latestTag
            Write-Host "Checked out stable release $latestTag (was $prevRef)." -ForegroundColor Green
            return
        }
    }

    if ($Target -eq "main") {
        git show-ref --verify --quiet refs/heads/main 2>$null
        if ($LASTEXITCODE -eq 0) {
            git checkout --quiet main
            git merge --ff-only origin/main
            if ($LASTEXITCODE -ne 0 -and $Strict) {
                throw "Fast-forward merge from origin/main failed."
            }
        } else {
            git checkout --quiet -B main origin/main
        }
        $sha = (git rev-parse --short HEAD).Trim()
        Write-Host "Updated to latest main ($sha, was $prevRef)." -ForegroundColor Green
        return
    }

    git rev-parse -q --verify "refs/tags/$Target" 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Release tag '$Target' was not found. Run 'git tag -l `"v*`" --sort=-v:refname' to list available releases."
    }
    git checkout --quiet $Target
    Write-Host "Checked out release tag $Target (was $prevRef)." -ForegroundColor Green
}

function Invoke-Backup {
    $backupDir = Join-Path $Root "backups"
    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
    $ts = Get-Date -Format "yyyy-MM-dd_HHmm"
    $out = Join-Path $backupDir "brewkeller_sqlite_$ts.sqlite3"
    docker cp brewkeller:/data/brewkeller.sqlite3 $out
    if ($LASTEXITCODE -ne 0) {
        throw "Backup failed. Verify that the 'brewkeller' container exists."
    }
    Write-Host "Backup saved to $out" -ForegroundColor Green
}

function Wait-ForHealth {
    Write-Host "Waiting for BrewKeller health check (/api/health)..." -ForegroundColor Cyan
    for ($i = 0; $i -lt 30; $i++) {
        docker compose exec -T brewkeller python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" 2>$null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "Health check passed. Running $(Get-CurrentRefLabel)." -ForegroundColor Green
            return $true
        }
        Start-Sleep -Seconds 1
    }
    Write-Host "Health check did not pass within 30 seconds. Recent logs:" -ForegroundColor Yellow
    docker compose logs --tail=30 brewkeller
    return $false
}

function Get-LanIp {
    try {
        $ip = Get-NetIPAddress -AddressFamily IPv4 |
            Where-Object { $_.InterfaceAlias -notmatch "Loopback|vEthernet" -and $_.IPAddress -notmatch "^169\.254\." } |
            Select-Object -First 1 -ExpandProperty IPAddress
        if ($ip) { return $ip }
    } catch {}
    return "localhost"
}

switch ($Mode) {
    "local" {
        if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
            throw "Docker Desktop is required for Docker deployment. Install Docker Desktop or use .\start.ps1 for local development."
        }
        Sync-RepoTarget -Strict $false -Target (Resolve-UpdateTarget)
        if (-not (Test-Path $EnvFile)) {
            $lanIp = Get-LanIp
            $secret = New-RandomHex 32
            @(
                "# Generated by deploy.ps1 (Local / LAN)"
                "BREWKELLER_PORT=$Port"
                "BREWKELLER_SECRET_KEY=$secret"
                "BREWKELLER_PUBLIC_BASE_URL=http://${lanIp}:$Port"
                "BREWKELLER_AUTH_ENABLED=true"
                "BREWKELLER_SEED_DEMO_DATA=false"
                "BREWKELLER_UPDATE_CHANNEL=release"
            ) | Set-Content -Path $EnvFile -Encoding UTF8
            Write-Host "Created local .env (LAN QR URL: http://${lanIp}:$Port)" -ForegroundColor Green
        }
        Write-Host "Building and starting BrewKeller container..." -ForegroundColor Cyan
        docker compose up -d --build
        Wait-ForHealth | Out-Null
        Write-Host ""
        Write-Host "BrewKeller is running at http://localhost:$Port" -ForegroundColor Green
    }

    "update" {
        $prevRef = Get-CurrentRefLabel
        $target = Resolve-UpdateTarget

        if (-not $SkipBackup) {
            $running = docker compose ps --status running --services 2>$null
            if ($running) {
                Write-Host "Creating pre-update database backup..." -ForegroundColor Cyan
                try {
                    Invoke-Backup
                } catch {
                    Write-Host "Pre-update backup failed. Continuing update." -ForegroundColor Yellow
                }
            }
        }

        Sync-RepoTarget -Strict $true -Target $target
        docker compose up -d --build --remove-orphans
        if (-not (Wait-ForHealth)) {
            $rollbackRef = ($prevRef -split " ")[0]
            throw "Update health check failed. Roll back with: .\deploy.ps1 -Mode update -Ref $rollbackRef"
        }
        Write-Host "BrewKeller update complete." -ForegroundColor Green
    }

    "backup" {
        Invoke-Backup
    }

    "status" {
        Write-Host "Checked out ref: $(Get-CurrentRefLabel) (channel: $(Resolve-UpdateTarget))" -ForegroundColor Cyan
        docker compose ps
    }

    "push" {
        if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
            throw "Git is not installed. Please install Git first."
        }
        if (-not (Test-Path (Join-Path $Root ".git"))) {
            throw "This folder is not a Git repository."
        }

        if ($RepoUrl) {
            $existing = git remote 2>$null
            if ($existing -contains "origin") {
                git remote set-url origin $RepoUrl
            } else {
                git remote add origin $RepoUrl
            }
        }

        $branch = (git rev-parse --abbrev-ref HEAD).Trim()
        if ($branch -eq "main" -or $branch -eq "HEAD") {
            throw "Direct pushes to 'main' or detached HEAD are blocked. Create a feature branch first (for example: git checkout -b feat/my-change) and open a Pull Request."
        }

        # Clean stale local SQLite test files before staging
        Remove-Item -ErrorAction SilentlyContinue (Join-Path $Root "backend\brewkeller.sqlite3")
        Remove-Item -ErrorAction SilentlyContinue (Join-Path $Root "backend\brewforge.sqlite3")

        $pending = git status --porcelain
        if ($pending) {
            if (-not $CommitMessage -or $CommitMessage.Trim() -eq "Update BrewKeller") {
                throw "Provide a specific Conventional Commit message via -CommitMessage (for example: 'feat: add release channel support')."
            }
            git add .
            Write-Host "`nStaged files summary:" -ForegroundColor Yellow
            git status --short
            git commit -m $CommitMessage.Trim()
        } else {
            Write-Host "No uncommitted changes. Pushing existing commits on '$branch'." -ForegroundColor Yellow
        }

        $remotes = git remote 2>$null
        if ($remotes -contains "origin") {
            git push -u origin $branch
            Write-Host "Pushed branch '$branch' to origin. Open a Pull Request to merge into 'main'." -ForegroundColor Green
        } else {
            Write-Host "No 'origin' remote is configured. Re-run with: .\deploy.ps1 -Mode push -RepoUrl https://github.com/cloasdata/brewkeller.git" -ForegroundColor Yellow
        }
    }
}
