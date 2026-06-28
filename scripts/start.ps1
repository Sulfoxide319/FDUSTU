param(
    [string]$HostName = "127.0.0.1",
    [int]$Port = 8766
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    throw "Virtual environment not found. Run .\scripts\install.ps1 first."
}

Write-Host "Starting Course Study Assistant at http://$HostName`:$Port"
& ".\.venv\Scripts\python.exe" -m uvicorn web_app:app --host $HostName --port $Port
