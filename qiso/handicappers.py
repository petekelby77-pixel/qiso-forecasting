"""NB-32: Sharp Handicapper Picks panel inside the /daily Sharp Action tab.

Tracked external handicapper picks come only from data/external_handicappers.csv (a committed copy of
the real stavka.tv NCAAF editorial picks). Each pick is compared with QISO's own real pick for the same
game and market from the latest picks CSV:
  * spread picks  -> QISO ats_lean (against-the-spread lean)
  * totals picks  -> QISO over_under_pick
  * moneyline     -> QISO pick (winner)
Same side = AGREE, opposite side = FADE, no QISO pick for that game/market = NO MATCH.
The interactive Sharp Handicapper Log & Leaderboard lives only in the visitor's browser (localStorage).
Research & tracking only - not betting advice.
"""
from __future__ import annotations

import csv
import html
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
EXTERNAL_CSV = ROOT / 'data' / 'external_handicappers.csv'
PICKS_DIR = ROOT / 'reports' / 'daily' / 'picks'

COLUMNS = ['date_pt', 'source', 'sport', 'matchup', 'pick', 'decimal_odds', 'est_prob_pct',
           'min_playable_odds', 'url', 'result', 'notes']


def load_external_handicappers(path: Path = EXTERNAL_CSV) -> List[Dict[str, str]]:
    """Every row and column of the tracked external picks CSV, unchanged."""
    try:
        with open(path, newline='', encoding='utf-8') as fh:
            return [dict(r) for r in csv.DictReader(fh)]
    except Exception:
        return []


def _num(v: Any) -> Optional[float]:
    try:
        f = float(v)
        return None if f != f else f
    except (TypeError, ValueError):
        return None


def qiso_games(picks_dir: Path = PICKS_DIR) -> List[Dict[str, Any]]:
    """Load dated QISO slates so historical external picks are compared to their own game date."""
    d = Path(picks_dir)
    files = sorted(set(d.glob('picks-v2-*.csv')) | set(d.glob('picks-2026-*.csv')))
    out: List[Dict[str, Any]] = []
    seen = set()
    for path in files:
        try:
            with open(path, newline='', encoding='utf-8') as fh:
                for r in csv.DictReader(fh):
                    away, home = (r.get('away') or '').strip(), (r.get('home') or '').strip()
                    if not away or not home:
                        continue
                    row = {
                        'sport': (r.get('sport') or '').lower(), 'date': (r.get('start_pt') or '')[:10],
                        'away': away, 'home': home, 'pick': (r.get('pick') or '').strip(),
                        'pick_prob': _num(r.get('pick_prob')), 'ats_lean': (r.get('ats_lean') or '').strip(),
                        'ou': (r.get('over_under_pick') or '').strip(),
                        'home_spread': _num(r.get('market_home_spread')), 'total': _num(r.get('market_total')),
                    }
                    key = (row['sport'], row['date'], _norm(away), _norm(home))
                    if key not in seen:
                        seen.add(key)
                        out.append(row)
        except (OSError, csv.Error, UnicodeError):
            continue
    return out

def _norm(s: str) -> str:
    return re.sub(r'[^a-z0-9]', '', str(s or '').lower())


def _same_team(a: str, b: str) -> bool:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    return na == nb or nb.startswith(na) or na.startswith(nb)


def _split_matchup(m: str) -> List[str]:
    return [t.strip() for t in re.split(r'\s+(?:vs\.?|@|at)\s+', m or '', flags=re.I) if t.strip()]


def find_game(matchup: str, games: List[Dict[str, Any]], date: str = '') -> Optional[Dict[str, Any]]:
    teams = _split_matchup(matchup)
    if len(teams) != 2:
        return None
    candidates = [g for g in games if str(g.get('date') or '')[:10] == str(date)[:10]] if date else games
    for g in candidates:
        sides = (g['away'], g['home'])
        if all(any(_same_team(t, s) for s in sides) for t in teams) and \
                not (_same_team(teams[0], sides[0]) and _same_team(teams[1], sides[0])):
            return g
    return None


def _lean_team(lean: str) -> str:
    return re.sub(r'\s+[+-]?\d+(?:\.\d+)?\s*$|\s+PK\s*$', '', lean or '').strip()


def _fmt_spread(v: float) -> str:
    return 'PK' if abs(v) < 1e-9 else ('-' if v < 0 else '+') + f'{abs(v):g}'


def compare(row: Dict[str, str], games: List[Dict[str, Any]]) -> Dict[str, str]:
    """Return {'badge': AGREE|FADE|NO MATCH, 'qiso': text, 'market': text}."""
    pick = (row.get('pick') or '').strip()
    g = find_game(row.get('matchup') or '', games, str(row.get('date_pt') or row.get('date') or '')[:10])
    if g is None:
        return {'badge': 'NO MATCH', 'qiso': 'No QISO pick on file for this game', 'market': ''}
    m = re.match(r'^(over|under)\b', pick, re.I)
    if m:
        ou = g['ou']
        qside = re.match(r'^(over|under)\b', ou, re.I)
        line = f" (market total {g['total']:g})" if g['total'] is not None else ''
        if not qside:
            return {'badge': 'NO MATCH', 'qiso': 'No QISO totals pick' + line, 'market': 'Total'}
        badge = 'AGREE' if qside.group(1).lower() == m.group(1).lower() else 'FADE'
        return {'badge': badge, 'qiso': f'QISO totals: {ou}{line}', 'market': 'Total'}
    if re.search(r'\bML\b', pick, re.I):
        team = re.sub(r'\bML\b', '', pick, flags=re.I).strip()
        if not g['pick']:
            return {'badge': 'NO MATCH', 'qiso': 'No QISO winner pick', 'market': 'Moneyline'}
        prob = f" ({g['pick_prob'] * 100:.1f}%)" if g['pick_prob'] is not None else ''
        badge = 'AGREE' if _same_team(team, g['pick']) else 'FADE'
        return {'badge': badge, 'qiso': f"QISO winner: {g['pick']}{prob}", 'market': 'Moneyline'}
    team = _lean_team(pick)
    lean = g['ats_lean']
    hs = g['home_spread']
    qtxt = ''
    if lean:
        lt = _lean_team(lean)
        if hs is not None and lt:
            qtxt = f"{lt} {_fmt_spread(hs if _same_team(lt, g['home']) else -hs)}"
        else:
            qtxt = lean
        badge = 'AGREE' if _same_team(team, lt) else 'FADE'
        return {'badge': badge, 'qiso': 'QISO spread lean: ' + qtxt, 'market': 'Spread'}
    return {'badge': 'NO MATCH', 'qiso': 'No QISO spread lean', 'market': 'Spread'}


def _odds(v: str) -> str:
    d = _num(v)
    if d is None or d <= 1:
        return html.escape(str(v or '—'))
    imp = 100.0 / d
    amer = f'+{round((d - 1) * 100)}' if d >= 2 else f'-{round(100 / (d - 1))}'
    return f'{d:.2f} <span class="hp-sub">({amer} &middot; {imp:.1f}% implied)</span>'


def tracked_rows_html(rows: List[Dict[str, str]], games: List[Dict[str, Any]]) -> str:
    e = html.escape
    if not rows:
        return '<div class="sharp-empty">No tracked external handicapper picks on file.</div>'
    body = []
    for r in rows:
        c = compare(r, games)
        cls = {'AGREE': 'agree', 'FADE': 'fade'}.get(c['badge'], 'none')
        est = _num(r.get('est_prob_pct'))
        url = (r.get('url') or '').strip()
        link = (f'<a href="{e(url)}" target="_blank" rel="noopener noreferrer">Source &#8599;</a>'
                if url.startswith('https://') else '—')
        body.append(
            f'<tr data-hp-result="{e(r.get("result", ""))}">'
            f'<td class="mono">{e(r.get("date_pt", ""))}</td>'
            f'<td><strong>{e(r.get("sport", ""))}</strong></td>'
            f'<td>{e(r.get("matchup", ""))}</td>'
            f'<td>{e(r.get("source", ""))}<div class="hp-sub">{e(r.get("notes", ""))}</div></td>'
            f'<td><strong>{e(r.get("pick", ""))}</strong></td>'
            f'<td class="mono">{_odds(r.get("decimal_odds", ""))}</td>'
            f'<td class="mono">{(f"{est:g}%" if est is not None else "—")}</td>'
            f'<td class="mono">{e(r.get("min_playable_odds", "") or "—")}</td>'
            f'<td>{e((r.get("result") or "pending").upper())}</td>'
            f'<td>{link}</td>'
            f'<td>{e(c["qiso"])}</td>'
            f'<td><span class="hp-badge {cls}">{e(c["badge"])}</span></td></tr>')
    return ('<div class="table-wrap sharp-table"><table id="hp-tracked"><thead><tr>'
            '<th>Date (PT)</th><th>Sport</th><th>Matchup</th><th>Source / Handicapper</th><th>Pick</th>'
            '<th>Decimal odds</th><th>Source est. prob</th><th>Min playable odds</th><th>Result</th>'
            '<th>Link</th><th>QISO pick (same market)</th><th>vs QISO</th></tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


HP_CSS = '''<style id="rcr-hp-css">
.hp-panel{margin:22px 0 6px;padding:16px 18px;position:relative;border:1px solid rgba(0,212,255,.55);
background:linear-gradient(180deg,rgba(0,140,255,.08),transparent 45%),rgba(5,10,18,.92);
box-shadow:inset 0 0 22px rgba(0,212,255,.07),0 0 14px rgba(0,140,255,.22);
clip-path:polygon(12px 0,100% 0,100% calc(100% - 12px),calc(100% - 12px) 100%,0 100%,0 12px)}
.hp-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.hp-title{margin:0 !important;font-family:'Orbitron',system-ui,sans-serif;letter-spacing:.12em;text-transform:uppercase;
background:linear-gradient(180deg,#ffffff,#bff4ff 35%,#00d4ff 70%,#7de8ff) !important;-webkit-background-clip:text !important;background-clip:text !important;color:transparent !important;
filter:drop-shadow(0 0 6px rgba(0,212,255,.7))}
.hp-count{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:.76rem;color:#dff8ff;padding:3px 10px;border:1px solid #00d4ff;box-shadow:0 0 8px rgba(0,212,255,.5)}
.hp-sub{display:block;color:#9fb8c8;font-size:.76rem;font-weight:400}
.hp-badge{display:inline-block;font-family:'Orbitron',system-ui,sans-serif;font-weight:800;font-size:.68rem;letter-spacing:.12em;padding:3px 10px;border:1px solid;white-space:nowrap}
.hp-badge.agree{color:#d9fff1;border-color:#00ffb3;box-shadow:0 0 8px rgba(0,255,179,.6);text-shadow:0 0 6px rgba(0,255,179,.8)}
.hp-badge.fade{color:#ffe1e6;border-color:#ff3355;box-shadow:0 0 8px rgba(255,51,85,.6);text-shadow:0 0 6px rgba(255,51,85,.8)}
.hp-badge.none{color:#c9d6e0;border-color:#6b7c8a}
.hp-form{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:10px;margin:10px 0}
.hp-form label{display:flex;flex-direction:column;gap:4px;font-family:'Rajdhani',system-ui,sans-serif;font-size:.74rem;letter-spacing:.1em;text-transform:uppercase;color:#9fe9ff}
.hp-form input,.hp-form select{background:#070c14;color:#e6fbff;border:1px solid rgba(0,212,255,.5);padding:7px 9px;font:inherit;font-size:.9rem;letter-spacing:0;text-transform:none}
.hp-form button,.hp-btn{cursor:pointer;align-self:end;padding:8px 14px;font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.7rem;letter-spacing:.12em;
color:#021018;background:linear-gradient(180deg,#bff4ff,#00d4ff);border:1px solid #7de8ff;box-shadow:0 0 10px rgba(0,212,255,.55)}
.hp-res{display:inline-flex;gap:4px;flex-wrap:wrap}
.hp-res button{cursor:pointer;font-size:.66rem;padding:3px 7px;font-family:'JetBrains Mono',monospace;color:#bfefff;background:rgba(0,40,70,.5);border:1px solid rgba(0,212,255,.45)}
.hp-res button.on.win{color:#02140e;background:#00ffb3;border-color:#00ffb3}
.hp-res button.on.loss{color:#fff;background:#ff3355;border-color:#ff3355}
.hp-res button.on.push,.hp-res button.on.pending{color:#021018;background:#ffe08a;border-color:#ffe08a}
.hp-del{cursor:pointer;background:none;border:1px solid rgba(255,51,85,.5);color:#ff8a9c;padding:2px 7px}
.hp-stance.agree{color:#7dffcf}.hp-stance.fade{color:#ff8a9c}
.hp-lb td.mono,.hp-log td.mono{font-family:'JetBrains Mono',ui-monospace,monospace}
@media (max-width:900px){.hp-form{grid-template-columns:repeat(2,minmax(0,1fr))}}
html[data-theme="light"] .hp-panel{background:#f4f9ff}
html[data-theme="light"] .hp-form input,html[data-theme="light"] .hp-form select{background:#fff;color:#0b1b2b}
</style>'''

HP_JS = r'''<script id="rcr-hp-js">
(function(){
  var KEY = 'rcr_sharp_handicapper_log_v1';
  var log = document.getElementById('hp-log'), lb = document.getElementById('hp-lb'), form = document.getElementById('hp-form');
  if (!log || !lb || !form) return;
  var RESULTS = ['pending', 'win', 'loss', 'push'];
  function load(){ try { var a = JSON.parse(localStorage.getItem(KEY) || '[]'); return Array.isArray(a) ? a : []; } catch(e){ return []; } }
  function save(a){ try { localStorage.setItem(KEY, JSON.stringify(a)); } catch(e){} }
  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function renderLog(){
    var a = load();
    if (!a.length) { log.innerHTML = '<tr><td colspan="8" class="sharp-note">No handicapper picks logged yet. Add one above &mdash; your log is saved in this browser only.</td></tr>'; return; }
    log.innerHTML = a.map(function(p){
      var res = p.result || 'pending';
      var btns = RESULTS.map(function(r){ return '<button type="button" class="' + r + (res === r ? ' on' : '') + '" data-hp-id="' + esc(p.id) + '" data-hp-r="' + r + '">' + r.toUpperCase() + '</button>'; }).join('');
      return '<tr><td class="mono">' + esc(p.date) + '</td><td><b>' + esc(p.name) + '</b></td><td>' + esc(p.sport) + '</td><td>' + esc(p.matchup) + '</td>' +
        '<td><b>' + esc(p.pick) + '</b></td><td class="hp-stance ' + (p.stance === 'agree' ? 'agree' : 'fade') + '">' + (p.stance === 'agree' ? 'AGREE' : 'FADE') + '</td>' +
        '<td><span class="hp-res">' + btns + '</span></td>' +
        '<td><button type="button" class="hp-del" data-hp-del="' + esc(p.id) + '" aria-label="Delete row">&#10005;</button></td></tr>';
    }).join('');
  }
  function renderLb(){
    var a = load(), by = {};
    a.forEach(function(p){
      var k = String(p.name || '').trim() || 'Unknown';
      var b = by[k.toLowerCase()] || (by[k.toLowerCase()] = { name: k, n: 0, w: 0, l: 0, p: 0, pend: 0, agree: 0, fade: 0 });
      b.n++;
      if (p.result === 'win') b.w++; else if (p.result === 'loss') b.l++; else if (p.result === 'push') b.p++; else b.pend++;
      if (p.stance === 'agree') b.agree++; else b.fade++;
    });
    var list = Object.keys(by).map(function(k){ return by[k]; }).sort(function(x, y){
      var px = (x.w + x.l) ? x.w / (x.w + x.l) : -1, py = (y.w + y.l) ? y.w / (y.w + y.l) : -1;
      return py - px || y.w - x.w || x.name.localeCompare(y.name);
    });
    if (!list.length) { lb.innerHTML = '<tr><td colspan="7" class="sharp-note">Leaderboard is empty (0&ndash;0) until you log handicapper picks.</td></tr>'; return; }
    lb.innerHTML = list.map(function(b, i){
      var pct = (b.w + b.l) ? (100 * b.w / (b.w + b.l)).toFixed(1) + '%' : '\u2014';
      return '<tr><td class="mono">' + (i + 1) + '</td><td><b>' + esc(b.name) + '</b></td><td class="mono">' + b.w + '\u2013' + b.l + (b.p ? '\u2013' + b.p : '') + '</td>' +
        '<td class="mono">' + pct + '</td><td class="mono">' + b.pend + '</td><td class="mono">' + b.agree + ' / ' + b.fade + '</td><td class="mono">' + b.n + '</td></tr>';
    }).join('');
  }
  function renderAll(){ renderLog(); renderLb(); }
  form.addEventListener('submit', function(e){
    e.preventDefault();
    var f = function(n){ var el = form.elements[n]; return el ? String(el.value || '').trim() : ''; };
    if (!f('name') || !f('pick')) return;
    var a = load();
    a.push({ id: Date.now().toString(36) + Math.random().toString(36).slice(2, 7), date: new Date().toISOString().slice(0, 10),
      name: f('name'), sport: f('sport') || 'ALL', matchup: f('matchup'), pick: f('pick'),
      stance: f('stance') === 'fade' ? 'fade' : 'agree', result: RESULTS.indexOf(f('result')) >= 0 ? f('result') : 'pending' });
    save(a); form.reset(); renderAll();
  });
  document.addEventListener('click', function(e){
    var t = e.target.closest ? e.target.closest('button') : null; if (!t) return;
    if (t.dataset && t.dataset.hpR) {
      var a = load(); a.forEach(function(p){ if (p.id === t.dataset.hpId) p.result = t.dataset.hpR; });
      save(a); renderAll();
    } else if (t.dataset && t.dataset.hpDel) {
      save(load().filter(function(p){ return p.id !== t.dataset.hpDel; })); renderAll();
    }
  });
  window.addEventListener('storage', function(e){ if (e.key === KEY) renderAll(); });
  renderAll();
})();
</script>'''


def handicapper_panel_html(csv_path: Path = EXTERNAL_CSV, picks_dir: Path = PICKS_DIR) -> str:
    rows = load_external_handicappers(csv_path)
    games = qiso_games(picks_dir)
    badges = [compare(r, games)['badge'] for r in rows]
    sources = sorted({(r.get('source') or '').strip() for r in rows if (r.get('source') or '').strip()})
    dates = sorted({(r.get('date_pt') or '').strip() for r in rows if (r.get('date_pt') or '').strip()})
    n_ag, n_fd = badges.count('AGREE'), badges.count('FADE')
    return (
        HP_CSS +
        '<section class="hp-panel" id="sharp-handicappers" aria-label="Sharp Handicapper Picks">'
        '<div class="hp-head"><span class="sharp-bolt" aria-hidden="true">&#127919;</span>'
        '<h2 class="hp-title">Sharp Handicapper Picks</h2>'
        f'<span class="hp-count">{len(rows)} tracked pick{"s" if len(rows) != 1 else ""}</span>'
        f'<span class="hp-count">{n_ag} AGREE &middot; {n_fd} FADE &middot; {badges.count("NO MATCH")} NO MATCH vs QISO</span></div>'
        '<h3 class="sharp-sub">Tracked External Handicapper Picks'
        + (f' <span class="sharp-tag alt">{html.escape(", ".join(sources))}</span>' if sources else '') + '</h3>'
        '<p class="sharp-note">Real published editorial picks only'
        + (f' (tracked {html.escape(", ".join(dates))})' if dates else '') +
        ', loaded from <code>data/external_handicappers.csv</code>. The vs QISO badge compares each pick with QISO\'s own '
        'pick for the same game and market: spread picks vs QISO\'s spread lean, totals vs QISO\'s over/under pick, '
        'moneylines vs QISO\'s winner pick.</p>'
        + tracked_rows_html(rows, games) +
        '<h3 class="sharp-sub">Sharp Handicapper Log &amp; Leaderboard <span class="sharp-tag">Saved in this browser</span></h3>'
        '<form class="hp-form" id="hp-form" autocomplete="off">'
        '<label>Handicapper Name<input name="name" required maxlength="60" placeholder="e.g. handicapper you follow"></label>'
        '<label>Sport<select name="sport"><option>NCAAF</option><option>NFL</option><option>CBB</option><option>NBA</option>'
        '<option>NHL</option><option>EPL</option><option>MLB</option><option>Other</option></select></label>'
        '<label>Matchup<input name="matchup" maxlength="90" placeholder="Away vs Home"></label>'
        '<label>Pick<input name="pick" required maxlength="60" placeholder="e.g. Team +3.5"></label>'
        '<label>QISO Stance<select name="stance"><option value="agree">AGREE</option><option value="fade">FADE</option></select></label>'
        '<label>Result<select name="result"><option value="pending">Pending</option><option value="win">Win</option>'
        '<option value="loss">Loss</option><option value="push">Push</option></select></label>'
        '<button type="submit">+ ADD PICK</button></form>'
        '<div class="table-wrap sharp-table"><table class="hp-log" id="hp-log-table"><thead><tr><th>Logged</th><th>Handicapper</th>'
        '<th>Sport</th><th>Matchup</th><th>Pick</th><th>QISO Stance</th><th>Result (tap to change)</th><th></th></tr></thead>'
        '<tbody id="hp-log"></tbody></table></div>'
        '<h3 class="sharp-sub">Handicapper W&ndash;L Leaderboard</h3>'
        '<div class="table-wrap sharp-table"><table class="hp-lb"><thead><tr><th>#</th><th>Handicapper</th><th>W&ndash;L</th>'
        '<th>Win %</th><th>Pending</th><th>AGREE / FADE</th><th>Logged</th></tr></thead><tbody id="hp-lb"></tbody></table></div>'
        '<p class="sharp-note">Leaderboard counts only rows you log here (starts 0&ndash;0). '
        'Research &amp; tracking only &mdash; not betting advice.</p>'
        '</section>' + HP_JS
    )
