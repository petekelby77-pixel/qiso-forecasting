"""Convert explicitly retrieved final scoreboard snapshots into paper settlements.
Caller must supply actual retrieval time; cached data is not a live observation.
"""
import pandas as pd
from challenger.prospective_ledger import stamp
from challenger.ledger_cli import ingest

SPORTS={'nfl':'NFL','cfb':'CFB','cbb':'NCAAB','nba':'NBA','nhl':'NHL','soccer':'soccer'}

def reconcile(ledger, frame, sport, observed_at):
    observed=stamp(observed_at)
    canonical=SPORTS[sport]
    if frame.event_id.astype(str).duplicated().any(): raise ValueError('duplicate events')
    # Settlements are shared across versions; retired forecasts must not be stranded.
    pending={}
    for event,start in ledger.db.execute('SELECT event,start FROM forecasts WHERE sport=? AND event NOT IN (SELECT event FROM settlements WHERE sport=?)',(canonical,canonical)):
        pending.setdefault(event,set()).add(start)
    batch=[]; skipped=[]
    for row in frame.itertuples(index=False):
        event=str(row.event_id)
        if event not in pending: continue
        if row.sport!=sport: raise ValueError('sport mismatch')
        if pending[event]!={stamp(row.start_utc)}: skipped.append([event,'start mismatch']); continue
        if pd.isna(row.home_score) or pd.isna(row.away_score): continue
        h,a=float(row.home_score),float(row.away_score)
        if not all(x>=0 and x.is_integer() for x in (h,a)): raise ValueError('invalid score')
        if h==a and sport in {'nba','nhl','cbb','cfb'}: raise ValueError('invalid final tie')
        if observed<=max(pending[event]): raise ValueError('observation precedes start')
        batch.append(dict(kind='settlement',sport=canonical,event=event,settled=observed,outcome=0 if h>a else 2 if h<a else 1))
    ingest(ledger,batch)
    return {'settled':len(batch),'skipped':skipped}
