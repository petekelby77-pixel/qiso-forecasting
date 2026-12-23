"""NB-30: collapsed gray detail text, tightened homepage, and the Human vs Model page (/versus).

Research & tracking only. Every number comes from QISO's real data:
  * today's lined games  -> latest reports/daily/picks/picks-v2-*.csv (same file /daily uses)
  * QISO settled record  -> qiso.tools_pages.ledger_picks() (verified prospective ledger)
  * auto-grading         -> qiso.tools_pages.lab_records() settled winner picks
Human picks are stored only in the visitor's browser (localStorage 'rcr_human_vs_model_v1').
"""
from __future__ import annotations

import html
import json
import re
from typing import Any, Dict, List, Optional

# ------------------------------------------------------------------ details toggle styling
DETAILS_CSS = '''<style id="rcr-details-css">
details.rcr-details-toggle{margin:8px 0 0;padding:0;border:1px solid rgba(0,212,255,.28);border-left:2px solid rgba(240,184,73,.75);
background:linear-gradient(135deg,rgba(6,10,16,.82),rgba(12,18,26,.7));position:relative}
details.rcr-details-toggle>summary{cursor:pointer;list-style:none;display:flex;align-items:center;gap:8px;padding:6px 12px;
font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.62rem;letter-spacing:.18em;text-transform:uppercase;color:#9fe9ff;
user-select:none}
details.rcr-details-toggle>summary::-webkit-details-marker{display:none}
details.rcr-details-toggle>summary::before{content:"";width:0;height:0;border-top:4px solid transparent;border-bottom:4px solid transparent;
border-left:6px solid #f0b849;transition:transform .18s ease;filter:drop-shadow(0 0 4px rgba(240,184,73,.8))}
details.rcr-details-toggle[open]>summary::before{transform:rotate(90deg)}
details.rcr-details-toggle>summary:hover{color:#fff;text-shadow:0 0 8px rgba(0,212,255,.8)}
details.rcr-details-toggle>summary::after{content:"";flex:1;height:1px;background:linear-gradient(90deg,rgba(0,212,255,.45),rgba(240,184,73,.35),rgba(255,51,85,0))}
.rcr-details-body{padding:4px 12px 9px;display:grid;gap:4px;font-size:.82rem;color:#b8c7d6}
.rcr-details-body .muted,.rcr-details-body .spark-cap,.rcr-details-body .edge-batt-foot{margin:0 !important;display:block}
.rcr-details-body .spark-cap{font-size:.76rem}
details.rcr-fold{margin:14px 0;border:1px solid rgba(0,212,255,.35);position:relative;
background:linear-gradient(135deg,rgba(8,12,18,.92),rgba(14,20,28,.85));
box-shadow:0 0 0 1px rgba(240,184,73,.18),inset 0 0 18px rgba(0,212,255,.05)}
details.rcr-fold::before,details.rcr-fold::after{content:"";position:absolute;width:12px;height:12px;pointer-events:none}
details.rcr-fold::before{top:-1px;left:-1px;border-top:2px solid #00ff88;border-left:2px solid #00ff88}
details.rcr-fold::after{bottom:-1px;right:-1px;border-bottom:2px solid #ff3355;border-right:2px solid #ff3355}
details.rcr-fold>summary{cursor:pointer;list-style:none;display:flex;align-items:center;gap:10px;padding:12px 18px;
font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.76rem;letter-spacing:.16em;text-transform:uppercase;
background:linear-gradient(90deg,#bff4ff,#7de8ff 40%,#ffe08a);-webkit-background-clip:text;background-clip:text;color:transparent;
-webkit-text-fill-color:transparent}
details.rcr-fold>summary::-webkit-details-marker{display:none}
details.rcr-fold>summary .chev{margin-left:auto;color:#f0b849;-webkit-text-fill-color:#f0b849;transition:transform .18s ease;display:inline-block}
details.rcr-fold[open]>summary .chev{transform:rotate(180deg)}
details.rcr-fold>summary:hover{filter:drop-shadow(0 0 6px rgba(0,212,255,.7))}
details.rcr-fold>.rcr-fold-body{padding:4px 16px 16px}
details.rcr-fold>.rcr-fold-body>h2:first-child,details.rcr-fold>.rcr-fold-body>section>h2:first-child{margin-top:6px}
.clv-more{margin-top:6px}
.clv-more>summary{font-size:.6rem !important}
html[data-theme="light"] details.rcr-details-toggle{background:#f4f7fa;border-color:#9fb3c4}
html[data-theme="light"] details.rcr-details-toggle>summary{color:#064e78}
html[data-theme="light"] .rcr-details-body{color:#1f2d3d}
html[data-theme="light"] details.rcr-fold{background:linear-gradient(135deg,#f8fafc,#e6eaf0)}
html[data-theme="light"] details.rcr-fold>summary{background:none;-webkit-text-fill-color:#5a3a00;color:#5a3a00}
</style>'''


def _ensure_css(doc: str) -> str:
    if 'id="rcr-details-css"' in doc:
        return doc
    if '</head>' in doc:
        return doc.replace('</head>', DETAILS_CSS + '</head>', 1)
    return doc


def _toggle(summary: str, inner: str, cls: str = 'rcr-details-toggle') -> str:
    return f'<details class="{cls}"><summary>{summary}</summary><div class="rcr-details-body">{inner}</div></details>'


# ------------------------------------------------------------------ /daily top-pick cards
_FOOT_RE = re.compile(r'<div class="edge-batt-foot">.*?</div>', re.S)
_CAP_RE = re.compile(r'<span class="spark-cap">.*?</span>', re.S)
_MUTED_RE = re.compile(r'<div class="muted">.*?</div>', re.S)


def _collapse_card(card: str) -> str:
    if 'rcr-details-toggle' in card:
        return card
    moved: List[str] = []

    def take(rx):
        nonlocal card
        m = rx.search(card)
        if m:
            moved.append(m.group(0))
            card = card[:m.start()] + card[m.end():]

    take(_CAP_RE)
    take(_FOOT_RE)
    take(_MUTED_RE)
    if not moved:
        return card
    drawer = _toggle('Details', ''.join(moved))
    # keep the drawer after the CLV badge (end of card content, before the card's closing </div>)
    # Walk the card's divs; the card closes when depth returns to 0 (the last card's chunk also
    # carries the closing </div> of .top-grid, which must stay outside the card).
    depth = 1  # the opening <div class="top-card"> is not part of the chunk
    for m in re.finditer(r'<div\b|</div>', card):
        depth += 1 if m.group(0) != '</div>' else -1
        if depth == 0:
            return card[:m.start()] + drawer + card[m.start():]
    return card + drawer


def collapse_daily_details(doc: str) -> str:
    start = doc.find('<div class="top-grid">')
    if start < 0:
        return doc
    end = doc.find('<h2>Upcoming Games</h2>', start)
    if end < 0:
        end = len(doc)
    seg = doc[start:end]
    parts = seg.split('<div class="top-card">')
    if len(parts) < 2:
        return doc
    seg = parts[0] + ''.join('<div class="top-card">' + _collapse_card(p) for p in parts[1:])
    return _ensure_css(doc[:start] + seg + doc[end:])


# ------------------------------------------------------------------ homepage: CLV helper text + tightened lower sections
_CLV_INTRO_RE = re.compile(r'(<section class="clv-tracker"[^>]*>\s*<h2>.*?</h2>)\s*(<p class="clv-meta"[^>]*>.*?</p>)', re.S)
_CLV_NOTE_RE = re.compile(r'<p class="clv-meta"[^>]*margin-top:10px[^>]*>.*?</p>', re.S)
_RECENT_RE = re.compile(r'(<h3>Recent settled picks</h3>\s*<ul class="clv-list">)(.*?)(</ul>)', re.S)


def _fold(label: str, inner: str, fid: str) -> str:
    return (f'<details class="rcr-fold" id="{fid}"><summary>{label} <span class="chev" aria-hidden="true">&#9662;</span></summary>'
            f'<div class="rcr-fold-body">{inner}</div></details>')


def _close_matching_div(doc: str, start: int) -> int:
    """Index just after the </div> that closes the <div ...> starting at start."""
    depth = 0
    for m in re.finditer(r'<div\b|</div>', doc[start:]):
        depth += 1 if m.group(0) == '<div' else -1
        if depth == 0:
            return start + m.end()
    return -1


def tighten_home(doc: str, recent_visible: int = 5) -> str:
    if 'id="rcr-home-tight"' in doc:
        return doc
    # 1. CLV helper paragraphs -> one "How CLV works" drawer right under the CLV Tracker header
    helpers: List[str] = []
    m = _CLV_INTRO_RE.search(doc)
    if m:
        helpers.append(m.group(2))
        doc = doc[:m.start(2)] + doc[m.end(2):]
    notes = list(_CLV_NOTE_RE.finditer(doc))
    insert_at = None
    if m:
        h2_end = doc.find('</h2>', doc.find('<section class="clv-tracker"')) + len('</h2>')
        insert_at = h2_end
    for n in reversed(notes):
        helpers.append(n.group(0))
        doc = doc[:n.start()] + doc[n.end():]
    if helpers and insert_at is not None:
        doc = doc[:insert_at] + _toggle('How CLV works', ''.join(helpers)) + doc[insert_at:]

    # 2. Recent settled picks: first N visible, the rest behind a small drawer
    m = _RECENT_RE.search(doc)
    if m:
        items = re.findall(r'<li\b.*?</li>', m.group(2), re.S)
        if len(items) > recent_visible:
            doc = doc[:m.start(2)] + ''.join(items[:recent_visible]) + doc[m.end(2):m.end(3)] + _toggle(
                f'Show {len(items) - recent_visible} more recent settled picks', '<ul class="clv-list">' + ''.join(items[recent_visible:]) + '</ul>') + doc[m.end(3):]

    # 3. Closing Line Comparison -> collapsed fold
    k = doc.find('<div class="close-cmp" id="close-compare">')
    if k >= 0:
        e = _close_matching_div(doc, k)
        if e > 0:
            block = doc[k:e]
            rows = max(0, block.count('<tr>') - 1)
            games = len(set(re.findall(r'<tr><td class="mono">[^<]*</td><td>[^<]*</td><td>([^<]*)</td>', block)))
            label = f'Show Closing Line Comparison ({rows} rows' + (f' &middot; {games} games' if games else '') + ')'
            doc = doc[:k] + _fold(label, block, 'fold-close-compare') + doc[e:]

    # 4. Full dashboard lower sections (shown when "Open Full Dashboard" is used) -> collapsed folds
    k = doc.find('<section class="banner">')
    if k >= 0:
        e = doc.find('</section>', k)
        if e > 0:
            e += len('</section>')
            doc = doc[:k] + _fold('Show Quick Summary', doc[k:e], 'fold-quick-summary') + doc[e:]
    k = doc.find('<h2 style="color:var(--gold)">Leagues Tracked</h2>')
    if k >= 0:
        c = doc.find('<div class="cards">', k)
        e = _close_matching_div(doc, c) if c >= 0 else -1
        if e > 0:
            n = doc[c:e].count('<div class="card">')
            doc = doc[:k] + _fold(f'Show Leagues Tracked ({n} leagues)', doc[k:e], 'fold-leagues') + doc[e:]
    k = doc.find('<details>\n    <summary>Show technical data')
    if k < 0:
        mm = re.search(r'<details>\s*<summary>Show technical data[^<]*</summary>', doc)
        k = mm.start() if mm else -1
    if k >= 0:
        e = doc.find('</details>', k)
        if e > 0:
            e += len('</details>')
            doc = doc[:k] + _fold('Show Paper &amp; Market Ledgers', doc[k:e], 'fold-ledgers') + doc[e:]
    doc = doc.replace('</body>', '<span id="rcr-home-tight" hidden></span></body>', 1)
    return _ensure_css(doc)


# ------------------------------------------------------------------ /versus data
def _num(v: Any) -> Optional[float]:
    try:
        f = float(v)
        return None if f != f else f
    except Exception:
        return None


def _fmt_spread(v: float) -> str:
    if abs(v) < 1e-9:
        return 'PK'
    s = f'{abs(v):g}'
    return ('-' if v < 0 else '+') + s


def lined_games() -> Dict[str, Any]:
    """Today's real lined games from the latest picks file (the same source /daily renders)."""
    from qiso import tools_pages as T
    df = T._latest_picks()
    _live_splits_cache.clear()  # NB-41: re-read the live splits file on every page render
    out: List[Dict[str, Any]] = []
    slate = ''
    if df is None:
        return {'slate': slate, 'games': out}
    for _, r in df.iterrows():
        hs = _num(r.get('market_home_spread'))
        if hs is None:
            continue
        away, home = str(r.get('away') or '').strip(), str(r.get('home') or '').strip()
        pick = str(r.get('pick') or '').strip()
        if not away or not home or pick not in (away, home):
            continue
        slate = slate or str(r.get('as_of') or '')
        pick_home = pick == home
        other = away if pick_home else home
        pick_spread = hs if pick_home else -hs
        p = _num(r.get('pick_prob'))
        start = str(r.get('start_pt') or '')
        if str(r.get('game_state') or 'pre').lower() in ('post', 'final'):
            continue
        out.append({
            'id': str(r.get('event_id') or ''), 'sport': T._sport(r.get('sport')),
            'date': start[:10] or slate, 'start': start,
            'away': away, 'home': home, 'game': f'{away} @ {home}',
            'qiso_pick': pick, 'qiso_prob': None if p is None else round(p * 100, 1),
            'other': other,
            'qiso_line': f'{pick} {_fmt_spread(pick_spread)}',
            'other_line': f'{other} {_fmt_spread(-pick_spread)}',
            'home_spread': hs,
            'splits_html': _splits_html(r),
            'injury_html': _injury_html(r),
            'auto_signals': _auto_signals(r),
        })
    out.sort(key=lambda g: (g['start'], g['sport'], g['game']))
    return {'slate': slate, 'games': out}


_live_splits_cache: Dict[str, Any] = {}


def _start_utc(start_pt: str) -> Optional[str]:
    try:
        import pandas as pd
        return pd.Timestamp(str(start_pt)[:16]).tz_localize('America/Los_Angeles').tz_convert('UTC').isoformat()
    except Exception:
        return None


def _splits_html(r: Any) -> str:
    """NB-41: same live ScoresAndOdds ticket/money cell /daily shows; honest 'Splits: N/A' otherwise."""
    try:
        from qiso.sharp_splits import splits_cell_html, load_live_splits
        if 'live' not in _live_splits_cache:
            _live_splits_cache['live'] = load_live_splits()
        return splits_cell_html(str(r.get('sport') or ''), str(r.get('away') or ''), str(r.get('home') or ''),
                                _start_utc(str(r.get('start_pt') or '')), _live_splits_cache['live'])
    except Exception:
        return '<span class="splits-na muted">Splits: N/A</span>'


def _injury_html(r: Any) -> str:
    """NB-41: same ESPN injury-adjustment badge /daily shows (unavailable shown honestly)."""
    try:
        from qiso.injury_adjust import injury_badge_html
        return injury_badge_html({k: r.get(k) for k in r.keys()}) or '<span class="inj-detail">Injury status: not reported</span>'
    except Exception:
        return ''


def _auto_signals(r: Any) -> List[str]:
    """NB-41: signal tags pre-filled on one-tap AGREE/FADE logs, only from real data on the game."""
    tags: List[str] = []
    try:
        from qiso.sharp_splits import match_game, sharp_signals
        live = _live_splits_cache.get('live') or {}
        g = match_game(str(r.get('sport') or '').lower(), str(r.get('away') or ''), str(r.get('home') or ''),
                       _start_utc(str(r.get('start_pt') or '')), live.get('games') or [])
        if g and (g.get('sharp_signals') or sharp_signals(g)):
            tags.append('Sharp Split')
    except Exception:
        pass
    if str(r.get('inj_status') or '') == 'ADJUSTED':
        tags.append('Injury Flag')
    p = _num(r.get('pick_prob'))
    if p is not None and p >= 0.65:
        tags.append('High Win %')
    return tags


def settled_winners() -> List[Dict[str, Any]]:
    """Settled QISO winner picks (real results) used to auto-grade logged Human vs Model picks."""
    from qiso import tools_pages as T
    best: Dict[str, Dict[str, Any]] = {}
    for r in T.lab_records():
        if r.get('type') != 'winner' or r.get('result') not in ('win', 'loss', 'push'):
            continue
        eid = str(r['key'].split(':')[1])
        cur = best.get(eid)
        if cur is None or (r.get('market') == 'spread' and cur.get('market') != 'spread'):
            best[eid] = {'id': eid, 'date': r.get('date'), 'sport': r.get('sport'), 'game': r.get('game'),
                         'pick': re.sub(r'\s+win$', '', str(r.get('pick') or '')).strip(),
                         'result': r.get('result'), 'market': r.get('market')}
    return sorted(best.values(), key=lambda x: str(x['date']))


def qiso_ledger_record() -> Dict[str, Any]:
    from qiso import tools_pages as T
    L = T.ledger_picks()
    w = sum(1 for r in L if r['result'] == 'win')
    n = len(L)
    streak = ''
    if L:
        last = L[-1]['result']
        k = 0
        for r in reversed(L):
            if r['result'] != last:
                break
            k += 1
        streak = ('W' if last == 'win' else 'L') + str(k)
    return {'w': w, 'l': n - w, 'n': n, 'pct': round(100 * w / n, 1) if n else None, 'streak': streak}


VERSUS_CSS = '''<style id="rcr-versus-css">
.vs-board{display:grid;grid-template-columns:1fr auto 1fr;gap:16px;align-items:stretch;margin:14px 0 22px}
.vs-card{position:relative;padding:18px 20px;border:1px solid rgba(0,212,255,.4);
background:linear-gradient(150deg,rgba(6,10,16,.95),rgba(14,20,30,.85));box-shadow:inset 0 0 24px rgba(0,212,255,.06)}
.vs-card.human{border-top:3px solid #f0b849;box-shadow:0 0 18px rgba(240,184,73,.18),inset 0 0 24px rgba(240,184,73,.05)}
.vs-card.model{border-top:3px solid #00d4ff;box-shadow:0 0 18px rgba(0,212,255,.2),inset 0 0 24px rgba(0,212,255,.06)}
.vs-card h2{margin:0 0 10px;font-family:'Orbitron',system-ui,sans-serif;font-size:.9rem;letter-spacing:.2em}
.vs-card .vs-rec{font-family:'JetBrains Mono',monospace;font-weight:800;font-size:2.6rem;line-height:1;
text-shadow:0 0 14px currentColor}
.vs-card.human .vs-rec{color:#ffe08a}.vs-card.model .vs-rec{color:#7de8ff}
.vs-card .vs-sub{font-size:.78rem;color:#a9c7d6;margin:4px 0 12px}
.vs-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.vs-stats div{padding:8px;border:1px solid rgba(0,212,255,.25);background:rgba(4,8,14,.6)}
.vs-stats b{display:block;font-family:'JetBrains Mono',monospace;font-size:1.15rem;color:#f1f5f9}
.vs-stats span{font-size:.64rem;text-transform:uppercase;letter-spacing:.1em;color:#a9c7d6}
.vs-mid{align-self:center;font-family:'Orbitron',system-ui,sans-serif;font-weight:800;font-size:1.6rem;color:#f0b849;
text-shadow:0 0 14px rgba(240,184,73,.9)}
.vs-note{font-size:.8rem;color:#a9c7d6}
.vs-games{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px}
.vs-game{padding:12px 14px;border:1px solid rgba(0,212,255,.3);border-left:3px solid rgba(240,184,73,.7);background:rgba(6,10,16,.85)}
.vs-game .lg{font-family:'Orbitron',system-ui,sans-serif;font-size:.62rem;letter-spacing:.16em;color:#9fe9ff}
.vs-game .mu{font-weight:700;margin:3px 0}
.vs-game .qp{font-size:.86rem;color:#d6f7ff}
.vs-game .qp b{color:#7dffa8}
.vs-btns{display:flex;gap:8px;margin-top:9px;flex-wrap:wrap}
.vs-btns button{flex:1 1 120px;cursor:pointer;padding:7px 8px;font-family:'Orbitron',system-ui,sans-serif;font-size:.62rem;letter-spacing:.08em;
font-weight:700;background:rgba(6,10,16,.9);border:1px solid rgba(0,212,255,.6);color:#d6f7ff}
.vs-btns button.agree.on{background:linear-gradient(180deg,#d9fff1,#00ff88);color:#02140e;border-color:#d9fff1;box-shadow:0 0 10px rgba(0,255,136,.7)}
.vs-btns button.fade.on{background:linear-gradient(180deg,#fff1c2,#ffb800);color:#0a0c10;border-color:#fff1c2;box-shadow:0 0 10px rgba(255,184,0,.7)}
.vs-pill{display:inline-block;padding:1px 8px;font-size:.7rem;font-weight:700;border:1px solid}
.vs-pill.agree{color:#7dffa8;border-color:#00ff88}.vs-pill.fade{color:#ffe08a;border-color:#ffb800}
.vs-res{display:inline-flex;gap:3px;flex-wrap:wrap}
.vs-res button,.vs-del{cursor:pointer;padding:2px 6px;font-size:.68rem;font-weight:700;background:rgba(6,10,16,.9);border:1px solid #475569;color:#cbd5e1}
.vs-res button.on[data-r="win"]{background:#00ff88;color:#02140e;border-color:#d9fff1}
.vs-res button.on[data-r="loss"]{background:#ff3355;color:#fff;border-color:#ffb3c0}
.vs-res button.on[data-r="push"]{background:#94a3b8;color:#0a0c10}
.vs-del{border-color:#ff3355;color:#ff8a9c}
.vs-auto{font-size:.66rem;color:#7de8ff;display:block}
.vs-tools{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:0 0 10px}
.vs-tools button{cursor:pointer;padding:6px 12px;font-family:'Orbitron',system-ui,sans-serif;font-size:.64rem;letter-spacing:.12em;
background:rgba(6,10,16,.9);color:#ffe08a;border:1px solid rgba(255,184,0,.7)}
@media (max-width:820px){.vs-board{grid-template-columns:1fr}.vs-mid{text-align:center}}
/* NB-41 upgrades */
.vs-h2h{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px}
.vs-h2h div{padding:8px;border:1px solid rgba(240,184,73,.35);background:rgba(4,8,14,.6)}
.vs-h2h b{display:block;font-family:'JetBrains Mono',monospace;font-size:1.05rem;color:#ffe08a}
.vs-h2h span{font-size:.62rem;text-transform:uppercase;letter-spacing:.1em;color:#a9c7d6}
.vs-game .vs-extra{margin-top:6px;font-size:.74rem}
.vs-game .vs-extra .inj-cell{margin-top:3px}
.vs-game .lg .tip{color:#ffe08a}
.vs-custom{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;align-items:end;margin-top:8px}
.vs-custom label{display:flex;flex-direction:column;gap:3px;font-size:.64rem;letter-spacing:.1em;text-transform:uppercase;color:#9fe9ff}
.vs-custom input,.vs-custom select{padding:9px 8px;font-size:16px;background:rgba(4,8,14,.85);color:#f1f5f9;border:1px solid rgba(0,212,255,.45);min-width:0;width:100%;box-sizing:border-box}
.vs-custom-btns{display:flex;gap:6px;flex-wrap:wrap;grid-column:1/-1}
.vs-custom-btns button{flex:1 1 90px;cursor:pointer;min-height:42px;padding:8px 10px;font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.66rem;letter-spacing:.1em;
background:rgba(6,10,16,.9);border:1px solid rgba(0,212,255,.6);color:#d6f7ff}
.vs-custom-btns button[data-log="win"]{border-color:#00ff88;color:#7dffa8}
.vs-custom-btns button[data-log="loss"]{border-color:#ff3355;color:#ffb3c0}
.vs-custom-btns button[data-log="push"]{border-color:#94a3b8}
#vs-custom-msg{margin:6px 0 0}
.vs-pill.custom{color:#9fe9ff;border-color:#00d4ff}
.vs-res button{min-height:28px;min-width:40px}
@media (max-width:700px){
.vs-board{gap:10px;margin:10px 0 14px}.vs-card{padding:12px 12px}.vs-card .vs-rec{font-size:2rem}
.vs-stats{gap:5px}.vs-stats div,.vs-h2h div{padding:6px}.vs-stats b{font-size:1rem}
.vs-games{grid-template-columns:1fr;gap:9px}
.vs-btns button{min-height:44px;font-size:.66rem}
.vs-log-wrap table,.vs-log-wrap thead{display:block}.vs-log-wrap thead{display:none}
.vs-log-wrap tbody{display:grid;gap:8px}
.vs-log-wrap tr{display:grid;grid-template-columns:1fr 1fr;gap:3px 8px;padding:9px 10px;border:1px solid rgba(0,212,255,.3);background:rgba(6,10,16,.85)}
.vs-log-wrap td{display:block;border:0 !important;padding:2px 0 !important;white-space:normal !important}
.vs-log-wrap td:nth-child(2),.vs-log-wrap td:nth-child(6),.vs-log-wrap td.vs-sig-cell{grid-column:1/-1}
.vs-log-wrap td::before{display:block;font-size:.58rem;letter-spacing:.12em;text-transform:uppercase;color:#9fe9ff}
.vs-log-wrap td:nth-child(3)::before{content:"Your pick"}.vs-log-wrap td:nth-child(4)::before{content:"QISO pick"}
.vs-log-wrap td:nth-child(6)::before{content:"Result"}
.vs-res button{min-height:38px;min-width:52px;font-size:.74rem}
.vs-del{min-height:36px;min-width:36px}
td .sig-chips{min-width:0 !important}
}
html[data-theme="light"] .vs-custom input,html[data-theme="light"] .vs-custom select{background:#fff;color:#0f172a}
html[data-theme="light"] .vs-h2h div{background:#fff}
html[data-theme="light"] .vs-card,html[data-theme="light"] .vs-game{background:linear-gradient(150deg,#f8fafc,#e6eaf0)}
html[data-theme="light"] .vs-stats div{background:#fff}
html[data-theme="light"] .vs-stats b,html[data-theme="light"] .vs-game .qp{color:#0f172a}
html[data-theme="light"] .vs-card .vs-sub,html[data-theme="light"] .vs-stats span,html[data-theme="light"] .vs-note{color:#1f2d3d}
html[data-theme="light"] .vs-card.human .vs-rec{color:#8a5a00}html[data-theme="light"] .vs-card.model .vs-rec{color:#0369a1}
html[data-theme="light"] .vs-btns button,html[data-theme="light"] .vs-tools button{background:#fff;color:#064e78}
</style>'''

VERSUS_JS = r'''<script id="rcr-versus-js">
(function(){
  var KEY = 'rcr_human_vs_model_v1';
  var G = window.RCR_VS_GAMES || [], S = window.RCR_VS_SETTLED || [];
  function load(){ try { var a = JSON.parse(localStorage.getItem(KEY) || '[]'); return Array.isArray(a) ? a : []; } catch(e){ return []; } }
  function save(a){ try { localStorage.setItem(KEY, JSON.stringify(a)); } catch(e){} }
  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function norm(s){ return String(s || '').toLowerCase().replace(/\s+win$/, '').replace(/[^a-z0-9]/g, ''); }
  function key(p){ return (p.event_id || p.game) + '|' + p.date; }
  function settledFor(p){
    for (var i = 0; i < S.length; i++) { if (p.event_id && S[i].id === p.event_id) return S[i]; }
    for (var j = 0; j < S.length; j++) {
      var g = norm(S[j].game), a = norm(p.away), h = norm(p.home);
      if (a && h && g.indexOf(a) >= 0 && g.indexOf(h) >= 0 && (!p.date || !S[j].date || Math.abs(new Date(S[j].date) - new Date(p.date)) <= 2 * 864e5)) return S[j];
    }
    return null;
  }
  function flip(r){ return r === 'win' ? 'loss' : (r === 'loss' ? 'win' : r); }
  // returns {you, qiso, src}
  function grade(p){
    var s = settledFor(p), q = null;
    if (s) {
      var sp = norm(s.pick);
      if (sp === norm(p.qiso_pick)) q = s.result;
      else if (sp === norm(p.other)) q = flip(s.result);
    }
    if (p.manual) return { you: p.manual, qiso: q, src: 'manual' };
    if (p.choice === 'custom') return { you: null, qiso: q, src: '' };
    if (q) { return { you: p.choice === 'agree' ? q : flip(q), qiso: q, src: 'auto' }; }
    return { you: null, qiso: null, src: '' };
  }
  function rec(list){ var w = 0, l = 0, p = 0; list.forEach(function(r){ if (r === 'win') w++; else if (r === 'loss') l++; else if (r === 'push') p++; }); return { w: w, l: l, p: p }; }
  function recTxt(r){ return r.w + '\u2013' + r.l + (r.p ? '\u2013' + r.p : ''); }
  function pct(w, l){ return (w + l) ? (100 * w / (w + l)).toFixed(1) + '%' : '\u2014'; }
  function streak(list){
    var res = list.filter(function(r){ return r === 'win' || r === 'loss'; });
    if (!res.length) return '—';
    var last = res[res.length - 1], k = 0;
    for (var i = res.length - 1; i >= 0 && res[i] === last; i--) k++;
    return (last === 'win' ? 'W' : 'L') + k;
  }
  function chrono(a){ return a.slice().sort(function(x, y){ return String(x.date || '').localeCompare(String(y.date || '')) || String(x.ts || '').localeCompare(String(y.ts || '')); }); }
  function setTxt(id, v){ var el = document.getElementById(id); if (el) el.textContent = v; }
  function renderBoard(){
    var a = load(), you = [], agree = 0, con = [], qm = [], ag = [], fd = [];
    chrono(a).forEach(function(p){ var g = grade(p);
      if (p.choice === 'agree') { agree++; ag.push(g.you); } else if (p.choice === 'fade') { con.push(g.you); fd.push(g.you); }
      you.push(g.you); if (g.qiso && p.choice !== 'custom') qm.push(g.qiso); });
    var yr = rec(you), cr = rec(con), qr = rec(qm), ar = rec(ag), fr = rec(fd);
    setTxt('vs-you-streak', streak(you));
    setTxt('vs-agree-wr', ar.w + ar.l ? recTxt(ar) + ' · ' + pct(ar.w, ar.l) : '—');
    setTxt('vs-fade-wr', fr.w + fr.l ? recTxt(fr) + ' · ' + pct(fr.w, fr.l) : '—');
    document.getElementById('vs-you-rec').textContent = recTxt(yr);
    document.getElementById('vs-you-sub').textContent = a.length + ' logged pick' + (a.length === 1 ? '' : 's') + ' \u00b7 ' + (yr.w + yr.l + yr.p) + ' graded';
    document.getElementById('vs-you-pct').textContent = pct(yr.w, yr.l);
    document.getElementById('vs-agree').textContent = a.length ? (100 * agree / a.length).toFixed(1) + '%' : '\u2014';
    document.getElementById('vs-contra').textContent = con.length ? recTxt(cr) : '\u2014';
    document.getElementById('vs-model-h2h').textContent = qm.length ? recTxt(qr) + ' (' + pct(qr.w, qr.l) + ')' : '\u2014';
  }
  function renderGames(){
    var a = load(), box = document.getElementById('vs-games');
    if (!G.length) { box.innerHTML = '<p class="vs-note">No lined games posted for today.</p>'; return; }
    box.innerHTML = G.map(function(g, i){
      var cur = null; a.forEach(function(p){ if (key(p) === g.id + '|' + g.date) cur = p; });
      var tip = String(g.start || '').replace(/^\d{4}-\d{2}-\d{2}\s*/, '').replace(/\s*PST$/, ' PT');
      return '<div class="vs-game" data-i="' + i + '"><div class="lg">' + esc(g.sport) + ' &middot; <span class="tip">Tip ' + esc(tip || g.start) + '</span></div>' +
        '<div class="mu">' + esc(g.game) + '</div>' +
        '<div class="qp">Line: <b>' + esc(g.qiso_line) + '</b> &middot; QISO pick: <b>' + esc(g.qiso_pick) + '</b>' + (g.qiso_prob != null ? ' (' + g.qiso_prob.toFixed(0) + '%)' : '') + '</div>' +
        '<div class="vs-extra">' + (g.splits_html || '<span class="splits-na muted">Splits: N/A</span>') + '<div class="inj-cell">' + (g.injury_html || '') + '</div></div>' +
        '<div class="vs-btns"><button type="button" class="agree' + (cur && cur.choice === 'agree' ? ' on' : '') + '" data-c="agree">AGREE (QISO): ' + esc(g.qiso_pick) + '</button>' +
        '<button type="button" class="fade' + (cur && cur.choice === 'fade' ? ' on' : '') + '" data-c="fade">FADE (DOG/OPP): ' + esc(g.other) + '</button></div></div>';
    }).join('');
  }
  function renderLog(){
    var a = load().slice().sort(function(x, y){ return String(y.ts).localeCompare(String(x.ts)); });
    var tb = document.getElementById('vs-log');
    document.getElementById('vs-log-count').textContent = a.length + ' logged';
    if (!a.length) { tb.innerHTML = '<tr><td colspan="8" class="vs-note">No picks logged yet. Use AGREE or FADE on a game above.</td></tr>'; return; }
    tb.innerHTML = a.map(function(p){
      var g = grade(p), k = esc(key(p));
      var res = g.you ? g.you.toUpperCase() : 'PENDING';
      var btns = ['win', 'loss', 'push'].map(function(r){ return '<button type="button" data-k="' + k + '" data-r="' + r + '" class="' + (p.manual === r ? 'on' : '') + '">' + r.toUpperCase() + '</button>'; }).join('');
      return '<tr><td class="mono">' + esc(p.date) + '</td><td>' + esc(p.sport ? p.sport + ' \u00b7 ' : '') + esc(p.game) + '</td>' +
        '<td><b>' + esc(p.user_line || p.user_pick) + '</b></td><td>' + esc(p.qiso_line || p.qiso_pick) + '</td>' +
        '<td><span class="vs-pill ' + p.choice + '">' + (p.choice === 'agree' ? 'AGREE' : (p.choice === 'fade' ? 'FADE' : 'CUSTOM')) + '</span></td>' +
        '<td><span class="res-' + (g.you || 'push') + '">' + res + '</span>' + (g.src === 'auto' ? '<span class="vs-auto">auto-graded from QISO settled result</span>' : (g.src === 'manual' ? '<span class="vs-auto">manual</span>' : '')) +
        '<span class="vs-res">' + btns + '</span></td>' +
        '<td class="vs-sig-cell"></td><td><button type="button" class="vs-del" data-del="' + k + '" aria-label="Delete">\u2715</button></td></tr>';
    }).join('');
  }
  function renderAll(){ renderBoard(); renderGames(); renderLog(); }
  document.addEventListener('click', function(e){
    var t = e.target.closest ? e.target.closest('button') : null; if (!t) return;
    var card = t.closest('.vs-game');
    if (card && t.dataset.c) {
      var g = G[+card.dataset.i], a = load().filter(function(p){ return key(p) !== g.id + '|' + g.date; });
      var was = null; load().forEach(function(p){ if (key(p) === g.id + '|' + g.date) was = p; });
      if (!(was && was.choice === t.dataset.c)) {
        a.push({ ts: new Date().toISOString(), event_id: g.id, date: g.date, sport: g.sport, game: g.game, away: g.away, home: g.home,
          line: g.qiso_line, qiso_pick: g.qiso_pick, qiso_line: g.qiso_line, other: g.other,
          choice: t.dataset.c, user_pick: t.dataset.c === 'agree' ? g.qiso_pick : g.other,
          user_line: t.dataset.c === 'agree' ? g.qiso_line : g.other_line, manual: null,
          signals: (was && Array.isArray(was.signals)) ? was.signals.slice() : undefined });
      }
      save(a);
      if (window.RCR_VS_PREFILL) { try { window.RCR_VS_PREFILL(g, t.dataset.c); } catch (e) {} }
      renderAll(); return;
    }
    if (t.dataset.r && t.dataset.k) {
      var b = load(); b.forEach(function(p){ if (key(p) === t.dataset.k) p.manual = (p.manual === t.dataset.r) ? null : t.dataset.r; });
      save(b); renderAll(); return;
    }
    if (t.dataset.del) { save(load().filter(function(p){ return key(p) !== t.dataset.del; })); renderAll(); return; }
    if (t.dataset.log) {
      var pickEl = document.getElementById('vs-c-pick'), msg = document.getElementById('vs-custom-msg');
      var pick = (pickEl && pickEl.value || '').trim();
      if (!pick) { if (msg) msg.textContent = 'Type your pick first (e.g. Patriots).'; if (pickEl) pickEl.focus(); return; }
      var gameEl = document.getElementById('vs-c-game'), dateEl = document.getElementById('vs-c-date'),
          sportEl = document.getElementById('vs-c-sport'), chEl = document.getElementById('vs-c-choice'), qEl = document.getElementById('vs-c-qiso');
      var game = (gameEl && gameEl.value || '').trim() || pick;
      var dt = (dateEl && dateEl.value) || new Date().toLocaleDateString('en-CA');
      var sport = (sportEl && sportEl.value) || '';
      var choice = (chEl && chEl.value) || 'custom';
      var qiso = (qEl && qEl.value || '').trim();
      var stamp = new Date().toISOString();
      var parts = game.split(/\s+(?:@|vs\.?|v)\s+/i);
      var entry = { ts: stamp, event_id: 'custom-' + stamp + '-' + Math.random().toString(36).slice(2, 7), date: dt, sport: sport,
        game: game, away: parts.length === 2 ? parts[0].trim() : '', home: parts.length === 2 ? parts[1].trim() : '',
        qiso_pick: qiso, qiso_line: qiso, other: '', choice: choice, user_pick: pick, user_line: pick,
        manual: t.dataset.log === 'pending' ? null : t.dataset.log, custom: true, signals: [] };
      var arr = load(); arr.push(entry); save(arr);
      if (msg) msg.textContent = 'Logged: ' + pick + (game !== pick ? ' (' + game + ')' : '') + ' \u00b7 ' + dt + ' \u00b7 ' + (entry.manual ? entry.manual.toUpperCase() : 'PENDING');
      pickEl.value = ''; if (gameEl) gameEl.value = ''; if (qEl) qEl.value = '';
      renderAll(); return;
    }
    if (t.id === 'vs-csv') {
      var rows = [['Date', 'League', 'Matchup', 'Your Pick', 'QISO Pick', 'Agree/Fade', 'Result', 'Graded By', 'Logged At']];
      load().forEach(function(p){ var g = grade(p); rows.push([p.date, p.sport, p.game, p.user_line || p.user_pick, p.qiso_line || p.qiso_pick, p.choice, g.you || 'pending', g.src, p.ts]); });
      var csv = rows.map(function(r){ return r.map(function(c){ return '"' + String(c == null ? '' : c).replace(/"/g, '""') + '"'; }).join(','); }).join('\n');
      var url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
      var l = document.createElement('a'); l.href = url; l.download = 'human-vs-model-log.csv'; document.body.appendChild(l); l.click(); l.remove();
      setTimeout(function(){ URL.revokeObjectURL(url); }, 1000);
    }
  });
  window.RCR_VS_PREFILL = function(g, choice){
    var KEY2 = 'rcr_human_vs_model_v1', PEND = 'rcr_signal_pending_v1';
    var a; try { a = JSON.parse(localStorage.getItem(KEY2) || '[]'); } catch (e) { a = []; }
    var pd; try { pd = JSON.parse(localStorage.getItem(PEND) || '{}') || {}; } catch (e) { pd = {}; }
    var k = g.id + '|' + g.date, auto = Array.isArray(g.auto_signals) ? g.auto_signals : [];
    for (var i = 0; i < a.length; i++) {
      var p = a[i];
      if ((p.event_id || p.game) + '|' + p.date !== k) continue;
      var base = Array.isArray(p.signals) ? p.signals : (Array.isArray(pd[k]) ? pd[k] : []);
      var merged = base.slice();
      auto.forEach(function(s){ if (merged.indexOf(s) < 0) merged.push(s); });
      p.signals = merged;
      if (pd[k] !== undefined) { delete pd[k]; try { localStorage.setItem(PEND, JSON.stringify(pd)); } catch (e) {} }
      try { localStorage.setItem(KEY2, JSON.stringify(a)); } catch (e) {}
      return;
    }
  };
  function initDate(){ var d = document.getElementById('vs-c-date'); if (d && !d.value) { var n = new Date(); d.value = new Date(n.getTime() - n.getTimezoneOffset() * 60000).toISOString().slice(0, 10); } }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function(){ renderAll(); initDate(); }); else { renderAll(); initDate(); }
  window.addEventListener('storage', function(e){ if (e.key === KEY) renderAll(); });
})();
</script>'''


def _json(obj: Any) -> str:
    return json.dumps(obj).replace('</', '<' + chr(92) + '/')


def _extra_css() -> str:
    try:
        from qiso.sharp_splits import SPLITS_CSS
        return SPLITS_CSS
    except Exception:
        return ''


def render_versus_page() -> str:
    from qiso import tools_pages as T
    from qiso import signals as _sig
    lg = lined_games()
    q = qiso_ledger_record()
    games = lg['games']
    qrec = f"{q['w']}\u2013{q['l']}"
    qpct = f"{q['pct']:.1f}%" if q['pct'] is not None else '\u2014'
    slate = html.escape(lg['slate'] or '')
    body = f'''<h1>Human vs. Model</h1>
<p class="vs-note">Your picks vs QISO on today's real lined games. Your log is saved in this browser only. Research &amp; tracking only — no real-money wagering.</p>
<section class="vs-board" aria-label="Head-to-head scoreboard">
  <div class="vs-card human"><h2>YOU (HUMAN)</h2><div class="vs-rec" id="vs-you-rec">0–0</div><div class="vs-sub" id="vs-you-sub">0 logged picks</div>
    <div class="vs-stats"><div><b id="vs-you-pct">—</b><span>Win %</span></div><div><b id="vs-agree">—</b><span>Agreement rate</span></div><div><b id="vs-contra">—</b><span>Contrarian record</span></div></div>
    <div class="vs-h2h" aria-label="Streak and agree vs fade win rates"><div><b id="vs-you-streak">—</b><span>Current streak</span></div><div><b id="vs-agree-wr">—</b><span>Agree-with-QISO win rate</span></div><div><b id="vs-fade-wr">—</b><span>Fade-QISO win rate</span></div></div></div>
  <div class="vs-mid" aria-hidden="true">VS</div>
  <div class="vs-card model"><h2>QISO MODEL</h2><div class="vs-rec">{qrec}</div><div class="vs-sub">Verified settled ledger &middot; {q['n']:,} picks &middot; {qpct} win rate</div>
    <div class="vs-stats"><div><b>{qpct}</b><span>Win %</span></div><div><b id="vs-model-h2h">—</b><span>On your logged games</span></div><div><b>{len(games)}</b><span>Lined games today</span></div></div>
    <div class="vs-h2h"><div><b>{html.escape(q.get('streak') or '') or '—'}</b><span>Current streak</span></div><div><b>{q['n']:,}</b><span>Settled picks</span></div></div></div>
</section>
<section class="tp-panel" id="vs-slate"><h2 style="margin-top:0">Live Slate &middot; One-Tap Agree / Fade &middot; Today's Lined Games{(' &middot; ' + slate) if slate else ''}</h2>
<p class="vs-note">Click AGREE to take QISO's side or FADE to take the other side. Click again to undo.</p>
<div class="vs-games" id="vs-games"></div></section>
<section class="tp-panel" id="vs-custom"><h2 style="margin-top:0">Quick Custom Pick</h2>
<p class="vs-note">Log any pick in two taps: type your pick (e.g. Patriots, or Raiders vs Browns) and tap LOG WIN, LOG LOSS, LOG PUSH or LOG PENDING. Saved in this browser only.</p>
<div class="vs-custom">
<label>Your pick<input id="vs-c-pick" type="text" placeholder="e.g. Patriots" autocomplete="off"></label>
<label>Matchup (optional)<input id="vs-c-game" type="text" placeholder="e.g. Raiders vs Browns" autocomplete="off"></label>
<label>Date<input id="vs-c-date" type="date"></label>
<label>Sport<select id="vs-c-sport"><option value="">—</option><option>NFL</option><option>NBA</option><option>CBB</option><option>CFB</option><option>NHL</option><option>MLB</option><option>Soccer</option></select></label>
<label>Vs QISO<select id="vs-c-choice"><option value="custom">Not compared</option><option value="agree">Agreed with QISO</option><option value="fade">Faded QISO</option></select></label>
<label>QISO pick (optional)<input id="vs-c-qiso" type="text" placeholder="e.g. Patriots" autocomplete="off"></label>
<div class="vs-custom-btns"><button type="button" data-log="win">LOG WIN</button><button type="button" data-log="loss">LOG LOSS</button><button type="button" data-log="push">LOG PUSH</button><button type="button" data-log="pending">LOG PENDING</button></div>
</div>
<p class="vs-note" id="vs-custom-msg" aria-live="polite"></p></section>
<section class="tp-panel"><h2 style="margin-top:0">Head-to-Head Pick Log</h2>
<div class="vs-tools"><span class="vs-note" id="vs-log-count"></span><button type="button" id="vs-csv">EXPORT CSV</button><a class="vs-note" href="/history">QISO settled history &rarr;</a></div>
<div class="tp-table-wrap vs-log-wrap"><table class="tp-table"><thead><tr><th>Date</th><th>Matchup</th><th>Your Pick</th><th>QISO Pick</th><th>Agree/Fade</th><th>Result (Win / Loss / Push)</th><th>Signals</th><th></th></tr></thead>
<tbody id="vs-log"></tbody></table></div>
<p class="vs-note">Tap signal chips on a game card or in the log to tag why you picked it (Edge Size, Line Move, Injury Flag, Sharp Split, High Win %, CLV Value, Model Confidence, External Pick).</p>
<p class="vs-note">Results auto-grade from QISO's real settled winner picks once a game settles; use WIN / LOSS / PUSH to grade or override manually. Research &amp; tracking only.</p></section>''' + _sig.versus_perf_html()
    from qiso.recap_card import RECAP_CSS, recap_bar_html, recap_script
    body = body.replace('<section class="vs-board"', recap_bar_html('versus') + '<section class="vs-board"', 1)
    recap_data = {'qiso_record': qrec, 'qiso_pct': qpct, 'qiso_n': f"{q['n']:,}", 'sports': []}
    js = ('<script>window.RCR_VS_GAMES = ' + _json(games) + '; window.RCR_VS_SETTLED = ' + _json(settled_winners()) + ';</script>' + VERSUS_JS + _sig.versus_signals_js() + recap_script(recap_data))
    doc = T._shell('Human vs Model', '/versus', body, extra_css=VERSUS_CSS + RECAP_CSS + _extra_css(), extra_js=js)
    # compact quick link back to the hub sidebar tools
    return doc


# ------------------------------------------------------------------ /daily/report top HUD navigation (NB-30 follow-up)
REPORT_NAV_CSS = '''<style id="rcr-report-nav-css">
.rcr-report-back{max-width:1160px;margin:14px auto 0;padding:0 20px}
.rcr-back-btn{display:inline-flex;align-items:center;gap:8px;padding:8px 16px;text-decoration:none;
font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.68rem;letter-spacing:.16em;text-transform:uppercase;
color:#9fe9ff;background:rgba(6,10,16,.85);border:1px solid rgba(0,212,255,.6);border-left:3px solid #f0b849;
clip-path:polygon(8px 0,100% 0,calc(100% - 8px) 100%,0 100%);transition:all .2s ease}
.rcr-back-btn:hover{color:#fff;border-color:#7fe9ff;box-shadow:0 0 12px rgba(0,212,255,.6)}
html[data-theme="light"] .rcr-back-btn{background:#fff;color:#064e78}
/* slim 1px hairline top bar on /daily/report */
#rcr-report-nav .topbar{padding:5px 18px !important;min-height:0 !important;border-bottom:1px solid rgba(240,184,73,.55) !important;
box-shadow:none !important}
#rcr-report-nav .topbar::after{bottom:-1px !important;height:1px !important;box-shadow:none !important;opacity:.75}
#rcr-report-nav .nav-link{padding:4px 12px !important;font-size:.66rem !important}
#rcr-report-nav .brand strong{font-size:.82rem !important}
#rcr-report-nav .hud-status{font-size:.62rem !important}
.rcr-report-back{margin-top:8px}
.rcr-back-btn{padding:4px 12px !important;border-width:1px !important;border-left-width:1px !important}
</style>'''


def inject_report_nav(doc: str) -> str:
    """Add the shared RCR HUD top nav + a Back to Home button at the top of /daily/report."""
    if 'id="rcr-report-nav"' in doc or '<body' not in doc:
        return doc
    nav = [('Home', '/'), ("Today's Picks", '/daily'), ('Pros Picks', '/pros-picks'), ('Opening Lines', '/opening-lines'),
           ('QISO Simulator', '/simulator'), ('Bankroll', '/bankroll'), ('Model Lab', '/lab'), ('History', '/history'),
           ('Human vs Model', '/versus'), ('Win-Loss', '/record'), ('Full Model Report', '/daily/report')]
    links = ''.join(
        f'<a class="nav-link{" pros-glow" if href == "/pros-picks" else ""}{" active" if href == "/daily/report" else ""}" href="{href}">{html.escape(lbl)}</a>'
        for lbl, href in nav
    )
    block = ('<div id="rcr-report-nav"><nav class="topbar"><div class="brand"><strong>R · Rock City Read</strong> <span>QISO</span></div>'
             f'<div class="nav-links">{links}</div></nav>'
             '<div class="rcr-report-back"><a class="rcr-back-btn" href="/">&#8592; Back to Home</a></div></div>')
    m = re.search(r'<body[^>]*>', doc)
    # place after the extras scripts injected right after <body>, before the particle canvas / page content
    pos = m.end()
    doc = doc[:pos] + block + doc[pos:]
    if '</head>' in doc and 'id="rcr-report-nav-css"' not in doc:
        doc = doc.replace('</head>', REPORT_NAV_CSS + '</head>', 1)
    return doc
