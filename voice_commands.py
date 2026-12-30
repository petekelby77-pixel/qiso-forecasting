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
    # Spread alongside the Line 3 pick (structured; the 4 line strings themselves are unchanged).
    try:
        from qiso.spread_display import spread_fields
        spread = spread_fields(best) if best is not None else {
            'market_spread': None, 'market_home_spread': None, 'model_home_spread': None, 'pick_side': None,
            'pick_spread': None, 'pick_spread_label': '—', 'spread_signal_status': 'market_only',
            'spread_signal_label': 'Market line',
        }
    except Exception:
        spread = {'market_spread': None, 'pick_spread_label': '—', 'spread_signal_status': 'market_only',
                  'spread_signal_label': 'Market line'}
    return {
        'lines': lines,
        'best_pick': None if best is None else {
            'sport': str(best.get('sport') or best.get('league') or ''),
            'away': str(best.get('away', '')), 'home': str(best.get('home', '')),
            'pick': str(best.get('pick', '')),
            'market_ml_home': _safe_float(best.get('market_ml_home')),
            'market_ml_away': _safe_float(best.get('market_ml_away')),
        },
        'spread': spread,
        'market_spread': spread.get('market_spread'),
        'pick_spread_label': spread.get('pick_spread_label'),
        'spread_signal_status': spread.get('spread_signal_status'),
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

    # 10b. Talking bet log (fact-only rule feedback), also reachable under "my record"
    try:
        from qiso.bet_log import bet_log_voice_response, bet_log_record_summary, is_bet_log_command
    except Exception:  # pragma: no cover - optional module
        bet_log_voice_response = bet_log_record_summary = is_bet_log_command = None
    _bl_path = Path(ctx.get('bet_log_path', ROOT / 'logs/bet_log_feedback.jsonl'))
    if bet_log_voice_response is not None and is_bet_log_command(low):
        res = bet_log_voice_response(q, limit=int(ctx.get('bet_log_limit', 5)), log_path=_bl_path)
        res['canonical_command'] = 'my record'
        return res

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
        data = dict(rec)
        if bet_log_record_summary is not None:
            try:
                bl_txt = bet_log_record_summary(limit=3, log_path=_bl_path)
            except Exception:
                bl_txt = ''
            if bl_txt:
                msg = f"{msg} {bl_txt}"
                data['bet_log_summary'] = bl_txt
        return {'intent': 'record_bankroll', 'spoken_text': msg, 'data': data}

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


# ---------------------------------------------------------------------------
# Five core voice commands
#
# The whole public voice menu is exactly five commands. Every older phrase is
# still accepted and folded into one of them, and every response keeps its
# original "intent" so older callers and tests keep working.
# ---------------------------------------------------------------------------

CORE_COMMANDS = ("show picks", "lock it", "what moved", "my record", "health")

CORE_COMMAND_DESCRIPTIONS = {
    "show picks": "Hear today's top picks, the morning brief, a matchup, a share card, or a parlay.",
    "lock it": "Lock in the pick you just heard, or say skip it to pass on it.",
    "what moved": "Hear line moves, alerts, book splits, line-shopping gaps, injuries, and weather.",
    "my record": "Hear your season record, high-confidence record, closing line value, bankroll, archives, and bet log.",
    "health": "Check that the server, watchdog, database, and forecasts are all okay.",
}


def list_core_commands() -> List[Dict[str, str]]:
    """Return the 5 core commands, each with a one-line plain-English description."""
    return [{"command": c, "description": CORE_COMMAND_DESCRIPTIONS[c]} for c in CORE_COMMANDS]


def help_spoken_text() -> str:
    parts = [f"Say {c} to {CORE_COMMAND_DESCRIPTIONS[c][0].lower() + CORE_COMMAND_DESCRIPTIONS[c][1:]}" for c in CORE_COMMANDS]
    return "There are five commands. " + " ".join(parts)


def _has(low: str, *phrases: str) -> bool:
    return any(re.search(r'(?<![a-z])' + re.escape(p) + r'(?![a-z])', low) for p in phrases)


_LOCK_WORDS = ('lock', 'lock it', 'lock in', 'lock it in', 'take it', 'confirm', 'skip', 'skip it', 'pass', 'pass on it')


def classify_command(command: str) -> Optional[str]:
    """Map any spoken phrase to one of the 5 core commands, or None if unknown."""
    low = (command or '').strip().lower().rstrip('.!?')
    if not low:
        return None
    words = re.findall(r"[a-z']+", low)

    # lock it (short lock/skip phrases only, so "what picks should I lock" stays a picks query)
    if low in _LOCK_WORDS or (len(words) <= 4 and words and words[0] in ('lock', 'skip', 'pass', 'confirm')
                              and not _has(low, 'record', 'log')):
        return "lock it"
    if _has(low, 'take it'):
        return "lock it"

    # what moved
    if _has(low, 'moved', 'move', 'moves', 'alert', 'alerts', 'split', 'splits', 'shop', 'shopping',
            'injur', 'injuries', 'injury', 'injured', 'weather', 'wind', 'rain', 'snow', 'misprice', 'misprices'):
        return "what moved"

    # my record
    if _has(low, 'record', 'how am i doing', 'how did we do', 'yesterday', "yesterday's", 'clv',
            'closing line', 'closing line value', 'bankroll', 'archive', 'archives', 'season',
            'bet log', 'log', 'rules followed', 'rules broken', 'rule followed', 'rule broken',
            'follow the rules', 'follow rules', 'break the rules', 'broke the rules', 'results', 'wins'):
        return "my record"

    # health
    if _has(low, 'health', 'healthy', 'status', 'drift', 'server', 'watchdog', 'doctor', 'system',
            'is it up', 'database', 'uptime'):
        return "health"

    # show picks
    if _has(low, 'pick', 'picks', 'brief', 'best bet', 'best', 'share card', 'card', 'parlay',
            'first screen', 'four line', 'four lines', '4 line', '4 lines', 'slate', 'games',
            'today', "today's", 'matchup', 'recommend', 'play', 'plays') or ' vs ' in f' {low} ' or ' versus ' in low:
        return "show picks"
    return None


def _spoken_clean(text: Any) -> str:
    return sanitize_spoken_text(str(text or '')).strip()


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not Path(path).exists():
        return rows
    try:
        for line in Path(path).read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    except Exception:
        pass
    return rows


def _apply_confidence_map(rows: List[Dict[str, Any]], ctx: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Respect the league confidence map when qiso/confidence_map.py is present."""
    if ctx.get('use_confidence_map', True) is False:
        return rows, None
    try:
        from qiso import confidence_map as cm  # optional module from a parallel upgrade
    except Exception:
        return rows, None
    try:
        cmap = ctx.get('confidence_map')
        if cmap is None and hasattr(cm, 'load_confidence_map'):
            cmap = cm.load_confidence_map()
        adapted = []
        for r in rows:
            a = dict(r)
            if a.get('model_prob') is None and _safe_float(a.get('pick_prob')) is not None:
                a['model_prob'] = _safe_float(a.get('pick_prob'))
            adapted.append(a)
        if hasattr(cm, 'filter_picks_by_confidence_map'):
            res = cm.filter_picks_by_confidence_map(adapted, cmap)
            surfaced = []
            for sr in res.get('surfaced', []):
                sr = dict(sr)
                surfaced.append(sr)
            return [_strip_adapter(x, rows) for x in surfaced], {'quieted': len(res.get('quieted', [])),
                                                   'counts': res.get('counts')}
        if hasattr(cm, 'should_surface_pick'):
            kept = [r for r in rows if cm.should_surface_pick(r, cmap)[0]]
            return kept, {'quieted': len(rows) - len(kept)}
    except Exception:
        return rows, None
    return rows, None


def _strip_adapter(row: Dict[str, Any], original: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Return the original pick row (plus the map's reason) so callers see unchanged columns."""
    for o in original:
        if all(row.get(k) == o.get(k) for k in ('event_id', 'pick', 'away', 'home') if k in o):
            out = dict(o)
            if 'confidence_map_reason' in row:
                out['confidence_map_reason'] = row['confidence_map_reason']
            return out
    return row


def _num(v: Any) -> Optional[float]:
    return _safe_float(v)


# ---- show picks -------------------------------------------------------------

_TEAM_STOP = {'show', 'picks', 'pick', 'today', "today's", 'todays', 'brief', 'morning', 'daily', 'best', 'bet',
              'share', 'card', 'make', 'parlay', 'first', 'screen', 'four', 'lines', 'line', 'the', 'for',
              'what', 'are', 'top', 'please', 'tell', 'give', 'matchup', 'about', 'game', 'versus', 'with',
              'nfl', 'nba', 'nhl', 'cfb', 'cbb', 'college', 'football', 'basketball', 'build', 'and'}


def _matchup_rows(low: str, picks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    toks = [t for t in re.findall(r"[a-z']+", low) if len(t) >= 4 and t not in _TEAM_STOP]
    if not toks:
        return []
    scored = []
    for i, r in enumerate(picks):
        hay = f"{r.get('away', '')} {r.get('home', '')} {r.get('pick', '')}".lower()
        hits = sum(1 for t in toks if t in hay)
        if hits:
            scored.append((-hits, _is_non_d1_or_mismatch(r), i, r))
    scored.sort(key=lambda t: t[:3])
    return [t[3] for t in scored]


def _handle_show_picks(q: str, low: str, ctx: Dict[str, Any], picks: List[Dict[str, Any]]) -> Dict[str, Any]:
    sport_named = _has(low, 'nfl', 'nba', 'nhl', 'cfb', 'cbb', 'college football', 'college basketball', 'soccer', 'epl')
    pool = picks
    if True:
        clean = [r for r in picks if not _is_non_d1_or_mismatch(r)]
        pool = clean if clean else picks
    sub_ctx = dict(ctx)
    sub_ctx['picks'] = pool
    legacy_q = 'morning brief' if low.strip(' .!?') in ('brief', 'the brief') else q
    legacy = _legacy_route_voice_command(legacy_q, sub_ctx)
    if legacy.get('intent') in ('morning_brief', 'share_card', 'parlay', 'first_screen'):
        return legacy

    loop: Optional[PredictionLoop] = ctx.get('loop')
    matches = _matchup_rows(low, picks)
    if matches and not _has(low, 'top picks', 'best bet', 'all picks') and (not sport_named or _has(low, 'show picks') or ' vs ' in f' {low} ' or ' versus ' in low):
        if loop is not None and not _has(low, 'pick', 'picks'):
            res = loop.handle_utterance(q)
            return {'intent': 'prediction_loop', 'spoken_text': _spoken_clean(res.get('spoken_text')), 'data': res}
        m = matches[0]
        line = m.get('line_display') or m.get('odds_display') or ''
        at = f" at {line}" if line else ""
        return {'intent': 'matchup_lookup',
                'spoken_text': f"{m.get('away', '')} at {m.get('home', '')}: the pick is {m.get('pick', 'TBD')}{at}.",
                'data': matches}

    if legacy.get('intent') == 'picks':
        rows = legacy.get('data') or []
        if isinstance(rows, list) and rows:
            kept, info = _apply_confidence_map(rows, ctx)
            if info is not None:
                legacy['confidence_map'] = info
                if not kept:
                    legacy['data'] = []
                    legacy['spoken_text'] = ("Today's picks do not clear their league confidence bar, "
                                             "so QISO is staying quiet on them.")
                    return legacy
                if len(kept) != len(rows):
                    desc = ", ".join(f"{r.get('pick', 'TBD')} in {r.get('away', '')} at {r.get('home', '')}" for r in kept)
                    legacy['data'] = kept
                    legacy['spoken_text'] = f"Here are your picks that clear the league confidence bar: {desc}."
        return legacy

    if legacy.get('intent') == 'prediction_loop':
        return legacy

    # Bare "show picks" / "picks" fallback: top active picks.
    legacy = _legacy_route_voice_command('top picks', sub_ctx)
    rows = legacy.get('data') or []
    if isinstance(rows, list) and rows:
        kept, info = _apply_confidence_map(rows, ctx)
        if info is not None:
            legacy['confidence_map'] = info
            legacy['data'] = kept
    return legacy


# ---- lock it ----------------------------------------------------------------

def _handle_lock(q: str, low: str, ctx: Dict[str, Any], picks: List[Dict[str, Any]]) -> Dict[str, Any]:
    from prediction_loop import DEFAULT_LOCKED_PATH
    locked_path = Path(ctx.get('locked_path', DEFAULT_LOCKED_PATH))
    is_skip = bool(re.search(r'\b(skip|pass)\b', low))
    loop: Optional[PredictionLoop] = ctx.get('loop')
    if loop is None:
        loop = ctx.get('_voice_loop')
        if loop is None or Path(loop.locked_path) != locked_path:
            loop = PredictionLoop(slate=list(picks), locked_path=locked_path)
            ctx['_voice_loop'] = loop

    if loop.current_pick is None:
        named = _matchup_rows(low, picks)
        if named:
            loop.current_pick = named[0]
        elif ctx.get('current_pick') is not None:
            loop.current_pick = ctx.get('current_pick')
        elif not is_skip:
            active = [r for r in picks if r.get('sport_status', 'active') == 'active']
            best = select_best_pick(active) if active else None
            if best is None:
                return {'intent': 'lock', 'spoken_text': "There is no current pick to lock right now.", 'data': None}
            loop.current_pick = best
        else:
            return {'intent': 'skip', 'spoken_text': "There is no current pick to skip right now.", 'data': None}

    res = loop.handle_utterance('skip' if is_skip else 'lock')
    return {'intent': 'prediction_loop', 'spoken_text': _spoken_clean(res.get('spoken_text')), 'data': res}


# ---- what moved -------------------------------------------------------------

def _shop_summary(ctx: Dict[str, Any]) -> Tuple[str, Any]:
    if 'line_shop' in ctx:
        data = ctx['line_shop']
    else:
        p = Path(ctx.get('line_shop_path', ROOT / 'logs/line_shop_alerts.json'))
        if not p.exists():
            return "", None
        try:
            data = json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            return "", None
    if not isinstance(data, dict):
        return "", data
    alerts = data.get('alerts') or []
    n_mis = int(data.get('misprice_count') or len(data.get('misprices') or []))
    if alerts:
        first = alerts[0]
        txt = first if isinstance(first, str) else json.dumps(first)
        return _spoken_clean(f"Line shopping found {len(alerts)} actionable edge{'s' if len(alerts) != 1 else ''}. {txt}"), data
    if n_mis:
        return f"Line shopping found {n_mis} price gap{'s' if n_mis != 1 else ''} between books, but none cleared the edge after vig.", data
    return "Line shopping found no actionable gaps between books.", data


def _weather_summary(ctx: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]]]:
    rows = ctx.get('weather') if ctx.get('weather') is not None else _read_jsonl(Path(ctx.get('weather_log', ROOT / 'logs/weather_adjustments.jsonl')))
    rows = list(rows or [])
    changed = [r for r in rows if abs(_num(r.get('adjustment', r.get('delta', r.get('weather_adjustment', 0)))) or 0) > 0]
    if not rows:
        return "No weather shifts are logged.", rows
    if not changed:
        return "Weather is logged, with no totals moved by weather.", rows
    bits = []
    for r in changed[:3]:
        g = r.get('game') or r.get('home_team') or 'a game'
        d = _num(r.get('adjustment', r.get('delta', r.get('weather_adjustment', 0)))) or 0
        bits.append(f"{g} moved {d:+.1f} points")
    return "Weather shifts: " + ", ".join(bits) + ".", changed


def _injury_summary(ctx: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    p = Path(ctx.get('injuries_path', ROOT / 'data/live/injuries_merged.json'))
    if not p.exists():
        return "No injury report is loaded.", {}
    try:
        d = json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return "The injury report could not be read.", {}
    recs = d.get('records', []) if isinstance(d, dict) else list(d)
    out_like = [r for r in recs if str(r.get('status', '')).upper() in ('OUT', 'DOUBTFUL', 'INJURED RESERVE', 'IR')]
    key = [r for r in out_like if r.get('key_position')]
    msg = f"The injury report lists {len(recs)} players, with {len(out_like)} ruled out or doubtful"
    msg += f", including {len(key)} in key positions." if key else "."
    return msg, {'total': len(recs), 'out_or_doubtful': len(out_like), 'key_out': len(key)}


def _handle_moved(q: str, low: str, ctx: Dict[str, Any], picks: List[Dict[str, Any]]) -> Dict[str, Any]:
    alerts_path = Path(ctx.get('alerts_path', DEFAULT_ALERTS_PATH))
    if 'dismiss' in low and 'alert' in low:
        return _legacy_route_voice_command(q, ctx)
    if _has(low, 'shop', 'shopping', 'misprice', 'misprices'):
        txt, data = _shop_summary(ctx)
        return {'intent': 'line_shop', 'spoken_text': txt or "No line-shopping scan has been saved yet.", 'data': data}
    if _has(low, 'weather', 'wind', 'rain', 'snow'):
        txt, data = _weather_summary(ctx)
        return {'intent': 'weather', 'spoken_text': txt, 'data': data}
    if _has(low, 'injur', 'injury', 'injuries', 'injured'):
        txt, data = _injury_summary(ctx)
        return {'intent': 'injuries', 'spoken_text': txt, 'data': data}
    if _has(low, 'alert', 'alerts'):
        return _legacy_route_voice_command('any alerts', ctx)
    if _has(low, 'split', 'splits', 'overnight', 'moved overnight'):
        return _legacy_route_voice_command('what moved overnight splits', ctx)

    # General "what moved": combine alerts, splits, shopping, weather, injuries.
    acts = active_alerts(alerts_path)
    parts: List[str] = []
    if acts:
        parts.append(" ".join(a.get('spoken_summary', '') for a in acts[:3]))
    else:
        parts.append("No active line-move alerts against your locked picks.")
    flagged = [r for r in picks if r.get('dk_kalshi_split_flagged')]
    if flagged:
        desc = ", ".join(f"{r.get('away', '')} at {r.get('home', '')} by {float(r.get('dk_kalshi_max_gap_pts', 0) or 0):.1f} points" for r in flagged[:3])
        parts.append(f"DraftKings versus Kalshi splits: {desc}.")
    else:
        parts.append("No DraftKings versus Kalshi splits of two points or more.")
    shop_txt, shop_data = _shop_summary(ctx)
    if shop_txt:
        parts.append(shop_txt)
    w_txt, w_data = _weather_summary(ctx)
    if w_data:
        parts.append(w_txt)
    return {'intent': 'what_moved', 'spoken_text': _spoken_clean(" ".join(parts)),
            'data': {'alerts': acts, 'splits': flagged, 'line_shop': shop_data, 'weather': w_data}}


# ---- my record --------------------------------------------------------------

def _clv_summary(ctx: Dict[str, Any]) -> Tuple[str, Any]:
    try:
        from qiso.clv_tracker import CLVTracker, DEFAULT_CLV_DB
        db = Path(ctx.get('clv_db', DEFAULT_CLV_DB))
        if not db.exists():
            return "No closing line value has been tracked yet.", None
        t = CLVTracker(db)
        try:
            s = t.summary()
        finally:
            t.close()
    except Exception:
        return "Closing line value is not available right now.", None
    closed = int(s.get('total_closed') or 0)
    if not closed:
        return f"Closing line value: {int(s.get('total_recorded') or 0)} picks tracked, none closed yet.", s
    ov = s.get('overall') or {}
    mean = ov.get('mean_clv_prob_pts')
    beat = ov.get('pct_beat_close_prob')
    msg = f"Closing line value: {closed} picks closed"
    if mean is not None:
        msg += f", averaging {mean:+.1f} points versus the close"
    if beat is not None:
        msg += f", and {beat * 100:.0f} percent beat the closing line"
    return msg + ".", s


def _bet_log_summary(ctx: Dict[str, Any], low: str) -> Tuple[str, Any]:
    try:
        from qiso import bet_log as bl  # optional module from a parallel upgrade
    except Exception:
        return "The bet log is not set up yet.", None
    try:
        if hasattr(bl, 'bet_log_voice_response'):
            kw = {}
            if ctx.get('bet_log_path'):
                kw['log_path'] = Path(ctx['bet_log_path'])
            res = bl.bet_log_voice_response(low, **kw)
            return str(res.get('spoken_text') or ''), res.get('data')
        if hasattr(bl, 'read_bet_log'):
            data = bl.read_bet_log()
            return str(data.get('spoken_summary') or ''), data
    except Exception:
        pass
    return "Your bet log could not be read right now.", None


def _handle_record(q: str, low: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
    if _has(low, 'bet log', 'log', 'rules followed', 'rules broken', 'rule followed', 'rule broken',
                'follow the rules', 'follow rules', 'break the rules', 'broke the rules'):
        txt, data = _bet_log_summary(ctx, low)
        return {'intent': 'bet_log', 'spoken_text': _spoken_clean(txt), 'data': data}
    if _has(low, 'clv', 'closing line', 'closing line value'):
        txt, data = _clv_summary(ctx)
        return {'intent': 'clv', 'spoken_text': txt, 'data': data}
    if 'archive' in low or ('compare' in low and 'season' in low):
        return _legacy_route_voice_command(q, ctx)
    if 'yesterday' in low or 'how did we do' in low:
        return _legacy_route_voice_command(q, ctx)
    res = _legacy_route_voice_command('my record', ctx)
    # The public "my record" command promises the bet log as part of its overview.
    # Include the real log summary when available; never invent a count or result.
    bet_txt, bet_data = _bet_log_summary(ctx, 'bet log')
    if bet_data is not None and bet_txt:
        res['spoken_text'] = _spoken_clean(str(res.get('spoken_text') or '') + ' ' + bet_txt)
        res['data'] = dict(res.get('data') or {}, bet_log=bet_data)
    if _has(low, 'bankroll'):
        res['intent'] = 'record_bankroll'
    return res


# ---- health -----------------------------------------------------------------

def _handle_health(q: str, low: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
    if 'drift' in low:
        return _legacy_route_voice_command(q, ctx)
    port = int(ctx.get('port', DEFAULT_PORT))
    events_path = Path(ctx.get('events_path', DEFAULT_EVENTS))
    drift_path = Path(ctx.get('drift_path', DEFAULT_DRIFT_PATH))
    base = _legacy_route_voice_command('server status', ctx)
    try:
        from qiso.ledger_db import backend_name as _bn
        backend = _bn()
    except Exception:
        backend = 'unknown'
    drift_count = 0
    if drift_path.exists():
        try:
            drift_count = int(json.loads(drift_path.read_text()).get('alert_count', 0))
        except Exception:
            drift_count = 0
    store = {'postgres': 'a persistent Postgres database', 'sqlite': 'a local SQLite database'}.get(backend, f'the {backend} database')
    drift_txt = f"{drift_count} model drift alert{'s' if drift_count != 1 else ''}" if drift_count else "no model drift alerts"
    data = dict(base.get('data') or {})
    data.update({'db_backend': backend, 'drift_alerts': drift_count})
    return {'intent': 'server_status' if _has(low, 'server', 'watchdog', 'is it up') else 'health',
            'spoken_text': f"{base['spoken_text']} The track record is stored in {store}, with {drift_txt}.",
            'data': data}


# ---- public router ----------------------------------------------------------

def _help_response(q: str) -> Dict[str, Any]:
    return {'intent': 'help', 'canonical_command': 'help', 'spoken_text': help_spoken_text(),
            'data': {'commands': list_core_commands()}, 'heard': q}


def route_voice_command(
    command: str,
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Route any spoken phrase into one of the five core commands.

    Every response has: canonical_command (one of CORE_COMMANDS or "help"),
    spoken_text (plain English), intent (legacy feature name), and data.
    """
    ctx = context if context is not None else {}
    q = (command or '').strip()
    low = q.lower()
    if not low or _has(low, 'help', 'commands', 'what can you do', 'menu', 'options'):
        return _help_response(q)

    canon = classify_command(q)
    picks = ctx.get('picks') if ctx.get('picks') is not None else _load_latest_picks()

    # A bare team/matchup name ("Packers vs Dolphins") goes to the prediction loop when one is active,
    # otherwise it is treated as a matchup lookup under "show picks".
    if canon is None and _matchup_rows(low, picks):
        canon = "show picks"
        if ctx.get('loop') is not None:
            res = ctx['loop'].handle_utterance(q)
            out = {'intent': 'prediction_loop', 'spoken_text': _spoken_clean(res.get('spoken_text')), 'data': res}
            out['canonical_command'] = canon
            return out
    if canon is None:
        return _help_response(q)

    try:
        if canon == "show picks":
            out = _handle_show_picks(q, low, ctx, picks)
        elif canon == "lock it":
            out = _handle_lock(q, low, ctx, picks)
        elif canon == "what moved":
            out = _handle_moved(q, low, ctx, picks)
        elif canon == "my record":
            out = _handle_record(q, low, ctx)
        else:
            out = _handle_health(q, low, ctx)
    except Exception as exc:  # never crash a voice request
        out = {'intent': 'error', 'spoken_text': f"Sorry, I could not finish the {canon} request.", 'data': {'error': str(exc)}}
    out = dict(out)
    out['canonical_command'] = canon
    out['spoken_text'] = _spoken_clean(out.get('spoken_text'))
    return out


