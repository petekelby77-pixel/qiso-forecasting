"""Refresh an ESPN-team-ID history and fixture cache for scheduled QISO research."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from qiso.feeds import LEAGUES, fetch_scoreboards


def refresh(sport, first, as_of, output, days):
    end = as_of + timedelta(days=days - 1)
    target = output / f'{sport}.csv'
    coverage = output / f'{sport}.coverage'
    covered = set(coverage.read_text().splitlines()) if coverage.exists() and target.exists() else set()
    dates = [first + timedelta(days=offset) for offset in range((end-first).days + 1)]
    needed = [day for day in dates if str(day) not in covered or day >= as_of - timedelta(days=7)]
    prior = pd.read_csv(target, dtype={'event_id': str, 'home_team': str, 'away_team': str}) if covered else None
    if prior is not None:
        # Fixtures are reloaded in every run to remove postponed or canceled games.
        prior = prior.dropna(subset=['home_score', 'away_score'])
    with ThreadPoolExecutor(max_workers=4) as pool:
        for offset in range(0, len(needed), 14):
            batch = needed[offset:offset + 14]
            downloads = list(pool.map(lambda day: fetch_scoreboards(sport, day, day), batch))
            if prior is not None:
                prior = prior.loc[~prior.date.isin(str(day) for day in batch)]
            prior = pd.concat([prior, *downloads], ignore_index=True).drop_duplicates('event_id', keep='last')
            prior = prior.sort_values(['date', 'event_id'])
            temporary = target.with_suffix('.tmp')
            prior.to_csv(temporary, index=False)
            temporary.replace(target)
            covered.update(str(day) for day in batch)
            coverage_temp = coverage.with_suffix('.coverage.tmp')
            coverage_temp.write_text('\n'.join(sorted(covered)) + '\n')
            coverage_temp.replace(coverage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', required=True, type=date.fromisoformat)
    parser.add_argument('--history-days', type=int, default=430)
    parser.add_argument('--days', type=int, default=7, choices=range(1, 15))
    parser.add_argument('--sport', choices=LEAGUES, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.history_days < 1:
        parser.error('--history-days must be positive')
    args.output.mkdir(parents=True, exist_ok=True)
    refresh(args.sport, args.as_of - timedelta(days=args.history_days), args.as_of, args.output, args.days)


if __name__ == '__main__':
    main()
