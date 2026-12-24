"""NB-42: rebuild the /record (Win-Loss) record from the graded prospective ledger.

Why: /record used to read data/clv_summary.json, a closing-line-value (CLV) file built once on
Dec 19 covering Nov 28 - Dec 18. The daily refresh never rebuilt it, so the page froze at Dec 18.
The prospective ledger (data/ledger/prospective.db) is settled from ESPN finals on every daily run,
so it is the source that stays current.

  python -m qiso.record_rebuild            # writes data/record_ledger.json and prints the records
  python -m qiso.record_rebuild --check    # exit 1 if data/record_ledger.json is behind the ledger

data/record_ledger.json is a committed snapshot. /record uses it only when it is at least as
current as the ledger; otherwise it rebuilds straight from the ledger, so the page cannot freeze.

Records (each measures something different; all are shown on /record, labeled):
  * Ledger record      -> every settled prospective-ledger forecast: did QISO's picked winner win?
                          (straight-up; one row per game; a soccer draw counts as a loss for a team pick)
  * CLV summary record -> data/clv_summary.json: settled picks that had a verified public closing
                          line, mixing ledger, daily-board and Notion picks, winner AND totals picks,
                          with the same game counted again when it appears in more than one source.
  * Graded picks log   -> data/graded_picks_log_record.csv (copy of the separate hand-graded
                          predictions log, /workspace/predictions/record.csv): selected NFL/NBA/CFB
                          games, winner picks + over/under picks.

Research & tracking only; not betting advice.
"""
from __future__ import annotations

import csv
import glob
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
LEDGER_DB = ROOT / 'data/ledger/prospective.db'
PICKS_DIR = ROOT / 'reports/daily/picks'
CLV_SUMMARY = ROOT / 'data/clv_summary.json'
PICKS_LOG = ROOT / 'data/graded_picks_log_record.csv'
OUT = ROOT / 'data/record_ledger.json'
PACIFIC = ZoneInfo('America/Los_Angeles')
SPORT_MAP = {'NCAAB': 'CBB', 'NCAAF': 'CFB', 'SOCCER': 'SOCCER', 'EPL': 'SOCCER'}


def _sport(s: Any) -> str:
    s = str(s or '').strip().upper()
    return SPORT_MAP.get(s, s)


def _names() -> Dict[str, List[Dict[str, str]]]:
    """event_id -> daily picks rows (team names, market moneylines), ordered by file date."""
    out: Dict[str, List[Dict[str, str]]] = {}
    for f in sorted(glob.glob(str(PICKS_DIR / 'picks-2*.csv'))):
        if 'picks-v2-' in Path(f).name:
            continue
        day = Path(f).name[len('picks-'):-len('.csv')]
        try:
            with open(f, newline='', encoding='utf-8') as fh:
                for r in csv.DictReader(fh):
                    r = dict(r)
                    r['_file_day'] = day
                    out.setdefault(str(r.get('event_id') or ''), []).append(r)
        except Exception:
            continue
    return out


def _clv_ledger() -> Dict[str, Dict[str, Any]]:
    try:
        recs = json.loads(CLV_SUMMARY.read_text()).get('records', [])
    except Exception:
        return {}
    return {str(r.get('id')): r for r in recs if r.get('src') == 'ledger'}


def _f(v: Any) -> Optional[float]:
    try:
        if v is None or str(v).strip() == '':
            return None
        x = float(v)
        return None if x != x else x
    except Exception:
        return None


def _american_prob(v: Any) -> Optional[float]:
    x = _f(v)
    if x is None or x == 0:
        return None
    return 100.0 / (x + 100.0) if x > 0 else -x / (-x + 100.0)


def build_ledger_records(db_path: Path = LEDGER_DB) -> Dict[str, Any]:
    """Settled prospective-ledger winner picks, chronological by scheduled start."""
    db_path = Path(db_path)
    if not db_path.exists():
        return {'records': [], 'pending': 0, 'source': 'missing ledger'}
    c = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
    try:
        settled = {(s, str(e)): (o, t) for s, e, t, o in c.execute('select sport,event,settled,outcome from settlements')}
        fc = c.execute('select sport,event,generated,start,p from forecasts').fetchall()
    finally:
        c.close()
    names = _names()
    clv = _clv_ledger()
    rows: List[Dict[str, Any]] = []
    pending = 0
    for sport, event, generated, start, p in fc:
        key = (sport, str(event))
        if key not in settled:
            pending += 1
            continue
        try:
            if datetime.fromisoformat(generated) >= datetime.fromisoformat(start):
                continue  # not a pregame forecast
        except Exception:
            pass
        probs = json.loads(p)
        if sport == 'soccer':
            idx = max(range(3), key=lambda i: probs[i])
        else:
            idx = 0 if probs[0] >= probs[2] else 2
        outcome = settled[key][0]
        st = datetime.fromisoformat(start)
        day = st.astimezone(PACIFIC).date().isoformat()
        sp = _sport(sport)
        cands = names.get(str(event), [])
        row = None
        if cands:
            same = [r for r in cands if r['_file_day'] == day] or \
                   [r for r in cands if str(r.get('start_pt') or '')[:10] == day]
            row = (same or cands)[-1]
        away = (row or {}).get('away') or ''
        home = (row or {}).get('home') or ''
        game = f'{away} @ {home}' if away and home else f'ESPN event {event}'
        if idx == 1:
            pick = 'Draw'
        elif idx == 0:
            pick = f'{home} win' if home else 'Home win'
        else:
            pick = f'{away} win' if away else 'Away win'
        cv = clv.get(str(event))
        # no-vig market probability for the picked side (for the +3% edge filter)
        mkt = None
        mkt_src = ''
        if cv is not None and _f(cv.get('pick_line')) is not None:
            mkt, mkt_src = _f(cv.get('pick_line')), 'clv_summary pick-time no-vig'
        elif row is not None and idx != 1:
            h, a = _american_prob(row.get('market_ml_home')), _american_prob(row.get('market_ml_away'))
            if h is not None and a is not None and (h + a) > 0:
                mkt = (h / (h + a)) if idx == 0 else (a / (h + a))
                mkt_src = 'daily picks moneyline no-vig'
        mp = _f(probs[idx])
        edge = round((mp - mkt) * 100.0, 2) if (mp is not None and mkt is not None) else None
        rows.append({
            'src': 'ledger', 'id': str(event), 'sport': sp, 'date': day, 'start': start,
            'game': game, 'pick': pick, 'type': 'winner', 'market': 'moneyline',
            'result': 'win' if idx == outcome else 'loss',
            'model_prob': None if mp is None else round(mp, 4),
            'clv': None if cv is None or cv.get('clv') is None else round(float(cv['clv']), 2),
            'unit': (cv or {}).get('unit') or 'prob_pts',
            'close_src': (cv or {}).get('close_src') or '',
            'edge': edge, 'edge_src': mkt_src if edge is not None else '',
            'outcome': outcome,
        })
    rows.sort(key=lambda r: (r['start'], r['id']))
    return {'records': rows, 'pending': pending, 'source': 'data/ledger/prospective.db'}


def _wl(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    w = sum(1 for r in rows if r['result'] == 'win')
    l = sum(1 for r in rows if r['result'] == 'loss')
    return {'w': w, 'l': l, 'n': len(rows), 'pct': round(100.0 * w / (w + l), 1) if w + l else None}


def clv_summary_record() -> Dict[str, Any]:
    try:
        d = json.loads(CLV_SUMMARY.read_text())
    except Exception:
        return {}
    recs = [r for r in d.get('records', []) if r.get('result') in ('win', 'loss', 'push')]
    dates = sorted(str(r.get('date') or '') for r in recs if r.get('date'))
    uniq = {(str(r.get('id')), str(r.get('type'))) for r in recs}
    out = _wl(recs)
    out.update({
        'first': dates[0] if dates else '', 'last': dates[-1] if dates else '',
        'unique_game_pick_types': len(uniq),
        'winner': _wl([r for r in recs if r.get('type') == 'winner']),
        'total': _wl([r for r in recs if r.get('type') == 'total']),
        'generated_from': d.get('generated_from', ''),
    })
    return out


def picks_log_record() -> Dict[str, Any]:
    try:
        with PICKS_LOG.open(newline='', encoding='utf-8') as fh:
            rows = list(csv.DictReader(fh))
    except Exception:
        return {}
    def find(lg: str, mk: str, cf: str = 'ALL') -> Optional[Dict[str, Any]]:
        for r in rows:
            if r['league'] == lg and r['market'] == mk and r['confidence'] == cf:
                w, l, p = int(r['won']), int(r['lost']), int(r['push'])
                return {'w': w, 'l': l, 'p': p, 'n': w + l + p,
                        'pct': round(100.0 * w / (w + l), 1) if w + l else None}
        return None
    sports = {}
    for lg in sorted({r['league'] for r in rows} - {'ALL'}):
        sports[lg] = find(lg, 'ALL')
    return {'all': find('ALL', 'ALL'), 'winner': find('ALL', 'winner'), 'ou': find('ALL', 'ou'),
            'by_confidence': {c: find('ALL', 'ALL', c) for c in ('High', 'Med', 'Low')},
            'sports': sports, 'source': 'data/graded_picks_log_record.csv'}


def build_snapshot(db_path: Path = LEDGER_DB) -> Dict[str, Any]:
    b = build_ledger_records(db_path)
    recs = b['records']
    return {
        'title': 'QISO Win-Loss record rebuilt from the graded prospective ledger',
        'generated_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'source': b['source'],
        'note': 'Straight-up winner picks: did the team QISO picked win? Research & tracking only; not betting advice.',
        'settled': len(recs), 'pending_unsettled': b['pending'],
        'first': recs[0]['date'] if recs else '', 'last': recs[-1]['date'] if recs else '',
        'overall': _wl(recs),
        'records': recs,
    }


def snapshot_is_current(db_path: Path = LEDGER_DB, out: Path = OUT) -> bool:
    try:
        snap = json.loads(Path(out).read_text())
    except Exception:
        return False
    live = build_ledger_records(db_path)['records']
    a = [(r['id'], r['result']) for r in snap.get('records', [])]
    b = [(r['id'], r['result']) for r in live]
    return bool(live) and a == b


def main(argv: Optional[List[str]] = None) -> int:
    import sys
    argv = sys.argv[1:] if argv is None else argv
    if '--check' in argv:
        ok = snapshot_is_current()
        print(json.dumps({'record_ledger_current': ok}))
        return 0 if ok else 1
    snap = build_snapshot()
    OUT.write_text(json.dumps(snap, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    by_sport: Dict[str, List[Dict[str, Any]]] = {}
    for r in snap['records']:
        by_sport.setdefault(r['sport'], []).append(r)
    print(json.dumps({
        'wrote': str(OUT.relative_to(ROOT)), 'range': [snap['first'], snap['last']],
        'ledger_overall': snap['overall'], 'pending_unsettled': snap['pending_unsettled'],
        'by_sport': {k: _wl(v) for k, v in sorted(by_sport.items())},
        'clv_summary_record': {k: v for k, v in clv_summary_record().items() if k != 'generated_from'},
        'graded_picks_log': picks_log_record().get('all'),
    }, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
