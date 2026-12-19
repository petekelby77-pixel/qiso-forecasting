import pandas as pd
import pytest
from ingest_public import normalize_nfl

def test_nfl_normalization_excludes_unplayed_and_ties():
    raw = pd.DataFrame([
      {'gameday':'2024-09-01','home_team':'A','away_team':'B','home_score':21,'away_score':14,'location':'Home'},
      {'gameday':'2024-09-02','home_team':'C','away_team':'D','home_score':None,'away_score':None,'location':'Home'},
      {'gameday':'2024-09-03','home_team':'E','away_team':'F','home_score':10,'away_score':10,'location':'Neutral'},
    ])
    out = normalize_nfl(raw)
    assert len(out)==1
    assert out.iloc[0]['home_team']=='A'

def test_missing_schema_rejected():
    with pytest.raises(ValueError): normalize_nfl(pd.DataFrame({'x':[1]}))
