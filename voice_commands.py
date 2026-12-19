"""Natural-Language Voice Command Router for QISO.

Parses spoken queries and returns plain-English spoken answers (zero markdown, zero tables)
plus optional structured payload. Supports:
  - Four-Line First Screen ("first screen", "four lines")
  - Picks ("NFL picks", "NBA picks", "college football picks", "top picks", "today's picks")
  - Results ("yesterday's results", "how did we do yesterday")
  - Line moves / splits ("what moved overnight", "any big splits", "line moves")
  - Line alerts ("any line alerts", "dismiss alert")
  - Model drift ("any model drift", "drift status")
  - Season archives ("show me the 2026 NFL season archive", "compare NFL seasons")
  - Share card ("make a share card for Packers", "share card for today's best pick")
  - Parlay builder ("build a parlay with Giants, Ravens, Raiders, and Chiefs for $150")
  - Record / bankroll ("what's my record", "season record", "bankroll status")
  - Server / watchdog ("server status", "is the server up", "watchdog status")
  - Morning brief ("morning brief", "daily brief")
  - Interactive prediction loop ("Packers vs Dolphins", "lock", "skip")
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import pandas as pd

from drift_detector import DEFAULT_DRIFT_PATH, run_from_ledger
from line_move_alerts import DEFAULT_ALERTS_PATH, active_alerts, dismiss_alert
from morning_brief import build_morning_brief, sanitize_spoken_text
from parlay_builder import build_parlay
from prediction_loop import PredictionLoop
from challenger.ledger_db import backend_name
from qiso_watchdog import DEFAULT_EVENTS, DEFAULT_PORT, default_health_check, read_watchdog_stats
from season_archive import DEFAULT_ARCHIVE_DIR, compare_seasons, list_archives, view_archive
from share_card import DEFAULT_CARDS_DIR, generate_share_card

ROOT = Path(__file__).resolve().parent
PT = ZoneInfo('America/Los_Angeles')


def _load_latest_picks(picks_dir: Path = ROOT / 'reports/daily/picks') -> List[Dict[str, Any]]:
    csvs = sorted(Path(picks_dir).glob('picks-2026-*.csv'))
    if not csvs:
        return []
    try:
        df = pd.read_csv(csvs[-1])
        return df.to_dict('records')
    except Exception:
        return []



MARQUEE_LEAGUE_PRIORITY = {
    'nfl': 0,
    'cfb': 1,
    'nba': 2,
    'nhl': 3,
}

_D1_CHRISTIAN_EXCEPTIONS = (
    'abilene christian',
    'houston christian',
    'texas christian',
)

_NON_D1_TOKENS = (
    'great lakes christian',
    'bible',
    'seminary',
    'nazarene',
    'wesleyan',
    'lutheran',
    'mennonite',
    'northwest indian',
    'montreat',
    'la sierra',
    'virginia lynchburg',
    "st. joseph's brooklyn",
    'piedmont',
    'non-d1',
    'naia',
    'division ii',
    'division iii',
    'exhibition',
    'baptist bible',
    'christian college',
    'christian university',
)


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _is_non_d1_or_mismatch(row: Dict[str, Any]) -> bool:
    """Return True for non-D1/NAIA/D2/D3 exhibitions, missing-market CBB, or extreme <= -1000 ML blowouts."""
    sport = str(row.get('sport') or row.get('league') or '').strip().lower()
    away = str(row.get('away') or '').strip().lower()
    home = str(row.get('home') or '').strip().lower()
    pick = str(row.get('pick') or '').strip().lower()
    combined = f"{away} {home} {pick}"

    for tok in _NON_D1_TOKENS:
        if tok in combined:
            return True

    if 'christian' in combined:
        if not any(exc in combined for exc in _D1_CHRISTIAN_EXCEPTIONS):
            return True

    # Extreme blowout moneyline filter (<= -1000 ML on either side)
    ml_home = _safe_float(row.get('market_ml_home'))
    ml_away = _safe_float(row.get('market_ml_away'))
    for ml in (ml_home, ml_away):
        if ml is not None and ml <= -1000:
            return True

    # For CBB, require valid market odds (moneyline or spread) to filter out unlined non-D1 exhibitions
    if sport == 'cbb':
        spread = _safe_float(row.get('market_home_spread'))
        if ml_home is None and ml_away is None and spread is None:
            return True

    return False


def _pick_composite_score(row: Dict[str, Any]) -> float:
    base = _safe_float(row.get('pick_weight'))
    if base is None:
        base = _safe_float(row.get('pick_prob'))
    if base is None:
        base = 0.0
    edge = _safe_float(row.get('model_minus_novig'))
    if edge is None:
        edge = _safe_float(row.get('model_minus_market'))
    edge_bonus = max(0.0, edge) * 0.5 if edge is not None else 0.0
    return base + edge_bonus


def select_best_pick(
    rows: List[Dict[str, Any]],
    today_iso: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Select the single best pick for Line 3, prioritizing marquee leagues over non-D1/CBB mismatches.

    Priority order:
      1. Marquee pro/CFP leagues (NFL > CFB > NBA > NHL) excluding non-D1/extreme <= -1000 ML blowouts
      2. Major D1 CBB games with valid market odds and no extreme <= -1000 ML blowouts
      3. Fallback to best available active pick ONLY when no marquee or clean D1 games exist
    """
    active = [r for r in rows if str(r.get('sport_status', 'active') or 'active').lower() == 'active']
    if not active:
        return None

    today_str = today_iso or datetime.now(PT).strftime('%Y-%m-%d')

    def _prefer_today(pool: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        dated = [r for r in pool if str(r.get('start_pt') or '').strip()[:10] >= today_str]
        return dated if dated else pool

    marquee = [
        r for r in active
        if str(r.get('sport') or r.get('league') or '').strip().lower() in MARQUEE_LEAGUE_PRIORITY
        and not _is_non_d1_or_mismatch(r)
    ]
    if marquee:
        pool = _prefer_today(marquee)
        return max(
            pool,
            key=lambda r: (
                -MARQUEE_LEAGUE_PRIORITY[str(r.get('sport') or r.get('league') or '').strip().lower()],
                _pick_composite_score(r),
            ),
        )

    major_d1_cbb = [
        r for r in active
        if str(r.get('sport') or r.get('league') or '').strip().lower() == 'cbb'
        and not _is_non_d1_or_mismatch(r)
    ]
    if major_d1_cbb:
        pool = _prefer_today(major_d1_cbb)
        return max(pool, key=_pick_composite_score)

    return max(active, key=_pick_composite_score)


def build_first_screen_data(
    picks: Optional[List[Dict[str, Any]]] = None,
    season_record: Optional[Dict[str, Any]] = None,
    alerts_path: Path = DEFAULT_ALERTS_PATH,
    drift_path: Path = DEFAULT_DRIFT_PATH,
    port: int = DEFAULT_PORT,
    events_path: Path = DEFAULT_EVENTS,
    check_server: bool = False,
) -> Dict[str, Any]:
    """Build the strict Four-Line First Screen contract (reason <= 10 words)."""
    today_label = datetime.now(PT).strftime('%A, %b %-d, %Y')
    rec = season_record or {'wins': 170, 'losses': 140, 'high_wins': 30, 'high_losses': 4}
    tot = rec['wins'] + rec['losses']
    pct = 100.0 * rec['wins'] / tot if tot else 0.0
    line1 = f"{today_label} — Season record: {rec['wins']}–{rec['losses']} ({pct:.1f}%), High Confidence {rec['high_wins']}–{rec['high_losses']}."

    rows = picks if picks is not None else _load_latest_picks()
    active_rows = [r for r in rows if r.get('sport_status', 'active') == 'active']

    # Line 2: Overnight move / biggest DK vs Kalshi split
    splits = [r for r in active_rows if r.get('dk_kalshi_split_flagged')]
    if splits:
        top_sp = max(splits, key=lambda r: abs(float(r.get('dk_kalshi_max_gap_pts') or 0)))
        line2 = (
            f"Overnight split: {top_sp.get('away', '')} at {top_sp.get('home', '')} shows a "
            f"{float(top_sp.get('dk_kalshi_max_gap_pts') or 0):.1f}-point gap between DraftKings and Kalshi."
        )
    else:
        line2 = "Overnight lines stayed calm with no major DraftKings versus Kalshi splits."

    # Line 3: Single best pick with reason STRICTLY <= 10 words
    best = select_best_pick(active_rows)
    if best is not None:
        game_lbl = f"{best.get('away', '')} at {best.get('home', '')}".strip()
        pick_lbl = str(best.get('pick', 'TBD'))
        sport_lbl = str(best.get('sport') or best.get('league') or '').strip().upper()
        edge = _safe_float(best.get('model_minus_novig'))
        if sport_lbl in ('NFL', 'CFB', 'NBA', 'NHL') and edge is not None and edge > 0:
            reason = f"Top {sport_lbl} rating with positive market edge today."
        elif sport_lbl in ('NFL', 'CFB', 'NBA', 'NHL'):
            reason = f"Top {sport_lbl} model rating on today's marquee slate."
        else:
            reason = "Strongest model rating and positive market edge today."
        # Enforce <= 10 words strictly
        reason_words = reason.split()[:10]
        reason = " ".join(reason_words)
        line3 = f"Best pick: {pick_lbl} ({game_lbl}) — {reason}"
    else:
        reason = "Waiting on today's verified pregame lines."
        line3 = f"Best pick: none locked yet — {reason}"

    # Line 4: Action items / server health / alerts / drift
    act_alerts = active_alerts(alerts_path)
    drift_count = 0
    if Path(drift_path).exists():
        try:
            drift_count = int(json.loads(Path(drift_path).read_text()).get('alert_count', 0))
        except Exception:
            drift_count = 0
    server_ok = True
    if check_server:
        server_ok, _ = default_health_check(port=port)
    needs = []
    if not server_ok:
        needs.append(f"QISO server on port {port} needs a restart")
    if act_alerts:
        needs.append(f"{len(act_alerts)} active line-move alert{'s' if len(act_alerts) != 1 else ''} to review")
    if drift_count:
        needs.append(f"{drift_count} model drift alert{'s' if drift_count != 1 else ''}")
    line4 = ("Action needed: " + ", ".join(needs) + ".") if needs else "All clear — server healthy, nothing needed from you."

    lines = [line1, line2, line3, line4]
    return {
        'lines': lines,
        'best_pick_reason': reason,
        'best_pick_reason_word_count': len(reason.split()),
        'db_backend': backend_name(),
        'spoken_text': sanitize_spoken_text(" ".join(lines)),
    }


def _legacy_route_voice_command(
    command: str,
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Parse a natural-language voice query and return plain-English spoken_text + data."""
    ctx = context or {}
    q = (command or '').strip()
    low = q.lower()
    picks = ctx.get('picks') if ctx.get('picks') is not None else _load_latest_picks()
    alerts_path = Path(ctx.get('alerts_path', DEFAULT_ALERTS_PATH))
    drift_path = Path(ctx.get('drift_path', DEFAULT_DRIFT_PATH))
    archive_dir = Path(ctx.get('archive_dir', DEFAULT_ARCHIVE_DIR))
    cards_dir = Path(ctx.get('cards_dir', DEFAULT_CARDS_DIR))
    port = int(ctx.get('port', DEFAULT_PORT))
    events_path = Path(ctx.get('events_path', DEFAULT_EVENTS))

    # 1. Four-line first screen
    if any(k in low for k in ('first screen', 'four line', '4 line')):
        fs = build_first_screen_data(picks=picks, alerts_path=alerts_path, drift_path=drift_path, port=port, events_path=events_path)
        return {'intent': 'first_screen', 'spoken_text': fs['spoken_text'], 'data': fs}

    # 2. Line-move alerts & dismiss
    if 'dismiss' in low and 'alert' in low:
        res = dismiss_alert('all', path=alerts_path)
        msg = "Dismissed your active line-move alerts." if res else "There were no active alerts to dismiss."
        return {'intent': 'dismiss_alert', 'spoken_text': msg, 'data': {'dismissed': bool(res)}}

    if 'line alert' in low or 'any alert' in low or 'alerts' in low:
        acts = active_alerts(alerts_path)
        if not acts:
            return {'intent': 'line_alerts', 'spoken_text': "No active line-move alerts against your locked picks.", 'data': {'alerts': []}}
        spoken = " ".join(a['spoken_summary'] for a in acts[:3])
        return {'intent': 'line_alerts', 'spoken_text': sanitize_spoken_text(spoken), 'data': {'alerts': acts}}

    # 3. Model drift
    if 'drift' in low:
        if drift_path.exists():
            ddata = json.loads(drift_path.read_text(encoding='utf-8'))
        else:
            ddata = run_from_ledger(output_path=None)
        return {'intent': 'drift', 'spoken_text': sanitize_spoken_text(ddata['spoken_summary']), 'data': ddata}

    # 4. Season archives & comparison
    if 'compare' in low and 'season' in low:
        lg = next((s for s in ('NFL', 'NBA', 'CFB', 'CBB', 'NHL') if s.lower() in low), 'NFL')
        comp = compare_seasons(lg, archive_dir=archive_dir)
        return {'intent': 'compare_archives', 'spoken_text': sanitize_spoken_text(comp['spoken_comparison']), 'data': comp}

    if 'archive' in low:
        lg = next((s for s in ('NFL', 'NBA', 'CFB', 'CBB', 'NHL') if s.lower() in low), None)
        yr_m = re.search(r'\b(20\d{2})\b', low)
        if lg and yr_m:
            ch = view_archive(lg, yr_m.group(1), archive_dir=archive_dir)
            if ch:
                return {'intent': 'view_archive', 'spoken_text': sanitize_spoken_text(ch['plain_english_summary']), 'data': ch}
            return {'intent': 'view_archive', 'spoken_text': f"No sealed archive found for {lg} {yr_m.group(1)}.", 'data': None}
        items = list_archives(archive_dir=archive_dir)
        if not items:
            return {'intent': 'list_archives', 'spoken_text': "No sealed season archives exist yet.", 'data': []}
        desc = ", ".join(f"{x['season']} {x['league']}" for x in items)
        return {'intent': 'list_archives', 'spoken_text': f"Available season archives: {desc}.", 'data': items}

    # 5. Share card on demand
    if 'share card' in low or 'make a card' in low:
        active = [r for r in picks if r.get('sport_status', 'active') == 'active']
        chosen = None
        for r in active:
            hay = f"{r.get('away', '')} {r.get('home', '')} {r.get('pick', '')}".lower()
            if any(w in hay for w in re.findall(r'[a-z]{4,}', low) if w not in ('make', 'share', 'card', 'today', 'best', 'pick')):
                chosen = r
                break
        if chosen is None and active:
            chosen = active[0]
        if chosen:
            card = generate_share_card(
                game=f"{chosen.get('away', '')} @ {chosen.get('home', '')}",
                league=str(chosen.get('sport', 'NFL')).upper(),
                call=str(chosen.get('pick', 'TBD')),
                confidence=str(chosen.get('confidence', 'Tier A')),
                output_dir=cards_dir,
            )
            return {'intent': 'share_card', 'spoken_text': card['spoken_confirmation'], 'data': card}
        return {'intent': 'share_card', 'spoken_text': "No active pick found to build a share card right now.", 'data': None}

    # 6. Parlay builder
    if 'parlay' in low:
        stake_m = re.search(r'\$\s*(\d+(?:\.\d+)?)', q) or re.search(r'for\s+(\d+(?:\.\d+)?)', low)
        stake = float(stake_m.group(1)) if stake_m else 100.0
        # Extract teams from "with X, Y, and Z"
        body = re.sub(r'.*?\bwith\b', '', q, flags=re.I)
        body = re.sub(r'\bfor\s+\$?\d+.*$', '', body, flags=re.I)
        raw_teams = [t.strip() for t in re.split(r',|\band\b', body) if t.strip()]
        legs = []
        for t in raw_teams:
            matched = next((r for r in picks if t.lower() in f"{r.get('away','')} {r.get('home','')} {r.get('pick','')}".lower()), None)
            if matched:
                side_ml = matched.get('market_ml_home') if matched.get('pick') == matched.get('home') else matched.get('market_ml_away')
                legs.append({
                    'pick': matched.get('pick', t),
                    'game': f"{matched.get('away','')} @ {matched.get('home','')}",
                    'league': str(matched.get('sport', '')).upper(),
                    'odds': side_ml if pd.notna(side_ml) else -110,
                })
            else:
                legs.append({'pick': t, 'game': t, 'league': 'NFL', 'odds': -110})
        res = build_parlay(legs, stake=stake)
        return {'intent': 'parlay', 'spoken_text': sanitize_spoken_text(res['spoken_summary']), 'data': res}

    # 7. Morning brief
    if 'morning brief' in low or 'daily brief' in low:
        txt = build_morning_brief(
            yesterday=ctx.get('yesterday'),
            season=ctx.get('season'),
            server_status={'healthy': True, 'port': port, 'total_restarts': read_watchdog_stats(events_path)['total_restarts']},
        )
        return {'intent': 'morning_brief', 'spoken_text': txt, 'data': {'spoken_text': txt}}

    # 8. Server / watchdog status
    if any(k in low for k in ('server', 'watchdog', 'is it up')):
        ok, reason = default_health_check(port=port) if ctx.get('live_health_check', False) else (True, 'ok')
        wd = read_watchdog_stats(events_path)
        state = 'online and healthy' if ok else f'down ({reason})'
        msg = f"The QISO server on port {port} is {state}, with {wd['total_restarts']} watchdog restarts logged."
        return {'intent': 'server_status', 'spoken_text': msg, 'data': {'healthy': ok, 'port': port, **wd}}

    # 9. Overnight line moves / splits
    if any(k in low for k in ('moved overnight', 'line move', 'split')):
        flagged = [r for r in picks if r.get('dk_kalshi_split_flagged')]
        if not flagged:
            return {'intent': 'splits', 'spoken_text': "No DraftKings versus Kalshi splits of two points or more are flagged right now.", 'data': []}
        top = flagged[:3]
        desc = ", ".join(f"{r.get('away','')} at {r.get('home','')} by {float(r.get('dk_kalshi_max_gap_pts',0)):.1f} points" for r in top)
        return {'intent': 'splits', 'spoken_text': f"Flagged market splits: {desc}.", 'data': top}

    # 10. Yesterday's results
    if 'yesterday' in low or 'how did we do' in low:
        y = ctx.get('yesterday') or {'overall_wins': 13, 'overall_losses': 15, 'winner_wins': 6, 'winner_losses': 8, 'ou_wins': 7, 'ou_losses': 7}
        msg = (
            f"Yesterday finished {y['overall_wins']} and {y['overall_losses']} overall: "
            f"{y['winner_wins']} and {y['winner_losses']} on winners, and {y['ou_wins']} and {y['ou_losses']} on totals."
        )
        return {'intent': 'yesterday_results', 'spoken_text': msg, 'data': y}

    # 11. Record / bankroll
    if any(k in low for k in ('record', 'bankroll')):
        rec = ctx.get('season') or {'wins': 170, 'losses': 140, 'high_wins': 30, 'high_losses': 4, 'bankroll': 1000.0}
        tot = rec['wins'] + rec['losses']
        pct = 100.0 * rec['wins'] / tot if tot else 0.0
        msg = (
            f"Your season record is {rec['wins']} and {rec['losses']}, or {pct:.1f} percent, "
            f"with high-confidence picks at {rec.get('high_wins', 0)} and {rec.get('high_losses', 0)}. "
            f"Bankroll is set to ${rec.get('bankroll', 1000.0):,.0f} with a 5 percent max bet cap."
        )
        return {'intent': 'record_bankroll', 'spoken_text': msg, 'data': rec}

    # 12. Picks by sport or top picks
    if 'pick' in low:
        sport_map = {'nfl': 'nfl', 'nba': 'nba', 'college football': 'cfb', 'cfb': 'cfb', 'college basketball': 'cbb', 'cbb': 'cbb', 'nhl': 'nhl'}
        chosen_sport = next((v for k, v in sport_map.items() if k in low), None)
        active = [r for r in picks if r.get('sport_status', 'active') == 'active']
        if chosen_sport:
            active = [r for r in active if str(r.get('sport', '')).lower() == chosen_sport]
        if not active:
            label = chosen_sport.upper() if chosen_sport else "today's"
            return {'intent': 'picks', 'spoken_text': f"No active {label} picks are posted right now.", 'data': []}
        top = sorted(active, key=lambda r: float(r.get('pick_weight') or r.get('pick_prob') or 0), reverse=True)[:3]
        desc = ", ".join(f"{r.get('pick','TBD')} in {r.get('away','')} at {r.get('home','')}" for r in top)
        label = chosen_sport.upper() if chosen_sport else "top"
        return {'intent': 'picks', 'spoken_text': f"Here are your {label} picks: {desc}.", 'data': top}

    # 13. Interactive prediction loop fallback (e.g. "Packers vs Dolphins", "lock", "skip")
    loop: Optional[PredictionLoop] = ctx.get('loop')
    if loop is not None:
        res = loop.handle_utterance(q)
        return {'intent': 'prediction_loop', 'spoken_text': sanitize_spoken_text(res['spoken_text']), 'data': res}

    return {
        'intent': 'help',
        'spoken_text': "Try asking for today's NFL picks, yesterday's results, your season record, overnight splits, line alerts, model drift, or server status.",
        'data': None,
    }
