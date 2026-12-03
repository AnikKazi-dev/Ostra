$ErrorActionPreference = "Stop"

$root = $PSScriptRoot
$frontend = Join-Path $root "frontend"
$frontendDist = Join-Path $root "frontend_dist"
$nodeModules = Join-Path $frontend "node_modules"

Push-Location $frontend
try {
    if (-not (Test-Path $nodeModules)) {
        npm install
        if ($LASTEXITCODE -ne 0) {
            throw "npm install failed."
        }
    }

    npm run build
    if ($LASTEXITCODE -ne 0) {
        throw "Frontend build failed."
    }
}
finally {
    Pop-Location
}

Set-Location $root
python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name Ostra `
    --distpath (Join-Path $root "release") `
    --workpath (Join-Path $root "build\pyinstaller") `
    --specpath (Join-Path $root "build") `
    --add-data "$frontendDist;frontend_dist" `
    --collect-all webview `
    --collect-all fitz `
    --collect-all pymupdf `
    --collect-all qdrant_client `
    --collect-submodules uvicorn `
    --collect-submodules langgraph `
    (Join-Path $root "desktop.py")

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed."
}

Write-Output "Built $root\release\Ostra.exe"
