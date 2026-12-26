"""NB-44: Multi-day opening-line snapshots for the "did QISO predict the line move or follow it?" test.

Each daily run looks ahead on the same ESPN scoreboard/odds feeds QISO already uses
(NFL & CFB: today through 7 days ahead, i.e. 8 Pacific dates; NBA, NHL, CBB, soccer: 3 dates)
and records, per (sport, event_id), the FIRST market line QISO ever saw for that game
together with QISO's own model spread / win probability at that same moment.

The opener fields (first_seen_utc, opener_*) are written once and never overwritten.
Later runs only refresh latest_* and append to a bounded snapshots history.

Spread convention (same as QISO picks CSVs): home-team spread; negative = home favored.
market_move_pts = latest_market_spread - opener_market_spread (home-spread points).

Research & tracking only — not betting advice. Never fabricates lines: a game without a
posted market spread/total/moneyline is simply not recorded yet.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_PATH = ROOT / 'data' / 'opening_line_snapshots.json'
HISTORY_DIR = ROOT / 'data' / 'espn_cache'
PT = ZoneInfo('America/Los_Angeles')

# Number of Pacific dates scanned, starting today.
LOOKAHEAD_DAYS: Dict[str, int] = {'nfl': 8, 'cfb': 8, 'nba': 3, 'nhl': 3, 'cbb': 3, 'soccer': 3}
BOOK_PRIORITY = ['espn:draftkings', 'espn:espnbet', 'espn:caesars', 'espn:fanduel']
MAX_SNAPSHOTS = 40
MOVE_THRESHOLD = 0.5
PENDING = 'Pending / No move yet'

OPENER_FIELDS = (
    'first_seen_utc', 'opener_market_spread', 'opener_market_total', 'opener_ml_home', 'opener_ml_away',
    'opener_market_novig_home', 'opener_qiso_spread', 'opener_qiso_p_home', 'opener_qiso_status',
    'opener_provider',
)


def _num(v: Any) -> Optional[float]:
    if v is None or v == '':
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def _implied(odds: Optional[float]) -> Optional[float]:
    if odds is None:
        return None
    odds = float(odds)
    return 100 / (odds + 100) if odds > 0 else -odds / (-odds + 100)


def novig_home(ml_home: Optional[float], ml_away: Optional[float]) -> Optional[float]:
    ih, ia = _implied(ml_home), _implied(ml_away)
    if ih is None or ia is None:
        return None
    return round(ih / (ih + ia), 4)


def load_snapshots(path: Path = SNAPSHOT_PATH) -> Dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if isinstance(data, dict) and isinstance(data.get('games'), dict):
            return data
    except Exception:
        pass
    return {'schema': 'qiso-opening-line-snapshots-v1', 'games': {}}


def save_snapshots(data: Dict[str, Any], path: Path = SNAPSHOT_PATH) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, indent=1, sort_keys=False) + '\n', encoding='utf-8')
    os.replace(tmp, path)


def key_for(sport: str, event_id: Any) -> str:
    return f'{sport}:{event_id}'


# ---------------------------------------------------------------- collection

def collect_market(today: date, fetch: Optional[Callable] = None,
                   lookahead: Dict[str, int] = LOOKAHEAD_DAYS) -> Dict[str, Dict[str, Any]]:
    """Upcoming pregame games with their current ESPN sportsbook lines, keyed sport:event_id."""
    from qiso import live_feeds as lf
    from qiso.feeds import get_json
    fetch = fetch or get_json
    out: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    for sport, ndays in lookahead.items():
        for offset in range(ndays):
            day = today + timedelta(days=offset)
            url = lf.scoreboard_url(sport, day)
            try:
                payload = fetch(url)
            except Exception as exc:  # keep going; report at the end
                errors.append(f'{sport} {day}: {type(exc).__name__}: {exc}')
                continue
            obs = datetime.now(timezone.utc).isoformat(timespec='seconds')
            status = {r['event_id']: r for r in lf.status_rows(payload, sport)}
            rows = lf.odds_rows(payload, sport, obs)
            by_event: Dict[str, List[Dict[str, Any]]] = {}
            for r in rows:
                by_event.setdefault(str(r['event_id']), []).append(r)
            for eid, st in status.items():
                if st.get('state') != 'pre':
                    continue
                k = key_for(sport, eid)
                if k in out:
                    continue
                g: Dict[str, Any] = {
                    'sport': sport, 'event_id': str(eid), 'start_utc': st.get('start_utc'),
                    'home_name': st.get('home_name'), 'away_name': st.get('away_name'),
                    'observed_utc': obs, 'provider': None,
                    'market_spread': None, 'market_total': None, 'ml_home': None, 'ml_away': None,
                }
                ev_rows = by_event.get(str(eid)) or []
                if ev_rows:
                    books = sorted({r['provider'] for r in ev_rows},
                                   key=lambda p: BOOK_PRIORITY.index(p) if p in BOOK_PRIORITY else len(BOOK_PRIORITY))
                    book = books[0]
                    g['provider'] = book
                    for r in ev_rows:
                        if r['provider'] != book:
                            continue
                        if r['market'] == 'spread' and r['selection'] == 'home':
                            g['market_spread'] = _num(r['line'])
                        elif r['market'] == 'spread' and r['selection'] == 'away' and g['market_spread'] is None:
                            v = _num(r['line'])
                            g['market_spread'] = None if v is None else -v
                        elif r['market'] == 'total':
                            g['market_total'] = _num(r['line'])
                        elif r['market'] == 'moneyline' and r['selection'] == 'home':
                            g['ml_home'] = r['american_odds']
                        elif r['market'] == 'moneyline' and r['selection'] == 'away':
                            g['ml_away'] = r['american_odds']
                out[k] = g
    out['__errors__'] = {'errors': errors}  # type: ignore[assignment]
    return out


def collect_model(today: date, sports: List[str], horizon: int,
                  history_dir: Path = HISTORY_DIR) -> Dict[str, Dict[str, Any]]:
    """QISO model spread (home convention) and p_home per sport:event_id, from daily_qiso.report."""
    import daily_qiso
    res = daily_qiso.report(history_dir, today, sports, horizon, True, [])
    out: Dict[str, Dict[str, Any]] = {}
    for f in res.get('forecasts') or []:
        if f.get('event_id') is None:
            continue
        out[key_for(f['sport'], f['event_id'])] = {
            'qiso_spread': _num(f.get('home_spread')),
            'qiso_p_home': _num(f.get('p_home')),
            'generated_at_utc': res.get('generated_at_utc'),
        }
    out['__status__'] = {s: v.get('status') for s, v in (res.get('sports') or {}).items()}  # type: ignore[assignment]
    return out


# ---------------------------------------------------------------- merge logic

def _has_market(g: Dict[str, Any]) -> bool:
    return any(g.get(f) is not None for f in ('market_spread', 'market_total', 'ml_home', 'ml_away'))


def _pt_date(iso: str) -> Optional[date]:
    try:
        return datetime.fromisoformat(iso.replace('Z', '+00:00')).astimezone(PT).date()
    except Exception:
        return None


def _snap(observed: str, g_market: Dict[str, Any], model: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        'observed_utc': observed,
        'market_spread': g_market.get('market_spread'),
        'market_total': g_market.get('market_total'),
        'qiso_spread': None if not model else model.get('qiso_spread'),
        'qiso_p_home': None if not model else model.get('qiso_p_home'),
    }


def compute_forensics(rec: Dict[str, Any]) -> None:
    op, la = rec.get('opener_market_spread'), rec.get('latest_market_spread')
    if op is None or la is None:
        rec['market_move_pts'] = None
    else:
        rec['market_move_pts'] = round(float(la) - float(op), 2)
    move = rec['market_move_pts']
    q = rec.get('opener_qiso_spread')
    if move is None or abs(move) < MOVE_THRESHOLD - 1e-9:
        rec['predicted_move'] = PENDING
        return
    if q is None or op is None:
        rec['predicted_move'] = 'Move occurred; QISO opener projection unavailable'
        return
    # Home-spread points: move < 0 => market moved toward home; move > 0 => toward away.
    qiso_edge = float(op) - float(q)  # > 0 => QISO liked home more than the opener market did
    if abs(qiso_edge) < 1e-9:
        rec['predicted_move'] = 'No — QISO opener matched the market'
        return
    toward_home = move < 0
    qiso_home = qiso_edge > 0
    side = rec.get('home_name') if toward_home else rec.get('away_name')
    if toward_home == qiso_home:
        rec['predicted_move'] = f'Yes — market moved toward {side}, QISO opener leaned that way'
    else:
        rec['predicted_move'] = f'No — market moved toward {side}, QISO opener leaned the other way'


def merge_observations(data: Dict[str, Any], market: Dict[str, Dict[str, Any]],
                       model: Dict[str, Dict[str, Any]], now_utc: str) -> Dict[str, int]:
    games = data.setdefault('games', {})
    stats = {'seen_with_market': 0, 'new_openers': 0, 'updated': 0, 'snapshots_added': 0, 'no_market_yet': 0}
    for k, g in market.items():
        if k.startswith('__'):
            continue
        if not _has_market(g):
            stats['no_market_yet'] += 1
            continue
        stats['seen_with_market'] += 1
        m = model.get(k)
        obs = g.get('observed_utc') or now_utc
        rec = games.get(k)
        if rec is None:
            rec = {
                'sport': g['sport'], 'event_id': g['event_id'],
                'away_name': g.get('away_name'), 'home_name': g.get('home_name'),
                'start_utc': g.get('start_utc'),
                'first_seen_utc': obs,
                'opener_provider': g.get('provider'),
                'opener_market_spread': g.get('market_spread'),
                'opener_market_total': g.get('market_total'),
                'opener_ml_home': g.get('ml_home'),
                'opener_ml_away': g.get('ml_away'),
                'opener_market_novig_home': novig_home(g.get('ml_home'), g.get('ml_away')),
                'opener_qiso_spread': None if not m else m.get('qiso_spread'),
                'opener_qiso_p_home': None if not m else m.get('qiso_p_home'),
                'opener_qiso_status': ('available' if m and m.get('qiso_spread') is not None
                                       else 'unavailable at first sighting'),
                'snapshots': [],
            }
            games[k] = rec
            stats['new_openers'] += 1
        else:
            stats['updated'] += 1
            # Keep schedule metadata fresh (postponements) but never touch opener fields.
            for f in ('away_name', 'home_name', 'start_utc'):
                if g.get(f):
                    rec[f] = g[f]
        rec['latest_seen_utc'] = obs
        rec['latest_provider'] = g.get('provider')
        rec['latest_market_spread'] = g.get('market_spread')
        rec['latest_market_total'] = g.get('market_total')
        rec['latest_ml_home'] = g.get('ml_home')
        rec['latest_ml_away'] = g.get('ml_away')
        rec['latest_qiso_spread'] = None if not m else m.get('qiso_spread')
        rec['latest_qiso_p_home'] = None if not m else m.get('qiso_p_home')

        snaps = rec.setdefault('snapshots', [])
        new = _snap(obs, g, m)
        add = not snaps
        if snaps:
            last = snaps[-1]
            changed = any(last.get(f) != new.get(f) for f in ('market_spread', 'market_total'))
            new_day = _pt_date(str(last.get('observed_utc'))) != _pt_date(obs)
            add = changed or new_day
        if add:
            snaps.append(new)
            stats['snapshots_added'] += 1
            if len(snaps) > MAX_SNAPSHOTS:
                # Keep the opener snapshot plus the most recent ones.
                rec['snapshots'] = [snaps[0]] + snaps[-(MAX_SNAPSHOTS - 1):]
        compute_forensics(rec)
    return stats


def run(path: Path = SNAPSHOT_PATH, today: Optional[date] = None, fetch: Optional[Callable] = None,
        model_fn: Optional[Callable] = None) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    today = today or now.astimezone(PT).date()
    market = collect_market(today, fetch=fetch)
    errors = market.pop('__errors__', {}).get('errors', [])
    horizon = max(LOOKAHEAD_DAYS.values())
    model_error = None
    try:
        model = (model_fn or collect_model)(today, list(LOOKAHEAD_DAYS), horizon)
    except Exception as exc:
        model, model_error = {}, f'{type(exc).__name__}: {exc}'
    model_status = model.pop('__status__', {}) if isinstance(model, dict) else {}
    data = load_snapshots(path)
    stats = merge_observations(data, market, model, now.isoformat(timespec='seconds'))
    data['updated_utc'] = now.isoformat(timespec='seconds')
    data['lookahead_days_by_sport'] = LOOKAHEAD_DAYS
    data['last_run'] = {
        'today_pt': str(today), 'upcoming_games_scanned': len(market), 'feed_errors': errors,
        'model_error': model_error, 'model_status': model_status, **stats,
    }
    save_snapshots(data, path)
    return data['last_run'] | {'tracked_games_total': len(data['games'])}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--path', type=Path, default=SNAPSHOT_PATH)
    p.add_argument('--today', type=date.fromisoformat)
    a = p.parse_args()
    print(json.dumps(run(a.path, a.today), indent=2))


if __name__ == '__main__':
    main()


# ---------------------------------------------------------------- rendering

def _pt(iso: Optional[str], fmt: str = '%b %d %I:%M %p PT') -> str:
    if not iso:
        return '—'
    try:
        dt = datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(PT).strftime(fmt).replace(' 0', ' ')
    except Exception:
        return str(iso)


def format_spread(home_spread: Optional[float], home: str, away: str) -> str:
    v = _num(home_spread)
    if v is None:
        return '—'
    if v < 0:
        return f'{home} {v:+.1f}'
    if v > 0:
        return f'{away} {-v:+.1f}'
    return 'PK'


def snapshot_rows(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows = list((data.get('games') or {}).values())
    rows.sort(key=lambda r: (str(r.get('start_utc') or ''), str(r.get('sport')), str(r.get('event_id'))))
    return rows


def render_snapshot_section(path: Optional[Path] = None) -> str:
    import html
    data = load_snapshots(path or SNAPSHOT_PATH)
    rows = snapshot_rows(data)
    e = html.escape
    trs = []
    counts: Dict[str, int] = {}
    verdicts = {'yes': 0, 'no': 0, 'pending': 0}
    for r in rows:
        counts[r.get('sport', '?')] = counts.get(r.get('sport', '?'), 0) + 1
        home, away = str(r.get('home_name') or 'Home'), str(r.get('away_name') or 'Away')
        pm = str(r.get('predicted_move') or PENDING)
        if pm.startswith('Yes'):
            verdicts['yes'] += 1; cls = 'moved'
        elif pm.startswith('No'):
            verdicts['no'] += 1; cls = 'moved'
        else:
            verdicts['pending'] += 1; cls = 'flat'
        mv = r.get('market_move_pts')
        mv_s = '—' if mv is None else ('No move' if abs(mv) < 1e-9 else f'{mv:+.1f}')
        q_open = r.get('opener_qiso_spread')
        q_s = format_spread(q_open, home, away) if q_open is not None else 'Unavailable at first sighting'
        op_tot, la_tot = r.get('opener_market_total'), r.get('latest_market_total')
        trs.append(
            '<tr>'
            f'<td class="mono">{e(str(r.get("sport", "")).upper())}</td>'
            f'<td class="mono">{e(_pt(r.get("start_utc"), "%a %b %d %I:%M %p"))}</td>'
            f'<td><strong>{e(away)} @ {e(home)}</strong></td>'
            f'<td class="mono">{e(_pt(r.get("first_seen_utc")))}</td>'
            f'<td class="mono">{e(format_spread(r.get("opener_market_spread"), home, away))}'
            f' <span style="color:#94a3b8">/ {"—" if op_tot is None else f"{op_tot:.1f}"}</span></td>'
            f'<td class="mono">{e(format_spread(r.get("latest_market_spread"), home, away))}'
            f' <span style="color:#94a3b8">/ {"—" if la_tot is None else f"{la_tot:.1f}"}</span></td>'
            f'<td class="mono" style="color:#9fe9ff">{e(q_s)}</td>'
            f'<td class="mono">{e(mv_s)}</td>'
            f'<td><span class="ol-delta {cls}">{e(pm)}</span></td>'
            '</tr>'
        )
    by_sport = ', '.join(f'{s.upper()} {n}' for s, n in sorted(counts.items())) or 'none yet'
    look = data.get('lookahead_days_by_sport') or LOOKAHEAD_DAYS
    look_s = ', '.join(f'{s.upper()} {n}' for s, n in look.items())
    updated = _pt(data.get('updated_utc'))
    body_rows = ''.join(trs) or '<tr><td colspan="9">No opening-line snapshots captured yet.</td></tr>'
    return f'''
<section class="tp-panel" id="qiso-opening-snapshots">
  <h2 style="margin-top:0">QISO Multi-Day Opening-Line Snapshots &middot; Predict vs. Follow Test</h2>
  <p style="margin:0 0 10px;color:#94a3b8;font-size:.86rem">Every daily refresh scans upcoming ESPN scoreboards (Pacific dates ahead, including today: {e(look_s)}) and locks the <strong>first market line QISO ever saw</strong> for each game, together with QISO&#39;s own model spread at that same moment. The locked opener is never overwritten; later refreshes only update the current line. A game enters the table only once a sportsbook line is posted.</p>
  <p style="margin:0 0 12px;color:#cbd5e1;font-size:.86rem"><strong>{len(rows)}</strong> games locked ({e(by_sport)}) &middot; last capture {e(updated)} &middot; market moved toward QISO opener: <strong>{verdicts['yes']}</strong> &middot; moved away: <strong>{verdicts['no']}</strong> &middot; pending / no move yet: <strong>{verdicts['pending']}</strong>.</p>
  <p style="margin:0 0 12px;color:#94a3b8;font-size:.8rem">Move = change in the home-team spread from the locked opener to the latest pregame line (shown once it reaches {MOVE_THRESHOLD} pts). &ldquo;Toward QISO&rdquo; means the market moved toward the side QISO&#39;s opener projection favored relative to the opener line. Spreads shown from the favored team&#39;s side. Lines: DraftKings via ESPN. Research &amp; tracking only — not betting advice.</p>
  <div class="tp-table-wrap">
    <table class="tp-table" id="qiso-opening-snapshots-table">
      <thead><tr>
        <th>Sport</th><th>Kickoff (PT)</th><th>Matchup</th><th>First Seen</th>
        <th>Locked Opener (Spread / Total)</th><th>Current (Spread / Total)</th>
        <th>QISO Spread at First Seen</th><th>Market Move (home pts)</th><th>Moved Toward QISO Opener?</th>
      </tr></thead>
      <tbody>{body_rows}</tbody>
    </table>
  </div>
</section>
'''
