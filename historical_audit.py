"""Offline chronological audit of bundled NFL history; no market/ROI claims."""
import json
from pathlib import Path
import pandas as pd
from qiso.score_model import prepare_features, validate
from daily_qiso import dataset

if __name__ == '__main__':
    path = Path('data/nflverse_normalized.csv')
    games = dataset(path, 'nfl').dropna(subset=['home_score','away_score'])
    rows = prepare_features(games)
    result = validate(rows)
    result.update(source=str(path), source_independently_verified=False, draws_excluded=True,
                  method='Fixed chronological train/calibration/test; pregame features update from earlier dates only',
                  market_comparison=None, roi=None)
    print(json.dumps(result, indent=2))
