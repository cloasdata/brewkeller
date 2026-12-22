<#
.SYNOPSIS
    Builds a self-contained Windows Portable ZIP for BrewKeller (Embedded Python + React SPA + System Tray).
.DESCRIPTION
    Produces `BrewKeller-v<Version>-windows-x64.zip` and a `.sha256` checksum file.
    End users only download, unzip, and double-click `Start-BrewKeller.bat` — no Python,
    Node.js, or Docker installation is required.
.EXAMPLE
    .\packaging\windows\build_portable.ps1
    .\packaging\windows\build_portable.ps1 -Version 0.3.0 -SkipFrontendBuild
#>
[CmdletBinding()]
param(
    [string]$Version = "",
    [string]$PythonVersion = "3.12.10",
    [string]$OutputDir = "",
    [string]$CacheDir = "",
    [switch]$SkipFrontendBuild,
    [switch]$SkipSmokeTest
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-StrictMode -Version Latest

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$PackagingDir = $PSScriptRoot

if (-not $OutputDir) {
    $OutputDir = Join-Path $RepoRoot "dist\windows"
}
if (-not $CacheDir) {
    $CacheDir = Join-Path $RepoRoot ".cache\windows-portable"
}

function Resolve-AppVersion {
    param([string]$Requested)
    if ($Requested) {
        return $Requested.Trim().TrimStart("v", "V")
    }
    $configPy = Join-Path $BackendDir "src\brewkeller\config.py"
    $content = Get-Content -Path $configPy -Raw -Encoding UTF8
    if ($content -match 'app_version:\s*str\s*=\s*"([^"]+)"') {
        return $Matches[1]
    }
    throw "Could not determine app_version from $configPy; pass -Version explicitly."
}

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$ArgumentList = @(),
        [string]$WorkingDirectory = $RepoRoot
    )
    Push-Location $WorkingDirectory
    try {
        & $FilePath @ArgumentList
        if ($LASTEXITCODE -ne 0) {
            throw "Command failed with exit code ${LASTEXITCODE}: $FilePath $($ArgumentList -join ' ')"
        }
    }
    finally {
        Pop-Location
    }
}

function Get-DownloadedFile {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [Parameter(Mandatory = $true)][string]$Destination
    )
    if (Test-Path $Destination) {
        Write-Host "  [cache] Using $Destination" -ForegroundColor DarkGray
        return
    }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Destination) | Out-Null
    Write-Host "  [download] $Url" -ForegroundColor Cyan
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $Url -OutFile $Destination -UseBasicParsing
}

$ResolvedVersion = Resolve-AppVersion -Requested $Version
$ZipName = "BrewKeller-v$ResolvedVersion-windows-x64.zip"
$OutputZip = Join-Path $OutputDir $ZipName
$OutputSha = "$OutputZip.sha256"

Write-Host ""
Write-Host "=== Building BrewKeller Windows Portable ZIP (v$ResolvedVersion) ===" -ForegroundColor Yellow
Write-Host "  Python Embed : $PythonVersion (win_amd64)"
Write-Host "  Output ZIP   : $OutputZip"
Write-Host ""

# 1. Build React / Vite Frontend
if (-not $SkipFrontendBuild) {
    Write-Host "[1/8] Building React frontend..." -ForegroundColor Cyan
    if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
        Invoke-Checked -FilePath "npm" -ArgumentList @("ci", "--no-audit", "--no-fund") -WorkingDirectory $FrontendDir
    }
    Invoke-Checked -FilePath "npm" -ArgumentList @("run", "build") -WorkingDirectory $FrontendDir
}
else {
    Write-Host "[1/8] Skipping frontend build (-SkipFrontendBuild)." -ForegroundColor DarkGray
}

$FrontendDist = Join-Path $FrontendDir "dist"
if (-not (Test-Path (Join-Path $FrontendDist "index.html"))) {
    throw "Built frontend missing at $FrontendDist\index.html"
}

# 2. Download official Embeddable Python & get-pip.py
Write-Host "[2/8] Fetching official Embeddable Python $PythonVersion..." -ForegroundColor Cyan
$EmbedZipName = "python-$PythonVersion-embed-amd64.zip"
$EmbedZipUrl = "https://www.python.org/ftp/python/$PythonVersion/$EmbedZipName"
$EmbedZipCache = Join-Path $CacheDir $EmbedZipName
$GetPipCache = Join-Path $CacheDir "get-pip.py"

Get-DownloadedFile -Url $EmbedZipUrl -Destination $EmbedZipCache
Get-DownloadedFile -Url "https://bootstrap.pypa.io/get-pip.py" -Destination $GetPipCache

# 3. Prepare clean staging directory
Write-Host "[3/8] Preparing portable staging layout..." -ForegroundColor Cyan
$StageParent = Join-Path $OutputDir "_stage"
$BundleRoot = Join-Path $StageParent "BrewKeller"
$RuntimeDir = Join-Path $BundleRoot "runtime"
$AppDir = Join-Path $BundleRoot "app"
$StaticDir = Join-Path $BundleRoot "static"
$DataDir = Join-Path $BundleRoot "data"

if (Test-Path $StageParent) {
    Remove-Item -Recurse -Force $StageParent
}
New-Item -ItemType Directory -Force -Path $RuntimeDir, $AppDir, $StaticDir, $DataDir | Out-Null

Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::ExtractToDirectory($EmbedZipCache, $RuntimeDir)

# Configure python3XY._pth so site-packages and ..\app are always on sys.path
$PthFile = Get-ChildItem -Path $RuntimeDir -Filter "python*._pth" | Select-Object -First 1
if (-not $PthFile) {
    throw "Could not locate python*._pth inside $RuntimeDir"
}
$StdLibZip = Get-ChildItem -Path $RuntimeDir -Filter "python*.zip" | Select-Object -First 1
if (-not $StdLibZip) {
    throw "Could not locate python*.zip inside $RuntimeDir"
}
@(
    $StdLibZip.Name
    "."
    "Lib\site-packages"
    "..\app"
    "import site"
) | Set-Content -Path $PthFile.FullName -Encoding ASCII

$EmbeddedPython = Join-Path $RuntimeDir "python.exe"
if (-not (Test-Path $EmbeddedPython)) {
    throw "Embedded python.exe not found at $EmbeddedPython"
}

# 4. Bootstrap pip & install third-party runtime dependencies from backend/pyproject.toml
Write-Host "[4/8] Installing Python runtime & Windows tray dependencies..." -ForegroundColor Cyan
$ReqFile = Join-Path $StageParent "requirements-portable.txt"

# Clear any host Python env vars so the embedded runtime stays 100% isolated
$PrevPythonPath = $env:PYTHONPATH
$PrevPythonHome = $env:PYTHONHOME
$env:PYTHONPATH = ""
$env:PYTHONHOME = ""

try {
    Invoke-Checked -FilePath $EmbeddedPython -ArgumentList @($GetPipCache, "--no-warn-script-location", "--no-cache-dir")

    $ExtractDepsScript = @"
import pathlib, tomllib
data = tomllib.loads(pathlib.Path(r'$BackendDir\pyproject.toml').read_text(encoding='utf-8'))
deps = list(data['project']['dependencies'])
deps.extend(data['project'].get('optional-dependencies', {}).get('windows-portable', []))
pathlib.Path(r'$ReqFile').write_text('\n'.join(deps) + '\n', encoding='utf-8')
"@
    Invoke-Checked -FilePath $EmbeddedPython -ArgumentList @("-c", $ExtractDepsScript)

    Invoke-Checked -FilePath $EmbeddedPython -ArgumentList @(
        "-m", "pip", "install",
        "--no-cache-dir",
        "--no-compile",
        "--prefer-binary",
        "--no-warn-script-location",
        "-r", $ReqFile
    )

    # 5. Copy BrewKeller backend package, frontend SPA, icon, launcher & README
    Write-Host "[5/8] Bundling BrewKeller backend, static frontend & tray icon..." -ForegroundColor Cyan
    $DestPkgDir = Join-Path $AppDir "brewkeller"
    Copy-Item -Path (Join-Path $BackendDir "src\brewkeller") -Destination $DestPkgDir -Recurse -Force
    Get-ChildItem -Path $DestPkgDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
    Get-ChildItem -Path $DestPkgDir -Recurse -File -Include "*.pyc", "*.pyo" | Remove-Item -Force

    Copy-Item -Path (Join-Path $FrontendDist "*") -Destination $StaticDir -Recurse -Force
    Copy-Item -Path (Join-Path $PackagingDir "run_portable.py") -Destination (Join-Path $AppDir "run_portable.py") -Force
    Copy-Item -Path (Join-Path $PackagingDir "Start-BrewKeller.bat") -Destination (Join-Path $BundleRoot "Start-BrewKeller.bat") -Force

    $ReadmeText = (Get-Content -Path (Join-Path $PackagingDir "README.txt") -Raw -Encoding UTF8).Replace("__VERSION__", $ResolvedVersion)
    [System.IO.File]::WriteAllText((Join-Path $BundleRoot "README.txt"), $ReadmeText, [System.Text.UTF8Encoding]::new($false))

    # Generate a crisp multi-size Windows .ico from frontend/public/brewkeller-logo.jpg
    $LogoSrc = Join-Path $FrontendDir "public\brewkeller-logo.jpg"
    $IconDest = Join-Path $AppDir "brewkeller.ico"
    if (Test-Path $LogoSrc) {
        $IconScript = @"
from PIL import Image, ImageDraw
src = Image.open(r'$LogoSrc').convert('RGBA')
w, h = src.size
mx, my = int(w * 0.16), int(h * 0.14)
cropped = src.crop((mx, my, w - mx, h - my))
size = 256
icon_img = cropped.resize((size, size), Image.Resampling.LANCZOS)
mask = Image.new('L', (size, size), 0)
draw = ImageDraw.Draw(mask)
draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=48, fill=255)
icon_img.putalpha(mask)
icon_img.save(
    r'$IconDest',
    format='ICO',
    sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
)
"@
        Invoke-Checked -FilePath $EmbeddedPython -ArgumentList @("-B", "-c", $IconScript)
    }

    # 6. Trim pip / build tooling and bytecode caches to keep the ZIP compact
    Write-Host "[6/8] Pruning build-only files from embedded runtime..." -ForegroundColor Cyan
    $SitePackages = Join-Path $RuntimeDir "Lib\site-packages"
    $PrunePatterns = @(
        "pip", "pip-*.dist-info",
        "wheel", "wheel-*.dist-info",
        "setuptools", "setuptools-*.dist-info",
        "pkg_resources", "_distutils_hack", "distutils-precedence.pth"
    )
    foreach ($pattern in $PrunePatterns) {
        Get-ChildItem -Path $SitePackages -Filter $pattern -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
    }
    $ScriptsDir = Join-Path $RuntimeDir "Scripts"
    if (Test-Path $ScriptsDir) {
        Remove-Item -Recurse -Force $ScriptsDir
    }
    Get-ChildItem -Path $SitePackages -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
    Get-ChildItem -Path $SitePackages -Recurse -File -Include "*.pyc", "*.pyo" -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue

    # Verify isolated runtime imports & tray icon loading cleanly (without generating __pycache__)
    Invoke-Checked -FilePath $EmbeddedPython -ArgumentList @(
        "-B", "-c",
        "from pathlib import Path; import brewkeller.main, brewkeller.desktop_launcher as dl, pystray, PIL, aiosqlite, uvicorn, sqlalchemy, litestar; img = dl._load_tray_image(dl.resolve_portable_paths(Path(r'$BundleRoot'))); assert img.size[0] >= 16; print('Runtime import & tray icon check OK')"
    )

    # 7. Automated end-to-end smoke test in an isolated temp copy (keeps bundle data/ clean)
    if (-not $SkipSmokeTest) {
        Write-Host "[7/8] Running portable bundle smoke test..." -ForegroundColor Cyan
        $SmokeDir = Join-Path $OutputDir "_smoke"
        if (Test-Path $SmokeDir) {
            Remove-Item -Recurse -Force $SmokeDir
        }
        Copy-Item -Path $BundleRoot -Destination $SmokeDir -Recurse -Force

        $SmokePort = 18432
        $SmokeProc = Start-Process `
            -FilePath "cmd.exe" `
            -ArgumentList @("/c", "`"$(Join-Path $SmokeDir 'Start-BrewKeller.bat')`" --no-tray --no-browser --port $SmokePort") `
            -WorkingDirectory $SmokeDir `
            -PassThru `
            -WindowStyle Hidden

        try {
            $Ready = $false
            for ($i = 0; $i -lt 60; $i++) {
                if ($SmokeProc.HasExited) {
                    $LogDump = if (Test-Path (Join-Path $SmokeDir "data\brewkeller.log")) {
                        Get-Content (Join-Path $SmokeDir "data\brewkeller.log") -Raw
                    } else { "<no log>" }
                    throw "Portable server exited prematurely (code $($SmokeProc.ExitCode)). Log:`n$LogDump"
                }
                try {
                    $HealthResp = Invoke-RestMethod -Uri "http://127.0.0.1:$SmokePort/api/health" -TimeoutSec 2
                    if ($HealthResp.database_dialect -eq "sqlite") {
                        $Ready = $true
                        break
                    }
                }
                catch {
                    Start-Sleep -Milliseconds 300
                }
            }
            if (-not $Ready) {
                throw "Portable server did not respond on http://127.0.0.1:$SmokePort/api/health"
            }

            $AuthStatus = Invoke-RestMethod -Uri "http://127.0.0.1:$SmokePort/api/auth/status" -TimeoutSec 3
            if ($AuthStatus.auth_enabled -ne $false -or $AuthStatus.authenticated -ne $true) {
                throw "Expected auth_enabled=false and authenticated=true; got: $($AuthStatus | ConvertTo-Json -Compress)"
            }

            $SpaResp = Invoke-WebRequest -Uri "http://127.0.0.1:$SmokePort/" -UseBasicParsing -TimeoutSec 3
            if ($SpaResp.StatusCode -ne 200 -or $SpaResp.Content -notmatch "BrewKeller") {
                throw "SPA root check failed (HTTP $($SpaResp.StatusCode))"
            }
            $ContentDisp = ($SpaResp.Headers["Content-Disposition"] -join ", ")
            if ($ContentDisp -notmatch "inline") {
                throw "Expected inline Content-Disposition header on SPA root (got: $ContentDisp)"
            }

            $LogoResp = Invoke-WebRequest -Uri "http://127.0.0.1:$SmokePort/brewkeller-logo.jpg" -UseBasicParsing -TimeoutSec 3
            $LogoType = ($LogoResp.Headers["Content-Type"] -join ", ")
            if ($LogoType -notmatch "image/jpeg") {
                throw "Expected image/jpeg for brewkeller-logo.jpg (got: $LogoType)"
            }

            $DashResp = Invoke-RestMethod -Uri "http://127.0.0.1:$SmokePort/api/dashboard" -TimeoutSec 3
            if ($null -eq $DashResp.current_year_brewed_liters) {
                throw "Dashboard API response missing expected metrics"
            }

            foreach ($expectedFile in @("data\brewkeller.env", "data\brewkeller.sqlite3", "data\brewkeller.log")) {
                if (-not (Test-Path (Join-Path $SmokeDir $expectedFile))) {
                    throw "Expected portable runtime artifact missing: $expectedFile"
                }
            }
            Write-Host "  [ok] Smoke test passed (SQLite + auth_enabled=false + inline SPA + dashboard API)." -ForegroundColor Green
        }
        finally {
            $RuntimeJson = Join-Path $SmokeDir "data\runtime.json"
            if (Test-Path $RuntimeJson) {
                try {
                    $RtInfo = Get-Content $RuntimeJson -Raw | ConvertFrom-Json
                    if ($RtInfo.pid) {
                        Stop-Process -Id $RtInfo.pid -Force -ErrorAction SilentlyContinue
                    }
                } catch {}
            }
            if ($SmokeProc -and -not $SmokeProc.HasExited) {
                Stop-Process -Id $SmokeProc.Id -Force -ErrorAction SilentlyContinue
            }
            Start-Sleep -Milliseconds 500
            Remove-Item -Recurse -Force $SmokeDir -ErrorAction SilentlyContinue
        }
    }
    else {
        Write-Host "[7/8] Skipping smoke test (-SkipSmokeTest)." -ForegroundColor DarkGray
    }
}
finally {
    $env:PYTHONPATH = $PrevPythonPath
    $env:PYTHONHOME = $PrevPythonHome
}

# 8. Package final ZIP archive + SHA-256 checksum
Write-Host "[8/8] Creating portable ZIP archive..." -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
if (Test-Path $OutputZip) {
    Remove-Item -Force $OutputZip
}

[System.IO.Compression.ZipFile]::CreateFromDirectory(
    $BundleRoot,
    $OutputZip,
    [System.IO.Compression.CompressionLevel]::Optimal,
    $true
)

$Sha256 = (Get-FileHash -Path $OutputZip -Algorithm SHA256).Hash.ToLowerInvariant()
[System.IO.File]::WriteAllText($OutputSha, "$Sha256  $ZipName`n", [System.Text.UTF8Encoding]::new($false))

# Clean staging folder
Remove-Item -Recurse -Force $StageParent -ErrorAction SilentlyContinue

$ZipSizeMb = [Math]::Round((Get-Item $OutputZip).Length / 1MB, 2)
Write-Host ""
Write-Host "=== Windows Portable Build Complete ===" -ForegroundColor Green
Write-Host "  Archive : $OutputZip ($ZipSizeMb MB)"
Write-Host "  SHA-256 : $Sha256"
Write-Host ""
