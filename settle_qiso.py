"""Audit the first recorded flagged quote against scores and later pregame asks."""
import argparse
import json
from datetime import date
from pathlib import Path

import pandas as pd

from daily_qiso import KEY, dataset
from qiso.quotes import SETTLEMENT


def payout(quote, home, away):
    selection = quote['selection']
    margin = home - away
    total = home + away
    if selection == 'home_win_tie_half':
        return .5 if margin == 0 else margin > 0
    if selection == 'away_win_tie_half':
        return .5 if margin == 0 else margin < 0
    if selection == 'home_win':
        return margin > 0
    if selection == 'away_win':
        return margin < 0
    if selection == 'draw':
        return margin == 0
    line = float(quote['line'])
    return {'home_spread': margin + line > 0, 'away_spread': -margin + line > 0,
            'over': total > line, 'under': total < line}[selection]


def audit(reports, history, as_of):
    quotes = {}
    for path in sorted(reports.glob('*.json')):
        report = json.loads(path.read_text())
        for row in report.get('markets', []):
            if 'observed_utc' not in row or SETTLEMENT.get(row['selection']) != row['settlement']:
                continue
            observed, kickoff = pd.Timestamp(row['observed_utc']), pd.Timestamp(row['start_utc'])
            if observed >= kickoff or row['date'] >= as_of:
                continue
            key = tuple(row.get(field) for field in
                        [*KEY, 'event_id', 'provider', 'contract_id', 'side', 'selection', 'line'])
            quotes.setdefault(key, []).append(row)
    scores = {}
    for sport in {key[0] for key in quotes}:
        path = history / f'{sport}.csv'
        if path.exists():
            games = dataset(path, sport).dropna(subset=['home_score', 'away_score'])
            for row in games.assign(date=games.date.dt.strftime('%Y-%m-%d')).to_dict('records'):
                scores[tuple(row[k] for k in [*KEY, 'event_id'])] = row
    evaluations = []
    for key, rows in quotes.items():
        game = scores.get(key[:5])
        if game is None:
            continue
        rows.sort(key=lambda row: pd.Timestamp(row['observed_utc']))
        first_flagged = next((row for row in rows if row.get('research_flag')), None)
        if first_flagged is None:
            continue
        gain = float(payout(first_flagged, game['home_score'], game['away_score'])) / first_flagged['cost'] - 1
        latest = rows[-1]
        has_later = pd.Timestamp(latest['observed_utc']) > pd.Timestamp(first_flagged['observed_utc'])
        evaluations.append({
            **first_flagged, 'flat_unit_profit': gain,
            'last_observed_ask': latest['ask'] if has_later else None,
            'ask_change_pp': 100 * (latest['ask'] - first_flagged['ask']) if has_later else None,
        })
    return {
        'settled_contracts': len(evaluations),
        'simulated_flat_unit_roi': sum(row['flat_unit_profit'] for row in evaluations) / len(evaluations)
        if evaluations else None,
        'observed_mark_comparison': 'Later recorded pregame ask, when available.',
        'contracts': evaluations,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports', default=Path('reports/daily'), type=Path)
    parser.add_argument('--history', default=Path('data/qiso_history'), type=Path)
    parser.add_argument('--as-of', required=True, type=date.fromisoformat)
    args = parser.parse_args()
    print(json.dumps(audit(args.reports, args.history, str(args.as_of)), indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
