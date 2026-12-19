#!/usr/bin/env bash
# Start the QISO web server watchdog in the background (port 8742).
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd)"
PY="${PYTHON:-$ROOT/.venv/bin/python}"
PORT="${PORT:-8742}"
INTERVAL="${INTERVAL:-30}"
mkdir -p logs
PIDFILE=logs/watchdog.pid
if [ -f "$PIDFILE" ]; then
  OLD_PID="$(cat "$PIDFILE")"
  if tr "\0" " " < "/proc/$OLD_PID/cmdline" 2>/dev/null | grep -q qiso_watchdog.py; then
    echo "watchdog already running (pid $OLD_PID)"
    exit 0
  fi
fi
PORT="$PORT" nohup "$PY" qiso_watchdog.py --port "$PORT" --interval "$INTERVAL" >> logs/watchdog_stdout.log 2>&1 &
echo $! > "$PIDFILE"
echo "watchdog started (pid $(cat "$PIDFILE")) monitoring port $PORT every ${INTERVAL}s"
