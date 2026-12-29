"""NB-34: +3% positive-edge-only filter toggle for /daily and /record.

Edge = QISO model win probability for the picked side minus the NO-VIG market
probability for that side, in probability points. Picks without a stored no-vig
market probability have no edge and are hidden while the filter is on.
Every number is computed from committed data only:
  * data/clv_summary.json            settled picks (pick_line = no-vig pick-time prob for moneylines)
  * dataset/qiso_track_record.csv    ledger model probability for the picked side
  * reports/daily/picks/picks-*.csv  daily model pick probability + no-vig market probability
  * data/ledger/prospective.db       fallback ledger model probabilities
Research & tracking only; not betting advice.
"""
from __future__ import annotations

import csv
import html
import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
PICKS_DIR = ROOT / 'reports/daily/picks'
TRACK = ROOT / 'dataset/qiso_track_record.csv'
LEDGER_DB = ROOT / 'data/ledger/prospective.db'
MIN_EDGE = 3.0


def _f(v: Any) -> Optional[float]:
    try:
        if v is None or str(v).strip() == '':
            return None
        x = float(v)
        return None if x != x else x
    except Exception:
        return None


def _csv(path: Path) -> List[Dict[str, str]]:
    try:
        with path.open(newline='', encoding='utf-8') as fh:
            return list(csv.DictReader(fh))
    except Exception:
        return []


def _daily_rows() -> Tuple[Dict[Tuple[str, str], Dict[str, str]], Dict[Tuple[str, str], Dict[str, str]]]:
    base: Dict[Tuple[str, str], Dict[str, str]] = {}
    v2: Dict[Tuple[str, str], Dict[str, str]] = {}
    for p in sorted(PICKS_DIR.glob('picks-*.csv')):
        tgt = v2 if p.name.startswith('picks-v2-') else base
        for r in _csv(p):
            tgt[(str(r.get('as_of') or ''), str(r.get('event_id') or ''))] = r
    return base, v2


def _side_of_team(team: str, home: str, away: str) -> Optional[str]:
    """Which side a (possibly shortened) team name refers to, e.g. 'Miami (FL)' -> 'Miami Hurricanes'."""
    t = (team or '').strip().lower()
    h, a = (home or '').strip().lower(), (away or '').strip().lower()
    if not t:
        return None
    if t == h and t != a:
        return 'home'
    if t == a and t != h:
        return 'away'
    ih, ia = t in h, t in a
    if ih != ia:
        return 'home' if ih else 'away'
    t2 = re.sub(r'\s*\([^)]*\)', '', t).strip()
    if t2 and t2 != t:
        ih, ia = t2 in h, t2 in a
        if ih != ia:
            return 'home' if ih else 'away'
    # ambiguous (e.g. 'Arizona' in 'Arizona State @ Arizona'): the shorter full name is the exact team
    if ih and ia and len(h) != len(a):
        return 'home' if len(h) < len(a) else 'away'
    return None


def _ledger_model() -> Dict[str, float]:
    out: Dict[str, float] = {}
    for r in _csv(TRACK):
        if r.get('source') == 'prospective_ledger':
            parts = str(r.get('record_id') or '').split('-')
            p = _f(r.get('model_projection'))
            if len(parts) >= 3 and p is not None:
                out[parts[2]] = p
    return out


def _ledger_db() -> Dict[str, List[float]]:
    try:
        c = sqlite3.connect(f'file:{LEDGER_DB}?mode=ro', uri=True)
        out = {str(ev): json.loads(p) for ev, p in c.execute('select event, p from forecasts')}
        c.close()
        return out
    except Exception:
        return {}


def settled_edges(records: Optional[List[Dict[str, Any]]] = None) -> Dict[int, Optional[float]]:
    """Edge (probability points) keyed by the record index used by qiso.record.settled_records."""
    if records is None:
        try:
            from qiso.clv_badges import load_history
            records = list(load_history())
        except Exception:
            records = []
    base, v2 = _daily_rows()
    lm = _ledger_model()
    ldb: Optional[Dict[str, List[float]]] = None
    out: Dict[int, Optional[float]] = {}
    for i, c in enumerate(records):
        e: Optional[float] = None
        try:
            src, market, eid = c.get('src'), c.get('market'), str(c.get('id'))
            game = str(c.get('game') or '')
            gm = re.split(r' @ | vs ', game, maxsplit=1)
            if len(gm) != 2:
                out[i] = None
                continue
            away, home = [re.sub(r'\s*\(neutral site\)\s*$', '', x).strip() for x in gm]
            team = re.sub(r'\s+win$', '', str(c.get('pick') or '').strip())
            side = _side_of_team(team, home, away)
            if src == 'ledger' and market == 'moneyline' and side:
                mp = lm.get(eid)
                if mp is None:
                    ldb = _ledger_db() if ldb is None else ldb
                    p = ldb.get(eid)
                    if p and len(p) == 3:
                        mp = p[0] if side == 'home' else p[2]
                mk = _f(c.get('pick_line'))
                if mp is not None and mk is not None:
                    e = (mp - mk) * 100.0
            elif src in ('daily', 'notion') and market in ('moneyline', 'spread') and c.get('type') == 'winner':
                k = (str(c.get('date') or ''), eid)
                b, v = base.get(k), v2.get(k)
                row = b or v
                if row:
                    rh, ra = str(row.get('home') or '').strip(), str(row.get('away') or '').strip()
                    # settled side from the row's own team names (full names)
                    s2 = _side_of_team(team, rh, ra) or side
                    if s2 is None:
                        # fall back to the summary game string
                        s2 = side
                    mp = mk = None
                    if b:
                        pk = str(b.get('pick') or '').strip()
                        pp = _f(b.get('pick_prob'))
                        ps = 'home' if pk == rh else ('away' if pk == ra else None)
                        if pp is not None and ps and s2:
                            mp = pp if ps == s2 else 1.0 - pp
                        nv = _f(b.get('market_novig_pick'))
                        if nv is not None and ps and s2:
                            mk = nv if ps == s2 else 1.0 - nv
                    if mk is None and market == 'moneyline':
                        mk = _f(c.get('pick_line'))
                    if mk is None and v and s2:
                        mh = _f(v.get('p_mkt_home'))
                        if mh is not None:
                            mk = mh if s2 == 'home' else 1.0 - mh
                    if mp is None and v and s2:
                        pk = str(v.get('pick') or '').strip()
                        pp = _f(v.get('pick_prob'))
                        ps = 'home' if pk == rh else ('away' if pk == ra else None)
                        if pp is not None and ps:
                            mp = pp if ps == s2 else 1.0 - pp
                    if mp is not None and mk is not None:
                        e = (mp - mk) * 100.0
        except Exception:
            e = None
        out[i] = None if e is None else round(e, 2)
    return out


def edge_passes(e: Optional[float]) -> bool:
    return e is not None and e >= MIN_EDGE - 1e-9


def filtered_stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    sel = [r for r in rows if edge_passes(r.get('edge'))]
    w = sum(1 for r in sel if r['result'] == 'win')
    l = sum(1 for r in sel if r['result'] == 'loss')
    st = [r['clv_state'] for r in sel if r.get('clv_state')]
    beat = st.count('beat')
    return {
        'n': len(sel), 'w': w, 'l': l, 'p': len(sel) - w - l,
        'pct': round(100.0 * w / (w + l), 1) if (w + l) else None,
        'clv_n': len(st), 'beat': beat, 'match': st.count('match'), 'miss': st.count('miss'),
        'beat_pct': round(100.0 * beat / len(st), 1) if st else None,
        'with_edge': sum(1 for r in rows if r.get('edge') is not None),
        'total': len(rows),
    }


def _pct(v: Optional[float]) -> str:
    return '\u2014' if v is None else f'{v:.1f}%'


EDGE_CSS = '''<style id="qiso-edge3-css">
.edge3-toggle{cursor:pointer;padding:6px 13px;background:rgba(8,12,18,.9);color:#9fffe0;border:1px solid #00ff88;
font-family:'Orbitron',system-ui,sans-serif;font-size:.64rem;letter-spacing:.12em;text-transform:uppercase;box-shadow:0 0 8px rgba(0,255,136,.35)}
.edge3-toggle.on,.edge3-toggle[aria-pressed="true"]{background:linear-gradient(180deg,#b9ffd9,#00ff88);color:#04120a;box-shadow:0 0 14px rgba(0,255,136,.85)}
.edge3-note{color:#a9c7d6;font-size:.82rem;margin:6px 0 10px}
.edge3-badge{display:inline-block;margin-left:6px;padding:1px 7px;border-radius:999px;font-family:'JetBrains Mono',monospace;font-size:.7rem;font-weight:700;border:1px solid rgba(0,212,255,.45);color:#d6f7ff;vertical-align:middle}
.edge3-badge.pos{border-color:#00ff88;color:#7dffa8;box-shadow:0 0 6px rgba(0,255,136,.6)}
.edge3-badge.neg{border-color:#ff3355;color:#ff8a9c}
.edge3-panel{margin:0 0 18px;padding:14px 16px;border:1px solid rgba(0,255,136,.55);background:linear-gradient(160deg,rgba(4,14,10,.95),rgba(8,18,20,.86));
clip-path:polygon(12px 0,100% 0,100% calc(100% - 12px),calc(100% - 12px) 100%,0 100%,0 12px);box-shadow:0 0 14px rgba(0,255,136,.18),inset 0 0 22px rgba(0,255,136,.05)}
.edge3-panel h2{margin:0 0 8px;font-size:1rem;color:#9fffe0}
.edge3-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:8px 0}
.edge3-grid div{padding:8px 10px;border:1px solid rgba(0,255,136,.3);background:rgba(4,8,14,.6)}
.edge3-grid b{display:block;font-family:'JetBrains Mono',monospace;font-size:1.35rem;color:#7dffa8}
.edge3-grid span{font-size:.64rem;text-transform:uppercase;letter-spacing:.1em;color:#a9c7d6}
.edge3-bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:0 0 14px}
body.edge3-on #upcoming-table tbody tr[data-league]:not([data-edge3="1"]){display:none !important}
body.edge3-on .top-card[data-edge3]:not([data-edge3="1"]){display:none !important}
html[data-theme="light"] .edge3-toggle{background:#fff;color:#065f46}
html[data-theme="light"] .edge3-panel{background:#f0fdf4}
html[data-theme="light"] .edge3-grid div{background:#fff}
html[data-theme="light"] .edge3-note{color:#334155}
@media (max-width:760px){.edge3-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>'''

EDGE_NOTE = ('Edge = QISO model win probability for the pick minus the <b>no-vig</b> market probability for that side '
             '(vig removed), in probability points. Picks with no stored no-vig market probability have no edge and are '
             'hidden while this filter is on. Over/under totals picks have no stored no-vig probability, so they never pass. '
             'Research &amp; tracking only &mdash; not betting advice.')


def _badge(e: Optional[float]) -> str:
    if e is None:
        return '<span class="edge3-badge" title="No stored no-vig market probability for this pick">edge n/a</span>'
    cls = 'pos' if e >= MIN_EDGE - 1e-9 else ('neg' if e < 0 else '')
    return f'<span class="edge3-badge {cls}" title="Model probability minus no-vig market probability">edge {e:+.1f}%</span>'


# ------------------------------------------------------------------ /record
def record_panel_html(stats: Dict[str, Any]) -> str:
    s = stats
    rec = f"{s['w']}\u2013{s['l']}" + (f"\u2013{s['p']}" if s['p'] else '')
    return f'''<div class="edge3-bar"><button type="button" class="edge3-toggle" id="edge3-toggle" aria-pressed="false">+3% Edge Only: OFF</button>
<span class="edge3-note" id="edge3-status">Showing all settled picks. Turn on to keep only picks whose no-vig edge was at least +3%.</span></div>
<section class="edge3-panel" id="edge3-panel" aria-label="Record for picks with at least +3% no-vig edge">
<h2>+3% No-Vig Edge Filter &middot; Settled Record</h2>
<div class="edge3-grid">
<div><b id="edge3-rec">{rec}</b><span>W\u2013L (filtered)</span></div>
<div><b id="edge3-pct">{_pct(s['pct'])}</b><span>Win %</span></div>
<div><b id="edge3-beat">{_pct(s['beat_pct'])}</b><span>Beat the close %</span></div>
<div><b id="edge3-n">n = {s['n']:,}</b><span>Filtered settled picks</span></div>
</div>
<p class="edge3-note">Beat the close: {s['beat']:,} of {s['clv_n']:,} filtered picks with a verified close ({s['match']:,} matched, {s['miss']:,} missed). A no-vig edge could be computed for {s['with_edge']:,} of {s['total']:,} settled picks. {EDGE_NOTE}</p>
</section>'''


RECORD_EDGE_JS = r'''<script id="qiso-edge3-record-js">
(function(){
  var btn = document.getElementById('edge3-toggle'); if (!btn) return;
  var on = false;
  try { on = new URLSearchParams(location.search).get('edge') === '3'; } catch (e) {}
  function apply(){
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    btn.classList.toggle('on', on);
    btn.textContent = on ? '+3% Edge Only: ON' : '+3% Edge Only: OFF';
    var st = document.getElementById('edge3-status');
    if (st) st.textContent = on ? 'Filter ON: only settled picks with a no-vig edge of at least +3% are listed below.' : 'Showing all settled picks. Turn on to keep only picks whose no-vig edge was at least +3%.';
    if (typeof window.rcrRecordSetEdge3 === 'function') window.rcrRecordSetEdge3(on);
  }
  btn.addEventListener('click', function(){ on = !on; apply(); });
  apply();
})();
</script>'''


def add_record_edges(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    edges = settled_edges()
    for r in rows:
        # NB-42: /record rows now come from the graded ledger and carry their own no-vig edge
        r['edge'] = r['ledger_edge'] if 'ledger_edge' in r else edges.get(r['i'])
    return rows


# ------------------------------------------------------------------ /daily
def _daily_edge_lookup(day: str) -> Dict[str, Dict[str, Any]]:
    """matchup 'away @ home' -> {'home','away','model pick prob by side','novig by side'} for one slate date."""
    base, v2 = _daily_rows()
    out: Dict[str, Dict[str, Any]] = {}
    keys = {k for k in list(base) + list(v2) if k[0] == day}
    for k in keys:
        b, v = base.get(k), v2.get(k)
        row = b or v
        home, away = str(row.get('home') or '').strip(), str(row.get('away') or '').strip()
        probs: Dict[str, float] = {}
        src = b or v
        pk = str(src.get('pick') or '').strip()
        pp = _f(src.get('pick_prob'))
        if pp is not None:
            if pk == home:
                probs = {'home': pp, 'away': 1 - pp}
            elif pk == away:
                probs = {'away': pp, 'home': 1 - pp}
        novig: Dict[str, float] = {}
        if b:
            from qiso.market_disagree import market_for_pick
            nv = market_for_pick(b)
            bpk = str(b.get('pick') or '').strip()
            if nv is not None:
                if bpk == home:
                    novig = {'home': nv, 'away': 1 - nv}
                elif bpk == away:
                    novig = {'away': nv, 'home': 1 - nv}
        if not novig and v:
            mh = _f(v.get('p_mkt_home'))
            if mh is not None:
                novig = {'home': mh, 'away': 1 - mh}
        out[f'{away} @ {home}'] = {'home': home, 'away': away, 'probs': probs, 'novig': novig}
    return out


def _daily_edge(lk: Dict[str, Dict[str, Any]], matchup: str, pick: str) -> Optional[float]:
    info = lk.get(matchup)
    if not info:
        return None
    side = 'home' if pick == info['home'] else ('away' if pick == info['away'] else None)
    if not side or side not in info['probs'] or side not in info['novig']:
        return None
    return round((info['probs'][side] - info['novig'][side]) * 100.0, 2)


def _text(s: str) -> str:
    return html.unescape(re.sub(r'<[^>]+>', '', s)).strip()


_ROW_RE = re.compile(r'<tr data-league="[^"]*"([^>]*)>(.*?)</tr>', re.S)
_CARD_RE = re.compile(r'<div class="top-card">(.*?)(?=<div class="top-card">|</div>\s*</div>\s*<h2|$)', re.S)


def inject_daily_edge_filter(doc: str) -> str:
    if 'id="qiso-edge3-toggle"' in doc or 'id="upcoming-table"' not in doc:
        return doc
    cache: Dict[str, Dict[str, Dict[str, Any]]] = {}
    slate = ''
    m = re.search(r'data-slate="(\d{4}-\d{2}-\d{2})"', doc)
    if m:
        slate = m.group(1)
    stats = {'rows': 0, 'with': 0, 'pass': 0}

    def lk_for(day: str) -> Dict[str, Dict[str, Any]]:
        if day not in cache:
            cache[day] = _daily_edge_lookup(day)
        return cache[day]

    def fix_row(mo: re.Match) -> str:
        attrs, inner = mo.group(1), mo.group(2)
        tds = re.findall(r'<td[^>]*>(.*?)</td>', inner, flags=re.S)
        if len(tds) < 3:
            return mo.group(0)
        dm = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', attrs)
        day = dm.group(1) if dm else slate
        mu = _text(tds[1]).replace('Unlined / Non-D1', '').strip()
        pm = re.search(r'<strong>(.*?)</strong>', tds[2], flags=re.S)
        pick = _text(pm.group(1)) if pm else _text(tds[2])
        e = _daily_edge(lk_for(day), mu, pick) if day else None
        stats['rows'] += 1
        stats['with'] += e is not None
        ok = edge_passes(e)
        stats['pass'] += ok
        badge = _badge(e)
        new_inner = inner
        # append badge inside the pick cell (3rd td)
        cnt = {'n': 0}

        def add_badge(tm: re.Match) -> str:
            cnt['n'] += 1
            if cnt['n'] == 3:
                return tm.group(1) + ' ' + badge + tm.group(2)
            return tm.group(0)
        new_inner = re.sub(r'(<td[^>]*>)(.*?)(</td>)', lambda t: (t.group(1) + t.group(2) + (' ' + badge if _td_index(inner, t) == 2 else '') + t.group(3)), inner, flags=re.S)
        tag = mo.group(0)[:mo.group(0).find('>')]
        return f'{tag} data-edge3="{"1" if ok else "0"}"{attrs and ""}>{new_inner}</tr>'

    doc = _ROW_RE.sub(fix_row, doc)

    def fix_card(mo: re.Match) -> str:
        card = mo.group(0)
        mm = re.search(r'<div class="matchup">(.*?)</div>', card, flags=re.S)
        pm = re.search(r'Pick:\s*<strong>(.*?)</strong>', card, flags=re.S)
        if not mm or not pm:
            return card
        e = _daily_edge(lk_for(slate), _text(mm.group(1)), _text(pm.group(1))) if slate else None
        ok = edge_passes(e)
        card = card.replace('<div class="top-card">', f'<div class="top-card" data-edge3="{"1" if ok else "0"}">', 1)
        return card.replace(pm.group(0), pm.group(0) + ' ' + _badge(e), 1)

    doc = _CARD_RE.sub(fix_card, doc)

    toggle = (f'<button type="button" class="pill edge3-toggle" id="qiso-edge3-toggle" aria-pressed="false">+3% Edge Only</button>'
              f'<span class="edge3-note" id="qiso-edge3-count">{stats["pass"]} of {stats["rows"]} picks have a no-vig edge of at least +3% '
              f'({stats["with"]} have a no-vig market probability)</span>')
    if 'id="top-toggle"' in doc:
        doc = re.sub(r'(<button[^>]*id="top-toggle"[^>]*>.*?</button>)', lambda t: t.group(1) + '\n  ' + toggle, doc, count=1, flags=re.S)
    else:
        doc = doc.replace('<div class="table-wrap"><table id="upcoming-table">', '<div class="controls">' + toggle + '</div><div class="table-wrap"><table id="upcoming-table">', 1)
    note = f'<p class="edge3-note" id="qiso-edge3-note">{EDGE_NOTE}</p>'
    doc = doc.replace('<div class="table-wrap"><table id="upcoming-table">', note + '<div class="table-wrap"><table id="upcoming-table">', 1)
    js = '''<script id="qiso-edge3-daily-js">
(function(){
  var btn = document.getElementById('qiso-edge3-toggle'); if (!btn) return;
  var on = false;
  try { on = new URLSearchParams(location.search).get('edge') === '3'; } catch (e) {}
  function apply(){
    document.body.classList.toggle('edge3-on', on);
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    btn.classList.toggle('active', on);
  }
  btn.addEventListener('click', function(){ on = !on; apply(); });
  apply();
})();
</script>'''
    if '</head>' in doc:
        doc = doc.replace('</head>', EDGE_CSS + '</head>', 1)
    if '</body>' in doc:
        doc = doc.replace('</body>', js + '</body>', 1)
    else:
        doc += js
    return doc


def _td_index(inner: str, tm: re.Match) -> int:
    return len(re.findall(r'<td[^>]*>', inner[:tm.start()]))
