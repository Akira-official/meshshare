# Builds the Mesh Share Windows installer end-to-end.
#
# Produces a single self-contained installer that bundles the frozen Python backend + the web
# UI + Electron, so the target (admin) PC needs no Python or Node. Also emits latest.yml +
# .blockmap for auto-update.
#
# Usage (from anywhere):
#   powershell -ExecutionPolicy Bypass -File scripts\build-installer.ps1
#
# To release an UPDATE: bump "version" in apps/desktop/package.json (and apps/server/pyproject
# + root package.json to keep them in sync), re-run this, then upload the three release files
# (Setup .exe, latest.yml, .blockmap) to your update feed URL.

$ErrorActionPreference = "Stop"
$root   = Split-Path -Parent $PSScriptRoot
$server = Join-Path $root "apps\server"

function Assert-Ok($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)." } }

# electron-builder's signing toolkit contains macOS symlinks, which Windows refuses to create
# without administrator rights, and the build then fails. Unpack it once without the macOS part.
function Initialize-WinCodeSign {
    $cache = Join-Path $env:LOCALAPPDATA "electron-builder\Cache\winCodeSign"
    $target = Join-Path $cache "winCodeSign-2.6.0"
    if (Test-Path $target) { return }
    New-Item -ItemType Directory -Force $cache | Out-Null
    $archive = Join-Path $cache "winCodeSign-2.6.0.7z"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = "SilentlyContinue"
    Invoke-WebRequest -UseBasicParsing -OutFile $archive "https://github.com/electron-userland/electron-builder-binaries/releases/download/winCodeSign-2.6.0/winCodeSign-2.6.0.7z"
    if ((Get-FileHash $archive -Algorithm SHA256).Hash -ne "cdaec7154dda7cc31f88d886e2489379a0625a737d610b5ae7f62a12f16743a4") { throw "The signing toolkit download is damaged." }
    $sevenZip = Get-ChildItem (Join-Path $root "node_modules\.pnpm") -Filter "7zip-bin@*" |
        ForEach-Object { Join-Path $_.FullName "node_modules\7zip-bin\win\x64\7za.exe" } | Select-Object -First 1
    & $sevenZip x -bd -y "-xr!darwin" $archive "-o$target" | Out-Null
    if ($LASTEXITCODE -ne 0) { Remove-Item $target -Recurse -Force; throw "Could not unpack the signing toolkit." }
}

$venvPy = Join-Path $server ".venv\Scripts\python.exe"

Write-Host "[1/4] Building the web UI..." -ForegroundColor Cyan
Push-Location $root
pnpm run build:web
Assert-Ok "Web build"
Pop-Location

Write-Host "[2/4] Freezing the backend with PyInstaller..." -ForegroundColor Cyan
Push-Location $server
if (Test-Path $venvPy) {
    & $venvPy -m pip install --quiet --disable-pip-version-check pyinstaller
    & $venvPy -m PyInstaller packaging\meshshare-server.spec --noconfirm
    Assert-Ok "Backend packaging"
} elseif (Get-Command uv -ErrorAction SilentlyContinue) {
    uv run pyinstaller packaging\meshshare-server.spec --noconfirm
    Assert-Ok "Backend packaging"
} else {
    throw "Neither apps/server/.venv nor 'uv' found. Set up the Python env first."
}
Pop-Location

Write-Host "[3/4] Bundling the UI next to the frozen backend..." -ForegroundColor Cyan
$webDest = Join-Path $server "dist\meshshare-server\web"
New-Item -ItemType Directory -Force $webDest | Out-Null
Copy-Item (Join-Path $root "apps\web\dist\*") $webDest -Recurse -Force

Write-Host "[4/4] Building the Windows installer (electron-builder)..." -ForegroundColor Cyan
Push-Location $root
Initialize-WinCodeSign
pnpm --filter=@meshshare/desktop run package
Assert-Ok "Installer build"
Pop-Location

Write-Host "`nDone! Installer:" -ForegroundColor Green
Get-ChildItem (Join-Path $root "apps\desktop\release") -Filter "*Setup*.exe" |
    ForEach-Object { "  {0}  ({1:N1} MB)" -f $_.FullName, ($_.Length / 1MB) }
