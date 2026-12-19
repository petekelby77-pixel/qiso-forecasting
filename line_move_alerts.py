"""Line-Move Alert System for QISO locked picks.

Compares current DraftKings and Kalshi lines (spread, total, moneyline) against
Peter's locked picks. Triggers an alert whenever a line moves AGAINST a locked pick by:
  - >= 2.0 points on spreads or totals, OR
  - >= 2.0 percentage points on moneylines.

Persists alerts in logs/line_move_alerts.json with acknowledge/dismiss support.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
DEFAULT_ALERTS_PATH = ROOT / 'logs/line_move_alerts.json'


@dataclass(frozen=True)
class AlertConfig:
    spread_threshold_pts: float = 2.0
    total_threshold_pts: float = 2.0
    moneyline_threshold_pct_pts: float = 2.0


def _alert_id(game: str, source: str, market: str, pick: str) -> str:
    raw = f"{game}|{source}|{market}|{pick}".lower()
    return hashlib.sha1(raw.encode('utf-8')).hexdigest()[:12]


def _adverse_move_amount(market: str, pick: str, original_line: float, new_line: float) -> float:
    """Return positive move_amount when line moved AGAINST the locked pick, else <= 0.

    Conventions:
      - spread: pick_line is the spread on our side (e.g. -3.5 or +4.5). Moving against our
        pick means our side got worse / market moved toward the opponent:
        if we locked -3.5 and market is now -1.5, market moved +2.0 pts against our favorite
        (opponent got steam). So adverse_move = new_line - original_line.
      - total: for Over, adverse move is total dropping (original_line - new_line > 0);
        for Under, adverse move is total rising (new_line - original_line > 0).
      - moneyline: original_line & new_line are no-vig fair probabilities in percentage points
        (0-100, e.g. 60.0 -> 57.5 means market probability dropped 2.5 pts against our pick).
        adverse_move = original_line - new_line.
    """
    m = (market or '').lower()
    p = (pick or '').lower()
    orig = float(original_line)
    curr = float(new_line)
    if m == 'spread':
        return round(curr - orig, 3)
    if m == 'total':
        if 'over' in p:
            return round(orig - curr, 3)
        if 'under' in p:
            return round(curr - orig, 3)
        return 0.0
    if m == 'moneyline':
        return round(orig - curr, 3)
    return 0.0


def _spoken_summary(game: str, source: str, market: str, pick: str, orig: float, new: float, move: float) -> str:
    unit = 'percentage points' if market == 'moneyline' else 'points'
    return (
        f"Line alert on {game}: {source} {market} moved {move:.1f} {unit} against your {pick} pick, "
        f"from {orig:g} to {new:g}."
    )


def load_alerts(path: Path = DEFAULT_ALERTS_PATH) -> List[Dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_alerts(alerts: List[Dict[str, Any]], path: Path = DEFAULT_ALERTS_PATH) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(alerts, indent=2), encoding='utf-8')
    return p


def evaluate_line_moves(
    locked_picks: List[Dict[str, Any]],
    current_lines: Dict[str, Dict[str, Any]],
    config: AlertConfig = AlertConfig(),
    alerts_path: Optional[Path] = DEFAULT_ALERTS_PATH,
    now_utc: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Compare locked picks against current_lines and create/update alerts (deduplicated).

    Each locked pick dict has: id/event_id, game, league, market ('spread'|'total'|'moneyline'),
    pick, original_line, and optional source ('DraftKings'|'Kalshi').
    current_lines is keyed by event_id (or game) with keys like:
      {'DraftKings': {'spread': ..., 'total': ..., 'moneyline': ...}, 'Kalshi': {...}}
      or flat {'spread': ..., 'total': ..., 'moneyline': ..., 'source': 'DraftKings'}.
    """
    ts = now_utc or datetime.now(timezone.utc).isoformat()
    existing = load_alerts(alerts_path) if alerts_path is not None else []
    by_id = {a['id']: a for a in existing}
    triggered: List[Dict[str, Any]] = []

    for lp in locked_picks:
        key = str(lp.get('event_id') or lp.get('game', ''))
        cur = current_lines.get(key) or current_lines.get(lp.get('game', ''))
        if not cur:
            continue
        market = str(lp.get('market', 'moneyline')).lower()
        orig = lp.get('original_line')
        if orig is None:
            continue
        thresh = {
            'spread': config.spread_threshold_pts,
            'total': config.total_threshold_pts,
            'moneyline': config.moneyline_threshold_pct_pts,
        }.get(market, 2.0)

        # Support nested by source or flat dict
        source_map = {}
        if any(s in cur for s in ('DraftKings', 'Kalshi')):
            for s in ('DraftKings', 'Kalshi'):
                if isinstance(cur.get(s), dict) and cur[s].get(market) is not None:
                    source_map[s] = cur[s][market]
        elif cur.get(market) is not None:
            source_map[str(cur.get('source', lp.get('source', 'DraftKings')))] = cur[market]

        for source, new_val in source_map.items():
            move = _adverse_move_amount(market, str(lp.get('pick', '')), float(orig), float(new_val))
            if move < thresh:
                continue
            aid = _alert_id(str(lp.get('game', key)), source, market, str(lp.get('pick', '')))
            prev = by_id.get(aid)
            if prev and prev.get('status') in ('acknowledged', 'dismissed') and float(prev.get('new_line', 0)) == float(new_val):
                continue
            alert = {
                'id': aid,
                'game': str(lp.get('game', key)),
                'league': str(lp.get('league', '')).upper(),
                'source': source,
                'market': market,
                'pick': str(lp.get('pick', '')),
                'original_line': float(orig),
                'new_line': float(new_val),
                'move_amount': move,
                'direction': 'moved against pick',
                'spoken_summary': _spoken_summary(str(lp.get('game', key)), source, market, str(lp.get('pick', '')), float(orig), float(new_val), move),
                'created_at': prev['created_at'] if prev else ts,
                'updated_at': ts,
                'status': 'active',
            }
            by_id[aid] = alert
            triggered.append(alert)

    merged = list(by_id.values())
    if alerts_path is not None:
        save_alerts(merged, alerts_path)
    return triggered


def _set_status(alert_id: str, new_status: str, path: Path = DEFAULT_ALERTS_PATH) -> Optional[Dict[str, Any]]:
    alerts = load_alerts(path)
    updated = None
    for a in alerts:
        if a.get('id') == alert_id or alert_id == 'all':
            a['status'] = new_status
            a['updated_at'] = datetime.now(timezone.utc).isoformat()
            updated = a
            if alert_id != 'all':
                break
    if updated is not None:
        save_alerts(alerts, path)
    return updated


def acknowledge_alert(alert_id: str, path: Path = DEFAULT_ALERTS_PATH) -> Optional[Dict[str, Any]]:
    return _set_status(alert_id, 'acknowledged', path)


def dismiss_alert(alert_id: str, path: Path = DEFAULT_ALERTS_PATH) -> Optional[Dict[str, Any]]:
    return _set_status(alert_id, 'dismissed', path)


def active_alerts(path: Path = DEFAULT_ALERTS_PATH) -> List[Dict[str, Any]]:
    return [a for a in load_alerts(path) if a.get('status') == 'active']
