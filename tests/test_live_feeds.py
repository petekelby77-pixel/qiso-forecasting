"""SYNTHETIC fixtures only (hand-built ESPN/Odds-API-shaped payloads); no network access."""
import json
from datetime import datetime, timedelta, timezone
import pandas as pd
import pytest
from qiso import live_feeds as lf
from qiso.sportsbook import load_snapshot

START = (datetime.now(timezone.utc) + timedelta(hours=5)).replace(microsecond=0)
OBS = datetime.now(timezone.utc).isoformat()

def side(close, open_=None): return {'close': close, 'open': open_ or close}

def event(eid='syn1', state='pre', home_score='0', away_score='0', soccer=False):
    odds = {'provider': {'name': 'DraftKings'}, 'overUnder': 48.5,
            'moneyline': {'home': side({'odds': '-150'}), 'away': side({'odds': '+130'}), **({'draw': side({'odds': '+250'})} if soccer else {})},
            'pointSpread': {'home': side({'line': '-3.5', 'odds': '-110'}), 'away': side({'line': '+3.5', 'odds': 'EVEN'})},
            'total': {'over': side({'line': 'o48.5', 'odds': '-105'}), 'under': side({'line': 'u48.5', 'odds': '-115'})}}
    return {'id': eid, 'competitions': [{'date': START.isoformat().replace('+00:00', 'Z'),
            'status': {'type': {'state': state, 'name': 'STATUS_IN_PROGRESS' if state == 'in' else 'STATUS_SCHEDULED', 'shortDetail': 'Q3 5:12', 'completed': state == 'post'}},
            'competitors': [{'homeAway': 'home', 'score': home_score, 'team': {'id': '1', 'displayName': 'Synthetic Home'}},
                            {'homeAway': 'away', 'score': away_score, 'team': {'id': '2', 'displayName': 'Synthetic Away'}}],
            'odds': [odds]}]}

def test_odds_rows_parse_and_load(tmp_path):
    rows = lf.odds_rows({'events': [{}, event(), event('syn2', state='in')]}, 'nfl', OBS)
    assert {r['event_id'] for r in rows} == {'syn1'}            # in-progress game excluded
    got = {(r['market'], r['selection']): (r['line'], r['american_odds']) for r in rows}
    assert got[('spread', 'away')] == (3.5, 100) and got[('total', 'over')] == (48.5, -105) and got[('moneyline', 'home')] == ('', -150)
    p = tmp_path / 'snap.csv'; pd.DataFrame(rows, columns=lf.ODDS_COLUMNS).to_csv(p, index=False)
    loaded = load_snapshot(p)
    assert len(loaded) == 6 and all(r['status'] == 'feed_unverified' and not r['executable'] for r in loaded)

def test_soccer_draw_and_status():
    rows = lf.odds_rows({'events': [event(soccer=True)]}, 'soccer', OBS)
    assert ('moneyline', 'draw') in {(r['market'], r['selection']) for r in rows}
    st = lf.status_rows({'events': [event(state='in', home_score='14', away_score='10')]}, 'nfl')[0]
    assert st['state'] == 'in' and st['home_score'] == '14' and st['detail'] == 'Q3 5:12'

def test_injury_rows_and_flags():
    payload = {'injuries': [{'id': '1', 'displayName': 'Synthetic Home', 'injuries': [
        {'status': 'Out', 'date': OBS, 'shortComment': 'synthetic', 'athlete': {'displayName': 'Syn QB', 'position': {'abbreviation': 'QB'}}},
        {'status': 'Questionable', 'date': OBS, 'athlete': {'displayName': 'Syn WR', 'position': {'abbreviation': 'WR'}}}]}]}
    rows = lf.injury_rows(payload, 'nfl')
    assert rows[0]['out'] and rows[0]['key_position'] and rows[1]['questionable'] and not rows[1]['out']
    import export_picks as ep
    inj = {('nfl', '1'): rows}
    flags, key_out = ep.injury_flags('nfl', '1', 'Synthetic Home', inj)
    assert key_out and 'KEY QB Syn QB Out' in flags[0]

def test_raw_envelope_checksum_and_dedupe(tmp_path):
    p = lf.save_raw(tmp_path, 'scoreboard', 'nfl', 'http://synthetic', {'events': []}, OBS)
    assert lf.verify_raw(p)['kind'] == 'scoreboard'
    assert lf.save_raw(tmp_path, 'scoreboard', 'nfl', 'http://synthetic', {'events': []}, OBS) is None

def test_odds_api_optional(tmp_path, monkeypatch):
    monkeypatch.delenv('THE_ODDS_API_KEY', raising=False)
    assert lf.odds_api_rows('nfl', [], tmp_path) == []
    payload = [{'home_team': 'Synthetic Home', 'away_team': 'Synthetic Away', 'commence_time': START.isoformat(),
                'bookmakers': [{'key': 'fanduel', 'markets': [{'key': 'totals', 'outcomes': [{'name': 'Over', 'price': -110, 'point': 47.5}]},
                                                              {'key': 'h2h', 'outcomes': [{'name': 'Synthetic Home', 'price': -140}]}]}]}]
    rows = lf.odds_api_rows('nfl', [{'event_id': 'syn1', 'home_name': 'Synthetic Home', 'away_name': 'Synthetic Away'}], tmp_path,
                            key='synthetic-key', fetch=lambda url: payload)
    assert {(r['provider'], r['market'], r['selection']) for r in rows} == {('oddsapi:fanduel', 'total', 'over'), ('oddsapi:fanduel', 'moneyline', 'home')}
    raw = next(tmp_path.rglob('*.gz')); assert 'synthetic-key' not in lf.verify_raw(raw)['url']

def test_live_update_end_to_end(tmp_path, monkeypatch):
    import live_update
    monkeypatch.delenv('THE_ODDS_API_KEY', raising=False)
    def fetch(url):
        if url.endswith('/injuries'): return {'injuries': []}
        return {'events': [event()]}
    s = live_update.update(['nfl'], 1, live=tmp_path / 'live', snapshot=tmp_path / 'snap.csv', fetch=fetch)
    assert s['coverage']['nfl']['with_total'] == 1 and s['feeds']['nfl']['espn_scoreboard'] == 'ok'
    m = pd.read_csv(tmp_path / 'live' / 'market_latest.csv')
    assert m.loc[0, 'total'] == 48.5 and m.loc[0, 'spread_home'] == -3.5
    assert len(load_snapshot(tmp_path / 'snap.csv')) == 6

def test_ou_call():
    import export_picks as ep
    p, diff, call = ep.ou_call('nfl', 45.0, [35.0, 55.0], 40.5)
    assert call == 'Over (clear)' and diff == 4.5 and p > 0.6
    assert ep.ou_call('nba', 220.0, [200, 240], None)[2] == 'no market total'
    assert ep.ou_call('nba', 220.0, [200, 240], 221.5)[2] == 'Under (lean)'
