"""QISO Simulator (/simulator): interactive 10,000-trial Monte Carlo for any real game on today's slate.

Inputs are the real QISO numbers from the latest picks CSV:
  - QISO win probability for the pick (pick_prob)
  - QISO projected scores -> projected margin
  - the sportsbook spread / moneyline when posted
Margin distribution: Normal(QISO projected margin, sigma). Sigma is backed out of the QISO win
probability itself: p = Phi(mu / sigma)  =>  sigma = |mu| / |Phi^-1(p)|, so the simulated win rate
converges to the real QISO probability. Nothing is fabricated.
"""
from __future__ import annotations

import csv
import html
import json
import math
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
PICKS_DIR = ROOT / 'reports/daily/picks'

_LINE_FIELDS = ('market_ml_home', 'market_ml_away', 'market_home_spread', 'market_total')


def _f(v: Any):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _norm_ppf(p: float) -> float:
    """Inverse standard normal CDF (Acklam's approximation)."""
    if p <= 0 or p >= 1:
        raise ValueError('p out of range')
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02, 1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02, 6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00, -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def american_fair(p: float):
    if p <= 0 or p >= 1:
        return None
    return -100.0 * p / (1 - p) if p >= 0.5 else 100.0 * (1 - p) / p


def simulator_games(picks_dir: Path = PICKS_DIR) -> List[Dict[str, Any]]:
    csvs = sorted(Path(picks_dir).glob('picks-2026-*.csv'))
    if not csvs:
        return []
    out = []
    with open(csvs[-1], newline='', encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            if str(r.get('game_state', 'pre')).lower() in ('post', 'final'):
                continue
            if not any(_f(r.get(k)) is not None for k in _LINE_FIELDS):
                continue  # unlined / non-D1 exhibitions stay out, same as the /daily top cards
            p = _f(r.get('pick_prob'))
            if p is None or not (0 < p < 1):
                continue
            home, away, pick = str(r.get('home', '')), str(r.get('away', '')), str(r.get('pick', ''))
            ph, pa = _f(r.get('proj_home_score')), _f(r.get('proj_away_score'))
            pick_is_home = pick == home
            margin = None
            if ph is not None and pa is not None:
                margin = (ph - pa) if pick_is_home else (pa - ph)
            sigma = None
            if margin is not None and abs(p - 0.5) > 1e-6:
                z = _norm_ppf(p)
                if abs(z) > 1e-9:
                    sigma = abs(margin / z)
            mhs = _f(r.get('market_home_spread'))
            pick_spread = None
            if mhs is not None:
                pick_spread = mhs if pick_is_home else -mhs
            ml = _f(r.get('market_ml_home')) if pick_is_home else _f(r.get('market_ml_away'))
            sp = str(r.get('sport', '')).upper()
            out.append({
                'id': str(r.get('event_id', '')),
                'sport': 'EPL' if sp == 'SOCCER' else sp,
                'away': away, 'home': home, 'pick': pick,
                'opp': away if pick_is_home else home,
                'p': round(p, 4),
                'proj_pick': round(ph if pick_is_home else pa, 2) if ph is not None and pa is not None else None,
                'proj_opp': round(pa if pick_is_home else ph, 2) if ph is not None and pa is not None else None,
                'margin': round(margin, 2) if margin is not None else None,
                'sigma': round(sigma, 3) if sigma else None,
                'spread': pick_spread,
                'ml': ml,
                'start': str(r.get('start_pt', '')),
                'draw': _f(r.get('p_draw')) or 0,
            })
    out.sort(key=lambda g: g['p'], reverse=True)
    return out


CHIP_SVG = '''<svg class="qiso-chip" viewBox="0 0 120 120" width="96" height="96" role="img" aria-label="QISO processor chip">
<defs>
<linearGradient id="chipGold" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff3c4"/><stop offset=".45" stop-color="#f0b849"/><stop offset="1" stop-color="#a8651c"/></linearGradient>
<linearGradient id="chipGoldH" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#a8651c"/><stop offset=".5" stop-color="#ffe08a"/><stop offset="1" stop-color="#a8651c"/></linearGradient>
<radialGradient id="chipCore" cx=".5" cy=".45" r=".6"><stop offset="0" stop-color="#e8fcff"/><stop offset=".35" stop-color="#38d8ff"/><stop offset=".75" stop-color="#0a6cff"/><stop offset="1" stop-color="#062a66"/></radialGradient>
<linearGradient id="chipBody" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1a2230"/><stop offset="1" stop-color="#070b12"/></linearGradient>
<filter id="chipGlow" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="2.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
</defs>
<g fill="url(#chipGoldH)">
<rect x="36" y="6" width="6" height="18" rx="1.5"/><rect x="50" y="6" width="6" height="18" rx="1.5"/><rect x="64" y="6" width="6" height="18" rx="1.5"/><rect x="78" y="6" width="6" height="18" rx="1.5"/>
<rect x="36" y="96" width="6" height="18" rx="1.5"/><rect x="50" y="96" width="6" height="18" rx="1.5"/><rect x="64" y="96" width="6" height="18" rx="1.5"/><rect x="78" y="96" width="6" height="18" rx="1.5"/>
</g>
<g fill="url(#chipGold)">
<rect x="6" y="36" width="18" height="6" rx="1.5"/><rect x="6" y="50" width="18" height="6" rx="1.5"/><rect x="6" y="64" width="18" height="6" rx="1.5"/><rect x="6" y="78" width="18" height="6" rx="1.5"/>
<rect x="96" y="36" width="18" height="6" rx="1.5"/><rect x="96" y="50" width="18" height="6" rx="1.5"/><rect x="96" y="64" width="18" height="6" rx="1.5"/><rect x="96" y="78" width="18" height="6" rx="1.5"/>
</g>
<g stroke="#2f7bff" stroke-width="1.6" fill="none" opacity=".9" filter="url(#chipGlow)">
<path d="M24 39 H30 V30 H44"/><path d="M24 81 H32 V90 H46"/><path d="M96 39 H90 V30 H76"/><path d="M96 81 H88 V90 H74"/>
<path d="M39 24 V30 H30"/><path d="M81 24 V32 H90"/><path d="M53 96 V90"/><path d="M67 96 V90"/>
</g>
<g fill="#3fa9ff"><circle cx="44" cy="30" r="2"/><circle cx="46" cy="90" r="2"/><circle cx="76" cy="30" r="2"/><circle cx="74" cy="90" r="2"/></g>
<rect x="24" y="24" width="72" height="72" rx="7" fill="url(#chipBody)" stroke="url(#chipGold)" stroke-width="4"/>
<rect x="31" y="31" width="58" height="58" rx="4" fill="none" stroke="#2f7bff" stroke-width="1.2" opacity=".8"/>
<rect x="40" y="40" width="40" height="40" rx="3" fill="url(#chipCore)" stroke="#bff4ff" stroke-width="1.5" filter="url(#chipGlow)"/>
<g stroke="#d8f8ff" stroke-width="1" opacity=".75"><path d="M46 60 H74"/><path d="M60 46 V74"/><path d="M50 50 L70 70"/><path d="M70 50 L50 70"/></g>
<rect x="52" y="52" width="16" height="16" rx="2" fill="#f4feff" opacity=".85"/>
</svg>'''


def simulator_tile_html() -> str:
    return (
        '<a class="sim-tile" id="qiso-simulator-tile" href="/simulator" aria-label="Open the QISO Simulator">'
        f'<span class="sim-tile-icon">{CHIP_SVG}</span>'
        '<span class="sim-tile-body"><span class="sim-tile-kicker">Featured &middot; Interactive</span>'
        '<span class="sim-tile-title">QISO Simulator</span>'
        '<span class="sim-tile-text">Pick any real game from today\'s slate and run a 10,000-trial Monte Carlo from its real QISO win probability and spread line.</span>'
        '<span class="sim-tile-cta">Launch Simulator &rarr;</span></span></a>'
    )


SIM_TILE_CSS = '''<style id="qiso-sim-tile-css">
.sim-tile{display:flex;align-items:center;gap:22px;margin:0 0 22px;padding:18px 24px;text-decoration:none;position:relative;
background:linear-gradient(90deg,rgba(56,189,248,.10),rgba(8,12,18,.90) 45%,rgba(240,184,73,.08)),rgba(8,12,18,.90);
border:1px solid rgba(255,196,92,.85);clip-path:polygon(16px 0,100% 0,100% calc(100% - 16px),calc(100% - 16px) 100%,0 100%,0 16px);
box-shadow:0 0 0 1px rgba(0,212,255,.28),0 0 18px rgba(56,189,248,.22),0 0 14px rgba(240,184,73,.2),inset 0 0 30px rgba(0,0,0,.5);transition:all .18s}
.sim-tile:hover{box-shadow:0 0 0 1px rgba(0,212,255,.6),0 0 28px rgba(56,189,248,.45),0 0 22px rgba(240,184,73,.4)}
.sim-tile-icon{flex:0 0 auto;display:flex;filter:drop-shadow(0 0 10px rgba(56,189,248,.55)) drop-shadow(0 0 6px rgba(240,184,73,.45))}
.sim-tile-body{display:flex;flex-direction:column;gap:4px}
.sim-tile-kicker{font-family:'Orbitron',system-ui,sans-serif;font-size:.66rem;letter-spacing:.24em;text-transform:uppercase;color:#7de8ff;text-shadow:0 0 8px rgba(0,200,255,.7)}
.sim-tile-title{font-family:'Orbitron',system-ui,sans-serif;font-weight:800;font-size:1.5rem;letter-spacing:.1em;text-transform:uppercase;
background:linear-gradient(180deg,#fff6cf,#ffe08a 30%,#f0b849 50%,#d4892a 80%,#f3c46a);-webkit-background-clip:text;background-clip:text;color:transparent;
filter:drop-shadow(0 0 8px rgba(240,184,73,.45))}
.sim-tile-text{color:#cbd5e1;font-size:.98rem}
.sim-tile-cta{font-family:'Orbitron',system-ui,sans-serif;font-size:.78rem;letter-spacing:.14em;text-transform:uppercase;color:#d9fff1;margin-top:4px;text-shadow:0 0 8px rgba(0,255,179,.7)}
@media (max-width:640px){.sim-tile{flex-direction:column;text-align:center;padding:16px}}
</style>'''


def inject_simulator_tile(doc: str) -> str:
    if 'id="qiso-simulator-tile"' in doc or 'id="first-screen"' not in doc:
        return doc
    if '</head>' in doc:
        doc = doc.replace('</head>', SIM_TILE_CSS + '</head>', 1)
    anchor = '<section class="first-screen"'
    return doc.replace(anchor, simulator_tile_html() + '\n' + anchor, 1)



SIM_PAGE_CSS = '''<style id="qiso-sim-css">
.sim-wrap{display:grid;grid-template-columns:minmax(280px,380px) 1fr;gap:18px;align-items:start}
.sim-panel{padding:18px 20px;position:relative;background:rgba(8,12,18,.90);border:1px solid rgba(255,196,92,.85);
clip-path:polygon(14px 0,100% 0,100% calc(100% - 14px),calc(100% - 14px) 100%,0 100%,0 14px);
box-shadow:0 0 0 1px rgba(0,212,255,.22),0 0 14px rgba(240,184,73,.22),inset 0 0 30px rgba(0,0,0,.5)}
.sim-panel label{display:block;font-family:'Orbitron',system-ui,sans-serif;font-size:.66rem;letter-spacing:.2em;text-transform:uppercase;color:#9fe9ff;margin:12px 0 6px}
.sim-panel select{width:100%;padding:10px 12px;background:rgba(6,10,16,.95);color:#f1f5f9;border:1px solid rgba(0,212,255,.75);
font-family:'Rajdhani',system-ui,sans-serif;font-size:1rem;clip-path:polygon(8px 0,100% 0,100% calc(100% - 8px),calc(100% - 8px) 100%,0 100%,0 8px)}
.sim-run{margin-top:16px;width:100%;padding:13px 18px;cursor:pointer;font-family:'Orbitron',system-ui,sans-serif;font-weight:700;letter-spacing:.14em;text-transform:uppercase;
background:linear-gradient(180deg,#fff1c2,#ffb800 45%,#d4892a) !important;color:#0a0c10 !important;border:1px solid #fff1c2 !important;
clip-path:polygon(10px 0,100% 0,calc(100% - 10px) 100%,0 100%);box-shadow:0 0 10px rgba(255,184,0,.8),0 0 24px rgba(255,184,0,.35) !important}
.sim-inputs{margin-top:14px;display:grid;gap:6px;font-size:.95rem}
.sim-inputs div{display:flex;justify-content:space-between;gap:10px;border-bottom:1px solid rgba(0,212,255,.18);padding:4px 0}
.sim-inputs b{font-family:'JetBrains Mono',ui-monospace,monospace;color:#ffe08a}
.sim-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:4px 0 14px}
.sim-kpi{padding:12px 14px;background:linear-gradient(180deg,rgba(56,189,248,.07),rgba(10,14,20,.92));border:1px solid rgba(56,189,248,.4);
clip-path:polygon(10px 0,100% 0,100% calc(100% - 10px),calc(100% - 10px) 100%,0 100%,0 10px)}
.sim-kpi .n{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:1.45rem;font-weight:700;color:#f1f5f9;text-shadow:0 0 10px rgba(56,189,248,.4)}
.sim-kpi .l{font-size:.76rem;text-transform:uppercase;letter-spacing:.08em;color:#cbd5e1}
.sim-kpi.gold .n{color:#ffe08a;text-shadow:0 0 10px rgba(240,184,73,.55)}
.sim-kpi.green .n{color:#7dffa8;text-shadow:0 0 10px rgba(0,255,136,.5)}
.sim-chart{width:100%;height:auto;display:block;background:rgba(4,8,14,.6);border:1px solid rgba(0,212,255,.25)}
.sim-note{color:#a9c7d6;font-size:.88rem;margin-top:10px}
.sim-head{display:flex;align-items:center;gap:16px;margin-bottom:8px}
.sim-head .qiso-chip{width:72px;height:72px;filter:drop-shadow(0 0 10px rgba(56,189,248,.55)) drop-shadow(0 0 6px rgba(240,184,73,.45))}
.sim-progress{height:6px;margin-top:10px;background:rgba(15,23,34,.95);border:1px solid rgba(56,189,248,.35);overflow:hidden}
.sim-progress i{display:block;height:100%;width:0;background:linear-gradient(90deg,#0ea5e9,#38bdf8 55%,#ffe08a);box-shadow:0 0 10px rgba(56,189,248,.8);transition:width .2s}
@media (max-width:900px){.sim-wrap{grid-template-columns:1fr}.sim-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>'''

SIM_JS = r'''<script id="qiso-sim-js">
(function(){
  var G = window.QISO_SIM_GAMES || [];
  var sel = document.getElementById('sim-game');
  var N = 10000;
  function fmtOdds(a){ if (a === null || a === undefined || !isFinite(a)) return '—'; var r = Math.round(a); return (r > 0 ? '+' : '') + r; }
  function fair(p){ if (!(p > 0 && p < 1)) return null; return p >= 0.5 ? -100 * p / (1 - p) : 100 * (1 - p) / p; }
  function gauss(){ var u = 0, v = 0; while (u === 0) u = Math.random(); while (v === 0) v = Math.random(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }
  function game(){ return G[parseInt(sel.value, 10) || 0]; }
  function showInputs(){
    var g = game(); if (!g) return;
    var f = function(x, d){ return (x === null || x === undefined) ? '—' : Number(x).toFixed(d === undefined ? 1 : d); };
    document.getElementById('sim-inputs').innerHTML =
      '<div><span>Matchup</span><b>' + g.away + ' @ ' + g.home + '</b></div>' +
      '<div><span>QISO pick</span><b>' + g.pick + '</b></div>' +
      '<div><span>QISO win probability</span><b>' + (g.p * 100).toFixed(1) + '%</b></div>' +
      '<div><span>QISO projected score</span><b>' + (g.proj_pick === null ? '—' : f(g.proj_pick) + ' – ' + f(g.proj_opp)) + '</b></div>' +
      '<div><span>QISO projected margin (pick)</span><b>' + (g.margin === null ? '—' : (g.margin > 0 ? '+' : '') + f(g.margin)) + '</b></div>' +
      '<div><span>Sportsbook spread (pick)</span><b>' + (g.spread === null ? 'no spread posted' : (g.spread > 0 ? '+' : '') + f(g.spread)) + '</b></div>' +
      '<div><span>Sportsbook moneyline (pick)</span><b>' + (g.ml === null ? '—' : fmtOdds(g.ml)) + '</b></div>' +
      '<div><span>Start</span><b>' + (g.start || '—') + '</b></div>';
  }
  function draw(margins, g){
    var svg = document.getElementById('sim-chart');
    if (!margins.length) { svg.innerHTML = '<text x="20" y="40" fill="#9fe9ff">No projected margin for this game.</text>'; return; }
    var W = 900, H = 320, padL = 40, padB = 36, padT = 16, padR = 16;
    var lo = Math.min.apply(null, margins), hi = Math.max.apply(null, margins);
    var bins = 41, step = (hi - lo) / bins || 1, counts = new Array(bins).fill(0);
    margins.forEach(function(m){ var i = Math.min(bins - 1, Math.floor((m - lo) / step)); counts[i]++; });
    var maxC = Math.max.apply(null, counts);
    var x = function(v){ return padL + (v - lo) / (hi - lo || 1) * (W - padL - padR); };
    var bw = (W - padL - padR) / bins;
    var s = '';
    for (var i = 0; i < bins; i++) {
      var mid = lo + (i + 0.5) * step, h = counts[i] / maxC * (H - padT - padB);
      var col = mid > 0 ? 'url(#simWin)' : 'url(#simLoss)';
      s += '<rect x="' + (padL + i * bw + 1).toFixed(1) + '" y="' + (H - padB - h).toFixed(1) + '" width="' + Math.max(1, bw - 2).toFixed(1) + '" height="' + h.toFixed(1) + '" fill="' + col + '" opacity=".92"/>';
    }
    var line = function(v, color, label){ var xx = x(v); return '<line x1="' + xx.toFixed(1) + '" x2="' + xx.toFixed(1) + '" y1="' + padT + '" y2="' + (H - padB) + '" stroke="' + color + '" stroke-width="2" stroke-dasharray="6 4" style="filter:drop-shadow(0 0 4px ' + color + ')"/>' +
      '<text x="' + (xx + 5).toFixed(1) + '" y="' + (padT + 14) + '" fill="' + color + '" font-size="13" font-family="JetBrains Mono, monospace">' + label + '</text>'; };
    if (lo < 0 && hi > 0) s += line(0, '#e2e8f0', 'win line 0');
    if (g.spread !== null && g.spread !== undefined) { var need = -g.spread; if (need >= lo && need <= hi) s += line(need, '#ffb800', 'covers ' + (g.spread > 0 ? '+' : '') + g.spread); }
    var ticks = 7;
    for (var t = 0; t <= ticks; t++) { var v = lo + (hi - lo) * t / ticks; s += '<text x="' + x(v).toFixed(1) + '" y="' + (H - 12) + '" fill="#9fb3c8" font-size="12" text-anchor="middle" font-family="JetBrains Mono, monospace">' + v.toFixed(1) + '</text>'; }
    s += '<text x="' + (W / 2) + '" y="' + (H - 0) + '" fill="#9fb3c8" font-size="11" text-anchor="middle"> </text>';
    svg.innerHTML = '<defs><linearGradient id="simWin" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7dffa8"/><stop offset="1" stop-color="#00b35a"/></linearGradient>' +
      '<linearGradient id="simLoss" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ff9a9a"/><stop offset="1" stop-color="#b81e36"/></linearGradient></defs>' + s;
  }
  function run(){
    var g = game(); if (!g) return;
    var wins = 0, covers = 0, push = 0, margins = [], sum = 0;
    var hasMargin = g.margin !== null && g.sigma;
    for (var i = 0; i < N; i++) {
      if (hasMargin) {
        var m = g.margin + g.sigma * gauss();
        margins.push(m); sum += m;
        if (m > 0) wins++;
        if (g.spread !== null && g.spread !== undefined) { var adj = m + g.spread; if (adj > 0) covers++; else if (Math.abs(adj) < 1e-9) push++; }
      } else {
        if (Math.random() < g.p) wins++;
      }
    }
    margins.sort(function(a, b){ return a - b; });
    var simP = wins / N;
    document.getElementById('k-sim').textContent = (simP * 100).toFixed(2) + '%';
    document.getElementById('k-qiso').textContent = (g.p * 100).toFixed(1) + '%';
    document.getElementById('k-fair').textContent = fmtOdds(fair(g.p));
    document.getElementById('k-ml').textContent = g.ml === null ? '—' : fmtOdds(g.ml);
    var extra = document.getElementById('sim-extra');
    var txt = N.toLocaleString() + ' trials · fair odds = breakeven = lowest playable price for the pick at the QISO probability (no vig).';
    if (hasMargin) {
      var q = function(pp){ return margins[Math.min(margins.length - 1, Math.floor(pp * margins.length))]; };
      txt += ' Simulated margin: mean ' + (sum / N).toFixed(2) + ', 10th–90th pct ' + q(0.10).toFixed(1) + ' to ' + q(0.90).toFixed(1) + '.';
      if (g.spread !== null && g.spread !== undefined) txt += ' Simulated cover rate vs spread ' + (g.spread > 0 ? '+' : '') + g.spread + ': ' + (covers / N * 100).toFixed(1) + '%.';
    } else {
      txt += ' No projected margin available, so trials are win/loss draws from the QISO win probability.';
    }
    if (g.draw > 0) txt += ' Note: regulation draws (' + (g.draw * 100).toFixed(1) + '%) are possible in this league; the pick probability is QISO\'s.';
    extra.textContent = txt;
    draw(margins, g);
    document.getElementById('sim-bar').style.width = '100%';
  }
  sel.addEventListener('change', function(){ showInputs(); run(); });
  document.getElementById('sim-run').addEventListener('click', run);
  var want = '';
  try { want = new URLSearchParams(window.location.search).get('game') || ''; } catch (e) {}
  if (want) { for (var j = 0; j < G.length; j++) if (G[j].id === want) sel.value = String(j); }
  showInputs(); run();
})();
</script>'''


def render_simulator_page() -> str:
    from qiso.branding import logo_html, theme_css, apply_hud
    games = simulator_games()
    e = html.escape
    opts = ''.join(
        f'<option value="{i}">{e(g["sport"])} · {e(g["away"])} @ {e(g["home"])} — QISO pick {e(g["pick"])} ({g["p"] * 100:.1f}%)</option>'
        for i, g in enumerate(games))
    data = json.dumps(games).replace('</', '<\\/')
    doc = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>QISO Simulator | Rock City Read</title>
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
{SIM_PAGE_CSS}
</head><body>
<nav class="topbar">
  <div class="brand"><strong>R · Rock City Read</strong> <span>QISO</span></div>
  <div class="nav-links">
    <a class="nav-link" href="/">Home</a>
    <a class="nav-link" href="/daily">Today's Picks</a>
    <a class="nav-link active" href="/simulator">QISO Simulator</a>
    <a class="nav-link" href="/daily/report">Full Model Report</a>
  </div>
</nav>
<main>
{logo_html()}
<div class="sim-head">{CHIP_SVG}<div><h1>QISO Simulator</h1>
<p class="muted">10,000-trial Monte Carlo using each game's real QISO win probability, projected scores and posted spread. Research only.</p></div></div>
<div class="sim-wrap">
  <section class="sim-panel" aria-label="Simulator controls">
    <label for="sim-game">Game from today's slate ({len(games)} lined games)</label>
    <select id="sim-game">{opts or '<option>No lined games available</option>'}</select>
    <div class="sim-inputs" id="sim-inputs"></div>
    <button class="sim-run" id="sim-run" type="button">Run 10,000 trials</button>
    <div class="sim-progress"><i id="sim-bar"></i></div>
  </section>
  <section class="sim-panel" aria-label="Simulation results">
    <div class="sim-kpis">
      <div class="sim-kpi green"><div class="n" id="k-sim">—</div><div class="l">Simulated win %</div></div>
      <div class="sim-kpi"><div class="n" id="k-qiso">—</div><div class="l">QISO win probability</div></div>
      <div class="sim-kpi gold"><div class="n" id="k-fair">—</div><div class="l">Fair / breakeven / lowest playable odds</div></div>
      <div class="sim-kpi"><div class="n" id="k-ml">—</div><div class="l">Sportsbook moneyline</div></div>
    </div>
    <svg class="sim-chart" id="sim-chart" viewBox="0 0 900 320" role="img" aria-label="Projected margin distribution"></svg>
    <p class="sim-note" id="sim-extra"></p>
    <p class="sim-note">Method: each trial draws the pick's margin from a normal curve centered on the QISO projected margin. Its spread is set so the curve's win share equals the real QISO win probability, so the simulated win % converges to QISO's number. Green bars = pick wins, red bars = pick loses.</p>
  </section>
</div>
</main>
<script>window.QISO_SIM_GAMES = {data};</script>
{SIM_JS}
</body></html>'''
    try:
        doc = apply_hud(doc)
    except Exception:
        pass
    return doc

