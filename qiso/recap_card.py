"""NB-33: Shareable Recap Cards (HTML5 Canvas PNG + Clipboard text) for /record and /versus.

Zero external dependencies. Generates a futuristic dark carbon-fiber HUD PNG (1200x630)
or copies a clean plain-text recap to the visitor's clipboard.
Research & tracking only — not betting advice.
"""
from __future__ import annotations

import json
from typing import Any, Dict

RECAP_CSS = '''<style id="rcr-recap-card-css">
.recap-bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:12px 0 18px;padding:12px 16px;
background:linear-gradient(90deg,rgba(0,255,136,.08),rgba(0,212,255,.06) 55%,rgba(8,12,18,.92));
border:1px solid rgba(0,255,136,.5);border-radius:6px;box-shadow:0 0 14px rgba(0,255,136,.16)}
.recap-title{font-family:'Orbitron',system-ui,sans-serif;font-size:.72rem;font-weight:700;letter-spacing:.14em;
text-transform:uppercase;color:#8bffc6;margin-right:auto}
.recap-btn{cursor:pointer;padding:7px 14px;border-radius:4px;font-family:'Orbitron',system-ui,sans-serif;
font-size:.66rem;font-weight:700;letter-spacing:.1em;text-transform:uppercase;transition:all .15s}
.recap-btn.png{background:rgba(0,255,136,.16);color:#8bffc6;border:1px solid #00ff88;box-shadow:0 0 10px rgba(0,255,136,.3)}
.recap-btn.png:hover{background:#00ff88;color:#04120c}
.recap-btn.copy{background:rgba(0,212,255,.14);color:#9fe9ff;border:1px solid rgba(0,212,255,.65)}
.recap-btn.copy:hover{background:#00d4ff;color:#03121a}
.recap-status{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:.76rem;color:#ffe08a}
</style>'''


def recap_bar_html(mode: str = 'record') -> str:
    label = 'Share QISO Record Recap Card' if mode == 'record' else 'Share Human vs. Model Recap Card'
    return (
        f'<div class="recap-bar" id="rcr-recap-bar" data-recap-mode="{mode}">'
        f'<span class="recap-title">{label}</span>'
        '<button type="button" class="recap-btn png" id="rcr-recap-png">Share Recap Card (PNG)</button>'
        '<button type="button" class="recap-btn copy" id="rcr-recap-copy">Copy Text Recap</button>'
        '<span class="recap-status" id="rcr-recap-status" aria-live="polite"></span>'
        '</div>'
    )


RECAP_JS = '''<script id="rcr-recap-card-js">
(function(){
  const bar = document.getElementById('rcr-recap-bar');
  if (!bar) return;
  const mode = bar.getAttribute('data-recap-mode') || 'record';
  const statusEl = document.getElementById('rcr-recap-status');
  const pngBtn = document.getElementById('rcr-recap-png');
  const copyBtn = document.getElementById('rcr-recap-copy');

  function getPayload(){
    const base = window.RCR_RECAP_DATA || {};
    if (mode === 'versus') {
      let entries = [];
      try { entries = JSON.parse(localStorage.getItem('rcr_human_vs_model_v1') || '[]') || []; } catch (e) {}
      let hw = 0, hl = 0, hp = 0;
      entries.forEach(x => {
        if (x.result === 'win') hw++;
        else if (x.result === 'loss') hl++;
        else if (x.result === 'push') hp++;
      });
      const htot = hw + hl;
      const hpct = htot ? ((hw * 100) / htot).toFixed(1) + '%' : '—';
      return {
        headline: 'HUMAN VS. QISO MODEL RECAP',
        bigLeftLabel: 'HUMAN LOGGED',
        bigLeftVal: hw + '–' + hl + (hp ? '–' + hp : ''),
        bigLeftSub: entries.length + ' logged picks · ' + hpct + ' win rate',
        bigRightLabel: 'QISO MODEL',
        bigRightVal: base.qiso_record || '1,013–573',
        bigRightSub: (base.qiso_pct || '63.9%') + ' across ' + (base.qiso_n || '1,586') + ' settled picks',
        lines: [
          'Human vs. Model Standings — Rock City Read · Powered by QISO',
          'Human: ' + hw + '–' + hl + (hp ? '–' + hp : '') + ' (' + hpct + ', ' + entries.length + ' logged)',
          'QISO Model: ' + (base.qiso_record || '1,013–573') + ' (' + (base.qiso_pct || '63.9%') + ' across ' + (base.qiso_n || '1,586') + ' settled picks)',
        ],
        sports: base.sports || [],
      };
    }
    return {
      headline: 'QISO LIVE WIN-LOSS RECAP',
      bigLeftLabel: 'ALL SETTLED PICKS',
      bigLeftVal: base.overall_record || '1,013–573',
      bigLeftSub: (base.overall_pct || '63.9%') + ' · ' + (base.overall_n || '1,586') + ' settled (' + (base.date_range || 'Nov 28–Dec 18') + ')',
      bigRightLabel: 'STRAIGHT-UP / CLV',
      bigRightVal: (base.winners_pct || '66.5%') + ' SU',
      bigRightSub: (base.winners_record || '901–453') + ' winners · ' + (base.clv_beat_pct || '41.3%') + ' beat close · Streak ' + (base.streak || 'L2'),
      lines: [
        'Rock City Read · Powered by QISO — Live Settled Record',
        'Overall: ' + (base.overall_record || '1,013–573') + ' (' + (base.overall_pct || '63.9%') + ') across ' + (base.overall_n || '1,586') + ' settled picks',
        'Straight-Up Winners: ' + (base.winners_record || '901–453') + ' (' + (base.winners_pct || '66.5%') + ') · Beat Close: ' + (base.clv_beat_pct || '41.3%'),
        'Streak: ' + (base.streak || 'L2') + ' · Last 10: ' + (base.last10 || '4–6'),
        'By Sport: ' + (base.sports || []).map(s => s.sport + ' ' + s.rec + ' (' + s.pct + ')').join(' | '),
      ],
      sports: base.sports || [],
    };
  }

  function setStatus(msg){
    if (statusEl) statusEl.textContent = msg;
    setTimeout(() => { if (statusEl && statusEl.textContent === msg) statusEl.textContent = ''; }, 3500);
  }

  function drawPng(p){
    const c = document.createElement('canvas');
    c.width = 1200; c.height = 630;
    const ctx = c.getContext('2d');
    if (!ctx) return;

    // Dark carbon background
    const bg = ctx.createLinearGradient(0, 0, 1200, 630);
    bg.addColorStop(0, '#070b12');
    bg.addColorStop(0.55, '#0c1524');
    bg.addColorStop(1, '#060a10');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, 1200, 630);

    // Subtle HUD diagonal grid
    ctx.strokeStyle = 'rgba(0, 212, 255, 0.06)';
    ctx.lineWidth = 1;
    for (let x = -630; x < 1800; x += 36) {
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x + 630, 630); ctx.stroke();
    }

    // Outer neon frame
    ctx.strokeStyle = '#00ff88';
    ctx.lineWidth = 3;
    ctx.strokeRect(24, 24, 1152, 582);
    ctx.strokeStyle = 'rgba(255, 184, 0, 0.55)';
    ctx.lineWidth = 1.5;
    ctx.strokeRect(34, 34, 1132, 562);

    // Header
    ctx.fillStyle = '#ffe08a';
    ctx.font = '700 22px Orbitron, system-ui, sans-serif';
    ctx.fillText('ROCK CITY READ  ·  POWERED BY QISO', 64, 88);
    ctx.fillStyle = '#9fe9ff';
    ctx.font = '700 34px Orbitron, system-ui, sans-serif';
    ctx.fillText(p.headline, 64, 138);

    // Two primary KPI boxes
    function box(x, y, w, h, border, lbl, val, sub, valColor){
      ctx.fillStyle = 'rgba(8, 14, 24, 0.92)';
      ctx.fillRect(x, y, w, h);
      ctx.strokeStyle = border;
      ctx.lineWidth = 2;
      ctx.strokeRect(x, y, w, h);
      ctx.fillStyle = '#94a3b8';
      ctx.font = '700 18px Orbitron, system-ui, sans-serif';
      ctx.fillText(lbl, x + 26, y + 40);
      ctx.fillStyle = valColor;
      ctx.font = '800 58px JetBrains Mono, monospace';
      ctx.fillText(val, x + 26, y + 112);
      ctx.fillStyle = '#cbd5e1';
      ctx.font = '600 20px system-ui, sans-serif';
      ctx.fillText(sub, x + 26, y + 154);
    }
    box(64, 174, 520, 182, '#00ff88', p.bigLeftLabel, p.bigLeftVal, p.bigLeftSub, '#7dffb3');
    box(616, 174, 520, 182, '#00d4ff', p.bigRightLabel, p.bigRightVal, p.bigRightSub, '#9fe9ff');

    // Sport breakdown pills
    const sp = (p.sports || []).slice(0, 6);
    if (sp.length) {
      ctx.fillStyle = '#ffe08a';
      ctx.font = '700 16px Orbitron, system-ui, sans-serif';
      ctx.fillText('SPORT BREAKDOWN', 64, 398);
      const colW = 176;
      sp.forEach((s, i) => {
        const sx = 64 + i * (colW + 10);
        ctx.fillStyle = 'rgba(10, 18, 30, 0.92)';
        ctx.fillRect(sx, 414, colW, 96);
        ctx.strokeStyle = 'rgba(0, 212, 255, 0.45)';
        ctx.lineWidth = 1.5;
        ctx.strokeRect(sx, 414, colW, 96);
        ctx.fillStyle = '#9fe9ff';
        ctx.font = '700 16px Orbitron, system-ui, sans-serif';
        ctx.fillText(s.sport, sx + 14, 442);
        ctx.fillStyle = '#f8fafc';
        ctx.font = '700 22px JetBrains Mono, monospace';
        ctx.fillText(s.rec, sx + 14, 474);
        ctx.fillStyle = '#7dffb3';
        ctx.font = '600 16px JetBrains Mono, monospace';
        ctx.fillText(s.pct, sx + 14, 498);
      });
    }

    // Footer
    ctx.fillStyle = '#94a3b8';
    ctx.font = '500 18px system-ui, sans-serif';
    ctx.fillText('qiso-forecasting.onrender.com  ·  Research & tracking only — not betting advice.', 64, 566);

    const a = document.createElement('a');
    a.download = 'rock-city-read-' + mode + '-recap.png';
    a.href = c.toDataURL('image/png');
    a.click();
    setStatus('Downloaded PNG recap card!');
  }

  if (pngBtn) {
    pngBtn.addEventListener('click', () => drawPng(getPayload()));
  }
  if (copyBtn) {
    copyBtn.addEventListener('click', async () => {
      const p = getPayload();
      const txt = p.lines.join('\n') + '\nhttps://qiso-forecasting.onrender.com/' + mode + '\nResearch & tracking only — not betting advice.';
      try {
        await navigator.clipboard.writeText(txt);
        setStatus('Copied recap to clipboard!');
      } catch (e) {
        setStatus('Copy blocked by browser — use PNG download.');
      }
    });
  }
})();
</script>'''


def recap_script(data: Dict[str, Any]) -> str:
    payload = json.dumps(data).replace('</', '<' + chr(92) + '/')
    return f'<script>window.RCR_RECAP_DATA = {payload};</script>' + RECAP_JS
