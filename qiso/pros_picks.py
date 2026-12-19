"""NB-33: Dedicated Pros Picks page (/pros-picks) for Rock City Read / QISO.

Displays all verified public handicapper picks from committed data/pros_picks.csv
(Top 10 WagerTalk & Sharp Handicappers + verified outlets), matched against real QISO
picks for AGREE / FADE / NO MATCH badges. Nothing is fabricated.
Research & tracking only — not betting advice.
"""
from __future__ import annotations

import csv
import html
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from qiso import handicappers as HC

ROOT = Path(__file__).resolve().parent.parent
PROS_CSV = ROOT / 'data' / 'pros_picks.csv'

TOP_HANDICAPPERS: List[Dict[str, str]] = [
    {
        'name': 'Kelly Stewart (Kelly In Vegas)',
        'short': 'Kelly In Vegas',
        'outlet': 'WagerTalk',
        'match_key': 'Kelly Stewart',
        'url': 'https://www.wagertalk.com/profile/kelly-in-vegas',
        'note': '60–38–4 (60.4%) all sports since Oct 10',
    },
    {
        'name': 'Teddy Covers',
        'short': 'Teddy Covers',
        'outlet': 'WagerTalk',
        'match_key': 'Teddy Covers',
        'url': 'https://www.wagertalk.com/profile/teddy-covers',
        'note': '69% NFL L4W · Opening Line Report host',
    },
    {
        'name': 'Oskeim Sports',
        'short': 'Oskeim Sports',
        'outlet': 'WagerTalk',
        'match_key': 'Oskeim Sports',
        'url': 'https://www.wagertalk.com/profile/oskeim-sports',
        'note': 'Quant & situational ATS specialist',
    },
    {
        'name': 'Gianni the Greek',
        'short': 'Gianni the Greek',
        'outlet': 'WagerTalk',
        'match_key': 'Gianni the Greek',
        'url': 'https://www.wagertalk.com/profile/gianni-the-greek',
        'note': 'Steam & market-move specialist',
    },
    {
        'name': 'The Prez (Lawrence Prezman)',
        'short': 'The Prez',
        'outlet': 'WagerTalk',
        'match_key': 'The Prez',
        'url': 'https://www.wagertalk.com/profile/the-prez',
        'note': 'NHL & multi-sport sharp',
    },
    {
        'name': 'Bill "Krackman" Krackomberger',
        'short': 'Bill Krackman',
        'outlet': 'WagerTalk',
        'match_key': 'Krackomberger',
        'url': 'https://www.wagertalk.com/profile/bill-krackomberger',
        'note': 'KIV & Krack co-host on WagerTalk TV',
    },
    {
        'name': "Marco D'Angelo",
        'short': "Marco D'Angelo",
        'outlet': 'WagerTalk',
        'match_key': "Marco D'Angelo",
        'url': 'https://www.wagertalk.com/profile/marco-dangelo',
        'note': 'WagerTalk co-founder · Pros vs. Joes',
    },
    {
        'name': 'Steve Merril',
        'short': 'Steve Merril',
        'outlet': 'WagerTalk',
        'match_key': 'Steve Merril',
        'url': 'https://www.wagertalk.com/profile/steve-merril',
        'note': 'Fade the Public host (12–5 L4W)',
    },
    {
        'name': 'Ralph Michaels',
        'short': 'Ralph Michaels',
        'outlet': 'WagerTalk',
        'match_key': 'Ralph Michaels',
        'url': 'https://www.wagertalk.com/profile/ralph-michaels',
        'note': 'WagerTalk trends & totals specialist',
    },
    {
        'name': 'CBS Sports',
        'short': 'CBS Sports',
        'outlet': 'CBS Sports',
        'match_key': 'CBS Sports',
        'url': 'https://www.cbssports.com/nfl/picks/experts/against-the-spread/15/',
        'note': 'Prisco, Dubin, Wilson, Breech, Sullivan',
    },
    {
        'name': 'Covers',
        'short': 'Covers',
        'outlet': 'Covers',
        'match_key': 'Covers',
        'url': 'https://www.covers.com/',
        'note': 'Verified NFL/CFB/NHL/NBA staff plays',
    },
    {
        'name': 'Pickswise',
        'short': 'Pickswise',
        'outlet': 'Pickswise',
        'match_key': 'Pickswise',
        'url': 'https://www.pickswise.com/',
        'note': 'Daily multi-sport best bets',
    },
]


def load_pros_picks(path: Path = PROS_CSV) -> List[Dict[str, str]]:
    """Load all verified handicapper picks from data/pros_picks.csv."""
    try:
        with open(path, newline='', encoding='utf-8') as fh:
            return [dict(r) for r in csv.DictReader(fh) if (r.get('matchup') or '').strip()]
    except Exception:
        return []


def _norm_sport(s: str) -> str:
    u = str(s or '').strip().upper()
    return {'NCAAB': 'CBB', 'NCAAF': 'CFB', 'EPL': 'SOCCER'}.get(u, u)


def _match_qiso_stance(row: Dict[str, str], games: List[Dict[str, Any]]) -> Dict[str, str]:
    """Compare a verified external pick against real QISO picks (AGREE / FADE / NO MATCH)."""
    g = HC.find_game(row.get('matchup') or '', games)
    if not g:
        return {'stance': 'NO MATCH', 'qiso_pick': '—'}
    pick_txt = (row.get('pick') or '').strip()
    mkt = (row.get('market') or '').strip().lower()
    low = pick_txt.lower()

    # Totals market
    if 'total' in mkt or low.startswith('over') or low.startswith('under') or ' over ' in low or ' under ' in low:
        ou = (g.get('ou') or '').strip()
        if not ou or ou.upper() == 'PASS':
            return {'stance': 'NO MATCH', 'qiso_pick': 'PASS'}
        ext_dir = 'over' if 'over' in low else ('under' if 'under' in low else '')
        q_dir = 'over' if 'over' in ou.lower() else ('under' if 'under' in ou.lower() else '')
        if ext_dir and q_dir:
            return {'stance': 'AGREE' if ext_dir == q_dir else 'FADE', 'qiso_pick': ou}
        return {'stance': 'NO MATCH', 'qiso_pick': ou}

    # Spread or Moneyline: identify which team the handicapper picked
    side_team = ''
    if HC._same_team(re.sub(r'[+-]?\d+(?:\.\d+)?.*$', '', pick_txt).strip(), g['away']):
        side_team = g['away']
    elif HC._same_team(re.sub(r'[+-]?\d+(?:\.\d+)?.*$', '', pick_txt).strip(), g['home']):
        side_team = g['home']
    else:
        for team in (g['away'], g['home']):
            words = [w for w in re.split(r'\s+', team.lower()) if len(w) >= 4]
            if any(w in low for w in words):
                side_team = team
                break

    if not side_team:
        return {'stance': 'NO MATCH', 'qiso_pick': g.get('pick') or '—'}

    if 'spread' in mkt or re.search(r'[+-]\d', pick_txt):
        ats = (g.get('ats_lean') or '').strip()
        if ats and ats.upper() != 'PASS':
            q_side = g['away'] if HC._same_team(ats, g['away']) or any(
                w in ats.lower() for w in re.split(r'\s+', g['away'].lower()) if len(w) >= 4
            ) else (g['home'] if HC._same_team(ats, g['home']) or any(
                w in ats.lower() for w in re.split(r'\s+', g['home'].lower()) if len(w) >= 4
            ) else '')
            if q_side:
                return {'stance': 'AGREE' if q_side == side_team else 'FADE', 'qiso_pick': f'ATS: {ats}'}

    # Fallback / Moneyline comparison against QISO winner pick
    qpick = (g.get('pick') or '').strip()
    if qpick:
        prob = g.get('pick_prob')
        qlabel = f'{qpick} ({prob * 100:.1f}%)' if isinstance(prob, float) else qpick
        return {'stance': 'AGREE' if HC._same_team(qpick, side_team) else 'FADE', 'qiso_pick': qlabel}
    return {'stance': 'NO MATCH', 'qiso_pick': '—'}


def enriched_pros_picks(csv_path: Path = PROS_CSV, picks_dir: Path = HC.PICKS_DIR) -> List[Dict[str, Any]]:
    raw = load_pros_picks(csv_path)
    games = HC.qiso_games(picks_dir)
    out: List[Dict[str, Any]] = []
    for r in raw:
        m = _match_qiso_stance(r, games)
        out.append({
            'date': (r.get('date') or '').strip(),
            'sport': _norm_sport(r.get('sport') or ''),
            'handicapper': (r.get('handicapper') or '').strip(),
            'outlet': (r.get('outlet') or '').strip(),
            'matchup': (r.get('matchup') or '').strip(),
            'pick': (r.get('pick') or '').strip(),
            'market': (r.get('market') or '').strip(),
            'odds': (r.get('odds') or '').strip() or '—',
            'note': (r.get('confidence_or_note') or '').strip(),
            'source_url': (r.get('source_url') or '').strip(),
            'stance': m['stance'],
            'qiso_pick': m['qiso_pick'],
        })
    return out


PROS_CSS = '''<style id="rcr-pros-picks-css">
.pros-hero{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap;
padding:18px 22px;margin:0 0 18px;background:linear-gradient(135deg,rgba(0,255,136,.10),rgba(8,12,18,.94) 55%);
border:1px solid rgba(0,255,136,.72);
clip-path:polygon(14px 0,100% 0,100% calc(100% - 14px),calc(100% - 14px) 100%,0 100%,0 14px);
box-shadow:0 0 18px rgba(0,255,136,.28),inset 0 0 24px rgba(0,255,136,.06)}
.pros-hero h1{margin:0 0 4px;font-family:'Orbitron',system-ui,sans-serif;font-size:1.35rem;letter-spacing:.12em;
text-transform:uppercase;color:#8bffc6;text-shadow:0 0 12px rgba(0,255,136,.65)}
.pros-hero p{margin:0;color:#cbd5e1;font-size:.92rem;max-width:740px}
.pros-kpis{display:flex;gap:12px;flex-wrap:wrap}
.pros-kpi{padding:8px 14px;background:rgba(4,12,16,.88);border:1px solid rgba(0,255,136,.45);border-radius:6px;text-align:center;min-width:86px}
.pros-kpi b{display:block;font-family:'JetBrains Mono',ui-monospace,monospace;font-size:1.15rem;color:#7dffb3}
.pros-kpi span{font-family:'Orbitron',system-ui,sans-serif;font-size:.58rem;letter-spacing:.14em;text-transform:uppercase;color:#94a3b8}
.pros-roster{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;margin:0 0 18px}
.pros-capper{display:flex;flex-direction:column;gap:4px;padding:11px 13px;background:rgba(8,14,22,.92);
border:1px solid rgba(0,255,136,.32);border-radius:6px;transition:all .15s;cursor:pointer}
.pros-capper:hover,.pros-capper.active{border-color:#00ff88;background:rgba(0,255,136,.10);
box-shadow:0 0 14px rgba(0,255,136,.32)}
.pros-cap-head{display:flex;justify-content:space-between;align-items:center;gap:8px}
.pros-cap-name{font-family:'Orbitron',system-ui,sans-serif;font-size:.74rem;font-weight:700;color:#e6fff3;letter-spacing:.04em}
.pros-cap-cnt{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:.72rem;padding:1px 7px;border-radius:999px;
background:rgba(0,255,136,.16);color:#7dffb3;border:1px solid rgba(0,255,136,.5)}
.pros-cap-meta{font-size:.76rem;color:#94a3b8;line-height:1.35}
.pros-cap-links{display:flex;justify-content:space-between;align-items:center;margin-top:4px;font-size:.72rem}
.pros-cap-links a{color:#7de8ff;text-decoration:none;font-weight:600}
.pros-cap-links a:hover{text-decoration:underline;color:#00ff88}
.pros-filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:0 0 14px}
.pros-chip-group{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.pros-chip{cursor:pointer;padding:5px 11px;border-radius:4px;border:1px solid rgba(148,163,184,.35);
background:rgba(10,16,24,.9);color:#cbd5e1;font-family:'Orbitron',system-ui,sans-serif;font-size:.64rem;
letter-spacing:.08em;text-transform:uppercase;transition:all .14s}
.pros-chip:hover{border-color:#00ff88;color:#7dffb3}
.pros-chip.active{background:rgba(0,255,136,.18);border-color:#00ff88;color:#8bffc6;box-shadow:0 0 10px rgba(0,255,136,.35)}
.pros-select,.pros-search{background:#09111c;color:#e2e8f0;border:1px solid rgba(0,255,136,.4);border-radius:4px;
padding:6px 10px;font:600 .84rem 'Rajdhani',system-ui,sans-serif}
.pros-search{min-width:210px;flex:1 1 200px}
.pros-badge{display:inline-block;padding:2px 8px;border-radius:4px;font-family:'Orbitron',system-ui,sans-serif;
font-size:.62rem;font-weight:700;letter-spacing:.08em;white-space:nowrap}
.pros-badge.agree{background:rgba(0,255,136,.16);color:#7dffb3;border:1px solid rgba(0,255,136,.6)}
.pros-badge.fade{background:rgba(255,77,109,.16);color:#ff94a8;border:1px solid rgba(255,77,109,.6)}
.pros-badge.nomatch{background:rgba(148,163,184,.12);color:#94a3b8;border:1px solid rgba(148,163,184,.3)}
.pros-sport-pill{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:.72rem;padding:2px 6px;border-radius:3px;
background:rgba(0,212,255,.12);color:#9fe9ff;border:1px solid rgba(0,212,255,.35)}
.pros-note-cell{font-size:.78rem;color:#94a3b8;max-width:260px}
.pros-src-link{color:#7dffb3;text-decoration:none;font-weight:600;white-space:nowrap}
.pros-src-link:hover{text-decoration:underline}
.pros-quick-links{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0 0}
.pros-quick-links a{padding:6px 12px;border-radius:4px;text-decoration:none;font-family:'Orbitron',system-ui,sans-serif;
font-size:.64rem;letter-spacing:.1em;text-transform:uppercase;color:#9fe9ff;border:1px solid rgba(0,212,255,.45);background:rgba(0,212,255,.08)}
.pros-quick-links a:hover{border-color:#00ff88;color:#7dffb3;background:rgba(0,255,136,.12)}
.pros-disclaimer{margin:14px 0 0;font-size:.82rem;color:#94a3b8}
</style>'''


PROS_JS = '''<script id="rcr-pros-picks-js">
(function(){
  const DATA = window.RCR_PROS_PICKS || [];
  let sport = 'ALL', stance = 'ALL', capper = 'ALL', query = '';

  const tbody = document.getElementById('pros-tbody');
  const countEl = document.getElementById('pros-visible-count');
  const sel = document.getElementById('pros-capper-select');
  const search = document.getElementById('pros-search');

  function esc(s){
    return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }

  function matchCapper(row, key){
    if (key === 'ALL') return true;
    const k = key.toLowerCase();
    return (row.handicapper || '').toLowerCase().includes(k) || (row.outlet || '').toLowerCase().includes(k);
  }

  function render(){
    const q = query.trim().toLowerCase();
    const rows = DATA.filter(r => {
      if (sport !== 'ALL' && r.sport !== sport) return false;
      if (stance !== 'ALL' && r.stance !== stance) return false;
      if (!matchCapper(r, capper)) return false;
      if (q) {
        const hay = [r.matchup, r.handicapper, r.outlet, r.pick, r.market, r.note, r.sport].join(' ').toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (countEl) countEl.textContent = rows.length + ' of ' + DATA.length + ' verified picks';
    if (!tbody) return;
    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="7" style="text-align:center;color:#94a3b8;padding:18px">No picks match the current filters.</td></tr>';
      return;
    }
    tbody.innerHTML = rows.map(r => {
      const bcls = r.stance === 'AGREE' ? 'agree' : (r.stance === 'FADE' ? 'fade' : 'nomatch');
      const src = r.source_url ? '<a class="pros-src-link" href="' + esc(r.source_url) + '" target="_blank" rel="noopener">Source &#8599;</a>' : '—';
      const note = r.note ? '<div class="pros-note-cell">' + esc(r.note) + '</div>' : '';
      return '<tr>'
        + '<td><span class="pros-sport-pill">' + esc(r.sport) + '</span></td>'
        + '<td><strong>' + esc(r.matchup) + '</strong>' + note + '</td>'
        + '<td><strong>' + esc(r.handicapper) + '</strong><div style="font-size:.76rem;color:#94a3b8">' + esc(r.outlet) + '</div></td>'
        + '<td><strong style="color:#8bffc6">' + esc(r.pick) + '</strong></td>'
        + '<td class="mono">' + esc(r.market) + '<div style="font-size:.76rem;color:#94a3b8">' + esc(r.odds) + '</div></td>'
        + '<td><span class="pros-badge ' + bcls + '">' + esc(r.stance) + '</span><div style="font-size:.74rem;color:#cbd5e1;margin-top:3px">' + esc(r.qiso_pick) + '</div></td>'
        + '<td>' + src + '</td>'
        + '</tr>';
    }).join('');
  }

  document.querySelectorAll('[data-pros-sport]').forEach(btn => {
    btn.addEventListener('click', () => {
      sport = btn.getAttribute('data-pros-sport') || 'ALL';
      document.querySelectorAll('[data-pros-sport]').forEach(b => b.classList.toggle('active', b === btn));
      render();
    });
  });

  document.querySelectorAll('[data-pros-stance]').forEach(btn => {
    btn.addEventListener('click', () => {
      stance = btn.getAttribute('data-pros-stance') || 'ALL';
      document.querySelectorAll('[data-pros-stance]').forEach(b => b.classList.toggle('active', b === btn));
      render();
    });
  });

  document.querySelectorAll('[data-capper-key]').forEach(card => {
    card.addEventListener('click', (e) => {
      if (e.target && e.target.closest('a')) return;
      const k = card.getAttribute('data-capper-key') || 'ALL';
      capper = (capper === k) ? 'ALL' : k;
      if (sel) sel.value = capper === 'ALL' ? 'ALL' : (Array.from(sel.options).some(o => o.value === capper) ? capper : 'ALL');
      document.querySelectorAll('[data-capper-key]').forEach(c => c.classList.toggle('active', c.getAttribute('data-capper-key') === capper));
      render();
    });
  });

  if (sel) {
    sel.addEventListener('change', () => {
      capper = sel.value || 'ALL';
      document.querySelectorAll('[data-capper-key]').forEach(c => c.classList.toggle('active', c.getAttribute('data-capper-key') === capper));
      render();
    });
  }

  if (search) {
    search.addEventListener('input', () => {
      query = search.value || '';
      render();
    });
  }

  render();
})();
</script>'''


def render_pros_picks_page(csv_path: Path = PROS_CSV, picks_dir: Path = HC.PICKS_DIR) -> str:
    from qiso import tools_pages as T

    rows = enriched_pros_picks(csv_path=csv_path, picks_dir=picks_dir)
    agree_n = sum(1 for r in rows if r['stance'] == 'AGREE')
    fade_n = sum(1 for r in rows if r['stance'] == 'FADE')
    unique_cappers = sorted({r['handicapper'] for r in rows if r['handicapper']})

    roster_cards = []
    for c in TOP_HANDICAPPERS:
        k = c['match_key'].lower()
        cnt = sum(1 for r in rows if k in r['handicapper'].lower() or k in r['outlet'].lower())
        roster_cards.append(
            f'<div class="pros-capper" data-capper-key="{html.escape(c["match_key"])}" title="Click to filter picks by {html.escape(c["short"])}">'
            f'<div class="pros-cap-head"><span class="pros-cap-name">{html.escape(c["short"])}</span>'
            f'<span class="pros-cap-cnt">{cnt} pick{"s" if cnt != 1 else ""}</span></div>'
            f'<div class="pros-cap-meta">{html.escape(c["outlet"])} &middot; {html.escape(c["note"])}</div>'
            f'<div class="pros-cap-links"><span style="color:#64748b">Click card to filter</span>'
            f'<a href="{html.escape(c["url"])}" target="_blank" rel="noopener">Profile &#8599;</a></div>'
            '</div>'
        )

    capper_opts = ['<option value="ALL">All Handicappers / Outlets</option>'] + [
        f'<option value="{html.escape(name)}">{html.escape(name)}</option>' for name in unique_cappers
    ]

    sport_chips = ''.join(
        f'<button type="button" class="pros-chip{" active" if s == "ALL" else ""}" data-pros-sport="{s}">{lbl}</button>'
        for s, lbl in [('ALL', 'All'), ('NFL', 'NFL'), ('CFB', 'CFB'), ('NBA', 'NBA'), ('NHL', 'NHL'), ('CBB', 'CBB')]
    )
    stance_chips = ''.join(
        f'<button type="button" class="pros-chip{" active" if st == "ALL" else ""}" data-pros-stance="{st}">{lbl}</button>'
        for st, lbl in [('ALL', 'All Stances'), ('AGREE', 'QISO Agree'), ('FADE', 'QISO Fade'), ('NO MATCH', 'No Match')]
    )

    body = f'''
<section class="pros-hero" id="pros-picks-hero">
  <div>
    <h1>Pros Picks &middot; Top 10 WagerTalk &amp; Sharp Consensus</h1>
    <p>Verified public picks from Kelly In Vegas, Teddy Covers, the core WagerTalk sharp circle, and major outlets — side by side with QISO's real model leans.</p>
    <div class="pros-quick-links">
      <a href="/opening-lines">Opening Line Report &amp; Teddy Commentary &rarr;</a>
      <a href="/daily?sport=SHARP#public-side-panel">Public Side &amp; Fade the Public (Week 15) &rarr;</a>
      <a href="/daily?sport=SHARP#sharp-hc-panel">Personal Handicapper Log &amp; Leaderboard &rarr;</a>
    </div>
  </div>
  <div class="pros-kpis">
    <div class="pros-kpi"><b>{len(rows)}</b><span>Verified Picks</span></div>
    <div class="pros-kpi"><b>{agree_n}</b><span>QISO Agree</span></div>
    <div class="pros-kpi"><b>{fade_n}</b><span>QISO Fade</span></div>
    <div class="pros-kpi"><b>{len(unique_cappers)}</b><span>Cappers</span></div>
  </div>
</section>

<section class="tp-panel">
  <h2 style="margin-top:0">Top 10 WagerTalk &amp; Sharp Handicappers</h2>
  <p style="margin:0 0 12px;color:#94a3b8;font-size:.88rem">Tap any handicapper card to filter the board below, or open their verified profile directly.</p>
  <div class="pros-roster" id="pros-roster">{''.join(roster_cards)}</div>
</section>

<section class="tp-panel">
  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:12px">
    <h2 style="margin:0">All Verified Picks &middot; Dec 19, 2026</h2>
    <span class="mono" id="pros-visible-count" style="color:#7dffb3;font-size:.86rem">{len(rows)} of {len(rows)} verified picks</span>
  </div>
  <div class="pros-filters">
    <div class="pros-chip-group" role="group" aria-label="Filter by sport">{sport_chips}</div>
    <div class="pros-chip-group" role="group" aria-label="Filter by QISO stance">{stance_chips}</div>
    <select id="pros-capper-select" class="pros-select" aria-label="Filter by handicapper">{''.join(capper_opts)}</select>
    <input id="pros-search" class="pros-search" type="search" placeholder="Search team, capper, pick, or note...">
  </div>
  <div class="tp-table-wrap">
    <table class="tp-table" id="pros-picks-table">
      <thead>
        <tr>
          <th>Sport</th>
          <th>Matchup &amp; Notes</th>
          <th>Handicapper</th>
          <th>Pick</th>
          <th>Market / Odds</th>
          <th>QISO Stance</th>
          <th>Source</th>
        </tr>
      </thead>
      <tbody id="pros-tbody"></tbody>
    </table>
  </div>
  <p class="pros-disclaimer">Every pick above comes directly from verified public profiles, videos, or articles with clickable source links. Research &amp; tracking only — not betting advice.</p>
</section>
'''
    js = '<script>window.RCR_PROS_PICKS = ' + T._json(rows) + ';</script>' + PROS_JS
    return T._shell('Pros Picks', '/pros-picks', body, extra_css=PROS_CSS, extra_js=js)
