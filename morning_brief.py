"""Morning Audio Brief Generator & Logger for QISO.

Builds a crisp, plain-English spoken summary (zero markdown, zero tables, zero bullet
symbols, natural sentences ready for a voice memo) covering:
  1. Yesterday's results (overall W-L, winners vs totals, high-confidence picks, season record)
  2. Significant overnight line movements & flagged Kalshi-vs-DraftKings splits
  3. QISO web server status & watchdog restart count
  4. Today's slate highlights

Logs each generated brief's timestamp, delivery status, and spoken text to
logs/morning_briefs.jsonl.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import pandas as pd

from qiso_watchdog import DEFAULT_EVENTS, DEFAULT_PORT, default_health_check, read_watchdog_stats

ROOT = Path(__file__).resolve().parent
PT = ZoneInfo('America/Los_Angeles')
DEFAULT_BRIEF_LOG = ROOT / 'logs/morning_briefs.jsonl'
MARKDOWN_RE = re.compile(r'[*_#~|' + chr(96) + r']|^\s*[-+]\s', re.MULTILINE)


def sanitize_spoken_text(text: str) -> str:
    """Strip any stray markdown characters and collapse whitespace into clean spoken prose."""
    cleaned = MARKDOWN_RE.sub('', text)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned


def build_morning_brief(
    yesterday: Optional[Dict[str, Any]] = None,
    season: Optional[Dict[str, Any]] = None,
    splits: Optional[List[Dict[str, Any]]] = None,
    line_moves: Optional[List[Dict[str, Any]]] = None,
    server_status: Optional[Dict[str, Any]] = None,
    today_slate: Optional[List[Dict[str, Any]]] = None,
    as_of_pt: Optional[str] = None,
) -> str:
    """Assemble a plain-English spoken morning brief ready for voice memo synthesis."""
    date_label = as_of_pt or datetime.now(PT).strftime('%A, %B %-d')
    parts: List[str] = [f"Good morning Peter, here is your QISO sports brief for {date_label}."]

    if yesterday:
        w = yesterday.get('overall_wins', 0)
        l = yesterday.get('overall_losses', 0)
        ww = yesterday.get('winner_wins', 0)
        wl = yesterday.get('winner_losses', 0)
        ow = yesterday.get('ou_wins', 0)
        ol = yesterday.get('ou_losses', 0)
        s = f"Yesterday finished {w} and {l} overall, with {ww} and {wl} on straight-up winners and {ow} and {ol} on totals."
        hc_w = yesterday.get('high_conf_wins')
        hc_l = yesterday.get('high_conf_losses')
        if hc_w is not None and hc_l is not None and (hc_w + hc_l) > 0:
            s += f" High-confidence picks went {hc_w} and {hc_l}."
        parts.append(s)
    else:
        parts.append("No newly graded games were recorded from yesterday.")

    if season:
        sw = season.get('wins', 0)
        sl = season.get('losses', 0)
        tot = sw + sl
        pct = f"{100.0 * sw / tot:.1f} percent" if tot > 0 else "zero percent"
        parts.append(f"Your updated season record stands at {sw} and {sl}, or {pct}.")

    flagged_splits = [sp for sp in (splits or []) if sp.get('flagged')]
    if flagged_splits:
        top = sorted(flagged_splits, key=lambda x: abs(float(x.get('abs_gap_pts', 0))), reverse=True)[:2]
        descs = [
            f"{sp.get('game', sp.get('event_id', 'a matchup'))} at {float(sp.get('abs_gap_pts', 0)):.1f} percentage points"
            for sp in top
        ]
        parts.append(
            f"We flagged {len(flagged_splits)} DraftKings versus Kalshi market split{'s' if len(flagged_splits) != 1 else ''} of two points or more, led by "
            + " and ".join(descs) + "."
        )
    else:
        parts.append("There are no DraftKings versus Kalshi splits of two percentage points or more right now.")

    if line_moves:
        top_mv = line_moves[0]
        parts.append(
            f"The biggest overnight line move is {top_mv.get('game', 'a game')}, shifting {top_mv.get('move_desc', 'noticeably')}."
        )

    if server_status:
        up = bool(server_status.get('healthy', False))
        restarts = int(server_status.get('total_restarts', 0))
        port = server_status.get('port', DEFAULT_PORT)
        state_word = "online and healthy" if up else "currently down and needs attention"
        parts.append(
            f"The QISO web server on port {port} is {state_word}, with {restarts} watchdog restart{'s' if restarts != 1 else ''} logged."
        )

    slate = today_slate or []
    if slate:
        top_games = slate[:3]
        labels = [
            f"{g.get('sport', '').upper()} {g.get('game', '')} picking {g.get('pick', 'TBD')}"
            for g in top_games
        ]
        parts.append(
            f"Today's slate has {len(slate)} active games, highlighted by " + ", ".join(labels) + "."
        )
    else:
        parts.append("Today's active pick slate has not been published yet.")

    return sanitize_spoken_text(" ".join(parts))


def log_morning_brief(
    spoken_text: str,
    delivery_status: str = 'generated',
    log_path: Path = DEFAULT_BRIEF_LOG,
    metadata: Optional[Dict[str, Any]] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    dt = now_utc or datetime.now(timezone.utc)
    entry = {
        'timestamp_utc': dt.isoformat(),
        'timestamp_pt': dt.astimezone(PT).strftime('%Y-%m-%d %H:%M:%S %Z'),
        'delivery_status': delivery_status,
        'spoken_text': sanitize_spoken_text(spoken_text),
        'word_count': len(sanitize_spoken_text(spoken_text).split()),
        'metadata': metadata or {},
    }
    p = Path(log_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('a', encoding='utf-8') as f:
        f.write(json.dumps(entry) + '\n')
    return entry


def generate_live_brief(
    picks_dir: Path = ROOT / 'reports/daily/picks',
    port: int = DEFAULT_PORT,
    events_path: Path = DEFAULT_EVENTS,
    log_path: Path = DEFAULT_BRIEF_LOG,
    delivery_status: str = 'generated',
) -> Dict[str, Any]:
    ok, _ = default_health_check(port=port)
    wd = read_watchdog_stats(events_path=events_path)
    server_status = {'healthy': ok, 'port': port, 'total_restarts': wd.get('total_restarts', 0)}

    today_slate: List[Dict[str, Any]] = []
    splits: List[Dict[str, Any]] = []
    csvs = sorted(Path(picks_dir).glob('picks-2026-*.csv'))
    if csvs:
        df = pd.read_csv(csvs[-1])
        for r in df.head(20).to_dict('records'):
            if r.get('sport_status', 'active') != 'active':
                continue
            game = f"{r.get('away', '')} at {r.get('home', '')}".strip()
            today_slate.append({'sport': r.get('sport', ''), 'game': game, 'pick': r.get('pick', '')})
            if r.get('dk_kalshi_split_flagged'):
                splits.append({'game': game, 'abs_gap_pts': r.get('dk_kalshi_max_gap_pts', 0), 'flagged': True})

    text = build_morning_brief(
        splits=splits,
        server_status=server_status,
        today_slate=today_slate,
    )
    return log_morning_brief(text, delivery_status=delivery_status, log_path=log_path, metadata={'server_healthy': ok})


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port', type=int, default=DEFAULT_PORT)
    p.add_argument('--status', default='generated')
    a = p.parse_args()
    entry = generate_live_brief(port=a.port, delivery_status=a.status)
    print(entry['spoken_text'])


if __name__ == '__main__':
    main()
