"""Research-only market screening; probabilities must be independently estimated."""
import pandas as pd
REQUIRED={'event_id','sport','selection','p_model','p_market','decimal_odds'}
def screen(df, min_edge=.05, min_ev=.02):
    missing=REQUIRED-set(df.columns)
    if missing: raise ValueError(f'Missing market columns: {sorted(missing)}')
    x=df.copy()
    for c in ('p_model','p_market','decimal_odds'):
        x[c]=pd.to_numeric(x[c],errors='raise')
    if not (x.p_model.between(0,1).all() and x.p_market.between(0,1).all()):
        raise ValueError('Probabilities must be between 0 and 1')
    if not (x.decimal_odds>1).all(): raise ValueError('Odds must exceed 1')
    x['edge_pp']=100*(x.p_model-x.p_market)
    x['ev_per_dollar']=x.p_model*(x.decimal_odds-1)-(1-x.p_model)
    x['research_flag']=(x.edge_pp>=100*min_edge)&(x.ev_per_dollar>=min_ev)
    x['note']='UNVALIDATED: does not account for model uncertainty, liquidity, fees, slippage or correlated exposures'
    return x.sort_values('ev_per_dollar',ascending=False)
