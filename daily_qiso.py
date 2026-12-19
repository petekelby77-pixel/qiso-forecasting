"""Generate a dated QISO research report and optionally record live market asks."""
import argparse
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from qiso.daily_html import render
from qiso.feeds import LEAGUES, fetch_scoreboards
from qiso.quotes import evaluate as evaluate_quote
from qiso.score_model import evaluate

KEY = ['sport', 'date', 'home_team', 'away_team']
TEAM_COLUMNS = {'home_team': str, 'away_team': str, 'event_id': str}


def dataset(path, sport):
    data = pd.read_csv(path, dtype=TEAM_COLUMNS)
    if 'source' in data:
        placeholders = data.source.eq('espn') & (data.home_team.str.startswith('-', na=False) |
                                                 data.away_team.str.startswith('-', na=False))
        data = data.loc[~placeholders].copy()
    if not data.sport.eq(sport).all():
        raise ValueError(f'{path} contains rows outside {sport}')
    data['date'] = pd.to_datetime(data.date, format='%Y-%m-%d', errors='raise')
    if data[KEY].isna().any().any() or data.duplicated(KEY).any():
        raise ValueError(f'{path} contains missing or duplicate matchup identities')
    if data.home_team.eq(data.away_team).any():
        raise ValueError(f'{path} contains a matchup with identical teams')
    for column in ['home_score', 'away_score']:
        data[column] = pd.to_numeric(data[column], errors='raise')
        if not data[column].dropna().between(0, 250).all():
            raise ValueError(f'{path} contains an invalid score')
    data['neutral_site'] = data.get('neutral_site', 0)
    data['neutral_site'] = data.neutral_site.fillna(0).astype(int).astype(bool)
    return data


def future_only(fixtures, moment):
    """Fail closed on missing/invalid kickoff; exclude already-started fixtures."""
    if 'start_utc' not in fixtures:
        return fixtures.iloc[:0].copy()
    # The feed must supply an explicit offset. Parsing naive times as UTC
    # could misclassify an already-started event as a pregame fixture.
    starts = fixtures.start_utc.astype('string').str.strip()
    has_offset = starts.str.contains(r'(?:Z|[+-][0-9]{2}:?[0-9]{2})$', na=False)
    starts = pd.to_datetime(starts.where(has_offset), format='ISO8601', utc=True, errors='coerce')
    return fixtures.loc[starts.gt(pd.Timestamp(moment))].copy()


def report(root, as_of, sports, horizon, online, contracts):
    moment = datetime.now(timezone.utc)
    results = {'as_of': str(as_of), 'generated_at_utc': moment.isoformat(),
               'sports': {}, 'forecasts': [], 'markets': []}
    predictions = {}
    for sport in sports:
        try:
            history = dataset(root / f'{sport}.csv', sport)
            cutoff = pd.Timestamp(as_of)
            end = as_of + timedelta(days=horizon)
            if online:
                if 'source' not in history or not history.source.eq('espn').all():
                    raise ValueError('Online ESPN fixtures require ESPN team IDs in the historical input')
                fixtures = fetch_scoreboards(sport, as_of, end - timedelta(days=1))
            else:
                fixtures = history
            upcoming = fixtures.loc[fixtures.home_score.isna() & fixtures.away_score.isna()].copy()
            upcoming['date'] = pd.to_datetime(upcoming.date)
            upcoming = upcoming.loc[upcoming.date.ge(cutoff) & upcoming.date.lt(pd.Timestamp(end))]
            if as_of >= moment.astimezone(ZoneInfo('America/Los_Angeles')).date():
                upcoming = future_only(upcoming, moment)
            train = history.loc[history.date.lt(cutoff)].dropna(subset=['home_score', 'away_score'])
            validation, forecasts = evaluate(train, upcoming)
            results['sports'][sport] = {
                'status': 'validated', 'last_history_date': str(train.date.max().date()),
                'forecast_count': len(forecasts), **validation,
            }
            fixture_meta = {tuple(row[k] for k in ['date', 'home_team', 'away_team']): row
                            for row in upcoming.assign(date=upcoming.date.dt.strftime('%Y-%m-%d')).to_dict('records')}
            for forecast in forecasts:
                forecast['sport'] = sport
                forecast['advanced_inputs_verified'] = False
                forecast['input_status'] = 'Cached score/form/Elo/rest only; advanced metrics and availability unverified'
                forecast['fixture_status'] = 'online' if online else 'cached; schedule not reverified'
                forecast['pregame_verified'] = bool(online and as_of >= moment.astimezone(ZoneInfo('America/Los_Angeles')).date())
                fixture = fixture_meta[(forecast['date'], forecast['home_team'], forecast['away_team'])]
                for column in ('event_id', 'start_utc', 'home_name', 'away_name'):
                    if pd.notna(fixture.get(column)):
                        forecast[column] = fixture[column]
                identity = tuple(forecast[column] for column in KEY)
                predictions[identity] = forecast
                results['forecasts'].append({k: v for k, v in forecast.items() if k != 'samples'})
        except (OSError, ValueError, KeyError) as exc:
            results['sports'][sport] = {'status': 'unavailable', 'reason': str(exc)}
    for contract in contracts:
        market = dict(contract)
        try:
            identity = tuple(contract[column] for column in KEY)
            if as_of != moment.astimezone(ZoneInfo('America/Los_Angeles')).date():
                raise ValueError('Live asks require a report for the current Pacific date')
            forecast = predictions[identity]
            if not forecast.get('pregame_verified'):
                raise ValueError('Live quotes require a freshly verified fixture')
            if str(forecast.get('event_id')) != str(contract['event_id']):
                raise ValueError('The contract must match the fixture event ID')
            start = pd.Timestamp(forecast['start_utc'])
            if start.tzinfo is None or datetime.now(timezone.utc) >= start:
                raise ValueError('Market collection requires verified pregame kickoff')
            sport_report = results['sports'][contract['sport']]
            if (as_of - date.fromisoformat(sport_report['last_history_date'])).days > 45:
                raise ValueError('Recent historical results are missing')
            quote_result = evaluate_quote(forecast, contract, sport_report)
            observed = datetime.now(timezone.utc)
            if observed >= start:
                raise ValueError('Quote arrived at or after kickoff')
            market.update(quote_result, status='quoted', observed_utc=observed.isoformat(),
                          start_utc=start.isoformat())
        except (OSError, ValueError, KeyError, TypeError) as exc:
            market.update(status='unavailable', reason=str(exc), research_flag=False)
        results['markets'].append(market)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--history', type=Path, default=Path('data/qiso_history'))
    parser.add_argument('--output', type=Path, default=Path('reports/daily'))
    parser.add_argument('--as-of', type=date.fromisoformat, required=True)
    parser.add_argument('--sports', nargs='+', choices=list(LEAGUES), default=list(LEAGUES))
    parser.add_argument('--days', type=int, default=7, choices=range(1, 15))
    parser.add_argument('--online-fixtures', action='store_true')
    parser.add_argument('--contracts', type=Path)
    parser.add_argument('--sportsbook-snapshot', type=Path)
    args = parser.parse_args()
    contracts = json.loads(args.contracts.read_text()) if args.contracts else []
    if not isinstance(contracts, list) or not all(isinstance(row, dict) for row in contracts):
        parser.error('Contracts must be a JSON array of objects')
    contracts = [row for row in contracts if row.get('sport') in args.sports]
    result = report(args.history, args.as_of, args.sports, args.days, args.online_fixtures, contracts)
    if args.sportsbook_snapshot:
        from qiso.sportsbook import load_snapshot, paired_benchmarks
        result['sportsbook_observations'] = load_snapshot(args.sportsbook_snapshot)
        result['sportsbook_benchmarks'] = paired_benchmarks(result['sportsbook_observations'])
        from qiso.closing import closing_comparisons
        result["sportsbook_closing_proxies"] = closing_comparisons(result["sportsbook_observations"])
    args.output.mkdir(parents=True, exist_ok=True)
    stamp = result['generated_at_utc'].replace(':', '').replace('+0000', 'Z')
    destination = args.output / f'{args.as_of}_{stamp}.json'
    destination.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    destination.with_suffix('.html').write_text(render(result), encoding='utf-8')
    print(destination)
    if not any(sport['status'] == 'validated' for sport in result['sports'].values()):
        raise SystemExit('No sport had enough verified-format history to evaluate')


if __name__ == '__main__':
    main()
