"""NB-33: Dedicated Opening Line Report page (/opening-lines) for Rock City Read / QISO.

Self-contained in-page report built from committed data/opening_line_report.json
(Teddy Covers' Dec 14 Opening Line Report & Dec 18 Saturday Picks transcripts),
data/public_splits.json (Steve Merril's Dec 19 current lines), and real QISO model lines.
Zero fabricated lines or quotes. Research & tracking only — not betting advice.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from qiso import handicappers as HC
from qiso.public_splits import load_public_splits

ROOT = Path(__file__).resolve().parent.parent
REPORT_PATH = ROOT / 'data' / 'opening_line_report.json'

YOUTUBE_CHANNELS: List[Dict[str, str]] = [
    {
        'group': 'WagerTalk TV',
        'title': 'WagerTalk TV Channel',
        'url': 'https://www.youtube.com/@Wagertalk',
        'desc': 'Daily NFL, CFB, NBA, CBB & NHL sharp breakdowns and live shows.',
    },
    {
        'group': 'Teddy Covers',
        'title': 'Teddy Covers Playlist (WagerTalk TV)',
        'url': 'https://www.youtube.com/playlist?list=PLhz4vN97EdvhP6DadLFdPuAr07niXAkEz',
        'desc': 'Full archive of Teddy Covers opening line reports and best bets.',
    },
    {
        'group': 'Teddy Covers',
        'title': 'Teddy Covers: Saturday Picks (Dec 18)',
        'url': 'https://www.youtube.com/watch?v=KFdpgPi5cdQ',
        'desc': 'Seahawks @ Eagles + Bears @ Bills final Friday lines & leans.',
    },
    {
        'group': 'Teddy Covers',
        'title': 'Teddy Covers: Week 15 Opening Line Report',
        'url': 'https://www.youtube.com/watch?v=nzLmRoYBDXE',
        'desc': 'Monday Dec 13/14 openers and early sharp money moves across NFL Week 15.',
    },
    {
        'group': 'Steve Merril',
        'title': 'Steve Merril: Week 15 Fade the Public',
        'url': 'https://www.youtube.com/watch?v=Y5tNoR5VkKc',
        'desc': '6 most public NFL Week 15 sides (12–5 fading the public L4W).',
    },
    {
        'group': 'Steve Merril',
        'title': 'Steve Merril: Saturday NFL Picks',
        'url': 'https://www.youtube.com/watch?v=Vsg_LNLs_is',
        'desc': 'Saturday Dec 19 NFL doubleheader breakdown & totals analysis.',
    },
    {
        'group': 'Sharp Channels',
        'title': 'BettingPros YouTube',
        'url': 'https://www.youtube.com/@BettingPros',
        'desc': 'Consensus expert picks, line-movement recaps, and props.',
    },
    {
        'group': 'Sharp Channels',
        'title': 'SharpPro Sports Betting YouTube',
        'url': 'https://www.youtube.com/@Sharpprosportsbetting',
        'desc': 'Market-focused sports betting commentary and sharp angles.',
    },
    {
        'group': 'Sharp Channels',
        'title': 'The Action Network YouTube',
        'url': 'https://www.youtube.com/@TheActionNetwork',
        'desc': 'PRO Report breakdowns, public vs. sharp money, and podcasts.',
    },
    {
        'group': 'Sharp Channels',
        'title': 'SportsLine YouTube',
        'url': 'https://www.youtube.com/@SportsLine',
        'desc': 'Projection model simulations and expert game previews.',
    },
]


def load_opening_line_report(path: Path = REPORT_PATH) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return {}


def _extract_num(s: str) -> Optional[float]:
    m = re.search(r'([+-]?\d+(?:\.\d+)?)', str(s or ''))
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def _parse_current_from_desc(desc: str) -> Tuple[str, Optional[float]]:
    """Parse spread + total from Teddy's Dec 18 description string."""
    parts = [p.strip() for p in str(desc or '').split(',')]
    spread = parts[0].split('/')[0].strip() if parts else ''
    tot = None
    for p in parts:
        if 'total' in p.lower():
            tot = _extract_num(p)
    return spread, tot


def _delta_badge(open_val: Optional[float], cur_val: Optional[float], label: str) -> str:
    if open_val is None or cur_val is None:
        return '—'
    diff = round(cur_val - open_val, 1)
    if abs(diff) < 1e-9:
        return f'0.0 {label}'
    sign = '+' if diff > 0 else ''
    return f'{sign}{diff:.1f} {label}'


def build_opening_rows(report: Dict[str, Any], picks_dir: Path = HC.PICKS_DIR) -> List[Dict[str, Any]]:
    videos = report.get('videos') or []
    v_fri = videos[0] if len(videos) > 0 else {}
    v_mon = videos[1] if len(videos) > 1 else {}

    fri_odds: Dict[str, str] = v_fri.get('odds_listed_in_description') or {}
    mon_block: Dict[str, Any] = v_mon.get('monday_opening_lines_from_description') or {}
    splits = load_public_splits()
    split_by_game = {
        str(g.get('matchup') or '').strip(): g for g in (splits.get('games') or [])
    }
    qgames = HC.qiso_games(picks_dir)

    day_labels = [
        ('thursday_dec_17', 'Thu Dec 17'),
        ('saturday_dec_19', 'Sat Dec 19'),
        ('sunday_dec_20', 'Sun Dec 20'),
        ('monday_dec_21', 'Mon Dec 21'),
    ]

    rows: List[Dict[str, Any]] = []
    for key, day_lbl in day_labels:
        for item in mon_block.get(key) or []:
            game = str(item.get('game') or '').strip()
            open_line = str(item.get('line') or '').strip()
            open_tot_s = str(item.get('total') or '').strip()
            open_spread_num = _extract_num(open_line)
            open_tot_num = _extract_num(open_tot_s)

            cur_line = '—'
            cur_tot: Optional[float] = None
            cur_spread_num: Optional[float] = None

            # 1) Check QISO live picks CSV for Saturday Dec 19 games first
            qg = HC.find_game(game, qgames)
            if qg and qg.get('home_spread') is not None:
                hs = float(qg['home_spread'])
                # Express in favorite terms matching open_line
                if hs < 0:
                    cur_line = f'{qg["home"]} {hs:+.1f}'
                    cur_spread_num = hs
                elif hs > 0:
                    cur_line = f'{qg["away"]} {-hs:+.1f}'
                    cur_spread_num = -hs
                else:
                    cur_line = 'PK'
                    cur_spread_num = 0.0
                if qg.get('total') is not None:
                    cur_tot = float(qg['total'])

            # 2) Fallback / supplement from Dec 18 video description
            if game in fri_odds:
                f_sp, f_tot = _parse_current_from_desc(fri_odds[game])
                if cur_line == '—' and f_sp:
                    cur_line = f_sp
                    cur_spread_num = _extract_num(f_sp)
                if cur_tot is None and f_tot is not None:
                    cur_tot = f_tot

            # 3) Supplement Sunday Dec 20 games from Steve Merril's Dec 19 current line
            if cur_line == '—' and game in split_by_game:
                cl = str(split_by_game[game].get('current_line') or '').strip()
                if cl:
                    sp_part = cl.split('/')[0].strip()
                    cur_line = sp_part
                    cur_spread_num = _extract_num(sp_part)
                    if 'total' in cl.lower():
                        cur_tot = _extract_num(cl.split('Total')[-1])

            # Compute spread movement magnitude (positive = favorite got bigger)
            spread_move = '—'
            if open_spread_num is not None and cur_spread_num is not None:
                # Both expressed as negative favorite lines (e.g. -8.5 -> -11.5 is +3.0 pts toward fav)
                mv = round(abs(cur_spread_num) - abs(open_spread_num), 1)
                if abs(mv) < 1e-9:
                    spread_move = 'No move'
                else:
                    spread_move = f'{mv:+.1f} pts'

            tot_move = _delta_badge(open_tot_num, cur_tot, 'tot') if cur_tot is not None else '—'

            qiso_lean = '—'
            if qg:
                qp = (qg.get('pick') or '').strip()
                prob = qg.get('pick_prob')
                ats = (qg.get('ats_lean') or '').strip()
                parts = []
                if qp:
                    parts.append(f'{qp} ({prob * 100:.1f}%)' if isinstance(prob, float) else qp)
                if ats and ats.upper() != 'PASS':
                    parts.append(f'ATS: {ats}')
                qiso_lean = ' · '.join(parts) if parts else '—'

            rows.append({
                'day': day_lbl,
                'game': game,
                'open_line': open_line,
                'open_total': open_tot_s or '—',
                'cur_line': cur_line,
                'cur_total': f'{cur_tot:.1f}' if cur_tot is not None else '—',
                'spread_move': spread_move,
                'tot_move': tot_move,
                'qiso_lean': qiso_lean,
            })
    return rows


OPENING_CSS = '''<style id="rcr-opening-lines-css">
/* Wide banner. Keep the original artwork at its native aspect ratio. */
#site-logo{padding-top:0;margin:4px 0 16px !important}
#site-logo .logo-frame{
  width:min(1320px,98vw);gap:0;box-sizing:border-box;
  border-block:1px solid rgba(231,183,93,.55);
  background:linear-gradient(90deg,rgba(14,90,51,.17),#030506 44%,#030506 56%,rgba(107,22,28,.17)),
    repeating-linear-gradient(135deg,#101417 0 3px,#080a0c 3px 6px)}
#site-logo .site-logo{
  width:min(480px,73vw) !important;height:auto !important;padding:0;
  filter:none !important;
  -webkit-mask-image:linear-gradient(90deg,transparent,#000 5%,#000 95%,transparent) !important;
  mask-image:linear-gradient(90deg,transparent,#000 5%,#000 95%,transparent) !important}
#site-logo .logo-laser{display:block}
#site-logo .site-logo-caption{display:none}
@media(max-width:480px){#site-logo .site-logo{width:77vw !important}}

.ol-hero{padding:18px 22px;margin:0 0 18px;background:linear-gradient(135deg,rgba(0,212,255,.10),rgba(8,12,18,.94) 55%);
border:1px solid rgba(0,212,255,.65);
clip-path:polygon(14px 0,100% 0,100% calc(100% - 14px),calc(100% - 14px) 100%,0 100%,0 14px);
box-shadow:0 0 18px rgba(0,212,255,.22)}
.ol-hero h1{margin:0 0 6px;font-family:'Orbitron',system-ui,sans-serif;font-size:1.35rem;letter-spacing:.12em;
text-transform:uppercase;color:#9fe9ff;text-shadow:0 0 12px rgba(0,212,255,.6)}
.ol-hero p{margin:0;color:#cbd5e1;font-size:.92rem;max-width:820px}
.ol-shift-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px;margin:0 0 18px}
.ol-card{padding:16px 18px;background:rgba(8,14,22,.92);border:1px solid rgba(255,184,0,.45);border-radius:6px;
box-shadow:0 0 14px rgba(0,0,0,.35)}
.ol-card h3{margin:0 0 6px;font-family:'Orbitron',system-ui,sans-serif;font-size:.86rem;letter-spacing:.08em;color:#ffe08a}
.ol-lean{display:inline-block;margin:0 0 10px;padding:3px 9px;border-radius:4px;font-family:'JetBrains Mono',ui-monospace,monospace;
font-size:.78rem;background:rgba(0,255,136,.15);color:#7dffb3;border:1px solid rgba(0,255,136,.5)}
.ol-quote{margin:8px 0;padding:8px 12px;border-left:2px solid #00d4ff;background:rgba(0,212,255,.06);
font-style:italic;color:#e2e8f0;font-size:.86rem}
.ol-list{margin:8px 0 0;padding-left:18px;color:#cbd5e1;font-size:.84rem;line-height:1.48}
.ol-list li{margin-bottom:5px}
.ol-delta{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:.78rem;padding:2px 7px;border-radius:4px;white-space:nowrap}
.ol-delta.moved{background:rgba(255,184,0,.16);color:#ffe08a;border:1px solid rgba(255,184,0,.5)}
.ol-delta.flat{background:rgba(148,163,184,.12);color:#94a3b8;border:1px solid rgba(148,163,184,.3)}
.ol-yt-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px}
.ol-yt-card{display:flex;flex-direction:column;gap:4px;padding:12px 14px;text-decoration:none;background:rgba(8,14,22,.92);
border:1px solid rgba(0,212,255,.35);border-radius:6px;transition:all .15s}
.ol-yt-card:hover{border-color:#00ff88;background:rgba(0,255,136,.08);box-shadow:0 0 12px rgba(0,255,136,.28)}
.ol-yt-grp{font-family:'Orbitron',system-ui,sans-serif;font-size:.58rem;letter-spacing:.14em;text-transform:uppercase;color:#ffe08a}
.ol-yt-title{font-family:'Rajdhani',system-ui,sans-serif;font-size:1rem;font-weight:700;color:#e6fbff}
.ol-yt-desc{font-size:.78rem;color:#94a3b8;line-height:1.35}
.ol-vid-links{display:flex;gap:10px;flex-wrap:wrap;margin:10px 0 0}
.ol-vid-links a{padding:6px 12px;border-radius:4px;text-decoration:none;font-family:'Orbitron',system-ui,sans-serif;
font-size:.64rem;letter-spacing:.08em;text-transform:uppercase;color:#7dffb3;border:1px solid rgba(0,255,136,.5);background:rgba(0,255,136,.08)}
.ol-vid-links a:hover{background:rgba(0,255,136,.18)}
</style>'''


def _commentary_card(title: str, lean: str, quotes: List[str], takeaways: List[str], subtitle: str = '') -> str:
    q_html = ''.join(f'<blockquote class="ol-quote">{html.escape(q)}</blockquote>' for q in (quotes or [])[:3])
    t_html = ''.join(f'<li>{html.escape(t)}</li>' for t in (takeaways or []))
    sub = f'<div style="font-size:.76rem;color:#94a3b8;margin-bottom:6px">{html.escape(subtitle)}</div>' if subtitle else ''
    return (
        '<div class="ol-card">'
        f'<h3>{html.escape(title)}</h3>{sub}'
        f'<div class="ol-lean">{html.escape(lean)}</div>'
        f'{q_html}'
        f'<ul class="ol-list">{t_html}</ul>'
        '</div>'
    )


def render_opening_lines_page(report_path: Path = REPORT_PATH, picks_dir: Path = HC.PICKS_DIR) -> str:
    from qiso import tools_pages as T

    report = load_opening_line_report(report_path)
    rows = build_opening_rows(report, picks_dir=picks_dir)
    videos = report.get('videos') or []
    v_fri = videos[0] if len(videos) > 0 else {}
    v_mon = videos[1] if len(videos) > 1 else {}

    table_rows = []
    for r in rows:
        sm = r['spread_move']
        tm = r['tot_move']
        s_cls = 'moved' if sm not in ('—', 'No move') else 'flat'
        t_cls = 'moved' if tm not in ('—', '0.0 tot') else 'flat'
        table_rows.append(
            '<tr>'
            f'<td class="mono">{html.escape(r["day"])}</td>'
            f'<td><strong>{html.escape(r["game"])}</strong></td>'
            f'<td class="mono">{html.escape(r["open_line"])} <span style="color:#94a3b8">/ {html.escape(r["open_total"])}</span></td>'
            f'<td class="mono">{html.escape(r["cur_line"])} <span style="color:#94a3b8">/ {html.escape(r["cur_total"])}</span></td>'
            f'<td><span class="ol-delta {s_cls}">{html.escape(sm)}</span> <span class="ol-delta {t_cls}">{html.escape(tm)}</span></td>'
            f'<td class="mono" style="color:#9fe9ff">{html.escape(r["qiso_lean"])}</td>'
            '</tr>'
        )

    # Teddy Friday Best Bets cards
    fri_cards = []
    for game, gdata in (v_fri.get('games') or {}).items():
        fri_cards.append(_commentary_card(
            title=f'{game} · Friday Dec 18 Final Read',
            lean=f'Teddy Lean: {gdata.get("teddy_lean", "—")}',
            quotes=gdata.get('transcript_quotes') or [],
            takeaways=gdata.get('takeaways') or [],
            subtitle='Source: Teddy Covers (WagerTalk TV · Dec 18, 2026)',
        ))

    # Teddy Monday Opening Line Report cards
    mon_cards = []
    for game, gdata in (v_mon.get('saturday_game_commentary') or {}).items():
        mon_cards.append(_commentary_card(
            title=f'{game} · Monday Opening Line Report',
            lean=f'Monday Read: {gdata.get("teddy_lean", "—")}',
            quotes=gdata.get('transcript_quotes') or [],
            takeaways=gdata.get('takeaways') or [],
            subtitle=f'Source: Teddy Covers Opening Line Report (Dec 14/15) · {gdata.get("segment", "")}',
        ))

    yt_cards = ''.join(
        f'<a class="ol-yt-card" href="{html.escape(c["url"])}" target="_blank" rel="noopener">'
        f'<span class="ol-yt-grp">{html.escape(c["group"])}</span>'
        f'<span class="ol-yt-title">{html.escape(c["title"])} &#8599;</span>'
        f'<span class="ol-yt-desc">{html.escape(c["desc"])}</span>'
        '</a>'
        for c in YOUTUBE_CHANNELS
    )

    try:
        from qiso.opening_snapshots import render_snapshot_section
        snapshot_section = render_snapshot_section()
    except Exception:
        snapshot_section = ''
    body = f'''
<section class="ol-hero" id="opening-lines-hero">
  <h1>Opening Line Report &middot; NFL Week 15 &amp; Teddy Covers Commentary</h1>
  <p>Monday opening spreads &amp; totals compared against current market lines and QISO model leans, paired with Teddy Covers&#39; verified WagerTalk TV commentary and direct YouTube links — all self-contained right on this page.</p>
  <div class="ol-vid-links">
    <a href="https://www.youtube.com/watch?v=KFdpgPi5cdQ" target="_blank" rel="noopener">Watch Dec 18 Saturday Picks &#8599;</a>
    <a href="https://www.youtube.com/watch?v=nzLmRoYBDXE" target="_blank" rel="noopener">Watch Week 15 Opening Line Report &#8599;</a>
    <a href="/pros-picks">Open Pros Picks (76 Verified) &rarr;</a>
  </div>
</section>

{snapshot_section}

<section class="tp-panel">
  <h2 style="margin-top:0">Opening vs. Current vs. QISO Model Lines (NFL Week 15)</h2>
  <p style="margin:0 0 12px;color:#94a3b8;font-size:.86rem">Monday Dec 13/14 openers from Teddy Covers&#39; WagerTalk TV Opening Line Report compared with Dec 18–19 market numbers and QISO&#39;s live model leans.</p>
  <div class="tp-table-wrap">
    <table class="tp-table" id="opening-lines-table">
      <thead>
        <tr>
          <th>Day</th>
          <th>Matchup</th>
          <th>Opening (Spread / Total)</th>
          <th>Current (Spread / Total)</th>
          <th>Line Move</th>
          <th>QISO Model Lean</th>
        </tr>
      </thead>
      <tbody>{''.join(table_rows)}</tbody>
    </table>
  </div>
</section>

<section class="tp-panel" id="teddy-commentary">
  <h2 style="margin-top:0">Teddy Covers &middot; Verified Game Commentary (Monday-to-Friday Shift)</h2>
  <p style="margin:0 0 14px;color:#94a3b8;font-size:.86rem">Grounded directly in Teddy Covers&#39; public WagerTalk TV video transcripts. Notice his Monday-to-Friday shift on Seahawks @ Eagles: at Seattle -8.5 he leaned against Philly, then flipped to <strong>Eagles +11.5</strong> after the 3-point jump.</p>
  <div class="ol-shift-grid">{''.join(fri_cards)}</div>
  <div class="ol-shift-grid">{''.join(mon_cards)}</div>
</section>

<section class="tp-panel" id="sharp-youtube-channels">
  <h2 style="margin-top:0">Sharp &amp; YouTube Channels</h2>
  <p style="margin:0 0 12px;color:#94a3b8;font-size:.86rem">Direct links to WagerTalk TV, Teddy Covers, Steve Merril, BettingPros, SharpPro Sports Betting, Action Network, and SportsLine.</p>
  <div class="ol-yt-grid">{yt_cards}</div>
  <p style="margin:14px 0 0;font-size:.82rem;color:#94a3b8">Research &amp; tracking only — not betting advice.</p>
</section>
'''
    return T._shell('Opening Line Report', '/opening-lines', body, extra_css=OPENING_CSS)
