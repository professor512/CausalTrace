# CausalTrace — Python environment bootstrap (CT-0.2.4), Windows/PowerShell version
# Usage (from repo root, in VS Code's PowerShell terminal):
#   .\setup_env.ps1

$ErrorActionPreference = "Stop"

$VenvDir = "venv"

# Prefer the py launcher (standard on Windows Python installs) pinned to 3.12
$PythonCmd = "py"
$PythonArgs = "-3.12"

try {
    & $PythonCmd $PythonArgs --version | Out-Null
} catch {
    Write-Host "Could not find Python 3.12 via the 'py' launcher." -ForegroundColor Red
    Write-Host "Install it from https://www.python.org/downloads/ (check 'Add py.exe to PATH')," -ForegroundColor Yellow
    Write-Host "or edit this script to point at your python.exe directly." -ForegroundColor Yellow
    exit 1
}

Write-Host "-> Creating virtualenv at .\$VenvDir"
& $PythonCmd $PythonArgs -m venv $VenvDir

Write-Host "-> Activating virtualenv"
& ".\$VenvDir\Scripts\Activate.ps1"

Write-Host "-> Upgrading pip"
python -m pip install --upgrade pip

Write-Host "-> Installing dev dependencies (includes runtime deps via -r)"
pip install -r requirements-dev.txt

Write-Host ""
Write-Host "Done. This shell is already activated." -ForegroundColor Green
Write-Host "Next time, activate with:  .\venv\Scripts\Activate.ps1"
Write-Host "Deactivate with:           deactivate"
Write-Host "Run tests with:            pytest"
