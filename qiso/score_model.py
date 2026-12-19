"""Score forecasts and chronological validation for normalized team sports."""
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from predict import COLS as ELO_FEATURES
from qiso.features import build_features

COLS = [*ELO_FEATURES, 'home_rest_days', 'away_rest_days']
SCORES = ['home_score', 'away_score']
MIN_TRAIN = 100
MIN_CALIBRATION = 40
MIN_TEST = 40


def fit(rows):
    return make_pipeline(StandardScaler(), Ridge(alpha=20)).fit(rows[COLS], rows[SCORES])


def match_probabilities(samples, allow_draws):
    margin = samples[:, 0] - samples[:, 1]
    # A unit pseudocount per outcome prevents zero-probability log loss.
    counts = np.array([(margin > 0).sum(), (margin == 0).sum(), (margin < 0).sum()])
    if not allow_draws:
        counts = np.array([counts[0] + counts[1] / 2 + 1, 0,
                           counts[2] + counts[1] / 2 + 1])
        return counts / counts.sum()
    return (counts + 1) / (len(samples) + 3)


def score_samples(pairs, residuals):
    return np.maximum(np.rint(pairs + residuals), 0).astype(int)


def split_last_dates(rows, count):
    cutoff = rows.iloc[-count].date
    return rows.loc[rows.date.lt(cutoff)], rows.loc[rows.date.ge(cutoff)]


def fit_with_residuals(rows):
    train, calibration = split_last_dates(rows, max(MIN_CALIBRATION, len(rows) // 5))
    if len(train) < MIN_TRAIN:
        raise ValueError('Insufficient history before the calibration dates')
    residuals = calibration[SCORES].to_numpy() - fit(train).predict(calibration[COLS])
    return fit(rows), residuals


def prepare_features(history, fixtures=None):
    games = history.copy()
    if fixtures is not None and not fixtures.empty:
        games = pd.concat([games, fixtures.assign(home_score=np.nan, away_score=np.nan)],
                          ignore_index=True)
    games['date'] = pd.to_datetime(games.date).dt.normalize()
    return pd.DataFrame(build_features(games))


def validate(rows):
    train, test = split_last_dates(rows, max(MIN_TEST, len(rows) // 4))
    model, residuals = fit_with_residuals(train)
    actual = test[SCORES].to_numpy()
    projected = np.maximum(model.predict(test[COLS]), 0)
    probabilities = np.array([
        match_probabilities(score_samples(pair, residuals), train.sport.iloc[0] in {'soccer', 'nfl'})
        for pair in projected
    ])
    actual_margin = actual[:, 0] - actual[:, 1]
    labels = 1 - np.sign(actual_margin).astype(int)
    one_hot = np.eye(3)[labels]
    actual_probabilities = np.clip(probabilities[np.arange(len(test)), labels], 1e-12, 1)
    baseline = (np.bincount(1 - np.sign(train.home_score - train.away_score).astype(int),
                            minlength=3) + 1) / (len(train) + 3)
    return {
        'training_games': len(train), 'test_games': len(test),
        'test_first_date': str(test.date.min().date()),
        'test_last_date': str(test.date.max().date()),
        'accuracy': float((labels == probabilities.argmax(axis=1)).mean()),
        'baseline_accuracy': float((labels == baseline.argmax()).mean()),
        'brier_3way': float(np.square(probabilities - one_hot).sum(axis=1).mean()),
        'log_loss': float(-np.log(actual_probabilities).mean()),
        'baseline_log_loss': float(-np.log(baseline[labels]).mean()),
        'spread_mae': float(np.abs(projected[:, 0] - projected[:, 1] - actual_margin).mean()),
        'total_mae': float(np.abs(projected.sum(axis=1) - actual.sum(axis=1)).mean()),
        'home_win_calibration': [
            {'count': int(mask.sum()), 'mean_probability': float(probabilities[mask, 0].mean()),
             'observed_frequency': float((labels[mask] == 0).mean())}
            for low in np.arange(0, 1, 0.1)
            if (mask := (probabilities[:, 0] >= low) &
                        (probabilities[:, 0] < low + 0.1)).any()
        ],
    }


def evaluate(history, fixtures):
    rows = prepare_features(history, fixtures)
    completed = rows.loc[rows.home_score.notna() & rows.away_score.notna()]
    if len(completed) < MIN_TRAIN + MIN_CALIBRATION + MIN_TEST:
        raise ValueError('Need at least 180 historical games before the forecast date')
    validation = validate(completed)
    future = rows.loc[rows.home_score.isna()]
    if future.empty:
        return validation, []
    model, residuals = fit_with_residuals(completed)
    columns = ['date', 'home_team', 'away_team']
    results = []
    for row, pair in zip(future[columns].to_dict('records'),
                         np.maximum(model.predict(future[COLS]), 0)):
        samples = score_samples(pair, residuals)
        home, draw, away = match_probabilities(samples, completed.sport.iloc[0] in {'soccer', 'nfl'})
        interval = np.quantile(samples[:, 0] - samples[:, 1], [0.1, 0.9]).tolist()
        results.append({
            **row, 'date': str(row['date'].date()),
            'home_score': round(float(pair[0]), 2), 'away_score': round(float(pair[1]), 2),
            'home_spread': round(float(pair[1] - pair[0]), 2),
            'total': round(float(pair.sum()), 2),
            'p_home': float(home), 'p_draw': float(draw), 'p_away': float(away),
            'margin_80pct_interval': interval,
            'total_80pct_interval': np.quantile(samples.sum(axis=1), [0.1, 0.9]).tolist(),
            'score_probability_conflict': bool((pair[0] > pair[1] and away > home) or (pair[0] < pair[1] and home > away)),
            'samples': samples,
        })
    return validation, results
