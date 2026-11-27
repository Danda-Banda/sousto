#!/usr/bin/env bash
# Spuštění na Linuxu a macOS: bash start.sh
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env
exec ./.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
