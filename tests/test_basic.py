import pandas as pd
from qiso.features import build_features
from predict import run

def sample():
 rows=[]
 for i in range(100):
  rows.append({'date':pd.Timestamp('2024-01-01')+pd.Timedelta(days=i),'sport':'nba','home_team':'A' if i%2==0 else 'B','away_team':'B' if i%2==0 else 'A','home_score':90+(i%13),'away_score':95+(i%11),'neutral_site':False})
 return pd.DataFrame(rows)
def test_first_features_prior_history_only():
 f=build_features(sample())
 assert f[0]['home_points_for_5']==0 and f[0]['away_points_for_5']==0
 assert f[1]['home_points_for_5']>0

def test_model_predictions_valid_and_columns():
 p=run(sample(),min_train=20)
 assert len(p)==100
 assert p.p_blend.between(0,1).all()
 assert {'p_elo','p_logistic','p_blend','model_status'}.issubset(p.columns)
