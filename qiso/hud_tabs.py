"""NB-29: /daily sport folder tabs + day sub-tabs, applied at serve time to the stored live board.

- Adds data-date (game date in Pacific time, from the picks CSV start_pt) to each upcoming row.
- Replaces the old league pill row with glowing HUD sport folder tabs (with counts) and a
  Top Picks Only toggle, plus day sub-tabs: Today's Games / Tomorrow's Games / All Upcoming.
- Reads ?sport=CFB|CBB|NFL|NBA|NHL|EPL|ALL on load (homepage sport folder buttons link here).
- Hides unlined / non-D1 rows from the main Upcoming table by default (they stay in the DOM and in
  the collapsed "Unlined / Non-D1 games" folder); a small toggle can show them in the table.
"""
from __future__ import annotations

import csv
import html
import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
PICKS_DIR = ROOT / 'reports/daily/picks'

SPORTS = [
    ('CFB', 'College Football'),
    ('CBB', 'College Basketball'),
    ('NFL', 'NFL'),
    ('NBA', 'NBA'),
    ('NHL', 'NHL'),
    ('EPL', 'EPL'),
    ('ALL', 'All Sports'),
]

_SLATE_RE = re.compile(r'Slate date:\s*(\d{4}-\d{2}-\d{2})')
_CONTROLS_RE = re.compile(r'<div class="controls">.*?</div>', re.S)
_ROW_RE = re.compile(
    r'<tr data-league="(?P<lg>[^"]+)"(?P<attrs>[^>]*)>\s*<td><strong>[^<]*</strong></td>\s*<td>(?P<game>.*?)</td>',
    re.S,
)


def _norm(s: str) -> str:
    s = html.unescape(re.sub(r'<[^>]+>', '', s or ''))
    return re.sub(r'\s+', ' ', s).strip().lower()


def game_dates(picks_dir: Path = PICKS_DIR) -> Dict[str, str]:
    """Map '<LG>|<away> @ <home>' -> 'YYYY-MM-DD' (start_pt is already Pacific time)."""
    out: Dict[str, str] = {}
    csvs = sorted(Path(picks_dir).glob('picks-2026-*.csv'))
    if not csvs:
        return out
    try:
        with open(csvs[-1], newline='', encoding='utf-8') as fh:
            for r in csv.DictReader(fh):
                sp = str(r.get('sport', '')).upper()
                lg = 'EPL' if sp == 'SOCCER' else sp
                d = str(r.get('start_pt', '') or '')[:10]
                if re.match(r'\d{4}-\d{2}-\d{2}$', d):
                    out[f"{lg}|{_norm(r.get('away', ''))} @ {_norm(r.get('home', ''))}"] = d
    except Exception:
        return {}
    return out


def _annotate_rows(doc: str, dates: Dict[str, str], slate: str) -> str:
    start = doc.find('id="upcoming-table"')
    if start < 0:
        return doc
    end = doc.find('</table>', start)
    table = doc[start:end]

    def sub(m):
        if 'data-date=' in m.group('attrs'):
            return m.group(0)
        game = re.sub(r'<span class="badge unlined">.*?</span>', '', m.group('game'), flags=re.S)
        key = f"{m.group('lg')}|{_norm(game)}"
        d = dates.get(key, slate)
        return m.group(0).replace('<tr data-league="%s"' % m.group('lg'), '<tr data-league="%s" data-date="%s"' % (m.group('lg'), d), 1)

    return doc[:start] + _ROW_RE.sub(sub, table) + doc[end:]


def _tabs_html(slate: str) -> str:
    try:
        tmr = (date.fromisoformat(slate) + timedelta(days=1)).isoformat()
    except ValueError:
        tmr = ''
    sport_btns = ''.join(
        f'<button type="button" class="sport-tab" role="tab" data-sport="{k}" onclick="qisoSport(\'{k}\')">'
        f'<span class="sport-tab-name">{html.escape(label)}</span> <span class="sport-tab-count" data-count-sport="{k}">0</span></button>'
        for k, label in SPORTS
    )
    return (
        f'<div class="controls qiso-tabs" id="qiso-tabs" data-slate="{html.escape(slate)}" data-tomorrow="{tmr}">'
        '<div class="sport-tabs" role="tablist" aria-label="Sport folders">' + sport_btns +
        '<button type="button" class="sport-tab sharp-tab" role="tab" data-sport="SHARP" onclick="qisoSport(\'SHARP\')">'
        '<span class="sport-tab-name">&#9889; Sharp Action</span> <span class="sport-tab-count" data-count-sport="SHARP">0</span></button>'
        '<button type="button" class="pill top-toggle" id="top-toggle" onclick="toggleTop(this)">Top Picks Only</button>'
        '</div>'
        '<div class="day-tabs" role="tablist" aria-label="Day folders">'
        '<button type="button" class="day-tab" data-day="today" onclick="qisoDay(\'today\')">Today\'s Games <span class="day-count" data-count-day="today">0</span></button>'
        '<button type="button" class="day-tab" data-day="tomorrow" onclick="qisoDay(\'tomorrow\')">Tomorrow\'s Games <span class="day-count" data-count-day="tomorrow">0</span></button>'
        '<button type="button" class="day-tab" data-day="all" onclick="qisoDay(\'all\')">All Upcoming <span class="day-count" data-count-day="all">0</span></button>'
        '<label class="unlined-toggle"><input type="checkbox" id="show-unlined" onchange="filterRows()"> Show unlined / non-D1 in table</label>'
        '</div>'
        '<input id="search" type="text" placeholder="Search team or matchup..." oninput="filterRows()" />'
        '</div>'
    )


TABS_JS = r'''<script id="qiso-tabs-js">
(function(){
  var box = document.getElementById('qiso-tabs');
  if (!box) return;
  var slate = box.dataset.slate || '';
  var tomorrow = box.dataset.tomorrow || '';
  var sport = 'ALL', day = 'all', topOnly = false;
  function rows(){ return Array.prototype.slice.call(document.querySelectorAll('#upcoming-table tbody tr[data-league]')); }
  function showUnlined(){ var c = document.getElementById('show-unlined'); return !!(c && c.checked); }
  function baseRows(sp){
    var su = showUnlined();
    return rows().filter(function(tr){
      if (!su && tr.dataset.unlined === '1') return false;
      if (topOnly && tr.dataset.top !== '1') return false;
      return sp === 'ALL' || tr.dataset.league === sp;
    });
  }
  function dayOf(tr){
    var d = tr.dataset.date || slate;
    if (d === slate) return 'today';
    if (d === tomorrow) return 'tomorrow';
    return 'later';
  }
  function sharpCount(){
    var panel = document.getElementById('sharp-panel');
    var n = panel ? panel.querySelectorAll('.sharp-gap').length : 0;
    var tb = document.querySelector('#sharp-active-table tbody');
    return n + (tb ? tb.children.length : 0);
  }
  function sharpMode(on){
    document.body.classList.toggle('sharp-mode', on);
    var panel = document.getElementById('sharp-panel');
    if (panel) panel.hidden = !on;
    var tw = document.getElementById('upcoming-table');
    if (tw && tw.parentElement) tw.parentElement.style.display = on ? 'none' : '';
  }
  function fillActive(){
    var tb = document.querySelector('#sharp-active-table tbody');
    if (!tb || tb.children.length) return;
    var n = 0;
    rows().forEach(function(tr){
      if (tr.dataset.unlined === '1' || !tr.querySelector('.spread-badge.active')) return;
      var tds = tr.children;
      var out = document.createElement('tr');
      out.innerHTML = '<td>' + tds[0].innerHTML + '</td><td>' + tds[1].innerHTML + '</td><td>' + tds[2].innerHTML + '</td><td>' + (tds[4] ? tds[4].innerHTML : '') + '</td>';
      tb.appendChild(out); n++;
    });
    var none = document.getElementById('sharp-active-none');
    if (none) none.hidden = n > 0;
    var at = document.getElementById('sharp-active-table');
    if (at && n === 0) at.parentElement.style.display = 'none';
  }
  function counts(){
    document.querySelectorAll('.sport-tab').forEach(function(b){
      var n = b.dataset.sport === 'SHARP' ? sharpCount() : baseRows(b.dataset.sport).length;
      var c = b.querySelector('.sport-tab-count'); if (c) c.textContent = n;
    });
    var rs = baseRows(sport), t = 0, m = 0;
    rs.forEach(function(tr){ var k = dayOf(tr); if (k === 'today') t++; else if (k === 'tomorrow') m++; });
    [['today', t], ['tomorrow', m], ['all', rs.length]].forEach(function(p){
      var el = box.querySelector('[data-count-day="' + p[0] + '"]'); if (el) el.textContent = p[1];
    });
    return {today: t, tomorrow: m, all: rs.length};
  }
  function defaultDay(){ var c = counts(); return c.today > 0 ? 'today' : 'all'; }
  window.filterRows = function(){
    fillActive();
    sharpMode(sport === 'SHARP');
    counts();
    if (sport === 'SHARP') {
      document.querySelectorAll('.sport-tab').forEach(function(b){
        var on = b.dataset.sport === sport; b.classList.toggle('active', on); b.setAttribute('aria-selected', on ? 'true' : 'false');
      });
      return;
    }
    var s = document.getElementById('search');
    var q = (s ? s.value : '').toLowerCase();
    var su = showUnlined();
    rows().forEach(function(tr){
      var unlinedOk = su || tr.dataset.unlined !== '1';
      var lgOk = sport === 'ALL' || tr.dataset.league === sport;
      var topOk = !topOnly || tr.dataset.top === '1';
      var dayOk = day === 'all' || dayOf(tr) === day;
      var qOk = !q || tr.textContent.toLowerCase().includes(q);
      tr.style.display = (unlinedOk && lgOk && topOk && dayOk && qOk) ? '' : 'none';
    });
    var empty = document.getElementById('qiso-empty');
    if (empty) {
      var vis = rows().some(function(tr){ return tr.style.display !== 'none'; });
      empty.style.display = vis ? 'none' : '';
    }
    document.querySelectorAll('.day-tab').forEach(function(b){ b.classList.toggle('active', b.dataset.day === day); });
    document.querySelectorAll('.sport-tab').forEach(function(b){
      var on = b.dataset.sport === sport; b.classList.toggle('active', on); b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
  };
  window.qisoSport = function(sp){ sport = sp || 'ALL'; day = defaultDay(); window.filterRows(); };
  window.qisoDay = function(d){ day = d; window.filterRows(); };
  window.setLeague = function(lg){ window.qisoSport(lg); };
  window.toggleTop = function(btn){ topOnly = !topOnly; btn.classList.toggle('active', topOnly); day = defaultDay(); window.filterRows(); };
  var want = '';
  try { want = (new URLSearchParams(window.location.search).get('sport') || '').toUpperCase(); } catch (e) {}
  if (want === 'SOCCER') want = 'EPL';
  if (want === 'HOCKEY') want = 'NHL';
  if (['CFB','CBB','NFL','NBA','NHL','EPL','ALL','SHARP'].indexOf(want) >= 0) sport = want;
  day = defaultDay();
  window.filterRows();
  // NB-30: arriving from a homepage sport folder (/daily?sport=CFB ...) lands straight on that sport's games.
  if (want && want !== 'ALL' && sport === want) {
    var scrollToFolder = function(){
      var target = document.getElementById('qiso-tabs') || document.getElementById('upcoming-table');
      var h = null, hs = document.querySelectorAll('h2');
      for (var i = 0; i < hs.length; i++) { if (hs[i].textContent.trim() === 'Upcoming Games') { h = hs[i]; break; } }
      target = h || target;
      if (!target) return;
      var reduce = false;
      try { reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) {}
      target.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
    };
    if (document.readyState === 'complete') setTimeout(scrollToFolder, 150);
    else window.addEventListener('load', function(){ setTimeout(scrollToFolder, 150); });
  }
})();
</script>'''


TABS_CSS = '''<style id="qiso-tabs-css">
.qiso-tabs{display:flex !important;flex-direction:column;gap:10px;align-items:stretch !important;margin:14px 0 !important}
.sport-tabs,.day-tabs{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.sport-tab,.day-tab{position:relative;cursor:pointer;border:none;font-family:'Orbitron',system-ui,sans-serif;font-weight:700;
letter-spacing:.1em;text-transform:uppercase;color:#d6f7ff;padding:11px 20px 10px;
background:linear-gradient(180deg,rgba(0,212,255,.14),rgba(4,12,20,.92));
clip-path:polygon(12px 0,100% 0,calc(100% - 12px) 100%,0 100%);
box-shadow:inset 0 0 0 1.5px #00d4ff,inset 0 0 12px rgba(0,212,255,.18),0 0 8px rgba(0,212,255,.35);
text-shadow:0 0 6px rgba(0,212,255,.7);font-size:.74rem;transition:all .15s}
.sport-tab:hover,.day-tab:hover{box-shadow:inset 0 0 0 1.5px #7fe9ff,0 0 14px rgba(0,212,255,.6)}
.sport-tab-count,.day-count{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:.72rem;margin-left:6px;
padding:1px 7px;border:1px solid currentColor;display:inline-block}
.sport-tab.active{color:#0a0c10 !important;background:linear-gradient(180deg,#fff6cf,#ffb800 45%,#d4892a) !important;
box-shadow:inset 0 0 0 1.5px #fff6cf,0 0 12px rgba(255,184,0,.85),0 0 26px rgba(255,184,0,.35) !important;text-shadow:none !important}
.day-tab{font-size:.68rem;padding:8px 16px 7px;color:#ffe9b0;
background:linear-gradient(180deg,rgba(255,184,0,.12),rgba(14,10,4,.92));
box-shadow:inset 0 0 0 1.5px rgba(255,184,0,.85),inset 0 0 10px rgba(255,184,0,.15),0 0 7px rgba(255,184,0,.3);
text-shadow:0 0 6px rgba(255,184,0,.7)}
.day-tab.active{color:#021018 !important;background:linear-gradient(180deg,#d6f7ff,#00d4ff 50%,#0090c8) !important;
box-shadow:inset 0 0 0 1.5px #d6f7ff,0 0 12px rgba(0,212,255,.9),0 0 24px rgba(0,212,255,.35) !important;text-shadow:none !important}
.qiso-tabs #top-toggle{margin-left:auto}
.qiso-tabs #search{max-width:420px}
.unlined-toggle{font-family:'Rajdhani',system-ui,sans-serif;font-size:.86rem;color:#9fe9ff;letter-spacing:.04em;margin-left:auto;cursor:pointer}
.unlined-toggle input{accent-color:#00d4ff}
#qiso-empty td{text-align:center;color:#9fe9ff;padding:18px !important}
@media (max-width:640px){.qiso-tabs #top-toggle,.unlined-toggle{margin-left:0}.sport-tab{padding:9px 14px 8px;font-size:.66rem}}
</style>'''


def apply_daily_tabs(doc: str, picks_dir: Path = PICKS_DIR) -> str:
    """Add sport folder tabs + day sub-tabs to the /daily live board. Idempotent; no-op on other pages."""
    if 'id="upcoming-table"' not in doc or 'id="qiso-tabs"' in doc:
        return doc
    m = _SLATE_RE.search(doc)
    slate = m.group(1) if m else ''
    doc = _annotate_rows(doc, game_dates(picks_dir), slate)
    doc = _CONTROLS_RE.sub(lambda _m: _tabs_html(slate), doc, count=1)
    anchor = '<div class="table-wrap"><table id="upcoming-table">'
    if anchor in doc and 'id="sharp-panel"' not in doc:
        doc = doc.replace(anchor, sharp_panel_html(picks_dir) + '\n' + anchor, 1)
    i = doc.find('id="upcoming-table"')
    j = doc.find('</tbody>', i)
    if j > 0:
        doc = doc[:j] + '<tr id="qiso-empty" style="display:none"><td colspan="9">No games in this folder yet - try All Upcoming.</td></tr>' + doc[j:]
    if '</head>' in doc:
        doc = doc.replace('</head>', TABS_CSS + SHARP_CSS + '</head>', 1)
    if '</body>' in doc:
        doc = doc.replace('</body>', TABS_JS + '</body>', 1)
    else:
        doc += TABS_JS
    return doc


HOME_SPORTS = [
    ('CFB', 'College Football'),
    ('CBB', 'College Basketball'),
    ('NFL', 'NFL'),
    ('NBA', 'NBA'),
    ('NHL', 'Hockey'),
    ('EPL', 'Soccer'),
    ('SHARP', '\u26a1 Sharp Action'),
]

HOME_CSS = '''<style id="qiso-home-sports-css">
.home-sports{margin:0 0 22px;padding:16px 18px 18px;position:relative;background:rgba(8,12,18,.88);
clip-path:polygon(14px 0,100% 0,100% calc(100% - 14px),calc(100% - 14px) 100%,0 100%,0 14px);
border:1px solid rgba(255,196,92,.85);
box-shadow:0 0 0 1px rgba(0,212,255,.22),0 0 14px rgba(240,184,73,.22),inset 0 0 0 1px rgba(0,212,255,.14),0 12px 32px rgba(0,0,0,.6)}
.home-sports-title{font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.78rem;letter-spacing:.22em;
text-transform:uppercase;color:#9fe9ff;margin:0 0 12px;text-shadow:0 0 8px rgba(0,212,255,.7)}
.home-sports-row{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:10px}
.home-sport-btn{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;text-decoration:none;
padding:14px 8px 12px;font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.74rem;letter-spacing:.08em;
text-transform:uppercase;color:#ffe9b0;text-align:center;
background:linear-gradient(180deg,rgba(255,184,0,.12),rgba(10,12,16,.94));
clip-path:polygon(10px 0,100% 0,100% calc(100% - 10px),calc(100% - 10px) 100%,0 100%,0 10px);
box-shadow:inset 0 0 0 1.5px rgba(255,184,0,.9),inset 0 0 12px rgba(255,184,0,.14),0 0 8px rgba(255,184,0,.35);
text-shadow:0 0 6px rgba(255,184,0,.7);transition:all .15s}
.home-sport-btn .hs-code{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:.7rem;color:#d6f7ff;
border:1px solid #00d4ff;padding:0 7px;box-shadow:0 0 6px rgba(0,212,255,.6),inset 0 0 6px rgba(0,212,255,.2);text-shadow:0 0 6px rgba(0,212,255,.8)}
.home-sport-btn:hover{color:#0a0c10;background:linear-gradient(180deg,#fff6cf,#ffb800 45%,#d4892a);text-shadow:none;
box-shadow:inset 0 0 0 1.5px #fff6cf,0 0 14px rgba(255,184,0,.9),0 0 28px rgba(255,184,0,.4)}
.home-sport-btn:hover .hs-code{color:#0a0c10;border-color:#0a0c10;text-shadow:none}
@media (max-width:760px){.home-sports-row{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media (max-width:420px){.home-sports-row{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>'''


def home_sport_buttons_html() -> str:
    btns = ''.join(
        f'<a class="home-sport-btn" href="/daily?sport={k}"><span>{html.escape(label)}</span><span class="hs-code">{k}</span></a>'
        for k, label in HOME_SPORTS if k != 'SHARP'
    )
    from qiso.simulator import CHIP_SVG
    from qiso import extras as X
    tools = (
        f'<a class="tool-tab" href="/simulator"><span class="tool-icon chip" aria-hidden="true">{CHIP_SVG}</span><span>QISO Simulator</span></a>'
        '<a class="tool-tab" href="/daily?sport=SHARP"><span class="tool-icon" aria-hidden="true">' + X.ICON_SHARP + '</span><span>Sharp Action</span></a>'
        '<a class="tool-tab" href="#clv-tracker"><span class="tool-icon" aria-hidden="true">' + X.ICON_CLV + '</span><span>CLV Tracker</span></a>'
        '<a class="tool-tab" href="/daily/report"><span class="tool-icon" aria-hidden="true">' + X.ICON_REPORT + '</span><span>Full Model Report</span></a>'
        '<a class="tool-tab" href="/bankroll"><span class="tool-icon" aria-hidden="true">' + X.ICON_BANKROLL + '</span><span>Bankroll</span></a>'
        '<a class="tool-tab" href="/lab"><span class="tool-icon" aria-hidden="true">' + X.ICON_LAB + '</span><span>Model Lab</span></a>'
        '<a class="tool-tab" href="/history"><span class="tool-icon" aria-hidden="true">' + X.ICON_HISTORY + '</span><span>History</span></a>'
        '<a class="tool-tab pros-glow" href="/pros-picks"><span class="tool-icon" aria-hidden="true">&#9733;</span><span>Pros Picks</span></a>'
        '<a class="tool-tab" href="/opening-lines"><span class="tool-icon" aria-hidden="true">&#128200;</span><span>Opening Lines</span></a>'
        '<a class="tool-tab" href="/versus"><span class="tool-icon" aria-hidden="true">' + X.ICON_VERSUS + '</span><span>Human vs Model</span></a>'
        '<a class="tool-tab" href="/record"><span class="tool-icon" aria-hidden="true">' + X.ICON_RECORD + '</span><span>Win-Loss</span></a>'
    )
    return ('<nav class="home-sports" id="home-sports" aria-label="Sport folders">'
            '<div class="home-sports-title">Games &middot; Sport Folders</div>'
            f'<div class="home-sports-row">{btns}</div></nav>'
            '<nav class="home-tools" id="home-tools" aria-label="QISO tools">'
            '<div class="home-tools-title">QISO Tools &middot; Predictive Intelligence</div>'
            f'<div class="home-tools-row">{tools}</div>' + X.RAIL_EXTRAS_HTML + '</nav>')


def inject_home_sports(doc: str) -> str:
    if 'id="home-sports"' in doc or 'id="first-screen"' not in doc:
        return doc
    if '</head>' in doc:
        doc = doc.replace('</head>', HOME_CSS + SHARP_CSS + TOOLS_CSS + '</head>', 1)
    anchor = '<section class="first-screen"'
    return doc.replace(anchor, home_sport_buttons_html() + '\n' + anchor, 1)


# ---------------------------------------------------------------- SHARP ACTION (real data only)
ALERTS_PATH = ROOT / 'logs/line_shop_alerts.json'
DK_KALSHI_GAP_PTS = 1.5   # line-shop config gap_threshold 0.015 = 1.5 pts
MODEL_EDGE_MIN = 0.05    # model probability at least 5 pts above market implied


def _sharp_data(picks_dir: Path = PICKS_DIR) -> Dict[str, Any]:
    """Collect real sharp-market signals: DraftKings vs Kalshi main-line gaps (>= 1.5 pts, devigged),
    plus model-vs-market edges from the picks CSV. Nothing is invented; missing files -> empty."""
    splits: List[Dict[str, Any]] = []
    slate = ''
    try:
        d = json.loads(ALERTS_PATH.read_text(encoding='utf-8'))
        slate = str(d.get('slate_date', ''))
        best: Dict[Any, Dict[str, Any]] = {}
        for m in d.get('misprices', []) or []:
            b = m.get('books') or {}
            if 'draftkings' not in b or 'kalshi' not in b or not m.get('main_line'):
                continue
            try:
                dk = float(b['draftkings']['devigged_pct'])
                ka = float(b['kalshi']['devigged_pct'])
            except (KeyError, TypeError, ValueError):
                continue
            gap = abs(dk - ka)
            if gap < DK_KALSHI_GAP_PTS:
                continue
            try:
                lk = abs(float(m.get('line')))
            except (TypeError, ValueError):
                lk = None
            key = (m.get('event_id'), m.get('market'), lk)
            row = {
                'sport': ('EPL' if str(m.get('sport', '')).lower() == 'soccer' else str(m.get('sport', '')).upper()),
                'game': str(m.get('game', '')).replace(' at ', ' @ '),
                'market': str(m.get('market', '')),
                'pick': str(m.get('pick', '')),
                'dk': str(b['draftkings'].get('price', '')),
                'kalshi': str(b['kalshi'].get('price', '')),
                'gap': gap,
                'model_pct': m.get('model_pct'),
                'actionable': bool(m.get('actionable')),
            }
            # keep one side per market/line: prefer the side whose model clears vig, else larger model pct
            prev = best.get(key)
            if prev is None or (row['actionable'], row['model_pct'] or 0) > (prev['actionable'], prev['model_pct'] or 0):
                best[key] = row
        splits = sorted(best.values(), key=lambda r: r['gap'], reverse=True)
    except Exception:
        splits = []

    edges: List[Dict[str, Any]] = []
    try:
        csvs = sorted(Path(picks_dir).glob('picks-2026-*.csv'))
        if csvs:
            with open(csvs[-1], newline='', encoding='utf-8') as fh:
                for r in csv.DictReader(fh):
                    if str(r.get('game_state', 'pre')).lower() in ('post', 'final'):
                        continue
                    try:
                        from qiso.adjusted_edges import market_edge
                        adjusted = market_edge(r, picks_dir=Path(picks_dir))
                        if r.get('raw_pick_prob') not in (None, ''):
                            if adjusted is None:
                                continue
                            e = adjusted
                        else:
                            e = float(r.get('model_minus_market'))
                    except (TypeError, ValueError):
                        continue
                    if e >= MODEL_EDGE_MIN:
                        sp = str(r.get('sport', '')).upper()
                        edges.append({
                            'sport': 'EPL' if sp == 'SOCCER' else sp,
                            'game': f"{r.get('away', '')} @ {r.get('home', '')}",
                            'pick': str(r.get('pick', '')),
                            'edge': e,
                            'prob': r.get('pick_prob'),
                        })
        edges.sort(key=lambda r: r['edge'], reverse=True)
    except Exception:
        edges = []
    return {'splits': splits, 'edges': edges, 'slate': slate}


def _pct(v: Any) -> str:
    try:
        return f"{float(v):.1f}%"
    except (TypeError, ValueError):
        return '—'


def sharp_panel_html(picks_dir: Path = PICKS_DIR) -> str:
    data = _sharp_data(picks_dir)
    splits, edges = data['splits'], data['edges']
    e = html.escape
    badge = lambda actionable: '<span class="badge high">Model agrees</span>' if actionable else '<span class="badge low">Model does not clear vig</span>'
    parts = ['<section class="sharp-panel" id="sharp-panel" hidden aria-label="Sharp Action">',
             '<div class="sharp-head"><span class="sharp-bolt" aria-hidden="true">&#9889;</span>'
             '<h2 class="sharp-title">Sharp Action</h2>'
             f'<span class="sharp-count">{len(splits)} DK vs Kalshi split{"s" if len(splits) != 1 else ""}</span></div>',
             '<p class="sharp-note">Real market data only: DraftKings vs Kalshi main-line gaps of '
             f'{DK_KALSHI_GAP_PTS:.1f}+ pts (after removing vig) from the QISO line-shop scan'
             + (f' for slate {e(data["slate"])}' if data['slate'] else '') +
             ', active-signal spreads, and QISO model-vs-market edges. No ticket or handle percentages are shown.</p>']
    if splits:
        rows = ''.join(
            f'<tr><td><strong>{e(r["sport"])}</strong></td><td>{e(r["game"])}</td>'
            f'<td>{e(r["market"].title())}</td><td><strong>{e(r["pick"])}</strong></td>'
            f'<td class="mono">{e(r["dk"])}</td><td class="mono">{e(r["kalshi"])}</td>'
            f'<td><span class="sharp-gap">{r["gap"]:.1f} pts</span></td>'
            f'<td class="mono">{_pct(r["model_pct"])}</td>'
            f'<td>{badge(r["actionable"])}</td></tr>'
            for r in splits)
        parts.append('<h3 class="sharp-sub">DraftKings vs Kalshi splits</h3><div class="table-wrap sharp-table"><table>'
                     '<thead><tr><th>League</th><th>Game</th><th>Market</th><th>Side</th><th>DraftKings</th><th>Kalshi</th>'
                     '<th>DK/Kalshi gap</th><th>QISO model</th><th>Model check</th></tr></thead>'
                     f'<tbody>{rows}</tbody></table></div>')
    else:
        parts.append('<div class="sharp-empty">No major DraftKings vs. Kalshi sharp splits detected on today\'s slate yet '
                     '&mdash; games appear here automatically when live sharp-book divergence or active spread signals trigger.</div>')
    parts.append('<h3 class="sharp-sub">Active-signal spreads <span class="sharp-tag">Active signal</span></h3>'
                 '<div class="table-wrap sharp-table"><table id="sharp-active-table"><thead><tr><th>League</th><th>Matchup</th>'
                 '<th>Pick</th><th>Spread</th></tr></thead><tbody></tbody></table></div>'
                 '<p class="sharp-note" id="sharp-active-none" hidden>No active-signal spreads on today\'s slate.</p>')
    if edges:
        rows = ''.join(
            f'<tr><td><strong>{e(r["sport"])}</strong></td><td>{e(r["game"])}</td><td><strong>{e(r["pick"])}</strong></td>'
            f'<td class="mono">{_pct(r["prob"])}</td><td><span class="sharp-edge">+{r["edge"] * 100:.1f} pts</span></td></tr>'
            for r in edges)
        parts.append('<h3 class="sharp-sub">Model vs market edge <span class="sharp-tag alt">Real model/market edge</span></h3>'
                     '<div class="table-wrap sharp-table"><table><thead><tr><th>League</th><th>Game</th><th>Pick</th>'
                     '<th>Model win prob</th><th>Model minus market</th></tr></thead>'
                     f'<tbody>{rows}</tbody></table></div>')
    try:  # NB-33 Public Side & Fade the Public (Week 15) panel
        from qiso.public_splits import public_side_panel_html
        parts.append(public_side_panel_html(picks_dir=picks_dir))
    except Exception:
        pass
    try:  # NB-32 Sharp Handicapper Picks panel (tracked external picks + personal log)
        from qiso.handicappers import handicapper_panel_html
        parts.append(handicapper_panel_html(picks_dir=picks_dir))
    except Exception:
        pass
    parts.append('</section>')
    return ''.join(parts)


SHARP_CSS = '''<style id="qiso-sharp-css">
.sport-tab.sharp-tab,.home-sport-btn.sharp-btn{position:relative;color:#d9fff1 !important;
background:linear-gradient(180deg,rgba(0,255,170,.20),rgba(0,40,50,.92) 55%,rgba(0,20,30,.95)) !important;
box-shadow:inset 0 0 0 1.5px #00ffb3,inset 0 0 14px rgba(0,212,255,.35),0 0 10px rgba(0,255,179,.75),0 0 26px rgba(0,212,255,.35) !important;
text-shadow:0 0 8px rgba(0,255,179,.9) !important;animation:sharp-pulse 2.4s ease-in-out infinite}
.sport-tab.sharp-tab::after,.home-sport-btn.sharp-btn::after{content:"";position:absolute;inset:0;pointer-events:none;
background:linear-gradient(110deg,transparent 30%,rgba(255,255,255,.28) 50%,transparent 70%);
background-size:250% 100%;animation:sharp-shimmer 3.2s linear infinite}
@keyframes sharp-pulse{0%,100%{filter:brightness(1)}50%{filter:brightness(1.25)}}
@keyframes sharp-shimmer{0%{background-position:120% 0}100%{background-position:-120% 0}}
.sport-tab.sharp-tab.active{color:#02140e !important;background:linear-gradient(180deg,#d9fff1,#00ffb3 45%,#00b8d9) !important;
box-shadow:inset 0 0 0 1.5px #d9fff1,0 0 14px rgba(0,255,179,.95),0 0 30px rgba(0,212,255,.5) !important;text-shadow:none !important}
.home-sport-btn.sharp-btn:hover{color:#02140e !important;background:linear-gradient(180deg,#d9fff1,#00ffb3 45%,#00b8d9) !important;text-shadow:none !important}
.home-sport-btn.sharp-btn .hs-code{color:#d9fff1;border-color:#00ffb3;box-shadow:0 0 6px rgba(0,255,179,.7),inset 0 0 6px rgba(0,255,179,.25);text-shadow:0 0 6px rgba(0,255,179,.8)}
.home-sports-row{grid-template-columns:repeat(7,minmax(0,1fr)) !important}
@media (max-width:900px){.home-sports-row{grid-template-columns:repeat(4,minmax(0,1fr)) !important}}
@media (max-width:520px){.home-sports-row{grid-template-columns:repeat(2,minmax(0,1fr)) !important}}
@media (prefers-reduced-motion:reduce){.sport-tab.sharp-tab,.home-sport-btn.sharp-btn,.sport-tab.sharp-tab::after,.home-sport-btn.sharp-btn::after{animation:none !important}}
.sharp-panel{margin:6px 0 22px;padding:18px 20px;position:relative;background:linear-gradient(180deg,rgba(0,255,179,.06),transparent 40%),rgba(6,12,18,.90);
border:1px solid rgba(0,255,179,.75);clip-path:polygon(14px 0,100% 0,100% calc(100% - 14px),calc(100% - 14px) 100%,0 100%,0 14px);
box-shadow:0 0 0 1px rgba(0,212,255,.25),0 0 18px rgba(0,255,179,.22),inset 0 0 30px rgba(0,0,0,.5)}
.sharp-panel[hidden]{display:none !important}
.sharp-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.sharp-bolt{font-size:1.5rem;color:#00ffb3;text-shadow:0 0 12px rgba(0,255,179,.9)}
.sharp-title{margin:0 !important;background:linear-gradient(180deg,#eafff7,#00ffb3 55%,#00b8d9) !important;-webkit-background-clip:text !important;background-clip:text !important}
.sharp-count{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:.78rem;color:#d9fff1;padding:3px 10px;border:1px solid #00ffb3;
box-shadow:0 0 8px rgba(0,255,179,.6),inset 0 0 8px rgba(0,255,179,.2)}
.sharp-note{color:#a9c7d6;font-size:.9rem;margin:8px 0 4px}
.sharp-sub{margin:18px 0 8px !important;color:#9fffe0 !important}
.sharp-tag{font-family:'Rajdhani',system-ui,sans-serif;font-size:.7rem;letter-spacing:.1em;text-transform:uppercase;margin-left:8px;padding:2px 9px;
color:#d6ffe9;border:1px solid #00ff88;box-shadow:0 0 8px rgba(0,255,136,.6)}
.sharp-tag.alt{color:#d6f7ff;border-color:#00d4ff;box-shadow:0 0 8px rgba(0,212,255,.6)}
.sharp-empty{margin:10px 0;padding:14px 16px;color:#d9fff1;border:1px dashed #00ffb3;background:rgba(0,40,40,.35);
box-shadow:inset 0 0 14px rgba(0,255,179,.12),0 0 10px rgba(0,255,179,.25);font-family:'Rajdhani',system-ui,sans-serif;font-size:1.02rem}
.sharp-gap{font-family:'JetBrains Mono',ui-monospace,monospace;font-weight:700;color:#d9fff1;padding:2px 9px;border:1px solid #00ffb3;
box-shadow:0 0 8px rgba(0,255,179,.6),inset 0 0 6px rgba(0,255,179,.2);white-space:nowrap}
.sharp-edge{font-family:'JetBrains Mono',ui-monospace,monospace;font-weight:700;color:#fff1c2;padding:2px 9px;border:1px solid #ffb800;
box-shadow:0 0 8px rgba(255,184,0,.6);white-space:nowrap}
.sharp-table td.mono{font-family:'JetBrains Mono',ui-monospace,monospace}
body.sharp-mode .day-tabs,body.sharp-mode #upcoming-table,body.sharp-mode .table-wrap:has(#upcoming-table),body.sharp-mode .controls #search{display:none !important}

/* v3: QISO tools vertical left rail on desktop */
@media (min-width:901px){
main:has(> #home-tools){display:grid !important;grid-template-columns:260px minmax(0,1fr) !important;column-gap:22px;align-items:start}
main:has(> #home-tools) > *{grid-column:2;min-width:0}
main:has(> #home-tools) > .site-logo-wrap{grid-column:1 / -1}
main:has(> #home-tools) > #home-tools{grid-column:1;grid-row:2 / span 40;position:sticky;top:16px;margin:0}
#home-tools .home-tools-row{grid-template-columns:1fr;gap:14px}
#home-tools .tool-tab{flex-direction:column;gap:8px;min-height:112px;text-align:center}
#home-tools .tool-icon.chip .qiso-chip{width:58px;height:58px}
#home-tools .home-tools-title{text-align:center;letter-spacing:.16em;font-size:.7rem}
}
@media (max-width:900px){
#home-tools .home-tools-row{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
}
</style>'''


TOOLS_CSS = '''<style id="qiso-home-tools-css">
.home-tools{margin:0 0 22px;padding:16px 18px 18px;position:relative;
background:var(--hud-carbon, repeating-linear-gradient(27deg,rgba(255,255,255,.075) 0 1px,transparent 1px 3px,rgba(0,0,0,.55) 3px 4px,transparent 4px 7px)),rgba(8,12,18,.9);
background-size:14px 14px,14px 14px,7px 7px,auto,auto;
border:2px solid transparent;
background-image:repeating-linear-gradient(27deg,rgba(255,255,255,.075) 0 1px,transparent 1px 3px,rgba(0,0,0,.55) 3px 4px,transparent 4px 7px),repeating-linear-gradient(-27deg,rgba(255,255,255,.055) 0 1px,transparent 1px 3px,rgba(0,0,0,.6) 3px 4px,transparent 4px 7px),linear-gradient(135deg,#151a21,#0a0d11 50%,#141920),linear-gradient(90deg,#00ff66,#ffe08a 45%,#ffb347 55%,#ff2a2a);
background-origin:border-box;background-clip:padding-box,padding-box,padding-box,border-box;
clip-path:polygon(14px 0,100% 0,100% calc(100% - 14px),calc(100% - 14px) 100%,0 100%,0 14px);
box-shadow:0 0 16px rgba(255,184,0,.18)}
.home-tools-title{font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.78rem;letter-spacing:.22em;text-transform:uppercase;margin:0 0 12px;
background:linear-gradient(180deg,#ffffff,#7de8ff 55%,#00c8ff);-webkit-background-clip:text;background-clip:text;color:transparent;filter:drop-shadow(0 0 6px rgba(0,200,255,.7))}
.home-tools-row{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.tool-tab{position:relative;display:flex;align-items:center;justify-content:center;gap:12px;min-height:74px;padding:12px 16px;text-decoration:none;
border:2px solid transparent;
background-image:repeating-linear-gradient(27deg,rgba(255,255,255,.09) 0 1px,transparent 1px 3px,rgba(0,0,0,.55) 3px 4px,transparent 4px 7px),repeating-linear-gradient(-27deg,rgba(255,255,255,.06) 0 1px,transparent 1px 3px,rgba(0,0,0,.6) 3px 4px,transparent 4px 7px),linear-gradient(135deg,#161c24,#090c11 55%,#141920),linear-gradient(90deg,#00ff66 0%,#ffe08a 45%,#ffb347 58%,#ff2a2a 100%);
background-origin:border-box;background-clip:padding-box,padding-box,padding-box,border-box;
clip-path:polygon(12px 0,100% 0,100% calc(100% - 12px),calc(100% - 12px) 100%,0 100%,0 12px);
box-shadow:inset 0 0 18px rgba(0,0,0,.6);filter:drop-shadow(-4px 0 7px rgba(0,255,102,.45)) drop-shadow(4px 0 7px rgba(255,42,42,.45)) drop-shadow(0 0 3px rgba(255,200,90,.8));
transition:transform .15s, filter .15s}
.tool-tab:hover{transform:translateY(-2px);filter:drop-shadow(-4px 0 10px rgba(0,255,102,.8)) drop-shadow(4px 0 10px rgba(255,42,42,.8)) drop-shadow(0 0 6px rgba(255,220,120,1))}
.tool-tab span:last-child{font-family:'Orbitron',system-ui,sans-serif;font-style:italic;font-weight:800;font-size:.92rem;letter-spacing:.1em;text-transform:uppercase;
background:linear-gradient(180deg,#ffffff 0%,#e6fbff 25%,#7de8ff 48%,#ffffff 55%,#00c8ff 78%,#bff4ff 100%);-webkit-background-clip:text;background-clip:text;color:transparent;
filter:drop-shadow(0 0 1px #fff) drop-shadow(0 0 7px rgba(0,200,255,.85))}
.tool-icon{font-size:1.6rem;color:#7dff5a;text-shadow:0 0 10px rgba(0,255,102,.9);line-height:1}
.tool-icon.chip{display:flex}
.tool-icon.chip .qiso-chip{width:46px;height:46px;filter:drop-shadow(0 0 6px rgba(56,189,248,.7)) drop-shadow(0 0 4px rgba(240,184,73,.6))}
.tool-tab.pros-glow{border:1.5px solid #00ff88 !important;background-image:repeating-linear-gradient(27deg,rgba(0,255,136,.09) 0 1px,transparent 1px 3px),linear-gradient(135deg,#072318,#06130e 55%,#0a291b) !important;box-shadow:inset 0 0 18px rgba(0,255,136,.24),0 0 16px rgba(0,255,136,.55) !important;filter:drop-shadow(0 0 10px rgba(0,255,136,.85)) !important;animation:pros-green-pulse 2.4s ease-in-out infinite}
.tool-tab.pros-glow:hover{transform:translateY(-2px);box-shadow:inset 0 0 22px rgba(0,255,136,.38),0 0 24px rgba(0,255,136,.9) !important;filter:drop-shadow(0 0 14px rgba(0,255,136,1)) !important}
.tool-tab.pros-glow span:last-child{background:linear-gradient(180deg,#ffffff 0%,#b8ffda 35%,#00ff88 85%,#7dffb3 100%) !important;-webkit-background-clip:text !important;background-clip:text !important;color:transparent !important;filter:drop-shadow(0 0 6px rgba(0,255,136,.95)) !important}
@keyframes pros-green-pulse{0%,100%{box-shadow:inset 0 0 16px rgba(0,255,136,.22),0 0 14px rgba(0,255,136,.55)}50%{box-shadow:inset 0 0 22px rgba(0,255,136,.36),0 0 22px rgba(0,255,136,.88)}}
@media (max-width:900px){.home-tools-row{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>'''
