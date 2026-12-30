"""NB-40: Injury Report page (/injuries) and JSON (/api/injury-report).

Reads only local files (no network calls on the request path, so cold starts stay fast):
  * reports/daily/picks/picks-v2-<day>.csv  - today's slate with the NB-38 injury adjustment columns
  * data/live/injuries/<sport>.csv          - ESPN league injury feeds written by the background refresh
  * data/public_splits.json (live_splits)   - ScoresAndOdds ticket % / money % from the background refresh
When the ESPN CSVs are not on disk yet (fresh deploy, before the first background refresh) the page
falls back to the confirmed-out names stored in the picks file and says so. Nothing is fabricated.

Research & tracking only - not betting advice.
"""
from __future__ import annotations

import html
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import pandas as pd

from qiso import injury_adjust as IA

ROOT = Path(__file__).resolve().parent.parent
PT = ZoneInfo('America/Los_Angeles')
SPORTS = ['nba', 'nhl', 'nfl', 'cfb', 'cbb']
SPORT_LABEL = {'nba': 'NBA', 'nhl': 'NHL', 'nfl': 'NFL', 'cfb': 'CFB', 'cbb': 'CBB'}
HIGH_OUTS = 6
HIGH_DELTA = 1.5

CROSS_SVG = ('<svg class="inj-cross" viewBox="0 0 16 16" width="11" height="11" aria-hidden="true" focusable="false">'
             '<path d="M6 1.5h4v4.5h4.5v4H10v4.5H6V10H1.5V6H6z" fill="#ff1f3d" stroke="#ff8a9a" stroke-width=".6"/></svg>')


def _num(v: Any) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _s(v: Any) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ''
    s = str(v).strip()
    return '' if s.lower() == 'nan' else s


def latest_picks(picks_dir: Path = IA.PICKS_DIR) -> Tuple[Optional[Path], str]:
    files = sorted(Path(picks_dir).glob('picks-v2-*.csv'))
    if not files:
        return None, ''
    p = files[-1]
    m = re.search(r'(\d{4}-\d{2}-\d{2})', p.name)
    return p, (m.group(1) if m else '')


def _status_class(status: str) -> str:
    s = status.lower()
    if s.startswith('out') or 'reserve' in s or 'suspend' in s or 'unable' in s:
        return 'out'
    if s.startswith('doubtful'):
        return 'doubt'
    if s.startswith('questionable') or 'day' in s:
        return 'dtd'
    return 'other'


def _is_out_status(sport: str, status: str) -> bool:
    return IA._is_out(sport, status)


def _reason(note: str, status: str) -> str:
    n = _s(note)
    if not n or n.lower() in (status.lower(), 'ir', 'out', 'dtd', 'questionable', 'doubtful', 'day-to-day'):
        m = None
    else:
        m = re.search(r'\(([^)]{2,40})\)', n)
    if m:
        return m.group(1)
    return ''


def _pt_label(v: str) -> str:
    m = re.match(r'(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})', _s(v))
    if not m:
        return _s(v)
    y, mo, d, h, mi = map(int, m.groups())
    try:
        t = datetime(y, mo, d, h, mi)
        return t.strftime('%a %b %-d, %-I:%M %p PT')
    except ValueError:
        return _s(v)


def _fmt_pt(ts: Optional[datetime]) -> str:
    if ts is None:
        return 'n/a'
    return ts.astimezone(PT).strftime('%b %-d, %-I:%M %p PT')


def _read_feed_local(sport: str, inj_dir: Path, now: Optional[datetime] = None) -> Tuple[Optional[pd.DataFrame], str, Optional[datetime]]:
    """Local-only read of the cached ESPN feed (never fetches)."""
    if sport not in IA.FEED_SPORTS:
        return None, 'No live ESPN injury feed for this league', None
    p = Path(inj_dir) / f'{sport}.csv'
    if not p.exists():
        if sport == 'cfb':
            fb = _cfb_fallback_local(inj_dir, now)
            if fb is not None:
                return fb
        return None, 'ESPN injury feed not cached yet (background refresh pending)', None
    try:
        df = pd.read_csv(p, dtype={'team_id': str})
    except Exception as exc:
        if sport == 'cfb':
            fb = _cfb_fallback_local(inj_dir, now)
            if fb is not None:
                return fb
        return None, f'ESPN injury file unreadable: {type(exc).__name__}', None
    if df.empty:
        if sport == 'cfb':
            fb = _cfb_fallback_local(inj_dir, now)
            if fb is not None:
                return fb
        return None, 'ESPN injury feed empty', None
    upd = pd.to_datetime(df.get('updated'), utc=True, errors='coerce')
    newest = upd.max()
    if pd.isna(newest) or (pd.Timestamp(now or datetime.now(timezone.utc)) - newest).days > IA.STALE_DAYS:
        if sport == 'cfb':
            fb = _cfb_fallback_local(inj_dir, now)
            if fb is not None:
                return fb
        return None, f'ESPN {sport.upper()} injury feed stale (no current reports)', None
    mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)
    return df, 'ok', mtime


def _cfb_fallback_local(inj_dir: Path, now: Optional[datetime] = None) -> Optional[Tuple[pd.DataFrame, str, Optional[datetime]]]:
    """NB-49: fresh KOOGA bowl availability for CFB (no network on the request path)."""
    try:
        from qiso import cfb_availability as CFB
        df, note, mt = CFB.load_cfb_fallback(Path(inj_dir), allow_fetch=False, now=now)
    except Exception:
        return None
    if df is None or df.empty:
        return None
    if mt is None:
        d = CFB.feed_date(df)
        mt = datetime(d.year, d.month, d.day, 12, 0, tzinfo=timezone.utc) if d else None
    d = CFB.feed_date(df)
    label = f'{CFB.SOURCE_LABEL} (updated {d.isoformat()})' if d else CFB.SOURCE_LABEL
    return df, label, mt


def _team_players(feed: pd.DataFrame, team: str) -> List[Dict[str, Any]]:
    rows = feed[feed['team'].map(IA._norm_team) == IA._norm_team(team)]
    out = []
    for r in rows.to_dict('records'):
        st = _s(r.get('status'))
        if not st or st.lower() == 'active':
            continue
        out.append({'player': _s(r.get('player')), 'position': _s(r.get('position')).upper(), 'status': st,
                    'cls': _status_class(st), 'reason': _reason(_s(r.get('note')), st),
                    'updated': _s(r.get('updated'))})
    order = {'out': 0, 'doubt': 1, 'dtd': 2, 'other': 3}
    out.sort(key=lambda x: (order[x['cls']], x['player']))
    return out


def _team_players_kooga(feed: pd.DataFrame, team: str) -> List[Dict[str, Any]]:
    from qiso import cfb_availability as CFB
    label = CFB.match_team(feed, team)
    if label is None:
        return []
    return _team_players(feed, label)


def _fallback_outs(names: Any) -> List[Dict[str, Any]]:
    res = []
    for part in _s(names).split(';'):
        part = part.strip()
        if not part:
            continue
        m = re.match(r'^(.*?)\s*\(([^)]*)\)$', part)
        res.append({'player': m.group(1) if m else part, 'position': (m.group(2) if m else '').upper(),
                    'status': 'Out', 'cls': 'out', 'reason': '', 'updated': ''})
    return res


def _load_splits() -> Dict[str, Any]:
    try:
        from qiso.sharp_splits import load_live_splits
        return load_live_splits() or {}
    except Exception:
        return {}


def build_report(picks_dir: Path = IA.PICKS_DIR, inj_dir: Path = IA.INJ_DIR,
                 now: Optional[datetime] = None) -> Dict[str, Any]:
    path, day = latest_picks(picks_dir)
    report: Dict[str, Any] = {'day': day, 'games': [], 'coverage': {}, 'kpis': {}, 'splits_fetched_pt': ''}
    feeds: Dict[str, Tuple[Optional[pd.DataFrame], str, Optional[datetime]]] = {}
    for sp in SPORTS:
        feeds[sp] = _read_feed_local(sp, inj_dir, now=now)
        feed, note, mt = feeds[sp]
        report['coverage'][sp] = {'live': feed is not None, 'note': note, 'refreshed_pt': _fmt_pt(mt) if mt else ''}
    if path is None:
        return report
    df = pd.read_csv(path, dtype={'event_id': str})
    live_splits = _load_splits()
    try:
        from qiso import sharp_splits as SS
    except Exception:
        SS = None
    if live_splits.get('fetched_at_utc'):
        try:
            report['splits_fetched_pt'] = _fmt_pt(datetime.fromisoformat(live_splits['fetched_at_utc']))
        except Exception:
            pass
    games = []
    for r in df.to_dict('records'):
        sport = _s(r.get('sport')).lower()
        if sport not in SPORTS:
            continue
        feed, note, _ = feeds.get(sport, (None, 'No live ESPN injury feed for this league', None))
        inj_status = _s(r.get('inj_status')) or 'UNAVAILABLE'
        kooga = sport == 'cfb' and IA.is_cfb_fallback(feed)
        kooga_listed = False
        if kooga:
            from qiso import cfb_availability as CFB
            kooga_listed = CFB.team_listed(feed, _s(r.get('away'))) or CFB.team_listed(feed, _s(r.get('home')))
            if kooga_listed and inj_status not in ('ADJUSTED', 'NO_INJURIES'):
                # Picks file predates the KOOGA fallback (e.g. fresh deploy before the background
                # refresh re-ran the adjustment): show the fresh availability list anyway.
                inj_status = 'LISTED'
        g: Dict[str, Any] = {
            'sport': sport, 'event_id': _s(r.get('event_id')), 'away': _s(r.get('away')), 'home': _s(r.get('home')),
            'start_pt': _pt_label(r.get('start_pt')), 'start_sort': _s(r.get('start_pt')),
            'market_home_spread': _num(r.get('market_home_spread')), 'market_total': _num(r.get('market_total')),
            'raw_spread': _num(r.get('raw_model_home_spread')) if _num(r.get('raw_model_home_spread')) is not None else _num(r.get('model_home_spread')),
            'adj_spread': _num(r.get('model_home_spread')),
            'p_home': _num(r.get('p_home_v2')) if _num(r.get('p_home_v2')) is not None else _num(r.get('p_home')),
            'inj_status': inj_status, 'inj_delta': _num(r.get('inj_spread_delta')) or 0.0,
            'inj_note': _s(r.get('inj_note')) or note, 'feed_live': feed is not None, 'source': '',
        }
        if kooga and kooga_listed and inj_status in ('ADJUSTED', 'NO_INJURIES', 'LISTED'):
            g['away_players'] = _team_players_kooga(feed, g['away'])
            g['home_players'] = _team_players_kooga(feed, g['home'])
            g['source'] = note
            g['feed_live'] = True
            if inj_status == 'LISTED':
                g['inj_note'] = note
        elif feed is not None and inj_status in ('ADJUSTED', 'NO_INJURIES'):
            g['away_players'] = _team_players(feed, g['away'])
            g['home_players'] = _team_players(feed, g['home'])
            g['source'] = 'ESPN live injury feed'
        elif inj_status in ('ADJUSTED', 'NO_INJURIES'):
            g['away_players'] = _fallback_outs(r.get('inj_away_out'))
            g['home_players'] = _fallback_outs(r.get('inj_home_out'))
            g['source'] = 'confirmed outs saved with today\'s picks (live ESPN detail not cached yet)'
            g['feed_live'] = False
        else:
            g['away_players'], g['home_players'] = [], []
        players = g['away_players'] + g['home_players']
        g['outs'] = sum(1 for p in players if _is_out_status(sport, p['status']))
        g['dtd'] = sum(1 for p in players if p['cls'] in ('dtd', 'doubt'))
        g['has_data'] = g['source'] != ''
        g['high_impact'] = bool(g['has_data'] and (g['outs'] >= HIGH_OUTS or abs(g['inj_delta']) >= HIGH_DELTA))
        # live splits
        g['splits'] = None
        if SS is not None and live_splits.get('games'):
            try:
                m = SS.match_game(sport, g['away'], g['home'], None, live_splits['games'])
            except Exception:
                m = None
            if m:
                sp = (m.get('markets') or {}).get('spread') or {}
                ml = (m.get('markets') or {}).get('moneyline') or {}
                sig = [s for s in (m.get('sharp_signals') or SS.sharp_signals(m))]
                g['splits'] = {
                    'spread': ({'a': sp.get('side_a'), 'b': sp.get('side_b'), 'ta': sp.get('tickets_a'), 'tb': sp.get('tickets_b'),
                                'ma': sp.get('money_a'), 'mb': sp.get('money_b')} if sp.get('available') else None),
                    'ml': ({'a': ml.get('side_a'), 'b': ml.get('side_b'), 'ta': ml.get('tickets_a'), 'tb': ml.get('tickets_b'),
                            'ma': ml.get('money_a'), 'mb': ml.get('money_b')} if ml.get('available') else None),
                    'signals': [{'market': s['market'], 'label': s['label'], 'tickets': s['tickets'], 'money': s['money']} for s in sig],
                }
        games.append(g)
    games.sort(key=lambda g: (not g['has_data'], -g['outs'], -abs(g['inj_delta']), -g['dtd'], g['start_sort']))
    report['games'] = games
    with_data = [g for g in games if g['has_data']]
    uniq_out, uniq_dtd = set(), set()
    for g in with_data:
        for p in g['away_players'] + g['home_players']:
            key = (g['sport'], p['player'])
            if _is_out_status(g['sport'], p['status']):
                uniq_out.add(key)
            elif p['cls'] in ('dtd', 'doubt'):
                uniq_dtd.add(key)
    refreshed = [feeds[s][2] for s in SPORTS if feeds[s][2] is not None]
    report['kpis'] = {
        'games_total': len(games),
        'games_with_data': len(with_data),
        'outs': len(uniq_out),
        'dtd': len(uniq_dtd - uniq_out),
        'high_impact': sum(1 for g in with_data if g['high_impact']),
        'refreshed_pt': _fmt_pt(max(refreshed)) if refreshed else 'pending',
    }
    return report


# ------------------------------------------------------------------ rendering
def _spread_txt(g: Dict[str, Any], v: Optional[float]) -> str:
    if v is None:
        return 'n/a'
    return f"{html.escape(g['home'])} {v:+.1f}"


def _market_txt(g: Dict[str, Any]) -> str:
    parts = []
    m = g['market_home_spread']
    if m is not None:
        parts.append(f"{html.escape(g['home'])} {m:+g}" if m != 0 else f"{html.escape(g['home'])} PK")
    if g['market_total'] is not None:
        parts.append(f"O/U {g['market_total']:g}")
    return ' &middot; '.join(parts) if parts else 'No market line'


def _players_html(players: List[Dict[str, Any]], team: str, has_data: bool) -> str:
    e = html.escape
    head = f'<div class="ir-team">{e(team)}</div>'
    if not has_data:
        return head + '<div class="ir-none">No live ESPN feed</div>'
    if not players:
        return head + '<div class="ir-none">No players listed on ESPN injury report</div>'
    items = []
    for p in players:
        pos = f'<span class="ir-pos">{e(p["position"])}</span>' if p['position'] else ''
        reason = f'<span class="ir-reason">{e(p["reason"])}</span>' if p['reason'] else ''
        items.append(f'<li>{pos}<span class="ir-name">{e(p["player"])}</span>'
                     f'<span class="ir-pill {p["cls"]}">{e(p["status"].upper())}</span>{reason}</li>')
    return head + '<ul class="ir-players">' + ''.join(items) + '</ul>'


def _splits_html(g: Dict[str, Any]) -> str:
    e = html.escape
    s = g.get('splits')
    if not s or not (s.get('spread') or s.get('ml') or s.get('signals')):
        return '<span class="ir-na">Splits: N/A</span>'
    out = []
    sp = s.get('spread')
    if sp:
        out.append(f'<span class="ir-split"><b>Spread</b> {e(_s(sp["a"]))} {sp["ta"]}% tix / {sp["ma"]}% $ &middot; '
                   f'{e(_s(sp["b"]))} {sp["tb"]}% tix / {sp["mb"]}% $</span>')
    ml = s.get('ml')
    if ml:
        out.append(f'<span class="ir-split"><b>ML</b> {e(_s(ml["a"]))} {ml["ta"]}% tix / {ml["ma"]}% $ &middot; '
                   f'{e(_s(ml["b"]))} {ml["tb"]}% tix / {ml["mb"]}% $</span>')
    for x in s.get('signals') or []:
        lbl = x['label'] + (' ML' if x['market'] == 'moneyline' else '')
        out.append(f'<span class="badge sharp-signal">Sharp: {e(lbl)} ({x["tickets"]}% tix / {x["money"]}% $)</span>')
    return ''.join(out)


def _card(g: Dict[str, Any]) -> str:
    e = html.escape
    hi = ' high' if g['high_impact'] else ''
    badges = f'<span class="ir-sport">{SPORT_LABEL.get(g["sport"], g["sport"].upper())}</span>'
    if g['high_impact']:
        badges += f'<span class="ir-hi">{CROSS_SVG} HIGH IMPACT</span>'
    if g['has_data']:
        badges += f'<span class="ir-count">{g["outs"]} out &middot; {g["dtd"]} DTD/Q</span>'
    if g['has_data'] and g['inj_status'] == 'ADJUSTED':
        model = (f'<span><b>QISO spread</b> {_spread_txt(g, g["raw_spread"])} &rarr; '
                 f'<b>Injury-adjusted</b> {_spread_txt(g, g["adj_spread"])} '
                 f'<span class="badge inj-adj">Adj: {g["inj_delta"]:+.1f} pts</span></span>')
    elif g['has_data'] and g['inj_status'] == 'LISTED':
        model = (f'<span><b>QISO spread</b> {_spread_txt(g, g["adj_spread"])} '
                 f'<span class="ir-na">availability listed (KOOGA); adjustment applies on the next refresh</span></span>')
    elif g['has_data']:
        model = f'<span><b>QISO spread</b> {_spread_txt(g, g["adj_spread"])} <span class="ir-na">no confirmed outs</span></span>'
    else:
        model = f'<span><b>QISO spread</b> {_spread_txt(g, g["adj_spread"])} <span class="ir-na">injury adjustment unavailable</span></span>'
    if g['p_home'] is not None:
        fav_home = g['p_home'] >= 0.5
        team = g['home'] if fav_home else g['away']
        p = g['p_home'] if fav_home else 1 - g['p_home']
        model += f'<span><b>QISO win prob</b> {e(team)} {p * 100:.1f}%</span>'
    src = f'<div class="ir-src">{e(g["source"])}</div>' if g['source'] and ('saved' in g['source'] or 'KOOGA' in g['source']) else ''
    note = ''
    if not g['has_data']:
        note = f'<div class="ir-nofeed">{e(g["inj_note"] or "No live ESPN injury feed")}</div>'
    return (f'<article class="ir-card{hi}" data-sport="{g["sport"]}" data-high="{1 if g["high_impact"] else 0}" '
            f'data-has="{1 if g["has_data"] else 0}">'
            f'<header class="ir-head"><div class="ir-match">{e(g["away"])} <span>@</span> {e(g["home"])}</div>'
            f'<div class="ir-badges">{badges}</div></header>'
            f'<div class="ir-meta">{e(g["start_pt"])} &middot; Market: {_market_txt(g)}</div>'
            f'<div class="ir-cols"><div class="ir-col">{_players_html(g["away_players"], g["away"] + " (away)", g["has_data"])}</div>'
            f'<div class="ir-col">{_players_html(g["home_players"], g["home"] + " (home)", g["has_data"])}</div></div>'
            f'{note}{src}'
            f'<div class="ir-strip">{model}<span class="ir-splits">{_splits_html(g)}</span></div>'
            '</article>')


def render_injury_report_page(report: Optional[Dict[str, Any]] = None) -> str:
    from qiso import tools_pages as T
    rep = build_report() if report is None else report
    k = rep.get('kpis') or {}
    cov = rep.get('coverage') or {}
    live = [SPORT_LABEL[s] for s in SPORTS if cov.get(s, {}).get('live')]
    missing = [f"{SPORT_LABEL[s]} ({cov.get(s, {}).get('note') or 'no feed'})" for s in SPORTS if not cov.get(s, {}).get('live')]
    pills = ''.join(f'<button class="pill{" active" if s == "ALL" else ""}" data-filter="{s}" onclick="irSport(this)">{s}</button>'
                    for s in ['ALL'] + [SPORT_LABEL[x] for x in SPORTS])
    cards = ''.join(_card(g) for g in rep['games']) or '<p class="ir-none">No slate found.</p>'
    kpis = [
        ('Games w/ live injury data', f"{k.get('games_with_data', 0)} / {k.get('games_total', 0)}"),
        ('Confirmed Out / IR', str(k.get('outs', 0))),
        ('Day-To-Day / Questionable / Doubtful', str(k.get('dtd', 0))),
        ('High-impact games', str(k.get('high_impact', 0))),
        ('Last feed refresh', k.get('refreshed_pt', 'pending')),
    ]
    kpi_html = ''.join(f'<div class="ir-kpi"><div class="ir-kpi-l">{html.escape(a)}</div><div class="ir-kpi-v">{html.escape(b)}</div></div>'
                       for a, b in kpis)
    splits_note = f" ScoresAndOdds splits refreshed {html.escape(rep['splits_fetched_pt'])}." if rep.get('splits_fetched_pt') else ''
    body = f'''
<section class="ir-hero">
  <h1>{CROSS_SVG} Injury Report</h1>
  <p>Every game on the {html.escape(rep.get("day") or "latest")} slate, sorted by injury impact (most confirmed Out / IR first), with the QISO injury adjustment and live ticket/money splits side by side.</p>
</section>
<div class="ir-kpis">{kpi_html}</div>
<div class="controls ir-controls">{pills}<button class="pill" id="ir-high" onclick="irHigh(this)">High-Impact Only</button>
<button class="pill" id="ir-data" onclick="irData(this)">Hide games without feed</button></div>
<div class="ir-grid" id="ir-grid">{cards}</div>
<section class="tp-panel ir-coverage">
  <h2 style="margin-top:0">Feed coverage</h2>
  <p><b>Live ESPN injury data:</b> {html.escape(", ".join(live)) or "none right now"}.</p>
  <p><b>No live ESPN feed right now:</b> {html.escape("; ".join(missing)) or "none"}.</p>
  <p class="ir-fine">Only confirmed unavailable players (Out / Injured Reserve / Suspension; Doubtful too in NFL/CFB) move the QISO spread. Day-To-Day and Questionable players are listed but not counted. ESPN does not label star players, so the adjustment is a small, position-weighted estimate.{splits_note} Research &amp; tracking only - not betting advice.</p>
</section>'''
    js = '''<script>
let irCur='ALL', irHighOnly=false, irDataOnly=false;
function irApply(){
  document.querySelectorAll('#ir-grid .ir-card').forEach(c=>{
    const okS = irCur==='ALL' || c.dataset.sport===irCur.toLowerCase();
    const okH = !irHighOnly || c.dataset.high==='1';
    const okD = !irDataOnly || c.dataset.has==='1';
    c.style.display = (okS && okH && okD) ? '' : 'none';
  });
}
function irSport(btn){ irCur=btn.dataset.filter; document.querySelectorAll('.ir-controls .pill[data-filter]').forEach(b=>b.classList.remove('active')); btn.classList.add('active'); irApply(); }
function irHigh(btn){ irHighOnly=!irHighOnly; btn.classList.toggle('active', irHighOnly); irApply(); }
function irData(btn){ irDataOnly=!irDataOnly; btn.classList.toggle('active', irDataOnly); irApply(); }
</script>'''
    doc = T._shell('Injury Report', '/injuries', body, extra_css=IR_CSS, extra_js=js)
    return doc.replace('<a class="nav-link inj-tab" href="/injuries">', '<a class="nav-link inj-tab active" href="/injuries">', 1)


def report_json() -> Dict[str, Any]:
    rep = build_report()
    return rep


IR_CSS = '''<style id="rcr-injury-report-css">
.ir-hero h1{display:flex;align-items:center;gap:10px;margin:0 0 6px;font-family:'Orbitron',system-ui,sans-serif;letter-spacing:.06em}
.ir-hero h1 .inj-cross{width:22px;height:22px;filter:drop-shadow(0 0 6px rgba(255,31,61,.8))}
.ir-hero p{margin:0 0 14px;color:#cbd5e1}
.ir-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:0 0 16px}
.ir-kpi{padding:12px 14px;border-radius:6px;background:rgba(8,14,22,.92);border:1px solid rgba(255,31,61,.45);
box-shadow:inset 0 0 12px rgba(255,31,61,.08),0 0 10px rgba(0,0,0,.35)}
.ir-kpi-l{font-size:.68rem;text-transform:uppercase;letter-spacing:.1em;color:#ffb3bd;font-family:'Orbitron',system-ui,sans-serif}
.ir-kpi-v{font-size:1.35rem;font-weight:800;color:#fff;font-family:'JetBrains Mono',ui-monospace,monospace;margin-top:4px}
.ir-controls{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 14px}
.ir-controls .pill{cursor:pointer;padding:6px 12px;border-radius:999px;border:1px solid rgba(240,184,73,.5);background:rgba(8,14,22,.9);color:#f3e2b8;font-weight:700;font-size:.78rem}
.ir-controls .pill.active{background:linear-gradient(180deg,#ffe08a,#d4892a);color:#0a0c10;border-color:#ffe08a}
.ir-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:14px;margin:0 0 20px}
.ir-card{padding:14px 16px;border-radius:8px;background:rgba(8,14,22,.94);border:1px solid rgba(148,163,184,.28);box-shadow:0 0 14px rgba(0,0,0,.35)}
.ir-card.high{border-color:rgba(255,31,61,.7);box-shadow:0 0 14px rgba(255,31,61,.28),0 0 14px rgba(0,0,0,.35)}
.ir-head{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap}
.ir-match{font-family:'Rajdhani',system-ui,sans-serif;font-size:1.15rem;font-weight:700;color:#fff}
.ir-match span{color:#ff4d63;margin:0 4px}
.ir-badges{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.ir-sport{font-size:.64rem;font-weight:800;letter-spacing:.1em;padding:2px 7px;border-radius:4px;border:1px solid rgba(240,184,73,.6);color:#ffe08a}
.ir-hi{display:inline-flex;align-items:center;gap:4px;font-size:.64rem;font-weight:800;letter-spacing:.08em;padding:2px 7px;border-radius:4px;
border:1px solid #ff1f3d;color:#ffd6dc;background:rgba(255,31,61,.18);box-shadow:0 0 8px rgba(255,31,61,.45)}
.ir-count{font-size:.68rem;color:#cbd5e1;font-family:'JetBrains Mono',ui-monospace,monospace}
.ir-meta{font-size:.78rem;color:#94a3b8;margin:4px 0 10px}
.ir-cols{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.ir-col{padding:8px 10px;border-radius:6px;background:rgba(255,255,255,.025);border:1px solid rgba(148,163,184,.15)}
.ir-team{font-size:.76rem;font-weight:800;color:#ffe08a;text-transform:uppercase;letter-spacing:.05em;margin-bottom:6px}
.ir-players{list-style:none;margin:0;padding:0}
.ir-players li{display:flex;flex-wrap:wrap;align-items:center;gap:5px;padding:3px 0;border-bottom:1px dashed rgba(148,163,184,.12);font-size:.8rem}
.ir-pos{font-size:.62rem;font-weight:800;color:#94a3b8;min-width:20px}
.ir-name{color:#f1f5f9;font-weight:600}
.ir-pill{font-size:.6rem;font-weight:800;padding:1px 6px;border-radius:999px;letter-spacing:.05em}
.ir-pill.out{background:rgba(255,31,61,.2);color:#ff8a9a;border:1px solid #ff1f3d}
.ir-pill.doubt{background:rgba(255,122,24,.2);color:#ffb27a;border:1px solid #ff7a18}
.ir-pill.dtd{background:rgba(255,184,0,.16);color:#ffe08a;border:1px solid rgba(255,184,0,.75)}
.ir-pill.other{background:rgba(148,163,184,.15);color:#cbd5e1;border:1px solid rgba(148,163,184,.5)}
.ir-reason{font-size:.68rem;color:#94a3b8;font-style:italic}
.ir-none,.ir-na{font-size:.74rem;color:#94a3b8}
.ir-nofeed{margin-top:8px;font-size:.76rem;color:#94a3b8}
.ir-src{margin-top:6px;font-size:.68rem;color:#94a3b8;font-style:italic}
.ir-strip{display:flex;flex-wrap:wrap;gap:6px 14px;margin-top:10px;padding-top:8px;border-top:1px solid rgba(240,184,73,.25);font-size:.76rem;color:#e2e8f0}
.ir-strip b{color:#ffe08a}
.ir-splits{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center}
.ir-split b{font-size:.64rem;text-transform:uppercase;letter-spacing:.06em;color:#f3e2b8}
.badge.sharp-signal{display:inline-block;padding:2px 7px;border-radius:4px;font-weight:700;font-size:.66rem;background:rgba(255,184,0,.18);color:#ffe08a;border:1px solid rgba(255,184,0,.7)}
.badge.inj-adj{display:inline-block;padding:2px 7px;border-radius:4px;font-weight:700;font-size:.66rem;background:rgba(255,31,61,.16);color:#ffb3c1;border:1px solid rgba(255,31,61,.65)}
.ir-coverage p{margin:4px 0;color:#cbd5e1;font-size:.86rem}
.ir-fine{font-size:.74rem !important;color:#94a3b8 !important}
@media (max-width:640px){.ir-grid{grid-template-columns:1fr}.ir-cols{grid-template-columns:1fr}.ir-kpi-v{font-size:1.1rem}}
</style>'''
