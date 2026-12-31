# Arranca Manos al Carrito, creando el entorno si hace falta.
# Uso: .\run.ps1 [--demo] [--no-camera] ...

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Host "Creando entorno virtual..." -ForegroundColor Cyan
    python -m venv (Join-Path $root ".venv")
    & $python -m pip install --upgrade pip
    & $python -m pip install -r (Join-Path $root "requirements.txt")
}

& $python (Join-Path $root "main.py") @args
exit $LASTEXITCODE
