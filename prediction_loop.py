"""Voice-First Interactive Prediction Loop for QISO.

Zero-screen stateful loop:
  1. Peter speaks a matchup ("Packers vs Dolphins", "Raiders Broncos").
  2. If ambiguous (multiple matching games), asks AT MOST ONE short clarifying question
     and holds pending candidates in session state.
  3. Once matched, responds in ONE crisp spoken breath: pick, number (line/odds/tier),
     and short plain-English reason, ending with "Lock or skip?".
  4. "lock" persists to logs/locked_picks.json (with pick-time line for CLV & bankroll stake);
     "skip" records the skip and confirms in one short sentence.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from qiso.bankroll_manager import BankrollManager

ROOT = Path(__file__).resolve().parent
DEFAULT_LOCKED_PATH = ROOT / 'logs/locked_picks.json'


def _norm(text: str) -> str:
    return re.sub(r'[^a-z0-9 ]+', ' ', (text or '').lower()).strip()


def _load_locked(path: Path) -> List[Dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_locked(rows: List[Dict[str, Any]], path: Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rows, indent=2), encoding='utf-8')


class PredictionLoop:
    def __init__(
        self,
        slate: List[Dict[str, Any]],
        locked_path: Path = DEFAULT_LOCKED_PATH,
        bankroll_manager: Optional[BankrollManager] = None,
    ):
        self.slate = slate
        self.locked_path = Path(locked_path)
        self.bankroll = bankroll_manager or BankrollManager(log_path=None)
        self.pending_candidates: List[Dict[str, Any]] = []
        self.current_pick: Optional[Dict[str, Any]] = None

    def _find_matches(self, query: str) -> List[Dict[str, Any]]:
        q = _norm(query)
        tokens = [t for t in q.split() if t not in ('vs', 'versus', 'at', 'the', 'and', 'game', 'matchup', 'pick', 'for')]
        if not tokens:
            return []
        exact_two = []
        single = []
        for g in self.slate:
            hay = _norm(f"{g.get('league', '')} {g.get('away', '')} {g.get('home', '')} {g.get('game', '')}")
            hits = sum(1 for t in tokens if len(t) >= 3 and t in hay)
            if hits >= 2:
                exact_two.append(g)
            elif hits == 1:
                single.append(g)
        return exact_two if exact_two else single

    def _one_breath_pitch(self, g: Dict[str, Any]) -> str:
        pick = g.get('pick', 'TBD')
        line = g.get('line_display') or g.get('odds_display') or ''
        tier = g.get('confidence', 'Tier B')
        reason = g.get('reason', 'model favors this side on form and matchup')
        num_part = f" at {line}" if line else ""
        return f"Take {pick}{num_part}, {tier} — {reason}. Lock or skip?"

    def handle_utterance(self, utterance: str) -> Dict[str, Any]:
        u = _norm(utterance)

        # Handle lock / skip if we have an active pitch
        if self.current_pick is not None:
            if any(w in u.split() for w in ('lock', 'yes', 'bet', 'confirm')):
                g = self.current_pick
                dec = self.bankroll.size_bet(
                    game=g.get('game', f"{g.get('away', '')} @ {g.get('home', '')}"),
                    pick=g.get('pick', ''),
                    model_prob=g.get('model_prob'),
                    market_prob=g.get('market_prob'),
                    odds=g.get('odds'),
                    confidence=g.get('confidence', 'Med'),
                )
                entry = {
                    'locked_at_utc': datetime.now(timezone.utc).isoformat(),
                    'event_id': str(g.get('event_id', '')),
                    'league': str(g.get('league', '')).upper(),
                    'game': g.get('game', f"{g.get('away', '')} @ {g.get('home', '')}"),
                    'pick': g.get('pick', ''),
                    'market': g.get('market', 'moneyline'),
                    'original_line': g.get('original_line', g.get('odds')),
                    'pick_no_vig_prob': g.get('market_prob'),
                    'confidence': g.get('confidence', 'Med'),
                    'suggested_stake': dec.stake,
                    'status': 'locked',
                }
                rows = _load_locked(self.locked_path)
                rows.append(entry)
                _save_locked(rows, self.locked_path)
                self.current_pick = None
                stake_txt = f" with a ${dec.stake:.0f} suggested stake" if dec.stake > 0 else ""
                return {
                    'state': 'locked',
                    'spoken_text': f"Locked {entry['pick']} in {entry['game']}{stake_txt}.",
                    'record': entry,
                }
            if any(w in u.split() for w in ('skip', 'pass', 'no', 'cancel')):
                g = self.current_pick
                entry = {
                    'locked_at_utc': datetime.now(timezone.utc).isoformat(),
                    'event_id': str(g.get('event_id', '')),
                    'league': str(g.get('league', '')).upper(),
                    'game': g.get('game', ''),
                    'pick': g.get('pick', ''),
                    'status': 'skipped',
                }
                rows = _load_locked(self.locked_path)
                rows.append(entry)
                _save_locked(rows, self.locked_path)
                self.current_pick = None
                return {
                    'state': 'skipped',
                    'spoken_text': f"Skipped {entry['game']}. Ready for your next matchup.",
                    'record': entry,
                }

        # Resolve pending clarification (at most one clarifying question!)
        if self.pending_candidates:
            chosen = None
            for idx, c in enumerate(self.pending_candidates, 1):
                hay = _norm(f"{idx} {c.get('league', '')} {c.get('game', '')} {c.get('away', '')} {c.get('home', '')}")
                if any(tok in hay for tok in u.split() if len(tok) >= 2) or (str(idx) in u.split()):
                    chosen = c
                    break
            if chosen is None:
                chosen = self.pending_candidates[0]
            self.pending_candidates = []
            self.current_pick = chosen
            return {
                'state': 'pitched',
                'spoken_text': self._one_breath_pitch(chosen),
                'pick': chosen,
            }

        matches = self._find_matches(utterance)
        if not matches:
            return {
                'state': 'not_found',
                'spoken_text': "I couldn't find that matchup on today's slate. Try saying the team name and league.",
            }
        if len(matches) == 1:
            self.current_pick = matches[0]
            return {
                'state': 'pitched',
                'spoken_text': self._one_breath_pitch(matches[0]),
                'pick': matches[0],
            }

        # Ambiguous: ask AT MOST ONE short clarifying question
        self.pending_candidates = matches[:3]
        opts = " or ".join(f"{c.get('league', '').upper()} {c.get('game', '')}" for c in self.pending_candidates[:2])
        return {
            'state': 'clarify',
            'spoken_text': f"Did you mean {opts}?",
            'candidates': self.pending_candidates,
        }
