$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    throw "Virtual environment not found. Run .\scripts\install.ps1 first."
}

Start-Process -FilePath ".\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "web_app:app", "--host", "127.0.0.1", "--port", "8766" `
    -WorkingDirectory $Root `
    -WindowStyle Hidden

Push-Location ".\frontend"
npm run dev
Pop-Location
