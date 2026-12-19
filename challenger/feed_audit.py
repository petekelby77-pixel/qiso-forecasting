"""Audit schedule caches without treating cached fixtures as live observations."""
import argparse, json
from pathlib import Path
import pandas as pd
from qiso.feeds import LEAGUES, fetch_scoreboards

def audit(frame, as_of):
    now=pd.Timestamp(as_of)
    if now.tzinfo is None: raise ValueError('timezone required')
    starts=pd.to_datetime(frame.start_utc,utc=True,errors='raise')
    if frame.event_id.duplicated().any(): raise ValueError('duplicate event IDs')
    complete=frame.home_score.notna() & frame.away_score.notna()
    partial=frame.home_score.notna() ^ frame.away_score.notna()
    if partial.any(): raise ValueError('partial scores')
    if (complete & (starts>=now)).any(): raise ValueError('future completed game')
    past=complete & (starts<now)
    upcoming=~complete & (starts>now)
    return {'rows':len(frame),'completed':int(past.sum()),'upcoming_cached':int(upcoming.sum()),'past_unresolved':int((~complete & (starts<=now)).sum()),'last_completed_start':starts[past].max().isoformat() if past.any() else None,'live_verified':False}

def run(root, as_of, probe=False):
    result={}
    for sport in LEAGUES:
        path=root/'data/espn_recent'/f'{sport}.csv'
        item=audit(pd.read_csv(path,dtype={'event_id':str}),as_of) if path.exists() else {'status':'missing cache','live_verified':False}
        if probe:
            try:
                day=pd.Timestamp(as_of).tz_convert('America/Los_Angeles').date()
                fresh=fetch_scoreboards(sport,day,day)
                item['probe']={'status':'retrieved','audit':audit(fresh,as_of)}
            except Exception as exc: item['probe']={'status':'failed','error':str(exc)}
        result[sport]=item
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--as-of',required=True); p.add_argument('--probe',action='store_true'); a=p.parse_args()
    print(json.dumps(run(Path(__file__).resolve().parents[1],a.as_of,a.probe),indent=2))
