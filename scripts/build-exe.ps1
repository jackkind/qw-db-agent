param(
    [switch]$Clean
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$Main = Join-Path $ProjectRoot "main.py"
$DistDir = Join-Path $ProjectRoot "dist"
$BuildDir = Join-Path $ProjectRoot "build"
$SpecFile = Join-Path $ProjectRoot "db-agent.spec"
$ExeFile = Join-Path $DistDir "db-agent.exe"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Python virtual environment not found: $Python"
}

if (-not (Test-Path -LiteralPath $Main)) {
    throw "Agent entrypoint not found: $Main"
}

if ($Clean) {
    if (Test-Path -LiteralPath $BuildDir) {
        Remove-Item -LiteralPath $BuildDir -Recurse -Force
    }
    if (Test-Path -LiteralPath $DistDir) {
        Remove-Item -LiteralPath $DistDir -Recurse -Force
    }
    if (Test-Path -LiteralPath $SpecFile) {
        Remove-Item -LiteralPath $SpecFile -Force
    }
}

& $Python -m pip install pyinstaller
if ($LASTEXITCODE -ne 0) {
    throw "Failed to install PyInstaller."
}

$env:DB_AGENT_HOME = $ProjectRoot
$env:PYTHONWARNINGS = "ignore"

& $Python -m PyInstaller `
    --onefile `
    --clean `
    --name db-agent `
    --distpath $DistDir `
    --workpath $BuildDir `
    --specpath $ProjectRoot `
    --hidden-import oracledb `
    --hidden-import cryptography `
    --hidden-import cryptography.hazmat.backends.openssl `
    --hidden-import cryptography.hazmat.primitives.kdf.pbkdf2 `
    --hidden-import cryptography.hazmat.primitives.ciphers `
    --hidden-import cryptography.hazmat.primitives.ciphers.algorithms `
    --hidden-import cryptography.hazmat.primitives.ciphers.modes `
    --hidden-import cryptography.hazmat.primitives.hashes `
    --collect-submodules cryptography `
    --collect-data cryptography `
    --hidden-import psycopg2 `
    --hidden-import pymysql `
    --hidden-import dotenv `
    $Main

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed."
}

if (-not (Test-Path -LiteralPath $ExeFile)) {
    throw "Build completed but exe not found: $ExeFile"
}

Write-Host "Built: $ExeFile"

& $ExeFile --list-dbs --format json
if ($LASTEXITCODE -ne 0) {
    throw "Smoke test failed."
}
