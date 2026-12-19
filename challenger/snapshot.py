"""Capture raw scoreboard responses with provenance; never relabel cached data as live."""
import argparse, hashlib, json
from datetime import datetime, timezone, date
from pathlib import Path
from urllib.parse import urlencode
from qiso.feeds import LEAGUES, get_json, scoreboard
from challenger.prospective_ledger import stamp

def capture(sport, day, directory, fetch=get_json):
    day=date.fromisoformat(day)
    query={'dates':day.strftime('%Y%m%d'),'limit':500}
    if sport in {'cbb','cfb'}: query['groups']=50 if sport=='cbb' else 90
    url=f'https://site.api.espn.com/apis/site/v2/sports/{LEAGUES[sport]}/scoreboard?{urlencode(query)}'
    payload=fetch(url)
    observed=datetime.now(timezone.utc).isoformat()
    if len(payload['events'])>=500: raise ValueError('event limit reached')
    scoreboard(payload,sport)
    raw=json.dumps(payload,sort_keys=True,separators=(',',':')).encode()
    digest=hashlib.sha256(raw).hexdigest()
    envelope={'sport':sport,'day':day.isoformat(),'url':url,'observed_at':observed,'sha256':digest,'payload':payload}
    directory=Path(directory); directory.mkdir(parents=True,exist_ok=True)
    path=directory/f'{sport}_{day}_{observed.replace(":", "-")}_{digest[:12]}.json'
    with path.open('x') as f: json.dump(envelope,f)
    return path

def load(path):
    e=json.loads(Path(path).read_text()); stamp(e['observed_at'])
    raw=json.dumps(e['payload'],sort_keys=True,separators=(',',':')).encode()
    if hashlib.sha256(raw).hexdigest()!=e['sha256']: raise ValueError('payload digest mismatch')
    return scoreboard(e['payload'],e['sport']),e['observed_at']

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('sport',choices=LEAGUES); p.add_argument('day'); p.add_argument('directory'); a=p.parse_args(); print(capture(a.sport,a.day,a.directory))
