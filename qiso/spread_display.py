"""Spread display helpers for the QISO dashboard (/, /daily, /api/first-screen).

The daily picks CSV stores ``market_home_spread`` from the HOME team's perspective
(negative = home favoured).  These helpers flip the sign when the pick is the away team so
the label always shows the picked side's own spread, e.g. ``Buffalo Bills -3``.

``spread_signal_status`` is data-driven from config/line_shop_calibration.json (the same
file that drives the zero-signal line-shop alert mute):
  * ``active``      - the league's calibrated spread slope is > 0 (NHL spreads today)
  * ``market_only`` - zero-signal league (slope <= 0 or not calibrated): the spread is shown
                      as the market line only, never as a QISO spread signal.
"""
from __future__ import annotations

import html
import json
import math
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parent.parent
CALIBRATION_PATH = ROOT / 'config' / 'line_shop_calibration.json'

MISSING = '—'
ACTIVE_LABEL = 'Active signal'
MARKET_ONLY_LABEL = 'Market line'


def _num(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _txt(v: Any) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ''
    return str(v).strip()


def _load_calibration(path: Path = CALIBRATION_PATH) -> Optional[dict]:
    try:
        from qiso.line_shopper import load_calibration  # reuse cached loader, no behaviour change
        return load_calibration(path)
    except Exception:  # noqa: BLE001
        try:
            return json.loads(Path(path).read_text())
        except Exception:  # noqa: BLE001
            return None


def spread_signal_status(sport: Any, calibration: Optional[dict] = None,
                         calibration_path: Path = CALIBRATION_PATH) -> str:
    cal = calibration if calibration is not None else _load_calibration(calibration_path)
    try:
        mk = ((cal or {}).get('markets') or {}).get('spread') or {}
        prm = (mk.get('sports') or {}).get(_txt(sport).lower())
        if prm is not None and float(prm.get('slope', 0.0)) > 0.0:
            return 'active'
    except Exception:  # noqa: BLE001
        pass
    return 'market_only'


def spread_status_label(status: str) -> str:
    return ACTIVE_LABEL if status == 'active' else MARKET_ONLY_LABEL


def format_spread(v: Optional[float]) -> str:
    if v is None:
        return MISSING
    if abs(v) < 1e-9:
        return 'PK'
    s = f"{abs(v):.1f}".rstrip('0').rstrip('.')
    return ('+' if v > 0 else '-') + s


def pick_side(row: Dict[str, Any]) -> Optional[str]:
    pick = _txt(row.get('pick')).lower()
    if not pick:
        return None
    if pick == _txt(row.get('home')).lower():
        return 'home'
    if pick == _txt(row.get('away')).lower():
        return 'away'
    return None


def spread_fields(row: Dict[str, Any], calibration: Optional[dict] = None) -> Dict[str, Any]:
    """Structured spread fields for one pick row."""
    sport = row.get('sport') or row.get('league')
    mkt_home = _num(row.get('market_home_spread'))
    model_home = _num(row.get('model_home_spread'))
    side = pick_side(row)
    pick_spread: Optional[float] = None
    if mkt_home is not None and side is not None:
        pick_spread = mkt_home if side == 'home' else -mkt_home
        if pick_spread == 0:
            pick_spread = 0.0
    pick_name = _txt(row.get('pick'))
    if pick_spread is not None:
        label = f"{pick_name} {format_spread(pick_spread)}".strip()
    else:
        label = MISSING
    status = spread_signal_status(sport, calibration)
    return {
        'market_spread': mkt_home,
        'market_home_spread': mkt_home,
        'model_home_spread': model_home,
        'pick_side': side,
        'pick_spread': pick_spread,
        'pick_spread_label': label,
        'spread_signal_status': status,
        'spread_signal_label': spread_status_label(status),
    }


def spread_badge_html(fields: Dict[str, Any], extra_class: str = '') -> str:
    status = fields.get('spread_signal_status', 'market_only')
    cls = 'spread-badge active' if status == 'active' else 'spread-badge market'
    if extra_class:
        cls += ' ' + extra_class
    return (f'<span class="{cls}" data-spread-status="{html.escape(status)}">'
            f'{html.escape(spread_status_label(status))}</span>')


def spread_row_html(row: Dict[str, Any], tag: str = 'div', css: str = 'spread-row',
                   calibration: Optional[dict] = None) -> str:
    f = spread_fields(row, calibration)
    return (f'<{tag} class="{css}"><span class="spread-key">Spread:</span> '
            f'<strong class="spread-pick">{html.escape(f["pick_spread_label"])}</strong> '
            f'{spread_badge_html(f)}</{tag}>')


SPREAD_CSS = (
    '.spread-row,.spread-subrow{margin-top:4px;font-size:.95rem;color:var(--muted,#cbd5e1)}'
    '.spread-row .spread-pick,.spread-subrow .spread-pick{color:var(--text,#f8fafc)}'
    '.spread-key{margin-right:4px}'
    '.spread-badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:.76rem;'
    'font-weight:700;margin-left:6px;vertical-align:middle}'
    '.spread-badge.active{background:#064e3b;color:#a7f3d0}'
    '.spread-badge.market{background:#334155;color:#cbd5e1}'
)
