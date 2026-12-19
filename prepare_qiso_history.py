"""Normalize the bundled real-world research snapshots for the daily pipeline."""
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent / 'data'
COLUMNS = ['event_id', 'date', 'sport', 'home_team', 'away_team',
           'home_score', 'away_score', 'neutral_site', 'source']


def write(data, sport, source, output):
    data = data.assign(sport=sport, source=source)
    data['neutral_site'] = data.get('neutral_site', 0)
    metadata = [column for column in ('start_utc', 'home_name', 'away_name') if column in data]
    data = data[[*COLUMNS, *metadata]].drop_duplicates()
    if data.event_id.duplicated().any():
        raise ValueError(f'Conflicting results for the same {sport} event ID')
    data.sort_values('date').to_csv(output / f'{sport}.csv', index=False)


def prepare():
    output = DATA / 'qiso_history'
    output.mkdir(exist_ok=True)
    nfl = pd.read_csv(DATA / 'nflverse_games_core.csv').rename(
        columns={'gameday': 'date', 'game_id': 'event_id'})
    nfl['neutral_site'] = nfl.location.str.lower().eq('neutral').astype(int)
    kickoff_path = DATA / 'nfl_verified_kickoff.csv'
    if kickoff_path.exists():
        kickoff = pd.read_csv(kickoff_path)
        nfl = nfl.merge(kickoff.drop(columns='espn_event_id'), on='event_id', how='left', validate='one_to_one')
    write(nfl, 'nfl', 'nflverse', output)

    nhl = pd.read_csv(DATA / 'nhl_schedule.csv')
    nhl = nhl.loc[nhl.gameState.isin(['OFF', 'FINAL']) & nhl.gameType.isin([2, 3])]
    nhl = nhl.rename(columns={'gameId': 'event_id', 'homeTeamAbbrev': 'home_team',
                             'awayTeamAbbrev': 'away_team', 'homeScore': 'home_score',
                             'awayScore': 'away_score'})
    write(nhl, 'nhl', 'NHLdata', output)

    soccer = pd.concat([pd.read_csv(path) for path in sorted((DATA / 'epl').glob('season-*.csv'))])
    soccer = soccer.rename(columns={'Date': 'date', 'HomeTeam': 'home_team',
                                    'AwayTeam': 'away_team', 'FTHG': 'home_score',
                                    'FTAG': 'away_score'})
    soccer['event_id'] = soccer.date + '-' + soccer.home_team + '-' + soccer.away_team
    write(soccer, 'soccer', 'football-datasets', output)


    nba = pd.read_csv(DATA / 'nba_results.csv', dtype={'gameId': str}).rename(
        columns={'gameId': 'event_id', 'hometeamId': 'home_team', 'awayteamId': 'away_team',
                 'homeScore': 'home_score', 'awayScore': 'away_score'})
    write(nba.dropna(subset=['home_score', 'away_score']), 'nba', 'NBA-DATASET', output)

    cbb = pd.read_csv(DATA / 'cbb_results.csv')
    finals = {2015: '2015-04-06', 2016: '2016-04-04', 2017: '2017-04-03',
              2018: '2018-04-02', 2019: '2019-04-08'}
    cbb['date'] = (pd.to_datetime(cbb.Season.map(finals)) +
                   pd.to_timedelta(cbb.DayNum - 154, unit='D')).dt.strftime('%Y-%m-%d')
    winner_is_home = cbb.WLoc.ne('A')
    cbb['home_team'] = cbb.WTeamID.where(winner_is_home, cbb.LTeamID)
    cbb['away_team'] = cbb.LTeamID.where(winner_is_home, cbb.WTeamID)
    cbb['home_score'] = cbb.WScore.where(winner_is_home, cbb.LScore)
    cbb['away_score'] = cbb.LScore.where(winner_is_home, cbb.WScore)
    cbb['neutral_site'] = cbb.WLoc.eq('N').astype(int)
    cbb['event_id'] = cbb.date + '-' + cbb.home_team.astype(str) + '-' + cbb.away_team.astype(str)
    write(cbb, 'cbb', 'kaggleNCAA', output)

    cfb = pd.concat([pd.read_csv(path, low_memory=False) for path in sorted(DATA.glob('cfb-*.csv'))])
    cfb = cfb.loc[cfb.home_division.eq('fbs') | cfb.away_division.eq('fbs')].copy()
    cfb['date'] = (pd.to_datetime(cfb.start_date, utc=True, format='mixed', errors='coerce')
                   .dt.tz_convert('America/Los_Angeles').dt.strftime('%Y-%m-%d'))
    cfb.loc[~cfb.completed.astype(str).str.lower().eq('true'), ['home_points', 'away_points']] = float('nan')
    cfb = cfb.dropna(subset=['date', 'home_id', 'away_id'])
    cfb[['home_id', 'away_id']] = cfb[['home_id', 'away_id']].astype(int)
    cfb = cfb.rename(columns={'game_id': 'event_id', 'home_id': 'home_team', 'away_id': 'away_team',
                             'home_points': 'home_score', 'away_points': 'away_score'})
    write(cfb, 'cfb', 'cfbfastR-data', output)


if __name__ == '__main__':
    prepare()
