"""RCR / Rock City Read branding: carbon-fiber logo, static assets, and the site-wide RCR theme.

Primary logo: carbon-fiber "RCR - ROCK CITY READ / THE FUTURE OF PREDICTIVE INTELLIGENCE /
POWERED BY QISO" emblem (static/rcr-qiso-logo.jpg), cropped tight around the emblem.
Spare asset: static/rcr-banner-alt.jpg (black-and-gold RCR banner).
"""
from __future__ import annotations

import re

LOGO_PATH = '/static/rcr-qiso-logo.jpg'
ALT_LOGO_PATH = '/static/rcr-banner-alt.jpg'
LOGO_ALT = 'RCR Rock City Read — Powered by QISO'
LOGO_W, LOGO_H = 1080, 605

LOGO_CSS = (
    '.site-logo-wrap{display:flex;flex-direction:column;align-items:center;margin:0 0 22px}'
    '.site-logo{display:block;max-width:380px;width:100%;height:auto;border-radius:10px;'
    'border:1px solid rgba(212,162,76,.75);'
    'box-shadow:0 0 0 1px rgba(56,189,248,.18),0 0 18px rgba(212,162,76,.22),0 8px 24px rgba(0,0,0,.55)}'
    '.site-logo-caption{margin-top:8px;color:#7dd3fc;font-size:.76rem;letter-spacing:.2em;'
    'text-transform:uppercase;font-weight:700;text-shadow:0 0 8px rgba(56,189,248,.55)}'
    # signature gold bar flanked by green (left) and red (right) glowing lines, like the logo
    '.rcr-divider{display:flex;align-items:center;gap:8px;width:min(460px,92%);margin-top:10px}'
    '.rcr-divider::before,.rcr-divider::after{content:"";flex:1;height:2px;border-radius:2px}'
    '.rcr-divider::before{background:linear-gradient(90deg,rgba(34,229,104,0),#22e568);box-shadow:0 0 8px rgba(34,229,104,.65)}'
    '.rcr-divider::after{background:linear-gradient(90deg,#ff3b3b,rgba(255,59,59,0));box-shadow:0 0 8px rgba(255,59,59,.6)}'
    '.rcr-divider span{width:64px;height:2px;border-radius:2px;background:linear-gradient(90deg,#d4a24c,#f0b849,#d4a24c);'
    'box-shadow:0 0 8px rgba(240,184,73,.7)}'
    '@media (max-width:480px){.site-logo{max-width:300px}}'
)

# Site-wide RCR theme: dark carbon-fiber weave backdrop, metallic gold headings, thin gold/copper +
# electric-blue outlines, subtle green/red glowing accent lines, dark carbon-glass card interiors.
THEME_CSS = """
:root{--rcr-gold:#f0b849;--rcr-copper:#d4a24c;--rcr-blue:#38bdf8;--rcr-green:#22e568;--rcr-red:#ff3b3b;
--rcr-glass:rgba(8,10,14,.90);--rcr-line:rgba(212,162,76,.55)}
body{background-color:#0b0d10 !important;color:#f1f5f9;
background-image:
repeating-linear-gradient(27deg,#13171d 0 2px,transparent 2px 6px),
repeating-linear-gradient(-27deg,#0e1116 0 2px,transparent 2px 6px),
repeating-linear-gradient(90deg,rgba(255,255,255,.018) 0 1px,transparent 1px 6px),
repeating-linear-gradient(0deg,rgba(0,0,0,.22) 0 1px,transparent 1px 6px) !important;
background-size:12px 12px,12px 12px,6px 6px,6px 6px !important;background-attachment:fixed}
.topbar{background:rgba(6,8,11,.92) !important;border-bottom:1px solid var(--rcr-line) !important;
box-shadow:0 1px 0 rgba(56,189,248,.18),0 4px 18px rgba(0,0,0,.45)}
.brand strong{color:var(--rcr-gold) !important;letter-spacing:.02em;text-shadow:0 0 10px rgba(240,184,73,.25)}
.brand span{color:var(--rcr-blue) !important;font-weight:700;text-shadow:0 0 8px rgba(56,189,248,.45)}
h1,h2,h3,summary,.card h3,.clv-tracker h2{color:var(--rcr-gold) !important}
h1{letter-spacing:.01em;text-shadow:0 0 14px rgba(240,184,73,.18)}
.nav-link{color:#bae6fd !important;border:1px solid transparent}
.nav-link.active,.nav-link:hover{background:rgba(56,189,248,.10) !important;color:#e0f2fe !important;
border-color:rgba(56,189,248,.55) !important;box-shadow:0 0 10px rgba(56,189,248,.22)}
.first-screen,.banner,.card,.voice-bar,details,.top-card,.table-wrap,.summary,.table,.clv-tracker,.unlined-section{
background:var(--rcr-glass) !important;border:1px solid var(--rcr-line) !important;
box-shadow:0 0 0 1px rgba(56,189,248,.06),0 6px 22px rgba(0,0,0,.45),inset 0 1px 0 rgba(240,184,73,.08)}
.first-screen{border-width:1.5px !important;border-color:rgba(240,184,73,.7) !important;
box-shadow:0 0 18px rgba(212,162,76,.14),0 8px 26px rgba(0,0,0,.5)}
.four-lines li{background:rgba(12,15,20,.92) !important;border:1px solid rgba(56,189,248,.18);
border-left:3px solid var(--rcr-copper) !important}
.four-lines li:nth-child(2){border-left-color:var(--rcr-green) !important;box-shadow:inset 3px 0 8px -4px rgba(34,229,104,.6)}
.four-lines li:nth-child(4){border-left-color:var(--rcr-blue) !important}
.top-card{border-top:2px solid var(--rcr-copper) !important;position:relative}
.top-card:nth-child(odd){box-shadow:0 -1px 10px rgba(34,229,104,.18),0 6px 22px rgba(0,0,0,.45)}
.top-card:nth-child(even){box-shadow:0 -1px 10px rgba(255,59,59,.14),0 6px 22px rgba(0,0,0,.45)}
.clv-tracker{border-left:2px solid var(--rcr-green) !important}
.clv-stat{background:rgba(12,15,20,.92) !important;border:1px solid rgba(56,189,248,.22) !important}
th{background:rgba(14,17,22,.96) !important;color:var(--rcr-gold) !important;border-bottom:1px solid var(--rcr-line) !important}
td{border-bottom:1px solid rgba(148,163,184,.14) !important}
tbody tr:hover td{background:rgba(56,189,248,.05)}
.muted,.clv-stat .l{color:#cbd5e1 !important}
button,.btn{background:linear-gradient(180deg,#f0b849,#d4a24c) !important;color:#0b0d10 !important;
border:1px solid #f6cf7a !important;box-shadow:0 0 10px rgba(240,184,73,.25)}
.btn-sec,.btn-small,button.btn-sec{background:rgba(10,14,20,.9) !important;color:#e0f2fe !important;
border:1px solid rgba(56,189,248,.55) !important;box-shadow:0 0 8px rgba(56,189,248,.15)}
.pill{background:rgba(10,14,20,.9) !important;color:#cbd5e1 !important;border:1px solid rgba(56,189,248,.35) !important}
.pill.active{background:linear-gradient(180deg,#f0b849,#d4a24c) !important;color:#0b0d10 !important;border-color:#f6cf7a !important}
.controls input,.voice-bar input{background:rgba(8,10,14,.95) !important;color:#f1f5f9 !important;
border:1px solid rgba(56,189,248,.4) !important}
pre{background:rgba(5,7,10,.95) !important;border:1px solid rgba(212,162,76,.3)}
.badge.high,.pill.ok,.spread-badge.active{box-shadow:0 0 8px rgba(34,229,104,.35);border:1px solid rgba(34,229,104,.55)}
.spread-badge.active{border-left:2px solid var(--rcr-green) !important}
.spread-badge.market{border:1px solid rgba(148,163,184,.35)}
.clv-pos{box-shadow:0 0 8px rgba(34,229,104,.35)}
.clv-neg{box-shadow:0 0 8px rgba(255,59,59,.35)}
.badge.unlined{border:1px solid rgba(148,163,184,.4)}
.alert-banner{border:1px solid rgba(255,59,59,.55) !important}
::selection{background:rgba(240,184,73,.35)}
"""


HUD_CSS = """

/* NB-29 table fit: headers, league cells and badges stay on one line; wrapper scrolls horizontally if needed */
.table-wrap,.table{overflow-x:auto !important}
.table-wrap table,.table table{width:100% !important;table-layout:auto}
.table-wrap th,.table th{white-space:nowrap !important;overflow-wrap:normal !important;word-break:keep-all !important}
.table-wrap td:first-child,.table td:first-child{white-space:nowrap !important}
.table-wrap td .badge,.table td .badge,.table-wrap .clv-badge,.table .clv-badge,.table-wrap .spread-badge,.table .spread-badge{white-space:nowrap !important;overflow-wrap:normal !important}
.table-wrap td,.table td{overflow-wrap:break-word;vertical-align:top}
.table-wrap td:nth-child(2),.table td:nth-child(2){min-width:190px}
.table-wrap td:last-child,.table td:last-child{min-width:110px;max-width:220px;font-size:.84rem}


/* ===== NB-29: futuristic RCR / QISO sports-intelligence HUD ===== */
:root{--hud-gold:#f0b849;--hud-copper:#c8803a;--hud-cyan:#38bdf8;--hud-green:#22e568;--hud-red:#ff3b3b;
--hud-glass:rgba(8,12,18,.88);--hud-cut:14px;
--hud-chamfer:polygon(var(--hud-cut) 0,100% 0,100% calc(100% - var(--hud-cut)),calc(100% - var(--hud-cut)) 100%,0 100%,0 var(--hud-cut));
--hud-carbon:
 repeating-linear-gradient(27deg,rgba(255,255,255,.075) 0 1px,transparent 1px 3px,rgba(0,0,0,.55) 3px 4px,transparent 4px 7px),
 repeating-linear-gradient(-27deg,rgba(255,255,255,.055) 0 1px,transparent 1px 3px,rgba(0,0,0,.6) 3px 4px,transparent 4px 7px),
 repeating-linear-gradient(90deg,rgba(255,255,255,.025) 0 1px,transparent 1px 7px),
 linear-gradient(135deg,#151a21 0%,#0a0d11 50%,#141920 100%);
--hud-metal:linear-gradient(180deg,#fff6cf 0%,#ffe08a 18%,#f0b849 38%,#fff3c4 50%,#d4892a 62%,#a85f1c 80%,#f3c46a 100%)}

/* --- metallic carbon-fiber backdrop with ambient blue/gold glow --- */
body{background-color:#07090c !important;
background-image:
 radial-gradient(ellipse 70% 38% at 50% 0%,rgba(56,189,248,.16),transparent 70%),
 radial-gradient(ellipse 42% 30% at 18% 8%,rgba(240,184,73,.12),transparent 70%),
 radial-gradient(ellipse 42% 30% at 82% 8%,rgba(212,90,60,.08),transparent 70%),
 repeating-linear-gradient(27deg,rgba(255,255,255,.06) 0 1px,transparent 1px 3px,rgba(0,0,0,.5) 3px 4px,transparent 4px 7px),
 repeating-linear-gradient(-27deg,rgba(255,255,255,.045) 0 1px,transparent 1px 3px,rgba(0,0,0,.55) 3px 4px,transparent 4px 7px),
 repeating-linear-gradient(90deg,rgba(255,255,255,.022) 0 1px,transparent 1px 7px),
 linear-gradient(160deg,#12161c 0%,#07090c 55%,#10141a 100%) !important;
background-size:auto,auto,auto,14px 14px,14px 14px,7px 7px,auto !important;background-attachment:fixed !important;
font-family:'Rajdhani','Segoe UI',system-ui,-apple-system,sans-serif !important;font-weight:500;letter-spacing:.01em}
body::before{content:"";position:fixed;inset:0;pointer-events:none;z-index:0;
background:repeating-linear-gradient(0deg,rgba(56,189,248,.025) 0 1px,transparent 1px 4px)}
main{position:relative;z-index:1}

/* --- typography --- */
h1,h2,h3,.clv-tracker h2,.card h3,summary,.site-logo-caption{
font-family:'Orbitron','Rajdhani',system-ui,sans-serif !important;font-weight:700 !important;
letter-spacing:.08em;text-transform:uppercase}
h1,h2,.clv-tracker h2,summary{
background:var(--hud-metal) !important;-webkit-background-clip:text !important;background-clip:text !important;
color:transparent !important;-webkit-text-fill-color:transparent;
filter:drop-shadow(0 0 6px rgba(240,184,73,.35)) drop-shadow(0 1px 0 rgba(0,0,0,.8));
background-size:100% 200% !important}
h1{font-size:1.7rem !important;position:relative;padding-left:16px}
h2{font-size:1.25rem !important;position:relative;padding-left:14px}
h1::before,h2::before{content:"";position:absolute;left:0;top:.18em;bottom:.18em;width:4px;
background:linear-gradient(180deg,var(--hud-cyan),var(--hud-gold));box-shadow:0 0 10px rgba(56,189,248,.7);
clip-path:polygon(0 0,100% 12%,100% 88%,0 100%)}
h3{color:#ffd98a !important;font-size:.95rem !important;text-shadow:0 0 8px rgba(240,184,73,.3)}
.spread-pick,.spread-row,.clv-stat .n,.prob-meter-val,.clv-badge,.odds,code,pre,
td:nth-child(n) .spread-pick{font-family:'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,monospace !important}
.clv-badge,.badge,.spread-badge,.pill{font-family:'Rajdhani',system-ui,sans-serif !important;letter-spacing:.06em;text-transform:uppercase}
.muted,.clv-meta{letter-spacing:.02em}

/* shiny metallic sheen sweep on section titles */
@keyframes hud-sheen{0%{background-position:0% 0%}50%{background-position:0% 100%}100%{background-position:0% 0%}}
h1,h2,.clv-tracker h2{animation:hud-sheen 7s ease-in-out infinite}
@media (prefers-reduced-motion:reduce){h1,h2,.clv-tracker h2,.brand strong{animation:none !important}}

/* --- top HUD bar --- */
.topbar{position:sticky;top:0;z-index:50;background:
 linear-gradient(180deg,rgba(10,14,20,.96),rgba(5,7,10,.94)) !important;
 border-bottom:1px solid rgba(240,184,73,.55) !important;
 box-shadow:0 1px 0 rgba(56,189,248,.35),0 0 22px rgba(56,189,248,.10),0 6px 20px rgba(0,0,0,.6) !important;
 padding:10px 22px !important}
.topbar::after{content:"";position:absolute;left:0;right:0;bottom:-3px;height:2px;
background:linear-gradient(90deg,transparent,rgba(56,189,248,0) 0%,#38bdf8 20%,#00d4ff 50%,#38bdf8 80%,transparent);
box-shadow:0 0 10px rgba(0,212,255,.55);opacity:.9}
.hud-status{display:inline-flex;align-items:center;gap:8px;margin-left:auto;margin-right:18px;
font-family:'Orbitron',system-ui,sans-serif;font-size:.68rem;font-weight:700;letter-spacing:.18em;color:#9ff7bd;
padding:5px 12px;border:1px solid rgba(34,229,104,.45);background:rgba(6,20,12,.7);
clip-path:polygon(7px 0,100% 0,calc(100% - 7px) 100%,0 100%);text-shadow:0 0 8px rgba(34,229,104,.6)}
.hud-dot{width:8px;height:8px;border-radius:50%;background:var(--hud-green);box-shadow:0 0 8px var(--hud-green),0 0 16px rgba(34,229,104,.7);
animation:hud-pulse 1.6s ease-in-out infinite}
@keyframes hud-pulse{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.45;transform:scale(.8)}}
.nav-links{gap:6px !important}
.nav-link{font-family:'Orbitron',system-ui,sans-serif !important;font-size:.74rem !important;font-weight:600;
letter-spacing:.12em;text-transform:uppercase;border-radius:0 !important;padding:8px 18px !important;
clip-path:polygon(9px 0,100% 0,calc(100% - 9px) 100%,0 100%);
background:linear-gradient(180deg,rgba(20,26,34,.9),rgba(8,11,16,.9)) !important;
box-shadow:inset 0 0 0 1px rgba(56,189,248,.35);color:#bfe6fb !important;transition:all .18s}
.nav-link.active,.nav-link:hover{background:linear-gradient(180deg,rgba(56,189,248,.28),rgba(56,189,248,.08)) !important;
color:#fff !important;box-shadow:inset 0 0 0 1px var(--hud-cyan),0 0 14px rgba(56,189,248,.45) !important;
text-shadow:0 0 8px rgba(56,189,248,.8)}
.nav-link.active{background:linear-gradient(180deg,#ffe08a,#d4892a) !important;color:#0a0c10 !important;
box-shadow:inset 0 0 0 1px #fff1c2,0 0 16px rgba(240,184,73,.55) !important;text-shadow:none}

/* --- navbar brand: shiny metallic lettering inside chamfered carbon-fiber box --- */
.brand{position:relative;display:inline-flex;align-items:center;gap:10px;padding:7px 20px 7px 18px;
background:var(--hud-carbon) !important;background-size:14px 14px,14px 14px,7px 7px,auto !important;
clip-path:polygon(10px 0,100% 0,100% calc(100% - 10px),calc(100% - 10px) 100%,0 100%,0 10px);
box-shadow:inset 0 0 0 1.5px rgba(240,184,73,.85),inset 0 1px 0 rgba(255,246,207,.35),inset 0 -1px 0 rgba(168,95,28,.6);
filter:drop-shadow(0 0 1px #f0b849) drop-shadow(0 0 8px rgba(240,184,73,.35))}
.brand::before,.brand::after{content:"";position:absolute;width:9px;height:9px;pointer-events:none}
.brand::before{left:3px;top:3px;border-left:2px solid var(--hud-cyan);border-top:2px solid var(--hud-cyan);box-shadow:-1px -1px 6px rgba(56,189,248,.7)}
.brand::after{right:3px;bottom:3px;border-right:2px solid var(--hud-gold);border-bottom:2px solid var(--hud-gold)}
.brand strong{font-family:'Orbitron',system-ui,sans-serif !important;font-weight:800 !important;font-size:1.02rem !important;
letter-spacing:.14em;text-transform:uppercase;position:relative;
background:linear-gradient(180deg,#ffffff 0%,#fff4c2 14%,#ffd76a 30%,#c8803a 46%,#fffbe8 52%,#ffe08a 60%,#d4892a 80%,#f7d98a 100%) !important;
background-size:100% 220% !important;
-webkit-background-clip:text !important;background-clip:text !important;color:transparent !important;-webkit-text-fill-color:transparent;
filter:drop-shadow(0 0 1px rgba(255,250,230,.9)) drop-shadow(0 0 7px rgba(240,184,73,.65)) drop-shadow(0 1px 0 #000);
animation:hud-shimmer 4.5s ease-in-out infinite}
@keyframes hud-shimmer{0%,100%{background-position:0% 0%}50%{background-position:0% 100%}}
.brand span{font-family:'JetBrains Mono',ui-monospace,monospace !important;font-size:.72rem !important;letter-spacing:.2em;
color:#7dd3fc !important;padding:2px 7px;border:1px solid rgba(56,189,248,.55);background:rgba(56,189,248,.08);
text-shadow:0 0 8px rgba(56,189,248,.8)}

/* --- hero logo: blended into backdrop, chamfered metallic frame, flanking laser lines --- */
.site-logo-wrap{position:relative;margin:6px 0 26px !important;padding:10px 0 0}
.site-logo-wrap::before{content:"";position:absolute;left:50%;top:46%;width:min(760px,96%);height:120%;transform:translate(-50%,-50%);
background:radial-gradient(ellipse at center,rgba(56,189,248,.20),rgba(240,184,73,.10) 40%,transparent 70%);
filter:blur(6px);z-index:-1;pointer-events:none}
.logo-frame{position:relative;display:flex;align-items:center;justify-content:center;gap:0;width:100%}
.logo-laser{flex:1;height:2px;max-width:320px;position:relative}
.logo-laser.left{background:linear-gradient(90deg,rgba(34,229,104,0),rgba(34,229,104,.85) 70%,#9dffbe);
box-shadow:0 0 10px rgba(34,229,104,.8),0 0 22px rgba(34,229,104,.35)}
.logo-laser.right{background:linear-gradient(90deg,#ffb0b0,rgba(255,59,59,.85) 30%,rgba(255,59,59,0));
box-shadow:0 0 10px rgba(255,59,59,.8),0 0 22px rgba(255,59,59,.35)}
.logo-laser::after{content:"";position:absolute;top:50%;width:7px;height:7px;transform:translateY(-50%) rotate(45deg)}
.logo-laser.left::after{right:-2px;background:#c8ffd9;box-shadow:0 0 10px #22e568}
.logo-laser.right::after{left:-2px;background:#ffd0d0;box-shadow:0 0 10px #ff3b3b}
.site-logo{max-width:400px !important;border-radius:0 !important;border:none !important;
clip-path:polygon(18px 0,calc(100% - 18px) 0,100% 18px,100% calc(100% - 18px),calc(100% - 18px) 100%,18px 100%,0 calc(100% - 18px),0 18px);
-webkit-mask-image:radial-gradient(ellipse 78% 82% at 50% 50%,#000 62%,rgba(0,0,0,.85) 80%,transparent 100%);
mask-image:radial-gradient(ellipse 78% 82% at 50% 50%,#000 62%,rgba(0,0,0,.85) 80%,transparent 100%);
box-shadow:none !important;filter:drop-shadow(0 0 18px rgba(240,184,73,.28)) drop-shadow(0 0 34px rgba(56,189,248,.18))}
.site-logo-caption{font-size:.72rem !important;letter-spacing:.42em !important;color:#7dd3fc !important;margin-top:4px !important}
.rcr-divider{width:min(560px,92%) !important}
.rcr-divider::before,.rcr-divider::after,.rcr-divider span{height:2px !important}
@media (max-width:640px){.logo-laser{display:none}.hud-status{display:none}.brand strong{font-size:.86rem !important;letter-spacing:.08em}}

/* --- chamfered HUD panels with corner ticks --- */
.first-screen,.banner,.card,.voice-bar,details,.top-card,.summary,.clv-tracker,.unlined-section,.alert-banner{
border-radius:0 !important;background:
 linear-gradient(180deg,rgba(240,184,73,.05),transparent 30%),
 var(--hud-glass) !important;
border:1px solid rgba(212,162,76,.55) !important;
clip-path:var(--hud-chamfer);
box-shadow:inset 0 0 0 1px rgba(56,189,248,.10),inset 0 0 28px rgba(56,189,248,.04),0 10px 30px rgba(0,0,0,.55) !important;
position:relative}
.table-wrap,.table{border-radius:0 !important;background:var(--hud-glass) !important;
border:1px solid rgba(212,162,76,.55) !important;box-shadow:inset 0 0 0 1px rgba(56,189,248,.10),0 10px 30px rgba(0,0,0,.55) !important}
.first-screen{border-color:rgba(240,184,73,.8) !important;
background:linear-gradient(180deg,rgba(240,184,73,.07),transparent 35%),rgba(8,12,18,.90) !important}
.first-screen::before,.clv-tracker::before,.top-card::before,.banner::before{
content:"";position:absolute;left:0;top:var(--hud-cut);width:3px;height:34px;background:var(--hud-cyan);
box-shadow:0 0 10px rgba(56,189,248,.9);pointer-events:none}
.first-screen::after,.clv-tracker::after,.top-card::after,.banner::after{
content:"";position:absolute;right:0;bottom:var(--hud-cut);width:3px;height:34px;background:var(--hud-gold);
box-shadow:0 0 10px rgba(240,184,73,.9);pointer-events:none}
.clv-tracker{border-left:1px solid rgba(212,162,76,.55) !important}
.clv-tracker::before{background:var(--hud-green);box-shadow:0 0 10px rgba(34,229,104,.9)}

.four-lines li{border-radius:0 !important;background:linear-gradient(90deg,rgba(212,162,76,.08),rgba(10,14,20,.92) 40%) !important;
border:1px solid rgba(56,189,248,.20) !important;border-left:3px solid var(--hud-gold) !important;
clip-path:polygon(0 0,100% 0,100% calc(100% - 10px),calc(100% - 10px) 100%,0 100%);
font-family:'Rajdhani',system-ui,sans-serif;font-weight:600;font-size:1.2rem !important}
.four-lines li:nth-child(1){border-left-color:var(--hud-gold) !important}
.four-lines li:nth-child(3){border-left-color:var(--hud-gold) !important;box-shadow:inset 3px 0 10px -5px rgba(240,184,73,.7)}

button,.btn,.btn-sec,.btn-small{border-radius:0 !important;
clip-path:polygon(9px 0,100% 0,calc(100% - 9px) 100%,0 100%);
font-family:'Orbitron',system-ui,sans-serif !important;font-size:.82rem !important;letter-spacing:.1em;text-transform:uppercase}
.pill{border-radius:0 !important;clip-path:polygon(7px 0,100% 0,calc(100% - 7px) 100%,0 100%);padding:7px 16px !important;
font-weight:700 !important}
.controls input,.voice-bar input{border-radius:0 !important;clip-path:polygon(8px 0,100% 0,100% calc(100% - 8px),calc(100% - 8px) 100%,0 100%,0 8px);
font-family:'Rajdhani',system-ui,sans-serif !important}
.badge,.spread-badge,.clv-badge{border-radius:2px !important;
clip-path:polygon(5px 0,100% 0,calc(100% - 5px) 100%,0 100%);padding:3px 10px !important}
.badge.high,.pill.ok,.spread-badge.active,.clv-pos{background:rgba(6,40,20,.85) !important;color:#9dffbe !important;
border:1px solid rgba(34,229,104,.75) !important;box-shadow:0 0 10px rgba(34,229,104,.45),inset 0 0 8px rgba(34,229,104,.18) !important;
text-shadow:0 0 6px rgba(34,229,104,.7)}
.badge.med{background:rgba(50,32,6,.85) !important;color:#ffd98a !important;border:1px solid rgba(240,184,73,.6) !important;
box-shadow:0 0 8px rgba(240,184,73,.3) !important}
.clv-neg{background:rgba(50,8,8,.85) !important;color:#ffb3b3 !important;border:1px solid rgba(255,59,59,.75) !important;
box-shadow:0 0 10px rgba(255,59,59,.45),inset 0 0 8px rgba(255,59,59,.18) !important;text-shadow:0 0 6px rgba(255,59,59,.7)}
.clv-pending,.clv-neutral{border:1px solid rgba(148,163,184,.4) !important}

/* --- top pick cards: glowing probability meter --- */
.top-card{padding:18px 18px 16px !important;border-top:1px solid rgba(212,162,76,.55) !important}
.top-card .row-between strong{font-family:'Orbitron',system-ui,sans-serif;letter-spacing:.16em;color:var(--hud-cyan);
text-shadow:0 0 8px rgba(56,189,248,.6);font-size:.85rem}
.top-card .matchup{font-family:'Rajdhani',system-ui,sans-serif;font-weight:700;font-size:1.15rem !important;color:#f8fafc}
.top-card .pick-call strong{color:#ffe08a}
.prob-meter{margin:10px 0 8px}
.prob-meter-head{display:flex;justify-content:space-between;align-items:baseline;font-family:'Orbitron',system-ui,sans-serif;
font-size:.62rem;letter-spacing:.18em;color:#9fb3c8;text-transform:uppercase}
.prob-meter-val{font-size:.95rem;font-weight:700;color:#ffe08a;text-shadow:0 0 8px rgba(240,184,73,.6);letter-spacing:.04em}
.prob-meter-track{position:relative;height:8px;margin-top:4px;background:rgba(15,23,34,.95);
border:1px solid rgba(56,189,248,.35);clip-path:polygon(4px 0,100% 0,calc(100% - 4px) 100%,0 100%);overflow:hidden}
.prob-meter-fill{height:100%;background:linear-gradient(90deg,#0ea5e9 0%,#38bdf8 55%,#ffe08a 100%);
box-shadow:0 0 12px rgba(56,189,248,.85),0 0 4px rgba(255,224,138,.7);position:relative}
.prob-meter-fill::after{content:"";position:absolute;right:0;top:-2px;bottom:-2px;width:2px;background:#fff6cf;box-shadow:0 0 8px #ffe08a}
.prob-meter-track::after{content:"";position:absolute;inset:0;
background:repeating-linear-gradient(90deg,transparent 0 calc(10% - 1px),rgba(0,0,0,.55) calc(10% - 1px) 10%)}

/* --- CLV tracker: 5-column HUD strip + segmented bar --- */
.clv-stats{display:grid !important;grid-template-columns:repeat(5,minmax(0,1fr)) !important;gap:10px !important}
.clv-stat{border-radius:0 !important;position:relative;background:linear-gradient(180deg,rgba(56,189,248,.06),rgba(10,14,20,.92)) !important;
border:1px solid rgba(56,189,248,.32) !important;clip-path:polygon(10px 0,100% 0,100% calc(100% - 10px),calc(100% - 10px) 100%,0 100%,0 10px);
padding:12px 14px !important}
.clv-stat::before{content:"";position:absolute;left:10px;right:10px;top:0;height:2px;background:linear-gradient(90deg,var(--hud-cyan),transparent)}
.clv-stat .n{font-size:1.6rem !important;font-weight:700 !important;color:#f1f5f9;letter-spacing:.02em;
text-shadow:0 0 10px rgba(56,189,248,.35)}
.clv-stat .l{font-size:.8rem !important;text-transform:uppercase;letter-spacing:.08em}
.clv-stat.beat .n{color:#7dffa8 !important;text-shadow:0 0 12px rgba(34,229,104,.6)}
.clv-stat.beat::before{background:linear-gradient(90deg,var(--hud-green),transparent)}
.clv-stat.match .n{color:#9fdcff !important}
.clv-stat.miss .n{color:#ff8a8a !important;text-shadow:0 0 12px rgba(255,59,59,.55)}
.clv-stat.miss::before{background:linear-gradient(90deg,var(--hud-red),transparent)}
.clv-stat.rate .n{background:var(--hud-metal);-webkit-background-clip:text;background-clip:text;color:transparent !important;
filter:drop-shadow(0 0 6px rgba(240,184,73,.45))}
.clv-stat.rate::before{background:linear-gradient(90deg,var(--hud-gold),transparent)}
.clv-bar-wrap{margin:6px 0 16px}
.clv-bar{display:flex;height:16px;border:1px solid rgba(212,162,76,.5);background:rgba(10,14,20,.95);
clip-path:polygon(8px 0,100% 0,calc(100% - 8px) 100%,0 100%);overflow:hidden}
.clv-bar span{display:block;height:100%;position:relative}
.clv-bar .seg-beat{background:linear-gradient(180deg,#7dffa8,#22e568 55%,#12913f);box-shadow:0 0 14px rgba(34,229,104,.7)}
.clv-bar .seg-match{background:linear-gradient(180deg,#bfe9ff,#38bdf8 55%,#1d6f99);box-shadow:0 0 12px rgba(56,189,248,.55)}
.clv-bar .seg-miss{background:linear-gradient(180deg,#ff9a9a,#ff3b3b 55%,#9e1c1c);box-shadow:0 0 14px rgba(255,59,59,.6)}
.clv-bar-legend{display:flex;gap:18px;flex-wrap:wrap;margin-top:6px;font-family:'JetBrains Mono',ui-monospace,monospace;font-size:.78rem;color:#cbd5e1}
.clv-bar-legend i{display:inline-block;width:10px;height:10px;margin-right:6px;vertical-align:-1px}
.clv-bar-legend .lg-beat i{background:#22e568;box-shadow:0 0 8px #22e568}
.clv-bar-legend .lg-match i{background:#38bdf8;box-shadow:0 0 8px #38bdf8}
.clv-bar-legend .lg-miss i{background:#ff3b3b;box-shadow:0 0 8px #ff3b3b}
.clv-list li{border-radius:0 !important;clip-path:polygon(8px 0,100% 0,100% calc(100% - 8px),calc(100% - 8px) 100%,0 100%,0 8px)}
@media (max-width:860px){.clv-stats{grid-template-columns:repeat(3,minmax(0,1fr)) !important}}
@media (max-width:520px){.clv-stats{grid-template-columns:repeat(2,minmax(0,1fr)) !important}}

/* --- tables: no right-edge clipping --- */
.table-wrap,.table{overflow-x:auto !important;overflow-y:hidden;-webkit-overflow-scrolling:touch}
.table-wrap table,.table table{min-width:100%}
.table-wrap th,.table-wrap td,.table th,.table td{padding:10px 10px !important;white-space:nowrap}
.table-wrap th,.table th{font-family:'Orbitron',system-ui,sans-serif !important;font-size:.7rem !important;letter-spacing:.12em;
text-transform:uppercase;background:linear-gradient(180deg,rgba(24,30,38,.98),rgba(10,13,18,.98)) !important;
border-bottom:1px solid rgba(240,184,73,.6) !important}
.table-wrap td,.table td{font-size:.95rem}
.table-wrap td strong,.table td strong{font-weight:700}

/* ===== HD neon badge / outline pass (no dull pills) ===== */
.badge,.spread-badge,.clv-badge,.pill,.pill.ok,.pill.warn{
font-weight:700 !important;letter-spacing:.08em;border-width:1px !important;border-style:solid !important}
.badge.high,.pill.ok,.spread-badge.active,.clv-pos{
background:linear-gradient(180deg,rgba(0,255,136,.20),rgba(0,40,22,.85)) !important;color:#d6ffe9 !important;
border-color:#00ff88 !important;
box-shadow:0 0 6px rgba(0,255,136,.85),0 0 16px rgba(0,255,136,.35),inset 0 0 10px rgba(0,255,136,.28) !important;
text-shadow:0 0 6px rgba(0,255,136,.9) !important}
.badge.med,.pill.warn{
background:linear-gradient(180deg,rgba(255,184,0,.22),rgba(50,32,0,.85)) !important;color:#fff1c2 !important;
border-color:#ffb800 !important;
box-shadow:0 0 6px rgba(255,184,0,.85),0 0 16px rgba(255,184,0,.35),inset 0 0 10px rgba(255,184,0,.28) !important;
text-shadow:0 0 6px rgba(255,184,0,.9) !important}
.clv-neg{
background:linear-gradient(180deg,rgba(255,51,85,.22),rgba(50,4,12,.88)) !important;color:#ffd9e0 !important;
border-color:#ff3355 !important;
box-shadow:0 0 6px rgba(255,51,85,.85),0 0 16px rgba(255,51,85,.35),inset 0 0 10px rgba(255,51,85,.28) !important;
text-shadow:0 0 6px rgba(255,51,85,.9) !important}
.spread-badge.market,.clv-pending,.clv-neutral,.clv-even,.badge.low,.badge.unlined,.pill:not(.active):not(.ok):not(.warn){
background:linear-gradient(180deg,rgba(0,212,255,.16),rgba(2,20,32,.88)) !important;color:#d6f7ff !important;
border:1px solid #00d4ff !important;
box-shadow:0 0 5px rgba(0,212,255,.75),0 0 14px rgba(0,212,255,.28),inset 0 0 8px rgba(0,212,255,.22) !important;
text-shadow:0 0 6px rgba(0,212,255,.85) !important}
.badge.unlined{border-style:dashed !important;opacity:.92}
.pill.active{background:linear-gradient(180deg,#fff1c2,#ffb800 45%,#d4892a) !important;color:#0a0c10 !important;
border-color:#fff1c2 !important;box-shadow:0 0 8px rgba(255,184,0,.9),0 0 20px rgba(255,184,0,.4) !important;text-shadow:none !important}
.badge.split{background:linear-gradient(180deg,rgba(0,212,255,.22),rgba(2,20,40,.9)) !important;color:#d6f7ff !important;
border:1px solid #00d4ff !important;box-shadow:0 0 6px rgba(0,212,255,.8),inset 0 0 8px rgba(0,212,255,.25) !important}
.brand span{color:#d6f7ff !important;border-color:#00d4ff !important;
box-shadow:0 0 6px rgba(0,212,255,.7),inset 0 0 8px rgba(0,212,255,.25);background:rgba(0,212,255,.08) !important}

/* crisp glowing panel outlines + obsidian glass */
.first-screen,.banner,.card,.voice-bar,details,.top-card,.summary,.clv-tracker,.unlined-section,.table-wrap,.table{
border-color:rgba(255,196,92,.85) !important;
box-shadow:0 0 0 1px rgba(0,212,255,.22),0 0 14px rgba(240,184,73,.22),0 0 26px rgba(0,212,255,.08),
 inset 0 0 0 1px rgba(0,212,255,.14),inset 0 0 34px rgba(0,0,0,.55),0 12px 32px rgba(0,0,0,.6) !important}
.top-card:nth-child(odd){box-shadow:0 0 0 1px rgba(0,255,136,.25),0 0 16px rgba(0,255,136,.18),inset 0 0 0 1px rgba(0,212,255,.14),0 12px 32px rgba(0,0,0,.6) !important}
.top-card:nth-child(even){box-shadow:0 0 0 1px rgba(255,51,85,.22),0 0 16px rgba(255,51,85,.14),inset 0 0 0 1px rgba(0,212,255,.14),0 12px 32px rgba(0,0,0,.6) !important}
th{border-bottom:1px solid rgba(255,196,92,.85) !important;box-shadow:0 1px 8px rgba(240,184,73,.25)}
td{border-bottom:1px solid rgba(0,212,255,.20) !important}
tbody tr:hover td{background:rgba(0,212,255,.07) !important}
.four-lines li{border-color:rgba(0,212,255,.35) !important;box-shadow:inset 0 0 14px rgba(0,212,255,.05)}
.btn-sec,.btn-small,button.btn-sec{border-color:#00d4ff !important;color:#d6f7ff !important;
box-shadow:0 0 6px rgba(0,212,255,.6),inset 0 0 8px rgba(0,212,255,.15) !important}
button:not(.btn-sec):not(.pill),.btn:not(.btn-sec){box-shadow:0 0 8px rgba(255,184,0,.7),0 0 20px rgba(255,184,0,.3) !important}
.controls input,.voice-bar input{border-color:rgba(0,212,255,.75) !important;box-shadow:inset 0 0 8px rgba(0,212,255,.12),0 0 6px rgba(0,212,255,.25)}
a{color:#5fe0ff}
.spread-key{color:#9fe9ff !important}


/* ===== v2: wider cinematic layout ===== */
main{max-width:1360px !important}
.logo-frame{width:min(1240px,96vw);gap:18px}
.site-logo{max-width:720px !important;width:min(720px,86vw) !important;flex:0 0 auto;
clip-path:none !important;-webkit-mask-image:none !important;mask-image:none !important;
padding:1px;box-sizing:border-box;/* NB-30: razor-thin 1px hairline frame */
background:linear-gradient(135deg,rgba(255,224,138,.9),rgba(56,189,248,.55) 35%,rgba(200,128,58,.8) 70%,rgba(255,224,138,.9)) !important;
filter:drop-shadow(0 0 22px rgba(240,184,73,.30)) drop-shadow(0 0 40px rgba(56,189,248,.20)) !important}
.logo-laser{max-width:none !important;flex:1 1 0;height:1px !important}
.logo-laser.left{box-shadow:0 0 12px rgba(34,229,104,.9),0 0 30px rgba(34,229,104,.45) !important}
.logo-laser.right{box-shadow:0 0 12px rgba(255,59,59,.9),0 0 30px rgba(255,59,59,.45) !important}
.site-logo-wrap::before{width:min(1200px,98%) !important}
.brand{padding:8px 26px 8px 24px !important;gap:12px}
.brand strong{letter-spacing:.14em !important;font-size:1.1rem !important}
.rcr-divider{width:min(820px,92%) !important}
.table-wrap td .spread-row,.table td .spread-row,.table-wrap td .spread-pick,.table td .spread-pick{white-space:normal !important}
.table-wrap td.spread-cell,.table td.spread-cell{min-width:150px;max-width:230px}
.table-wrap td .clv-badge,.table td .clv-badge{margin-top:3px}
.table-wrap td,.table td{white-space:normal !important}
.table-wrap td:first-child,.table td:first-child,.table-wrap td .badge,.table td .badge,.table-wrap td .clv-badge,.table td .clv-badge{white-space:nowrap !important}
.table-wrap td:nth-child(3),.table td:nth-child(3){min-width:150px}
.table-wrap td:nth-child(6),.table td:nth-child(6){min-width:120px}
@media (max-width:900px){.logo-laser{display:none}.logo-frame{gap:0}}
@media (max-width:640px){.site-logo{width:92vw !important;padding:1px}.brand strong{font-size:.86rem !important;letter-spacing:.08em !important}}

/* ===== v2b: brand box = POWERED BY QISO badge look ===== */
.brand{border:2px solid transparent !important;padding:8px 26px 8px 24px !important;
background:
 var(--hud-carbon) padding-box,
 linear-gradient(90deg,#00ff66 0%,#7dff5a 18%,#ffe08a 42%,#ffb347 52%,#ff6a3d 72%,#ff2a2a 100%) border-box !important;
background-size:14px 14px,14px 14px,7px 7px,auto,auto !important;
background-origin:border-box !important;background-clip:padding-box,border-box !important;
box-shadow:inset 0 0 14px rgba(0,0,0,.65),inset 0 1px 0 rgba(255,255,255,.18) !important;
filter:drop-shadow(0 0 2px rgba(255,200,90,.9)) drop-shadow(-6px 0 8px rgba(0,255,102,.55)) drop-shadow(6px 0 8px rgba(255,42,42,.55)) !important}
.brand::before{border-left-color:#7dff5a !important;border-top-color:#7dff5a !important;box-shadow:-1px -1px 6px rgba(0,255,102,.8) !important}
.brand::after{border-right-color:#ff3b3b !important;border-bottom-color:#ff3b3b !important;box-shadow:1px 1px 6px rgba(255,59,59,.8) !important}
.brand strong{font-style:italic !important;font-weight:800 !important;padding-right:.18em;display:inline-block;transform:skewX(-10deg);
background:linear-gradient(180deg,#ffffff 0%,#e6fbff 22%,#7de8ff 45%,#ffffff 52%,#00c8ff 70%,#3aa0ff 88%,#bff4ff 100%) !important;
background-size:100% 220% !important;
-webkit-background-clip:text !important;background-clip:text !important;color:transparent !important;-webkit-text-fill-color:transparent !important;
filter:drop-shadow(0 0 1px rgba(255,255,255,.95)) drop-shadow(0 0 6px rgba(0,200,255,.85)) drop-shadow(0 0 14px rgba(0,160,255,.55)) drop-shadow(0 1px 0 #001428) !important}

"""


def logo_html() -> str:
    return (
        '<div class="site-logo-wrap" id="site-logo">'
        '<div class="logo-frame">'
        '<span class="logo-laser left" aria-hidden="true"></span>'
        f'<img class="site-logo" src="{LOGO_PATH}" alt="{LOGO_ALT}" width="{LOGO_W}" height="{LOGO_H}" decoding="async">'
        '<span class="logo-laser right" aria-hidden="true"></span>'
        '</div>'
        '<div class="site-logo-caption">Powered by QISO</div>'
        '<div class="rcr-divider" aria-hidden="true"><span></span></div>'
        '</div>'
    )


def theme_css() -> str:
    return LOGO_CSS + THEME_CSS + HUD_CSS


FONT_LINKS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link id="rcr-fonts" rel="stylesheet" href="https://fonts.googleapis.com/css2?'
    'family=Orbitron:ital,wght@0,600;0,700;0,800;1,800&family=Rajdhani:wght@500;600;700&'
    'family=JetBrains+Mono:wght@500;700&display=swap">'
)

HUD_STATUS = ('<div class="hud-status" aria-label="QISO engine status">'
              '<span class="hud-dot" aria-hidden="true"></span>QISO ENGINE &middot; ONLINE</div>')

_BRAND_RE = re.compile(r'(<div class="brand">.*?</div>\s*)(<div class="nav-links">)', re.S)
_LOGO_IMG_RE = re.compile(r'(<div class="site-logo-wrap" id="site-logo">\s*)(<img class="site-logo"[^>]*>)')
_CARD_PROB_RE = re.compile(
    r'(<div class="pick-call">Pick: <strong>.*?</strong>\s*\((\d{1,3}(?:\.\d+)?)%\)(.*?)</div>)',
    re.S,
)


def _add_prob_meter(m: 're.Match') -> str:
    pct = max(0.0, min(100.0, float(m.group(2))))
    meter = (
        '<div class="prob-meter" aria-hidden="true">'
        '<div class="prob-meter-head"><span>Win probability</span>'
        f'<span class="prob-meter-val">{m.group(2)}%</span></div>'
        f'<div class="prob-meter-track"><div class="prob-meter-fill" style="width:{pct:.0f}%"></div></div>'
        '</div>'
    )
    return m.group(1) + meter


def apply_hud(doc: str) -> str:
    """NB-29 futuristic HUD pass, applied at serve time so stored /daily and /daily/report pages get it too.
    Idempotent: every step checks for its own marker before changing the page."""
    if 'id="rcr-fonts"' not in doc:
        doc = doc.replace('</head>', FONT_LINKS + '</head>', 1) if '</head>' in doc else FONT_LINKS + doc
    if 'NB-29: futuristic RCR' not in doc:
        css = '<style id="rcr-hud">' + HUD_CSS + '</style>'
        if '</head>' in doc:
            doc = doc.replace('</head>', css + '</head>', 1)
        elif '</style>' in doc:
            doc = doc.replace('</style>', '</style>' + css, 1)
        else:
            doc = css + doc
    if 'class="hud-status"' not in doc and '<div class="nav-links">' in doc:
        doc = _BRAND_RE.sub(lambda m: m.group(1) + HUD_STATUS + m.group(2), doc, count=1)
    if 'id="site-logo"' in doc and 'class="logo-frame"' not in doc:
        doc = _LOGO_IMG_RE.sub(
            lambda m: m.group(1) + '<div class="logo-frame"><span class="logo-laser left" aria-hidden="true"></span>'
            + m.group(2) + '<span class="logo-laser right" aria-hidden="true"></span></div>',
            doc, count=1)
    if 'class="top-card"' in doc and 'class="prob-meter"' not in doc:
        head, sep, rest = doc.partition('<h2>Upcoming Games</h2>')
        doc = _CARD_PROB_RE.sub(_add_prob_meter, head) + sep + rest
    try:
        doc = apply_atmosphere(doc)
    except Exception:
        pass
    try:
        from qiso.extras import apply_global_extras
        slate = '[]'
        try:
            from qiso.simulator import simulator_games
            import json as _json
            slate = _json.dumps([{k: g.get(k) for k in ('away', 'home', 'pick', 'p', 'ml')} for g in simulator_games()]).replace('</', '<\\/')
        except Exception:
            pass
        doc = apply_global_extras(doc, slate)
    except Exception:
        pass
    if 'id="qiso-clv-list-fix"' not in doc and '</head>' in doc:
        doc = doc.replace('</head>', CLV_LIST_FIX_CSS + '</head>', 1)
    try:
        doc = apply_nb31_polish(doc)
    except Exception:
        pass
    try:
        doc = apply_nb39_logo(doc)
    except Exception:
        pass
    try:
        doc = apply_nb40_injury_nav(doc)
    except Exception:
        pass
    try:
        doc = apply_nb41_ticker(doc)
    except Exception:
        pass
    try:
        # NB-48: HUMAN INTUITION tab right after INJURY REPORT on every HUD page.
        from qiso.intuition import apply_intuition_nav
        doc = apply_intuition_nav(doc)
    except Exception:
        pass
    try:
        # NB-50: KALSHI BENCHMARK tab right after HUMAN INTUITION on every HUD page.
        from qiso.kalshi_benchmark import apply_kalshi_benchmark_nav
        doc = apply_kalshi_benchmark_nav(doc)
    except Exception:
        pass
    return doc


# NB-31: clean top-left brand text (drop the leading "R ·"), add the WIN-LOSS nav link on every page,
# and restyle the homepage Sport Folder cards to glowing electric cyan-blue.
_BRAND_R_RE = re.compile(r'(<div class="brand">\s*<strong>)\s*R\s*(?:·|&middot;|&#183;|&#xB7;)\s*', re.I)
_NAV_LINKS_RE = re.compile(r'(<div class="nav-links">)(.*?)(</div>)', re.S)
_NAV_LINK_RE = re.compile(r'<a class="nav-link([^"]*)" href="([^"]+)"')

NB31_CSS = '''<style id="rcr-nb31-css">
/* balanced brand box: equal left/right padding now that "R ·" is gone */
.brand{padding-left:24px !important;padding-right:24px !important;justify-content:center !important}
.brand strong{padding-left:.18em}
/* homepage Sport Folder cards: crisp glowing electric cyan-blue */
#home-sports .home-sport-btn{color:#e6fbff !important;
background:linear-gradient(180deg,rgba(0,160,255,.22),rgba(6,18,34,.95) 55%,rgba(4,10,20,.97)) !important;
box-shadow:inset 0 0 0 1px rgba(0,212,255,.95),inset 0 0 14px rgba(0,200,255,.18),0 0 8px rgba(0,200,255,.55),0 0 18px rgba(0,140,255,.25) !important;
text-shadow:0 0 6px rgba(0,200,255,.85),0 0 14px rgba(0,160,255,.45) !important}
#home-sports .home-sport-btn .hs-code{color:#bff4ff !important;border-color:#00d4ff !important;
box-shadow:0 0 8px rgba(0,212,255,.8),inset 0 0 6px rgba(0,212,255,.3) !important;text-shadow:0 0 6px rgba(0,212,255,.9) !important}
#home-sports .home-sport-btn:hover{color:#ffffff !important;
background:linear-gradient(180deg,rgba(0,200,255,.55),rgba(0,110,220,.75) 55%,rgba(4,30,60,.95)) !important;
box-shadow:inset 0 0 0 1px #bff4ff,inset 0 0 18px rgba(125,232,255,.45) !important;
filter:drop-shadow(0 0 2px #7de8ff) drop-shadow(0 0 14px rgba(0,212,255,.9)) drop-shadow(0 0 28px rgba(0,140,255,.55)) !important;
text-shadow:0 0 8px rgba(191,244,255,.95) !important}
#home-sports .home-sport-btn:hover .hs-code{color:#ffffff !important;border-color:#bff4ff !important;text-shadow:0 0 8px rgba(191,244,255,.95) !important}
html[data-theme="light"] #home-sports .home-sport-btn,html[data-theme="light"] #home-sports .home-sport-btn span{color:#0353a4 !important;text-shadow:none !important;
background:linear-gradient(180deg,#ffffff,#e3f2ff) !important;box-shadow:inset 0 0 0 1px #0ea5e9,0 0 8px rgba(14,165,233,.35) !important}
html[data-theme="light"] #home-sports .home-sport-btn .hs-code{color:#0369a1 !important;border-color:#0ea5e9 !important}
html[data-theme="light"] #home-sports .home-sport-btn:hover,html[data-theme="light"] #home-sports .home-sport-btn:hover span{color:#ffffff !important;
background:linear-gradient(180deg,#38bdf8,#0284c7) !important}
.topbar .nav-links{gap:6px !important}
.topbar .nav-link{padding:5px 9px !important;font-size:.64rem !important;white-space:nowrap}
.nav-link.pros-glow{border:1px solid #00ff88 !important;color:#8bffc6 !important;background:linear-gradient(180deg,rgba(0,255,136,.18),rgba(4,22,14,.92)) !important;box-shadow:0 0 10px rgba(0,255,136,.6),inset 0 0 8px rgba(0,255,136,.22) !important;text-shadow:0 0 8px rgba(0,255,136,.85) !important;animation:nav-pros-pulse 2.4s ease-in-out infinite}
.nav-link.pros-glow:hover,.nav-link.pros-glow.active{background:linear-gradient(180deg,#8bffc6,#00ff88 55%,#16a34a) !important;color:#03140c !important;text-shadow:none !important;box-shadow:0 0 16px rgba(0,255,136,.95) !important}
@keyframes nav-pros-pulse{0%,100%{box-shadow:0 0 9px rgba(0,255,136,.52),inset 0 0 7px rgba(0,255,136,.18)}50%{box-shadow:0 0 16px rgba(0,255,136,.9),inset 0 0 11px rgba(0,255,136,.32)}}
</style>'''


def _add_record_nav(doc: str) -> str:
    def fix(m):
        inner = m.group(2)
        links = list(_NAV_LINK_RE.finditer(inner))
        if not links:
            return m.group(0)
        cls = links[0].group(1).replace(' active', '').replace(' pros-glow', '')
        add = ''
        if 'href="/pros-picks"' not in inner:
            add += f'<a class="nav-link pros-glow{cls}" href="/pros-picks">Pros Picks</a>'
        if 'href="/opening-lines"' not in inner:
            add += f'<a class="nav-link{cls}" href="/opening-lines">Opening Lines</a>'
        if 'href="/record"' not in inner:
            add += f'<a class="nav-link{cls}" href="/record">Win-Loss</a>'
        if not add:
            return m.group(0)
        anchor = next((l for l in links if l.group(2) == '/daily/report'), None)
        pos = anchor.start() if anchor else len(inner.rstrip())
        inner = inner[:pos] + add + inner[pos:]
        return m.group(1) + inner + m.group(3)
    return _NAV_LINKS_RE.sub(fix, doc, count=1)


def apply_nb31_polish(doc: str) -> str:
    doc = _BRAND_R_RE.sub(lambda m: m.group(1), doc)
    if '<div class="nav-links">' in doc:
        doc = _add_record_nav(doc)
    if 'id="rcr-nb31-css"' not in doc:
        if '</head>' in doc:
            doc = doc.replace('</head>', NB31_CSS + '</head>', 1)
        else:
            doc = NB31_CSS + doc
    doc = _style_winloss_nav(doc)
    return doc


_WL_NAV_RE = re.compile(r'(<a class="nav-link)([^"]*)(" href="/record">)Win-Loss(</a>)')
WL_NAV_CSS = '''<style id="rcr-winloss-nav-css">
.topbar .nav-link.wl-tab,.nav-links .nav-link.wl-tab,
.topbar .nav-link.wl-tab.active,.topbar .nav-link.wl-tab:hover,
.nav-links .nav-link.wl-tab.active,.nav-links .nav-link.wl-tab:hover{
background:var(--hud-carbon) !important;background-size:14px 14px,14px 14px,7px 7px,auto !important;
border:1px solid rgba(240,184,73,.55) !important}
.nav-link.wl-tab .wl-win{color:#00ff88 !important;text-shadow:0 0 7px rgba(0,255,136,.85) !important}
.nav-link.wl-tab .wl-loss{color:#ff3355 !important;text-shadow:0 0 7px rgba(255,51,85,.85) !important}
.nav-link.wl-tab .wl-dash{color:#e2c37e !important}
</style>'''


def _style_winloss_nav(doc: str) -> str:
    """Top-nav Win-Loss tab: 'Win' in green, 'Loss' in red, on a carbon-fiber background."""
    doc = _WL_NAV_RE.sub(
        lambda m: m.group(1) + m.group(2) + ' wl-tab' + m.group(3)
        + '<span class="wl-win">Win</span><span class="wl-dash">-</span><span class="wl-loss">Loss</span>'
        + m.group(4),
        doc)
    if 'class="nav-link' in doc and 'wl-tab' in doc and 'id="rcr-winloss-nav-css"' not in doc:
        doc = doc.replace('</head>', WL_NAV_CSS + '</head>', 1) if '</head>' in doc else WL_NAV_CSS + doc
    return doc


def apply_branding(doc: str) -> str:
    """Serve-time fallback: add the RCR theme CSS and hero logo to a stored page that lacks them
    (e.g. a previously generated /daily/report file). No-op when the page already has them.
    Always finishes with the NB-29 HUD pass."""
    if '--rcr-gold' not in doc:
        css = '<style id="rcr-theme">' + theme_css() + '</style>'
        doc = doc.replace('</head>', css + '</head>', 1) if '</head>' in doc else css + doc
    if 'id="site-logo"' not in doc and '<main>' in doc:
        doc = doc.replace('<main>', '<main>\n' + logo_html(), 1)
    return apply_hud(doc)


# ---------------------------------------------------------------- v3: ambient HUD atmosphere (scanline sweep + data particles)
ATMOS_CSS = '''<style id="rcr-atmos-css">
/* ultra-fine CRT micro-scanlines (very faint, never hurts readability) */
body::before{background:repeating-linear-gradient(0deg,rgba(125,232,255,.035) 0 1px,transparent 1px 3px) !important;z-index:0 !important}
/* glowing cyan/gold scanline beam drifting slowly down the backdrop */
body::after{content:"";position:fixed;left:0;right:0;top:0;height:140px;pointer-events:none;z-index:0;
background:linear-gradient(180deg,transparent 0%,rgba(0,212,255,.05) 45%,rgba(0,232,255,.16) 62%,rgba(255,214,110,.22) 68%,rgba(0,212,255,.08) 74%,transparent 100%);
box-shadow:none;mix-blend-mode:screen;will-change:transform;transform:translate3d(0,-160px,0);
animation:rcr-scan-sweep 11s linear infinite}
@keyframes rcr-scan-sweep{0%{transform:translate3d(0,-160px,0)}100%{transform:translate3d(0,calc(100vh + 20px),0)}}
#rcr-particles{position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:0;display:block}
.topbar{position:sticky;z-index:50}
@media (prefers-reduced-motion: reduce){body::after{animation:none !important;opacity:0 !important}}

/* ---- v3: hover lift + power-up glow on interactive cards & tabs ---- */
.tool-tab,.home-sport-btn,.sport-tab,.day-tab,.top-card,.clv-stat,.four-lines li,.card,.sim-panel,.sim-kpi{
position:relative;
transition:transform .22s cubic-bezier(.22,1,.36,1),filter .22s cubic-bezier(.22,1,.36,1),box-shadow .22s ease,border-color .22s ease !important;
will-change:transform}
/* lift */
.tool-tab:hover,.home-sport-btn:hover,.sport-tab:hover,.day-tab:hover,.top-card:hover,.clv-stat:hover,.four-lines li:hover,.card:hover,.sim-panel:hover,.sim-kpi:hover{
transform:translateY(-4px) scale(1.01) !important;z-index:3}
/* power-up auras (drop-shadow so chamfered clip-paths don't cut the glow) */
.tool-tab:hover{filter:drop-shadow(-6px 0 12px rgba(0,255,102,.95)) drop-shadow(6px 0 12px rgba(255,42,42,.95)) drop-shadow(0 0 10px rgba(255,220,120,1)) drop-shadow(0 8px 18px rgba(0,212,255,.45)) !important;box-shadow:inset 0 16px 24px -14px rgba(255,255,255,.45), inset 0 1px 0 rgba(255,255,255,.65) !important}
.home-sport-btn:hover,.card:hover,.sim-panel:hover{filter:drop-shadow(0 0 2px #ffe08a) drop-shadow(0 0 14px rgba(255,184,0,.75)) drop-shadow(0 0 26px rgba(0,212,255,.35)) !important;box-shadow:inset 0 16px 24px -14px rgba(255,255,255,.45), inset 0 1px 0 rgba(255,255,255,.65) !important}
.sport-tab:hover,.day-tab:hover,.four-lines li:hover,.sim-kpi:hover,.clv-stat:hover{filter:drop-shadow(0 0 2px #7fe9ff) drop-shadow(0 0 14px rgba(0,212,255,.7)) drop-shadow(0 0 24px rgba(56,189,248,.35)) !important;box-shadow:inset 0 16px 24px -14px rgba(255,255,255,.45), inset 0 1px 0 rgba(255,255,255,.65) !important}
.top-card:hover{filter:drop-shadow(0 0 2px #ffe08a) drop-shadow(0 0 16px rgba(240,184,73,.7)) drop-shadow(0 0 28px rgba(0,212,255,.3)) !important;box-shadow:inset 0 16px 24px -14px rgba(255,255,255,.45), inset 0 1px 0 rgba(255,255,255,.65) !important}
.clv-stat.beat:hover{filter:drop-shadow(0 0 2px #7dffa8) drop-shadow(0 0 16px rgba(0,255,136,.75)) !important;box-shadow:inset 0 16px 24px -14px rgba(255,255,255,.45), inset 0 1px 0 rgba(255,255,255,.65) !important}
.clv-stat.miss:hover{filter:drop-shadow(0 0 2px #ff8a8a) drop-shadow(0 0 16px rgba(255,51,85,.75)) !important;box-shadow:inset 0 16px 24px -14px rgba(255,255,255,.45), inset 0 1px 0 rgba(255,255,255,.65) !important}
.clv-stat.rate:hover,.clv-stat.total:hover{filter:drop-shadow(0 0 2px #ffe08a) drop-shadow(0 0 16px rgba(255,184,0,.75)) !important;box-shadow:inset 0 16px 24px -14px rgba(255,255,255,.45), inset 0 1px 0 rgba(255,255,255,.65) !important}
.home-sport-btn:hover{color:#fff6cf !important;background:linear-gradient(180deg,rgba(60,46,10,.95),rgba(20,16,8,.98) 55%,rgba(8,10,14,.98)) !important;text-shadow:0 0 10px rgba(255,214,110,.9) !important}
.home-sport-btn:hover .hs-code{color:#ffe08a !important;border-color:#ffe08a !important;text-shadow:0 0 8px rgba(255,214,110,.8) !important}
.top-card:hover,.four-lines li:hover,.sim-panel:hover{border-color:rgba(255,224,138,.95) !important}
.clv-stat:hover,.sim-kpi:hover{border-color:rgba(127,233,255,.95) !important}
@media (prefers-reduced-motion: reduce){
.tool-tab,.home-sport-btn,.sport-tab,.day-tab,.top-card,.clv-stat,.four-lines li,.card,.sim-panel,.sim-kpi{transition:filter .22s ease,border-color .22s ease !important}
.tool-tab:hover,.home-sport-btn:hover,.sport-tab:hover,.day-tab:hover,.top-card:hover,.clv-stat:hover,.four-lines li:hover,.card:hover,.sim-panel:hover,.sim-kpi:hover{transform:none !important}
}
</style>'''

ATMOS_JS = '''<canvas id="rcr-particles" aria-hidden="true"></canvas>
<script id="rcr-atmos-js">
(function(){
  var c = document.getElementById('rcr-particles'); if (!c || !c.getContext) return;
  var ctx = c.getContext('2d'), W = 0, H = 0, dpr = Math.min(window.devicePixelRatio || 1, 2), P = [];
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var COLORS = [[0,212,255],[255,200,90],[0,255,150]];
  function resize(){ W = window.innerWidth; H = window.innerHeight; c.width = W * dpr; c.height = H * dpr; ctx.setTransform(dpr,0,0,dpr,0,0); }
  function spawn(anywhere){ var col = COLORS[(Math.random()*COLORS.length)|0]; return { x: Math.random()*W, y: anywhere ? Math.random()*H : H + 6,
    r: 0.7 + Math.random()*1.7, v: 0.12 + Math.random()*0.32, drift: (Math.random()-0.5)*0.12, a: 0.25 + Math.random()*0.5,
    ph: Math.random()*6.28, c: col }; }
  function draw(){ ctx.clearRect(0,0,W,H);
    for (var i=0;i<P.length;i++){ var p=P[i], tw = 0.65 + 0.35*Math.sin(p.ph);
      ctx.beginPath(); ctx.fillStyle = 'rgba('+p.c[0]+','+p.c[1]+','+p.c[2]+','+(p.a*tw).toFixed(3)+')';
      ctx.shadowColor = 'rgba('+p.c[0]+','+p.c[1]+','+p.c[2]+',.9)'; ctx.shadowBlur = 6;
      ctx.arc(p.x, p.y, p.r, 0, 6.2832); ctx.fill(); }
    ctx.shadowBlur = 0; }
  resize();
  var n = Math.max(24, Math.min(70, Math.round(W*H/26000)));
  for (var i=0;i<n;i++) P.push(spawn(true));
  window.addEventListener('resize', function(){ resize(); draw(); });
  if (reduce) { draw(); return; }
  var last = 0;
  function tick(t){ requestAnimationFrame(tick);
    if (document.hidden || t - last < 33) return; /* ~30fps cap for minimal CPU */
    last = t;
    for (var i=0;i<P.length;i++){ var p=P[i]; p.y -= p.v; p.x += p.drift + Math.sin(p.ph += 0.01)*0.08; if (p.y < -8) P[i] = spawn(false); }
    draw(); }
  requestAnimationFrame(tick);
})();
</script>'''


def apply_atmosphere(doc: str) -> str:
    """Add the subtle scanline sweep, CRT micro-scanlines and floating data particles (idempotent)."""
    if 'id="rcr-atmos-css"' in doc or '<body' not in doc:
        return doc
    if '</head>' in doc:
        doc = doc.replace('</head>', ATMOS_CSS + '</head>', 1)
    else:
        doc = ATMOS_CSS + doc
    import re as _re
    m = _re.search(r'<body[^>]*>', doc)
    if m:
        doc = doc[:m.end()] + ATMOS_JS + doc[m.end():]
    return doc


# ---- restore Recent settled picks row-card layout (CLV_CSS is skipped when page already has .clv-badge) ----
CLV_LIST_FIX_CSS = '''<style id="qiso-clv-list-fix">
.clv-list{list-style:none !important;padding:0 !important;margin:10px 0 0 0 !important;display:grid !important;gap:8px}
.clv-list li{display:flex !important;justify-content:space-between;align-items:center;gap:10px;flex-wrap:nowrap;
background:linear-gradient(90deg,rgba(14,20,30,.94),rgba(8,12,18,.92)) !important;border:1px solid rgba(0,212,255,.32) !important;
padding:10px 14px !important;margin-bottom:0;border-radius:0 !important;
clip-path:polygon(8px 0,100% 0,100% calc(100% - 8px),calc(100% - 8px) 100%,0 100%,0 8px);
box-shadow:inset 3px 0 0 rgba(240,184,73,.55),inset 0 0 14px rgba(0,212,255,.04)}
.clv-list li > span:first-child{flex:1;min-width:0}
.clv-list li .clv-badge{margin-left:auto;flex-shrink:0}
.clv-list .clv-meta{color:#a9c7d6;font-size:.85rem}
.clv-list li{transition:transform .22s cubic-bezier(.22,1,.36,1),filter .22s cubic-bezier(.22,1,.36,1),border-color .22s ease}
.clv-list li:hover{transform:translateY(-4px) scale(1.01);border-color:rgba(127,233,255,.9) !important;filter:drop-shadow(0 0 2px #7fe9ff) drop-shadow(0 0 12px rgba(0,212,255,.6))}
@media (prefers-reduced-motion: reduce){.clv-list li:hover{transform:none}}

html[data-theme="light"] .clv-list li{background:linear-gradient(90deg,#ffffff,#eef1f6) !important}
@media (max-width:640px){.clv-list li{flex-wrap:wrap}}
</style>'''


# NB-39: gold-bronze RCR / Rock City Read logo for the compact top-right corner chip in the top HUD bar.
# NB-40: the hero banner and OG/link-preview image are the original neon-chip rcr-qiso-logo.jpg again.
BRONZE_LOGO_PATH = '/static/rcr-bronze-logo.jpg'
BRONZE_LOGO_ALT = 'RCR Rock City Read'
BRONZE_W, BRONZE_H = 1500, 858
_OLD_LOGO_SRC_RE = re.compile(r'(<img class="site-logo"[^>]*?)src="/static/rcr-qiso-logo\.jpg"([^>]*)>')
_TOPBAR_RE = re.compile(r'(<nav class="topbar">.*?)(</nav>)', re.S)

CORNER_CHIP_HTML = (
    '<a class="rcr-corner-chip" href="/" aria-label="Rock City Read home" title="Rock City Read">'
    f'<img src="{BRONZE_LOGO_PATH}" alt="{BRONZE_LOGO_ALT}" width="{BRONZE_W}" height="{BRONZE_H}" decoding="async">'
    '</a>'
)

NB39_CSS = '''<style id="rcr-nb39-css">
/* NB-39: top-right gold-bronze RCR corner chip */
.topbar .rcr-corner-chip{flex:0 0 auto;display:inline-flex;align-items:center;margin-left:12px;padding:3px;
border-radius:12px;border:1px solid transparent;line-height:0;text-decoration:none;
background:linear-gradient(180deg,#0c0e12,#050608) padding-box,
linear-gradient(135deg,#ffe2a0 0%,#d4a24c 32%,#6b4a1e 58%,#c98a3a 80%,#ffe2a0 100%) border-box;
box-shadow:0 0 0 1px rgba(0,0,0,.85),0 0 10px rgba(212,162,76,.55),0 0 22px rgba(240,184,73,.22),inset 0 0 8px rgba(0,0,0,.7);
transition:box-shadow .18s ease,transform .18s ease}
.topbar .rcr-corner-chip:hover,.topbar .rcr-corner-chip:focus-visible{transform:translateY(-1px);
box-shadow:0 0 0 1px rgba(0,0,0,.85),0 0 14px rgba(240,184,73,.85),0 0 30px rgba(240,184,73,.35),inset 0 0 8px rgba(0,0,0,.7);outline:none}
.topbar .rcr-corner-chip img{display:block;height:44px;width:auto;aspect-ratio:1500/858;border-radius:9px;object-fit:cover}
html[data-theme="light"] .topbar .rcr-corner-chip{background:linear-gradient(180deg,#111318,#050608) padding-box,
linear-gradient(135deg,#ffe2a0 0%,#d4a24c 32%,#6b4a1e 58%,#c98a3a 80%,#ffe2a0 100%) border-box}
@media (max-width:1100px){.topbar .rcr-corner-chip img{height:38px}.topbar .rcr-corner-chip{margin-left:8px}}
@media (max-width:640px){.topbar .rcr-corner-chip{margin-left:auto;padding:2px;border-radius:10px}
.topbar .rcr-corner-chip img{height:32px;border-radius:7px}}
@media (max-width:380px){.topbar .rcr-corner-chip img{height:28px}}
/* NB-41 follow-up: make the bronze corner chip read as a real glowing microchip (same logo size) */
.topbar .rcr-corner-chip{position:relative;overflow:visible;border-radius:4px !important;margin-left:18px;
border:1px solid transparent;
background:linear-gradient(145deg,#1a1c22 0%,#07080b 45%,#15120c 100%) padding-box,
linear-gradient(135deg,#fff0c2 0%,#d4a24c 25%,#5a3d16 50%,#e0b25c 75%,#fff0c2 100%) border-box;
box-shadow:0 0 0 1px rgba(0,0,0,.9),inset 0 1px 0 rgba(255,226,160,.45),inset 0 -1px 0 rgba(0,0,0,.9),
inset 1px 0 0 rgba(255,226,160,.25),inset -1px 0 0 rgba(0,0,0,.8),
0 0 10px rgba(240,184,73,.7),0 0 24px rgba(212,162,76,.4);
animation:rcr-chip-glow 2.2s ease-in-out infinite}
.topbar .rcr-corner-chip img{border-radius:2px !important;box-shadow:0 0 0 1px rgba(212,162,76,.55)}
/* metallic gold/bronze IC pins on all four edges */
.topbar .rcr-corner-chip::before{content:"";position:absolute;inset:-6px;pointer-events:none;z-index:0;
background:
repeating-linear-gradient(90deg,#fff0c2 0 2px,#c98a3a 2px 4px,transparent 4px 9px) top center/calc(100% - 26px) 6px no-repeat,
repeating-linear-gradient(90deg,#fff0c2 0 2px,#c98a3a 2px 4px,transparent 4px 9px) bottom center/calc(100% - 26px) 6px no-repeat,
repeating-linear-gradient(180deg,#fff0c2 0 2px,#c98a3a 2px 4px,transparent 4px 9px) left center/6px calc(100% - 24px) no-repeat,
repeating-linear-gradient(180deg,#fff0c2 0 2px,#c98a3a 2px 4px,transparent 4px 9px) right center/6px calc(100% - 24px) no-repeat;
filter:drop-shadow(0 0 2px rgba(240,184,73,.85))}
.topbar .rcr-corner-chip img{position:relative;z-index:1}
/* pin-1 orientation dot */
.topbar .rcr-corner-chip::after{content:"";position:absolute;left:1px;top:1px;width:3px;height:3px;border-radius:50%;
background:#ffe2a0;box-shadow:inset 0 0 1px #6b4a1e,0 0 3px rgba(255,226,160,.9);z-index:2;pointer-events:none}
.topbar .rcr-corner-chip:hover,.topbar .rcr-corner-chip:focus-visible{transform:translateY(-1px);outline:none}
@keyframes rcr-chip-glow{0%,100%{box-shadow:0 0 0 1px rgba(0,0,0,.9),inset 0 1px 0 rgba(255,226,160,.45),inset 0 -1px 0 rgba(0,0,0,.9),
inset 1px 0 0 rgba(255,226,160,.25),inset -1px 0 0 rgba(0,0,0,.8),0 0 8px rgba(240,184,73,.55),0 0 18px rgba(212,162,76,.3)}
50%{box-shadow:0 0 0 1px rgba(0,0,0,.9),inset 0 1px 0 rgba(255,226,160,.6),inset 0 -1px 0 rgba(0,0,0,.9),
inset 1px 0 0 rgba(255,226,160,.35),inset -1px 0 0 rgba(0,0,0,.8),0 0 16px rgba(255,214,120,.95),0 0 34px rgba(240,184,73,.6)}}
@media (prefers-reduced-motion:reduce){.topbar .rcr-corner-chip{animation:none !important}}
@media (max-width:1100px){.topbar .rcr-corner-chip{margin-left:14px}}
@media (max-width:640px){.topbar .rcr-corner-chip{margin-left:auto;margin-right:6px;border-radius:3px !important}
.topbar .rcr-corner-chip::before{inset:-5px}}
</style>'''


def _swap_hero_logo(m: 're.Match') -> str:
    attrs = m.group(1) + m.group(2)
    attrs = re.sub(r'\s(?:width|height|alt)="[^"]*"', '', attrs)
    return (f'{attrs} src="{BRONZE_LOGO_PATH}" alt="{BRONZE_LOGO_ALT}" '
            f'width="{BRONZE_W}" height="{BRONZE_H}">')


def apply_nb39_logo(doc: str) -> str:
    """NB-39: add the top-right gold-bronze corner chip (NB-40: hero banner left as the original neon-chip logo).
    Idempotent; safe on stored pages."""
    # NB-40 (Peter): hero banner stays the original neon-chip rcr-qiso-logo.jpg from 0fc2b58;
    # the gold-bronze logo is used only for the top-right corner chip.
    if '<nav class="topbar">' in doc:
        def _chip(m):
            if 'class="rcr-corner-chip"' in m.group(1):
                return m.group(0)
            return m.group(1) + CORNER_CHIP_HTML + m.group(2)
        doc = _TOPBAR_RE.sub(_chip, doc)
    if 'id="rcr-nb39-css"' not in doc:
        doc = doc.replace('</head>', NB39_CSS + '</head>', 1) if '</head>' in doc else NB39_CSS + doc
    return doc


# NB-41: glowing blue ticker strip under the shared top HUD bar (replaces the old rainbow divider line).
_TICKER_ITEM = '<span>ROCK CITY READ&ensp;&bull;&ensp;POWERED BY QISO</span>'
TICKER_HTML = (
    '<div class="rcr-ticker" aria-hidden="true"><div class="rcr-ticker-track">'
    + '<div class="rcr-ticker-group">' + _TICKER_ITEM * 8 + '</div>'
    + '<div class="rcr-ticker-group">' + _TICKER_ITEM * 8 + '</div>'
    + '</div></div>'
)
NB41_TICKER_CSS = """<style id="rcr-nb41-ticker-css">
/* NB-41: hide the old divider line under the top bar; the blue ticker strip replaces it */
.topbar::after{display:none !important;content:none !important}
.topbar .rcr-ticker{flex:0 0 calc(100% + 44px);width:calc(100% + 44px);margin:8px -22px -10px;height:26px;overflow:hidden;
position:relative;display:flex;align-items:center;box-sizing:border-box;
background:linear-gradient(180deg,rgba(0,40,70,.55),rgba(2,12,26,.82));
border-top:1px solid #00d4ff;border-bottom:1px solid #38bdf8;
box-shadow:0 0 10px rgba(0,212,255,.55),0 0 22px rgba(56,189,248,.22),inset 0 0 12px rgba(0,212,255,.16)}
.topbar .rcr-ticker-track{display:flex;width:max-content;animation:rcr-ticker-scroll 38s linear infinite;will-change:transform}
.topbar .rcr-ticker-group{display:flex;flex:0 0 auto;align-items:center}
.topbar .rcr-ticker-group span{flex:0 0 auto;white-space:nowrap;padding:0 26px;
font-family:'Orbitron',system-ui,sans-serif;font-weight:700;font-size:.7rem;letter-spacing:.22em;text-transform:uppercase;
color:#7de8ff;text-shadow:0 0 6px rgba(0,212,255,.9),0 0 14px rgba(56,189,248,.55)}
@keyframes rcr-ticker-scroll{from{transform:translateX(0)}to{transform:translateX(-50%)}}
@media (prefers-reduced-motion:reduce){.topbar .rcr-ticker-track{animation:none !important}}
@media (max-width:640px){.topbar .rcr-ticker{flex-basis:calc(100% + 44px);margin-top:6px}
.topbar .rcr-ticker-group span{font-size:.64rem;padding:0 18px}}
html[data-theme="light"] .topbar .rcr-ticker{background:linear-gradient(180deg,#e0f2fe,#f0f9ff)}
html[data-theme="light"] .topbar .rcr-ticker-group span{color:#0369a1;text-shadow:none}
</style>"""


def apply_nb41_ticker(doc: str) -> str:
    """NB-41: add the glowing blue ROCK CITY READ / POWERED BY QISO marquee strip inside the shared top bar. Idempotent."""
    if '<nav class="topbar">' in doc and 'class="rcr-ticker"' not in doc:
        def _tick(m):
            return m.group(1) + TICKER_HTML + m.group(2)
        doc = _TOPBAR_RE.sub(_tick, doc, count=1)
    if 'id="rcr-nb41-ticker-css"' not in doc and 'class="rcr-ticker"' in doc:
        doc = doc.replace('</head>', NB41_TICKER_CSS + '</head>', 1) if '</head>' in doc else NB41_TICKER_CSS + doc
    return doc


# NB-40: INJURY REPORT top-nav tab on every page, right after Win-Loss (next to Full Model Report).
# Hospital red: crisp medical-red border, red glow, tiny red medical cross icon. No blue, no green.
_INJ_NAV_LINK = (
    '<a class="nav-link inj-tab{active}" href="/injuries">'
    '<svg class="inj-cross" viewBox="0 0 16 16" width="11" height="11" aria-hidden="true" focusable="false">'
    '<path d="M6 1.5h4v4.5h4.5v4H10v4.5H6V10H1.5V6H6z" fill="#ff1f3d" stroke="#ffb3bd" stroke-width=".7"/></svg>'
    'INJURY REPORT</a>'
)
_WL_LINK_END_RE = re.compile(r'<a class="nav-link[^"]*" href="/record">.*?</a>', re.S)
_REPORT_LINK_RE = re.compile(r'<a class="nav-link[^"]*" href="/daily/report">')

NB40_NAV_CSS = '''<style id="rcr-nb40-nav-css">
.topbar .nav-link.inj-tab,.nav-links .nav-link.inj-tab{display:inline-flex !important;align-items:center;gap:5px;
border:1px solid #ff1f3d !important;color:#ffb3bd !important;
background:linear-gradient(180deg,rgba(255,31,61,.20),rgba(22,4,8,.92)) !important;
box-shadow:0 0 10px rgba(255,31,61,.6),inset 0 0 8px rgba(255,31,61,.22) !important;
text-shadow:0 0 8px rgba(255,31,61,.85) !important;animation:nav-inj-pulse 2.4s ease-in-out infinite}
.topbar .nav-link.inj-tab:hover,.topbar .nav-link.inj-tab.active,
.nav-links .nav-link.inj-tab:hover,.nav-links .nav-link.inj-tab.active{
background:linear-gradient(180deg,#ff8a9a,#ff1f3d 55%,#b3001b) !important;color:#fff !important;text-shadow:none !important;
box-shadow:0 0 16px rgba(255,31,61,.95) !important}
.nav-link.inj-tab .inj-cross{flex:0 0 auto;filter:drop-shadow(0 0 3px rgba(255,31,61,.9))}
.nav-link.inj-tab:hover .inj-cross path,.nav-link.inj-tab.active .inj-cross path{fill:#fff !important;stroke:#ffd6dc !important}
@keyframes nav-inj-pulse{0%,100%{box-shadow:0 0 9px rgba(255,31,61,.52),inset 0 0 7px rgba(255,31,61,.18)}50%{box-shadow:0 0 16px rgba(255,31,61,.9),inset 0 0 11px rgba(255,31,61,.32)}}
html[data-theme="light"] .nav-link.inj-tab{color:#b3001b !important;text-shadow:none !important}
</style>'''


def apply_nb40_injury_nav(doc: str, active: bool = False) -> str:
    """Insert the hospital-red INJURY REPORT tab into the shared top nav. Idempotent."""
    if '<div class="nav-links">' not in doc:
        return doc

    def fix(m):
        inner = m.group(2)
        if 'href="/injuries"' in inner:
            return m.group(0)
        link = _INJ_NAV_LINK.format(active=' active' if active else '')
        wl = _WL_LINK_END_RE.search(inner)
        if wl:
            pos = wl.end()
        else:
            rp = _REPORT_LINK_RE.search(inner)
            pos = rp.start() if rp else len(inner.rstrip())
        return m.group(1) + inner[:pos] + link + inner[pos:] + m.group(3)

    doc = _NAV_LINKS_RE.sub(fix, doc, count=1)
    if 'id="rcr-nb40-nav-css"' not in doc and 'href="/injuries"' in doc:
        doc = doc.replace('</head>', NB40_NAV_CSS + '</head>', 1) if '</head>' in doc else NB40_NAV_CSS + doc
    return doc
