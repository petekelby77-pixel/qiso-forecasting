"""Fetch a public historical NFL schedule and normalize completed games.

Network is required. Never substitute synthetic games when a download fails.
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
import pandas as pd

SOURCES = {
    'nflverse_games': {
        'url': 'https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv',
        'license_note': 'Check source repository license and attribution before reuse.',
        'sport': 'nfl',
    },
}

def normalize_nfl(df):
    required = {'gameday', 'home_team', 'away_team', 'home_score', 'away_score'}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f'NFL dataset missing columns: {sorted(missing)}')
    out = df.rename(columns={'gameday': 'date'}).copy()
    out['sport'] = 'nfl'
    out['date'] = pd.to_datetime(out['date'], errors='coerce')
    for c in ('home_score', 'away_score'):
        out[c] = pd.to_numeric(out[c], errors='coerce')
    out = out.dropna(subset=['date', 'home_team', 'away_team', 'home_score', 'away_score'])
    out = out[out['home_team'] != out['away_team']].copy()
    # Tied games cannot be represented by the binary home-win target; exclude them.
    out = out[out.home_score != out.away_score]
    out['neutral_site'] = 0
    if 'location' in out:
        out['neutral_site'] = out['location'].astype(str).str.lower().eq('neutral').astype(int)
    return out[['date','sport','home_team','away_team','home_score','away_score','neutral_site']].sort_values('date').reset_index(drop=True)

def ingest(source, output, timeout=25):
    cfg = SOURCES[source]
    request = Request(cfg['url'], headers={'User-Agent': 'QISO-research/0.6'})
    with urlopen(request, timeout=timeout) as response:
        raw = response.read()
    if not raw:
        raise RuntimeError('Empty source response')
    import io
    normalized = normalize_nfl(pd.read_csv(io.BytesIO(raw), low_memory=False))
    if normalized.empty:
        raise RuntimeError('No completed non-tied games found')
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    normalized.to_csv(target, index=False)
    provenance = {
        'source': source, 'source_url': cfg['url'],
        'downloaded_utc': datetime.now(timezone.utc).isoformat(),
        'source_sha256': hashlib.sha256(raw).hexdigest(),
        'normalized_rows': len(normalized), 'first_game': str(normalized.date.min().date()),
        'last_game': str(normalized.date.max().date()),
        'license_note': cfg['license_note'],
    }
    target.with_suffix('.provenance.json').write_text(json.dumps(provenance, indent=2))
    return provenance

if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--source', choices=sorted(SOURCES), default='nflverse_games')
    p.add_argument('--output', default='data/nfl_real.csv')
    p.add_argument('--timeout', type=int, default=25)
    args=p.parse_args()
    print(json.dumps(ingest(args.source,args.output,args.timeout),indent=2))
