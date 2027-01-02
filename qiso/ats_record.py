"""Against-the-spread (ATS) record for /record (Rock City Read / QISO).

Grades QISO's stored ATS lean (reports/daily/picks/picks-YYYY-MM-DD.csv, column ats_lean) for every
settled game in the official straight-up record (data/record_ledger.json).

  * Spread: the line in the ats_lean stored at pick time. Pick time = the latest picks row for the
    game with game_state "pre" that carries an ats_lean; if the game was only ever listed after it
    started (first tracked day, Nov 28), the latest row with an ats_lean is used.
  * Fallback: if a stored lean has no readable line, the ESPN closing home spread
    (data/ats_close_lines.json, from ESPN summary pickcenter pointSpread.home.close.line).
  * Final score: ESPN finals cached in data/espn_cache / data/espn_recent.
  * Games with no stored QISO ATS lean, or no final score, are skipped and counted by reason.

  python -m qiso.ats_record            # rebuild data/ats_record.json
  python -m qiso.ats_record --fetch-closes   # also fetch missing ESPN closing spreads (online)

Research & tracking only; not betting advice.
"""
from __future__ import annotations

import csv
import glob
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'ats_record.json'
CLOSES = ROOT / 'data' / 'ats_close_lines.json'
LEDGER = ROOT / 'data' / 'record_ledger.json'
BREAK_EVEN = 52.4
SPORT_ORDER = ['CBB', 'CFB', 'NFL', 'NBA', 'NHL', 'SOCCER', 'EPL', 'WNBA', 'MLB']
ESPN_PATH = {'cbb': 'basketball/mens-college-basketball', 'cfb': 'football/college-football',
             'nba': 'basketball/nba', 'nfl': 'football/nfl', 'nhl': 'hockey/nhl', 'soccer': 'soccer/eng.1'}
_LEAN = re.compile(r'^(?P<team>.+?)\s+(?P<line>[+-]\d+(?:\.\d+)?|PK|pk|EVEN|even)$')


def _sport(s: Any) -> str:
    s = str(s or '').strip().upper()
    return {'NCAAB': 'CBB', 'NCAAF': 'CFB', 'EPL': 'SOCCER'}.get(s, s)


def _f(v: Any) -> Optional[float]:
    try:
        x = float(str(v).strip())
    except Exception:
        return None
    return None if x != x else x


def parse_lean(lean: str, home: str, away: str) -> Optional[Tuple[str, Optional[float]]]:
    """'Jacksonville Jaguars -6.5' -> ('home'|'away', line for that team)."""
    m = _LEAN.match(str(lean or '').strip())
    if not m:
        return None
    team = m.group('team').strip()
    raw = m.group('line')
    line = 0.0 if raw.upper() in ('PK', 'EVEN') else float(raw)
    if team == home:
        return 'home', line
    if team == away:
        return 'away', line
    return None


def grade(side: str, line: float, home_score: float, away_score: float) -> str:
    margin = (home_score - away_score) if side == 'home' else (away_score - home_score)
    adj = margin + line
    return 'W' if adj > 0 else ('L' if adj < 0 else 'P')


def _picks_rows(root: Path) -> Dict[str, List[Tuple[str, Dict[str, str]]]]:
    out: Dict[str, List[Tuple[str, Dict[str, str]]]] = {}
    for f in sorted(glob.glob(str(root / 'reports/daily/picks/picks-2*.csv'))):
        name = Path(f).name
        if name.startswith('picks-v2-'):
            continue
        day = name[len('picks-'):-len('.csv')]
        try:
            with open(f, newline='', encoding='utf-8') as fh:
                for r in csv.DictReader(fh):
                    out.setdefault(str(r.get('event_id') or ''), []).append((day, r))
        except Exception:
            continue
    return out


def _scores(root: Path) -> Dict[str, Tuple[float, float]]:
    out: Dict[str, Tuple[float, float]] = {}
    for d in ('data/espn_recent', 'data/espn_cache'):  # cache last so the refreshed cache wins
        for f in sorted(glob.glob(str(root / d / '*.csv'))):
            try:
                with open(f, newline='', encoding='utf-8') as fh:
                    for r in csv.DictReader(fh):
                        hs, as_ = _f(r.get('home_score')), _f(r.get('away_score'))
                        if hs is not None and as_ is not None:
                            out[str(r.get('event_id'))] = (hs, as_)
            except Exception:
                continue
    return out


def _ledger(root: Path) -> List[Dict[str, Any]]:
    try:
        return list(json.loads((root / 'data/record_ledger.json').read_text(encoding='utf-8')).get('records', []))
    except Exception:
        return []


def _closes(root: Path) -> Dict[str, Any]:
    try:
        return json.loads((root / 'data/ats_close_lines.json').read_text(encoding='utf-8')).get('lines', {})
    except Exception:
        return {}


def choose_row(rows: List[Tuple[str, Dict[str, str]]]) -> Tuple[Optional[Dict[str, str]], str]:
    with_lean = [(d, r) for d, r in rows if str(r.get('ats_lean') or '').strip()]
    if not with_lean:
        return None, ''
    pre = [(d, r) for d, r in with_lean if str(r.get('game_state') or '') == 'pre']
    if pre:
        return pre[-1][1], 'pregame'
    return with_lean[-1][1], 'listed_after_start'


def build(root: Path = ROOT) -> Dict[str, Any]:
    ledger = _ledger(root)
    picks = _picks_rows(root)
    scores = _scores(root)
    closes = _closes(root)
    graded: List[Dict[str, Any]] = []
    skipped: Dict[str, int] = {}

    def skip(reason: str) -> None:
        skipped[reason] = skipped.get(reason, 0) + 1

    for g in ledger:
        if str(g.get('result') or '').lower() not in ('win', 'loss', 'push'):
            continue
        eid = str(g.get('id'))
        row, when = choose_row(picks.get(eid, []))
        if row is None:
            skip('no_stored_ats_lean' if eid in picks else 'not_in_daily_picks')
            continue
        home, away = str(row.get('home') or ''), str(row.get('away') or '')
        lean = str(row.get('ats_lean') or '').strip()
        parsed = parse_lean(lean, home, away)
        if parsed is None:
            skip('unreadable_ats_lean')
            continue
        side, line = parsed
        line_src = 'picks ats_lean'
        if line is None:
            ch = _f(closes.get(eid))
            if ch is None:
                skip('no_spread')
                continue
            line = ch if side == 'home' else -ch
            line_src = 'espn_close'
        sc = scores.get(eid)
        if sc is None:
            skip('no_final_score')
            continue
        hs, as_ = sc
        graded.append({
            'id': eid, 'sport': _sport(g.get('sport')), 'date': str(g.get('date') or ''),
            'start': str(g.get('start') or ''), 'game': f'{away} @ {home}', 'lean': lean,
            'side': side, 'line': line, 'line_src': line_src, 'snapshot': when,
            'home_score': hs, 'away_score': as_, 'result': grade(side, line, hs, as_),
        })
    graded.sort(key=lambda r: (r['date'], r['start'], r['id']))
    dates = [r['date'] for r in graded]
    return {
        'title': 'QISO against-the-spread (ATS) record',
        'generated_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'note': ('Each settled game in the official straight-up record graded against the spread in the '
                 'QISO ATS lean stored in the daily picks at pick time. Pushes excluded from the hit rate. '
                 'Break-even at -110 is 52.4%. Research & tracking only.'),
        'settled_games': sum(1 for g in ledger if str(g.get('result') or '').lower() in ('win', 'loss', 'push')),
        'graded': len(graded),
        'skipped': sum(skipped.values()),
        'skipped_by_reason': skipped,
        'first': dates[0] if dates else '', 'last': dates[-1] if dates else '',
        'overall': summarize(graded),
        'by_sport': {s: summarize([r for r in graded if r['sport'] == s])
                     for s in sorted({r['sport'] for r in graded},
                                     key=lambda s: (SPORT_ORDER.index(s) if s in SPORT_ORDER else 99, s))},
        'streak': streak(graded),
        'snapshot_counts': {k: sum(1 for r in graded if r['snapshot'] == k) for k in ('pregame', 'listed_after_start')},
        'line_src_counts': {k: sum(1 for r in graded if r['line_src'] == k) for k in ('picks ats_lean', 'espn_close')},
        'records': graded,
    }


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    w = sum(1 for r in rows if r['result'] == 'W')
    l = sum(1 for r in rows if r['result'] == 'L')
    p = sum(1 for r in rows if r['result'] == 'P')
    pct = round(100.0 * w / (w + l), 1) if (w + l) else None
    return {'w': w, 'l': l, 'p': p, 'n': len(rows), 'pct': pct,
            'vs_break_even': None if pct is None else round(pct - BREAK_EVEN, 1)}


def streak(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    seq = [r['result'] for r in rows if r['result'] in ('W', 'L')]
    if not seq:
        return {'kind': None, 'n': 0, 'last10': []}
    last, n = seq[-1], 0
    for c in reversed(seq):
        if c != last:
            break
        n += 1
    return {'kind': last, 'n': n, 'last10': seq[-10:]}


def load(root: Path = ROOT) -> Optional[Dict[str, Any]]:
    try:
        d = json.loads((root / 'data/ats_record.json').read_text(encoding='utf-8'))
        return d if isinstance(d, dict) and 'overall' in d else None
    except Exception:
        return None


def fetch_closes(root: Path = ROOT) -> int:
    """Fetch ESPN closing home spreads for settled games whose stored lean has no readable line."""
    import urllib.request
    closes = _closes(root)
    picks = _picks_rows(root)
    added = 0
    for g in _ledger(root):
        eid = str(g.get('id'))
        row, _ = choose_row(picks.get(eid, []))
        if row is None or eid in closes:
            continue
        parsed = parse_lean(row.get('ats_lean'), str(row.get('home') or ''), str(row.get('away') or ''))
        if parsed is None or parsed[1] is not None:
            continue
        path = ESPN_PATH.get(str(g.get('sport') or '').lower())
        if not path:
            continue
        try:
            req = urllib.request.Request(f'https://site.api.espn.com/apis/site/v2/sports/{path}/summary?event={eid}',
                                         headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=30) as resp:
                d = json.loads(resp.read().decode('utf-8'))
            for p in d.get('pickcenter') or []:
                ln = _f(str(((p.get('pointSpread') or {}).get('home') or {}).get('close', {}).get('line', '')).replace('+', ''))
                if ln is not None:
                    closes[eid] = ln
                    added += 1
                    break
        except Exception:
            continue
    (root / 'data/ats_close_lines.json').write_text(json.dumps({'lines': closes}, indent=1, sort_keys=True), encoding='utf-8')
    return added


# ---------------------------------------------------------------- rendering
ATS_CSS = '''<style id="qiso-ats-css">
.ats-sec{margin:0 0 18px;padding:16px 18px;border:1px solid rgba(0,212,255,.42);background:linear-gradient(160deg,rgba(6,10,16,.95),rgba(12,18,28,.86));
clip-path:polygon(12px 0,100% 0,100% calc(100% - 12px),calc(100% - 12px) 100%,0 100%,0 12px)}
.ats-sec h2{margin:0 0 4px;font-size:1.05rem;color:#f1f5f9}
.ats-kpis{display:grid;grid-template-columns:1.4fr repeat(3,minmax(0,1fr));gap:12px;margin:12px 0}
.ats-kpis .rec-kpi .n{font-size:1.9rem}
.ats-kpis .rec-kpi.main .n{font-size:2.4rem}
.ats-w{color:#7dffa8!important}.ats-l{color:#ff8a9c!important}.ats-p{color:#cbd5e1}
.ats-tbl{width:100%;border-collapse:collapse;font-size:.86rem;margin-top:6px}
.ats-tbl th{font-family:'Orbitron',system-ui,sans-serif;font-size:.6rem;letter-spacing:.14em;text-transform:uppercase;color:#9fe9ff;text-align:right;padding:6px 8px;border-bottom:1px solid rgba(0,212,255,.3)}
.ats-tbl td{padding:6px 8px;text-align:right;border-bottom:1px solid rgba(255,255,255,.06);font-family:'JetBrains Mono',monospace;color:#f1f5f9}
.ats-tbl th:first-child,.ats-tbl td:first-child{text-align:left}
.ats-note{font-size:.8rem;color:#a9c7d6;margin:8px 0 0;line-height:1.45}
html[data-theme="light"] .ats-sec{background:#f4f7fa;border-color:#9fb3c4}
html[data-theme="light"] .ats-sec h2,html[data-theme="light"] .ats-tbl td{color:#0f172a}
html[data-theme="light"] .ats-note{color:#334155}
@media (max-width:760px){.ats-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.ats-kpis .rec-kpi.main{grid-column:1/-1}.ats-sec{padding:12px}
.ats-tbl{font-size:.78rem}.ats-tbl th,.ats-tbl td{padding:5px 4px}}
</style>'''

_ANCHOR = '<section class="rec-lens" aria-label="Two-lens accuracy split">'


def _rec(x: Dict[str, Any]) -> str:
    return (f'<span class="ats-w">{x["w"]}</span>\u2013<span class="ats-l">{x["l"]}</span>'
            f'\u2013<span class="ats-p">{x["p"]}</span>')


def section_html(d: Dict[str, Any]) -> str:
    o, st = d['overall'], d.get('streak') or {}
    e = html.escape
    pct = '\u2014' if o['pct'] is None else f"{o['pct']:.1f}%"
    diff = o.get('vs_break_even')
    if diff is None:
        cmp_txt, cmp_cls = 'no graded games', ''
    elif diff > 0:
        cmp_txt, cmp_cls = f'{diff:+.1f} pts vs 52.4% break-even', 'green'
    elif diff < 0:
        cmp_txt, cmp_cls = f'\u2212{abs(diff):.1f} pts vs 52.4% break-even', 'red'
    else:
        cmp_txt, cmp_cls = 'even with 52.4% break-even', 'gold'
    kind = st.get('kind')
    streak_txt = f'{kind}{st.get("n", 0)}' if kind else '\u2014'
    dots = ''.join(f'<i class="{"w" if c == "W" else "l"}" title="{c}"></i>' for c in st.get('last10') or [])
    rows = ''.join(
        f'<tr><td>{e(s)}</td><td>{_rec(b)}</td><td>{"\u2014" if b["pct"] is None else f"{b["pct"]:.1f}%"}</td>'
        f'<td class="{"ats-w" if (b.get("vs_break_even") or 0) > 0 else "ats-l"}">'
        f'{"\u2014" if b.get("vs_break_even") is None else f"{b["vs_break_even"]:+.1f}"}</td></tr>'
        for s, b in (d.get('by_sport') or {}).items())
    sk = d.get('skipped_by_reason') or {}
    labels = {'no_stored_ats_lean': 'no spread posted, so QISO stored no ATS lean',
              'not_in_daily_picks': 'not in the daily picks files',
              'unreadable_ats_lean': 'ATS lean unreadable', 'no_spread': 'no spread available',
              'no_final_score': 'no final score'}
    sk_txt = '; '.join(f'{v:,} {labels.get(k, k)}' for k, v in sorted(sk.items(), key=lambda kv: -kv[1]))
    span = f"{e(d.get('first', ''))} \u2192 {e(d.get('last', ''))}"
    return (
        ATS_CSS +
        '<section class="ats-sec" id="qiso-ats-record" aria-label="Against-the-spread record">'
        '<div class="rec-kicker">QISO &middot; Against the Spread</div>'
        '<h2>ATS Record &amp; Streak</h2>'
        '<div class="ats-kpis">'
        f'<div class="rec-kpi main"><div class="l">ATS Record (W\u2013L\u2013P)</div><div class="n">{_rec(o)}</div>'
        f'<div class="s">{o["n"]:,} graded ATS leans &middot; {span}</div></div>'
        f'<div class="rec-kpi {cmp_cls}"><div class="l">ATS Hit Rate</div><div class="n">{pct}</div>'
        f'<div class="s">{cmp_txt}</div></div>'
        f'<div class="rec-kpi {"green" if kind == "W" else "red"}"><div class="l">Current ATS Streak</div><div class="n">{streak_txt}</div>'
        f'<div class="s">Pushes don\u2019t break a streak</div><div class="rec-dots" aria-label="Last 10 ATS results">{dots}</div></div>'
        f'<div class="rec-kpi"><div class="l">Coverage</div><div class="n">{d.get("graded", 0):,}<span style="font-size:1rem;color:#a9c7d6"> / {d.get("settled_games", 0):,}</span></div>'
        f'<div class="s">settled games graded ATS &middot; {d.get("skipped", 0):,} skipped</div></div>'
        '</div>'
        '<table class="ats-tbl"><thead><tr><th>Sport</th><th>W\u2013L\u2013P</th><th>Hit %</th><th>vs 52.4%</th></tr></thead>'
        f'<tbody>{rows}</tbody></table>'
        f'<p class="ats-note">Graded against the spread stored with QISO\u2019s ATS lean in the daily picks at pick time. '
        f'Skipped {d.get("skipped", 0):,} of {d.get("settled_games", 0):,} settled games{(": " + e(sk_txt)) if sk_txt else ""}. '
        'Hit rate = wins \u00f7 (wins + losses). Tracked separately from the straight-up record. Research &amp; tracking only.</p>'
        '</section>'
    )


def inject_record_ats(doc: str, root: Path = ROOT) -> str:
    """Insert the ATS section right after the straight-up record + streak KPIs on /record."""
    if 'id="qiso-ats-record"' in doc:
        return doc
    d = load(root)
    if not d:
        return doc
    block = section_html(d)
    i = doc.find(_ANCHOR)
    if i < 0:
        j = doc.find('</main>')
        return doc if j < 0 else doc[:j] + block + doc[j:]
    return doc[:i] + block + doc[i:]


def main(argv: Optional[List[str]] = None) -> int:
    import sys
    argv = sys.argv[1:] if argv is None else argv
    if '--fetch-closes' in argv:
        print(json.dumps({'closes_added': fetch_closes()}))
    d = build()
    OUT.write_text(json.dumps(d, indent=1), encoding='utf-8')
    print(json.dumps({k: d[k] for k in ('settled_games', 'graded', 'skipped', 'skipped_by_reason', 'overall',
                                        'by_sport', 'streak', 'snapshot_counts', 'line_src_counts', 'first', 'last')}, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
