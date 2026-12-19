from datetime import date

import pandas as pd

from forecast_nfl import forecast_nfl
from predict import run


def test_forecast_uses_only_games_before_cutoff():
    columns = ['gameday', 'home_team', 'away_team', 'home_score', 'away_score']
    schedule = pd.DataFrame([
        ('2026-09-01', 'A', 'B', 21, 14),
        ('2026-09-02', 'B', 'A', 24, 3),
        ('2026-09-03', 'B', 'A', None, None),
        ('2026-09-04', 'A', 'B', None, None),
    ], columns=columns)

    as_of = date(2026, 9, 2)
    forecast = forecast_nfl(schedule, as_of)
    assert len(forecast) == 2
    schedule.loc[1, 'home_score'] = 0
    pd.testing.assert_frame_equal(forecast, forecast_nfl(schedule, as_of))


def test_predictions_keep_official_season():
    games = pd.DataFrame([{
        'date': pd.Timestamp('2021-03-01'),
        'sport': 'nfl',
        'season': 2020,
        'home_team': 'A',
        'away_team': 'B',
        'home_score': 21,
        'away_score': 14,
    }])
    assert run(games).iloc[0].season == 2020
