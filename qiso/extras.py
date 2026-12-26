"""Sidebar icons, SFX + theme toggles, and the Parlay Builder research slip (localStorage)."""
from __future__ import annotations

import re


def _icon(body: str) -> str:
    return ('<svg class="tool-svg" viewBox="0 0 32 32" width="30" height="30" aria-hidden="true" fill="none" stroke="#7de8ff" '
            'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="filter:drop-shadow(0 0 5px rgba(0,212,255,.9))">' + body + '</svg>')


ICON_BANKROLL = _icon('<path d="M4 27h24"/><path d="M5 22l6-7 5 4 6-9 5 3" stroke="#ffe08a"/><circle cx="27" cy="13" r="2" fill="#00ff88" stroke="none"/><path d="M4 5v22"/>')
ICON_LAB = _icon('<path d="M12 4h8M13 4v9L6 26a2 2 0 0 0 2 3h16a2 2 0 0 0 2-3l-7-13V4" stroke="#ffe08a"/><path d="M9.5 21h13" stroke="#00ff88"/><circle cx="14" cy="24.5" r="1.3" fill="#7de8ff" stroke="none"/><circle cx="18.5" cy="25.5" r="1" fill="#7de8ff" stroke="none"/>')
ICON_HISTORY = _icon('<path d="M7 4h14l5 5v19H7z" stroke="#ffe08a"/><path d="M21 4v5h5"/><path d="M11 14h11M11 19h11M11 24h7" stroke="#7de8ff"/>')
ICON_CLV = _icon('<circle cx="16" cy="16" r="11" stroke="#ffe08a"/><circle cx="16" cy="16" r="5"/><path d="M16 2v5M16 25v5M2 16h5M25 16h5" stroke="#00ff88"/>')
ICON_REPORT = _icon('<path d="M5 27h22" stroke="#ffe08a"/><rect x="7" y="15" width="4" height="12" stroke="#7de8ff"/><rect x="14" y="8" width="4" height="19" stroke="#00ff88"/><rect x="21" y="12" width="4" height="15" stroke="#7de8ff"/>')
ICON_SHARP = _icon('<path d="M18 3L7 18h8l-1 11 11-16h-8z" fill="#7dff5a" stroke="#b9ffd0"/>')

RAIL_EXTRAS_HTML = '''<div class="rail-extras" id="rail-extras">
<button type="button" class="rail-toggle" id="sfx-toggle" aria-pressed="false" title="Toggle interface sounds">SFX: OFF</button>
<button type="button" class="rail-toggle" id="theme-toggle" aria-pressed="false" title="Switch carbon / light theme">CARBON</button>
</div>'''

GLOBAL_CSS = '''<style id="qiso-global-extras-css">
.rail-extras{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:14px}
.rail-toggle{cursor:pointer;padding:8px 6px;font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.62rem;letter-spacing:.14em;
color:#d6f7ff;background:rgba(6,10,16,.85);border:1px solid rgba(0,212,255,.7);box-shadow:0 0 8px rgba(0,212,255,.35),inset 0 0 8px rgba(0,212,255,.12);
clip-path:polygon(6px 0,100% 0,100% calc(100% - 6px),calc(100% - 6px) 100%,0 100%,0 6px)}
.rail-toggle[aria-pressed="true"]{color:#0a0c10;background:linear-gradient(180deg,#fff1c2,#ffb800);border-color:#fff1c2;box-shadow:0 0 12px rgba(255,184,0,.8)}
.tool-svg{display:block}
#home-tools .tool-tab{min-height:86px !important}
#home-tools .tool-icon{display:flex;align-items:center;justify-content:center}
.slip-add{cursor:pointer;margin-left:6px;padding:2px 8px;font-family:'Orbitron',system-ui,sans-serif;font-size:.6rem;letter-spacing:.1em;font-weight:700;
color:#d6f7ff;background:rgba(6,10,16,.85);border:1px solid rgba(0,212,255,.75);box-shadow:0 0 6px rgba(0,212,255,.35);white-space:nowrap}
.slip-add.on{color:#02140e;background:linear-gradient(180deg,#d9fff1,#00ffb3);border-color:#d9fff1;box-shadow:0 0 10px rgba(0,255,179,.8)}
.top-card .slip-add{margin:8px 0 0;display:inline-block}
#slip-pill{position:fixed;right:18px;bottom:18px;z-index:90;cursor:pointer;display:flex;align-items:center;gap:8px;padding:10px 16px;
font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.72rem;letter-spacing:.14em;color:#e6fbff;
background:linear-gradient(180deg,rgba(10,16,24,.96),rgba(4,8,14,.98));border:1.5px solid #00d4ff;
box-shadow:0 0 12px rgba(0,212,255,.7),0 0 28px rgba(0,212,255,.3),inset 0 0 12px rgba(0,212,255,.15);
clip-path:polygon(10px 0,100% 0,100% calc(100% - 10px),calc(100% - 10px) 100%,0 100%,0 10px)}
#slip-pill b{min-width:22px;text-align:center;padding:1px 6px;color:#0a0c10;background:linear-gradient(180deg,#fff1c2,#ffb800);box-shadow:0 0 8px rgba(255,184,0,.8)}
/* NB-31 follow-up: no floating bottom-right pill. Parlay Slip lives in the homepage QISO TOOLS sidebar
   and, on subpages, as a compact button in the top navbar. */
#slip-pill{display:none !important}
button.tool-tab.slip-rail-tab{width:100%;cursor:pointer;margin-top:14px;font:inherit}
button.tool-tab.slip-rail-tab .slip-rail-count{font-family:'JetBrains Mono',ui-monospace,monospace !important;font-style:normal !important;font-size:.8rem !important;
background:none !important;-webkit-text-fill-color:#ffe08a !important;color:#ffe08a !important;filter:none !important;text-shadow:0 0 8px rgba(255,184,0,.8)}
button.nav-slip-btn{cursor:pointer;display:inline-flex;align-items:center;gap:6px;padding:6px 12px;white-space:nowrap;
font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.7rem;letter-spacing:.12em;color:#ffe08a;
background:linear-gradient(180deg,rgba(10,16,24,.96),rgba(4,8,14,.98));border:1px solid rgba(255,184,0,.85);
clip-path:polygon(8px 0,100% 0,100% calc(100% - 8px),calc(100% - 8px) 100%,0 100%,0 8px);
box-shadow:0 0 8px rgba(255,184,0,.35),inset 0 0 10px rgba(255,184,0,.08)}
button.nav-slip-btn:hover{box-shadow:0 0 14px rgba(255,184,0,.8)}
button.nav-slip-btn .slip-rail-count{font-family:'JetBrains Mono',ui-monospace,monospace;color:#fff1c2}
html[data-theme="light"] button.nav-slip-btn{background:#fff;color:#7a5200}
html[data-theme="light"] button.tool-tab.slip-rail-tab .slip-rail-count{color:#7a5200 !important;-webkit-text-fill-color:#7a5200 !important}
#slip-drawer{position:fixed;top:0;right:0;bottom:0;width:min(420px,94vw);z-index:95;transform:translateX(105%);transition:transform .25s cubic-bezier(.22,1,.36,1);
padding:20px 18px;overflow-y:auto;color:#f1f5f9;
background:repeating-linear-gradient(27deg,rgba(255,255,255,.06) 0 1px,transparent 1px 3px,rgba(0,0,0,.5) 3px 4px,transparent 4px 7px),linear-gradient(160deg,#12161c,#07090c);
border-left:2px solid #ffb800;box-shadow:-10px 0 30px rgba(0,0,0,.6),-2px 0 18px rgba(255,184,0,.35)}
#slip-drawer.open{transform:none}
#slip-drawer h2{margin:0 0 4px;font-size:1rem}
.slip-leg{display:flex;justify-content:space-between;gap:10px;padding:9px 10px;margin:8px 0;border:1px solid rgba(0,212,255,.4);background:rgba(4,8,14,.7)}
.slip-leg .rm{cursor:pointer;background:none;border:1px solid #ff3355;color:#ff8a9c;padding:0 8px}
.slip-leg small{display:block;color:#a9c7d6}
.slip-stats{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:12px 0}
.slip-stats div{padding:8px 10px;border:1px solid rgba(255,184,0,.5);background:rgba(4,8,14,.7)}
.slip-stats b{display:block;font-family:'JetBrains Mono',monospace;font-size:1.15rem;color:#ffe08a}
.slip-guard{margin:10px 0;padding:8px 10px;border:1px solid rgba(0,212,255,.35);background:rgba(4,8,14,.7);font-size:.78rem;color:#cbd5e1}
.slip-guard-head{display:flex;justify-content:space-between;gap:8px}
.slip-guard-bar{height:6px;margin:6px 0;background:rgba(255,255,255,.08)}
.slip-guard-bar i{display:block;height:100%}
.slip-guard small{display:block;color:#a9c7d6}
.slip-stats span{font-size:.7rem;text-transform:uppercase;letter-spacing:.1em;color:#cbd5e1}
#slip-stake{width:100%;padding:8px;background:rgba(6,10,16,.95);color:#f1f5f9;border:1px solid rgba(0,212,255,.7)}
.slip-actions{display:flex;gap:8px;margin-top:10px}
.slip-actions button{cursor:pointer;flex:1;padding:8px;font-family:'Orbitron',system-ui,sans-serif;font-size:.66rem;letter-spacing:.12em;background:rgba(6,10,16,.9);color:#d6f7ff;border:1px solid rgba(0,212,255,.7)}
@media (prefers-reduced-motion: reduce){#slip-drawer{transition:none}}
html[data-theme="light"] body{background-color:#e6eaf0 !important;color:#0f172a !important;
background-image:radial-gradient(ellipse 70% 38% at 50% 0%,rgba(56,130,200,.16),transparent 70%),
repeating-linear-gradient(27deg,rgba(255,255,255,.55) 0 1px,transparent 1px 3px,rgba(120,130,145,.18) 3px 4px,transparent 4px 7px),
repeating-linear-gradient(-27deg,rgba(255,255,255,.45) 0 1px,transparent 1px 3px,rgba(120,130,145,.14) 3px 4px,transparent 4px 7px),
linear-gradient(160deg,#f4f6f9 0%,#e3e7ee 55%,#eef1f5 100%) !important}
html[data-theme="light"] body::before{background:repeating-linear-gradient(0deg,rgba(20,60,100,.035) 0 1px,transparent 1px 3px) !important}
html[data-theme="light"] main,html[data-theme="light"] p,html[data-theme="light"] li,html[data-theme="light"] td{color:#0f172a}
html[data-theme="light"] .topbar{background:linear-gradient(180deg,#f8fafc,#e6eaf0) !important}
html[data-theme="light"] .muted,html[data-theme="light"] .tp-note,html[data-theme="light"] .clv-meta,html[data-theme="light"] .streak-meta{color:#334155 !important}
html[data-theme="light"] .first-screen,html[data-theme="light"] .card,html[data-theme="light"] .top-card,html[data-theme="light"] .clv-tracker,html[data-theme="light"] .table-wrap,
html[data-theme="light"] .tp-panel,html[data-theme="light"] .sim-panel,html[data-theme="light"] .home-sports,html[data-theme="light"] .sharp-panel,html[data-theme="light"] details{
background:linear-gradient(180deg,#ffffff,#eef1f6) !important;color:#0f172a !important;border-color:rgba(170,125,40,.75) !important}
html[data-theme="light"] .four-lines li,html[data-theme="light"] .clv-stat,html[data-theme="light"] .tp-kpi,html[data-theme="light"] .sim-kpi,html[data-theme="light"] .streak-card,html[data-theme="light"] .edge-batt{
background:linear-gradient(180deg,#ffffff,#edf0f5) !important;color:#0f172a !important}
html[data-theme="light"] h1,html[data-theme="light"] h2,html[data-theme="light"] h3{color:#1e293b !important;text-shadow:none !important}
html[data-theme="light"] th,html[data-theme="light"] .tp-table th{color:#7a5410 !important;background:#eef1f6 !important}
html[data-theme="light"] .tp-kpi .n,html[data-theme="light"] .sim-kpi .n,html[data-theme="light"] .clv-stat .n{color:#0f172a !important;text-shadow:none}
html[data-theme="light"] .spread-pick{color:#8a5a00 !important}
html[data-theme="light"] .res-win,html[data-theme="light"] .clv-stat.beat .n{color:#047a3e !important}
html[data-theme="light"] .res-loss,html[data-theme="light"] .clv-stat.miss .n{color:#b3122f !important}
html[data-theme="light"] .home-tools,html[data-theme="light"] .tool-tab{background-image:linear-gradient(135deg,#f8fafc,#e4e8ef 55%,#f1f4f8),linear-gradient(90deg,#00b34d 0%,#d4a017 45%,#c97a1a 58%,#d61f3c 100%) !important}
html[data-theme="light"] .tool-tab span:last-child,html[data-theme="light"] .home-tools-title{background:linear-gradient(180deg,#0b3a55,#0369a1 60%,#075985) !important;-webkit-background-clip:text !important;background-clip:text !important;filter:none}
html[data-theme="light"] .home-sport-btn,html[data-theme="light"] .sport-tab,html[data-theme="light"] .day-tab{background:linear-gradient(180deg,#fff,#eceff4) !important;color:#6b4a08 !important;text-shadow:none !important}
html[data-theme="light"] .nav-link{color:#334155 !important}
html[data-theme="light"] input,html[data-theme="light"] select,html[data-theme="light"] .jn{background:#fff !important;color:#0f172a !important}
html[data-theme="light"] #slip-drawer{background:linear-gradient(160deg,#f8fafc,#e6eaf0);color:#0f172a}
html[data-theme="light"] .streak-num{color:#047a3e}
html[data-theme="light"] .loss .streak-num{color:#b3122f}
</style>'''

GLOBAL_JS = r'''<script id="qiso-global-extras-js">
(function(){
  var LS = window.localStorage;
  function get(k, d){ try { var v = LS.getItem(k); return v === null ? d : v; } catch (e) { return d; } }
  function set(k, v){ try { LS.setItem(k, v); } catch (e) {} }
  function applyTheme(t){ document.documentElement.setAttribute('data-theme', t === 'light' ? 'light' : 'carbon');
    var b = document.getElementById('theme-toggle'); if (b) { b.textContent = t === 'light' ? 'LIGHT' : 'CARBON'; b.setAttribute('aria-pressed', t === 'light' ? 'true' : 'false'); } }
  applyTheme(get('qiso_theme', 'carbon'));
  var actx = null;
  function sfxOn(){ return get('qiso_sfx', 'off') === 'on'; }
  function tone(freq, dur, type, gain, delay){ if (!sfxOn()) return; try {
      unlockAudio();
      if (!actx) return;
      var t0 = actx.currentTime + (delay || 0), o = actx.createOscillator(), g = actx.createGain();
      o.type = type || 'square'; o.frequency.setValueAtTime(freq, t0); o.frequency.exponentialRampToValueAtTime(freq * 1.6, t0 + dur);
      g.gain.setValueAtTime(0.0001, t0); g.gain.exponentialRampToValueAtTime(gain || 0.05, t0 + 0.008); g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      o.connect(g); g.connect(actx.destination); o.start(t0); o.stop(t0 + dur + 0.02); } catch (e) {} }
  function unlockAudio(){ try {
      actx = actx || new (window.AudioContext || window.webkitAudioContext)();
      if (actx.state === 'suspended' && actx.resume) { var pr = actx.resume(); if (pr && pr.catch) pr.catch(function(){}); }
    } catch (e) {} }
  function click(){ tone(1400, 0.09, 'square', 0.18); }
  function chime(){ tone(880, 0.18, 'sine', 0.20); tone(1320, 0.22, 'sine', 0.18, 0.09); tone(1760, 0.3, 'sine', 0.16, 0.18); }
  function syncSfx(){ var b = document.getElementById('sfx-toggle'); if (b) { b.textContent = sfxOn() ? 'SFX: ON' : 'SFX: OFF'; b.setAttribute('aria-pressed', sfxOn() ? 'true' : 'false'); } }
  syncSfx();
  var SFX_SEL = '#sfx-toggle, #theme-toggle, .tool-tab, .home-sport-btn, .sport-tab, .day-tab, .top-card, .nav-link, .slip-add, .nav-slip-btn, .sim-run, .brief-tab, .rec-pill, .jn';
  var lastPointerSound = 0;
  function playFor(t){
    if (t.matches('.sport-tab[data-sport="SHARP"], a[href="/daily?sport=SHARP"]')) chime(); else click();
  }
  /* NB-31: play on pointerdown so link taps sound before the browser navigates away. */
  document.addEventListener('pointerdown', function(e){
    unlockAudio();
    var t = e.target.closest ? e.target.closest(SFX_SEL) : null;
    if (!t) return;
    if (t.id === 'sfx-toggle') { if (!sfxOn()) { set('qiso_sfx', 'on'); syncSfx(); chime(); } else { click(); set('qiso_sfx', 'off'); syncSfx(); } lastPointerSound = Date.now(); t.__sfxHandled = true; return; }
    lastPointerSound = Date.now();
    if (t.id === 'theme-toggle') { click(); return; }
    playFor(t);
  }, true);
  document.addEventListener('click', function(e){
    var t = e.target.closest ? e.target.closest(SFX_SEL) : null;
    if (!t) return;
    var recent = Date.now() - lastPointerSound < 800;
    if (t.id === 'sfx-toggle') {
      if (t.__sfxHandled) { t.__sfxHandled = false; return; }
      /* keyboard activation (no pointerdown) */
      if (!sfxOn()) { set('qiso_sfx', 'on'); syncSfx(); unlockAudio(); chime(); } else { set('qiso_sfx', 'off'); syncSfx(); }
      return;
    }
    if (t.id === 'theme-toggle') { var n = document.documentElement.getAttribute('data-theme') === 'light' ? 'carbon' : 'light'; set('qiso_theme', n); applyTheme(n); if (!recent) click(); return; }
    if (!recent) { unlockAudio(); playFor(t); }
  }, true);

  var SLIP_ICON = '<svg class="tool-svg" viewBox="0 0 32 32" width="30" height="30" aria-hidden="true" fill="none" stroke="#7de8ff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="filter:drop-shadow(0 0 5px rgba(0,212,255,.9))"><path d="M6 8h20l-2 18H8z" stroke="#ffe08a"/><path d="M11 8V6a5 5 0 0 1 10 0v2" stroke="#ffe08a"/><path d="M11 15h10M11 20h7" stroke="#00ff88"/></svg>';
  var SKEY = 'qiso_parlay_slip_v1';
  function legs(){ try { return JSON.parse(get(SKEY, '[]')) || []; } catch (e) { return []; } }
  function saveLegs(a){ set(SKEY, JSON.stringify(a)); }
  function dec(a){ return a > 0 ? 1 + a / 100 : 1 + 100 / Math.abs(a); }
  function amer(d){ if (!(d > 1)) return '—'; var a = d >= 2 ? (d - 1) * 100 : -100 / (d - 1); a = Math.round(a); return (a > 0 ? '+' : '') + a; }
  function mlFromProb(p){ if (!(p > 0 && p < 1)) return null; return p >= 0.5 ? -100 * p / (1 - p) : 100 * (1 - p) / p; }
  function esc(s){ return String(s || '').replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function txt(el){ return el ? el.textContent.replace(/\s+/g, ' ').trim() : ''; }
  function legFromCard(card){
    var matchup = txt(card.querySelector('.matchup'));
    var pick = txt(card.querySelector('.pick-call strong'));
    var m = txt(card.querySelector('.pick-call')).match(/\((\d+(?:\.\d+)?)%\)/);
    var spread = txt(card.querySelector('.spread-pick'));
    return { id: matchup + '|' + pick, league: txt(card.querySelector('.row-between strong')), matchup: matchup, pick: pick,
             prob: m ? parseFloat(m[1]) / 100 : null, line: spread && spread !== '—' ? spread : '' };
  }
  function legFromRow(tr){
    var tds = tr.children; if (!tds || tds.length < 5) return null;
    var matchup = txt(tds[1]).replace('Unlined / Non-D1', '').trim();
    var pick = txt(tds[2]).replace('+ Slip', '').replace('✓ In Slip', '').trim();
    var spread = txt(tr.querySelector('.spread-pick'));
    return { id: matchup + '|' + pick, league: txt(tds[0]), matchup: matchup, pick: pick, prob: null, line: spread && spread !== '—' ? spread : '' };
  }
  function addButtons(){
    document.querySelectorAll('.top-card').forEach(function(card){
      if (card.querySelector('.slip-add')) return;
      var b = document.createElement('button'); b.type = 'button'; b.className = 'slip-add'; b.textContent = '+ Slip';
      b.addEventListener('click', function(ev){ ev.stopPropagation(); toggle(legFromCard(card)); });
      card.appendChild(b);
    });
    document.querySelectorAll('table tbody tr[data-league]').forEach(function(tr){
      if (tr.querySelector('.slip-add') || tr.getAttribute('data-unlined') === '1') return;
      var leg = legFromRow(tr); if (!leg || !leg.pick || leg.pick === '—') return;
      var b = document.createElement('button'); b.type = 'button'; b.className = 'slip-add'; b.textContent = '+ Slip';
      b.addEventListener('click', function(ev){ ev.stopPropagation(); toggle(leg); });
      tr.children[2].appendChild(b);
    });
    syncButtons();
  }
  function toggle(leg){
    if (!leg || !leg.id) return;
    var a = legs(), i = -1; a.forEach(function(x, k){ if (x.id === leg.id) i = k; });
    if (i >= 0) a.splice(i, 1); else a.push(leg);
    saveLegs(a); syncButtons(); renderSlip();
  }
  function syncButtons(){
    var ids = legs().map(function(x){ return x.id; });
    document.querySelectorAll('.slip-add').forEach(function(b){
      var card = b.closest('.top-card'), leg = card ? legFromCard(card) : legFromRow(b.closest('tr'));
      var on = leg && ids.indexOf(leg.id) >= 0; b.classList.toggle('on', !!on); b.textContent = on ? '✓ In Slip' : '+ Slip';
    });
    var p = document.getElementById('slip-count'); if (p) p.textContent = '(' + legs().length + ')';
  }
  function ensureUI(){
    if (document.getElementById('slip-drawer')) return;
    var opener = document.createElement('button'); opener.type = 'button';
    var rail = document.getElementById('home-tools');
    var navLinks = document.querySelector('.topbar .nav-links') || document.querySelector('.nav-links');
    if (rail) {
      opener.className = 'tool-tab slip-rail-tab'; opener.id = 'slip-rail-tab';
      opener.innerHTML = '<span class="tool-icon" aria-hidden="true">' + SLIP_ICON + '</span><span>Parlay Slip <b class="slip-rail-count" id="slip-count">(0)</b></span>';
    } else {
      opener.className = 'nav-slip-btn'; opener.id = 'slip-nav-btn';
      opener.innerHTML = 'PARLAY SLIP <b class="slip-rail-count" id="slip-count">(0)</b>';
    }
    opener.setAttribute('aria-controls', 'slip-drawer'); opener.title = 'Open Parlay Slip';
    var dr = document.createElement('aside'); dr.id = 'slip-drawer'; dr.setAttribute('aria-label', 'Parlay builder research slip');
    dr.innerHTML = '<h2>Parlay Builder · Research Slip</h2><p style="color:#a9c7d6;font-size:.82rem">Saved in this browser. Combined odds use the posted sportsbook moneyline when QISO has one for the pick, otherwise QISO fair odds from the pick win probability. Research / tracking only; not betting advice.</p>' +
      '<div id="slip-legs"></div><div class="slip-stats"><div><b id="slip-odds">—</b><span>Combined American odds</span></div><div><b id="slip-prob">—</b><span>QISO combined win %</span></div>' +
      '<div><b id="slip-payout">—</b><span>Hypothetical payout</span></div><div><b id="slip-profit">—</b><span>Hypothetical profit</span></div></div>' +
      '<div id="slip-guard" class="slip-guard" aria-live="polite"></div>' +
      '<label style="font-size:.8rem">Stake ($)<input id="slip-stake" type="number" min="0" step="1" value="10"></label>' +
      '<div class="slip-actions"><button type="button" id="slip-clear">Clear slip</button><button type="button" id="slip-close">Close</button></div>';
    document.body.appendChild(dr);
    if (rail) { var rx = document.getElementById('rail-extras'); if (rx) rail.insertBefore(opener, rx); else rail.appendChild(opener); }
    else if (navLinks) navLinks.appendChild(opener);
    else document.body.appendChild(opener);
    opener.addEventListener('click', function(){ dr.classList.toggle('open'); try { document.dispatchEvent(new CustomEvent('rcr-slip-open')); } catch (e) {} });
    dr.querySelector('#slip-close').addEventListener('click', function(){ dr.classList.remove('open'); });
    dr.querySelector('#slip-clear').addEventListener('click', function(){ saveLegs([]); syncButtons(); renderSlip(); });
    dr.querySelector('#slip-stake').addEventListener('input', renderSlip);
    dr.querySelector('#slip-legs').addEventListener('click', function(e){ var b = e.target.closest('.rm'); if (!b) return; var a = legs(); a.splice(parseInt(b.dataset.i, 10), 1); saveLegs(a); syncButtons(); renderSlip(); });
  }
  function lookup(leg){
    var G = window.QISO_SLATE || [];
    for (var i = 0; i < G.length; i++) { var g = G[i]; if ((g.away + ' @ ' + g.home) === leg.matchup && String(g.pick).indexOf(leg.pick) === 0) return g; }
    return null;
  }
  function renderSlip(){
    var box = document.getElementById('slip-legs'); if (!box) return;
    var a = legs();
    function info(l){ var g = lookup(l); var p = (l.prob !== null && l.prob !== undefined) ? l.prob : (g ? g.p : null);
      var ml = g && g.ml !== null && g.ml !== undefined ? g.ml : null; return { p: p, ml: ml }; }
    box.innerHTML = a.length ? a.map(function(l, i){ var f = info(l);
        var odds = f.ml !== null ? ((f.ml > 0 ? '+' : '') + Math.round(f.ml)) + ' posted ML' : (f.p ? amer(mlFromProb(f.p)) + ' QISO fair' : 'no odds');
        return '<div class="slip-leg"><div><b>' + esc(l.pick) + '</b> <small>' + esc(l.league) + ' · ' + esc(l.matchup) + (l.line ? ' · ' + esc(l.line) : '') + '</small><small>' + (f.p ? 'QISO ' + (f.p * 100).toFixed(1) + '% · ' : 'QISO probability unavailable · ') + odds + '</small></div><button type="button" class="rm" data-i="' + i + '" aria-label="Remove leg">✕</button></div>'; }).join('')
      : '<p style="color:#a9c7d6">No legs yet. Use “+ Slip” on any lined game.</p>';
    var d = 1, prob = 1, haveP = a.length > 0, haveO = a.length > 0;
    a.forEach(function(l){ var f = info(l);
      if (f.ml !== null) d *= dec(f.ml); else if (f.p) d *= dec(mlFromProb(f.p)); else haveO = false;
      if (f.p) prob *= f.p; else haveP = false; });
    var stake = parseFloat(document.getElementById('slip-stake').value) || 0;
    document.getElementById('slip-odds').textContent = haveO ? amer(d) : '—';
    document.getElementById('slip-prob').textContent = haveP ? (prob * 100).toFixed(2) + '%' : '—';
    document.getElementById('slip-payout').textContent = haveO ? '$' + (stake * d).toFixed(2) : '—';
    document.getElementById('slip-profit').textContent = haveO ? '$' + (stake * (d - 1)).toFixed(2) : '—';
    renderGuard(a, info);
  }
  /* Kalshi Dec 26 combo expected-loss guardrail (paper/research): E[losses] = sum(1 - p_j) <= 1.0,
     8-leg soft cap, one leg per game. Display only; does not block adding legs. */
  function renderGuard(a, info){
    var g = document.getElementById('slip-guard'); if (!g) return;
    if (!a.length) { g.innerHTML = ''; return; }
    var el = 0, miss = 0, seen = {}, dup = false;
    a.forEach(function(l){ var f = info(l); var p = f.p;
      if (p && p > 0 && p <= 1) el += (1 - p); else miss++;
      var k = String(l.matchup || '').toLowerCase(); if (k) { if (seen[k]) dup = true; seen[k] = 1; } });
    var warn = [];
    if (miss) warn.push(miss + ' leg(s) missing a win probability');
    if (!miss && el > 1.0 + 1e-9) warn.push('Expected losses ' + el.toFixed(2) + ' exceed the 1.0 combo cap');
    if (a.length > 8) warn.push(a.length + ' legs exceeds the 8-leg soft cap');
    if (dup) warn.push('More than one leg from the same game (one leg per game)');
    var pct = miss ? 0 : Math.min(100, el * 100);
    var ok = !warn.length;
    g.innerHTML = '<div class="slip-guard-head"><span>Expected-loss guardrail &middot; &Sigma;(1 &minus; p) &le; 1.0</span><b style="color:' + (ok ? '#7dffbf' : '#ff8a9c') + '">' +
      (miss ? '—' : el.toFixed(2) + ' / 1.00') + '</b></div><div class="slip-guard-bar"><i style="width:' + pct.toFixed(1) + '%;background:' + (ok ? '#00ff88' : '#ff3355') + '"></i></div>' +
      '<small>' + a.length + ' leg(s) &middot; soft cap 8' + (warn.length ? ' &middot; ' + esc(warn.join(' · ')) : ' &middot; within guardrail') + '</small>';
  }
  function init(){ ensureUI(); addButtons(); renderSlip();
    var n = 0, iv = setInterval(function(){ addButtons(); if (++n > 6) clearInterval(iv); }, 700); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
  window.addEventListener('storage', function(e){ if (e.key === SKEY) { syncButtons(); renderSlip(); } });
})();
</script>'''


def apply_global_extras(doc: str, slate_json: str = '[]') -> str:
    if 'id="qiso-global-extras-css"' in doc or '<body' not in doc:
        return doc
    pre = ("<script id=\"qiso-theme-pre\">try{var t=localStorage.getItem('qiso_theme');"
           "document.documentElement.setAttribute('data-theme',t==='light'?'light':'carbon');}catch(e){}</script>")
    if '</head>' in doc:
        doc = doc.replace('</head>', pre + GLOBAL_CSS + LIGHT_CONTRAST_CSS + '</head>', 1)
    m = re.search(r'<body[^>]*>', doc)
    if m:
        data = '<script>window.QISO_SLATE = window.QISO_SLATE || ' + slate_json + ';</script>'
        doc = doc[:m.end()] + data + GLOBAL_JS + BOOK_TRACK_JS + doc[m.end():]
    return doc

LIGHT_CONTRAST_CSS = '''<style id="qiso-light-contrast-css">
html[data-theme="light"] .tool-tab span:last-child,html[data-theme="light"] .home-tools-title{background:none !important;color:#06283d !important;-webkit-text-fill-color:#06283d !important;filter:none !important;text-shadow:none !important;font-weight:800}
html[data-theme="light"] .home-sport-btn,html[data-theme="light"] .home-sport-btn span,html[data-theme="light"] .sport-tab,html[data-theme="light"] .day-tab,html[data-theme="light"] .brief-tab{color:#5a3a00 !important;text-shadow:none !important}
html[data-theme="light"] .home-sport-btn .hs-code,html[data-theme="light"] .sport-tab-count,html[data-theme="light"] .day-count{color:#064e78 !important;text-shadow:none !important}
html[data-theme="light"] .home-sports-title{color:#5a3a00 !important}
html[data-theme="light"] .rail-toggle{color:#064e78 !important;background:#fff !important}
html[data-theme="light"] .rail-toggle[aria-pressed="true"]{color:#0a0c10 !important}
html[data-theme="light"] .muted,html[data-theme="light"] .tp-note,html[data-theme="light"] .clv-meta,html[data-theme="light"] .clv-list .clv-meta,html[data-theme="light"] .streak-meta,
html[data-theme="light"] .edge-batt-foot,html[data-theme="light"] .sim-note,html[data-theme="light"] small,html[data-theme="light"] .site-logo-caption,html[data-theme="light"] .clv-tracker p,html[data-theme="light"] .sharp-note{color:#1f2d3d !important;opacity:1 !important}
html[data-theme="light"] .tp-kpi .l,html[data-theme="light"] .sim-kpi .l,html[data-theme="light"] .clv-stat .l,html[data-theme="light"] .streak-label,html[data-theme="light"] .edge-batt-head,html[data-theme="light"] .prob-meter-head{color:#1e3a4c !important}
html[data-theme="light"] .nav-link,html[data-theme="light"] .brand,html[data-theme="light"] .hud-status{color:#1f2d3d !important}
html[data-theme="light"] .streak-l10{color:#0f172a !important}
html[data-theme="light"] .edge-batt.neg .edge-batt-head b,html[data-theme="light"] .edge-batt.flat .edge-batt-head b{color:#9f1239 !important;text-shadow:none !important}
html[data-theme="light"] .edge-batt.pos .edge-batt-head b{color:#047a3e !important;text-shadow:none !important}
html[data-theme="light"] #slip-pill{background:#fff !important;color:#064e78 !important}
</style>'''

BOOK_TRACK_JS = r'''<script id="qiso-book-track-js">
(function(){
  var KEY = 'qiso_locked_tracked_v1';
  var DK = 'https://sportsbook.draftkings.com/', KALSHI = 'https://kalshi.com/';
  function get(){ try { return JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { return {}; } }
  function set(o){ try { localStorage.setItem(KEY, JSON.stringify(o)); } catch (e) {} }
  function txt(el){ return el ? el.textContent.replace(/\s+/g, ' ').trim() : ''; }
  function clean(s){ return String(s || '').replace('+ Slip', '').replace('\u2713 In Slip', '').replace('OPEN BOOK \u2197', '').replace('KALSHI \u2197', '').replace('\u2605 TRACKING', '').replace('\u2606 LOCK / TRACK', '').replace(/\s+/g, ' ').trim(); }
  function info(container){
    var card = container.closest ? container.closest('.top-card') : null;
    if (card) { var matchup = txt(card.querySelector('.matchup')); var pick = clean(txt(card.querySelector('.pick-call strong'))); return { id: matchup + '|' + pick, matchup: matchup, pick: pick }; }
    var tr = container.closest ? container.closest('tr') : null;
    if (tr && tr.children.length > 2) { var m = clean(txt(tr.children[1])).replace('Unlined / Non-D1', '').trim(); var p = clean(txt(tr.children[2])); return { id: m + '|' + p, matchup: m, pick: p }; }
    return null;
  }
  function esc(s){ return String(s || '').replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function bookLink(label, href){ var a = document.createElement('a'); a.className = 'book-open'; a.href = href; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.textContent = label; a.title = 'Opens in a new tab. Research & tracking only.'; return a; }
  function trackBtn(){ var b = document.createElement('button'); b.type = 'button'; b.className = 'lock-track'; b.title = 'Mark this pick as tracked (saved in this browser). Research & tracking only.'; return b; }
  function addButtons(){
    document.querySelectorAll('.top-card .slip-add').forEach(function(slip){
      if (slip.parentElement.querySelector('.lock-track')) return;
      var wrap = document.createElement('span'); wrap.className = 'card-actions';
      slip.parentElement.insertBefore(wrap, slip); wrap.appendChild(slip);
      wrap.appendChild(bookLink('OPEN BOOK \u2197', DK));
      wrap.appendChild(bookLink('KALSHI \u2197', KALSHI));
      wrap.appendChild(trackBtn());
    });
    document.querySelectorAll('table tbody tr[data-league] .slip-add').forEach(function(slip){
      if (slip.parentElement.querySelector('.lock-track')) return;
      slip.parentElement.appendChild(trackBtn());
    });
    sync();
  }
  function sync(){
    var t = get();
    document.querySelectorAll('.lock-track[data-for], .card-actions .lock-track, td .lock-track').forEach(function(b){
      var i = info(b); if (!i) return;
      var on = !!t[i.id]; b.classList.toggle('on', on); b.textContent = on ? '\u2605 TRACKING' : '\u2606 LOCK / TRACK'; b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    renderDrawer();
  }
  function renderDrawer(){
    var dr = document.getElementById('slip-drawer'); if (!dr) return;
    var box = document.getElementById('slip-track-tools');
    if (!box) {
      box = document.createElement('div'); box.id = 'slip-track-tools'; box.className = 'slip-track-list';
      var actions = dr.querySelector('.slip-actions'); dr.insertBefore(box, actions);
    }
    var t = get(), keys = Object.keys(t);
    box.innerHTML = '<div class="slip-actions" style="margin-top:0"><a class="book-open" style="flex:1;text-align:center;padding:8px" href="' + DK + '" target="_blank" rel="noopener noreferrer">OPEN BOOK \u2197</a>' +
      '<a class="book-open" style="flex:1;text-align:center;padding:8px" href="' + KALSHI + '" target="_blank" rel="noopener noreferrer">KALSHI \u2197</a></div>' +
      '<h3 style="font-size:.8rem;margin:12px 0 4px">Tracked picks (' + keys.length + ')</h3>' +
      (keys.length ? keys.map(function(k){ return '<div class="slip-leg"><div><b>' + esc(t[k].pick) + '</b> <small>' + esc(t[k].matchup) + '</small></div><button type="button" class="rm" data-untrack="' + esc(k) + '" aria-label="Stop tracking">\u2715</button></div>'; }).join('')
        : '<p style="color:#a9c7d6;font-size:.85rem">No tracked picks yet. Use \u201cLOCK / TRACK\u201d on a game.</p>') +
      '<p style="color:#a9c7d6;font-size:.75rem">Research &amp; tracking only; not betting advice.</p>';
  }
  document.addEventListener('click', function(e){
    var b = e.target.closest ? e.target.closest('.lock-track') : null;
    if (b) { e.stopPropagation(); var i = info(b); if (!i) return; var t = get(); if (t[i.id]) delete t[i.id]; else t[i.id] = { pick: i.pick, matchup: i.matchup }; set(t); sync(); return; }
    var u = e.target.closest ? e.target.closest('[data-untrack]') : null;
    if (u) { var t2 = get(); delete t2[u.getAttribute('data-untrack')]; set(t2); sync(); }
  }, true);
  function init(){ addButtons(); var n = 0, iv = setInterval(function(){ addButtons(); if (++n > 8) clearInterval(iv); }, 700);
    document.addEventListener('rcr-slip-open', function(){ setTimeout(renderDrawer, 0); }); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function(){ setTimeout(init, 50); }); else setTimeout(init, 50);
  window.addEventListener('storage', function(e){ if (e.key === KEY) sync(); });
})();
</script>'''

# NB-31: Parlay Slip sidebar icon placeholder (set in JS)
# NB-30: Human vs Model sidebar icon — human head (gold) vs QISO microchip (cyan), split by a gold "VS" bolt.
ICON_VERSUS = _icon(
    '<circle cx="8" cy="9" r="4" stroke="#ffe08a"/><path d="M2.5 25c0-5 2.5-8 5.5-8s5.5 3 5.5 8" stroke="#ffe08a"/>'
    '<rect x="19" y="7" width="10" height="10" rx="1.5" stroke="#7de8ff"/><rect x="22" y="10" width="4" height="4" fill="#00ff88" stroke="none"/>'
    '<path d="M21 7V4M24 7V4M27 7V4M21 17v3M24 17v3M27 17v3M19 10h-2.5M19 14h-2.5M29 10h2M29 14h2" stroke="#7de8ff" stroke-width="1.4"/>'
    '<path d="M16.5 3l-2 12h3l-2 13" stroke="#f0b849" stroke-width="1.6"/>'
)


# NB-31: Win-Loss sidebar icon — trophy (gold) over W/L result bars (green wins, red losses).
ICON_RECORD = _icon(
    '<path d="M11 4h10v6a5 5 0 0 1-10 0z" stroke="#ffe08a"/><path d="M11 6H7.5a2.5 2.5 0 0 0 3.5 4M21 6h3.5a2.5 2.5 0 0 1-3.5 4" stroke="#ffe08a"/>'
    '<path d="M16 15v3M12.5 19h7" stroke="#ffe08a"/>'
    '<path d="M4 28h24" stroke="#7de8ff" stroke-width="1.4"/>'
    '<rect x="5" y="24" width="3.5" height="4" fill="#00ff88" stroke="none"/><rect x="10" y="22" width="3.5" height="6" fill="#00ff88" stroke="none"/>'
    '<rect x="15" y="25" width="3.5" height="3" fill="#ff3355" stroke="none"/><rect x="20" y="22.5" width="3.5" height="5.5" fill="#00ff88" stroke="none"/>'
    '<rect x="25" y="25.5" width="3" height="2.5" fill="#ff3355" stroke="none"/>'
)
