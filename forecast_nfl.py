"""Generate research probabilities as of a calendar date from an nflverse schedule."""
import argparse
from datetime import date
from pathlib import Path

import pandas as pd

from ingest_v8 import URLS
from predict import run
from qiso.sources import normalize_nfl


def forecast_nfl(schedule, as_of, days=7):
    start = pd.Timestamp(as_of)
    if days < 1:
        raise ValueError('days must be at least 1')
    fixtures = schedule.copy()
    fixtures['gameday'] = pd.to_datetime(fixtures.gameday, errors='raise')
    history = normalize_nfl(fixtures.loc[fixtures.gameday.lt(start)])
    upcoming = fixtures.loc[
        fixtures.gameday.ge(start)
        & fixtures.gameday.lt(start + pd.Timedelta(days=days))
        & fixtures.home_score.isna()
        & fixtures.away_score.isna()
    ].copy()
    columns = ['as_of', 'date', 'away_team', 'home_team', 'p_elo', 'p_logistic', 'p_blend']
    if upcoming.empty:
        return pd.DataFrame(columns=columns)

    upcoming = upcoming.rename(columns={'gameday': 'date'})
    upcoming['sport'] = 'nfl'
    upcoming['neutral_site'] = upcoming.location.eq('Neutral') if 'location' in upcoming else False
    combined = pd.concat([history, upcoming.reindex(columns=history.columns)], ignore_index=True)
    predictions = run(combined)
    forecast = predictions.loc[predictions.home_win.isna()].assign(as_of=start.date())
    return forecast[columns]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', default=URLS['nflverse'])
    parser.add_argument('--as-of', type=date.fromisoformat, required=True)
    parser.add_argument('--days', type=int, default=7)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    forecasts = forecast_nfl(pd.read_csv(args.input, low_memory=False), args.as_of, args.days)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    forecasts.to_csv(args.output, index=False)
    print(f'Wrote {len(forecasts)} NFL research forecasts to {args.output}')


if __name__ == '__main__':
    main()
