"""Mini line-movement sparklines for /daily, built only from real recorded DraftKings snapshots
in data/live/odds_history.csv. Games with a single recorded snapshot get an honest
'Open line · tracking live moves' baseline. Research / tracking only."""
from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
ODDS_HISTORY = ROOT / 'data/live/odds_history.csv'
PICKS_DIR = ROOT / 'reports/daily/picks'


def _latest_picks():
    try:
        import pandas as pd
        files = sorted(PICKS_DIR.glob('picks-v2-*.csv'))
        return pd.read_csv(files[-1], dtype={'event_id': str}) if files else None
    except Exception:
        return None


def _history():
    try:
        import pandas as pd
        if ODDS_HISTORY.is_file():
            return pd.read_csv(ODDS_HISTORY, dtype={'event_id': str})
        return _history_from_picks(pd)
    except Exception:
        return None



def _history_from_picks(pd):
    """Fallback when data/live/odds_history.csv is not deployed: real market spreads recorded in the
    committed daily picks files (one snapshot per slate file). Home spread -> picked side line."""
    rows = []
    for f in sorted(PICKS_DIR.glob('picks-v2-*.csv')):
        day = f.stem.replace('picks-v2-', '')
        try:
            x = pd.read_csv(f, dtype={'event_id': str})
        except Exception:
            continue
        if 'market_home_spread' not in x.columns:
            continue
        for _, r in x.iterrows():
            try:
                hs = float(r['market_home_spread'])
            except Exception:
                continue
            if hs != hs:  # no posted spread
                continue
            eid = str(r['event_id']).split('.')[0]
            rows.append({'event_id': eid, 'market': 'spread', 'selection': 'home', 'line': hs, 'observed_utc': day + 'T12:00'})
            rows.append({'event_id': eid, 'market': 'spread', 'selection': 'away', 'line': -hs, 'observed_utc': day + 'T12:00'})
    return pd.DataFrame(rows, columns=['event_id', 'market', 'selection', 'line', 'observed_utc']) if rows else None


def _snapshots(hist, event_id: str, pick_home: bool) -> List[Dict[str, Any]]:
    """Picked-team spread snapshots, chronological, one per distinct observation time."""
    if hist is None:
        return []
    sel = 'home' if pick_home else 'away'
    m = hist[(hist['event_id'].astype(str) == str(event_id)) & (hist['market'] == 'spread') & (hist['selection'] == sel)]
    out: List[Dict[str, Any]] = []
    seen = set()
    for _, r in m.sort_values('observed_utc').iterrows():
        try:
            line = float(r['line'])
        except Exception:
            continue
        if line != line:
            continue
        t = str(r['observed_utc'])
        # collapse duplicate pulls within the same minute
        key = t[:16]
        if key in seen:
            continue
        seen.add(key)
        out.append({'t': t, 'line': line})
    return out


def _fmt(v: float) -> str:
    return f'{v:+g}' if v != 0 else 'PK'


def spark_svg(snaps: List[Dict[str, Any]], compact: bool = False) -> str:
    w, h = (84, 22) if compact else (220, 46)
    pad = 4
    if len(snaps) < 2:
        y = h / 2
        return (f'<svg class="spark-svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" aria-hidden="true">'
                f'<line x1="{pad}" x2="{w - pad - 6}" y1="{y}" y2="{y}" stroke="#00d4ff" stroke-width="2" style="filter:drop-shadow(0 0 4px rgba(0,212,255,.9))"/>'
                f'<circle class="spark-pulse" cx="{w - pad - 3}" cy="{y}" r="3.2" fill="#bff4ff" style="filter:drop-shadow(0 0 5px #00d4ff)"/></svg>')
    # plot the picked team's spread; lower = market moved toward the pick
    vals = [s['line'] for s in snaps]
    lo, hi = min(vals), max(vals)
    if hi - lo < 0.5:
        lo, hi = lo - 0.5, hi + 0.5
    n = len(vals)
    pts = []
    for i, v in enumerate(vals):
        x = pad + i / (n - 1) * (w - 2 * pad)
        y = pad + (v - lo) / (hi - lo) * (h - 2 * pad)
        pts.append((x, y))
    delta = vals[0] - vals[-1]
    color = '#00ff88' if delta > 0 else ('#ff3355' if delta < 0 else '#00d4ff')
    d = ' '.join(('M' if i == 0 else 'L') + f'{x:.1f} {y:.1f}' for i, (x, y) in enumerate(pts))
    dots = ''.join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{1.8 if compact else 2.6}" fill="{color}"/>' for x, y in pts)
    return (f'<svg class="spark-svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" aria-hidden="true">'
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.2" stroke-linejoin="round" style="filter:drop-shadow(0 0 4px {color})"/>{dots}</svg>')


def spark_block(snaps: List[Dict[str, Any]], compact: bool = False) -> str:
    svg = spark_svg(snaps, compact)
    if len(snaps) < 2:
        cap = 'Open line · tracking live moves'
        if snaps:
            cap = f'Open {_fmt(snaps[0]["line"])} · tracking live moves'
        return f'<span class="spark {"spark-compact" if compact else ""} spark-open">{svg}<span class="spark-cap">{html.escape(cap)}</span></span>'
    delta = snaps[0]['line'] - snaps[-1]['line']
    tone = 'favor' if delta > 0 else ('against' if delta < 0 else 'flat')
    label = {'favor': 'toward pick', 'against': 'against pick', 'flat': 'flat'}[tone]
    cap = f'{_fmt(snaps[0]["line"])} → {_fmt(snaps[-1]["line"])} · {len(snaps)} snapshots · {label}'
    return f'<span class="spark {"spark-compact" if compact else ""} spark-{tone}">{svg}<span class="spark-cap">{html.escape(cap)}</span></span>'


SPARK_CSS = '''<style id="qiso-spark-css">
.spark{display:flex;align-items:center;gap:10px;margin:8px 0 4px;padding:6px 9px;background:rgba(4,8,14,.6);border:1px solid rgba(0,212,255,.3);
clip-path:polygon(7px 0,100% 0,100% calc(100% - 7px),calc(100% - 7px) 100%,0 100%,0 7px)}
.spark-compact{display:inline-flex;margin:3px 0 0;padding:2px 6px;gap:6px}
.spark-cap{font-family:'JetBrains Mono',monospace;font-size:.72rem;color:#bfe6fb;white-space:nowrap}
.spark-compact .spark-cap{font-size:.66rem}
.spark-favor .spark-cap{color:#7dffa8}.spark-against .spark-cap{color:#ff8a9c}
.spark-pulse{animation:spark-pulse 1.6s ease-in-out infinite;transform-origin:center;transform-box:fill-box}
@keyframes spark-pulse{0%,100%{opacity:.55;r:2.6}50%{opacity:1}}
.card-actions{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;align-items:center}
.book-open,.lock-track{cursor:pointer;padding:2px 8px;font-family:'Orbitron',system-ui,sans-serif;font-size:.6rem;letter-spacing:.1em;font-weight:700;text-decoration:none;white-space:nowrap;
color:#fff1c2;background:rgba(6,10,16,.85);border:1px solid rgba(255,184,0,.75);box-shadow:0 0 6px rgba(255,184,0,.35)}
.lock-track{color:#d9fff1;border-color:rgba(0,255,179,.75);box-shadow:0 0 6px rgba(0,255,179,.35)}
.lock-track.on{color:#0a0c10;background:linear-gradient(180deg,#d9fff1,#00ffb3);border-color:#d9fff1;box-shadow:0 0 10px rgba(0,255,179,.8)}
.slip-track-list{margin-top:10px}
html[data-theme="light"] .spark{background:#f8fafc}
html[data-theme="light"] .spark-cap{color:#064e78}
@media (prefers-reduced-motion: reduce){.spark-pulse{animation:none}}
</style>'''


def _lookup(df, hist, away: str, home: str, pick: str):
    if df is None:
        return []
    m = df[(df['away'].astype(str).str.strip() == away.strip()) & (df['home'].astype(str).str.strip() == home.strip())]
    if m.empty:
        return None
    r = m.iloc[0]
    pick_home = pick.strip() == str(r['home']).strip()
    return _snapshots(hist, str(r['event_id']).split('.')[0], pick_home)


def _clean(s: str) -> str:
    return html.unescape(re.sub(r'<[^>]+>', '', s or '')).replace('Unlined / Non-D1', '').strip()


def inject_sparklines(doc: str) -> str:
    if 'class="spark ' in doc or 'id="upcoming-table"' not in doc:
        return doc
    df, hist = _latest_picks(), _history()
    if '</head>' in doc:
        doc = doc.replace('</head>', SPARK_CSS + '</head>', 1)

    # Top pick cards
    start = doc.find('<div class="top-grid">')
    end = doc.find('<h2>Upcoming Games</h2>', start) if start >= 0 else -1
    if start >= 0 and end > start:
        seg = doc[start:end]
        parts = seg.split('<div class="top-card">')
        new = [parts[0]]
        for card in parts[1:]:
            mm = re.search(r'<div class="matchup">(.*?)</div>', card)
            pm = re.search(r'Pick:\s*<strong>(.*?)</strong>', card)
            block = ''
            if mm and pm and ' @ ' in _clean(mm.group(1)):
                away, home = _clean(mm.group(1)).split(' @ ', 1)
                snaps = _lookup(df, hist, away, home, _clean(pm.group(1)))
                if snaps is not None:
                    block = '<div class="spark-wrap">' + spark_block(snaps or []) + '</div>'
            if block:
                anchor = '<div class="edge-batt'
                if anchor in card:
                    card = card.replace(anchor, block + anchor, 1)
                else:
                    card = card + block
            new.append('<div class="top-card">' + card)
        doc = doc[:start] + ''.join(new) + doc[end:]

    # Table rows: compact inline sparkline in the spread cell when the game is lined
    def row_fix(m: 're.Match') -> str:
        row = m.group(0)
        if 'data-unlined="1"' in row or 'class="spark ' in row:
            return row
        tds = re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)
        if len(tds) < 5:
            return row
        game = _clean(tds[1])
        pick = _clean(tds[2]).replace('+ Slip', '').strip()
        if ' @ ' not in game:
            return row
        away, home = game.split(' @ ', 1)
        snaps = _lookup(df, hist, away, home, pick)
        if not snaps:
            return row
        block = spark_block(snaps, compact=True)
        # insert before end of spread cell (5th td)
        idx = [x.start() for x in re.finditer(r'</td>', row)]
        if len(idx) < 5:
            return row
        return row[:idx[4]] + block + row[idx[4]:]

    doc = re.sub(r'<tr data-league="[^"]*"[^>]*>.*?</tr>', row_fix, doc, flags=re.S)
    return doc
