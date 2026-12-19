"""Season Archive: immutable per-league season chapters & year-over-year comparison.

Seals settled season data under data/season_archives/<league>_<season>.json with a
SHA-256 integrity hash. Sealed archives are immutable (cannot be accidentally overwritten).
Includes CLI commands: seal, view, list, compare.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
DEFAULT_ARCHIVE_DIR = ROOT / 'data/season_archives'

SEASON_END_MONTH_DAY = {
    'NFL': (2, 15),
    'CFB': (1, 25),
    'NBA': (6, 25),
    'CBB': (4, 15),
    'NHL': (6, 25),
    'SOCCER': (5, 31),
}


def is_season_concluded(league: str, season_year: int, today: Optional[date] = None) -> bool:
    ref = today or date.today()
    mm, dd = SEASON_END_MONTH_DAY.get(league.upper(), (12, 31))
    # Seasons ending in Jan-Jun conclude in season_year + 1 if season_year is start year,
    # or season_year if season_year is end year; treat season_year as the ending calendar year.
    end_dt = date(int(season_year), mm, dd)
    return ref > end_dt


def _canonical_hash(payload: Dict[str, Any]) -> str:
    body = {k: v for k, v in payload.items() if k != 'sha256'}
    raw = json.dumps(body, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def verify_archive_integrity(chapter: Dict[str, Any]) -> bool:
    return bool(chapter.get('sha256')) and chapter['sha256'] == _canonical_hash(chapter)


def _derive_lessons(league: str, final_record: Dict[str, Any], misses: List[Dict[str, Any]]) -> List[str]:
    lessons: List[str] = []
    wp = final_record.get('win_pct', 0.0)
    roi = final_record.get('flat_roi_pct')
    ou_pct = final_record.get('totals_win_pct')
    if wp >= 60.0 and roi is not None and roi <= 0:
        lessons.append(f"{league} won {wp:.1f}% straight up but flat ROI was {roi:+.1f}%, showing heavy favorite pricing ate the margin.")
    elif roi is not None and roi > 0:
        lessons.append(f"{league} finished positive at {roi:+.1f}% flat ROI across {final_record.get('wins', 0) + final_record.get('losses', 0)} games.")
    if ou_pct is not None and ou_pct < 52.38:
        lessons.append(f"{league} totals finished at {ou_pct:.1f}%, below the 52.4% breakeven; keep totals selective.")
    elif ou_pct is not None and ou_pct >= 52.38:
        lessons.append(f"{league} totals cleared the 52.4% breakeven at {ou_pct:.1f}%.")
    if misses:
        lessons.append(f"Largest miss was {misses[0].get('game', 'an upset')} — cap exposure on steep favorites.")
    if not lessons:
        lessons.append(f"{league} season completed cleanly and is sealed for year-over-year tracking.")
    return lessons


def seal_season(
    league: str,
    season: str,
    settled_games: List[Dict[str, Any]],
    archive_dir: Path = DEFAULT_ARCHIVE_DIR,
    clv_summary: Optional[Dict[str, Any]] = None,
    sealed_at: Optional[str] = None,
) -> Dict[str, Any]:
    """Seal a league season into an immutable JSON chapter. Raises FileExistsError if already sealed."""
    lg = league.upper()
    out_dir = Path(archive_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{lg.lower()}_{season}.json"
    if path.exists():
        raise FileExistsError(f"Season archive {path.name} is already sealed and immutable.")

    wins = sum(1 for g in settled_games if g.get('won') is True)
    losses = sum(1 for g in settled_games if g.get('won') is False)
    total = wins + losses
    win_pct = round(100.0 * wins / total, 1) if total else 0.0

    hc = [g for g in settled_games if str(g.get('confidence', '')).lower() in ('high', 'a')]
    hc_w = sum(1 for g in hc if g.get('won') is True)
    hc_l = sum(1 for g in hc if g.get('won') is False)

    ou_games = [g for g in settled_games if g.get('ou_won') is not None]
    ou_w = sum(1 for g in ou_games if g.get('ou_won') is True)
    ou_l = sum(1 for g in ou_games if g.get('ou_won') is False)
    ou_pct = round(100.0 * ou_w / (ou_w + ou_l), 1) if (ou_w + ou_l) else None

    profits = [float(g['profit_units']) for g in settled_games if g.get('profit_units') is not None]
    flat_roi = round(100.0 * sum(profits) / len(profits), 2) if profits else None

    final_record = {
        'wins': wins,
        'losses': losses,
        'win_pct': win_pct,
        'high_conf_wins': hc_w,
        'high_conf_losses': hc_l,
        'totals_wins': ou_w,
        'totals_losses': ou_l,
        'totals_win_pct': ou_pct,
        'flat_roi_pct': flat_roi,
        'clv_summary': clv_summary,
    }

    winners = [g for g in settled_games if g.get('won') is True]
    losers = [g for g in settled_games if g.get('won') is False]
    best_calls = sorted(winners, key=lambda x: float(x.get('edge', x.get('profit_units', 0) or 0)), reverse=True)[:3]
    worst_misses = sorted(losers, key=lambda x: float(x.get('model_prob', 0.5)), reverse=True)[:3]
    lessons = _derive_lessons(lg, final_record, worst_misses)

    summary = (
        f"In the {season} {lg} season, QISO finished {wins} and {losses}, or {win_pct:.1f} percent. "
        f"High-confidence picks went {hc_w} and {hc_l}."
    )
    if ou_pct is not None:
        summary += f" Totals finished {ou_w} and {ou_l}, or {ou_pct:.1f} percent."
    if flat_roi is not None:
        summary += f" Flat-bet return was {flat_roi:+.1f} percent."
    summary += " Main takeaway: " + lessons[0]

    chapter: Dict[str, Any] = {
        'league': lg,
        'season': str(season),
        'sealed_at': sealed_at or datetime.now(timezone.utc).isoformat(),
        'immutable': True,
        'final_record': final_record,
        'best_calls': best_calls,
        'worst_misses': worst_misses,
        'lessons_learned': lessons,
        'plain_english_summary': summary,
    }
    chapter['sha256'] = _canonical_hash(chapter)
    path.write_text(json.dumps(chapter, indent=2), encoding='utf-8')
    return chapter


def list_archives(archive_dir: Path = DEFAULT_ARCHIVE_DIR) -> List[Dict[str, Any]]:
    out = []
    d = Path(archive_dir)
    if not d.exists():
        return out
    for p in sorted(d.glob('*.json')):
        try:
            ch = json.loads(p.read_text(encoding='utf-8'))
            out.append({
                'file': p.name,
                'league': ch.get('league'),
                'season': ch.get('season'),
                'sealed_at': ch.get('sealed_at'),
                'verified': verify_archive_integrity(ch),
                'final_record': ch.get('final_record'),
                'plain_english_summary': ch.get('plain_english_summary'),
            })
        except Exception:
            continue
    return out


def view_archive(league: str, season: str, archive_dir: Path = DEFAULT_ARCHIVE_DIR) -> Optional[Dict[str, Any]]:
    p = Path(archive_dir) / f"{league.lower()}_{season}.json"
    if not p.exists():
        return None
    ch = json.loads(p.read_text(encoding='utf-8'))
    ch['verified'] = verify_archive_integrity(ch)
    return ch


def compare_seasons(league: str, archive_dir: Path = DEFAULT_ARCHIVE_DIR) -> Dict[str, Any]:
    lg = league.upper()
    chapters = []
    d = Path(archive_dir)
    if d.exists():
        for p in sorted(d.glob(f"{lg.lower()}_*.json")):
            try:
                chapters.append(json.loads(p.read_text(encoding='utf-8')))
            except Exception:
                continue
    chapters.sort(key=lambda c: str(c.get('season', '')))
    if not chapters:
        return {'league': lg, 'seasons': [], 'spoken_comparison': f"No archived {lg} seasons are available yet."}

    rows = []
    for c in chapters:
        fr = c.get('final_record', {})
        rows.append({
            'season': c.get('season'),
            'wins': fr.get('wins', 0),
            'losses': fr.get('losses', 0),
            'win_pct': fr.get('win_pct', 0.0),
            'flat_roi_pct': fr.get('flat_roi_pct'),
            'totals_win_pct': fr.get('totals_win_pct'),
        })

    if len(rows) == 1:
        r0 = rows[0]
        spoken = f"Only the {r0['season']} {lg} season is archived so far, finishing {r0['wins']} and {r0['losses']}, or {r0['win_pct']:.1f} percent."
    else:
        prev, curr = rows[-2], rows[-1]
        diff = round(curr['win_pct'] - prev['win_pct'], 1)
        direction = 'up' if diff >= 0 else 'down'
        spoken = (
            f"Comparing {lg} seasons: {prev['season']} finished at {prev['win_pct']:.1f} percent "
            f"and {curr['season']} finished at {curr['win_pct']:.1f} percent, {direction} {abs(diff):.1f} percentage points."
        )
    return {'league': lg, 'seasons': rows, 'spoken_comparison': spoken}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list')
    pv = sub.add_parser('view')
    pv.add_argument('--league', required=True)
    pv.add_argument('--season', required=True)
    pc = sub.add_parser('compare')
    pc.add_argument('--league', required=True)
    a = p.parse_args()
    if a.cmd == 'list':
        print(json.dumps(list_archives(), indent=2))
    elif a.cmd == 'view':
        ch = view_archive(a.league, a.season)
        print(ch['plain_english_summary'] if ch else f"No archive found for {a.league} {a.season}.")
    elif a.cmd == 'compare':
        print(compare_seasons(a.league)['spoken_comparison'])


if __name__ == '__main__':
    main()
