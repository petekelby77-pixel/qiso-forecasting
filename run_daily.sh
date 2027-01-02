#!/usr/bin/env bash
# QISO daily operational run: refresh -> settle -> forecast -> record -> audit -> export -> dashboard -> serve.
# Usage: ./run_daily.sh [--no-serve] [--offline]
#   SPORTS="nfl nba cfb" DAYS=2 PORT=8742 ./run_daily.sh
# Research/paper only. Nothing is published, posted, or bet.
set -uo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd)"
PY="${PYTHON:-$ROOT/.venv/bin/python}"
SPORTS="${SPORTS:-nfl nba cfb cbb nhl soccer}"
DAYS="${DAYS:-2}"
PORT="${PORT:-8742}"  # 8000/8010 are used by other local services on this box
SERVE=1; ONLINE=1
for arg in "$@"; do
  case "$arg" in
    --no-serve) SERVE=0 ;;
    --offline) ONLINE=0 ;;
    *) echo "unknown option $arg" >&2; exit 2 ;;
  esac
done
export QISO_LEDGER_PATH="${QISO_LEDGER_PATH:-$ROOT/data/ledger/prospective.db}"
[ -f "$ROOT/data/ledger/market.sqlite" ] && export QMI_LEDGER_PATH="${QMI_LEDGER_PATH:-$ROOT/data/ledger/market.sqlite}"
DAY="$(TZ=America/Los_Angeles date +%F)"
AUD="reports/daily/audits"; mkdir -p "$AUD" logs data/ledger
LOG="logs/run_daily-$DAY.log"
STATUS=0
CURRENT_STEP="startup"
step() { CURRENT_STEP="$*"; echo; echo "=== [$(date '+%F %T %Z')] $*"; }
run() { "$@" || { echo "!!! step failed (exit $?): $*"; STATUS=1; "$PY" -m qiso.run_status fail "$CURRENT_STEP" --command "$*" || true; return 1; }; }
export QISO_FULL_DAILY_RUN=1

if [ ! -x "$PY" ]; then
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
fi

{
echo "QISO daily run for Pacific date $DAY (sports: $SPORTS, days: $DAYS, online: $ONLINE)"
"$PY" -m qiso.run_status start "$DAY" || true

FRESH=""
if [ "$ONLINE" = 1 ]; then
  for s in $SPORTS; do
    step "refresh ESPN cache: $s"
    if run "$PY" refresh_qiso.py --sport "$s" --as-of "$DAY" --output data/espn_cache; then FRESH="$FRESH $s"; fi
  done
  step "settle prospective ledger from fresh ESPN final scoreboards"
  run "$PY" settle_prospective.py > "$AUD/prospective-settlement-$DAY.json"
fi

step "rebuild Win-Loss record (/record) from the graded prospective ledger"
run "$PY" -m qiso.record_rebuild > "$AUD/record-rebuild-$DAY.json"

step "rebuild against-the-spread (ATS) record for /record"
"$PY" -m qiso.ats_record > "$AUD/ats-record-$DAY.json" || echo "!!! ATS record rebuild failed (/record keeps the last ATS snapshot)"

if [ "$ONLINE" = 1 ]; then
  step "live feeds: ESPN odds + game status + injuries (optional The Odds API)"
  # shellcheck disable=SC2086
  run "$PY" live_update.py --sports $SPORTS --days "$DAYS" > "$AUD/live-feeds-$DAY.json"
fi

step "daily QISO forecast report"
EXTRA=()
[ -f config/contracts.json ] && EXTRA+=(--contracts config/contracts.json)
[ -f config/sportsbook_snapshot.csv ] && EXTRA+=(--sportsbook-snapshot config/sportsbook_snapshot.csv)
if [ "$ONLINE" = 1 ] && [ -n "$FRESH" ]; then
  # shellcheck disable=SC2086
  run "$PY" daily_qiso.py --as-of "$DAY" --history data/espn_cache --sports $FRESH --days "$DAYS" --online-fixtures "${EXTRA[@]}" --output reports/daily \
    || run "$PY" daily_qiso.py --as-of "$DAY" --history data/espn_cache --sports $FRESH --days "$DAYS" --output reports/daily
else
  echo "offline/cached mode: forecasts are NOT pregame-verified and will not enter the prospective ledger"
  # shellcheck disable=SC2086
  run "$PY" daily_qiso.py --as-of "$DAY" --history data/espn_cache --sports $SPORTS --days "$DAYS" --output reports/daily
fi

step "record frozen-candidate paper forecasts in the prospective ledger"
run "$PY" prospective_recorder.py --db "$QISO_LEDGER_PATH" > "$AUD/prospective-record-$DAY.json"

step "audits: forecast ledger, contract settlement, historical NFL, prospective paired audit"
run "$PY" forecast_ledger.py --history data/espn_cache --reports reports/daily > "$AUD/forecast-ledger-$DAY.json"
run "$PY" settle_qiso.py --history data/espn_cache --reports reports/daily --as-of "$DAY" > "$AUD/settlement-$DAY.json"
run "$PY" historical_audit.py > "$AUD/historical-nfl-$DAY.json"
run "$PY" -m challenger.prospective_audit --db "$QISO_LEDGER_PATH" > "$AUD/prospective-audit-$DAY.json"

step "totals v2: weekly out-of-sample validation (if stale) + projections for today's fixtures"
if [ ! -f data/models/totals_v2.json ] || [ -n "$(find data/models/totals_v2.json -mtime +6 2>/dev/null)" ]; then
  # shellcheck disable=SC2086
  [ "$ONLINE" = 1 ] && run "$PY" fetch_market_history.py --sports $SPORTS --since "$(date -d '-120 days' +%F)" > "$AUD/market-history-$DAY.json"
  # shellcheck disable=SC2086
  run "$PY" validate_totals.py --sports $SPORTS > "$AUD/totals-validation-run-$DAY.txt"
fi
run "$PY" totals_forecast.py > "$AUD/totals-forecast-$DAY.json"

step "multi-day opening-line snapshots (lock first-seen openers, update current lines)"
if [ "$ONLINE" = 1 ]; then
  run "$PY" -m qiso.opening_snapshots > "$AUD/opening-snapshots-$DAY.json"
else
  echo "offline mode: opening-line snapshots skipped (needs live ESPN odds)"
fi

step "export picks + Notion-ready rows (with read-only Kalshi asks when reachable)"
[ "$ONLINE" = 1 ] && run "$PY" propose_kalshi_contracts.py > "$AUD/kalshi-proposals-$DAY.json"
run "$PY" export_picks.py
run "$PY" live_board.py
run "$PY" refresh_nb38.py "$DAY" || echo "!!! NB-38 splits/injury refresh failed"

if [ "$ONLINE" = 1 ]; then
  step "sync Human Intuition log from live Render site"
  run "$PY" scripts/sync_intuition_from_live.py
fi

step "Sharp Totals: capture daily Over/Under bets and money splits (display only)"
if [ "$ONLINE" = 1 ]; then
  "$PY" -m qiso.sharp_totals --sync-live || { echo "!!! Sharp Totals capture failed (QISO picks unchanged)"; "$PY" -m qiso.run_status warn "Sharp Totals feed unavailable" || true; }
else
  echo "offline mode: Sharp Totals capture skipped"
fi

step "Sharp Money Tracker: log and grade sharp signals (display only)"
if [ "$ONLINE" = 1 ]; then
  "$PY" -m qiso.sharp_tracker --day "$DAY" --sync-live || echo "!!! Sharp Money Tracker failed (QISO picks unchanged)"
else
  "$PY" -m qiso.sharp_tracker --day "$DAY" || echo "!!! Sharp Money Tracker failed (QISO picks unchanged)"
fi

step "static dashboard + local deployment preflight"
run "$PY" static_dashboard.py reports/public
run "$PY" deployment_preflight.py > "$AUD/preflight-$DAY.json"

if [ "$SERVE" = 1 ]; then
  step "web service on port $PORT"
  PORT="$PORT" run ./ensure_web.sh
fi
step "record daily run status"
"$PY" -m qiso.run_status finish "$DAY" --exit-code "$STATUS" || true
step "done (status=$STATUS)"
exit "$STATUS"
} 2>&1 | tee -a "$LOG"
exit "${PIPESTATUS[0]}"
