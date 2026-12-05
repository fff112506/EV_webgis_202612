$ErrorActionPreference = 'Stop'
$projectPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $projectPython)) { throw 'Run .\setup.ps1 first.' }
if (-not (Test-Path (Join-Path $PSScriptRoot 'backend\.env'))) { throw 'Create backend/.env from backend/.env.example and configure the services.' }
if (-not (Test-Path (Join-Path $PSScriptRoot 'frontend\dist\index.html'))) { throw 'Run npm run build in frontend first.' }
Push-Location (Join-Path $PSScriptRoot 'backend')
try {
    & $projectPython -m uvicorn app.main:app --host 127.0.0.1 --port 8000
} finally { Pop-Location }
