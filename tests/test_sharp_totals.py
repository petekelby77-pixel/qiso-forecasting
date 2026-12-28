import json
import time
from datetime import datetime, timedelta, timezone

from qiso import sharp_totals as st


def game(over_bets=60, over_money=75, start=None):
    start = start or st.now_utc() + timedelta(hours=3)
    return {
        'sport': 'nba', 'source_event': 'nba/1', 'away': 'Pelicans', 'home': 'Raptors',
        'start_utc': start.isoformat(),
        'markets': {'total': {
            'available': True, 'side_a': 'Over (o222.5)', 'side_b': 'Under (u222.5)',
            'tickets_a': over_bets, 'tickets_b': 100-over_bets,
            'money_a': over_money, 'money_b': 100-over_money,
        }},
    }


def test_badges_and_staleness():
    now = st.now_utc()
    g = st.normalize_game(game(start=now+timedelta(hours=30)), now)
    assert st.evaluate('Over (lean)', g, now) == 'Sharp agrees'
    assert st.evaluate('Under (clear)', g, now) == 'Sharp against'
    assert st.evaluate('Pass', g, now) == 'No signal'
    assert st.evaluate('Over', None, now) == 'No signal'
    assert st.evaluate('Over', g, now+timedelta(hours=25)) == 'No signal'
    even = st.normalize_game(game(50, 50), now)
    assert st.evaluate('Over', even, now) == 'No signal'
    assert st.normalize_game(game(start=now-timedelta(minutes=1)), now) is None


def test_capture_appends_daily_history_and_fails_safe(tmp_path, monkeypatch):
    monkeypatch.setattr(st.ss, 'parse_consensus_html',
                        lambda page, sport: [game()] if sport == 'nba' else [])
    picks = [{
        'sport': 'nba', 'event_id': '1', 'away': 'New Orleans Pelicans', 'home': 'Toronto Raptors',
        'start_pt': (st.now_utc()+timedelta(hours=3)).astimezone(st.PT).strftime('%Y-%m-%d %H:%M %Z'),
        'over_under_pick': 'Over (lean)', 'market_total': '222.5',
    }]
    first = st.capture(tmp_path, fetch=lambda url: 'page', picks=picks)
    second = st.capture(tmp_path, fetch=lambda url: 'page', picks=picks)
    assert first['games'][0]['badge'] == 'Sharp agrees'

    def fail(url):
        raise TimeoutError('offline')
    third = st.capture(tmp_path, fetch=fail, picks=picks)
    assert all(v.startswith('failed') for v in third['status'].values())
    history = st.load_history(tmp_path)
    assert len(history) == 3
    assert st.latest_games(history)[0]['captured_at_utc'] == second['games'][0]['captured_at_utc']
    assert st.merge_snapshots(history, tmp_path) == 0
    assert picks[0]['over_under_pick'] == 'Over (lean)'


def test_fetch_has_overall_deadline():
    def slow(url):
        time.sleep(.3)
        return ''
    start = time.monotonic()
    games, status = st.fetch_current(fetch=slow, total_timeout=.05)
    assert time.monotonic()-start < .25
    assert not games
    assert set(status) == set(st.ss.LEAGUE_PATHS)
    assert all(v == 'failed: timeout' for v in status.values())


def test_daily_injection_preserves_existing_content(tmp_path):
    now = st.now_utc()
    start = now + timedelta(hours=2)
    g = st.normalize_game(game(start=start), now)
    directory = tmp_path/'history'
    st.merge_snapshots([{'id':'a','captured_at_utc':now.isoformat(),'games':[g]}], directory)
    daily = tmp_path/'daily'
    (daily/'picks').mkdir(parents=True)
    day = now.astimezone(st.PT).date().isoformat()
    local = start.astimezone(st.PT).strftime('%Y-%m-%d %H:%M')
    (daily/'picks'/f'picks-{day}.csv').write_text(
        'sport,event_id,start_pt,away,home,over_under_pick,market_total' + '\n'
        + f'nba,1,{local},New Orleans Pelicans,Toronto Raptors,Under (lean),222.5' + '\n')
    cells = ['<strong>NBA</strong>', 'New Orleans Pelicans @ Toronto Raptors', 'Raptors',
             'Low', 'spread', 'Under (lean) (220.0 vs 222.5)', '—', '—', 'injury']
    row = '<tr data-league="NBA"><td>' + '</td><td>'.join(cells) + '</td></tr>'
    doc = f'<html><head></head><body><p>Slate date: {day}</p><table>{row}</table></body></html>'
    out = st.inject_daily(doc, directory=directory, daily=daily, now=now)
    assert 'Sharp against' in out
    assert 'Under 222.5: 40% bets / 25% money' in out
    assert st.inject_daily(out, directory=directory, daily=daily, now=now) == out
    # The detail contains nested divs; compare by removing the exact inserted block instead.
    block = st.badge_html('Under', g, now)
    assert out.replace(block, '').replace(st.CSS, '') == doc
