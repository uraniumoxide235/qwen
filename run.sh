#!/usr/bin/env bash
# Launches the Qwen Chat app, creating/using a local virtualenv so
# nothing is installed system-wide.
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

if [ ! -d ".venv" ]; then
  python3 -m venv --system-site-packages .venv
  ./.venv/bin/pip install --upgrade pip >/dev/null
  ./.venv/bin/pip install -r requirements.txt
fi

exec ./.venv/bin/python main.py
