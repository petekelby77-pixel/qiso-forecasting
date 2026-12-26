"""NB-31 / NB-42: Live Win-Loss Tracker (/record) for Rock City Read / QISO.

Research & tracking only. NB-42: the headline record is rebuilt from the graded prospective
ledger (data/ledger/prospective.db, settled from ESPN finals every daily run) through the latest
settled date, instead of the one-time CLV summary (data/clv_summary.json, Nov 28 - Dec 18) that
froze the page at Dec 18. See qiso.record_rebuild.

  * Overall settled record   -> every settled prospective-ledger winner pick (straight-up)
  * Straight-up accuracy     -> same ledger winner picks (did QISO's picked team win the game?)
  * Market / closing value   -> CLV vs the verified public close, classified exactly like the
                                CLV Tracker (rounded to 1 decimal: >0 beat, <0 missed, else matched);
                                only ledger picks with a verified close (Nov 28 - Dec 18) have CLV
  * Other records panel      -> the CLV summary record and the graded picks log, labeled
"""
from __future__ import annotations

import html
import json
from typing import Any, Dict, List, Optional

SPORT_ORDER = ['CBB', 'CFB', 'NFL', 'NBA', 'NHL', 'SOCCER', 'EPL', 'WNBA', 'MLB']
SPORT_LABEL = {'SOCCER': 'SOCCER (EPL)'}


def _sport(s: Any) -> str:
    s = str(s or '').upper()
    return {'NCAAB': 'CBB', 'NCAAF': 'CFB', 'EPL': 'SOCCER'}.get(s, s)


def _clv_state(v: Any) -> Optional[str]:
    try:
        f = float(v)
    except Exception:
        return None
    if f != f:
        return None
    s = round(f, 1) + 0.0
    return 'beat' if s > 0 else ('miss' if s < 0 else 'match')


def _ledger_rows() -> List[Dict[str, Any]]:
    """Settled ledger winner picks, rebuilt from the ledger at request time (snapshot only if the ledger is unreadable)."""
    from qiso import record_rebuild as RB
    live = RB.build_ledger_records()['records']
    if live:
        return live
    try:
        return json.loads(RB.OUT.read_text()).get('records', [])
    except Exception:
        return []


def settled_records() -> List[Dict[str, Any]]:
    """All settled prospective-ledger winner picks, chronological (falls back to the CLV summary)."""
    try:
        recs = _ledger_rows()
    except Exception:
        recs = []
    if not recs:
        try:
            from qiso.clv_badges import load_history
            recs = list(load_history())
        except Exception:
            recs = []
    out = []
    for i, c in enumerate(recs):
        res = str(c.get('result') or '').lower()
        if res not in ('win', 'loss', 'push'):
            continue
        clv = None
        try:
            clv = None if c.get('clv') is None else round(float(c['clv']), 2)
        except Exception:
            clv = None
        row = {
            'i': i, 'src': c.get('src'), 'id': str(c.get('id')), 'sport': _sport(c.get('sport')),
            'date': str(c.get('date') or ''), 'game': str(c.get('game') or ''), 'pick': str(c.get('pick') or ''),
            'type': str(c.get('type') or ''), 'market': str(c.get('market') or ''), 'result': res,
            'clv': clv, 'unit': c.get('unit') or 'pts', 'clv_state': _clv_state(c.get('clv')),
            'close_src': c.get('close_src') or '',
        }
        if c.get('src') == 'ledger' and 'edge' in c:
            row['ledger_edge'] = c.get('edge')
        out.append(row)
    out.sort(key=lambda r: (r['date'], r['i']))
    return out


def _wl(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    w = sum(1 for r in rows if r['result'] == 'win')
    l = sum(1 for r in rows if r['result'] == 'loss')
    p = len(rows) - w - l
    return {'w': w, 'l': l, 'p': p, 'n': len(rows), 'pct': round(100.0 * w / (w + l), 1) if (w + l) else None}


def _clv(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    st = [r['clv_state'] for r in rows if r['clv_state']]
    n = len(st)
    b, m, x = st.count('beat'), st.count('match'), st.count('miss')
    vals = [r['clv'] for r in rows if r['clv'] is not None]
    return {'n': n, 'beat': b, 'match': m, 'miss': x,
            'beat_pct': round(100.0 * b / n, 1) if n else None,
            'match_pct': round(100.0 * m / n, 1) if n else None,
            'miss_pct': round(100.0 * x / n, 1) if n else None,
            'avg': round(sum(vals) / len(vals), 2) if vals else None}


def _streak(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    seq = ['W' if r['result'] == 'win' else 'L' for r in rows if r['result'] in ('win', 'loss')]
    if not seq:
        return {'kind': None, 'n': 0, 'l10_w': 0, 'l10_l': 0, 'seq': []}
    last, n = seq[-1], 0
    for c in reversed(seq):
        if c == last:
            n += 1
        else:
            break
    ten = seq[-10:]
    return {'kind': last, 'n': n, 'l10_w': ten.count('W'), 'l10_l': ten.count('L'), 'seq': ten}


def record_stats() -> Dict[str, Any]:
    rows = settled_records()
    winners = [r for r in rows if r['type'] == 'winner']
    sports = []
    present = sorted({r['sport'] for r in rows if r['sport']},
                     key=lambda s: (SPORT_ORDER.index(s) if s in SPORT_ORDER else 99, s))
    for s in present:
        rs = [r for r in rows if r['sport'] == s]
        sports.append({'sport': s, 'label': SPORT_LABEL.get(s, s), 'all': _wl(rs),
                       'winner': _wl([r for r in rs if r['type'] == 'winner']), 'clv': _clv(rs)})
    return {
        'rows': rows, 'overall': _wl(rows), 'streak': _streak(rows),
        'winner': _wl(winners), 'winner_clv': _clv(winners), 'clv': _clv(rows),
        'sports': sports,
        'first': rows[0]['date'] if rows else '', 'last': rows[-1]['date'] if rows else '',
    }


def _pct(v: Optional[float]) -> str:
    return '\u2014' if v is None else f'{v:.1f}%'


def _rec(x: Dict[str, Any]) -> str:
    return f"{x['w']}\u2013{x['l']}" + (f"\u2013{x['p']}" if x['p'] else '')


def _json(obj: Any) -> str:
    return json.dumps(obj).replace('</', '<' + chr(92) + '/')


RECORD_CSS = '''<style id="rcr-record-css">
.rec-head{display:flex;justify-content:space-between;align-items:flex-end;gap:14px;flex-wrap:wrap}
.rec-kicker{font-family:'Orbitron',system-ui,sans-serif;font-size:.64rem;letter-spacing:.28em;text-transform:uppercase;color:#7de8ff;text-shadow:0 0 8px rgba(0,212,255,.7)}
.rec-note{color:#a9c7d6;font-size:.88rem}
.rec-kpis{display:grid;grid-template-columns:1.5fr repeat(4,minmax(0,1fr));gap:12px;margin:14px 0 18px}
.rec-kpi{position:relative;padding:14px 16px;background:linear-gradient(160deg,rgba(6,10,16,.95),rgba(12,18,28,.86));
border:1px solid rgba(0,212,255,.42);clip-path:polygon(12px 0,100% 0,100% calc(100% - 12px),calc(100% - 12px) 100%,0 100%,0 12px);
box-shadow:inset 0 0 22px rgba(0,212,255,.05)}
.rec-kpi .l{font-family:'Orbitron',system-ui,sans-serif;font-size:.6rem;letter-spacing:.2em;text-transform:uppercase;color:#9fe9ff}
.rec-kpi .n{font-family:'JetBrains Mono',monospace;font-weight:800;font-size:2rem;line-height:1.15;color:#f1f5f9;margin-top:6px}
.rec-kpi.main .n{font-size:2.9rem;color:#7de8ff;text-shadow:0 0 14px rgba(0,212,255,.75)}
.rec-kpi.green .n{color:#7dffa8;text-shadow:0 0 12px rgba(0,255,136,.6)}
.rec-kpi.red .n{color:#ff8a9c;text-shadow:0 0 12px rgba(255,51,85,.6)}
.rec-kpi.gold .n{color:#ffe08a;text-shadow:0 0 12px rgba(255,184,0,.6)}
.rec-kpi .s{font-size:.8rem;color:#a9c7d6;margin-top:4px}
.rec-dots{display:flex;gap:5px;margin-top:8px}.rec-dots i{width:16px;height:8px;display:inline-block;clip-path:polygon(2px 0,100% 0,calc(100% - 2px) 100%,0 100%)}
.rec-dots i.w{background:#00ff88;box-shadow:0 0 8px rgba(0,255,136,.9)}.rec-dots i.l{background:#ff3355;box-shadow:0 0 8px rgba(255,51,85,.9)}
.rec-lens{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:0 0 18px}
.rec-lens .tp-panel{margin:0}
.rec-lens h2{margin:0 0 6px;font-size:1rem}
.lens-tag{display:inline-block;font-family:'Orbitron',system-ui,sans-serif;font-size:.58rem;letter-spacing:.2em;padding:2px 8px;border:1px solid;margin-bottom:8px}
.lens-tag.a{color:#7de8ff;border-color:#00d4ff}.lens-tag.b{color:#ffe08a;border-color:#f0b849}
.lens-big{font-family:'JetBrains Mono',monospace;font-weight:800;font-size:2.6rem;line-height:1;color:#7de8ff;text-shadow:0 0 14px rgba(0,212,255,.7)}
.lens-big.gold{color:#ffe08a;text-shadow:0 0 14px rgba(255,184,0,.65)}
.lens-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:12px 0}
.lens-grid div{padding:8px 10px;border:1px solid rgba(0,212,255,.25);background:rgba(4,8,14,.6)}
.lens-grid b{display:block;font-family:'JetBrains Mono',monospace;font-size:1.15rem;color:#f1f5f9}
.lens-grid span{font-size:.64rem;text-transform:uppercase;letter-spacing:.1em;color:#a9c7d6}
.lens-bar{display:flex;height:12px;border:1px solid rgba(0,212,255,.3);overflow:hidden;margin:6px 0 4px}
.lens-bar i{display:block;height:100%}
.lens-bar .beat{background:#00ff88;box-shadow:0 0 10px rgba(0,255,136,.8)}.lens-bar .match{background:#00d4ff}.lens-bar .miss{background:#ff3355;box-shadow:0 0 10px rgba(255,51,85,.7)}
.lens-legend{display:flex;gap:14px;flex-wrap:wrap;font-size:.76rem;color:#a9c7d6}
.lens-legend b{font-family:'JetBrains Mono',monospace;color:#f1f5f9}
.rec-honest{margin:0 0 18px;padding:12px 16px;border-left:3px solid #f0b849;background:rgba(240,184,73,.07);color:#e6edf5;font-size:.92rem}
.sport-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.sport-card{padding:12px 14px;border:1px solid rgba(0,212,255,.35);background:linear-gradient(150deg,rgba(6,10,16,.92),rgba(12,18,26,.8));position:relative}
.sport-card .sp{font-family:'Orbitron',system-ui,sans-serif;font-weight:800;font-style:italic;letter-spacing:.14em;color:#ffe08a;font-size:.95rem}
.sport-card .wl{font-family:'JetBrains Mono',monospace;font-weight:800;font-size:1.6rem;color:#f1f5f9}
.sport-row{display:flex;justify-content:space-between;gap:8px;font-size:.78rem;color:#a9c7d6;margin-top:8px}
.sport-row b{font-family:'JetBrains Mono',monospace;color:#f1f5f9}
.pbar{height:8px;background:rgba(255,255,255,.06);border:1px solid rgba(0,212,255,.25);margin-top:3px;overflow:hidden}
.pbar i{display:block;height:100%}
.pbar.win i{background:linear-gradient(90deg,#00c8ff,#00ff88);box-shadow:0 0 8px rgba(0,255,136,.7)}
.pbar.clv i{background:linear-gradient(90deg,#d4892a,#ffe08a);box-shadow:0 0 8px rgba(255,184,0,.7)}
.rec-pills{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.rec-pill{cursor:pointer;padding:5px 11px;background:rgba(8,12,18,.9);color:#9fe9ff;border:1px solid rgba(0,212,255,.55);
font-family:'Orbitron',system-ui,sans-serif;font-size:.62rem;letter-spacing:.12em;text-transform:uppercase}
.rec-pill.on{background:linear-gradient(180deg,#fff1c2,#ffb800);color:#0a0c10;border-color:#fff1c2;box-shadow:0 0 10px rgba(255,184,0,.7)}
.rec-pill.sep{margin-left:10px}
.rec-tools{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;margin-bottom:10px}
.rec-tools input[type=search]{min-width:240px}
#rec-csv{cursor:pointer;padding:7px 14px;background:rgba(8,12,18,.9);color:#ffe08a;border:1px solid rgba(255,184,0,.8);
font-family:'Orbitron',system-ui,sans-serif;font-size:.64rem;letter-spacing:.14em}
.day-row td{background:linear-gradient(90deg,rgba(0,212,255,.12),rgba(240,184,73,.06),transparent);font-family:'Orbitron',system-ui,sans-serif;
font-size:.68rem;letter-spacing:.14em;color:#9fe9ff;text-transform:uppercase}
.day-row .dw{font-family:'JetBrains Mono',monospace;color:#7dffa8}.day-row .dl{font-family:'JetBrains Mono',monospace;color:#ff8a9c}
.sp-chip{font-family:'JetBrains Mono',monospace;font-size:.74rem;padding:1px 6px;border:1px solid rgba(0,212,255,.6);color:#d6f7ff}
#rec-more{cursor:pointer;padding:7px 16px;background:rgba(8,12,18,.9);color:#9fe9ff;border:1px solid rgba(0,212,255,.7);font-family:'Orbitron',system-ui,sans-serif;font-size:.64rem;letter-spacing:.14em}
html[data-theme="light"] .rec-kpi,html[data-theme="light"] .sport-card{background:#f4f7fa;border-color:#9fb3c4}
html[data-theme="light"] .rec-kpi .n,html[data-theme="light"] .sport-card .wl,html[data-theme="light"] .lens-grid b,html[data-theme="light"] .sport-row b{color:#0f172a;text-shadow:none}
html[data-theme="light"] .rec-kpi.main .n,html[data-theme="light"] .lens-big{color:#0369a1;text-shadow:none}
html[data-theme="light"] .rec-note,html[data-theme="light"] .rec-kpi .s,html[data-theme="light"] .sport-row,html[data-theme="light"] .lens-legend{color:#334155}
html[data-theme="light"] .rec-honest{color:#1f2d3d;background:#fff7e6}
html[data-theme="light"] .rec-pill{background:#fff;color:#064e78}
html[data-theme="light"] .lens-grid div{background:#fff}
@media (max-width:1000px){.rec-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.sport-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:760px){.rec-lens{grid-template-columns:1fr}.sport-grid{grid-template-columns:1fr}}
</style>'''

RECORD_JS = r'''<script id="rcr-record-js">
(function(){
  var R = window.RCR_RECORD || [];
  var tb = document.getElementById('rec-rows'); if (!tb) return;
  var sport = 'all', kind = 'all', q = '', shown = 150, expanded = false, edge3 = false;
  function esc(s){ return String(s === null || s === undefined ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function clvTxt(r){
    if (r.clv === null || r.clv === undefined || !r.clv_state) return '<span class="clv-b none">No close</span>';
    var v = Number(r.clv), st = r.clv_state;
    var txt = (v > 0 ? '+' : (v < 0 ? '\u2212' : '')) + Math.abs(v).toFixed(1) + (r.unit === 'prob_pts' ? '%' : ' pts');
    var cls = st === 'beat' ? 'pos' : (st === 'miss' ? 'neg' : 'even');
    var lab = st === 'beat' ? 'Beat close ' : (st === 'miss' ? 'Missed close ' : 'Matched close ');
    return '<span class="clv-b ' + cls + '">' + lab + txt + '</span>';
  }
  function match(r){
    if (edge3 && !(r.edge !== null && r.edge !== undefined && r.edge >= 3)) return false;
    if (sport !== 'all' && r.sport !== sport) return false;
    if (kind === 'win' && r.result !== 'win') return false;
    if (kind === 'loss' && r.result !== 'loss') return false;
    if (kind === 'beat' && r.clv_state !== 'beat') return false;
    if (kind === 'miss' && r.clv_state !== 'miss') return false;
    if (q) { var hay = (r.game + ' ' + r.pick + ' ' + r.sport + ' ' + r.date + ' ' + r.market).toLowerCase(); if (hay.indexOf(q) < 0) return false; }
    return true;
  }
  function filtered(){ var out = R.filter(match); out.sort(function(a,b){ return a.date < b.date ? 1 : (a.date > b.date ? -1 : b.i - a.i); }); return out; }
  function render(){
    var F = filtered(), lim = expanded ? F.length : Math.min(shown, F.length);
    var days = {};
    F.forEach(function(r){ var d = days[r.date] || (days[r.date] = {w:0,l:0,p:0}); d[r.result === 'win' ? 'w' : (r.result === 'loss' ? 'l' : 'p')]++; });
    var h = '', lastDay = null;
    for (var k = 0; k < lim; k++) {
      var r = F[k];
      if (r.date !== lastDay) {
        lastDay = r.date; var d = days[r.date];
        h += '<tr class="day-row"><td colspan="7">' + esc(r.date) + ' &middot; <b class="dw">' + d.w + ' W</b> / <b class="dl">' + d.l + ' L</b>' + (d.p ? ' / ' + d.p + ' P' : '') + ' &middot; ' + (d.w + d.l + d.p) + ' settled</td></tr>';
      }
      var rc = r.result === 'win' ? 'res-win' : (r.result === 'loss' ? 'res-loss' : 'res-push');
      h += '<tr><td class="mono">' + esc(r.date) + '</td><td><span class="sp-chip">' + esc(r.sport) + '</span></td><td>' + esc(r.game) + '</td><td>' + esc(r.pick) + '</td>' +
           '<td class="mono">' + esc(r.type === 'total' ? 'total' : r.market) + '</td><td class="' + rc + '">' + esc(r.result.toUpperCase()) + '</td><td>' + clvTxt(r) + '</td></tr>';
    }
    if (!F.length) h = '<tr><td colspan="7" class="rec-note">No settled picks match these filters.</td></tr>';
    tb.innerHTML = h;
    var w = F.filter(function(r){ return r.result === 'win'; }).length, l = F.filter(function(r){ return r.result === 'loss'; }).length;
    document.getElementById('rec-count').textContent = 'Showing ' + lim + ' of ' + F.length + ' settled picks \u00b7 ' + w + '\u2013' + l + (w + l ? ' (' + (100 * w / (w + l)).toFixed(1) + '%)' : '');
    document.getElementById('rec-more').style.display = lim < F.length ? '' : 'none';
  }
  window.rcrRecordSetEdge3 = function(v){ edge3 = !!v; expanded = false; render(); };
  document.querySelectorAll('.rec-pill[data-sport]').forEach(function(b){ b.addEventListener('click', function(){
    sport = b.dataset.sport; document.querySelectorAll('.rec-pill[data-sport]').forEach(function(x){ x.classList.toggle('on', x === b); }); expanded = false; render(); }); });
  document.querySelectorAll('.rec-pill[data-kind]').forEach(function(b){ b.addEventListener('click', function(){
    kind = b.dataset.kind; document.querySelectorAll('.rec-pill[data-kind]').forEach(function(x){ x.classList.toggle('on', x === b); }); expanded = false; render(); }); });
  var s = document.getElementById('rec-search');
  s.addEventListener('input', function(){ q = s.value.trim().toLowerCase(); expanded = false; render(); });
  document.getElementById('rec-more').addEventListener('click', function(){ expanded = true; render(); });
  document.getElementById('rec-csv').addEventListener('click', function(){
    var F = filtered();
    var lines = ['date,sport,game,pick,type,market,result,clv,clv_unit,clv_vs_close,close_source'];
    function cq(v){ v = String(v === null || v === undefined ? '' : v); return '"' + v.replace(/"/g, '""') + '"'; }
    F.forEach(function(r){ lines.push([r.date, r.sport, r.game, r.pick, r.type, r.market, r.result, r.clv === null ? '' : r.clv, r.unit, r.clv_state || '', r.close_src].map(cq).join(',')); });
    var blob = new Blob([lines.join('\n')], {type: 'text/csv'});
    var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'qiso-settled-record.csv';
    document.body.appendChild(a); a.click(); setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); }, 500);
  });
  render();
})();
</script>'''


def _other_records_html() -> str:
    """Other record sources, each labeled with exactly what it counts."""
    try:
        from qiso import record_rebuild as RB
        clv = RB.clv_summary_record()
        log = RB.picks_log_record()
    except Exception:
        return ''
    e = html.escape

    def rec(x: Optional[Dict[str, Any]]) -> str:
        if not x:
            return '—'
        return f"{x['w']}–{x['l']}" + (f"–{x['p']}" if x.get('p') else '')

    cells = []
    if clv:
        cells.append(f'''<div class="rec-kpi"><div class="l">CLV Summary Record</div><div class="n">{rec(clv)}</div>
<div class="s">{_pct(clv.get('pct'))} &middot; {clv['n']:,} settled picks &middot; {e(clv['first'])} → {e(clv['last'])}</div>
<p class="rec-note" style="margin-top:8px">The old /record number. Counts every settled pick that had a <b>verified public closing line</b>: ledger picks plus daily-board and Notion picks, <b>winner picks ({rec(clv['winner'])}) and over/under totals picks ({rec(clv['total'])})</b>. The same game is counted again when it appears in more than one source or market ({clv['n']:,} rows = {clv['unique_game_pick_types']:,} distinct game + pick-type pairs). Built once on Dec 19, so it stops at Dec 18.</p></div>''')
    if log and log.get('all'):
        a = log['all']
        sp = ' &middot; '.join(f"{e(k)} {rec(v)}" for k, v in (log.get('sports') or {}).items() if v)
        cells.append(f'''<div class="rec-kpi"><div class="l">Graded Picks Log</div><div class="n">{rec(a)}</div>
<div class="s">{_pct(a.get('pct'))} &middot; {a['n']:,} graded picks</div>
<p class="rec-note" style="margin-top:8px">Separate hand-graded predictions log of selected NFL, NBA and CFB games: <b>winner picks ({rec(log.get('winner'))})</b> plus <b>over/under totals picks ({rec(log.get('ou'))})</b>, two picks per game. By sport: {sp}. By confidence: High {rec(log['by_confidence'].get('High'))}, Med {rec(log['by_confidence'].get('Med'))}, Low {rec(log['by_confidence'].get('Low'))}. Last graded through the Dec 19 games.</p></div>''')
    if not cells:
        return ''
    return ('<section class="rec-kpis" id="rec-other" aria-label="Other record sources" style="grid-template-columns:repeat(2,minmax(0,1fr))">'
            + ''.join(cells) + '</section>'
            '<p class="rec-note" style="margin:-8px 0 16px"><b>Why these differ:</b> the headline above counts every settled ledger game once, straight up (did the picked team win?). '
            'The CLV summary counts closing-line-verified picks including totals and repeats across sources. The graded picks log counts a smaller hand-picked set of games, winner plus totals. '
            'Straight-up winner records run high because the picked team is usually the favorite.</p>')


def render_record_page() -> str:
    from qiso import tools_pages as T
    st = record_stats()
    rows, o, stk, win, cp = st['rows'], st['overall'], st['streak'], st['winner'], st['clv']
    e = html.escape
    kind = stk['kind'] or ''
    streak_txt = f"{kind}{stk['n']}" if kind else '\u2014'
    dots = ''.join(f'<i class="{"w" if c == "W" else "l"}" title="{c}"></i>' for c in stk['seq'])
    span = f"{e(st['first'])} \u2192 {e(st['last'])}" if rows else ''
    avg = cp['avg']
    avg_txt = '\u2014' if avg is None else ('+' if avg > 0 else ('\u2212' if avg < 0 else '')) + f'{abs(avg):.2f}'

    kpis = f'''<section class="rec-kpis" aria-label="Overall settled record">
<div class="rec-kpi main"><div class="l">Overall Settled Record</div><div class="n">{_rec(o)}</div><div class="s">Ledger winner picks, straight-up &middot; {o['n']:,} settled games &middot; {span}</div></div>
<div class="rec-kpi green"><div class="l">Wins</div><div class="n">{o['w']:,}</div><div class="s">settled wins</div></div>
<div class="rec-kpi red"><div class="l">Losses</div><div class="n">{o['l']:,}</div><div class="s">settled losses</div></div>
<div class="rec-kpi gold"><div class="l">Win %</div><div class="n">{_pct(o['pct'])}</div><div class="s">picked team won the game</div></div>
<div class="rec-kpi {'green' if kind == 'W' else 'red'}"><div class="l">Current Streak</div><div class="n">{streak_txt}</div>
<div class="s">Last 10: <b>{stk['l10_w']}\u2013{stk['l10_l']}</b> (oldest \u2192 newest)</div><div class="rec-dots" aria-label="Last 10 results">{dots}</div></div>
</section>'''

    lens = f'''<section class="rec-lens" aria-label="Two-lens accuracy split">
<div class="tp-panel"><span class="lens-tag a">LENS 1 &middot; STRAIGHT-UP WINNER ACCURACY</span>
<h2>Did QISO's picked team win the game?</h2>
<div class="lens-big">{_pct(win['pct'])}</div>
<div class="lens-grid"><div><b>{_rec(win)}</b><span>Winner picks W\u2013L</span></div><div><b>{win['n']:,}</b><span>Settled winner picks</span></div><div><b>{_pct(win['pct'])}</b><span>Picked team won</span></div></div>
<p class="rec-note">Counts only picks of a game winner (moneyline or spread side), not over/under totals. Picking the winner straight up often means picking the favorite, so a high rate here does not by itself mean QISO beat the market.</p></div>
<div class="tp-panel"><span class="lens-tag b">LENS 2 &middot; MARKET / CLOSING LINE VALUE</span>
<h2>Did QISO's line beat the closing line?</h2>
<div class="lens-big gold">{_pct(cp['beat_pct'])}</div>
<div class="lens-bar" aria-label="Beat, matched and missed close"><i class="beat" style="width:{cp['beat_pct'] or 0}%"></i><i class="match" style="width:{cp['match_pct'] or 0}%"></i><i class="miss" style="width:{cp['miss_pct'] or 0}%"></i></div>
<div class="lens-legend"><span><b>{cp['beat']:,}</b> beat close ({_pct(cp['beat_pct'])})</span><span><b>{cp['match']:,}</b> matched ({_pct(cp['match_pct'])})</span><span><b>{cp['miss']:,}</b> missed ({_pct(cp['miss_pct'])})</span></div>
<div class="lens-grid"><div><b>{_pct(cp['beat_pct'])}</b><span>Beat close %</span></div><div><b>{_pct(cp['match_pct'])}</b><span>Matched close %</span></div><div><b>{_pct(cp['miss_pct'])}</b><span>Missed close %</span></div></div>
<p class="rec-note">Across {cp['n']:,} settled ledger picks with a verified public closing line (Kalshi / DraftKings via ESPN), classified the same way as the CLV Tracker. Positive CLV = the line moved toward QISO's pick before close. Average CLV {avg_txt} (mixed units: probability points and spread/total points).</p></div>
</section>
<p class="rec-honest"><b>Two different questions:</b> straight-up winner accuracy ({_pct(win['pct'])} on {win['n']:,} winner picks) measures how often QISO picked the team that won. Closing line value ({_pct(cp['beat_pct'])} beat the close) measures whether QISO's number was better than the market's final line. A model can pick winners often and still not beat the close. Research &amp; tracking only \u2014 not betting advice.</p>'''

    cards = []
    for s in st['sports']:
        a, c = s['all'], s['clv']
        cards.append(f'''<div class="sport-card" data-sport="{e(s['sport'])}"><div class="sp">{e(s['label'])}</div>
<div class="wl">{_rec(a)}</div><div class="sport-row"><span>Win %</span><b>{_pct(a['pct'])}</b></div>
<div class="pbar win" aria-hidden="true"><i style="width:{a['pct'] or 0}%"></i></div>
<div class="sport-row"><span>Beat the close</span><b>{_pct(c['beat_pct'])}</b></div>
<div class="pbar clv" aria-hidden="true"><i style="width:{c['beat_pct'] or 0}%"></i></div>
<div class="sport-row"><span>{a['n']:,} settled</span><span>Straight-up winners: <b>{_rec(s['winner'])}</b> ({_pct(s['winner']['pct'])})</span></div></div>''')
    sports_html = ('<section class="tp-panel" id="rec-sports"><h2 style="margin-top:0">By-Sport Breakdown</h2>'
                   '<p class="rec-note">Real settled W\u2013L and win % (cyan/green bar) and beat-the-close % (gold bar) for every sport in the verified settled data.</p>'
                   f'<div class="sport-grid">{"".join(cards)}</div></section>')

    sport_pills = '<button type="button" class="rec-pill on" data-sport="all">All</button>' + ''.join(
        f'<button type="button" class="rec-pill" data-sport="{e(s["sport"])}">{e(s["label"])}</button>' for s in st['sports'])
    kind_pills = ''.join(
        f'<button type="button" class="rec-pill{" on" if k == "all" else ""}{" sep" if k == "all" else ""}" data-kind="{k}">{lbl}</button>'
        for k, lbl in [('all', 'All Results'), ('win', 'Wins Only'), ('loss', 'Losses Only'),
                       ('beat', 'Beat Close'), ('miss', 'Missed Close')])
    log = f'''<section class="tp-panel" id="rec-log"><h2 style="margin-top:0">Daily Rolling Win-Loss Log &middot; Recent Settled Picks</h2>
<div class="rec-tools"><div class="rec-pills">{sport_pills}{kind_pills}</div>
<div class="rec-pills"><input id="rec-search" type="search" placeholder="Search team, matchup, sport\u2026" aria-label="Search settled picks"><button type="button" id="rec-csv">EXPORT CSV</button></div></div>
<p class="rec-note" id="rec-count"></p>
<div class="tp-table-wrap"><table class="tp-table"><thead><tr><th>Date</th><th>Sport</th><th>Matchup</th><th>QISO Pick</th><th>Market</th><th>Result</th><th>vs Close</th></tr></thead>
<tbody id="rec-rows"></tbody></table></div>
<p><button type="button" id="rec-more">Show all matching picks</button></p>
<p class="rec-note">Newest first, grouped by game date (Pacific) with each day's real W\u2013L. Source: graded prospective ledger (data/ledger/prospective.db), settled from ESPN finals and rebuilt on every daily refresh. "No close" = no verified closing line stored for that pick (closing lines were verified through Dec 18). Research &amp; tracking only.</p></section>'''

    from qiso.recap_card import RECAP_CSS, recap_bar_html, recap_script
    edge_html, edge_css, edge_js = '', '', ''
    try:
        from qiso import edge_filter as EF
        EF.add_record_edges(rows)
        edge_html = EF.record_panel_html(EF.filtered_stats(rows))
        edge_css, edge_js = EF.EDGE_CSS, EF.RECORD_EDGE_JS
    except Exception:
        pass
    gate_html, gate_css = '', ''
    try:
        from qiso import kalshi_gates as KG
        gate_html, gate_css = KG.record_widget_html(), KG.GATE_CSS
    except Exception:
        pass
    body = (f'<div class="rec-head"><div><div class="rec-kicker">QISO &middot; Live Settled Results</div><h1>Live Win-Loss Tracker</h1></div>'
            f'<div class="rec-note">Graded ledger winner picks {span} &middot; Research &amp; tracking only</div></div>'
            + _other_records_html()
            + recap_bar_html('record') + edge_html + kpis + lens + gate_html + sports_html + log)
    recap_data = {
        'overall_record': _rec(o),
        'overall_pct': _pct(o['pct']),
        'overall_n': f"{o['n']:,}",
        'date_range': f"{st['first']} to {st['last']}" if rows else '',
        'winners_record': _rec(win),
        'winners_pct': _pct(win['pct']),
        'clv_beat_pct': _pct(cp['beat_pct']),
        'streak': streak_txt,
        'last10': f"{stk['l10_w']}\u2013{stk['l10_l']}",
        'sports': [{'sport': s['sport'], 'rec': _rec(s['all']), 'pct': _pct(s['all']['pct'])} for s in st['sports'][:6]],
    }
    js = '<script>window.RCR_RECORD = ' + _json(rows) + ';</script>' + RECORD_JS + recap_script(recap_data)
    return T._shell('Live Win-Loss Tracker', '/record', body, extra_css=RECORD_CSS + RECAP_CSS + edge_css + gate_css, extra_js=js + edge_js)
