#!/usr/bin/env bash
# CausalTrace — Python environment bootstrap (CT-0.2.4)
# Usage: ./setup_env.sh
set -euo pipefail

PYTHON_BIN="${PYTHON_BIN:-python3.12}"
VENV_DIR="venv"

if ! command -v "$PYTHON_BIN" &> /dev/null; then
  echo "❌ $PYTHON_BIN not found. Install Python 3.12, or set PYTHON_BIN to your interpreter:"
  echo "   PYTHON_BIN=python3.11 ./setup_env.sh"
  exit 1
fi

echo "→ Creating virtualenv at ./$VENV_DIR using $($PYTHON_BIN --version)"
"$PYTHON_BIN" -m venv "$VENV_DIR"

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

echo "→ Upgrading pip"
pip install --upgrade pip

echo "→ Installing dev dependencies (includes runtime deps via -r)"
pip install -r requirements-dev.txt

echo ""
echo "✅ Done. Activate with:  source $VENV_DIR/bin/activate"
echo "   Deactivate with:      deactivate"
echo "   Run tests with:       pytest"
