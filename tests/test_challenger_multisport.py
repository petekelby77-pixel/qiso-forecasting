import numpy as np
import pandas as pd
from challenger.multisport import load

def test_archived_adapters():
    for sport in ['NBA','NHL','NCAAB','CFB','soccer']:
        d=load(sport)
        assert len(d)>1000 and d.date.is_monotonic_increasing
        assert not d.duplicated(['date','home_team','away_team']).any()
        assert (d.home_team!=d.away_team).all()
        assert (d[['home_score','away_score']]>=0).all().all()

def test_neutral_orientation_independent_of_winner():
    d=load('NCAAB'); n=d[d.neutral_site]; assert (n.home_team<n.away_team).all()
