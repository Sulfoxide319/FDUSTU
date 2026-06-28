param(
    [switch]$SkipFrontendBuild
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt

if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw "npm is not installed. Install Node.js first, then run this script again."
}

Push-Location ".\frontend"
npm install
if (-not $SkipFrontendBuild) {
    npm run build
}
Pop-Location

Write-Host ""
Write-Host "Install complete."
Write-Host "Run .\scripts\start.ps1 and open http://127.0.0.1:8766"
