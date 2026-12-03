#!/usr/bin/env bash
# Starts Sousto on 127.0.0.1:8000 (Linux/macOS). Publish it only through a tunnel, see docs/HOSTING.md.
# Spustí Sousto na 127.0.0.1:8000 (Linux/macOS). Zveřejňuj ho jen přes tunel, viz docs/HOSTING.cs.md.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
[ -f .env ] || { cp .env.example .env; echo "Created .env from .env.example. Edit SITE_PASSWORD and start again. / Vytvořen .env, uprav SITE_PASSWORD a spusť znovu."; exit 1; }
exec .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
