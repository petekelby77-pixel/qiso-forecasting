"""NB-33: Public Side & Fade the Public (Week 15) panel inside Sharp Action.

Reads committed data/public_splits.json (verified Steve Merril Dec 19, 2026 WagerTalk TV
Fade the Public breakdown — zero fabricated percentages) and compares each matchup against
QISO's real picks when available. Research & tracking only — not betting advice.
"""
from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Dict, List

from qiso import handicappers as HC

ROOT = Path(__file__).resolve().parent.parent
SPLITS_PATH = ROOT / 'data' / 'public_splits.json'


def load_public_splits(path: Path = SPLITS_PATH) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return {}


def _qiso_stance_for_public(game: Dict[str, Any], qgames: List[Dict[str, Any]]) -> str:
    g = HC.find_game(game.get('matchup') or '', qgames)
    if not g:
        return 'PENDING SLATE'
    pub = (game.get('public_side') or '').lower()
    qpick = (g.get('ats_lean') or '').strip()
    if qpick and qpick.upper() != 'PASS':
        for t in (g['away'], g['home']):
            toks = [w for w in t.lower().split() if len(w) >= 4]
            if any(w in pub for w in toks):
                return f'AGREE ({qpick})' if any(w in qpick.lower() for w in toks) else f'FADE ({qpick})'
    qp = (g.get('pick') or '').strip()
    if qp:
        prob = g.get('pick_prob')
        lbl = f'{qp} ({prob * 100:.1f}%)' if isinstance(prob, float) else qp
        toks = [w for w in qp.lower().split() if len(w) >= 4]
        return f'AGREE ({lbl})' if any(w in pub for w in toks) else f'FADE ({lbl})'
    return 'NO MATCH'


PUBLIC_SPLITS_CSS = '''<style id="rcr-public-splits-css">
.pub-panel{margin:18px 0 6px;padding:16px 18px;background:rgba(8,14,22,.92);
border:1px solid rgba(255,184,0,.55);border-radius:6px;box-shadow:0 0 14px rgba(255,184,0,.16)}
.pub-head{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin:0 0 10px}
.pub-head h3{margin:0;font-family:'Orbitron',system-ui,sans-serif;font-size:.9rem;letter-spacing:.12em;
text-transform:uppercase;color:#ffe08a}
.pub-links{display:flex;gap:10px;flex-wrap:wrap;font-size:.78rem}
.pub-links a{color:#7dffb3;text-decoration:none;font-weight:600}
.pub-links a:hover{text-decoration:underline}
.pub-meta{margin:0 0 12px;font-size:.84rem;color:#cbd5e1}
.pub-badge{display:inline-block;padding:2px 8px;border-radius:4px;font-family:'Orbitron',system-ui,sans-serif;
font-size:.6rem;font-weight:700;letter-spacing:.08em;white-space:nowrap}
.pub-badge.fade{background:rgba(255,77,109,.18);color:#ff94a8;border:1px solid rgba(255,77,109,.65)}
.pub-badge.agree{background:rgba(0,255,136,.16);color:#7dffb3;border:1px solid rgba(0,255,136,.6)}
.pub-badge.neutral{background:rgba(148,163,184,.16);color:#cbd5e1;border:1px solid rgba(148,163,184,.4)}
.pub-dog{display:inline-block;margin-left:6px;padding:1px 6px;border-radius:3px;font-size:.62rem;
font-family:'JetBrains Mono',ui-monospace,monospace;background:rgba(255,184,0,.18);color:#ffe08a;border:1px solid rgba(255,184,0,.55)}
.pub-note{font-size:.78rem;color:#94a3b8;line-height:1.4;margin-top:3px}
</style>'''


def public_side_panel_html(splits_path: Path = SPLITS_PATH, picks_dir: Path = HC.PICKS_DIR) -> str:
    data = load_public_splits(splits_path)
    games = data.get('games') or []
    if not games:
        return ''
    qgames = HC.qiso_games(picks_dir)
    rows = []
    for g in games:
        st = str(g.get('merril_stance') or 'NEUTRAL').upper()
        cls = 'fade' if st == 'FADE' else ('agree' if st == 'AGREE' else 'neutral')
        st_lbl = 'FADE THE PUBLIC' if st == 'FADE' else ('AGREE WITH PUBLIC' if st == 'AGREE' else 'NEUTRAL / PASS')
        dog_tag = '<span class="pub-dog">PUBLIC DOG</span>' if 'underdog' in str(g.get('public_type') or '').lower() else ''
        qiso_st = _qiso_stance_for_public(g, qgames)
        rows.append(
            '<tr>'
            f'<td class="mono">#{int(g.get("rank") or 0)}</td>'
            f'<td><strong>{html.escape(str(g.get("matchup") or ""))}</strong>'
            f'<div class="pub-note">{html.escape(str(g.get("kickoff_et") or ""))} &middot; {html.escape(str(g.get("tier") or ""))}</div></td>'
            f'<td><strong>{html.escape(str(g.get("public_side") or ""))}</strong>{dog_tag}</td>'
            f'<td><span class="pub-badge {cls}">{st_lbl}</span>'
            f'<div class="pub-note"><strong>{html.escape(str(g.get("merril_pick") or ""))}</strong> &mdash; {html.escape(str(g.get("notes") or ""))}</div></td>'
            f'<td class="mono">{html.escape(qiso_st)}</td>'
            '</tr>'
        )
    vurl = html.escape(str(data.get('video_url') or 'https://www.youtube.com/watch?v=Y5tNoR5VkKc'))
    rec_note = html.escape(str(data.get('recent_record_note') or ''))
    disc = html.escape(str(data.get('disclaimer') or 'Research & tracking only — not betting advice.'))
    return (
        PUBLIC_SPLITS_CSS +
        '<div class="pub-panel" id="public-side-panel">'
        '<div class="pub-head">'
        '<h3>Public Side &amp; Fade the Public (Week 15)</h3>'
        '<div class="pub-links">'
        f'<a href="{vurl}" target="_blank" rel="noopener">Steve Merril Video &#8599;</a>'
        '<a href="/pros-picks">All 76 Pros Picks &rarr;</a>'
        '<a href="/opening-lines">Opening Line Report &rarr;</a>'
        '</div></div>'
        f'<p class="pub-meta">{rec_note} Most-backed NFL Week 15 public sides (Dec 20 slate) with Steve Merril&#39;s verified Fade-the-Public stance and QISO comparison.</p>'
        '<div class="table-wrap sharp-table"><table><thead><tr>'
        '<th>Rank</th><th>Matchup</th><th>Public Side</th><th>Steve Merril Stance &amp; Notes</th><th>QISO Stance</th>'
        f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
        f'<p class="pub-note" style="margin-top:8px">{disc}</p>'
        '</div>'
    )
