import csv
from datetime import datetime, timezone
import pytest
from qiso.sportsbook import load_snapshot

BASE=dict(provider='getdown247',sport='nba',event_id='123',market='spread',selection='home',line='-3.5',american_odds='-110',observed_utc='2026-11-25T20:00:00+00:00',start_utc='2026-11-25T22:00:00+00:00')
def run(tmp_path, **changes):
    row=dict(BASE, **changes); p=tmp_path/'odds.csv'
    with p.open('w') as f:
        w=csv.DictWriter(f,fieldnames=row); w.writeheader(); w.writerow(row)
    return load_snapshot(p,datetime(2026,11,25,21,tzinfo=timezone.utc))
def test_manual_snapshot(tmp_path):
    row=run(tmp_path)[0]
    assert row['implied_probability']==pytest.approx(110/210)
    assert not row['research_flag'] and not row['executable']
@pytest.mark.parametrize('changes',[{'american_odds':'NaN'},{'american_odds':'99'},{'line':'3.2'},{'observed_utc':'2026-11-25T23:00:00+00:00'},{'observed_utc':'2026-11-25T20:00:00'},{'selection':'over'}])
def test_invalid(tmp_path,changes):
    with pytest.raises(ValueError): run(tmp_path,**changes)

from qiso.sportsbook import paired_benchmarks

def test_exact_pair(tmp_path):
    home = run(tmp_path)[0]
    away = run(tmp_path, selection='away', line='3.5')[0]
    result = paired_benchmarks([home, away])[0]
    assert result['normalized_probabilities'] == {'home': .5, 'away': .5}
    assert result['overround'] == pytest.approx(2*110/210-1)
    assert not result['research_flag'] and not result['executable']

@pytest.mark.parametrize('changes',[{'line':'-3.5'}, {'observed_utc':'2026-11-25T20:01:00+00:00'}, {'start_utc':'2026-11-25T23:00:00+00:00'}, {'event_id':'456'}])
def test_mismatched_pair(tmp_path, changes):
    home = run(tmp_path)[0]
    away = run(tmp_path, **dict({'selection':'away','line':'3.5'}, **changes))[0]
    assert paired_benchmarks([home, away]) == []

def test_push_and_nfl_tie_excluded(tmp_path):
    assert not paired_benchmarks([run(tmp_path,line='-3')[0],run(tmp_path,selection='away',line='3')[0]])
    assert not paired_benchmarks([run(tmp_path,sport='nfl',market='moneyline',line='')[0],run(tmp_path,sport='nfl',market='moneyline',line='',selection='away')[0]])
