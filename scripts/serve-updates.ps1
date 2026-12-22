# Serves the local update feed so an installed Mesh Share can find + download updates.
#
# This matches the TEST feed URL in apps/desktop/electron-builder.yml (http://127.0.0.1:8123).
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
