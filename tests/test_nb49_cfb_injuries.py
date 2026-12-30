"""NB-49: stale ESPN CFB injury feed -> fresh KOOGA bowl opt-out tracker fallback + /daily stale flag."""
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qiso import cfb_availability as CFB  # noqa: E402
from qiso import injury_adjust as ia  # noqa: E402
from qiso import injury_report as IR  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'kooga_bowl_opt_outs.html'
STALE_ESPN = ('sport,team_id,team,player,position,status,out,questionable,key_position,updated,note\n'
              'cfb,57,Florida Gators,Kahleil Jackson,WR,Out,True,False,False,2020-11-21T18:31Z,x\n'
              'cfb,258,Virginia Cavaliers,Will Bettridge,PK,Active,False,False,False,2022-11-03T01:19Z,x\n')
NOW = datetime(2026, 12, 26, 20, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setenv('QISO_OFFLINE', '1')


def _page():
    return FIXTURE.read_text(encoding='utf-8')


def _kooga_frame():
    return CFB.rows_to_frame(CFB.parse_tracker(_page())['rows'])


def _write_kooga(inj_dir: Path, df=None):
    inj_dir.mkdir(parents=True, exist_ok=True)
    CFB.write_csv(_kooga_frame() if df is None else df, inj_dir / 'cfb_kooga.csv')


def test_parser_extracts_date_games_teams_and_players():
    parsed = CFB.parse_tracker(_page())
    assert parsed['date_modified'] == '2026-12-26'
    assert len(parsed['games']) == 24
    assert len(parsed['rows']) == 426
    fenway = [g for g in parsed['games'] if g['game'] == 'Fenway Bowl'][0]
    assert fenway['teams'] == ['James Madison', 'Pittsburgh']
    df = CFB.rows_to_frame(parsed['rows'])
    assert list(df.columns) == CFB.COLUMNS
    assert set(df['source']) == {'KOOGA bowl opt-out tracker'}
    assert set(df['updated']) == {'2026-12-26T12:00Z'}


def test_reason_mapping():
    assert CFB.reason_to_status('injured') == 'Out'
    assert CFB.reason_to_status('opted out') == 'Out'
    assert CFB.reason_to_status('transfer portal') == 'Out'
    assert CFB.reason_to_status('left the team') == 'Out'
    assert CFB.reason_to_status('not on the bowl roster') == 'Out'
    assert CFB.reason_to_status('suspended') == 'Out'
    assert CFB.reason_to_status('doubtful') == 'Doubtful'
    assert CFB.reason_to_status('questionable') == 'Questionable'
    assert CFB.reason_to_status('expected to opt out') == 'Questionable'
    assert CFB.reason_to_status('transfer portal, undecided') == 'Questionable'


def test_pitt_heintschel_is_out():
    df = _kooga_frame()
    pitt = df[df['team'] == 'Pittsburgh']
    qb = pitt[pitt['player'] == 'Mason Heintschel']
    assert len(qb) == 1 and qb.iloc[0]['status'] == 'Out' and qb.iloc[0]['position'] == 'QB'
    outs = ia.team_outs(df, 'cfb', None, 'Pittsburgh Panthers')
    assert 'Mason Heintschel' in {o['player'] for o in outs}


def test_name_prefix_matching():
    df = _kooga_frame()
    assert CFB.match_team(df, 'Pittsburgh Panthers') == 'Pittsburgh'
    assert CFB.match_team(df, 'James Madison Dukes') == 'James Madison'
    assert CFB.match_team(df, 'North Carolina Tar Heels') == 'North Carolina'
    assert CFB.match_team(df, 'Central Michigan Chippewas') == 'Central Michigan'
    assert CFB.match_team(df, 'Virginia Cavaliers') == 'Virginia'
    assert CFB.match_team(df, 'Virginia Tech Hokies') == 'Virginia Tech'
    assert CFB.match_team(df, 'Miami Hurricanes') == 'Miami'
    assert CFB.match_team(df, 'Miami (OH) RedHawks') is None
    assert CFB.match_team(df, 'Texas Tech Red Raiders') is None
    assert CFB.match_team(df, 'Ohio State Buckeyes') is None


def test_freshness_two_day_rule():
    df = _kooga_frame()
    assert CFB.is_fresh(df, NOW)
    assert CFB.is_fresh(df, datetime(2026, 12, 28, 23, 0, tzinfo=timezone.utc))
    assert not CFB.is_fresh(df, datetime(2026, 12, 29, 1, 0, tzinfo=timezone.utc))


def test_stale_espn_plus_fresh_kooga_adjusts_cfb(tmp_path):
    (tmp_path / 'cfb.csv').write_text(STALE_ESPN)
    _write_kooga(tmp_path)
    feed, note = ia.load_injury_feed('cfb', tmp_path, now=NOW)
    assert feed is not None and 'KOOGA' in note and ia.is_cfb_fallback(feed)
    df = pd.DataFrame([{'sport': 'cfb', 'event_id': '401874418', 'away': 'James Madison Dukes',
                        'home': 'Pittsburgh Panthers', 'model_home_spread': 13.11, 'market_home_spread': 8.5,
                        'p_home': 0.1623, 'pick': 'James Madison Dukes', 'pick_prob': 0.8377,
                        'ats_lean': 'James Madison Dukes -8.5', 'injury_flags': ''}])
    ids = {('cfb', '401874418'): ('221', '256')}  # ESPN ids exist, KOOGA must still match by name
    out = ia.adjust_frame(df, '2026-12-26', ids=ids, feeds={'cfb': (feed, note)})
    r = out.iloc[0]
    assert r['inj_status'] == 'ADJUSTED'
    assert 'Mason Heintschel' in r['inj_home_out']
    assert 'KOOGA' in r['inj_note']
    assert r['inj_spread_delta'] > 0  # Pitt (home) missing more -> home spread moves up
    assert r['raw_model_home_spread'] == 13.11
    again = ia.adjust_frame(out, '2026-12-26', ids=ids, feeds={'cfb': (feed, note)})
    assert again.iloc[0]['model_home_spread'] == pytest.approx(r['model_home_spread'])


def test_stale_kooga_keeps_unavailable(tmp_path):
    (tmp_path / 'cfb.csv').write_text(STALE_ESPN)
    old = _kooga_frame().copy()
    old['updated'] = '2026-12-20T12:00Z'
    _write_kooga(tmp_path, old)
    feed, note = ia.load_injury_feed('cfb', tmp_path, now=NOW)
    assert feed is None and 'stale' in note


def test_missing_espn_file_uses_kooga(tmp_path):
    _write_kooga(tmp_path)
    feed, note = ia.load_injury_feed('cfb', tmp_path, now=NOW)
    assert feed is not None and ia.is_cfb_fallback(feed)


def _picks_copy(tmp_path):
    picks = tmp_path / 'picks'
    picks.mkdir()
    src = ROOT / 'reports/daily/picks/picks-v2-2026-12-26.csv'
    if not src.exists():
        src = IR.latest_picks()[0]
    shutil.copy(src, picks / src.name)
    return picks


def test_injury_report_cfb_live_with_kooga(tmp_path):
    inj = tmp_path / 'inj'
    inj.mkdir()
    (inj / 'cfb.csv').write_text(STALE_ESPN)
    _write_kooga(inj)
    rep = IR.build_report(picks_dir=_picks_copy(tmp_path), inj_dir=inj, now=NOW)
    cov = rep['coverage']['cfb']
    assert cov['live'] is True and 'KOOGA bowl opt-out tracker' in cov['note'] and '2026-12-26' in cov['note']
    fenway = [g for g in rep['games'] if g['sport'] == 'cfb' and 'Pittsburgh' in g['home']]
    assert fenway, 'Fenway Bowl game missing from report'
    g = fenway[0]
    assert g['has_data']
    assert 'Mason Heintschel' in {p['player'] for p in g['home_players']}
    assert g['away_players']
    doc = IR.render_injury_report_page(rep)
    assert 'Mason Heintschel' in doc and 'KOOGA bowl opt-out tracker' in doc


def test_injury_report_stale_kooga_not_live(tmp_path):
    inj = tmp_path / 'inj'
    inj.mkdir()
    (inj / 'cfb.csv').write_text(STALE_ESPN)
    old = _kooga_frame().copy()
    old['updated'] = '2026-12-01T12:00Z'
    _write_kooga(inj, old)
    rep = IR.build_report(picks_dir=_picks_copy(tmp_path), inj_dir=inj, now=NOW)
    assert rep['coverage']['cfb']['live'] is False


DAILY_ROWS = (
    '<html><head></head><body><table>'
    '<tr data-league="CFB" data-top="1"><td><strong>CFB</strong></td><td>James Madison Dukes @ Pittsburgh Panthers</td>'
    '<td><strong>James Madison Dukes</strong></td><td><span class="badge high">High</span></td>'
    '<td class="muted">x<div class="inj-cell"><span class="inj-detail">Injury adjustment: unavailable</span></div></td></tr>'
    '<tr data-league="CBB" data-top="0"><td><strong>CBB</strong></td><td>A @ B</td>'
    '<td class="muted">x<div class="inj-cell"><span class="inj-detail">Injury adjustment: unavailable</span></div></td></tr>'
    '<tr data-league="NBA" data-top="0"><td><strong>NBA</strong></td><td>C @ D</td>'
    '<td class="muted">x<div class="inj-cell"><span class="badge inj-adj">Injury-Adjusted &middot; Adj: +0.2 pts</span></div></td></tr>'
    '</table></body></html>')


def test_daily_stale_badge_and_cfb_kooga_overlay(tmp_path):
    inj = tmp_path / 'inj'
    inj.mkdir()
    (inj / 'cfb.csv').write_text(STALE_ESPN)
    out = ia.inject_daily_injury_flags(DAILY_ROWS, inj_dir=inj, now=NOW)
    # no KOOGA available: both unavailable rows flagged stale, adjusted NBA row untouched
    assert out.count('injury data stale</span>') == 2
    _write_kooga(inj)
    out = ia.inject_daily_injury_flags(DAILY_ROWS, inj_dir=inj, now=NOW)
    assert out.count('injury data stale</span>') == 1  # CBB only
    assert 'CFB availability' in out and 'Mason Heintschel' in out or 'Pittsburgh Panthers out' in out
    assert 'Pittsburgh Panthers out' in out
    assert ia.inject_daily_injury_flags(out, inj_dir=inj, now=NOW) == out  # idempotent
