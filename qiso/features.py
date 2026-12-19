"""Leakage-aware, pregame team-form features built strictly from past games."""
from collections import defaultdict, deque
import numpy as np
import pandas as pd
from .elo import Elo

WINDOW=5

def build_features(df):
    rows=[]
    for sport,grp in df.groupby('sport',sort=False):
        elo=Elo(sport); history=defaultdict(lambda:deque(maxlen=WINDOW))
        last_game = {}
        for day, daygrp in grp.sort_values('date').groupby('date',sort=True):
            pending=[]
            for _,r in daygrp.iterrows():
                h,a=r.home_team,r.away_team; neutral=bool(r.get('neutral_site',False))
                hs=list(history[h]);as_=list(history[a])
                def averages(items):
                    if not items:return [0.,0.,0.]
                    return [float(np.mean([x[0] for x in items])),float(np.mean([x[1] for x in items])),float(np.mean([x[2] for x in items]))]
                hf,ha,hw=averages(hs); af,aa,aw=averages(as_)
                completed = pd.notna(r.home_score) and pd.notna(r.away_score)
                rows.append({'date':r.date,'sport':sport,'home_team':h,'away_team':a,
                  'home_score':r.home_score,'away_score':r.away_score,'home_win':int(r.home_score > r.away_score) if completed else None,
                  'elo_diff':elo.rating(h)-elo.rating(a)+(0 if neutral else elo.home_adv),
                  'home_points_for_5':hf,'home_points_against_5':ha,'home_win_rate_5':hw,
                  'away_points_for_5':af,'away_points_against_5':aa,'away_win_rate_5':aw,
                  'form_points_diff':(hf-ha)-(af-aa),'form_win_diff':hw-aw})
                rows[-1]['home_rest_days'] = min((day - last_game[h]).days, 14) if h in last_game else 7
                rows[-1]['away_rest_days'] = min((day - last_game[a]).days, 14) if a in last_game else 7
                if 'season' in r.index and pd.notna(r.season):
                    rows[-1]['season'] = int(r.season)
                if completed:
                    pending.append(r)
            # Outcomes from the same calendar date are never used as pregame inputs.
            for r in pending:
                h,a=r.home_team,r.away_team
                hs_score,as_score=float(r.home_score),float(r.away_score)
                history[h].append((hs_score,as_score,1. if hs_score>as_score else 0.5 if hs_score==as_score else 0.))
                history[a].append((as_score,hs_score,1. if as_score>hs_score else 0.5 if hs_score==as_score else 0.))
                elo.update(r.to_dict())
                last_game[h] = last_game[a] = day
    return rows
