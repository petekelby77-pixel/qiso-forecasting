#!/usr/bin/env bash
# Zero-manual-step QISO deploy with test gate, live health check, and auto-rollback.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-$(pwd)/.venv/bin/python}"
PORT="${PORT:-8742}"
exec "$PY" auto_deploy.py --port "$PORT"
