import argparse
import pandas as pd
import numpy as np
from itertools import groupby
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from qiso.data import load_games
from qiso.features import build_features

COLS=['elo_diff','home_points_for_5','home_points_against_5','home_win_rate_5','away_points_for_5','away_points_against_5','away_win_rate_5','form_points_diff','form_win_diff']
def run(df,min_train=60):
    out=[]
    for sport,grp in df.groupby('sport',sort=False):
        rows=build_features(grp)
        Xhist=[];yhist=[]
        for _, same_day in groupby(rows, key=lambda row: row['date']):
            pending = list(same_day)
            features = [[row[column] for column in COLS] for row in pending]
            elo_probabilities = [1 / (1 + 10 ** (-row['elo_diff'] / 400)) for row in pending]
            logistic_probabilities = elo_probabilities
            model_status = 'elo_only'
            if len(yhist) >= min_train and len(set(yhist)) > 1:
                model = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=1000))
                model.fit(np.asarray(Xhist), np.asarray(yhist))
                logistic_probabilities = model.predict_proba(features)[:, 1]
                model_status = 'trained_logistic'
            for row, elo_probability, logistic_probability in zip(
                pending, elo_probabilities, logistic_probabilities
            ):
                out.append({
                    **row,
                    'p_elo': elo_probability,
                    'p_logistic': logistic_probability,
                    'p_blend': 0.65 * elo_probability + 0.35 * logistic_probability,
                    'model_status': model_status,
                })
            for row_features, row in zip(features, pending):
                if row['home_win'] is not None:
                    Xhist.append(row_features)
                    yhist.append(row['home_win'])
    return pd.DataFrame(out).sort_values(['sport','date']).reset_index(drop=True)
def main():
 p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--output',required=True);p.add_argument('--min-train',type=int,default=60);a=p.parse_args();pred=run(load_games(a.input),a.min_train);pred.to_csv(a.output,index=False);print(f'Wrote {len(pred)} feature/model rows to {a.output}')
if __name__=='__main__':main()
