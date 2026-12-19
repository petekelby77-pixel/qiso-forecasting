"""Normalizers for public sports archives; no fabricated fallback data."""
import pandas as pd

def normalize_nfl(df):
    required={'gameday','home_team','away_team','home_score','away_score'}
    if required-set(df):raise ValueError(f'NFL missing: {sorted(required-set(df))}')
    x=df.copy().rename(columns={'gameday':'date'})
    x['sport']='nfl'
    if 'season' in x:x['season']=pd.to_numeric(x.season,errors='coerce')
    x['neutral_site']=x['location'].astype(str).str.lower().eq('neutral').astype(int) if 'location' in x else 0
    return clean(x)

def normalize_football_data(df,league='soccer'):
    required={'Date','HomeTeam','AwayTeam','FTHG','FTAG'}
    if required-set(df):raise ValueError(f'Football-Data missing: {sorted(required-set(df))}')
    x=df.rename(columns={'Date':'date','HomeTeam':'home_team','AwayTeam':'away_team','FTHG':'home_score','FTAG':'away_score'}).copy()
    x['date']=pd.to_datetime(x.date,dayfirst=True,errors='coerce')
    x['sport']=league;x['neutral_site']=0
    # Binary home win model cannot handle draws; these are excluded, not silently labeled away wins.
    return clean(x)

def clean(df):
    required=['date','sport','home_team','away_team','home_score','away_score']
    if set(required)-set(df):raise ValueError('Missing normalized columns')
    x=df.copy();x['date']=pd.to_datetime(x.date,errors='coerce')
    for c in ['home_score','away_score']:x[c]=pd.to_numeric(x[c],errors='coerce')
    x=x.dropna(subset=required)
    x=x[(x.home_team!=x.away_team)&(x.home_score!=x.away_score)].copy()
    if x.empty:raise ValueError('No usable completed non-tied games')
    if 'neutral_site' not in x:x['neutral_site']=0
    keys=['date','sport','home_team','away_team']
    if x.duplicated(keys).any():raise ValueError('Duplicate match identifiers detected')
    cols=required+['neutral_site']+(['season'] if 'season' in x else [])
    return x[cols].sort_values(['sport','date','home_team']).reset_index(drop=True)
