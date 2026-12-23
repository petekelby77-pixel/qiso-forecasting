#!/usr/bin/env bash
# QISO live mode: re-pull ESPN odds/scores/injuries + Kalshi asks every INTERVAL minutes during
# game windows, settle finished games, refresh picks + live board (/daily), keep the web service up.
# Usage: ./run_live.sh [--once]      INTERVAL=10 IDLE=30 UNTIL=23:59 SPORTS="nfl nba cfb" ./run_live.sh
# Stop: kill "$(cat logs/run_live.pid)"   (research only; nothing is posted or bet)
set -uo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd)"; PY="${PYTHON:-$ROOT/.venv/bin/python}"
SPORTS="${SPORTS:-nfl nba cfb cbb nhl soccer}"; DAYS="${DAYS:-2}"
INTERVAL="${INTERVAL:-10}"; IDLE="${IDLE:-30}"; UNTIL="${UNTIL:-23:59}"; PORT="${PORT:-8742}"
export QISO_LEDGER_PATH="${QISO_LEDGER_PATH:-$ROOT/data/ledger/prospective.db}"
ONCE=0; [ "${1:-}" = "--once" ] && ONCE=1
mkdir -p logs; echo $$ > logs/run_live.pid
LOG="logs/run_live-$(TZ=America/Los_Angeles date +%F).log"
while true; do
  {
    echo "=== live cycle $(date '+%F %T %Z')"
    DAY="$(TZ=America/Los_Angeles date +%F)"
    if ! ls reports/daily/"$DAY"_*.json >/dev/null 2>&1; then
      echo "no report for $DAY yet -> running ./run_daily.sh --no-serve"; ./run_daily.sh --no-serve >/dev/null 2>&1
    fi
    # shellcheck disable=SC2086
    "$PY" live_update.py --sports $SPORTS --days "$DAYS" > logs/live_feeds_last.json || echo "!!! live_update failed"
    "$PY" propose_kalshi_contracts.py > logs/kalshi_last.json || echo "!!! kalshi refresh failed"
    "$PY" settle_prospective.py --live-status data/live/live_status.json > logs/settle_last.json || echo "!!! settlement failed"
    "$PY" totals_forecast.py > logs/totals_last.json || echo "!!! totals forecast failed"
    "$PY" export_picks.py > /dev/null || echo "!!! export failed"
    "$PY" live_board.py > /dev/null || echo "!!! live board failed"
    "$PY" refresh_nb38.py "$DAY" > logs/nb38_last.json || echo "!!! NB-38 splits/injury refresh failed"
    PORT="$PORT" ./ensure_web.sh
    "$PY" - <<'PY'
import json
s=json.load(open('logs/settle_last.json')) if open('logs/settle_last.json').read().strip() else {}
f=json.load(open('data/live/feeds_status.json'))
print('coverage', {k:(v['in_progress'],v['final'],v['with_total']) for k,v in f['coverage'].items()}, '(live, final, with total) | settled this cycle:', s.get('settled'))
PY
  } >> "$LOG" 2>&1
  [ "$ONCE" = 1 ] && break
  NOW="$(TZ=America/Los_Angeles date +%H:%M)"
  if [[ "$NOW" > "$UNTIL" ]]; then echo "reached UNTIL=$UNTIL" >> "$LOG"; break; fi
  # Active window: a game is live or starts within 3 hours -> INTERVAL, otherwise IDLE.
  ACTIVE=$("$PY" -c "
import json,datetime as d
g=json.load(open('data/live/live_status.json'))['games']; now=d.datetime.now(d.timezone.utc)
def soon(x):
    try: return 0<=(d.datetime.fromisoformat(x['start_utc'].replace('Z','+00:00'))-now).total_seconds()<=3*3600
    except Exception: return False
print(int(any(x['state']=='in' or (x['state']=='pre' and soon(x)) for x in g)))" 2>/dev/null || echo 1)
  if [ "$ACTIVE" = 1 ]; then sleep $((INTERVAL*60)); else sleep $((IDLE*60)); fi
done
rm -f logs/run_live.pid
