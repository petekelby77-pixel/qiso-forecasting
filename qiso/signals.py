"""NB-32: one-tap Signal-Picker Journal on /versus and /history.

Peter evaluates picks strictly on quantitative signals, so each logged pick can be tagged with one or
more signal chips: Edge Size, Line Move, Injury Flag, Sharp Split, High Win %, CLV Value,
Model Confidence, External Pick.

Storage (visitor's browser only):
  * /versus tags live on the pick objects in localStorage 'rcr_human_vs_model_v1' (field "signals").
    Tags chosen on a game card BEFORE clicking AGREE/FADE are held in 'rcr_signal_pending_v1' and are
    attached to the pick automatically when it is logged.
  * /history tags on settled QISO picks live in 'rcr_history_signals_v1' ({pick key: [signals]}).
"Performance by Signal" is computed client-side strictly from real logged & graded picks.
Research & tracking only - not betting advice.
"""
from __future__ import annotations

import json

SIGNALS = ['Edge Size', 'Line Move', 'Injury Flag', 'Sharp Split', 'High Win %', 'CLV Value',
           'Model Confidence', 'External Pick']

SIGNAL_CSS = '''<style id="rcr-signal-css">
.sig-chips{display:flex;flex-wrap:wrap;gap:5px;margin-top:7px;align-items:center}
.sig-chips .sig-lbl{font-family:'Rajdhani',system-ui,sans-serif;font-size:.68rem;letter-spacing:.12em;text-transform:uppercase;color:#9fe9ff;margin-right:3px}
.sig-chip{cursor:pointer;font-family:'Rajdhani',system-ui,sans-serif;font-weight:700;font-size:.72rem;letter-spacing:.06em;text-transform:uppercase;
padding:3px 9px;color:#bfefff;background:rgba(0,40,70,.45);border:1px solid rgba(0,212,255,.45);border-radius:0;
clip-path:polygon(5px 0,100% 0,100% calc(100% - 5px),calc(100% - 5px) 100%,0 100%,0 5px);transition:all .15s ease}
.sig-chip:hover{border-color:#7de8ff;color:#fff;box-shadow:0 0 8px rgba(0,212,255,.5)}
.sig-chip.on{color:#021018;background:linear-gradient(180deg,#bff4ff,#00d4ff);border-color:#7de8ff;
box-shadow:0 0 8px rgba(0,212,255,.8),0 0 16px rgba(0,140,255,.35);text-shadow:none}
td .sig-chips{margin-top:0;min-width:220px}
.sig-perf{margin-top:10px}
.sig-perf td.mono,.sig-perf th{font-family:'JetBrains Mono',ui-monospace,monospace}
.sig-perf .sig-name{font-family:'Rajdhani',system-ui,sans-serif;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#dff8ff}
.sig-note{color:#a9c7d6;font-size:.82rem;margin:8px 0 0}
#sig-hist-log td .sig-chips{min-width:240px}
html[data-theme="light"] .sig-chip{background:#fff;color:#064e78}
html[data-theme="light"] .sig-chip.on{background:#0ea5e9;color:#fff}
html[data-theme="light"] .sig-perf .sig-name{color:#064e78}
</style>'''


def _perf_table(tid: str, heading: str, blurb: str) -> str:
    rows = ''.join(f'<tr data-sig="{s}"><td class="sig-name">{s}</td><td class="mono" data-c="w">0</td>'
                   '<td class="mono" data-c="l">0</td><td class="mono" data-c="pct">&mdash;</td>'
                   '<td class="mono" data-c="n">0</td></tr>' for s in SIGNALS)
    return (f'<section class="tp-panel sig-perf-panel" id="{tid}-panel"><h2 style="margin-top:0">{heading}</h2>'
            f'<p class="sig-note">{blurb}</p>'
            f'<div class="tp-table-wrap"><table class="tp-table sig-perf" id="{tid}"><thead><tr><th>Signal</th>'
            '<th>Wins</th><th>Losses</th><th>Win %</th><th>Count</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>'
            '<p class="sig-note" id="' + tid + '-sum"></p>'
            '<p class="sig-note">Research &amp; tracking only &mdash; not betting advice.</p></section>')


def versus_perf_html() -> str:
    return SIGNAL_CSS + _perf_table(
        'sig-perf-vs', 'Performance by Signal',
        'Your real logged &amp; graded Human vs. Model picks, grouped by the signal chips you tapped. '
        'Count = tagged picks; Wins/Losses = graded results (pushes excluded from Win %). Starts 0&ndash;0 until picks are logged and graded.')


def history_journal_html() -> str:
    return (SIGNAL_CSS +
            '<section class="tp-panel" id="sig-history-journal"><h2 style="margin-top:0">Signal-Picker Journal &middot; Your Logged Picks</h2>'
            '<p class="sig-note">Picks you logged on <a href="/versus">Human vs. Model</a>. Tap signal chips to tag why you chose each pick; '
            'saved in this browser and synced with /versus.</p>'
            '<div class="tp-table-wrap"><table class="tp-table"><thead><tr><th>Date</th><th>Matchup</th><th>Your Pick</th>'
            '<th>Agree/Fade</th><th>Result</th><th>Signals</th></tr></thead><tbody id="sig-hist-log"></tbody></table></div></section>'
            + _perf_table('sig-perf-hist', 'Performance by Signal',
                          'Your real logged &amp; graded picks (from Human vs. Model), grouped by signal chip. Starts 0&ndash;0 until picks are logged and graded.')
            + '<p class="sig-note">Tip: the <b>Signals</b> column in the settled QISO table above lets you tag which signals applied to each settled QISO pick '
              '(saved in this browser).</p>')


_COMMON = r'''
  var SIGS = __SIGS__;
  function sEsc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function chips(attr, key, sel, label){
    sel = Array.isArray(sel) ? sel : [];
    return '<div class="sig-chips">' + (label ? '<span class="sig-lbl">' + label + '</span>' : '') + SIGS.map(function(s){
      var on = sel.indexOf(s) >= 0;
      return '<button type="button" class="sig-chip' + (on ? ' on' : '') + '" aria-pressed="' + on + '" ' + attr + '="' + sEsc(key) + '" data-sig="' + sEsc(s) + '">' + sEsc(s) + '</button>';
    }).join('') + '</div>';
  }
  function toggleIn(arr, s){ arr = Array.isArray(arr) ? arr.slice() : []; var i = arr.indexOf(s); if (i >= 0) arr.splice(i, 1); else arr.push(s); return SIGS.filter(function(x){ return arr.indexOf(x) >= 0; }); }
'''

VERSUS_SIGNALS_JS = r'''<script id="rcr-signals-vs-js">
(function(){
  var KEY = 'rcr_human_vs_model_v1', PEND = 'rcr_signal_pending_v1';
  var G = window.RCR_VS_GAMES || [], S = window.RCR_VS_SETTLED || [];
__COMMON__
  function load(){ try { var a = JSON.parse(localStorage.getItem(KEY) || '[]'); return Array.isArray(a) ? a : []; } catch(e){ return []; } }
  function save(a){ try { localStorage.setItem(KEY, JSON.stringify(a)); } catch(e){} }
  function pend(){ try { var o = JSON.parse(localStorage.getItem(PEND) || '{}'); return (o && typeof o === 'object') ? o : {}; } catch(e){ return {}; } }
  function savePend(o){ try { localStorage.setItem(PEND, JSON.stringify(o)); } catch(e){} }
  function norm(s){ return String(s || '').toLowerCase().replace(/\s+win$/, '').replace(/[^a-z0-9]/g, ''); }
  function key(p){ return (p.event_id || p.game) + '|' + p.date; }
  function gkey(g){ return g.id + '|' + g.date; }
  function settledFor(p){
    for (var i = 0; i < S.length; i++) { if (p.event_id && S[i].id === p.event_id) return S[i]; }
    for (var j = 0; j < S.length; j++) {
      var g = norm(S[j].game), a = norm(p.away), h = norm(p.home);
      if (a && h && g.indexOf(a) >= 0 && g.indexOf(h) >= 0 && (!p.date || !S[j].date || Math.abs(new Date(S[j].date) - new Date(p.date)) <= 2 * 864e5)) return S[j];
    }
    return null;
  }
  function flip(r){ return r === 'win' ? 'loss' : (r === 'loss' ? 'win' : r); }
  function grade(p){
    var s = settledFor(p), q = null;
    if (s) { var sp = norm(s.pick); if (sp === norm(p.qiso_pick)) q = s.result; else if (sp === norm(p.other)) q = flip(s.result); }
    if (p.manual) return p.manual;
    if (p.choice === 'custom') return null;  // NB-41: custom picks are graded manually only
    if (q) return p.choice === 'agree' ? q : flip(q);
    return null;
  }
  function findPick(a, k){ for (var i = 0; i < a.length; i++) if (key(a[i]) === k) return a[i]; return null; }
  // attach signals chosen before AGREE/FADE to newly logged picks
  function attachPending(){
    var a = load(), pd = pend(), changed = false, pc = false;
    a.forEach(function(p){
      var k = key(p);
      if (!Array.isArray(p.signals) && Array.isArray(pd[k])) { p.signals = pd[k].slice(); changed = true; }
      if (pd[k] !== undefined && Array.isArray(p.signals)) { delete pd[k]; pc = true; }
    });
    if (changed) save(a);
    if (pc) savePend(pd);
  }
  function decorate(){
    attachPending();
    var a = load(), pd = pend();
    Array.prototype.forEach.call(document.querySelectorAll('#vs-games .vs-game'), function(card){
      var g = G[+card.dataset.i]; if (!g) return;
      var k = gkey(g), p = findPick(a, k);
      var sel = p ? (p.signals || []) : (pd[k] || []);
      var old = card.querySelector('.sig-chips'); if (old) old.remove();
      card.insertAdjacentHTML('beforeend', chips('data-sig-game', k, sel, 'Signals'));
    });
    Array.prototype.forEach.call(document.querySelectorAll('#vs-log tr'), function(tr){
      var b = tr.querySelector('[data-del]'); if (!b) return;
      var k = b.dataset.del, p = findPick(a, k); if (!p) return;
      var cell = tr.querySelector('.vs-sig-cell') || b.parentNode, old = cell.querySelector('.sig-chips'); if (old) old.remove();
      cell.insertAdjacentHTML('afterbegin', chips('data-sig-log', k, p.signals || [], ''));
    });
    renderPerf();
  }
  function renderPerf(){
    var tb = document.querySelector('#sig-perf-vs tbody'); if (!tb) return;
    var a = load(), tagged = 0;
    a.forEach(function(p){ if (Array.isArray(p.signals) && p.signals.length) tagged++; });
    SIGS.forEach(function(s){
      var w = 0, l = 0, n = 0;
      a.forEach(function(p){ if (Array.isArray(p.signals) && p.signals.indexOf(s) >= 0) { n++; var r = grade(p); if (r === 'win') w++; else if (r === 'loss') l++; } });
      var tr = tb.querySelector('tr[data-sig="' + s + '"]'); if (!tr) return;
      tr.querySelector('[data-c="w"]').textContent = w;
      tr.querySelector('[data-c="l"]').textContent = l;
      tr.querySelector('[data-c="pct"]').textContent = (w + l) ? (100 * w / (w + l)).toFixed(1) + '%' : '\u2014';
      tr.querySelector('[data-c="n"]').textContent = n;
    });
    var sum = document.getElementById('sig-perf-vs-sum');
    if (sum) sum.textContent = a.length + ' logged pick' + (a.length === 1 ? '' : 's') + ' \u00b7 ' + tagged + ' tagged with signals';
  }
  document.addEventListener('click', function(e){
    var t = e.target.closest ? e.target.closest('button.sig-chip') : null;
    if (t) {
      var s = t.dataset.sig;
      if (t.dataset.sigGame !== undefined) {
        var k = t.dataset.sigGame, a = load(), p = findPick(a, k);
        if (p) { p.signals = toggleIn(p.signals, s); save(a); }
        else { var pd = pend(); pd[k] = toggleIn(pd[k], s); savePend(pd); }
      } else if (t.dataset.sigLog !== undefined) {
        var b = load(); b.forEach(function(p){ if (key(p) === t.dataset.sigLog) p.signals = toggleIn(p.signals, s); }); save(b);
      } else return;
      setTimeout(decorate, 0);
      return;
    }
    // AGREE/FADE, grading and deletes re-render the cards; re-decorate afterwards
    setTimeout(decorate, 0);
  });
  function start(){ decorate(); setTimeout(decorate, 50); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  window.addEventListener('storage', function(e){ if (e.key === KEY || e.key === PEND) decorate(); });
})();
</script>'''

HISTORY_SIGNALS_JS = r'''<script id="rcr-signals-hist-js">
(function(){
  var KEY = 'rcr_human_vs_model_v1', HKEY = 'rcr_history_signals_v1';
__COMMON__
  function load(){ try { var a = JSON.parse(localStorage.getItem(KEY) || '[]'); return Array.isArray(a) ? a : []; } catch(e){ return []; } }
  function save(a){ try { localStorage.setItem(KEY, JSON.stringify(a)); } catch(e){} }
  function hload(){ try { var o = JSON.parse(localStorage.getItem(HKEY) || '{}'); return (o && typeof o === 'object') ? o : {}; } catch(e){ return {}; } }
  function hsave(o){ try { localStorage.setItem(HKEY, JSON.stringify(o)); } catch(e){} }
  function key(p){ return (p.event_id || p.game) + '|' + p.date; }
  var S = window.RCR_VS_SETTLED || [];
  function norm(s){ return String(s || '').toLowerCase().replace(/\s+win$/, '').replace(/[^a-z0-9]/g, ''); }
  function settledFor(p){
    for (var i = 0; i < S.length; i++) { if (p.event_id && S[i].id === p.event_id) return S[i]; }
    for (var j = 0; j < S.length; j++) {
      var g = norm(S[j].game), a = norm(p.away), h = norm(p.home);
      if (a && h && g.indexOf(a) >= 0 && g.indexOf(h) >= 0 && (!p.date || !S[j].date || Math.abs(new Date(S[j].date) - new Date(p.date)) <= 2 * 864e5)) return S[j];
    }
    return null;
  }
  function flip(r){ return r === 'win' ? 'loss' : (r === 'loss' ? 'win' : r); }
  function grade(p){
    var s = settledFor(p), q = null;
    if (s) { var sp = norm(s.pick); if (sp === norm(p.qiso_pick)) q = s.result; else if (sp === norm(p.other)) q = flip(s.result); }
    if (p.manual) return { r: p.manual, src: 'manual' };
    if (p.choice === 'custom') return { r: null, src: '' };  // NB-41
    if (q) return { r: p.choice === 'agree' ? q : flip(q), src: 'auto' };
    return { r: null, src: '' };
  }
  function decorateRows(){
    var h = hload();
    Array.prototype.forEach.call(document.querySelectorAll('#h-rows input.jn'), function(inp){
      var cell = inp.parentNode, k = inp.dataset.key, old = cell.querySelector('.sig-chips'); if (old) old.remove();
      cell.insertAdjacentHTML('beforeend', chips('data-sig-hist', k, h[k] || [], ''));
    });
    var body = document.getElementById('h-rows');
    if (body) { var head = body.closest('table').querySelector('thead tr'); var last = head && head.lastElementChild;
      if (last && last.textContent.indexOf('Signals') < 0) last.textContent = 'Journal Note + Signals'; }
  }
  function renderLog(){
    var tb = document.getElementById('sig-hist-log'); if (!tb) return;
    var a = load().slice().sort(function(x, y){ return String(y.ts).localeCompare(String(x.ts)); });
    if (!a.length) { tb.innerHTML = '<tr><td colspan="6" class="sig-note">No picks logged yet. Log picks with AGREE / FADE on <a href="/versus">Human vs. Model</a>.</td></tr>'; return; }
    tb.innerHTML = a.map(function(p){
      var g = grade(p), res = g.r || 'pending';
      return '<tr><td class="mono">' + sEsc(p.date) + '</td><td>' + sEsc(p.sport ? p.sport + ' \u00b7 ' : '') + sEsc(p.game) + '</td>' +
        '<td><b>' + sEsc(p.user_line || p.user_pick) + '</b></td><td>' + (p.choice === 'agree' ? 'AGREE' : (p.choice === 'custom' ? 'CUSTOM' : 'FADE')) + '</td>' +
        '<td>' + sEsc(String(res).toUpperCase()) + (g.src ? ' (' + g.src + ')' : '') + '</td>' +
        '<td>' + chips('data-sig-log', key(p), p.signals || [], '') + '</td></tr>';
    }).join('');
  }
  function renderPerf(){
    var tb = document.querySelector('#sig-perf-hist tbody'); if (!tb) return;
    var a = load(), tagged = 0;
    a.forEach(function(p){ if (Array.isArray(p.signals) && p.signals.length) tagged++; });
    SIGS.forEach(function(s){
      var w = 0, l = 0, n = 0;
      a.forEach(function(p){ if (Array.isArray(p.signals) && p.signals.indexOf(s) >= 0) { n++; var gr = grade(p).r; if (gr === 'win') w++; else if (gr === 'loss') l++; } });
      var tr = tb.querySelector('tr[data-sig="' + s + '"]'); if (!tr) return;
      tr.querySelector('[data-c="w"]').textContent = w;
      tr.querySelector('[data-c="l"]').textContent = l;
      tr.querySelector('[data-c="pct"]').textContent = (w + l) ? (100 * w / (w + l)).toFixed(1) + '%' : '\u2014';
      tr.querySelector('[data-c="n"]').textContent = n;
    });
    var sum = document.getElementById('sig-perf-hist-sum');
    if (sum) sum.textContent = a.length + ' logged pick' + (a.length === 1 ? '' : 's') + ' \u00b7 ' + tagged + ' tagged with signals \u00b7 Wins/Losses = graded results (auto-graded from QISO settled results or manual)';
  }
  function all(){ decorateRows(); renderLog(); renderPerf(); }
  document.addEventListener('click', function(e){
    var t = e.target.closest ? e.target.closest('button.sig-chip') : null; if (!t) return;
    var s = t.dataset.sig;
    if (t.dataset.sigHist !== undefined) { var h = hload(), k = t.dataset.sigHist; h[k] = toggleIn(h[k], s); if (!h[k].length) delete h[k]; hsave(h); decorateRows(); }
    else if (t.dataset.sigLog !== undefined) { var b = load(); b.forEach(function(p){ if (key(p) === t.dataset.sigLog) p.signals = toggleIn(p.signals, s); }); save(b); renderLog(); renderPerf(); }
  });
  var rowsEl = document.getElementById('h-rows');
  if (rowsEl && window.MutationObserver) new MutationObserver(function(){ decorateRows(); }).observe(rowsEl, { childList: true });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', all); else all();
  window.addEventListener('storage', function(e){ if (e.key === KEY || e.key === HKEY) all(); });
})();
</script>'''


def _fill(js: str) -> str:
    return js.replace('__COMMON__', _COMMON.replace('__SIGS__', json.dumps(SIGNALS)))


def versus_signals_js() -> str:
    return _fill(VERSUS_SIGNALS_JS)


def history_signals_js() -> str:
    return _fill(HISTORY_SIGNALS_JS)
