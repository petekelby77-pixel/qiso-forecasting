#!/usr/bin/env bash
# Make sure the QISO web service is up on $PORT (default 8742) and running the current code.
# Restarts it when it is down, unhealthy, or older than web_service.py. Never touches other services.
cd "$(dirname "$0")"
ROOT="$(pwd)"; PY="${PYTHON:-$ROOT/.venv/bin/python}"; PORT="${PORT:-8742}"
export QISO_LEDGER_PATH="${QISO_LEDGER_PATH:-$ROOT/data/ledger/prospective.db}"
mkdir -p logs
PIDFILE=logs/web_service.pid
ours() { [ -f "$PIDFILE" ] && pid=$(cat "$PIDFILE") && tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q web_service.py; }
healthy() { curl -fsS -m 5 "http://127.0.0.1:$PORT/healthz" 2>/dev/null | grep -q '"ok": *true' && curl -fsS -m 5 -o /dev/null "http://127.0.0.1:$PORT/api/live"; }
stale() { ours && [ web_service.py -nt "$PIDFILE" ]; }
if healthy && ! stale; then echo "web service OK on $PORT"; exit 0; fi
if ours; then echo "restarting web service (pid $(cat $PIDFILE))"; kill "$(cat $PIDFILE)"; sleep 1; fi
if curl -fsS -m 3 -o /dev/null "http://127.0.0.1:$PORT/" 2>/dev/null; then
  echo "port $PORT is held by a different service; set PORT to another port" >&2; exit 1
fi
PORT="$PORT" QISO_FULL_DAILY_RUN=0 nohup "$PY" web_service.py >> logs/web_service.log 2>&1 &
echo $! > "$PIDFILE"; sleep 2
healthy && echo "web service started on $PORT (pid $(cat $PIDFILE))" || { echo "web service failed to start" >&2; exit 1; }
