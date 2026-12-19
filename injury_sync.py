"""Dual-Source Injury Data Sync (ESPN + Secondary Public Source).

Pulls injury records from ESPN (local data/live/injuries/*.csv or live fetch) PLUS a
secondary public source (CBS Sports free injury HTML / injectable fetcher), normalizes
player names, team abbreviations, and statuses (OUT, DOUBTFUL, QUESTIONABLE, PROBABLE,
DAY-TO-DAY), merges & deduplicates by (league, normalized_team, normalized_player), and
explicitly flags discrepancies:
  - single_source_only: true (with present_in, missing_from)
  - status_conflict: true (with source_statuses)

Saves merged snapshots to data/live/injuries_merged.json and provides clean Totals v3
injury adjustment hooks.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.request import Request, urlopen

import pandas as pd

ROOT = Path(__file__).resolve().parent
DEFAULT_MERGED_PATH = ROOT / 'data/live/injuries_merged.json'

STATUS_MAP = {
    'out': 'OUT',
    'o': 'OUT',
    'injured reserve': 'OUT',
    'ir': 'OUT',
    'pup': 'OUT',
    'suspended': 'OUT',
    'doubtful': 'DOUBTFUL',
    'd': 'DOUBTFUL',
    'questionable': 'QUESTIONABLE',
    'q': 'QUESTIONABLE',
    'probable': 'PROBABLE',
    'p': 'PROBABLE',
    'day-to-day': 'DAY-TO-DAY',
    'dtd': 'DAY-TO-DAY',
    'day to day': 'DAY-TO-DAY',
}

CBS_URLS = {
    'nfl': 'https://www.cbssports.com/nfl/injuries/',
    'nba': 'https://www.cbssports.com/nba/injuries/',
    'cfb': 'https://www.cbssports.com/college-football/injuries/',
    'cbb': 'https://www.cbssports.com/college-basketball/injuries/',
    'nhl': 'https://www.cbssports.com/nhl/injuries/',
}


def normalize_name(name: str) -> str:
    s = re.sub(r'[^a-z0-9 ]+', '', (name or '').lower())
    s = re.sub(r'\b(jr|sr|ii|iii|iv)\b', '', s)
    return re.sub(r'\s+', ' ', s).strip()


def normalize_team(team: str) -> str:
    return re.sub(r'[^A-Z0-9]+', '', (team or '').upper())


def normalize_status(status: str) -> str:
    k = (status or '').strip().lower()
    if k in STATUS_MAP:
        return STATUS_MAP[k]
    for token, canon in (('out', 'OUT'), ('reserve', 'OUT'), ('doubt', 'DOUBTFUL'), ('quest', 'QUESTIONABLE'), ('prob', 'PROBABLE'), ('day', 'DAY-TO-DAY')):
        if token in k:
            return canon
    return 'QUESTIONABLE'


def merge_injury_sources(
    espn_records: List[Dict[str, Any]],
    secondary_records: List[Dict[str, Any]],
    secondary_name: str = 'cbs_sports',
) -> List[Dict[str, Any]]:
    """Normalize, deduplicate, and merge ESPN + secondary injury records with discrepancy flags."""
    grouped: Dict[tuple, Dict[str, Dict[str, Any]]] = {}

    for src_name, recs in (('espn', espn_records), (secondary_name, secondary_records)):
        for r in recs:
            league = str(r.get('league') or r.get('sport') or '').upper()
            team_raw = str(r.get('team') or r.get('team_abbr') or r.get('team_id') or '')
            player_raw = str(r.get('player') or '')
            if not player_raw.strip():
                continue
            key = (league, normalize_team(team_raw), normalize_name(player_raw))
            grouped.setdefault(key, {})[src_name] = {
                'player': player_raw.strip(),
                'team': team_raw.strip(),
                'position': str(r.get('position') or '').upper(),
                'status': normalize_status(str(r.get('status') or '')),
                'raw_status': str(r.get('status') or ''),
                'team_id': str(r.get('team_id') or ''),
                'key_position': bool(r.get('key_position', False)),
            }

    all_sources = ['espn', secondary_name]
    severity_rank = {'OUT': 4, 'DOUBTFUL': 3, 'QUESTIONABLE': 2, 'DAY-TO-DAY': 1, 'PROBABLE': 0}
    merged: List[Dict[str, Any]] = []

    for (league, norm_team, norm_player), src_map in sorted(grouped.items()):
        present_in = sorted(src_map.keys())
        missing_from = [s for s in all_sources if s not in src_map]
        statuses = {s: d['status'] for s, d in src_map.items()}
        unique_statuses = set(statuses.values())
        single_source = len(present_in) == 1
        conflict = len(unique_statuses) > 1
        # Choose most severe status conservatively for modeling
        chosen_status = max(unique_statuses, key=lambda st: severity_rank.get(st, 0))
        rep = src_map.get('espn') or next(iter(src_map.values()))
        merged.append({
            'league': league,
            'team': rep['team'],
            'normalized_team': norm_team,
            'team_id': rep['team_id'],
            'player': rep['player'],
            'normalized_player': norm_player,
            'position': rep['position'],
            'key_position': any(d['key_position'] for d in src_map.values()) or rep['position'] == 'QB',
            'status': chosen_status,
            'source_statuses': statuses,
            'present_in': present_in,
            'missing_from': missing_from,
            'single_source_only': single_source,
            'status_conflict': conflict,
        })
    return merged


def load_local_espn_injuries(injuries_dir: Path = ROOT / 'data/live/injuries') -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    d = Path(injuries_dir)
    if not d.exists():
        return records
    for csv_path in sorted(d.glob('*.csv')):
        try:
            df = pd.read_csv(csv_path, dtype={'team_id': str})
        except Exception:
            continue
        for r in df.to_dict('records'):
            records.append({
                'league': str(r.get('sport', csv_path.stem)).upper(),
                'team': str(r.get('team_abbr') or r.get('team_name') or r.get('team_id') or ''),
                'team_id': str(r.get('team_id', '')),
                'player': str(r.get('player', '')),
                'position': str(r.get('position', '')),
                'status': str(r.get('status', '')),
                'key_position': bool(r.get('key_position', False)),
            })
    return records


def fetch_cbs_injuries(league: str, fetch_html: Optional[Callable[[str], str]] = None) -> List[Dict[str, Any]]:
    """Best-effort public CBS Sports injury scraper; returns [] cleanly on timeout/error."""
    url = CBS_URLS.get(league.lower())
    if not url:
        return []
    try:
        if fetch_html is not None:
            html_text = fetch_html(url)
        else:
            req = Request(url, headers={'User-Agent': 'QISO-Research-Bot/1.0'})
            with urlopen(req, timeout=8) as resp:
                html_text = resp.read().decode('utf-8', errors='replace')
    except Exception:
        return []
    # Parse simple player/status rows if present
    rows: List[Dict[str, Any]] = []
    for m in re.finditer(r'CellPlayerName--long[^>]*>.*?<a[^>]*>([^<]+)</a>.*?<td[^>]*>s*([A-Z]{1,3})s*</td>.*?<td[^>]*>[^<]*</td>.*?<td[^>]*>([^<]+)</td>', html_text, re.S):
        rows.append({
            'league': league.upper(),
            'team': '',
            'player': m.group(1).strip(),
            'position': m.group(2).strip(),
            'status': m.group(3).strip(),
        })
    return rows


def totals_v3_injury_points(merged_records: List[Dict[str, Any]], league: str, team_key: str) -> tuple:
    """Compute documented, capped total-points injury adjustment for Totals Model v3."""
    lg = league.upper()
    tk = normalize_team(team_key)
    pts = 0.0
    reasons: List[str] = []
    nba_count = 0
    for r in merged_records:
        if r['league'] != lg:
            continue
        if r['normalized_team'] != tk and str(r.get('team_id', '')) != str(team_key):
            continue
        if r['status'] not in ('OUT', 'DOUBTFUL'):
            continue
        weight = 1.0 if r['status'] == 'OUT' else 0.5
        if lg in ('NFL', 'CFB') and (r['position'] == 'QB' or r['key_position']):
            delta = -2.5 * weight
            pts += delta
            reasons.append(f"{r['position'] or 'KEY'} {r['player']} {r['status']} ({delta:+.1f})")
            break  # cap at one QB per team
        elif lg == 'NBA' and nba_count < 2:
            delta = -2.0 * weight
            pts += delta
            nba_count += 1
            reasons.append(f"{r['player']} {r['status']} ({delta:+.1f})")
    return round(pts, 2), reasons


def sync_and_save(
    espn_records: Optional[List[Dict[str, Any]]] = None,
    secondary_records: Optional[List[Dict[str, Any]]] = None,
    output_path: Path = DEFAULT_MERGED_PATH,
) -> Dict[str, Any]:
    espn = espn_records if espn_records is not None else load_local_espn_injuries()
    sec = secondary_records if secondary_records is not None else []
    merged = merge_injury_sources(espn, sec)
    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'total_records': len(merged),
        'single_source_count': sum(1 for r in merged if r['single_source_only']),
        'conflict_count': sum(1 for r in merged if r['status_conflict']),
        'records': merged,
    }
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    return payload
