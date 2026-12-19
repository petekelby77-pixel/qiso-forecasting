import pandas as pd
REQUIRED={'date','sport','home_team','away_team','home_score','away_score'}
def load_games(path):
    df=pd.read_csv(path);missing=REQUIRED-set(df.columns)
    if missing:raise ValueError(f'Missing columns: {sorted(missing)}')
    df['date']=pd.to_datetime(df.date,errors='coerce');df['home_score']=pd.to_numeric(df.home_score,errors='coerce');df['away_score']=pd.to_numeric(df.away_score,errors='coerce')
    df=df.dropna(subset=['date','home_score','away_score']).copy();df['sport']=df.sport.astype(str).str.lower()
    if 'season' in df:
        df['season'] = pd.to_numeric(df['season'], errors='coerce')
    if (df.home_team==df.away_team).any():raise ValueError('Home and away teams match in a row.')
    return df.sort_values(['sport','date']).reset_index(drop=True)
def validate_candidates(df):
    req={'event_id','sport','market','selection','p_model','p_market','decimal_odds'};missing=req-set(df.columns)
    if missing:raise ValueError(f'Missing columns: {sorted(missing)}')
    for c in ('p_model','p_market'):
        df[c]=pd.to_numeric(df[c],errors='raise')
        if not df[c].between(0,1).all():raise ValueError(f'{c} must be in [0,1]')
    df['decimal_odds']=pd.to_numeric(df.decimal_odds,errors='raise')
    if (df.decimal_odds<=1).any():raise ValueError('Decimal odds must exceed 1')
    if 'risk_group' not in df:df['risk_group']=df.event_id
    return df
