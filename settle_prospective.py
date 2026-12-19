"""Settle pending prospective-ledger forecasts from freshly captured ESPN final scoreboards.

For every sport with pending forecasts whose kickoff has passed, capture the ESPN scoreboard
for that Pacific date (challenger.snapshot keeps raw JSON + SHA-256 + retrieval time), then
replay only the new snapshots through the frozen settlement bridge. Games that are not final
yet stay pending and are retried on the next run. Paper research only.
"""
import argparse, json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from challenger.ledger_cli import verify
from challenger.prospective_ledger import Ledger
from challenger.reconcile_snapshots import replay
from challenger.settlement_bridge import SPORTS
from challenger.snapshot import capture
from prospective_recorder import backup

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / 'challenger/results/prospective_freeze.json'
KEYS = {v: k for k, v in SPORTS.items()}
PACIFIC = ZoneInfo('America/Los_Angeles')


def pending_days(ledger, now, finished=None):
    """(sport, Pacific day) pairs that have a started, unsettled forecast.

    finished: optional set of (sport_key, event_id) known final from data/live/live_status.json;
    when given, only days containing at least one such game are captured (avoids re-downloading
    whole scoreboards every live-mode cycle while games are still running).
    """
    rows = ledger.db.execute('SELECT DISTINCT sport,event,start FROM forecasts f WHERE NOT EXISTS '
                             '(SELECT 1 FROM settlements s WHERE s.sport=f.sport AND s.event=f.event)').fetchall()
    days = set()
    for sport, event, start in rows:
        t = datetime.fromisoformat(start)
        if t < now and (finished is None or (KEYS[sport], str(event)) in finished):
            days.add((KEYS[sport], t.astimezone(PACIFIC).date().isoformat()))
    return sorted(days)


def finished_games(live_status, max_age_minutes=30):
    try:
        data = json.loads(Path(live_status).read_text())
        age = datetime.now(timezone.utc) - datetime.fromisoformat(data['observed_utc'])
    except (OSError, ValueError, KeyError):
        return None
    if age.total_seconds() > max_age_minutes * 60:
        return None
    return {(g['sport'], str(g['event_id'])) for g in data.get('games', []) if g.get('completed')}


def settle(db, snapshots, live_status=None):
    verify(ROOT, MANIFEST)
    if not Path(db).exists():
        return {'state': 'no_ledger'}
    backup(db)
    ledger = Ledger(db, MANIFEST)
    try:
        now = datetime.now(timezone.utc)
        captured, errors = [], []
        finished = finished_games(live_status) if live_status else None
        for sport, day in pending_days(ledger, now, finished):
            try:
                captured.append(capture(sport, day, snapshots))
            except Exception as exc:  # network/feed failure: leave pending, report it
                errors.append([sport, day, f'{type(exc).__name__}: {exc}'])
        results = replay(ledger, captured) if captured else []
        return {'captured': [str(p) for p in captured], 'capture_errors': errors,
                'settled': sum(r['settled'] for r in results),
                'skipped': [s for r in results for s in r['skipped']], 'ledger': ledger.report()}
    finally:
        ledger.db.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', type=Path, default=ROOT / 'data/ledger/prospective.db')
    p.add_argument('--snapshots', type=Path, default=ROOT / 'data/ledger/snapshots')
    p.add_argument('--live-status', type=Path, help='only capture days with games marked final in this live_status.json (live mode)')
    a = p.parse_args()
    print(json.dumps(settle(a.db, a.snapshots, a.live_status), indent=2))


if __name__ == '__main__':
    main()
