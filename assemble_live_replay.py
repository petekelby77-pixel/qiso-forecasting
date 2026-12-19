"""Assemble the recorded November 2026 slate with compatible source histories."""
from pathlib import Path
from shutil import copy2

import pandas as pd

DATA = Path(__file__).resolve().parent / 'data'
EPL_NAMES = {
    'AFC Bournemouth': 'Bournemouth',
    'Brighton & Hove Albion': 'Brighton',
    'Ipswich Town': 'Ipswich',
    'Leeds United': 'Leeds',
    'Leicester City': 'Leicester',
    'Luton Town': 'Luton',
    'Manchester City': 'Man City',
    'Manchester United': 'Man United',
    'Newcastle United': 'Newcastle',
    'Nottingham Forest': "Nott'm Forest",
    'Tottenham Hotspur': 'Tottenham',
    'West Ham United': 'West Ham',
    'Wolverhampton Wanderers': 'Wolves',
}


def assemble():
    frozen = DATA / 'qiso_history'
    recent = DATA / 'espn_recent'
    destination = DATA / 'live_replay'
    destination.mkdir(exist_ok=True)
    for sport in ('nfl', 'cfb'):
        copy2(frozen / f'{sport}.csv', destination)
    for sport in ('nba', 'nhl', 'cbb'):
        copy2(recent / f'{sport}.csv', destination)

    archive = pd.read_csv(frozen / 'soccer.csv', dtype={'event_id': str})
    feed = pd.read_csv(recent / 'soccer.csv', dtype={'event_id': str})
    for side in ('home', 'away'):
        feed[f'{side}_team'] = feed[f'{side}_name'].replace(EPL_NAMES)
    # Use the feed's canonical event ID and kickoff for recent matches.
    archive = archive.loc[archive.date.lt(feed.date.min())]
    pd.concat([archive, feed], ignore_index=True).to_csv(destination / 'soccer.csv', index=False)


if __name__ == '__main__':
    assemble()
