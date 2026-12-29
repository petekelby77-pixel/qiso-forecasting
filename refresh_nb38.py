#!/usr/bin/env python3
"""NB-38 refresh: live ScoresAndOdds ticket/money splits + ESPN injury-adjusted projections.

Steps (each isolated so one failure never blocks the others):
  1. fetch live splits -> data/public_splits.json (live_splits key)
  2. (re)build picks-v2-<day>.csv from picks-<day>.csv via tuning_v2/export_picks_v2.py, carrying the
     preserved raw_* columns forward so the injury adjustment stays idempotent
  3. apply injury adjustment to picks-<day>.csv and picks-v2-<day>.csv
  4. re-render reports/daily/live_board.html (/daily)
Usage: python refresh_nb38.py [YYYY-MM-DD] [--no-splits]
"""
import json, subprocess, sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parent
PICKS = ROOT / 'reports/daily/picks'
RAW_PREFIXES = ('raw_',)


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    day = args[0] if args else datetime.now(ZoneInfo('America/Los_Angeles')).date().isoformat()
    out = {'day': day}
    if '--no-splits' not in sys.argv:
        try:
            from qiso.sharp_splits import refresh_live_splits
            live = refresh_live_splits()
            out['splits'] = {'fetched_at_utc': live['fetched_at_utc'], 'status': live['status'], 'games': len(live['games'])}
        except Exception as exc:
            out['splits'] = f'failed: {type(exc).__name__}: {exc}'
    base, v2p = PICKS / f'picks-{day}.csv', PICKS / f'picks-v2-{day}.csv'
    carry = None
    if v2p.exists():
        old = pd.read_csv(v2p, dtype={'event_id': str})
        raws = [c for c in old.columns if c.startswith(RAW_PREFIXES)]
        if raws:
            carry = old[['sport', 'event_id'] + raws]
    if base.exists():
        try:
            subprocess.run([sys.executable, str(ROOT / 'tuning_v2/export_picks_v2.py'), day], cwd=ROOT,
                           check=True, timeout=120, capture_output=True)
            if carry is not None and v2p.exists():
                new = pd.read_csv(v2p, dtype={'event_id': str})
                new['sport'] = new['sport'].astype(str); carry['sport'] = carry['sport'].astype(str)
                new = new.merge(carry, on=['sport', 'event_id'], how='left')
                new.to_csv(v2p, index=False)
            out['v2'] = 'rebuilt'
        except Exception as exc:
            out['v2'] = f'failed: {type(exc).__name__}: {exc}'
    try:
        from qiso.injury_adjust import adjust_day
        out['injury'] = adjust_day(day)
    except Exception as exc:
        out['injury'] = f'failed: {type(exc).__name__}: {exc}'
    try:
        from qiso.adjusted_edges import annotate_file as recompute_edges_file
        base_path = PICKS / f'picks-{day}.csv'
        if base_path.exists():
            recompute_edges_file(base_path)
        out['edges'] = 'recomputed'
    except Exception as exc:
        out['edges'] = f'failed: {type(exc).__name__}: {exc}'
    try:
        from qiso.market_disagree import annotate_day
        out['market_disagree'] = annotate_day(day, PICKS)
    except Exception as exc:
        out['market_disagree'] = f'failed: {type(exc).__name__}: {exc}'
    try:
        from qiso.phase1_rules import annotate_day as annotate_phase1, record_clv_snapshots
        out['phase1'] = annotate_phase1(day, PICKS)
        out['clv_snapshots'] = record_clv_snapshots(day, PICKS)
    except Exception as exc:
        out['phase1'] = f'failed: {type(exc).__name__}: {exc}'
    try:
        from qiso.daily_changes import generate as generate_changelog
        out['changelog'] = generate_changelog(day)
    except Exception as exc:
        out['changelog'] = f'failed: {type(exc).__name__}: {exc}'
    try:
        from qiso.daily_changes import update_edges
        edge_result = update_edges(day, source='refresh')
        out['edge_alerts'] = edge_result['alerts']
        out['edge_tracking'] = {'tracked': edge_result['tracked'], 'alerts': len(edge_result['alerts'])}
    except Exception as exc:
        out['edge_tracking'] = f'failed: {type(exc).__name__}: {exc}'
    try:
        subprocess.run([sys.executable, str(ROOT / 'live_board.py')], cwd=ROOT, check=True, timeout=120, capture_output=True)
        out['board'] = 'rendered'
    except Exception as exc:
        out['board'] = f'failed: {type(exc).__name__}: {exc}'
    try:
        from qiso.sharp_tracker import run as track_sharp_signals
        out['sharp_tracker'] = track_sharp_signals(day, source='refresh')
    except Exception as exc:
        out['sharp_tracker'] = f'failed: {type(exc).__name__}: {exc}'
    try:
        from qiso.run_status import record_refresh
        out['run_status'] = record_refresh(day, out)
    except Exception as exc:
        out['run_status'] = f'failed: {type(exc).__name__}: {exc}'
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == '__main__':
    try:
        rc = main()
    except Exception as exc:
        try:
            from qiso.run_status import record_refresh
            args = [a for a in sys.argv[1:] if not a.startswith('--')]
            failed_day = args[0] if args else datetime.now(ZoneInfo('America/Los_Angeles')).date().isoformat()
            record_refresh(failed_day, {}, crash=f'{type(exc).__name__}: {exc}')
        except Exception:
            pass
        raise
    sys.exit(rc)
