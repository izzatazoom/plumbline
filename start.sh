#!/usr/bin/env bash
# Starts Plumbline on Linux and keeps it running. Add --no-browser to open no page.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
export PYTHONUTF8=1
py=.venv-linux/bin/python
[ -x "$py" ] || { echo "Run this first: bash setup-arch.sh"; exit 1; }
awake=()                                  # keeps the laptop awake while Plumbline runs, also with the lid closed
stay=(systemd-inhibit --what=idle:sleep:handle-lid-switch --who=Plumbline "--why=Prices and alerts")
if "${stay[@]}" true 2>/dev/null; then awake=("${stay[@]}"); else echo "Note: could not stop the laptop from sleeping. Keep the lid open."; fi
if [ "${1:-}" != "--no-browser" ]; then (sleep 6; xdg-open http://localhost:8765 >/dev/null 2>&1 || true) & fi
while true; do
  code=0
  "${awake[@]}" "$py" -m server || code=$?
  if [ "$code" = 3 ]; then exit 0; fi     # already running in another window
  if [ "$code" = 130 ]; then exit 0; fi   # Ctrl+C
  echo "Plumbline stopped. Restarting in 10 seconds. Press Ctrl+C to stop it for good."
  sleep 10
done
