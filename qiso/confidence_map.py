"""QISO league-by-league confidence map.

Each league gets its own rules for when QISO speaks up and when it stays quiet,
based on the settled prospective track record in ``data/ledger/prospective.db``.

Settled grading: for every forecast that has a settlement, QISO's pick is the side
with the higher model probability (home vs away; for soccer a draw outcome never
matches, so draws count as misses). Wins / losses / sample / win rate are stored
per league in ``config/confidence_map.json``.

Tier rules (applied to the settled record):
  quiet      - league is quarantined (soccer policy) or settled win rate < 50%
  aggressive - settled win rate >= 70% and at least 75 settled games
  standard   - settled win rate >= 62%
  selective  - everything else (positive but modest record)

Speak-up threshold: the lowest model-probability cutoff (checked in 0.05 steps
from 0.55 to 0.75) at which the league's settled picks at or above the cutoff won
at least a tier target: aggressive 70%, standard 65%, selective 70% (a weaker
league has to be more sure before QISO speaks). If no cutoff reaches the target,
the cutoff with the best settled win rate (min 10 picks) is used.
Quiet leagues never speak up.

Edge gate: aggressive leagues have no minimum edge, because in the settled record
CBB/CFB picks where the model disagreed with the market won less often (CBB 66.1%
vs 76.7%). Standard leagues need >= 2 pts edge and selective >= 3 pts.

For tracking / entertainment only, not betting advice.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / 'data' / 'ledger' / 'prospective.db'
DEFAULT_MAP_PATH = ROOT / 'config' / 'confidence_map.json'
SOCCER_POLICY_PATH = ROOT / 'config' / 'soccer_policy.json'
DAILY_PICKS_DIR = ROOT.parent / 'predictions'

LEAGUES = ('NFL', 'NBA', 'CFB', 'CBB', 'NHL', 'SOCCER')

ALIASES = {
    'nfl': 'NFL', 'football': 'NFL',
    'nba': 'NBA', 'basketball': 'NBA',
    'cfb': 'CFB', 'ncaaf': 'CFB', 'college football': 'CFB', 'college_football': 'CFB',
    'cbb': 'CBB', 'ncaab': 'CBB', 'ncaamb': 'CBB', 'college basketball': 'CBB',
    'college_basketball': 'CBB',
    'nhl': 'NHL', 'hockey': 'NHL',
    'soccer': 'SOCCER', 'epl': 'SOCCER', 'eng.1': 'SOCCER', 'premier league': 'SOCCER',
    'premier_league': 'SOCCER', 'mls': 'SOCCER',
}

TIER_SETTINGS = {
    'aggressive': {'min_edge_pct': None, 'max_daily_picks': 8, 'max_daily_alerts': 6, 'stake_multiplier': 1.0},
    'standard':   {'min_edge_pct': 2.0, 'max_daily_picks': 4, 'max_daily_alerts': 3, 'stake_multiplier': 0.6},
    'selective':  {'min_edge_pct': 3.0, 'max_daily_picks': 2, 'max_daily_alerts': 1, 'stake_multiplier': 0.35},
    'quiet':      {'min_edge_pct': None, 'max_daily_picks': 0, 'max_daily_alerts': 0, 'stake_multiplier': 0.0},
}

CUTOFFS = (0.55, 0.60, 0.65, 0.70, 0.75)
TIER_TARGET = {'aggressive': 0.70, 'standard': 0.65, 'selective': 0.70}

# Fallback used only when neither the saved config nor the ledger is readable.
FALLBACK_TIERS = {'CBB': 'aggressive', 'CFB': 'aggressive', 'NFL': 'standard',
                  'NBA': 'standard', 'NHL': 'selective', 'SOCCER': 'quiet'}


def normalize_league(sport: Any) -> Optional[str]:
    """Map aliases (epl, soccer, ncaab, cbb, ncaaf, cfb, ...) to a canonical league."""
    if sport is None:
        return None
    s = str(sport).strip().lower()
    if not s:
        return None
    if s in ALIASES:
        return ALIASES[s]
    up = s.upper()
    return up if up in LEAGUES else None


# ---------------------------------------------------------------- empirical data

def _pick(p: List[float]) -> Tuple[int, float]:
    i = 0 if p[0] >= p[-1] else len(p) - 1
    two = p[0] + p[-1]
    return i, (p[i] / two if two > 0 else 0.0)


def settled_rows(db_path: Path = DEFAULT_DB) -> Dict[str, List[Tuple[float, int]]]:
    """Return {league: [(model_prob_of_pick, won), ...]} for settled forecasts."""
    conn = sqlite3.connect(f'file:{Path(db_path)}?mode=ro', uri=True)
    try:
        rows = conn.execute(
            'SELECT f.sport, f.p, s.outcome FROM forecasts f '
            'JOIN settlements s ON f.sport = s.sport AND f.event = s.event'
        ).fetchall()
    finally:
        conn.close()
    out: Dict[str, List[Tuple[float, int]]] = {lg: [] for lg in LEAGUES}
    for sport, p, outcome in rows:
        lg = normalize_league(sport)
        if lg is None:
            continue
        probs = json.loads(p)
        i, mp = _pick(probs)
        out[lg].append((mp, int(i == outcome)))
    return out


def _daily_picks_records(daily_dir: Path = DAILY_PICKS_DIR) -> Dict[str, Dict[str, Dict[str, int]]]:
    """Supplementary: graded daily picks CSVs (winner and over/under) per league."""
    import csv
    res: Dict[str, Dict[str, Dict[str, int]]] = {}
    if not Path(daily_dir).is_dir():
        return res
    for f in sorted(Path(daily_dir).glob('picks-*.csv')):
        try:
            with open(f, newline='', encoding='utf-8') as fh:
                for r in csv.DictReader(fh):
                    lg = normalize_league(r.get('league'))
                    if lg is None:
                        continue
                    for mk, col in (('winner', 'winner_result'), ('over_under', 'ou_result')):
                        v = (r.get(col) or '').strip().lower()
                        if v in ('won', 'lost', 'push'):
                            d = res.setdefault(lg, {}).setdefault(mk, {'won': 0, 'lost': 0, 'push': 0})
                            d[v] += 1
        except Exception:
            continue
    return res


def _soccer_policy() -> Dict[str, Any]:
    try:
        from qiso.soccer_policy import load_soccer_policy
        return load_soccer_policy(SOCCER_POLICY_PATH)
    except Exception:
        try:
            return json.loads(SOCCER_POLICY_PATH.read_text())
        except Exception:
            return {'status': 'quarantined_paper_only', 'include_in_active_picks': False}


def _assign_tier(lg: str, wr: Optional[float], n: int, soccer_quarantined: bool) -> str:
    if lg == 'SOCCER' and soccer_quarantined:
        return 'quiet'
    if n == 0 or wr is None:
        return FALLBACK_TIERS.get(lg, 'selective')
    if wr < 0.50:
        return 'quiet'
    if wr >= 0.70 and n >= 75:
        return 'aggressive'
    if wr >= 0.62:
        return 'standard'
    return 'selective'


def _speak_up_threshold(rows: List[Tuple[float, int]], tier: str = 'standard') -> Tuple[float, Dict[str, Any]]:
    curve: Dict[str, Any] = {}
    target = TIER_TARGET.get(tier, 0.65)
    chosen = None
    best = None
    for c in CUTOFFS:
        sub = [w for mp, w in rows if mp >= c]
        wr = (sum(sub) / len(sub)) if sub else None
        curve[f'{c:.2f}'] = {'n': len(sub), 'win_rate': round(wr, 4) if wr is not None else None}
        if wr is not None and len(sub) >= 10:
            if chosen is None and wr >= target:
                chosen = c
            if best is None or wr > best[1]:
                best = (c, wr)
    if chosen is None:
        chosen = best[0] if best else CUTOFFS[-1]
    return chosen, curve


def _pct(x: Optional[float]) -> str:
    return 'n/a' if x is None else f'{100 * x:.1f}%'


def _rule(lg: str, tier: str, w: int, l: int, n: int, wr: Optional[float], thr: Optional[float],
          s: Dict[str, Any]) -> str:
    name = {'SOCCER': 'Soccer/EPL', 'CBB': 'College basketball', 'CFB': 'College football'}.get(lg, lg)
    rec = f'{w}-{l} ({_pct(wr)}) over {n} settled games'
    if tier == 'quiet':
        return (f'{name} stays quiet: it went {rec} and is paper-only, so QISO logs its picks '
                f'but does not surface them or send alerts.')
    verb = {'aggressive': 'speaks up often', 'standard': 'speaks up normally',
            'selective': 'only speaks up selectively'}[tier]
    return (f'{name} {verb}: it went {rec}, so QISO surfaces a pick only when the model gives it at '
            f'least {thr * 100:.0f}% to win, at most {s["max_daily_picks"]} picks and '
            f'{s["max_daily_alerts"]} alert' + ('' if s['max_daily_alerts'] == 1 else 's') + ' a day.')


def build_confidence_map_from_ledger(db_path: Path = DEFAULT_DB,
                                     output_path: Optional[Path] = DEFAULT_MAP_PATH,
                                     daily_dir: Path = DAILY_PICKS_DIR) -> Dict[str, Any]:
    """Recompute the league map from settled ledger data and persist it."""
    data = settled_rows(db_path)
    spol = _soccer_policy()
    soccer_q = not bool(spol.get('include_in_active_picks', False))
    daily = _daily_picks_records(daily_dir)
    leagues: Dict[str, Any] = {}
    for lg in LEAGUES:
        rows = data.get(lg, [])
        n = len(rows)
        w = sum(x[1] for x in rows)
        l = n - w
        wr = (w / n) if n else None
        tier = _assign_tier(lg, wr, n, soccer_q)
        thr, curve = _speak_up_threshold(rows, tier)
        s = dict(TIER_SETTINGS[tier])
        thr_out = None if tier == 'quiet' else thr
        entry: Dict[str, Any] = {
            'league': lg,
            'settled_wins': w,
            'settled_losses': l,
            'settled_n': n,
            'empirical_win_rate': round(wr, 4) if wr is not None else None,
            'tier': tier,
            'min_model_prob': thr_out,
            'min_edge_pct': s['min_edge_pct'],
            'max_daily_picks': s['max_daily_picks'],
            'max_daily_alerts': s['max_daily_alerts'],
            'stake_multiplier': s['stake_multiplier'],
            'paper_only': tier == 'quiet',
            'threshold_curve': curve,
        }
        if lg in daily:
            entry['daily_picks_csv_record'] = daily[lg]
        if lg == 'SOCCER':
            entry['soccer_policy_status'] = spol.get('status', 'quarantined_paper_only')
        entry['plain_english_rule'] = _rule(lg, tier, w, l, n, wr, thr_out, s)
        leagues[lg] = entry
    result = {
        'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'source': 'data/ledger/prospective.db (forecasts joined to settlements; pick = higher model probability)',
        'note': 'Win rate is how often the model picked the winner, not profit against the spread. '
                'For tracking and entertainment only, not betting advice.',
        'tier_rules': {
            'quiet': 'quarantined or settled win rate < 50%',
            'aggressive': 'settled win rate >= 70% with >= 75 settled games',
            'standard': 'settled win rate >= 62%',
            'selective': 'settled win rate between 50% and 62%',
        },
        'speak_up_rule': 'lowest model-probability cutoff (0.55..0.75 step 0.05) where settled picks '
                         'at or above it met the tier target win rate (aggressive 70%, standard 65%, '
                         'selective 70%; min 10 picks); otherwise the best cutoff',
        'edge_note': 'edge_pct = model probability minus market implied probability, in percentage points. '
                     'Aggressive leagues require no edge: in settled CBB/CFB, picks where the model '
                     'disagreed with the market won less often.',
        'aliases': ALIASES,
        'leagues': leagues,
    }
    if output_path is not None:
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return result


def _fallback_map() -> Dict[str, Any]:
    leagues = {}
    for lg in LEAGUES:
        tier = FALLBACK_TIERS[lg]
        s = TIER_SETTINGS[tier]
        leagues[lg] = {'league': lg, 'tier': tier, 'min_model_prob': None if tier == 'quiet' else 0.60,
                       **s, 'paper_only': tier == 'quiet', 'settled_wins': None, 'settled_losses': None,
                       'settled_n': None, 'empirical_win_rate': None,
                       'plain_english_rule': f'{lg}: fallback {tier} policy (no saved map or ledger).'}
    return {'source': 'fallback', 'leagues': leagues}


def load_confidence_map(path: Path = DEFAULT_MAP_PATH, db_path: Path = DEFAULT_DB) -> Dict[str, Any]:
    p = Path(path)
    if p.exists():
        try:
            m = json.loads(p.read_text(encoding='utf-8'))
            if m.get('leagues'):
                return m
        except Exception:
            pass
    if Path(db_path).exists():
        try:
            return build_confidence_map_from_ledger(db_path, output_path=None)
        except Exception:
            pass
    return _fallback_map()


def get_league_policy(sport: Any, cmap: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    lg = normalize_league(sport)
    m = cmap if cmap is not None else load_confidence_map()
    if lg is None or lg not in m.get('leagues', {}):
        s = TIER_SETTINGS['selective']
        return {'league': lg or str(sport), 'known': False, 'tier': 'selective', 'min_model_prob': 0.65,
                **s, 'paper_only': False,
                'plain_english_rule': 'Unknown league: QISO stays cautious and only speaks on strong picks.'}
    pol = dict(m['leagues'][lg])
    pol['known'] = True
    return pol


# ---------------------------------------------------------------- decisions

def _num(v: Any) -> Optional[float]:
    if v is None or v == '':
        return None
    try:
        return float(str(v).replace('%', '').strip())
    except Exception:
        return None


def _model_prob(pick: Dict[str, Any]) -> Optional[float]:
    for k in ('model_prob', 'model_probability', 'prob', 'probability', 'confidence_prob', 'p_model'):
        v = _num(pick.get(k))
        if v is not None:
            return v / 100.0 if v > 1.0 else v
    label = str(pick.get('confidence') or pick.get('confidence_label') or pick.get('winner_conf') or '').strip().lower()
    return {'high': 0.75, 'med': 0.62, 'medium': 0.62, 'low': 0.52}.get(label)


def _edge_pct(pick: Dict[str, Any]) -> Optional[float]:
    for k in ('edge_pct', 'edge'):
        v = _num(pick.get(k))
        if v is not None:
            return v * 100.0 if abs(v) <= 1.0 and k == 'edge' else v
    mp = _model_prob(pick)
    mk = None
    for k in ('market_prob', 'market_implied_prob', 'implied_prob'):
        mk = _num(pick.get(k))
        if mk is not None:
            mk = mk / 100.0 if mk > 1.0 else mk
            break
    if mp is not None and mk is not None:
        return (mp - mk) * 100.0
    return None


def _sport_of(pick: Dict[str, Any]) -> Any:
    for k in ('sport', 'league', 'league_name'):
        if pick.get(k):
            return pick.get(k)
    return None


def should_surface_pick(pick: Dict[str, Any], cmap: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
    """Decide whether QISO speaks up about this pick. Returns (surface, plain-English reason)."""
    pol = get_league_policy(_sport_of(pick), cmap)
    lg = pol['league']
    if pol['tier'] == 'quiet' or pol.get('paper_only'):
        return False, f'{lg} is quiet/paper-only ({pol.get("soccer_policy_status", "weak settled record")}); QISO stays quiet.'
    mp = _model_prob(pick)
    thr = pol.get('min_model_prob')
    if mp is None:
        return False, f'{lg}: no model probability or confidence label given, so QISO stays quiet.'
    if thr is not None and mp < thr - 1e-9:
        return False, (f'{lg}: model gives {mp * 100:.0f}%, below the {lg} speak-up line of '
                       f'{thr * 100:.0f}%; QISO stays quiet.')
    edge = _edge_pct(pick)
    min_edge = pol.get('min_edge_pct')
    if edge is not None and min_edge is not None and edge < min_edge - 1e-9:
        return False, (f'{lg}: edge over the market is {edge:.1f} points, below the {lg} minimum of '
                       f'{min_edge:.1f}; QISO stays quiet.')
    extra = f', edge {edge:.1f} pts' if edge is not None else ''
    return True, f'{lg} ({pol["tier"]}): model gives {mp * 100:.0f}%{extra}; clears the {lg} bar, QISO speaks up.'


def _rank_key(p: Dict[str, Any]) -> Tuple[float, float]:
    return (_model_prob(p) or 0.0, _edge_pct(p) or 0.0)


def filter_picks_by_confidence_map(picks: Iterable[Dict[str, Any]],
                                  cmap: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Split picks into surfaced and quieted, applying league rules and per-league daily caps."""
    m = cmap if cmap is not None else load_confidence_map()
    candidates: Dict[str, List[Tuple[int, Dict[str, Any], str]]] = {}
    quieted: List[Dict[str, Any]] = []
    for idx, pick in enumerate(picks):
        ok, reason = should_surface_pick(pick, m)
        if ok:
            lg = get_league_policy(_sport_of(pick), m)['league']
            candidates.setdefault(lg, []).append((idx, pick, reason))
        else:
            quieted.append({**pick, 'confidence_map_reason': reason})
    surfaced: List[Dict[str, Any]] = []
    for lg, items in candidates.items():
        cap = int(get_league_policy(lg, m).get('max_daily_picks') or 0)
        ordered = sorted(items, key=lambda t: _rank_key(t[1]), reverse=True)
        for rank, (idx, pick, reason) in enumerate(ordered):
            if rank < cap:
                surfaced.append({**pick, 'confidence_map_reason': reason, '_order': idx})
            else:
                quieted.append({**pick, 'confidence_map_reason':
                                f'{lg}: clears the bar, but {lg} already has its daily limit of {cap} picks; held back.'})
    surfaced.sort(key=lambda p: p.pop('_order'))
    return {'surfaced': surfaced, 'quieted': quieted,
            'counts': {'surfaced': len(surfaced), 'quieted': len(quieted)}}


def should_emit_alert(alert: Dict[str, Any], sent_today_by_league: Optional[Dict[str, int]] = None,
                      cmap: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
    """Enforce quiet-league suppression and per-league daily alert caps."""
    m = cmap if cmap is not None else load_confidence_map()
    pol = get_league_policy(_sport_of(alert), m)
    lg = pol['league']
    cap = int(pol.get('max_daily_alerts') or 0)
    if pol['tier'] == 'quiet' or cap <= 0:
        return False, f'{lg} alerts are off (quiet/paper-only league); no alert sent.'
    sent = 0
    for k, v in (sent_today_by_league or {}).items():
        if normalize_league(k) == lg or k == lg:
            sent += int(v or 0)
    if sent >= cap:
        return False, f'{lg} already sent {sent} of its {cap} alerts today; alert held.'
    if any(k in alert for k in ('model_prob', 'model_probability', 'prob', 'probability', 'confidence',
                                'confidence_label', 'winner_conf')):
        ok, reason = should_surface_pick(alert, m)
        if not ok:
            return False, reason
    return True, f'{lg}: alert {sent + 1} of {cap} allowed today; alert sent.'


# ---------------------------------------------------------------- CLI

def format_plain_english(m: Dict[str, Any]) -> str:
    lines = ['QISO league confidence map (settled track record; tracking/entertainment only)', '']
    lines.append(f'{"League":7} {"Record":>10} {"Win%":>6}  {"Tier":10} {"Speak-up":>8} {"Picks/day":>9} {"Alerts/day":>10}')
    for lg in LEAGUES:
        e = m['leagues'].get(lg)
        if not e:
            continue
        rec = f'{e.get("settled_wins")}-{e.get("settled_losses")}'
        thr = 'never' if e.get('min_model_prob') is None else f'{e["min_model_prob"] * 100:.0f}%'
        lines.append(f'{lg:7} {rec:>10} {_pct(e.get("empirical_win_rate")):>6}  {e["tier"]:10} {thr:>8} '
                     f'{e["max_daily_picks"]:>9} {e["max_daily_alerts"]:>10}')
    lines.append('')
    for lg in LEAGUES:
        e = m['leagues'].get(lg)
        if e:
            lines.append('- ' + e['plain_english_rule'])
    return '\n'.join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description='Show/refresh the QISO league confidence map.')
    ap.add_argument('--db', default=str(DEFAULT_DB))
    ap.add_argument('--out', default=str(DEFAULT_MAP_PATH))
    ap.add_argument('--no-refresh', action='store_true', help='print the saved map without recomputing')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    if a.no_refresh:
        m = load_confidence_map(Path(a.out), Path(a.db))
    else:
        m = build_confidence_map_from_ledger(Path(a.db), Path(a.out))
    print(json.dumps(m, indent=2) if a.json else format_plain_english(m))
    return 0


if __name__ == '__main__':
    sys.exit(main())
