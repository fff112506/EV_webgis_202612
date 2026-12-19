$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path '.venv\Scripts\python.exe')) {
        & python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Failed to create Python environment.' }
    }
    & .\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed.' }
    if (-not (Test-Path 'backend\.env')) {
        Copy-Item -LiteralPath 'backend\.env.example' -Destination 'backend\.env'
        Write-Warning 'Configure PostgreSQL/PostGIS and GeoServer in backend/.env.'
    }
    Set-Location frontend
    & npm.cmd ci
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
    & npm.cmd run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
} finally { Pop-Location }
