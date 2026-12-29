#!/usr/bin/env python3
"""Pre-game recheck for QISO picks starting within the next ~60-90 minutes.

Refreshes live odds/injuries for sports with imminent starts, records latest pre-start
closing-line snapshots for CLV tracking, re-runs injury adjustments + market-disagreement
and Phase 1 rules, and re-renders reports/daily/live_board.html.

Usage:
  /workspace/qiso-venv/bin/python scripts/pregame_recheck.py [--min-minutes 0] [--max-minutes 90] [--dry-run]
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
PICKS_DIR = ROOT / 'reports' / 'daily' / 'picks'
PT = ZoneInfo('America/Los_Angeles')


def parse_start_pt(val: str) -> datetime | None:
    s = (val or '').strip()
    if not s:
        return None
    for tz_label in (' PST', ' PDT', ' PT'):
        if s.endswith(tz_label):
            s = s[:-len(tz_label)].strip()
            break
    for fmt in ('%Y-%m-%d %H:%M', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=PT)
        except ValueError:
            continue
    return None


def find_imminent_games(day: str, now: datetime, min_min: int, max_min: int) -> list[dict]:
    path = PICKS_DIR / f'picks-{day}.csv'
    if not path.is_file():
        return []
    lo = now + timedelta(minutes=min_min)
    hi = now + timedelta(minutes=max_min)
    hits = []
    with path.open(newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            state = (r.get('game_state') or 'pre').strip().lower()
            if state in ('in', 'post', 'final', 'finished'):
                continue
            st = parse_start_pt(r.get('start_pt') or '')
            if st is not None and lo <= st <= hi:
                hits.append({
                    'sport': (r.get('sport') or '').strip().lower(),
                    'event_id': str(r.get('event_id') or ''),
                    'away': r.get('away') or '',
                    'home': r.get('home') or '',
                    'start_pt': r.get('start_pt') or '',
                    'mins_to_start': round((st - now).total_seconds() / 60.0, 1),
                })
    return hits


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--day', help='Picks file date YYYY-MM-DD (default: latest available picks file for today/yesterday PT)')
    ap.add_argument('--min-minutes', type=int, default=0)
    ap.add_argument('--max-minutes', type=int, default=90)
    ap.add_argument('--dry-run', action='store_true', help='List imminent games without writing or fetching')
    args = ap.parse_args()

    now = datetime.now(PT)
    if args.day:
        day = args.day
    else:
        today = now.date().isoformat()
        yday = (now.date() - timedelta(days=1)).isoformat()
        day = today if (PICKS_DIR / f'picks-{today}.csv').is_file() else yday

    hits = find_imminent_games(day, now, args.min_minutes, args.max_minutes)
    sports = sorted({h['sport'] for h in hits if h['sport']})
    summary = {
        'checked_at_pt': now.strftime('%Y-%m-%d %H:%M PT'),
        'picks_day': day,
        'window_minutes': [args.min_minutes, args.max_minutes],
        'imminent_games': len(hits),
        'sports': sports,
        'games': hits,
        'dry_run': args.dry_run,
    }
    if not hits or args.dry_run:
        check_edges(summary, day, write=not args.dry_run)
        if not args.dry_run:
            check_sharp(summary, day)
        print(json.dumps(summary, indent=2, default=str))
        print_edges(summary)
        return 0

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    cmd = [sys.executable, str(ROOT / 'live_update.py'), '--sports', *sports, '--days', '2']
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=180)
    summary['live_update_rc'] = r.returncode

    from qiso.phase1_rules import annotate_day as annotate_phase1, record_clv_snapshots
    summary['clv_snapshots'] = record_clv_snapshots(day, PICKS_DIR)

    from qiso.injury_adjust import adjust_day
    summary['injury_adjust'] = adjust_day(day, PICKS_DIR)

    from qiso.market_disagree import annotate_day as annotate_md
    summary['market_disagree'] = annotate_md(day, PICKS_DIR)
    summary['phase1'] = annotate_phase1(day, PICKS_DIR)

    check_edges(summary, day, write=True)
    check_sharp(summary, day)

    rb = subprocess.run([sys.executable, str(ROOT / 'live_board.py')], cwd=ROOT, capture_output=True, text=True, timeout=120)
    summary['live_board_rc'] = rb.returncode

    print(json.dumps(summary, indent=2, default=str))
    print_edges(summary)
    return 0


def check_edges(summary, day, write=True):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    try:
        from qiso.daily_changes import update_edges
        result = update_edges(day, write=write, source='pregame_recheck')
        summary['edge_alerts'] = result['alerts']
    except Exception as exc:
        summary['edge_alerts_error'] = f'{type(exc).__name__}: {exc}'


def check_sharp(summary, day):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    try:
        from qiso.sharp_tracker import run as track_sharp_signals
        summary['sharp_tracker'] = track_sharp_signals(day, source='pregame_recheck', fetch=True, sync=True)
    except Exception as exc:
        summary['sharp_tracker'] = {'error': f'{type(exc).__name__}: {exc}'}


def print_edges(summary):
    if summary.get('edge_alerts_error'):
        print('EDGE MOVE ALERTS: ERROR - ' + summary['edge_alerts_error'])
        return
    from qiso.daily_changes import alert_text
    alerts = summary.get('edge_alerts') or []
    prefix = ' (dry run, saved data only)' if summary.get('dry_run') else ''
    print(f'EDGE MOVE ALERTS (> 2.0 pts since posting){prefix}: {len(alerts)}')
    for a in alerts:
        print('- ' + alert_text(a))


if __name__ == '__main__':
    sys.exit(main())
