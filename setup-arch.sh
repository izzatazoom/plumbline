#!/usr/bin/env bash
# Sets Plumbline up on Arch Linux. Safe to run again. It starts nothing and sends no alerts.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
command -v uv >/dev/null || { echo "Installing uv from Arch (asks for your password)"; sudo pacman -S --needed uv; }
[ -x .venv-linux/bin/python ] || uv venv --python 3.12 .venv-linux
uv pip install --python .venv-linux/bin/python -r requirements.txt
if [ ! -f web/dist/index.html ]; then
  command -v npm >/dev/null || sudo pacman -S --needed nodejs npm
  (cd web && npm ci && npm run build)
fi
[ -f .env ] && chmod 600 .env
PYTHONUTF8=1 .venv-linux/bin/python -m pytest -q tests/test_ctrader.py tests/test_core.py
echo
echo "Setup worked. Next: .venv-linux/bin/python tools/ctrader_login.py"
