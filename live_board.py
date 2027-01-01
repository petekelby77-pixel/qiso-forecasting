"""Render the redesigned QISO Live Board (/daily) as clean, accessible HTML.

Features:
  - Shared top navigation bar (Home, Today's Picks, Full Model Report)
  - Plain-English Today's Top Picks summary cards (high-confidence, 2+ pt DK/Kalshi splits, bankroll stakes)
  - Interactive client-side search box, league filter pills, and Top Picks Only vs All Games toggle
  - Color-coded confidence badges (green High, amber Medium, gray Low/Skip)
  - Clean em-dashes instead of broken empty shells or long unformatted injury walls
  - Clean separation of Today's Upcoming Games vs Yesterday's Finished Games
"""
from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from qiso.spread_display import SPREAD_CSS, spread_row_html
from qiso.branding import logo_html, theme_css
try:
    from qiso.sharp_splits import SPLITS_CSS
except Exception:
    SPLITS_CSS = ''

ROOT = Path(__file__).resolve().parent
PICKS_DIR = ROOT / 'reports/daily/picks'
OUT_HTML = ROOT / 'reports/daily/live_board.html'


def _fmt(val: Any, suffix: str = '', digits: int = 1) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)) or str(val).strip() in ('', 'nan', 'None'):
        return '—'
    try:
        return f"{float(val):.{digits}f}{suffix}"
    except Exception:
        return html.escape(str(val))


def _tier_badge(prob: Any, action: str = '') -> tuple:
    if action == 'skip':
        return 'Low / Skip', 'badge low'
    try:
        p = float(prob)
    except Exception:
        return 'Low', 'badge low'
    if p >= 0.72:
        return 'High', 'badge high'
    if p >= 0.60:
        return 'Medium', 'badge med'
    return 'Low', 'badge low'


def _clean_injury(raw: Any) -> str:
    s = '' if raw is None or (isinstance(raw, float) and pd.isna(raw)) else str(raw).strip()
    if not s:
        return '—'
    parts = [p.strip() for p in s.split('|') if p.strip()]
    if len(parts) <= 2:
        return html.escape(' · '.join(parts))
    return html.escape(f"{parts[0]} · +{len(parts) - 1} more")


_LINE_FIELDS = ('market_ml_home', 'market_ml_away', 'market_home_spread', 'market_total')
UNLINED_BADGE = 'Unlined / Non-D1'


def _has_number(val: Any) -> bool:
    if val is None:
        return False
    try:
        if pd.isna(val):
            return False
    except (TypeError, ValueError):
        pass
    try:
        f = float(val)
    except (TypeError, ValueError):
        return False
    return f == f and f not in (float('inf'), float('-inf'))


def is_unlined(r: Dict[str, Any]) -> bool:
    """True when a game has no sportsbook line at all (no moneyline, spread, or total).

    These are typically non-D1 / NAIA / D3 exhibitions (e.g. Montreat @ Elon, St. Joseph's
    Brooklyn @ Yale, La Sierra @ Cal State Northridge) whose 99-100% raw model probabilities
    are not market-tested, so they are kept out of the /daily top cards.
    """
    return not any(_has_number(r.get(k)) for k in _LINE_FIELDS)


def _rank(r: Dict[str, Any]) -> float:
    try:
        return float(r.get('pick_weight') or r.get('pick_prob') or 0)
    except (TypeError, ValueError):
        return 0.0


def _merge_v2_columns(df: 'pd.DataFrame', picks_csv: Path) -> 'pd.DataFrame':
    """NB-38: bring injury-adjustment + v2 columns from picks-v2-<day>.csv onto the board rows."""
    day = picks_csv.stem.replace('picks-', '')
    v2_path = picks_csv.parent / f'picks-v2-{day}.csv'
    if not v2_path.exists() or 'event_id' not in df.columns:
        return df
    try:
        v2 = pd.read_csv(v2_path, dtype={'event_id': str})
    except Exception:
        return df
    cols = [c for c in ('p_home_v2', 'raw_p_home_v2', 'v2_pick', 'v2_pick_prob', 'ats_v2') if c in v2.columns]
    inj = [c for c in v2.columns if c.startswith(('inj_', 'raw_')) and c not in df.columns and c not in cols]
    if not cols and not inj:
        return df
    key = ['sport', 'event_id']
    sub = v2[key + cols + inj].drop_duplicates(key)
    df = df.copy()
    df['sport'] = df['sport'].astype(str)
    sub = sub.copy(); sub['sport'] = sub['sport'].astype(str)
    return df.merge(sub, on=key, how='left')


def _start_utc(r: Dict[str, Any]):
    try:
        return pd.Timestamp(str(r.get('start_pt'))[:16]).tz_localize('America/Los_Angeles').tz_convert('UTC').isoformat()
    except Exception:
        return None


def _nb38_extras(r: Dict[str, Any], live_splits: Dict[str, Any]) -> str:
    """Live ticket/money splits + injury-adjustment badge for one game row."""
    out = ''
    try:
        from qiso.sharp_splits import splits_cell_html
        out += splits_cell_html(str(r.get('sport', '')), str(r.get('away', '')), str(r.get('home', '')),
                                _start_utc(r), live_splits)
    except Exception:
        pass
    try:
        from qiso.injury_adjust import injury_badge_html
        badge = injury_badge_html(r)
        if badge:
            out += f'<div class="inj-cell">{badge}</div>'
    except Exception:
        pass
    return out


def render_live_board(picks_csv: Path | None = None, out_path: Path = OUT_HTML) -> Path:
    if picks_csv is None:
        csvs = sorted(PICKS_DIR.glob('picks-????-??-??.csv'))
        picks_csv = csvs[-1] if csvs else None

    rows: List[Dict[str, Any]] = []
    as_of = 'Latest'
    if picks_csv and Path(picks_csv).exists():
        df = pd.read_csv(picks_csv, dtype={'event_id': str})
        df = _merge_v2_columns(df, Path(picks_csv))
        rows = df.to_dict('records')
        if rows:
            as_of = str(rows[0].get('as_of', picks_csv.stem))

    try:
        from qiso.sharp_splits import load_live_splits
        live_splits = load_live_splits()
    except Exception:
        live_splits = {}

    upcoming = [r for r in rows if str(r.get('game_state', 'pre')).lower() not in ('post', 'final') and r.get('sport_status', 'active') == 'active']
    finished = [r for r in rows if str(r.get('game_state', 'pre')).lower() in ('post', 'final')]
    # Top cards: only real lined games; unlined / non-D1 exhibitions stay accessible lower on the page.
    lined_upcoming = [r for r in upcoming if not is_unlined(r)]
    unlined_upcoming = sorted([r for r in upcoming if is_unlined(r)], key=_rank, reverse=True)
    from qiso.market_disagree import warning as market_warning
    from qiso.phase1_rules import benched_segments, is_benched, evaluate_total
    _benched = benched_segments()
    top_picks = sorted(
        [r for r in lined_upcoming if not market_warning(r)[0] and not is_benched(r.get('sport'), 'winner', _benched)[0]],
        key=_rank, reverse=True
    )[:4]

    top_cards = []
    for r in top_picks:
        lbl, cls = _tier_badge(r.get('pick_prob'), str(r.get('bankroll_action', '')))
        split_tag = ''
        if r.get('dk_kalshi_split_flagged'):
            split_tag = f'<span class="badge split">DK/Kalshi Split {_fmt(r.get("dk_kalshi_max_gap_pts"), " pts")}</span>'
        stake = r.get('suggested_stake')
        stake_txt = f"Suggested stake: ${float(stake):.0f}" if stake and not pd.isna(stake) and float(stake) > 0 else "Research / pass"
        top_cards.append(
            f'<div class="top-card">'
            f'<div class="row-between"><strong>{html.escape(str(r.get("sport","")).upper())}</strong><span class="{cls}">{lbl}</span></div>'
            f'<div class="matchup">{html.escape(str(r.get("away","")))} @ {html.escape(str(r.get("home","")))}</div>'
            f'<div class="pick-call">Pick: <strong>{html.escape(str(r.get("pick","—")))}</strong> ({_fmt(float(r.get("pick_prob",0))*100, "%", 0)})'
            f'{spread_row_html(r, tag="span", css="spread-row spread-row-card")}</div>'
            f'<div class="muted">{stake_txt} {split_tag}</div>'
            f'</div>'
        )

    def _row_html(r: Dict[str, Any]) -> str:
        sp = str(r.get('sport', '')).upper()
        lg_key = 'EPL' if sp == 'SOCCER' else sp
        lbl, cls = _tier_badge(r.get('pick_prob'), str(r.get('bankroll_action', '')))
        is_top = '1' if lbl == 'High' or r.get('dk_kalshi_split_flagged') else '0'
        _, ou_disp, _ = evaluate_total(r)
        ou_call = ou_disp or r.get('over_under_pick')
        ou_txt = '—' if not ou_call or str(ou_call) in ('nan', 'no market total') else html.escape(str(ou_call))
        mt = _fmt(r.get('market_total'))
        mod_t = _fmt(r.get('model_total'))
        ou_cell = f"{ou_txt} ({mod_t} vs {mt})" if ou_txt != '—' else '—'
        split_cell = (
            f'<span class="badge split">{_fmt(r.get("dk_kalshi_max_gap_pts"), " pts")}</span>'
            if r.get('dk_kalshi_split_flagged') else '—'
        )
        stake = r.get('suggested_stake')
        stake_cell = f"${float(stake):.0f}" if stake and not pd.isna(stake) and float(stake) > 0 else '—'
        unlined_badge = (
            f' <span class="badge unlined">{UNLINED_BADGE}</span>' if is_unlined(r) else ''
        )
        start_label = ''
        try:
            start_value = str(r.get('start_pt', '')).strip()
            if start_value:
                start_label = pd.Timestamp(start_value).strftime('%b %-d · %-I:%M %p PT')
        except Exception:
            pass
        date_tag = f'<div class="muted">{html.escape(start_label)}</div>' if start_label else ''
        return (
            f'<tr data-league="{html.escape(lg_key)}" data-top="{is_top}" data-unlined="{"1" if unlined_badge else "0"}">'
            f'<td><strong>{html.escape(lg_key)}</strong></td>'
            f'<td>{html.escape(str(r.get("away","")))} @ {html.escape(str(r.get("home","")))}{date_tag}{unlined_badge}</td>'
            f'<td><strong>{html.escape(str(r.get("pick","—")))}</strong></td>'
            f'<td><span class="{cls}">{lbl}</span></td>'
            f'<td class="spread-cell">{spread_row_html(r, tag="span", css="spread-row spread-row-table")}</td>'
            f'<td>{ou_cell}</td>'
            f'<td>{split_cell}</td>'
            f'<td>{stake_cell}</td>'
            f'<td class="muted">{_clean_injury(r.get("injury_flags"))}{_nb38_extras(r, live_splits)}</td>'
            f'</tr>'
        )

    unlined_items = ''.join(
        f'<li><strong>{html.escape(str(r.get("sport", "")).upper())}</strong> '
        f'{html.escape(str(r.get("away", "")))} @ {html.escape(str(r.get("home", "")))} — '
        f'Pick: {html.escape(str(r.get("pick", "—")))} ({_fmt(float(r.get("pick_prob", 0) or 0) * 100, "%", 0)}) '
        f'<span class="badge unlined">{UNLINED_BADGE}</span></li>'
        for r in unlined_upcoming
    )
    unlined_section = (
        f'<details class="unlined-section" id="unlined-games">'
        f'<summary>Unlined / Non-D1 games ({len(unlined_upcoming)}) — no sportsbook line; kept out of Top Picks</summary>'
        f'<p class="muted">These games have no sportsbook moneyline, spread, or total posted (often non-D1, NAIA, or D3 exhibitions). '
        f'They are listed here and marked in the Upcoming Games table for reference only.</p>'
        f'<ul class="unlined-list">{unlined_items}</ul></details>'
    ) if unlined_upcoming else ''

    up_rows = ''.join(_row_html(r) for r in upcoming) or '<tr><td colspan="9" class="muted">No upcoming active games.</td></tr>'
    fin_rows = ''.join(_row_html(r) for r in finished)

    counts = {}
    for r in upcoming:
        k = 'EPL' if str(r.get('sport', '')).upper() == 'SOCCER' else str(r.get('sport', '')).upper()
        counts[k] = counts.get(k, 0) + 1

    pills = [f'<button class="pill active" onclick="setLeague(\'ALL\', this)">All ({len(upcoming)})</button>']
    for lg in ('NFL', 'NBA', 'CFB', 'CBB', 'NHL', 'EPL'):
        pills.append(f'<button class="pill" onclick="setLeague(\'{lg}\', this)">{lg} ({counts.get(lg, 0)})</button>')

    html_doc = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Today's Picks | QISO Live Board</title>
<style>
:root{{--bg:#0b1220;--panel:#111c30;--border:#263854;--text:#f8fafc;--muted:#cbd5e1;--gold:#e2c37e;}}
*{{box-sizing:border-box}}
body{{background:var(--bg);color:var(--text);font:17px/1.5 system-ui,-apple-system,sans-serif;margin:0}}
.topbar{{display:flex;justify-content:space-between;align-items:center;padding:16px 24px;background:#080e1a;border-bottom:1px solid var(--border);flex-wrap:wrap;gap:12px}}
.brand strong{{color:var(--gold);font-size:1.15rem}} .brand span{{color:var(--muted);font-size:.9rem;margin-left:6px}}
.nav-links{{display:flex;gap:10px}}
.nav-link{{color:var(--muted);text-decoration:none;padding:8px 14px;border-radius:10px;font-weight:600}}
.nav-link.active,.nav-link:hover{{background:var(--panel);color:var(--text)}}
main{{max-width:1160px;margin:24px auto;padding:0 20px 60px}}
h1,h2{{color:var(--gold)}}
.top-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px;margin-bottom:24px}}
.top-card{{background:var(--panel);border:1px solid var(--border);border-radius:16px;padding:18px}}
.row-between{{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}}
.matchup{{font-size:1.08rem;font-weight:700;margin-bottom:6px}}
.pick-call{{margin-bottom:6px}}
.controls{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:16px 0}}
.controls input{{background:#0c1626;color:var(--text);border:1px solid var(--border);border-radius:10px;padding:10px 14px;font-size:1rem;min-width:240px}}
.pill{{background:#1e293b;color:var(--muted);border:1px solid var(--border);padding:8px 14px;border-radius:999px;cursor:pointer;font-weight:600}}
.pill.active{{background:var(--gold);color:#0b1220;border-color:var(--gold)}}
.badge{{display:inline-block;padding:4px 10px;border-radius:999px;font-size:.82rem;font-weight:700}}
.badge.high{{background:#064e3b;color:#a7f3d0}}
.badge.med{{background:#78350f;color:#fde68a}}
.badge.low{{background:#334155;color:#cbd5e1}}
.badge.split{{background:#1d4ed8;color:#dbeafe}}
.table-wrap{{overflow:auto;background:var(--panel);border:1px solid var(--border);border-radius:14px}}
table{{border-collapse:collapse;width:100%}}
th,td{{padding:12px 14px;text-align:left;border-bottom:1px solid #1e293b}}
th{{background:#0e192b;color:var(--gold)}}
.muted{{color:var(--muted);font-size:.9rem}}
.spread-row-card{{display:block}}
{SPREAD_CSS}
{theme_css()}
.badge.unlined{{background:#3f3f46;color:#e4e4e7;margin-left:6px}}
details.unlined-section{{background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:14px 18px;margin:20px 0}}
details.unlined-section summary{{cursor:pointer;font-weight:700;color:var(--gold)}}
.unlined-list{{margin:10px 0 0 0;padding-left:20px}}
.unlined-list li{{margin:4px 0}}
</style>{SPLITS_CSS}</head><body>
<nav class="topbar">
  <div class="brand"><strong>R · Rock City Read</strong> <span>QISO</span></div>
  <div class="nav-links">
    <a class="nav-link" href="/">Home</a>
    <a class="nav-link active" href="/daily">Today's Picks</a>
    <a class="nav-link" href="/daily/report">Full Model Report</a>
  </div>
</nav>
<main>
{logo_html()}
<h1>Today's Top Picks</h1>
<p class="muted">Slate date: {html.escape(as_of)} · {len(upcoming)} upcoming active games</p>
<div class="top-grid">{''.join(top_cards) or '<div class="top-card">No active picks posted yet.</div>'}</div>

<h2>Upcoming Games</h2>
<div class="controls">
  <input id="search" type="text" placeholder="Search team or matchup..." oninput="filterRows()" />
  {''.join(pills)}
  <button class="pill" id="top-toggle" onclick="toggleTop(this)">Top Picks Only</button>
</div>
<div class="table-wrap"><table id="upcoming-table">
  <thead><tr><th>League</th><th>Matchup</th><th>Pick</th><th>Confidence</th><th>Spread</th><th>Total Call</th><th>DK/Kalshi Split</th><th>Stake</th><th>Injuries</th></tr></thead>
  <tbody>{up_rows}</tbody>
</table></div>

{unlined_section}

{('<h2>Finished Games</h2><div class="table-wrap"><table><thead><tr><th>League</th><th>Matchup</th><th>Pick</th><th>Confidence</th><th>Spread</th><th>Total Call</th><th>DK/Kalshi Split</th><th>Stake</th><th>Injuries</th></tr></thead><tbody>' + fin_rows + '</tbody></table></div>') if fin_rows else ''}
</main>
<script>
let activeLeague = 'ALL';
let topOnly = false;
function setLeague(lg, btn) {{
  activeLeague = lg;
  document.querySelectorAll('.controls .pill:not(#top-toggle)').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  filterRows();
}}
function toggleTop(btn) {{
  topOnly = !topOnly;
  btn.classList.toggle('active', topOnly);
  filterRows();
}}
function filterRows() {{
  const q = document.getElementById('search').value.toLowerCase();
  document.querySelectorAll('#upcoming-table tbody tr[data-league]').forEach(tr => {{
    const lgOk = activeLeague === 'ALL' || tr.dataset.league === activeLeague;
    const topOk = !topOnly || tr.dataset.top === '1';
    const qOk = !q || tr.textContent.toLowerCase().includes(q);
    tr.style.display = (lgOk && topOk && qOk) ? '' : 'none';
  }});
}}
</script></body></html>'''

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding='utf-8')
    return out_path


if __name__ == '__main__':
    print(render_live_board())
