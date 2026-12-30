# Serves the local update feed so an installed Mesh Share can find + download updates.
#
# Installed copies normally read GitHub Releases. To point one at this feed, replace the contents of
# "C:\Program Files\Mesh Share\resources\app-update.yml" with:
#   provider: generic
#   url: http://127.0.0.1:8123
#   updaterCacheDirName: meshshare-updater
# Run this, leave it open, then launch the installed app — it will detect the newer version,
# show "Update available", download, and install on restart.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\serve-updates.ps1

$feed = Join-Path (Split-Path -Parent $PSScriptRoot) "update-test\feed"
if (-not (Test-Path (Join-Path $feed "latest.yml"))) {
    throw "No feed found at $feed. Build an installer first (scripts\build-installer.ps1) and copy latest.yml + the Setup .exe + .blockmap into update-test\feed."
}

Write-Host "Serving update feed:" -ForegroundColor Green
Write-Host "  $feed" -ForegroundColor Gray
Write-Host "  http://127.0.0.1:8123/latest.yml" -ForegroundColor Cyan
Write-Host "Leave this window running. Press Ctrl+C to stop." -ForegroundColor Yellow
Set-Location $feed
python -m http.server 8123 --bind 127.0.0.1
