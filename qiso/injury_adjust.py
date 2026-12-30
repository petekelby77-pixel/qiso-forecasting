"""NB-38: conservative, transparent injury adjustment for QISO spread / win-probability projections.

Source: the ESPN league injury feeds already pulled by live_update.py into data/live/injuries/<sport>.csv
(nba, nfl, nhl, cfb). ESPN publishes no league injury feed for CBB / soccer, and the CFB feed is only
used when it is current, so those games are marked UNAVAILABLE rather than guessed.

Method (documented, deterministic, capped):
  * Only confirmed unavailable players count: status Out / Injured Reserve / Suspension (Doubtful too for
    NFL/CFB). Day-To-Day / Questionable are listed but not counted.
  * Each unavailable player gets a small position weight (points of spread). Players are ranked by weight
    and later ones are discounted (diminishing returns), each team's burden is capped, and the net
    home-minus-away shift is capped per sport.
  * inj_spread_delta is added to the raw home spread (home-spread convention: positive = home underdog),
    so home outs push the home spread up and away outs push it down.
  * The win-probability shift uses the normal margin model with the sport's margin SD, scaled by 0.5
    (conservative) and capped.
  * Raw values are preserved in raw_model_home_spread / raw_p_home / raw_p_home_v2.

Status values: ADJUSTED, NO_INJURIES, UNAVAILABLE.

Research & tracking only - not betting advice.
"""
from __future__ import annotations

import html
import re
import os
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
INJ_DIR = ROOT / 'data' / 'live' / 'injuries'
PICKS_DIR = ROOT / 'reports' / 'daily' / 'picks'
REPORTS_DIR = ROOT / 'reports' / 'daily'

OUT_STATUSES = {'out', 'injured reserve', 'suspension', 'suspended', 'physically unable to perform'}
DOUBTFUL_COUNTS = {'nfl', 'cfb'}

WEIGHTS: Dict[str, Dict[str, float]] = {
    'nba': {'G': 0.9, 'F': 0.9, 'C': 0.8, '*': 0.8},
    'nfl': {'QB': 3.0, 'OT': 0.5, 'T': 0.5, 'WR': 0.4, 'CB': 0.4, 'EDGE': 0.4, 'DE': 0.35, 'OLB': 0.3,
            '*': 0.25},
    'cfb': {'QB': 3.0, 'OT': 0.5, 'WR': 0.4, 'CB': 0.4, '*': 0.25},
    'nhl': {'G': 0.6, 'D': 0.15, 'C': 0.15, 'LW': 0.15, 'RW': 0.15, '*': 0.15},
}
TEAM_CAP = {'nba': 6.0, 'nfl': 5.0, 'cfb': 5.0, 'nhl': 1.2}
NET_CAP = {'nba': 7.0, 'nfl': 6.0, 'cfb': 6.0, 'nhl': 1.5}
MARGIN_SD = {'nba': 12.0, 'nfl': 13.5, 'cfb': 16.0, 'nhl': 2.3, 'cbb': 11.0}
PROB_SCALE = 0.5
PROB_SHIFT_CAP = 0.15
DIMINISH = 0.8
FEED_SPORTS = {'nba', 'nfl', 'nhl', 'cfb'}
STALE_DAYS = 21

NEW_COLS = ['inj_status', 'inj_spread_delta', 'inj_prob_delta', 'inj_home_out', 'inj_away_out',
            'inj_home_burden', 'inj_away_burden', 'inj_note']
RAW_PAIRS = [('raw_model_home_spread', 'model_home_spread'), ('raw_p_home', 'p_home'),
             ('raw_p_home_v2', 'p_home_v2'), ('raw_pick', 'pick'), ('raw_pick_prob', 'pick_prob'),
             ('raw_v2_pick', 'v2_pick'), ('raw_v2_pick_prob', 'v2_pick_prob'), ('raw_ats_lean', 'ats_lean'),
             ('raw_ats_v2', 'ats_v2'), ('raw_edge_spread_info', 'edge_spread_info'),
             ('raw_injury_flags', 'injury_flags'), ('raw_model_total', 'model_total'), ('raw_injury_total_adj', 'injury_total_adj'), ('raw_injury_adj_reasons', 'injury_adj_reasons')]


def _num(v: Any) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _is_out(sport: str, status: Any) -> bool:
    s = str(status or '').strip().lower()
    if s in OUT_STATUSES or s.startswith('out'):
        return True
    return sport in DOUBTFUL_COUNTS and s.startswith('doubtful')


def _older_than(p: Path, minutes: float) -> bool:
    import time
    try:
        return (time.time() - p.stat().st_mtime) / 60.0 > minutes
    except OSError:
        return True


def fetch_espn_injuries(sport: str, inj_dir: Path = INJ_DIR, timeout: int = 10) -> bool:
    """Fetch ESPN's public league injury feed and write data/live/injuries/<sport>.csv (same columns as live_update)."""
    import json as _json
    from urllib.request import Request, urlopen
    leagues = {'nba': 'basketball/nba', 'nfl': 'football/nfl', 'nhl': 'hockey/nhl', 'cfb': 'football/college-football'}
    if sport not in leagues or os.environ.get('QISO_OFFLINE', '').lower() in ('1', 'true', 'on'):
        return False
    out = {'out', 'injured reserve', 'doubtful', 'suspension', 'suspended', 'day-to-day out',
           'physically unable to perform'}
    keypos = {'nfl': {'QB'}, 'cfb': {'QB'}, 'nhl': {'G'}, 'nba': set()}
    try:
        req = Request(f'https://site.api.espn.com/apis/site/v2/sports/{leagues[sport]}/injuries',
                      headers={'User-Agent': 'QISO research/11'})
        with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - public feed
            payload = _json.load(resp)
        rows = []
        for team in payload.get('injuries', []):
            for i in team.get('injuries', []):
                a = i.get('athlete') or {}
                pos = ((a.get('position') or {}).get('abbreviation') or '').upper()
                status = (i.get('status') or (i.get('type') or {}).get('description') or '').strip()
                low = status.lower()
                rows.append({'sport': sport, 'team_id': str(team.get('id')), 'team': team.get('displayName'),
                             'player': a.get('displayName'), 'position': pos, 'status': status,
                             'out': low in out or low.startswith('out'), 'questionable': low.startswith('questionable'),
                             'key_position': pos in keypos.get(sport, set()),
                             'updated': i.get('date'), 'note': i.get('shortComment')})
        inj_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows, columns=['sport', 'team_id', 'team', 'player', 'position', 'status', 'out',
                                    'questionable', 'key_position', 'updated', 'note']).to_csv(
            inj_dir / f'{sport}.csv', index=False)
        return True
    except Exception:
        return False


def load_injury_feed(sport: str, inj_dir: Path = INJ_DIR,
                     now: Optional[datetime] = None) -> Tuple[Optional[pd.DataFrame], str]:
    sport = sport.lower()
    if sport not in FEED_SPORTS:
        return None, 'ESPN publishes no league injury feed for this league'
    p = Path(inj_dir) / f'{sport}.csv'
    if not p.exists() or _older_than(p, 45):
        # data/live is gitignored, so a fresh Render deploy has no injury CSVs until live_update runs.
        # Pull the same public ESPN feed directly (short timeout) and cache it.
        fetch_espn_injuries(sport, Path(inj_dir))
    if not p.exists():
        fb = cfb_fallback_feed(inj_dir, now) if sport == 'cfb' else None
        return fb if fb is not None else (None, 'ESPN injury file missing')
    try:
        df = pd.read_csv(p, dtype={'team_id': str})
    except Exception as exc:
        fb = cfb_fallback_feed(inj_dir, now) if sport == 'cfb' else None
        return fb if fb is not None else (None, f'ESPN injury file unreadable: {type(exc).__name__}')
    if df.empty:
        fb = cfb_fallback_feed(inj_dir, now) if sport == 'cfb' else None
        return fb if fb is not None else (None, 'ESPN injury feed empty')
    upd = pd.to_datetime(df.get('updated'), utc=True, errors='coerce')
    newest = upd.max()
    now = now or datetime.now(timezone.utc)
    if pd.isna(newest) or (pd.Timestamp(now) - newest).days > STALE_DAYS:
        if sport == 'cfb':
            fb = cfb_fallback_feed(inj_dir, now)
            if fb is not None:
                return fb
        return None, f'ESPN {sport.upper()} injury feed stale'
    return df, 'ok'


KOOGA_NOTE = 'ok (KOOGA bowl opt-out tracker)'


def is_cfb_fallback(feed: Optional[pd.DataFrame]) -> bool:
    """True when a CFB feed frame came from the KOOGA tracker (matched by team name, not ESPN id)."""
    if feed is None or 'source' not in getattr(feed, 'columns', []):
        return False
    try:
        return bool(feed['source'].astype(str).str.contains('KOOGA', case=False).any())
    except Exception:
        return False


def cfb_fallback_feed(inj_dir: Path = INJ_DIR,
                      now: Optional[datetime] = None) -> Optional[Tuple[pd.DataFrame, str]]:
    """NB-49: fresh KOOGA CFB availability when ESPN's CFB injury feed is stale/empty/missing."""
    try:
        from qiso import cfb_availability as CFB
        df, note, _ = CFB.load_cfb_fallback(Path(inj_dir), allow_fetch=True, now=now)
    except Exception:
        return None
    if df is None or df.empty:
        return None
    return df, KOOGA_NOTE


def _norm_team(v: Any) -> str:
    import unicodedata, re
    s = unicodedata.normalize('NFKD', str(v or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]', '', s)


def team_outs(feed: pd.DataFrame, sport: str, team_id: Any, team_name: Any = None) -> List[Dict[str, Any]]:
    if team_name is not None and is_cfb_fallback(feed):
        from qiso import cfb_availability as CFB
        label = CFB.match_team(feed, team_name)
        rows = feed[feed['team'].astype(str) == label] if label is not None else feed.iloc[0:0]
    elif team_id is None and team_name is not None and 'team' in feed.columns:
        rows = feed[feed['team'].map(_norm_team) == _norm_team(team_name)]
    else:
        rows = feed[feed['team_id'].astype(str) == str(team_id)]
    outs = []
    for r in rows.to_dict('records'):
        if _is_out(sport, r.get('status')):
            outs.append({'player': str(r.get('player') or ''), 'position': str(r.get('position') or '').upper(),
                         'status': str(r.get('status') or '')})
    return outs


def team_burden(sport: str, outs: List[Dict[str, Any]]) -> float:
    w = WEIGHTS.get(sport, {})
    vals = sorted((w.get(o['position'], w.get('*', 0.25)) for o in outs), reverse=True)
    total = sum(v * (DIMINISH ** i) for i, v in enumerate(vals))
    return round(min(total, TEAM_CAP.get(sport, 5.0)), 3)


def spread_delta(sport: str, home_outs: List[Dict[str, Any]], away_outs: List[Dict[str, Any]]) -> Tuple[float, float, float]:
    hb, ab = team_burden(sport, home_outs), team_burden(sport, away_outs)
    cap = NET_CAP.get(sport, 6.0)
    return round(max(-cap, min(cap, hb - ab)), 2), hb, ab


def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def prob_shift(sport: str, raw_spread: Optional[float], delta: float) -> float:
    if raw_spread is None or abs(delta) < 1e-9:
        return 0.0
    sd = MARGIN_SD.get(sport, 12.0)
    shift = PROB_SCALE * (_phi(-(raw_spread + delta) / sd) - _phi(-raw_spread / sd))
    return round(max(-PROB_SHIFT_CAP, min(PROB_SHIFT_CAP, shift)), 4)


def _names(outs: List[Dict[str, Any]]) -> str:
    return '; '.join(f"{o['player']} ({o['position']})" if o['position'] else o['player'] for o in outs)


def event_team_ids(day: str, reports_dir: Path = REPORTS_DIR) -> Dict[Tuple[str, str], Tuple[str, str]]:
    out: Dict[Tuple[str, str], Tuple[str, str]] = {}
    for f in sorted(Path(reports_dir).glob(f'{day}_*.json')):
        try:
            rep = json.loads(f.read_text())
        except Exception:
            continue
        for fc in rep.get('forecasts', []):
            out[(str(fc.get('sport')), str(fc.get('event_id')))] = (str(fc.get('home_team')), str(fc.get('away_team')))
    return out


def _restore_raw(df: pd.DataFrame) -> pd.DataFrame:
    for raw, col in RAW_PAIRS:
        if col not in df.columns:
            continue
        if raw in df.columns:
            df[col] = df[raw]
        else:
            df[raw] = df[col]
    return df


def adjust_frame(df: pd.DataFrame, day: str, ids: Optional[Dict[Tuple[str, str], Tuple[str, str]]] = None,
                 feeds: Optional[Dict[str, Tuple[Optional[pd.DataFrame], str]]] = None,
                 is_v2: bool = False) -> pd.DataFrame:
    df = _restore_raw(df.copy())
    ids = event_team_ids(day) if ids is None else ids
    feeds = {} if feeds is None else feeds
    results = []
    for idx, r in df.iterrows():
        sport = str(r.get('sport', '')).lower()
        if sport not in feeds:
            feeds[sport] = load_injury_feed(sport)
        feed, note = feeds[sport]
        res: Dict[str, Any] = {'inj_status': 'UNAVAILABLE', 'inj_spread_delta': 0.0, 'inj_prob_delta': 0.0,
                               'inj_home_out': '', 'inj_away_out': '', 'inj_home_burden': None,
                               'inj_away_burden': None, 'inj_note': note}
        tids = ids.get((sport, str(r.get('event_id'))))
        by_name = False
        kooga = feed is not None and sport == 'cfb' and is_cfb_fallback(feed)
        if kooga:
            # KOOGA rows carry team names (no ESPN ids): always match by normalized name prefix.
            from qiso import cfb_availability as CFB
            tids = None
            by_name = CFB.team_listed(feed, r.get('home')) or CFB.team_listed(feed, r.get('away'))
            if not by_name:
                res['inj_note'] = 'teams not listed on KOOGA bowl opt-out tracker'
                results.append(res)
                continue
        if feed is not None and tids is None and 'team' in feed.columns:
            # Daily report JSON not deployed: match ESPN injury rows by team display name instead.
            names = {_norm_team(x) for x in feed['team'].dropna()}
            if _norm_team(r.get('home')) in names or _norm_team(r.get('away')) in names:
                by_name = True
        if feed is not None and tids is None and not by_name:
            res['inj_note'] = 'teams not found in ESPN injury feed / daily report'
        elif feed is not None:
            if by_name:
                h_outs, a_outs = team_outs(feed, sport, None, r.get('home')), team_outs(feed, sport, None, r.get('away'))
            else:
                h_outs, a_outs = team_outs(feed, sport, tids[0]), team_outs(feed, sport, tids[1])
            d, hb, ab = spread_delta(sport, h_outs, a_outs)
            raw_sp = _num(r.get('model_home_spread'))
            pshift = prob_shift(sport, raw_sp, d)
            res.update(inj_status='ADJUSTED' if (h_outs or a_outs) else 'NO_INJURIES',
                       inj_spread_delta=d, inj_prob_delta=pshift, inj_home_out=_names(h_outs),
                       inj_away_out=_names(a_outs), inj_home_burden=hb, inj_away_burden=ab,
                       inj_note=(f'KOOGA bowl opt-out tracker: {len(a_outs)} away / {len(h_outs)} home confirmed out'
                                 if kooga else
                                 f'ESPN injuries: {len(a_outs)} away / {len(h_outs)} home confirmed out'))
            if h_outs or a_outs:
                flags = [f"{r.get('away')}: {o['player']} ({o['position']}) {o['status']}" for o in a_outs]
                flags += [f"{r.get('home')}: {o['player']} ({o['position']}) {o['status']}" for o in h_outs]
                if 'injury_flags' in df.columns:
                    df.at[idx, 'injury_flags'] = ' | '.join(flags)
                mkt = _num(r.get('market_home_spread'))
                if d != 0 and raw_sp is not None:
                    new_sp = round(raw_sp + d, 2)
                    df.at[idx, 'model_home_spread'] = new_sp
                    if mkt is not None:
                        lean = (f"{r.get('home')} {mkt:+g}" if new_sp < mkt else f"{r.get('away')} {-mkt:+g}")
                        if 'ats_lean' in df.columns:
                            prev = str(r.get('ats_lean') or '')
                            df.at[idx, 'ats_lean'] = prev if prev.startswith('PASS') else lean
                        if is_v2 and 'ats_v2' in df.columns and not str(r.get('ats_v2') or '').startswith('PASS'):
                            df.at[idx, 'ats_v2'] = lean
                        if 'edge_spread_info' in df.columns:
                            df.at[idx, 'edge_spread_info'] = round(new_sp - mkt, 2)
                # Phase 1 Item 4: QB / key-player-out downward total adjustment
                if not is_v2 and 'model_total' in df.columns:
                    tot_delta = 0.0
                    tot_reasons = []
                    if sport in ('cfb', 'nfl'):
                        qb_pen = -3.0 if sport == 'cfb' else -1.5
                        for side_name, outs_list in ((r.get('away'), a_outs), (r.get('home'), h_outs)):
                            qbs = [o['player'] for o in outs_list if o.get('position') == 'QB' and o.get('player')]
                            if qbs:
                                tot_delta += qb_pen
                                tot_reasons.append(f"QB out: {qbs[0]} ({side_name}) {qb_pen:+.1f}")
                    elif sport == 'nba':
                        kpo = str(r.get('key_player_out') or '').strip().lower() == 'true'
                        if kpo:
                            for side_name, outs_list in ((r.get('away'), a_outs), (r.get('home'), h_outs)):
                                if outs_list:
                                    tot_delta += -1.0
                                    tot_reasons.append(f"Key player out: {outs_list[0]['player']} ({side_name}) -1.0")
                    raw_mt = _num(r.get('raw_model_total'))
                    if raw_mt is None:
                        raw_mt = _num(r.get('model_total'))
                    raw_ita = _num(r.get('raw_injury_total_adj')) or 0.0
                    raw_iar = str(r.get('raw_injury_adj_reasons') or '')
                    if raw_iar == 'nan':
                        raw_iar = ''
                    if tot_delta != 0.0 and raw_mt is not None:
                        new_mt = round(raw_mt + tot_delta, 2)
                        df.at[idx, 'model_total'] = new_mt
                        if 'injury_total_adj' in df.columns:
                            df.at[idx, 'injury_total_adj'] = round(raw_ita + tot_delta, 2)
                        mkt_tot = _num(r.get('market_total'))
                        if mkt_tot is not None and 'total_diff' in df.columns:
                            df.at[idx, 'total_diff'] = round(new_mt - mkt_tot, 2)
                        if 'injury_adj_reasons' in df.columns:
                            joined = '; '.join([x for x in ([raw_iar] + tot_reasons) if x])
                            df.at[idx, 'injury_adj_reasons'] = joined
                if pshift != 0:
                    p = _num(r.get('p_home'))
                    if p is not None:
                        pn = round(min(0.999, max(0.001, p + pshift)), 4)
                        df.at[idx, 'p_home'] = pn
                        if 'p_away' in df.columns and sport != 'soccer':
                            df.at[idx, 'p_away'] = round(1 - pn, 4)
                        if 'pick' in df.columns:
                            df.at[idx, 'pick'] = r.get('home') if pn >= 0.5 else r.get('away')
                            df.at[idx, 'pick_prob'] = round(max(pn, 1 - pn), 4)
                    if 'p_home_v2' in df.columns:
                        p2 = _num(r.get('p_home_v2'))
                        if p2 is not None:
                            pn2 = round(min(0.999, max(0.001, p2 + pshift)), 4)
                            df.at[idx, 'p_home_v2'] = pn2
                            if 'v2_pick' in df.columns:
                                df.at[idx, 'v2_pick'] = r.get('home') if pn2 >= 0.5 else r.get('away')
                                df.at[idx, 'v2_pick_prob'] = round(max(pn2, 1 - pn2), 4)
        results.append(res)
    for c in NEW_COLS:
        df[c] = [x[c] for x in results]
    if not is_v2:
        from qiso.adjusted_edges import apply_frame as recompute_edges
        df = recompute_edges(df)
    return df


def adjust_day(day: str, picks_dir: Path = PICKS_DIR) -> Dict[str, Any]:
    picks_dir = Path(picks_dir)
    summary: Dict[str, Any] = {'day': day, 'files': {}}
    ids = event_team_ids(day)
    feeds: Dict[str, Tuple[Optional[pd.DataFrame], str]] = {}
    for name, v2 in ((f'picks-{day}.csv', False), (f'picks-v2-{day}.csv', True)):
        p = picks_dir / name
        if not p.exists():
            continue
        df = pd.read_csv(p, dtype={'event_id': str})
        out = adjust_frame(df, day, ids=ids, feeds=feeds, is_v2=v2)
        out.to_csv(p, index=False)
        if not v2:
            from qiso.adjusted_edges import annotate_file as recompute_edges_file
            recompute_edges_file(p)
        from qiso.market_disagree import annotate_file, annotate_v2
        if v2:
            annotate_v2(picks_dir / f'picks-{day}.csv', p)
        else:
            annotate_file(p)
            from qiso.phase1_rules import annotate_file as annotate_phase1_file
            annotate_phase1_file(p)
        summary['files'][name] = out['inj_status'].value_counts().to_dict()
    return summary


def _short(names: Any, n: int = 7) -> str:
    parts = [x.strip().split(' (')[0] for x in str(names or '').split(';') if x.strip()]
    if len(parts) > n:
        return ', '.join(parts[:n]) + f' +{len(parts) - n}'
    return ', '.join(parts)


def _present(v: Any) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v)) and str(v).strip() not in ('', 'nan')


def injury_badge_html(r: Dict[str, Any]) -> str:
    st = str(r.get('inj_status') or '')
    e = html.escape
    if st == 'ADJUSTED':
        d = _num(r.get('inj_spread_delta')) or 0.0
        raw, adj = _num(r.get('raw_model_home_spread')), _num(r.get('model_home_spread'))
        home = str(r.get('home') or 'Home')
        det = ''
        if raw is not None and adj is not None:
            det = f' <span class="inj-detail">raw {e(home)} {raw:+.2f} &rarr; adj {adj:+.2f}</span>'
        pk = 'p_home_v2' if _num(r.get('p_home_v2')) is not None else 'p_home'
        rp, ap = _num(r.get('raw_' + pk)), _num(r.get(pk))
        if rp is not None and ap is not None:
            det += f' <span class="inj-detail">P(home) {rp * 100:.1f}% &rarr; {ap * 100:.1f}%</span>'
        outs = []
        if _present(r.get('inj_away_out')):
            outs.append(f"{e(str(r.get('away')))} out: {e(_short(r.get('inj_away_out')))}")
        if _present(r.get('inj_home_out')):
            outs.append(f"{e(home)} out: {e(_short(r.get('inj_home_out')))}")
        return (f'<span class="badge inj-adj">Injury-Adjusted &middot; Adj: {d:+.1f} pts</span>{det}'
                + (f'<div class="inj-detail">{" | ".join(outs)}</div>' if outs else ''))
    if st == 'NO_INJURIES':
        return '<span class="inj-detail">Injuries checked (ESPN): none out</span>'
    if st == 'UNAVAILABLE':
        return '<span class="inj-detail">Injury adjustment: unavailable</span>'
    return ''


# ------------------------------------------------------------------ NB-49: /daily staleness flag
STALE_BADGE_HTML = ('<span class="badge inj-stale" title="This league\'s injury feed is stale or missing, so the '
                   'QISO projection and edge do not account for injury news.">&#9888; injury data stale</span>')
_STALE_CSS = ('<style id="nb49-inj-stale-css">.badge.inj-stale{display:inline-block;padding:2px 7px;border-radius:4px;'
              'font-weight:800;font-size:.66rem;background:rgba(255,184,0,.2);color:#ffe08a;'
              'border:1px solid rgba(255,184,0,.85);margin-left:4px}</style>')
_UNAVAILABLE_TXT = 'Injury adjustment: unavailable'


def _kooga_cell_html(feed: pd.DataFrame, sport: str, away: str, home: str) -> str:
    from qiso import cfb_availability as CFB
    e = html.escape
    a_outs, h_outs = team_outs(feed, sport, None, away), team_outs(feed, sport, None, home)
    d = ''
    try:
        fd = CFB.feed_date(feed)
        d = fd.isoformat() if fd else ''
    except Exception:
        d = ''
    parts = [f'<span class="badge inj-adj">CFB availability &middot; {e(CFB.SOURCE_LABEL)}'
             + (f' ({e(d)})' if d else '') + '</span>']
    outs = []
    if a_outs:
        outs.append(f"{e(away)} out: {e(_short('; '.join(o['player'] + (' (' + o['position'] + ')' if o['position'] else '') for o in a_outs)))}")
    if h_outs:
        outs.append(f"{e(home)} out: {e(_short('; '.join(o['player'] + (' (' + o['position'] + ')' if o['position'] else '') for o in h_outs)))}")
    if outs:
        parts.append(f'<div class="inj-detail">{" | ".join(outs)}</div>')
    else:
        parts.append('<span class="inj-detail">no confirmed outs listed</span>')
    return ''.join(parts)


def inject_daily_injury_flags(doc: str, picks_dir: Path = PICKS_DIR, inj_dir: Path = INJ_DIR,\n                              now: Optional[datetime] = None) -> str:
    """NB-49: flag rows on /daily whose injury feed is UNAVAILABLE / stale.

    /daily serves the stored live_board.html, so this runs at request time. Rows whose injury cell says
    'Injury adjustment: unavailable' get a visible 'injury data stale' badge. CFB rows are first checked
    against the fresh KOOGA bowl opt-out tracker; when it lists either team, the cell shows that
    availability instead of the stale flag. Idempotent; returns the input unchanged on any error.
    """
    try:
        if not doc or 'inj-cell' not in doc or 'nb49-inj' in doc:
            return doc
        kooga = None
        try:
            feed, note = load_injury_feed('cfb', Path(inj_dir), now=now)
            if is_cfb_fallback(feed):
                kooga = feed
        except Exception:
            kooga = None
        from qiso import cfb_availability as CFB

        def fix_row(m):
            row = m.group(0)
            if _UNAVAILABLE_TXT not in row:
                return row
            lg = re.search(r'data-league="([^"]+)"', row)
            league = (lg.group(1) if lg else '').strip().lower()
            if kooga is not None and league == 'cfb':
                mm = re.search(r'<td>(?:(?!</td>).)*</td>\s*<td>(.*?) @ (.*?)</td>', row, re.S)
                if mm:
                    away, home = html.unescape(mm.group(1)).strip(), html.unescape(mm.group(2)).strip()
                    if CFB.team_listed(kooga, away) or CFB.team_listed(kooga, home):
                        return row.replace(f'<span class="inj-detail">{_UNAVAILABLE_TXT}</span>',
                                           _kooga_cell_html(kooga, 'cfb', away, home), 1)
            return row.replace(f'<span class="inj-detail">{_UNAVAILABLE_TXT}</span>',
                               f'<span class="inj-detail">{_UNAVAILABLE_TXT}</span> ' + STALE_BADGE_HTML, 1)

        out = re.sub(r'<tr data-league=.*?</tr>', fix_row, doc, flags=re.S)
        if out != doc:
            if '</head>' in out:
                out = out.replace('</head>', _STALE_CSS + '</head>', 1)
            else:
                out = _STALE_CSS + out
            out = out.replace('<div class="inj-cell">', '<div class="inj-cell" data-nb49="inj">', 1)
        return out
    except Exception:
        return doc
