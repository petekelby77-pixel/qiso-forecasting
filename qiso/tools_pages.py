"""QISO Tools pages: /bankroll, /lab, /history, plus homepage streak counter and Top Pick edge meters.

Every number is computed from QISO's real settled-pick records:
  * logs/clv_historical_estimate.json  -> settled ledger picks (result, start time, model prob, Kalshi quotes)
  * data/clv_summary.json (qiso.clv_badges.load_history) -> the 1,586 verified CLV records shown on the CLV Tracker
Nothing is invented. Research / tracking only; not betting advice.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
HIST_PATH = ROOT / 'logs/clv_historical_estimate.json'
PICKS_DIR = ROOT / 'reports/daily/picks'


def _load_hist() -> Dict[str, Any]:
    try:
        return json.loads(HIST_PATH.read_text(encoding='utf-8')).get('picks') or {}
    except Exception:
        return {}


def _sport(s: Any) -> str:
    s = str(s or '').upper()
    return {'NCAAB': 'CBB', 'NCAAF': 'CFB', 'EPL': 'SOCCER'}.get(s, s)


def ledger_picks() -> List[Dict[str, Any]]:
    """Settled prospective-ledger winner picks, chronological by scheduled start."""
    out = []
    for r in _load_hist().get('ledger', []) or []:
        res = str(r.get('result') or '').lower()
        if res not in ('win', 'loss'):
            continue
        ba = r.get('kalshi_pick_time_bid_ask') or None
        price = None
        try:
            if ba and ba[1] is not None and 0 < float(ba[1]) < 1:
                price = float(ba[1])  # Kalshi ask at pick time = cost per $1 contract
        except Exception:
            price = None
        out.append({
            'id': str(r.get('espn_event_id')), 'sport': _sport(r.get('sport')),
            'date': r.get('game_date'), 'start': r.get('start_utc') or r.get('game_date') or '',
            'game': r.get('game'), 'pick': r.get('pick'), 'result': res,
            'p': r.get('model_prob_picked'), 'price': price,
            'clv': r.get('clv_prob_points') if r.get('status') == 'matched' else None,
        })
    if not out:
        # Fallback for deployments without logs/clv_historical_estimate.json (gitignored):
        # the committed verified CLV summary's ledger records (pick-time Kalshi price not stored there).
        for c in clv_records():
            if c.get('src') != 'ledger':
                continue
            res = str(c.get('result') or '').lower()
            if res not in ('win', 'loss'):
                continue
            out.append({
                'id': str(c.get('id')), 'sport': _sport(c.get('sport')), 'date': c.get('date'),
                'start': c.get('date') or '', 'game': c.get('game'), 'pick': c.get('pick'), 'result': res,
                'p': None, 'price': None, 'clv': c.get('clv'),
            })
    out.sort(key=lambda x: (str(x['start']), x['id']))
    return out


def clv_records() -> List[Dict[str, Any]]:
    try:
        from qiso.clv_badges import load_history
        return list(load_history())
    except Exception:
        return []


def lab_records() -> List[Dict[str, Any]]:
    """One row per settled pick for the Model Lab / History pages."""
    P = _load_hist()
    L = {str(r.get('espn_event_id')): r for r in P.get('ledger', []) or []}
    D = {(str(r.get('espn_event_id')), str(r.get('pick_type'))): r for r in P.get('daily_and_notion', []) or []}
    rows = []
    for c in clv_records():
        res = str(c.get('result') or '').lower()
        if res not in ('win', 'loss', 'push'):
            continue
        eid = str(c.get('id'))
        src = c.get('src')
        meta = L.get(eid) if src == 'ledger' else D.get((eid, str(c.get('type'))))
        meta = meta or {}
        price = None
        price_src = None
        if src == 'ledger':
            ba = meta.get('kalshi_pick_time_bid_ask')
            try:
                if ba and ba[1] is not None and 0 < float(ba[1]) < 1:
                    price, price_src = float(ba[1]), 'kalshi'
            except Exception:
                pass
        elif c.get('market') == 'moneyline' and meta.get('pick_ml') is not None:
            try:
                ml = float(meta['pick_ml'])
                price = (-ml / (-ml + 100)) if ml < 0 else (100 / (ml + 100))
                price_src = 'dk_ml'
            except Exception:
                pass
        clv = float(c['clv']) if c.get('clv') is not None else None
        rows.append({
            'key': f"{src}:{eid}:{c.get('type')}:{c.get('market')}",
            'src': src, 'date': c.get('date'), 'sport': _sport(c.get('sport')),
            'game': c.get('game'), 'pick': c.get('pick'), 'type': c.get('type'), 'market': c.get('market'),
            'result': res, 'clv': None if clv is None else round(clv, 2), 'unit': c.get('unit'),
            'conf': meta.get('confidence_label') or '',
            'p': meta.get('model_prob_picked'),
            'price': None if price is None else round(price, 4), 'price_src': price_src,
            'pick_line': c.get('pick_line'), 'close_line': c.get('close_line'), 'close_src': c.get('close_src'),
            'start': meta.get('start_utc') or '',
        })
    rows.sort(key=lambda x: (str(x['date']), str(x['start'])), reverse=True)
    return rows


def streak_stats() -> Dict[str, Any]:
    """Synced with /record (committed data/clv_summary.json settled picks)."""
    from qiso.record import settled_records
    L = [r for r in settled_records() if r.get('result') in ('win', 'loss')]
    if not L:
        return {}
    last = L[-1]['result']
    n = 0
    for r in reversed(L):
        if r['result'] == last:
            n += 1
        else:
            break
    ten = L[-10:]
    w = sum(1 for r in ten if r['result'] == 'win')
    tw = sum(1 for r in L if r['result'] == 'win')
    return {'kind': 'W' if last == 'win' else 'L', 'n': n, 'last10_w': w, 'last10_l': len(ten) - w,
            'total': len(L), 'wins': tw, 'losses': len(L) - tw, 'last_start': L[-1].get('date') or '',
            'seq': ''.join('W' if r['result'] == 'win' else 'L' for r in ten)}


def streak_html() -> str:
    s = streak_stats()
    if not s:
        return ''
    cls = 'win' if s['kind'] == 'W' else 'loss'
    dots = ''.join(f'<i class="{"w" if ch == "W" else "l"}" title="{ch}"></i>' for ch in s['seq'])
    pct = 100.0 * s['wins'] / s['total']
    return (f'<section class="streak-card {cls}" id="streak-counter" aria-label="Current streak">'
            f'<div class="streak-label">Current Streak &middot; Synced with Live Win-Loss Tracker</div>'
            f'<div class="streak-main"><span class="streak-num">{s["kind"]}{s["n"]}</span>'
            f'<span class="streak-kind">{"WIN" if cls == "win" else "LOSS"} RUN</span></div>'
            f'<div class="streak-side"><div class="streak-l10">Last 10 <b>{s["last10_w"]}–{s["last10_l"]}</b></div>'
            f'<div class="streak-dots" aria-label="Last 10 results, oldest to newest">{dots}</div>'
            f'<div class="streak-meta">Settled Record: {s["wins"]:,}–{s["losses"]:,} ({pct:.1f}%) across {s["total"]:,} settled picks &middot; <a href="/record" style="color:#9fe9ff">View /record &rarr;</a></div></div>'
            f'</section>')


def inject_streak(doc: str) -> str:
    if 'id="streak-counter"' in doc or 'id="first-screen"' not in doc:
        return doc
    h = streak_html()
    if not h:
        return doc
    if '</head>' in doc:
        doc = doc.replace('</head>', STREAK_CSS + '</head>', 1)
    return doc.replace('<section class="first-screen"', h + '\n<section class="first-screen"', 1)


# ------------------------------------------------------------------ edge battery meters on /daily top cards
def _latest_picks():
    try:
        import pandas as pd
        files = sorted(PICKS_DIR.glob('picks-v2-*.csv'))
        return pd.read_csv(files[-1]) if files else None
    except Exception:
        return None


def _edge_for(df, matchup: str, pick: str) -> Optional[Dict[str, Any]]:
    if df is None or ' @ ' not in matchup:
        return None
    away, home = [x.strip() for x in matchup.split(' @ ', 1)]
    m = df[(df['away'].astype(str).str.strip() == away) & (df['home'].astype(str).str.strip() == home)]
    if m.empty:
        return None
    r = m.iloc[0]
    try:
        p_home_mkt = float(r['p_mkt_home'])
    except Exception:
        return None
    pick_home = pick.strip() == home
    try:
        p_pick = float(r['pick_prob'])
    except Exception:
        return None
    try:
        if pick.strip() == str(r.get('v2_pick', '')).strip():
            vp = float(r.get('v2_pick_prob'))
            if vp == vp:
                p_pick = vp
    except (TypeError, ValueError):
        pass
    mkt_pick = p_home_mkt if pick_home else 1.0 - p_home_mkt
    return {'edge_pts': round((p_pick - mkt_pick) * 100, 1), 'model': round(p_pick * 100, 1), 'market': round(mkt_pick * 100, 1)}


_CARD_RE = re.compile(r'<div class="top-card">(.*?)(?=<div class="top-card">|</div>\s*</div>\s*<h2|$)', re.S)


def battery_html(info: Optional[Dict[str, Any]], clv_status: str) -> str:
    if not info:
        return ''
    e = info['edge_pts']
    if e > 0:
        cells = max(0, min(10, int(round(e))))  # 1 green cell per 1.0 pt of positive edge, capped at 10
    elif e < 0:
        import math
        cells = max(1, min(10, int(math.ceil(abs(e) - 1e-9))))  # NB-30: negative edges light glowing red cells (-0.5 -> 1, -2.0 -> 2, -15.1 -> 10)
    else:
        cells = 0  # 1 cell per 1.0 pt of model-vs-market edge, capped at 10
    tone = 'pos' if e > 0 else ('neg' if e < 0 else 'flat')
    seg = ''.join(f'<i class="{"on" if i < cells else ""}"></i>' for i in range(10))
    pending = 'Pending close' if clv_status == 'pending' else 'CLV tracked'
    return (f'<div class="edge-batt {tone}" title="Real QISO model win probability vs market implied probability for the pick">'
            f'<div class="edge-batt-head"><span>Edge / Line Charge</span><b>{e:+.1f} pts</b></div>'
            f'<div class="edge-batt-cells" aria-label="{cells} of 10 cells">{seg}</div>'
            f'<div class="edge-batt-foot">Model {info["model"]:.1f}% vs market {info["market"]:.1f}% &middot; {pending}</div></div>')


def inject_edge_meters(doc: str) -> str:
    if 'class="edge-batt' in doc or '<div class="top-card">' not in doc:
        return doc
    df = _latest_picks()
    if '</head>' in doc:
        doc = doc.replace('</head>', EDGE_CSS + '</head>', 1)

    def fix(card: str) -> str:
        mm = re.search(r'<div class="matchup">(.*?)</div>', card)
        pm = re.search(r'Pick:\s*<strong>(.*?)</strong>', card)
        if not mm or not pm:
            return card
        info = _edge_for(df, html.unescape(mm.group(1)), html.unescape(pm.group(1)))
        cs = re.search(r'data-clv-status="([^"]*)"', card)
        b = battery_html(info, cs.group(1) if cs else 'pending')
        if not b:
            return card
        anchor = '<div class="clv-card-badge">'
        if anchor in card:
            return card.replace(anchor, b + anchor, 1)
        return card + b

    start = doc.find('<div class="top-grid">')
    end = doc.find('<h2>Upcoming Games</h2>', start)
    if start < 0 or end < 0:
        return doc
    seg = doc[start:end]
    parts = seg.split('<div class="top-card">')
    seg = parts[0] + ''.join('<div class="top-card">' + fix(p) for p in parts[1:])
    return doc[:start] + seg + doc[end:]


# ------------------------------------------------------------------ shared page shell
def _shell(title: str, active: str, body: str, extra_css: str = '', extra_js: str = '') -> str:
    from qiso.branding import logo_html, theme_css, apply_hud
    nav = [('Home', '/'), ("Today's Picks", '/daily'), ('Pros Picks', '/pros-picks'), ('Opening Lines', '/opening-lines'),
           ('QISO Simulator', '/simulator'), ('Bankroll', '/bankroll'), ('Model Lab', '/lab'), ('History', '/history'),
           ('Human vs Model', '/versus'), ('Win-Loss', '/record'), ('Crypto', '/crypto'), ('Full Model Report', '/daily/report')]
    links = ''.join(
        f'<a class="nav-link{" pros-glow" if href == "/pros-picks" else ""}{" active" if href == active else ""}" href="{href}">{html.escape(lbl)}</a>'
        for lbl, href in nav
    )
    doc = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} | Rock City Read</title>
<style>
:root{{--bg:#0b1220;--panel:#111c30;--border:#263854;--text:#f8fafc;--muted:#cbd5e1;--gold:#e2c37e}}
*{{box-sizing:border-box}}
body{{background:var(--bg);color:var(--text);font:17px/1.5 system-ui,-apple-system,sans-serif;margin:0}}
.topbar{{display:flex;justify-content:space-between;align-items:center;padding:16px 24px;background:#080e1a;border-bottom:1px solid var(--border);flex-wrap:wrap;gap:12px}}
.nav-links{{display:flex;gap:10px;flex-wrap:wrap}}
.nav-link{{color:var(--muted);text-decoration:none;padding:8px 14px;border-radius:10px;font-weight:600}}
main{{max-width:1160px;margin:24px auto;padding:0 20px 60px}}
{theme_css()}
</style>
{TOOLS_PAGE_CSS}{extra_css}
</head><body>
<nav class="topbar"><div class="brand"><strong>R · Rock City Read</strong> <span>QISO</span></div><div class="nav-links">{links}</div></nav>
<main>
{logo_html()}
{body}
</main>
{extra_js}
</body></html>'''
    try:
        doc = apply_hud(doc)
    except Exception:
        pass
    return doc


def _json(obj: Any) -> str:
    return json.dumps(obj).replace('</', '<' + chr(92) + '/')


# ------------------------------------------------------------------ CSS
STREAK_CSS = '''<style id="qiso-streak-css">
.streak-card{display:flex;align-items:center;gap:26px;flex-wrap:wrap;margin:0 0 18px;padding:16px 22px;position:relative;
background:linear-gradient(90deg,rgba(0,255,136,.06),rgba(8,12,18,.92) 45%),repeating-linear-gradient(27deg,rgba(255,255,255,.06) 0 1px,transparent 1px 3px);
border:1px solid rgba(0,255,136,.7);clip-path:polygon(14px 0,100% 0,100% calc(100% - 14px),calc(100% - 14px) 100%,0 100%,0 14px);
box-shadow:0 0 16px rgba(0,255,136,.35),inset 0 0 24px rgba(0,255,136,.06)}
.streak-card.loss{border-color:rgba(255,51,85,.75);box-shadow:0 0 16px rgba(255,51,85,.35),inset 0 0 24px rgba(255,51,85,.06);background:linear-gradient(90deg,rgba(255,51,85,.07),rgba(8,12,18,.92) 45%)}
.streak-label{flex-basis:100%;font-family:'Orbitron',system-ui,sans-serif;font-size:.66rem;letter-spacing:.24em;text-transform:uppercase;color:#9fe9ff}
.streak-main{display:flex;align-items:baseline;gap:14px}
.streak-num{font-family:'Orbitron',system-ui,sans-serif;font-weight:800;font-size:3.4rem;line-height:1;color:#7dffa8;
text-shadow:0 0 6px rgba(0,255,136,.95),0 0 22px rgba(0,255,136,.7),0 0 44px rgba(0,255,136,.4);animation:streak-pulse 2.6s ease-in-out infinite}
.loss .streak-num{color:#ff8a9c;text-shadow:0 0 6px rgba(255,51,85,.95),0 0 22px rgba(255,51,85,.7),0 0 44px rgba(255,51,85,.4)}
@keyframes streak-pulse{0%,100%{filter:brightness(1)}50%{filter:brightness(1.25)}}
.streak-kind{font-family:'Orbitron',system-ui,sans-serif;font-weight:700;letter-spacing:.18em;color:#d9ffe9}
.loss .streak-kind{color:#ffd6dc}
.streak-side{display:flex;flex-direction:column;gap:6px}
.streak-l10{font-family:'Rajdhani',system-ui,sans-serif;font-size:1.15rem;color:#e2e8f0}.streak-l10 b{font-family:'JetBrains Mono',monospace;color:#ffe08a;text-shadow:0 0 8px rgba(255,184,0,.6)}
.streak-dots{display:flex;gap:5px}.streak-dots i{width:14px;height:8px;display:inline-block;clip-path:polygon(2px 0,100% 0,calc(100% - 2px) 100%,0 100%)}
.streak-dots i.w{background:#00ff88;box-shadow:0 0 8px rgba(0,255,136,.9)}.streak-dots i.l{background:#ff3355;box-shadow:0 0 8px rgba(255,51,85,.9)}
.streak-meta{color:#a9c7d6;font-size:.86rem}
@media (prefers-reduced-motion: reduce){.streak-num{animation:none}}
</style>'''

EDGE_CSS = '''<style id="qiso-edge-css">
.edge-batt{margin:10px 0 8px;padding:8px 10px;background:rgba(4,8,14,.65);border:1px solid rgba(0,212,255,.35);
clip-path:polygon(8px 0,100% 0,100% calc(100% - 8px),calc(100% - 8px) 100%,0 100%,0 8px)}
.edge-batt-head{display:flex;justify-content:space-between;align-items:baseline;font-family:'Orbitron',system-ui,sans-serif;font-size:.62rem;letter-spacing:.16em;text-transform:uppercase;color:#9fe9ff}
.edge-batt-head b{font-family:'JetBrains Mono',monospace;font-size:.9rem;letter-spacing:0}
.edge-batt.pos .edge-batt-head b{color:#7dffa8;text-shadow:0 0 8px rgba(0,255,136,.8)}
.edge-batt.neg .edge-batt-head b{color:#ff8a9c;text-shadow:0 0 8px rgba(255,51,85,.7)}
.edge-batt-cells{display:grid;grid-template-columns:repeat(10,1fr);gap:3px;margin:6px 0 5px;padding:3px;border:1px solid rgba(125,232,255,.45)}
.edge-batt-cells i{height:14px;background:rgba(30,41,59,.8);border:1px solid rgba(100,116,139,.35)}
.edge-batt.pos .edge-batt-cells i.on{background:linear-gradient(180deg,#b9ffe0,#00ff88 55%,#00b8d9);box-shadow:0 0 8px rgba(0,255,136,.9),inset 0 0 4px rgba(255,255,255,.5);border-color:#9dffcf}
.edge-batt.neg .edge-batt-cells i.on{background:linear-gradient(180deg,#ffd0d8,#ff3355 60%,#b81e36);box-shadow:0 0 8px rgba(255,51,85,.8);border-color:#ffb0bc}
.edge-batt-foot{font-size:.74rem;color:#a9c7d6;font-family:'JetBrains Mono',monospace}
</style>'''

TOOLS_PAGE_CSS = '''<style id="qiso-tools-pages-css">
.tp-panel{padding:18px 20px;margin:0 0 18px;position:relative;background:rgba(8,12,18,.90);border:1px solid rgba(255,196,92,.75);
clip-path:polygon(14px 0,100% 0,100% calc(100% - 14px),calc(100% - 14px) 100%,0 100%,0 14px);box-shadow:0 0 0 1px rgba(0,212,255,.18),0 0 14px rgba(240,184,73,.18)}
.tp-kpis{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin:0 0 18px}
.tp-kpi{padding:12px 14px;background:linear-gradient(180deg,rgba(56,189,248,.07),rgba(10,14,20,.92));border:1px solid rgba(56,189,248,.4);
clip-path:polygon(10px 0,100% 0,100% calc(100% - 10px),calc(100% - 10px) 100%,0 100%,0 10px)}
.tp-kpi .n{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:1.45rem;font-weight:700;color:#f1f5f9}
.tp-kpi .l{font-size:.74rem;text-transform:uppercase;letter-spacing:.08em;color:#cbd5e1}
.tp-kpi.gold .n{color:#ffe08a;text-shadow:0 0 10px rgba(240,184,73,.55)}.tp-kpi.green .n{color:#7dffa8;text-shadow:0 0 10px rgba(0,255,136,.5)}
.tp-kpi.red .n{color:#ff8a9c;text-shadow:0 0 10px rgba(255,51,85,.5)}
.tp-controls{display:flex;flex-wrap:wrap;gap:16px;align-items:end}
.tp-controls label,.lab-ctl label{display:flex;flex-direction:column;gap:5px;font-family:'Orbitron',system-ui,sans-serif;font-size:.62rem;letter-spacing:.18em;text-transform:uppercase;color:#9fe9ff}
.tp-controls input,.tp-controls select,.tp-panel input[type=search],.tp-panel select{padding:8px 10px;background:rgba(6,10,16,.95);color:#f1f5f9;border:1px solid rgba(0,212,255,.7);font-family:'Rajdhani',system-ui,sans-serif;font-size:1rem}
.tp-chart{width:100%;height:auto;display:block;background:rgba(4,8,14,.6);border:1px solid rgba(0,212,255,.25)}
.tp-note{color:#a9c7d6;font-size:.88rem}
.tp-table-wrap{overflow-x:auto;max-height:720px;overflow-y:auto}
.tp-table{width:100%;border-collapse:collapse;font-size:.92rem}
.tp-table th{position:sticky;top:0;background:#0a0f16;color:#ffe08a;text-align:left;padding:8px;font-family:'Orbitron',system-ui,sans-serif;font-size:.66rem;letter-spacing:.12em;white-space:nowrap;border-bottom:1px solid rgba(240,184,73,.5)}
.tp-table td{padding:7px 8px;border-bottom:1px solid rgba(0,212,255,.14);vertical-align:middle}
.tp-table td.mono{font-family:'JetBrains Mono',monospace;white-space:nowrap}
.res-win{color:#7dffa8;font-weight:700}.res-loss{color:#ff8a9c;font-weight:700}.res-push{color:#cbd5e1}
.clv-b{display:inline-block;padding:2px 9px;font-weight:700;font-size:.8rem;white-space:nowrap;border:1px solid}
.clv-b.pos{color:#7dffa8;border-color:#00ff88;box-shadow:0 0 8px rgba(0,255,136,.45)}.clv-b.neg{color:#ff8a9c;border-color:#ff3355;box-shadow:0 0 8px rgba(255,51,85,.4)}
.clv-b.even{color:#d6f7ff;border-color:#00d4ff}.clv-b.none{color:#94a3b8;border-color:#475569}
.jn{width:100%;min-width:150px;padding:5px 8px;background:rgba(6,10,16,.9);color:#f1f5f9;border:1px solid rgba(240,184,73,.45)}
.lab-grid{display:grid;grid-template-columns:minmax(260px,340px) 1fr;gap:18px;align-items:start}
.lab-ctl{display:grid;gap:16px}
.lab-ctl input[type=range]{width:100%;accent-color:#00d4ff}
.lab-ctl .chips{display:flex;flex-wrap:wrap;gap:6px}
.lab-ctl .chips button{cursor:pointer;padding:5px 10px;background:rgba(8,12,18,.9);color:#ffe08a;border:1px solid rgba(255,184,0,.7);font-family:'Orbitron',system-ui,sans-serif;font-size:.66rem;letter-spacing:.1em}
.lab-ctl .chips button.on{background:linear-gradient(180deg,#fff1c2,#ffb800);color:#0a0c10}
.line-cmp{font-family:'JetBrains Mono',monospace;white-space:nowrap}
@media (max-width:900px){.tp-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.lab-grid{grid-template-columns:1fr}}
</style>'''


# ------------------------------------------------------------------ /bankroll
BANKROLL_JS = r'''<script id="qiso-bankroll-js">
(function(){
  var L = window.QISO_LEDGER || [];
  var startEl = document.getElementById('bk-start'), unitEl = document.getElementById('bk-unit'), modeEl = document.getElementById('bk-mode');
  function money(x){ var s = x < 0 ? '-' : ''; return s + '$' + Math.abs(x).toLocaleString(undefined,{minimumFractionDigits:2, maximumFractionDigits:2}); }
  function run(){
    var start = Math.max(0, parseFloat(startEl.value) || 0), unit = Math.max(0, parseFloat(unitEl.value) || 0), mode = modeEl.value;
    var eq = 0, curve = [0], w = 0, l = 0, priced = 0, unpriced = 0, peak = 0, mdd = 0;
    L.forEach(function(r){
      var win = r.result === 'win', u;
      if (mode === 'priced') {
        if (r.price === null || r.price === undefined) { unpriced++; return; }
        priced++;
        u = win ? (1 - r.price) / r.price : -1;
      } else {
        u = win ? 1 : -1;
      }
      if (win) w++; else l++;
      eq += u; curve.push(eq);
      if (eq > peak) peak = eq;
      if (peak - eq > mdd) mdd = peak - eq;
    });
    var n = w + l;
    document.getElementById('bk-rec').textContent = w + '–' + l;
    document.getElementById('bk-wr').textContent = n ? (100 * w / n).toFixed(1) + '%' : '—';
    document.getElementById('bk-units').textContent = (eq > 0 ? '+' : '') + eq.toFixed(2) + 'u';
    document.getElementById('bk-units').parentElement.className = 'tp-kpi ' + (eq >= 0 ? 'green' : 'red');
    document.getElementById('bk-end').textContent = money(start + eq * unit);
    document.getElementById('bk-dd').textContent = mdd.toFixed(2) + 'u';
    var note = mode === 'priced'
      ? priced + ' settled ledger picks had a recorded Kalshi ask at pick time and are priced at that real quote (win pays (1 − ask) / ask units, loss −1u). ' + unpriced + ' picks had no recorded pick-time price and are left out of this curve.'
      : n + ' settled ledger picks, flat result units: +1u per win, −1u per loss. This tracks results only and ignores the price paid.';
    document.getElementById('bk-note').textContent = note + ' Research / tracking only; not betting advice.';
    draw(curve, start, unit);
  }
  function draw(curve, start, unit){
    var svg = document.getElementById('bk-chart'), W = 1100, H = 380, pl = 70, pr = 20, pt = 18, pb = 40;
    var vals = curve.map(function(u){ return start + u * unit; });
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
    if (hi - lo < 1) { hi += 1; lo -= 1; }
    var pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
    var x = function(i){ return pl + i / (curve.length - 1 || 1) * (W - pl - pr); };
    var y = function(v){ return pt + (hi - v) / (hi - lo) * (H - pt - pb); };
    var d = vals.map(function(v, i){ return (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(v).toFixed(1); }).join(' ');
    var s = '<defs><linearGradient id="bkFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#00ff88" stop-opacity=".35"/><stop offset="1" stop-color="#00d4ff" stop-opacity="0"/></linearGradient>' +
      '<linearGradient id="bkLine" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#00d4ff"/><stop offset=".5" stop-color="#7dffa8"/><stop offset="1" stop-color="#ffe08a"/></linearGradient></defs>';
    for (var t = 0; t <= 5; t++) {
      var v = lo + (hi - lo) * t / 5, yy = y(v);
      s += '<line x1="' + pl + '" x2="' + (W - pr) + '" y1="' + yy.toFixed(1) + '" y2="' + yy.toFixed(1) + '" stroke="rgba(0,212,255,.14)"/>' +
        '<text x="' + (pl - 8) + '" y="' + (yy + 4).toFixed(1) + '" fill="#9fb3c8" font-size="12" text-anchor="end" font-family="JetBrains Mono, monospace">$' + Math.round(v).toLocaleString() + '</text>';
    }
    if (start >= lo && start <= hi) s += '<line x1="' + pl + '" x2="' + (W - pr) + '" y1="' + y(start).toFixed(1) + '" y2="' + y(start).toFixed(1) + '" stroke="#ffb800" stroke-dasharray="6 5" opacity=".8"/>' +
      '<text x="' + (W - pr - 4) + '" y="' + (y(start) - 6).toFixed(1) + '" fill="#ffe08a" font-size="12" text-anchor="end">starting bankroll</text>';
    s += '<path d="' + d + ' L' + x(vals.length - 1).toFixed(1) + ' ' + (H - pb) + ' L' + x(0).toFixed(1) + ' ' + (H - pb) + ' Z" fill="url(#bkFill)"/>';
    s += '<path d="' + d + '" fill="none" stroke="url(#bkLine)" stroke-width="2.6" style="filter:drop-shadow(0 0 6px rgba(0,255,180,.7))"/>';
    var dates = L.map(function(r){ return (r.start || r.date || '').slice(0, 10); });
    if (dates.length) {
      s += '<text x="' + pl + '" y="' + (H - 12) + '" fill="#9fb3c8" font-size="12">' + dates[0] + '</text>';
      s += '<text x="' + (W - pr) + '" y="' + (H - 12) + '" fill="#9fb3c8" font-size="12" text-anchor="end">' + dates[dates.length - 1] + '</text>';
    }
    s += '<text x="' + (W / 2) + '" y="' + (H - 12) + '" fill="#9fb3c8" font-size="12" text-anchor="middle">settled ledger picks in chronological order (' + (curve.length - 1) + ')</text>';
    svg.innerHTML = s;
  }
  [startEl, unitEl, modeEl].forEach(function(el){ el.addEventListener('input', run); el.addEventListener('change', run); });
  run();
})();
</script>'''


def render_bankroll_page() -> str:
    L = ledger_picks()
    try:
        from qiso.clv_badges import get_dashboard_clv_summary
        o = get_dashboard_clv_summary().get('overall', {})
    except Exception:
        o = {}
    w = sum(1 for r in L if r['result'] == 'win')
    body = f'''<h1>Bankroll &middot; Equity Curve</h1>
<p class="muted">Real historical curve from QISO's {len(L)} settled prospective-ledger picks{(' (' + str(min(str(r['date']) for r in L)) + ' – ' + str(max(str(r['date']) for r in L)) + ')') if L else ''}. Research / tracking only; not betting advice.</p>
<section class="tp-panel"><div class="tp-controls">
<label>Starting bankroll ($)<input id="bk-start" type="number" min="0" step="50" value="1000"></label>
<label>Unit size ($)<input id="bk-unit" type="number" min="0" step="1" value="10"></label>
<label>Sizing mode<select id="bk-mode"><option value="flat">Flat result units (+1u win / −1u loss)</option><option value="priced">Flat 1u stake at recorded Kalshi pick-time price</option></select></label>
</div></section>
<div class="tp-kpis">
<div class="tp-kpi"><div class="n" id="bk-rec">—</div><div class="l">Ledger record (W–L)</div></div>
<div class="tp-kpi"><div class="n" id="bk-wr">—</div><div class="l">Win rate</div></div>
<div class="tp-kpi green"><div class="n" id="bk-units">—</div><div class="l">Net units</div></div>
<div class="tp-kpi gold"><div class="n" id="bk-end">—</div><div class="l">Ending bankroll</div></div>
<div class="tp-kpi"><div class="n" id="bk-dd">—</div><div class="l">Max drawdown</div></div>
</div>
<section class="tp-panel"><svg class="tp-chart" id="bk-chart" viewBox="0 0 1100 380" role="img" aria-label="Cumulative bankroll curve"></svg>
<p class="tp-note" id="bk-note"></p></section>
<section class="tp-panel"><h2>Verified CLV performance</h2>
<div class="tp-kpis">
<div class="tp-kpi gold"><div class="n">{o.get('beat_rate_pct', '—')}%</div><div class="l">Beat the close (share of settled picks)</div></div>
<div class="tp-kpi green"><div class="n">{o.get('beat', '—')}</div><div class="l">Beat close</div></div>
<div class="tp-kpi"><div class="n">{o.get('matched_close', '—')}</div><div class="l">Matched close</div></div>
<div class="tp-kpi red"><div class="n">{o.get('missed', '—')}</div><div class="l">Missed close</div></div>
<div class="tp-kpi"><div class="n">{o.get('n', '—'):,}</div><div class="l">Settled picks with verified close</div></div>
</div>
<p class="tp-note">Same verified CLV records as the homepage CLV Tracker. Ledger record overall: {w}–{len(L) - w}.</p></section>'''
    js = '<script>window.QISO_LEDGER = ' + _json(L) + ';</script>' + BANKROLL_JS
    return _shell('Bankroll', '/bankroll', body, extra_js=js)


# ------------------------------------------------------------------ shared client helpers for lab/history
COMMON_JS = r'''
function qLine(v, unit){ if (v === null || v === undefined) return '—'; var f = Number(v); if (unit === 'prob_pts') return (f * 100).toFixed(1) + '%'; return (f > 0 ? '+' : '') + f; }
function qDelta(r){ if (r.clv === null || r.clv === undefined) return '<span class="clv-b none">Pending close</span>';
  var v = Number(r.clv), cls = v > 0 ? 'pos' : (v < 0 ? 'neg' : 'even');
  var txt = (v > 0 ? '+' : (v < 0 ? '−' : '')) + Math.abs(v).toFixed(1) + (r.unit === 'prob_pts' ? ' prob pts' : ' pts');
  return '<span class="clv-b ' + cls + '">' + (v > 0 ? 'Beat close ' : (v < 0 ? 'Missed close ' : 'Matched close ')) + txt + '</span>'; }
function qEsc(s){ return String(s === null || s === undefined ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
'''

LAB_JS = r'''<script id="qiso-lab-js">
(function(){
  var R = window.QISO_RECORDS || [];
  var leagues = {}, conf = document.getElementById('lab-conf'), market = document.getElementById('lab-market'),
      sizing = document.getElementById('lab-sizing'), frac = document.getElementById('lab-kelly'), src = document.getElementById('lab-src');
  var active = {};
  document.querySelectorAll('#lab-leagues button').forEach(function(b){ active[b.dataset.lg] = true; b.classList.add('on');
    b.addEventListener('click', function(){ active[b.dataset.lg] = !active[b.dataset.lg]; b.classList.toggle('on'); run(); }); });
  function kellyFrac(p, price){ var b = (1 - price) / price; var f = (b * p - (1 - p)) / b; return f > 0 ? f : 0; }
  function run(){
    var thr = parseFloat(conf.value) / 100, mk = market.value, sz = sizing.value, kf = parseFloat(frac.value), sc = src.value;
    document.getElementById('lab-conf-val').textContent = conf.value + '%';
    document.getElementById('lab-kelly-val').textContent = kf + '×';
    document.getElementById('lab-kelly-wrap').style.display = sz === 'kelly' ? '' : 'none';
    var rows = R.filter(function(r){
      if (!active[r.sport]) return false;
      if (mk !== 'all' && r.market !== mk) return false;
      if (sc !== 'all' && r.src !== sc) return false;
      if (thr > 0) { if (r.p === null || r.p === undefined || r.p < thr) return false; }
      return true;
    });
    var w = 0, l = 0, pu = 0, units = 0, staked = 0, pricedN = 0, unpriced = 0, beat = 0, clvN = 0;
    rows.forEach(function(r){
      if (r.result === 'win') w++; else if (r.result === 'loss') l++; else pu++;
      if (r.clv !== null && r.clv !== undefined) { clvN++; if (Math.round(r.clv * 10) / 10 > 0) beat++; }
      var hasPrice = r.price !== null && r.price !== undefined;
      if (sz === 'flat_result') { units += r.result === 'win' ? 1 : (r.result === 'loss' ? -1 : 0); staked += r.result === 'push' ? 0 : 1; return; }
      if (!hasPrice) { unpriced++; return; }
      pricedN++;
      var stake = 1;
      if (sz === 'kelly') { if (r.p === null || r.p === undefined) { pricedN--; unpriced++; return; } stake = kf * kellyFrac(r.p, r.price); }
      staked += stake;
      if (r.result === 'win') units += stake * (1 - r.price) / r.price; else if (r.result === 'loss') units -= stake;
    });
    var n = w + l;
    document.getElementById('lab-n').textContent = rows.length.toLocaleString();
    document.getElementById('lab-rec').textContent = w + '–' + l + (pu ? '–' + pu : '');
    document.getElementById('lab-wr').textContent = n ? (100 * w / n).toFixed(1) + '%' : '—';
    document.getElementById('lab-units').textContent = (units > 0 ? '+' : '') + units.toFixed(2) + 'u';
    document.getElementById('lab-units').parentElement.className = 'tp-kpi ' + (units >= 0 ? 'green' : 'red');
    document.getElementById('lab-roi').textContent = staked > 0 ? (100 * units / staked).toFixed(1) + '%' : '—';
    document.getElementById('lab-clv').textContent = clvN ? (100 * beat / clvN).toFixed(1) + '%' : '—';
    var note = rows.length + ' settled records match these filters. ';
    if (thr > 0) note += 'Confidence threshold uses the recorded QISO model probability for the pick; records without a stored model probability (daily/Notion picks) are excluded when the threshold is above 0%. ';
    if (sz === 'flat_result') note += 'Units: +1u per win, −1u per loss (result units, price ignored). ';
    else note += pricedN + ' priced at their recorded pick-time price (Kalshi ask, or recorded DraftKings moneyline); ' + unpriced + ' without a recorded price or model probability are left out of units/ROI. ';
    if (sz === 'kelly') note += 'Kelly stake = fraction × full Kelly from the QISO model probability and recorded price, in units of 1 = one full bankroll. ';
    document.getElementById('lab-note').textContent = note + 'Research / tracking only.';
    var tb = document.getElementById('lab-rows');
    tb.innerHTML = rows.slice(0, 60).map(function(r){ return '<tr><td class="mono">' + qEsc(r.date) + '</td><td>' + qEsc(r.sport) + '</td><td>' + qEsc(r.game) + '</td><td>' + qEsc(r.pick) +
      '</td><td class="mono">' + (r.p === null || r.p === undefined ? '—' : (r.p * 100).toFixed(1) + '%') + '</td><td class="res-' + r.result + '">' + qEsc(r.result).toUpperCase() + '</td><td>' + qDelta(r) + '</td></tr>'; }).join('') ||
      '<tr><td colspan="7">No settled records match these filters.</td></tr>';
  }
  [conf, market, sizing, frac, src].forEach(function(el){ el.addEventListener('input', run); el.addEventListener('change', run); });
  run();
})();
</script>'''


def render_lab_page() -> str:
    rows = lab_records()
    sports = sorted({r['sport'] for r in rows if r['sport']})
    chips = ''.join(f'<button type="button" data-lg="{html.escape(s)}">{html.escape(s)}</button>' for s in sports)
    body = f'''<h1>Model Lab</h1>
<p class="muted">Filter QISO's {len(rows):,} real settled pick records and recompute historical win rate, record, units, ROI and CLV beat rate in your browser. Research / tracking only.</p>
<div class="lab-grid">
<section class="tp-panel lab-ctl" aria-label="Model Lab filters">
<label>Confidence threshold (QISO model probability) <span id="lab-conf-val">0%</span><input id="lab-conf" type="range" min="0" max="95" step="1" value="0"></label>
<label>Leagues<div class="chips" id="lab-leagues">{chips}</div></label>
<label>Market type<select id="lab-market"><option value="all">All markets</option><option value="moneyline">Moneyline / winner</option><option value="spread">Spread</option><option value="total">Total</option></select></label>
<label>Source<select id="lab-src"><option value="all">All sources</option><option value="ledger">Prospective ledger</option><option value="daily">Daily picks</option><option value="notion">Notion runs</option></select></label>
<label>Sizing<select id="lab-sizing"><option value="flat_result">Flat result units (+1 / −1)</option><option value="flat_priced">Flat 1u at recorded price</option><option value="kelly">Kelly at recorded price</option></select></label>
<label id="lab-kelly-wrap" style="display:none">Kelly fraction <span id="lab-kelly-val">0.25×</span><input id="lab-kelly" type="range" min="0.05" max="1" step="0.05" value="0.25"></label>
</section>
<div>
<div class="tp-kpis">
<div class="tp-kpi"><div class="n" id="lab-n">—</div><div class="l">Settled records</div></div>
<div class="tp-kpi"><div class="n" id="lab-rec">—</div><div class="l">Record (W–L)</div></div>
<div class="tp-kpi"><div class="n" id="lab-wr">—</div><div class="l">Win rate</div></div>
<div class="tp-kpi green"><div class="n" id="lab-units">—</div><div class="l">Units</div></div>
<div class="tp-kpi gold"><div class="n" id="lab-roi">—</div><div class="l">ROI on units staked</div></div>
</div>
<div class="tp-kpis" style="grid-template-columns:repeat(2,minmax(0,1fr))"><div class="tp-kpi gold"><div class="n" id="lab-clv">—</div><div class="l">CLV beat rate (share of filtered records that beat the close)</div></div></div>
<section class="tp-panel"><p class="tp-note" id="lab-note"></p>
<div class="tp-table-wrap"><table class="tp-table"><thead><tr><th>Date</th><th>League</th><th>Matchup</th><th>Pick</th><th>Model prob</th><th>Result</th><th>CLV</th></tr></thead><tbody id="lab-rows"></tbody></table></div>
<p class="tp-note">Showing up to the first 60 matching records, newest first.</p></section>
</div></div>'''
    js = '<script>window.QISO_RECORDS = ' + _json(rows) + ';</script><script>' + COMMON_JS + '</script>' + LAB_JS
    return _shell('Model Lab', '/lab', body, extra_js=js)


HISTORY_JS = r'''<script id="qiso-history-js">
(function(){
  var R = window.QISO_RECORDS || [];
  var KEY = 'qiso_journal_notes_v1';
  var notes = {}; try { notes = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) {}
  var q = document.getElementById('h-search'), lg = document.getElementById('h-league'), res = document.getElementById('h-result'),
      clv = document.getElementById('h-clv'), mk = document.getElementById('h-market'), noted = document.getElementById('h-noted');
  var limit = 150;
  function match(r){
    var s = q.value.trim().toLowerCase();
    if (s && (String(r.game) + ' ' + String(r.pick) + ' ' + String(r.sport)).toLowerCase().indexOf(s) < 0) return false;
    if (lg.value !== 'all' && r.sport !== lg.value) return false;
    if (res.value !== 'all' && r.result !== res.value) return false;
    if (mk.value !== 'all' && r.market !== mk.value) return false;
    if (clv.value !== 'all') {
      if (r.clv === null || r.clv === undefined) return false;
      var v = Math.round(r.clv * 10) / 10;
      if (clv.value === 'beat' && !(v > 0)) return false;
      if (clv.value === 'miss' && !(v < 0)) return false;
      if (clv.value === 'match' && v !== 0) return false;
    }
    if (noted.checked && !(notes[r.key] && notes[r.key].trim())) return false;
    return true;
  }
  function render(){
    var rows = R.filter(match);
    var w = rows.filter(function(r){ return r.result === 'win'; }).length, l = rows.filter(function(r){ return r.result === 'loss'; }).length;
    document.getElementById('h-count').textContent = rows.length.toLocaleString() + ' picks · ' + w + '–' + l;
    document.getElementById('h-rows').innerHTML = rows.slice(0, limit).map(function(r){
      var lines = (r.pick_line === null || r.pick_line === undefined || r.close_line === null || r.close_line === undefined)
        ? '<span class="clv-b none">Pending close</span>'
        : '<span class="line-cmp">' + qLine(r.pick_line, r.unit) + ' → ' + qLine(r.close_line, r.unit) + '</span> <span class="tp-note">' + qEsc(r.close_src || '') + '</span>';
      return '<tr><td class="mono">' + qEsc(r.date) + '</td><td>' + qEsc(r.sport) + '</td><td>' + qEsc(r.game) + '</td><td>' + qEsc(r.pick) +
        '<div class="tp-note">' + qEsc(r.market) + '</div></td><td>' + lines + '</td><td>' + qDelta(r) + '</td><td class="res-' + r.result + '">' + qEsc(r.result).toUpperCase() +
        '</td><td><input class="jn" data-key="' + qEsc(r.key) + '" maxlength="240" placeholder="Add journal note…" value="' + qEsc(notes[r.key] || '') + '"></td></tr>';
    }).join('') || '<tr><td colspan="8">No picks match.</td></tr>';
    document.getElementById('h-more').style.display = rows.length > limit ? '' : 'none';
  }
  document.getElementById('h-rows').addEventListener('input', function(e){
    var t = e.target; if (!t.classList.contains('jn')) return;
    notes[t.dataset.key] = t.value;
    try { localStorage.setItem(KEY, JSON.stringify(notes)); } catch (err) {}
    document.getElementById('h-saved').textContent = 'Saved ' + new Date().toLocaleTimeString();
  });
  document.getElementById('h-more').addEventListener('click', function(){ limit += 250; render(); });
  [q, lg, res, clv, mk, noted].forEach(function(el){ el.addEventListener('input', function(){ limit = 150; render(); }); el.addEventListener('change', function(){ limit = 150; render(); }); });
  render();
})();
</script>'''


def render_history_page() -> str:
    from qiso import signals as _sig
    rows = lab_records()
    sports = sorted({r['sport'] for r in rows if r['sport']})
    opts = ''.join(f'<option value="{html.escape(s)}">{html.escape(s)}</option>' for s in sports)
    body = f'''<h1>Pick History &amp; Journal</h1>
<p class="muted">All {len(rows):,} real settled QISO picks with verified closing lines. Journal notes are saved in this browser only (localStorage). Research / tracking only.</p>
<section class="tp-panel tp-controls">
<label>Search<input id="h-search" type="search" placeholder="Team, matchup, league…"></label>
<label>League<select id="h-league"><option value="all">All</option>{opts}</select></label>
<label>Market<select id="h-market"><option value="all">All</option><option value="moneyline">Moneyline</option><option value="spread">Spread</option><option value="total">Total</option></select></label>
<label>Result<select id="h-result"><option value="all">All</option><option value="win">Win</option><option value="loss">Loss</option></select></label>
<label>CLV<select id="h-clv"><option value="all">All</option><option value="beat">Beat close</option><option value="match">Matched close</option><option value="miss">Missed close</option></select></label>
<label>Notes only<input id="h-noted" type="checkbox"></label>
<div><b id="h-count" class="line-cmp"></b> <span class="tp-note" id="h-saved"></span></div>
</section>
<section class="tp-panel"><div class="tp-table-wrap"><table class="tp-table"><thead><tr><th>Date</th><th>League</th><th>Matchup</th><th>Pick</th><th>Taken → Close</th><th>CLV</th><th>Result</th><th>Journal Note</th></tr></thead>
<tbody id="h-rows"></tbody></table></div>
<p><button class="jn" id="h-more" type="button" style="width:auto;cursor:pointer">Show more</button></p>
<p class="tp-note">Taken → Close shows the recorded line at pick time and the verified closing line (moneyline as no-vig probability, spread/total in points). <a href="/bankroll">Bankroll</a> · <a href="/lab">Model Lab</a></p></section>''' + _sig.history_journal_html()
    from qiso.versus import settled_winners
    js = ('<script>window.QISO_RECORDS = ' + _json(rows) + ';</script><script>' + COMMON_JS + '</script>' + HISTORY_JS
          + '<script>window.RCR_VS_SETTLED = ' + _json(settled_winners()) + ';</script>' + _sig.history_signals_js())
    return _shell('Pick History', '/history', body, extra_js=js)


CLOSE_CSS = '''<style id="qiso-close-cmp-css">
.close-cmp{margin-top:14px}
.close-cmp table{width:100%;border-collapse:collapse;font-size:.9rem}
.close-cmp th{font-family:'Orbitron',system-ui,sans-serif;font-size:.62rem;letter-spacing:.14em;text-transform:uppercase;color:#ffe08a;text-align:left;padding:6px 8px;border-bottom:1px solid rgba(240,184,73,.5);white-space:nowrap}
.close-cmp td{padding:6px 8px;border-bottom:1px solid rgba(0,212,255,.14)}
.close-cmp td.mono{font-family:'JetBrains Mono',monospace;white-space:nowrap}
.close-cmp .wrap{overflow-x:auto}
</style>'''


def _clv_badge_small(clv, unit):
    if clv is None:
        return '<span class="clv-b none">Pending close</span>'
    v = round(float(clv), 1) + 0.0
    u = ' prob pts' if unit == 'prob_pts' else ' pts'
    if v > 0:
        return f'<span class="clv-b pos">Beat close +{v:.1f}{u}</span>'
    if v < 0:
        return f'<span class="clv-b neg">Missed close −{abs(v):.1f}{u}</span>'
    return '<span class="clv-b even">Matched close (0.0)</span>'


def _fmt_line2(v, unit):
    if v is None:
        return '—'
    f = float(v)
    if unit == 'prob_pts':
        return f'{f * 100:.1f}%'
    return f'{f:+g}' if f != 0 else '0'


def close_compare_html(limit=12):
    rows = lab_records()[:limit]
    if not rows:
        return ''
    trs = []
    for r in rows:
        if r.get('pick_line') is None or r.get('close_line') is None:
            lines = '<td class="mono"><span class="clv-b none">Pending close</span></td><td class="mono">—</td>'
        else:
            lines = ('<td class="mono">' + _fmt_line2(r['pick_line'], r.get('unit')) + '</td>'
                     '<td class="mono">' + _fmt_line2(r['close_line'], r.get('unit')) + ' <span class="tp-note">' + html.escape(str(r.get('close_src') or '')) + '</span></td>')
        res = str(r.get('result') or '')
        trs.append('<tr><td class="mono">' + html.escape(str(r.get('date') or '')) + '</td><td>' + html.escape(str(r.get('sport') or '')) + '</td>'
                   '<td>' + html.escape(str(r.get('game') or '')) + '</td><td>' + html.escape(str(r.get('pick') or '')) + '</td>' + lines +
                   '<td>' + _clv_badge_small(r.get('clv'), r.get('unit')) + '</td><td class="res-' + html.escape(res) + '">' + html.escape(res.upper()) + '</td></tr>')
    return ('<div class="close-cmp" id="close-compare"><h3>Closing Line Comparison</h3>'
            '<p class="tp-note">Recorded line at pick time vs verified closing line for recent settled picks. '
            'Moneyline shown as no-vig probability; spread/total in points. Games without a verified close show “Pending close”. '
            '<a href="/history">Full history →</a></p><div class="wrap"><table><thead><tr><th>Date</th><th>League</th><th>Matchup</th><th>Pick</th>'
            '<th>Taken / posted</th><th>Closing line</th><th>CLV</th><th>Result</th></tr></thead><tbody>' + ''.join(trs) + '</tbody></table></div></div>')


def inject_close_compare(doc):
    if 'id="close-compare"' in doc or '<h3>Recent settled picks</h3>' not in doc:
        return doc
    block = close_compare_html()
    if not block:
        return doc
    if '</head>' in doc:
        doc = doc.replace('</head>', TOOLS_PAGE_CSS + CLOSE_CSS + '</head>', 1)
    i = doc.find('<h3>Recent settled picks</h3>')
    j = doc.find('</ul>', i)
    if j < 0:
        return doc
    j += len('</ul>')
    return doc[:j] + block + doc[j:]


BRIEF_CSS = '''<style id="qiso-brief-tabs-css">
.brief-tabs{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 0 12px}
.brief-tab{cursor:pointer;padding:8px 16px;font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.68rem;letter-spacing:.16em;text-transform:uppercase;
color:#d6f7ff;background:rgba(6,10,16,.85);border:1px solid rgba(0,212,255,.55);box-shadow:inset 0 0 8px rgba(0,212,255,.08);
clip-path:polygon(8px 0,100% 0,calc(100% - 8px) 100%,0 100%);transition:all .2s ease}
.brief-tab:hover{border-color:#7fe9ff;box-shadow:0 0 12px rgba(0,212,255,.55)}
.brief-tab.active{color:#0a0c10;background:linear-gradient(180deg,#fff1c2,#ffb800 50%,#d4892a);border-color:#fff1c2;box-shadow:0 0 10px rgba(255,184,0,.8),0 0 22px rgba(255,184,0,.35)}
.brief-tabs .brief-read{margin-left:auto}
#first-screen.brief-tabbed .four-lines{margin:0}
#first-screen.brief-tabbed .four-lines > li{display:none !important}
#first-screen.brief-tabbed .four-lines > li.brief-show{display:block !important;margin:0}
#first-screen.brief-tabbed .btn-row .brief-moved{display:none !important}
html[data-theme="light"] .brief-tab{background:#fff;color:#0b3a55}
html[data-theme="light"] .brief-tab.active{background:linear-gradient(180deg,#fff1c2,#ffb800);color:#0a0c10}
</style>'''

BRIEF_JS = '''<script id="qiso-brief-tabs-js">
(function(){
  function init(){
    var fs = document.getElementById('first-screen'); if (!fs || fs.classList.contains('brief-tabbed')) return;
    var ol = fs.querySelector('.four-lines'); if (!ol) return;
    var map = [['line-3','Best Pick'],['line-1','Record'],['line-2','Overnight Lines'],['line-4','System Status']];
    var bar = document.createElement('div'); bar.className = 'brief-tabs'; bar.setAttribute('role','tablist');
    function show(id){
      map.forEach(function(m){ var li = document.getElementById(m[0]); if (li) li.classList.toggle('brief-show', m[0] === id); });
      bar.querySelectorAll('.brief-tab').forEach(function(b){ b.classList.toggle('active', b.dataset.line === id); b.setAttribute('aria-selected', b.dataset.line === id ? 'true' : 'false'); });
    }
    map.forEach(function(m){ if (!document.getElementById(m[0])) return; var b = document.createElement('button'); b.type='button'; b.className='brief-tab'; b.dataset.line=m[0]; b.setAttribute('role','tab'); b.textContent=m[1];
      b.addEventListener('click', function(){ show(m[0]); }); bar.appendChild(b); });
    var row = fs.querySelector('.btn-row');
    var read = row ? row.querySelector('button[onclick*="readFirstScreen"]') : null;
    if (read) { var clone = read.cloneNode(true); clone.classList.add('brief-read'); clone.removeAttribute('id'); bar.appendChild(clone); read.classList.add('brief-moved'); }
    fs.insertBefore(bar, ol);
    fs.classList.add('brief-tabbed');
    show('line-3');
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
</script>'''


def inject_brief_tabs(doc: str) -> str:
    if 'id="qiso-brief-tabs-js"' in doc or 'id="first-screen"' not in doc:
        return doc
    if '</head>' in doc:
        doc = doc.replace('</head>', BRIEF_CSS + '</head>', 1)
    if '</body>' in doc:
        return doc.replace('</body>', BRIEF_JS + '</body>', 1)
    return doc + BRIEF_JS


def render_versus_page() -> str:
    """NB-30 Human vs Model page (/versus)."""
    from qiso.versus import render_versus_page as _r
    return _r()
