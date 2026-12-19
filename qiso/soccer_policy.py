"""Soccer / EPL Quarantine & Policy Module.

Diagnosis (data/ledger/prospective.db, n=38 settled matches):
  - Candidate win rate: 15/38 (39.5%); QISO baseline: 16/38 (42.1%).
  - Root causes:
      1. 3-way draw under-calibration: actual draw rate was 39.5% (15/38) while models
         predicted 24.7%-25.9% average draw probability.
      2. Argmax winner selection never picked a single draw (0/38).
      3. Excluding draws (n=23), QISO baseline was 16/23 (69.6%).
      4. Tiny sample size (n=38, below prospective_audit's minimum threshold).

Decision: Quarantine soccer from active picks (paper-only) until 3-way draw calibration
is validated on >= 150 settled matches with |pred_draw - actual_draw| <= 0.05.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POLICY_PATH = ROOT / 'config/soccer_policy.json'

DEFAULT_POLICY: Dict[str, Any] = {
    'sport': 'soccer',
    'status': 'quarantined_paper_only',
    'include_in_active_picks': False,
    'reason': '3-way draw under-calibration (25.9% predicted vs 39.5% actual), 0 draw picks via argmax, and tiny sample (n=38).',
    're_enable_criteria': {
        'min_settled_matches': 150,
        'max_draw_calibration_gap': 0.05,
        'beat_market_brier': True,
    },
}


def load_soccer_policy(path: Path = DEFAULT_POLICY_PATH) -> Dict[str, Any]:
    p = Path(path)
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:
            pass
    return dict(DEFAULT_POLICY)


def is_sport_active(sport: str, policy: Dict[str, Any] | None = None) -> bool:
    if (sport or '').lower() != 'soccer':
        return True
    pol = policy if policy is not None else load_soccer_policy()
    return bool(pol.get('include_in_active_picks', False))


def sport_status(sport: str, policy: Dict[str, Any] | None = None) -> str:
    if (sport or '').lower() != 'soccer':
        return 'active'
    pol = policy if policy is not None else load_soccer_policy()
    return 'active' if pol.get('include_in_active_picks', False) else str(pol.get('status', 'quarantined_paper_only'))
