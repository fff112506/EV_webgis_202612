$ErrorActionPreference = 'Stop'
$projectPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $projectPython)) { throw 'Run .\setup.ps1 first.' }
if (-not (Test-Path (Join-Path $PSScriptRoot 'backend\.env'))) { throw 'Create backend/.env from backend/.env.example and configure the services.' }
if (-not (Test-Path (Join-Path $PSScriptRoot 'frontend\dist\index.html'))) { throw 'Run npm run build in frontend first.' }
Push-Location (Join-Path $PSScriptRoot 'backend')
$previousProjData = $env:PROJ_DATA
$previousProjLib = $env:PROJ_LIB
$previousGdalData = $env:GDAL_DATA
try {
    # Use the data shipped with Rasterio's own GDAL/PROJ binaries when available.
    $rasterio = Join-Path $PSScriptRoot '.venv\Lib\site-packages\rasterio'
    $projData = Join-Path $rasterio 'proj_data'
    $gdalData = Join-Path $rasterio 'gdal_data'
    if (Test-Path -LiteralPath (Join-Path $projData 'proj.db')) {
        $env:PROJ_DATA = $projData
        $env:PROJ_LIB = $projData
    }
    if (Test-Path -LiteralPath $gdalData -PathType Container) {
        $env:GDAL_DATA = $gdalData
    }
    & $projectPython -m uvicorn app.main:app --host 127.0.0.1 --port 8000
} finally {
    $env:PROJ_DATA = $previousProjData
    $env:PROJ_LIB = $previousProjLib
    $env:GDAL_DATA = $previousGdalData
    Pop-Location
}
