import pandas as pd
from app import generate

def test_dashboard(tmp_path):
    src='data/nfl_1999_real_excerpt.csv'
    out=generate(src,tmp_path/'report',min_train=10)
    assert (out/'dashboard.html').exists()
    assert 'Sports prediction research' in (out/'dashboard.html').read_text()
    assert len(pd.read_csv(out/'predictions.csv'))==63
    assert (out/'holdout_metrics.csv').exists()
