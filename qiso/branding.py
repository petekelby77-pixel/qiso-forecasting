"""RCR / Rock City Read branding: carbon-fiber logo, static assets, and the site-wide RCR theme.

Primary logo: carbon-fiber "RCR - ROCK CITY READ / THE FUTURE OF PREDICTIVE INTELLIGENCE /
POWERED BY QISO" emblem (static/rcr-qiso-logo.jpg), cropped tight around the emblem.
Spare asset: static/rcr-banner-alt.jpg (black-and-gold RCR banner).
"""
from __future__ import annotations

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


def logo_html() -> str:
    return (
        '<div class="site-logo-wrap" id="site-logo">'
        f'<img class="site-logo" src="{LOGO_PATH}" alt="{LOGO_ALT}" width="{LOGO_W}" height="{LOGO_H}" decoding="async">'
        '<div class="site-logo-caption">Powered by QISO</div>'
        '<div class="rcr-divider" aria-hidden="true"><span></span></div>'
        '</div>'
    )


def theme_css() -> str:
    return LOGO_CSS + THEME_CSS


def apply_branding(doc: str) -> str:
    """Serve-time fallback: add the RCR theme CSS and hero logo to a stored page that lacks them
    (e.g. a previously generated /daily/report file). No-op when the page already has them."""
    if '--rcr-gold' not in doc:
        css = '<style id="rcr-theme">' + theme_css() + '</style>'
        doc = doc.replace('</head>', css + '</head>', 1) if '</head>' in doc else css + doc
    if 'id="site-logo"' not in doc and '<main>' in doc:
        doc = doc.replace('<main>', '<main>\n' + logo_html(), 1)
    return doc
