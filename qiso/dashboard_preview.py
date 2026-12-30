"""Safe, read-only Command Center redesign preview for Rock City Read / QISO."""
from __future__ import annotations

import html


NAV = [
    ("/", "Home"),
    ("/opening-lines", "Market Intelligence"),
    ("/daily", "Predictions"),
    ("/simulator", "Simulator"),
    ("/crypto", "Crypto Department"),
    ("/versus", "Human vs AI"),
    ("/record", "Performance"),
    ("/lab", "Research Lab"),
]


def _esc(value):
    return html.escape(str(value if value is not None else "—"), quote=True)


def render_dashboard_preview(data=None):
    """Render a non-production preview. Uses existing read-only command-center data."""
    if data is None:
        from qiso.command_center import collect
        data = collect()

    overall = data.get("overall") or {}
    record = "—"
    if overall.get("w") is not None and overall.get("l") is not None:
        record = f'{int(overall["w"]):,}–{int(overall["l"]):,}'
        if overall.get("pct") is not None:
            record += f' ({float(overall["pct"]):.1f}%)'

    games = data.get("games") or []
    slate = f'{len(games):,}' if data.get("board_available") else "Unavailable"
    hi = data.get("intuition") or {}
    human_record = "Unavailable"
    human = hi.get("record") if isinstance(hi, dict) else None
    if isinstance(human, dict) and human.get("win") is not None and human.get("loss") is not None:
        human_record = f'{int(human["win"]):,}–{int(human["loss"]):,}'

    nav = "".join(
        f'<a href="{href}"{" aria-current=page" if href == "/" else ""}>{_esc(label)}</a>'
        for href, label in NAV
    )
    cards = [
        ("/opening-lines", "MARKET INTELLIGENCE", "Odds · Opening lines · Movement", "chart"),
        ("/daily", "PREDICTIONS", "Model probabilities · Picks · Signals", "target"),
        ("/simulator", "QISO SIMULATOR", "Paper testing · Scenarios · Backtests", "sim"),
        ("/crypto", "CRYPTO DEPARTMENT", "Digital assets · Signals · Research", "crypto"),
        ("/versus", "HUMAN VS AI", "Compare selections · Decisions · Results", "versus"),
        ("/record", "PERFORMANCE", "Verified results · Accuracy · Calibration", "performance"),
        ("/lab", "RESEARCH LAB", "Experiments · Evidence · Model research", "research"),
    ]
    tiles = "".join(
        f'<a class="tile tile-{kind}" href="{href}"><span class="tile-mark" aria-hidden="true">{mark}</span>'
        f'<strong>{title}</strong><span>{desc}</span><i>OPEN DEPARTMENT →</i></a>'
        for href, title, desc, kind in cards
        for mark in [{"chart":"⌁","target":"◎","sim":"◈","crypto":"₿","versus":"⇄","performance":"↗","research":"⌘"}[kind]]
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#070a10">
<title>Command Center Preview | Rock City Read — Powered by QISO</title>
<style>
:root{{--gold:#e8bd62;--blue:#20b9ff;--cyan:#8de4ff;--green:#34e58a;--red:#ff5368;--ink:#070a10;--panel:rgba(8,15,25,.91);--line:rgba(65,190,255,.48)}}
*{{box-sizing:border-box}} body{{margin:0;color:#f4f7fb;background:
radial-gradient(ellipse at 50% -10%,rgba(0,145,255,.22),transparent 48%),
repeating-linear-gradient(27deg,rgba(255,255,255,.035) 0 1px,transparent 1px 4px),
linear-gradient(145deg,#151a22,#05070b 58%,#101722);
font:16px/1.45 system-ui,-apple-system,Segoe UI,sans-serif}}
a{{color:inherit;text-decoration:none}} .wrap{{max-width:1500px;margin:auto;padding:18px clamp(12px,2.2vw,32px) 40px}}
.masthead{{display:flex;align-items:center;gap:18px;padding:18px 22px;border:1px solid rgba(232,189,98,.65);
background:linear-gradient(110deg,rgba(7,12,19,.98),rgba(10,24,39,.94));box-shadow:0 0 24px rgba(0,158,255,.12),inset 0 0 20px rgba(232,189,98,.04)}}
.crest{{width:76px;height:76px;flex:0 0 76px;filter:drop-shadow(0 0 12px rgba(32,185,255,.55))}}
.brand{{min-width:0}} .brand h1{{margin:0;font-size:clamp(1.35rem,4vw,3.2rem);line-height:1.02;letter-spacing:.07em;font-weight:900;font-style:italic;text-shadow:0 2px 0 #68717d}}
.powered{{display:inline-block;margin-top:8px;font-weight:900;font-size:clamp(.95rem,2.3vw,1.65rem);letter-spacing:.16em;color:#9beaff;
text-shadow:0 0 5px #20b9ff,0 0 13px #008bff,0 0 24px rgba(0,145,255,.8)}}
.tagline{{margin-left:auto;text-align:right;color:var(--gold);font-weight:800;letter-spacing:.08em;text-transform:uppercase}}
.tagline small{{display:block;color:#9baebe;font-size:.72rem;margin-top:7px;letter-spacing:.12em}}
.nav{{display:flex;gap:7px;flex-wrap:wrap;margin:12px 0 20px;padding:10px;background:rgba(3,8,14,.94);border:1px solid var(--line);box-shadow:0 0 14px rgba(32,185,255,.12)}}
.nav a{{padding:10px 13px;border:1px solid rgba(75,145,185,.28);background:linear-gradient(#172432,#09111b);font-size:.76rem;font-weight:800;letter-spacing:.06em;text-transform:uppercase;clip-path:polygon(8px 0,100% 0,calc(100% - 8px) 100%,0 100%)}}
.nav a:hover,.nav a[aria-current=page]{{border-color:var(--gold);color:var(--gold);box-shadow:0 0 12px rgba(232,189,98,.2)}}
.hero{{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(230px,.7fr);gap:20px;align-items:center;padding:clamp(20px,4vw,48px);
border:1px solid rgba(32,185,255,.55);background:radial-gradient(ellipse at 85% 45%,rgba(0,143,255,.22),transparent 48%),linear-gradient(120deg,rgba(8,15,25,.98),rgba(8,20,34,.82));
box-shadow:inset 0 0 34px rgba(0,147,255,.07),0 8px 28px rgba(0,0,0,.4)}}
.eyebrow{{color:var(--blue);font-weight:900;letter-spacing:.2em;font-size:.76rem}} .hero h2{{margin:8px 0;font-size:clamp(2rem,5vw,4.3rem);line-height:1.02;text-transform:uppercase;font-style:italic}}
.hero h2 em{{display:block;color:var(--gold);font-style:normal;text-shadow:0 0 16px rgba(232,189,98,.25)}}
.hero p{{color:#b9c8d6;max-width:650px;margin:14px 0 0}} .orbit{{width:min(100%,300px);aspect-ratio:1;border-radius:50%;margin:auto;display:grid;place-items:center;
background:radial-gradient(circle at 35% 32%,#315e7d,#0a1728 42%,#03070d 70%);border:2px solid rgba(32,185,255,.65);
box-shadow:0 0 22px rgba(32,185,255,.45),inset 0 0 35px rgba(32,185,255,.24);position:relative}}
.orbit:before,.orbit:after{{content:"";position:absolute;inset:13%;border:2px solid rgba(32,185,255,.7);border-radius:50%;transform:rotate(-28deg) scaleY(.35)}}
.orbit:after{{transform:rotate(42deg) scaleY(.35);border-color:rgba(232,189,98,.6)}}
.orbit span{{font-size:4rem;color:#dff7ff;text-shadow:0 0 22px #20b9ff}}
.section-head{{display:flex;align-items:end;justify-content:space-between;gap:12px;margin:24px 2px 12px}}
.section-head h3{{margin:0;color:var(--gold);letter-spacing:.12em;font-size:1rem;text-transform:uppercase}}
.section-head p{{margin:0;color:#8fa3b6;font-size:.82rem}}
.departments{{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}}
.tile{{min-height:190px;padding:17px 15px;display:flex;flex-direction:column;gap:9px;border:1px solid rgba(232,189,98,.6);
background:linear-gradient(145deg,rgba(17,31,46,.96),rgba(5,10,17,.98));box-shadow:inset 0 0 18px rgba(32,185,255,.08),0 7px 20px rgba(0,0,0,.35);transition:transform .15s,border-color .15s}}
.tile:hover{{transform:translateY(-3px);border-color:var(--blue);box-shadow:0 0 18px rgba(32,185,255,.25)}}
.tile-mark{{font-size:2.3rem;line-height:1;color:var(--gold);text-shadow:0 0 12px rgba(232,189,98,.45)}}
.tile strong{{font-size:.9rem;letter-spacing:.06em;color:#f5f8fb}} .tile span:not(.tile-mark){{font-size:.8rem;color:#9fb2c2;flex:1}}
.tile i{{font-style:normal;color:var(--blue);font-size:.72rem;font-weight:900;letter-spacing:.1em}}
.tile-sim{{border-color:rgba(32,185,255,.95);box-shadow:0 0 17px rgba(32,185,255,.2),inset 0 0 20px rgba(32,185,255,.13)}}
.tile-crypto .tile-mark{{color:#ffbd4a}} .tile-versus{{border-color:rgba(32,185,255,.8)}}
.metrics{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-top:14px}}
.metric{{padding:17px;border:1px solid rgba(75,145,185,.4);background:var(--panel)}}
.metric label{{display:block;color:#8faabd;font-size:.7rem;font-weight:800;letter-spacing:.12em;text-transform:uppercase}}
.metric strong{{display:block;color:var(--gold);font-size:clamp(1.25rem,3vw,2rem);margin-top:5px}}
.metric small{{color:#7f96a8}}
.footer{{margin-top:22px;padding:14px;text-align:center;color:#7d93a5;border-top:1px solid rgba(232,189,98,.35);font-size:.72rem;letter-spacing:.12em}}
@media(max-width:1050px){{.departments{{grid-template-columns:repeat(3,minmax(0,1fr))}}}}
@media(max-width:680px){{.wrap{{padding:10px 10px 28px}}.masthead{{padding:13px;gap:10px}}.crest{{width:54px;height:60px;flex-basis:54px}}.tagline{{display:none}}.nav{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}}.nav a{{text-align:center;padding:10px 5px;font-size:.68rem}}.hero{{grid-template-columns:1fr;padding:22px 17px}}.orbit{{width:150px;grid-row:1}}.departments{{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}}.tile{{min-height:168px;padding:13px 11px}}.tile strong{{font-size:.78rem}}.metrics{{grid-template-columns:1fr}}}}
@media(prefers-reduced-motion:reduce){{*{{transition:none!important}}}}
</style></head><body><div class="wrap">
<header class="masthead">
<svg class="crest" viewBox="0 0 100 110" role="img" aria-label="QISO chip shield with R and sword motif">
<defs><linearGradient id="metal" x2="1" y2="1"><stop stop-color="#fff1bd"/><stop offset=".45" stop-color="#d49b37"/><stop offset="1" stop-color="#fff0b1"/></linearGradient></defs>
<path d="M50 4 91 19v39c0 23-16 37-41 48C25 95 9 81 9 58V19z" fill="#081421" stroke="url(#metal)" stroke-width="4"/>
<path d="M50 1v11M29 5v10M71 5v10M5 30h12M5 50h12M5 70h12M83 30h12M83 50h12M83 70h12" stroke="#20b9ff" stroke-width="3"/>
<path d="M34 34h32c12 0 17 7 17 16 0 8-5 13-13 15l15 17H66L53 68H45v14H30V34zm11 13v9h19c5 0 7-1 7-5s-2-4-7-4z" fill="url(#metal)"/>
<path d="m25 20 50 70M21 24l8-8 8 8" stroke="#20b9ff" stroke-width="2.5" opacity=".9"/>
<path d="M50 12v-8M40 7V0M60 7V0" stroke="#e8bd62" stroke-width="2"/>
</svg>
<div class="brand"><h1>ROCK CITY READ</h1><div class="powered">POWERED BY QISO</div></div>
<div class="tagline">INTELLIGENCE TODAY.<br>ADVANTAGE TOMORROW.<small>DESIGN PREVIEW · NOT LIVE</small></div>
</header>
<nav class="nav" aria-label="Main navigation">{nav}</nav>
<section class="hero"><div><div class="eyebrow">QISO INTELLIGENCE PLATFORM</div><h2>ANALYZE.<em>PREDICT. SIMULATE.</em></h2>
<p>One command center for sports intelligence, crypto research, model performance, and transparent Human vs AI comparisons. Paper-first. Evidence-led.</p></div>
<div class="orbit" aria-hidden="true"><span>Q</span></div></section>
<div class="section-head"><h3>Platform Departments</h3><p>Choose a workspace</p></div>
<section class="departments" aria-label="Platform departments">{tiles}</section>
<section class="metrics" aria-label="Current QISO data">
<div class="metric"><label>Official QISO Record</label><strong>{_esc(record)}</strong><small>Existing verified ledger only</small></div>
<div class="metric"><label>Today's Slate</label><strong>{_esc(slate)}</strong><small>Current command-center feed</small></div>
<div class="metric"><label>Human vs AI · Human Log</label><strong>{_esc(human_record)}</strong><small>Separate Human Intuition record</small></div>
</section>
<footer class="footer">ROCK CITY READ · POWERED BY QISO · SPORTS INTELLIGENCE · CRYPTO ANALYTICS · SIMULATION ENGINE</footer>
</div></body></html>"""
