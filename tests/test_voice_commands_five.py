"""Five core voice commands: show picks, lock it, what moved, my record, health."""
import json
from pathlib import Path

import pytest

from voice_commands import (
    CORE_COMMANDS,
    classify_command,
    help_spoken_text,
    list_core_commands,
    route_voice_command,
)

SAMPLE_PICKS = [
    {'sport': 'nfl', 'away': 'Dolphins', 'home': 'Packers', 'pick': 'Packers', 'pick_prob': 0.74,
     'sport_status': 'active', 'dk_kalshi_split_flagged': True, 'dk_kalshi_max_gap_pts': 2.2,
     'market_ml_home': -250, 'market_ml_away': 200, 'event_id': 'gp1'},
    {'sport': 'nba', 'away': 'Lakers', 'home': 'Celtics', 'pick': 'Celtics', 'pick_prob': 0.66,
     'sport_status': 'active', 'market_ml_home': -180, 'market_ml_away': 150, 'event_id': 'gp2'},
]


@pytest.fixture
def ctx(tmp_path):
    return {
        'picks': [dict(p) for p in SAMPLE_PICKS],
        'alerts_path': tmp_path / 'alerts.json',
        'cards_dir': tmp_path / 'cards',
        'archive_dir': tmp_path / 'arch',
        'locked_path': tmp_path / 'locked.json',
        'line_shop_path': tmp_path / 'no_shop.json',
        'weather_log': tmp_path / 'no_weather.jsonl',
        'use_confidence_map': False,
    }


def test_core_commands_exact_five():
    assert isinstance(CORE_COMMANDS, tuple)
    assert len(CORE_COMMANDS) == 5
    assert CORE_COMMANDS == ("show picks", "lock it", "what moved", "my record", "health")
    listed = list_core_commands()
    assert [c['command'] for c in listed] == list(CORE_COMMANDS)
    assert all(c['description'] and len(c['description'].split()) >= 3 for c in listed)


@pytest.mark.parametrize("cmd", CORE_COMMANDS)
def test_each_core_command_runs_with_spoken_text_and_data(cmd, ctx):
    res = route_voice_command(cmd, ctx)
    assert res['canonical_command'] == cmd
    assert isinstance(res['spoken_text'], str) and res['spoken_text'].strip()
    assert 'data' in res
    assert 'intent' in res
    assert not any(ch in res['spoken_text'] for ch in ('*', '#', '|', '`'))


def test_show_picks_contents_and_matchup(ctx):
    res = route_voice_command("show picks", ctx)
    assert res['intent'] == 'picks' and len(res['data']) >= 1
    m = route_voice_command("show picks packers", ctx)
    assert m['canonical_command'] == 'show picks'
    assert 'Packers' in m['spoken_text']


def test_lock_it_locks_and_skip_it_skips(ctx):
    locked = route_voice_command("lock it", ctx)
    assert locked['canonical_command'] == 'lock it'
    rows = json.loads(Path(ctx['locked_path']).read_text())
    assert rows and rows[-1]['status'] == 'locked'
    assert 'Locked' in locked['spoken_text']

    ctx2 = dict(ctx)
    ctx2['locked_path'] = Path(ctx['locked_path']).with_name('locked2.json')
    ctx2['current_pick'] = SAMPLE_PICKS[1]
    skipped = route_voice_command("skip it", ctx2)
    assert skipped['canonical_command'] == 'lock it'
    rows2 = json.loads(Path(ctx2['locked_path']).read_text())
    assert rows2[-1]['status'] == 'skipped' and rows2[-1]['pick'] == 'Celtics'


def test_lock_named_pick(ctx):
    res = route_voice_command("lock in celtics", ctx)
    assert res['canonical_command'] == 'lock it'
    rows = json.loads(Path(ctx['locked_path']).read_text())
    assert rows[-1]['pick'] == 'Celtics'


def test_what_moved_combines_sources(ctx):
    res = route_voice_command("what moved", ctx)
    assert res['canonical_command'] == 'what moved'
    assert set(res['data']) >= {'alerts', 'splits', 'line_shop', 'weather'}
    assert len(res['data']['splits']) == 1


def test_my_record_reports_season_record(ctx):
    res = route_voice_command("my record", ctx)
    assert 'season record' in res['spoken_text'].lower()


def test_health_reports_server_database_and_drift(ctx):
    res = route_voice_command("health", ctx)
    assert 'server' in res['spoken_text'].lower()
    assert 'db_backend' in res['data'] and 'drift_alerts' in res['data']


LEGACY = [
    ("top picks", "show picks"), ("morning brief", "show picks"), ("brief", "show picks"),
    ("picks", "show picks"), ("best bet", "show picks"), ("share card", "show picks"),
    ("parlay", "show picks"), ("first screen", "show picks"), ("show me today's NFL picks", "show picks"),
    ("lock", "lock it"), ("lock in", "lock it"), ("take it", "lock it"), ("confirm", "lock it"),
    ("skip it", "lock it"), ("pass", "lock it"),
    ("alerts", "what moved"), ("line moves", "what moved"), ("splits", "what moved"),
    ("shop lines", "what moved"), ("injuries", "what moved"), ("weather", "what moved"),
    ("dismiss alerts", "what moved"), ("what moved overnight", "what moved"),
    ("record", "my record"), ("how am I doing", "my record"), ("clv", "my record"),
    ("bankroll", "my record"), ("archive", "my record"), ("bet log", "my record"),
    ("read my bet log", "my record"), ("rules followed", "my record"), ("rules broken", "my record"),
    ("yesterday's results", "my record"),
    ("status", "health"), ("drift", "health"), ("server", "health"), ("check health", "health"),
    ("doctor", "health"), ("system", "health"), ("server status", "health"),
]


@pytest.mark.parametrize("phrase,expected", LEGACY)
def test_legacy_phrases_route_to_core_command(phrase, expected, ctx):
    assert classify_command(phrase) == expected
    res = route_voice_command(phrase, ctx)
    assert res['canonical_command'] == expected
    assert res['spoken_text'].strip()
    assert 'data' in res


def test_legacy_intents_preserved_for_existing_callers(ctx):
    assert route_voice_command("show me today's NFL picks", ctx)['intent'] == 'picks'
    assert route_voice_command("yesterday's results", ctx)['intent'] == 'yesterday_results'
    assert route_voice_command("what moved overnight", ctx)['intent'] == 'splits'
    assert route_voice_command("what's my record", ctx)['intent'] == 'record_bankroll'
    assert route_voice_command("server status", ctx)['intent'] == 'server_status'
    assert route_voice_command("morning brief", ctx)['intent'] == 'morning_brief'
    assert route_voice_command("first screen", ctx)['intent'] == 'first_screen'


@pytest.mark.parametrize("q", ["help", "commands", "", "blah blah", "tell me a joke"])
def test_help_and_unknown_list_only_five_commands(q, ctx):
    res = route_voice_command(q, ctx)
    assert res['canonical_command'] == 'help'
    assert res['intent'] == 'help'
    spoken = res['spoken_text'].lower()
    for c in CORE_COMMANDS:
        assert c in spoken
    assert [c['command'] for c in res['data']['commands']] == list(CORE_COMMANDS)
    for old in ("overnight splits", "server status", "yesterday's results"):
        assert old not in spoken
    assert help_spoken_text() == res['spoken_text']


def test_every_response_has_canonical_command(ctx):
    for phrase in ["show picks", "lock it", "what moved", "my record", "health", "help", "alerts", "drift"]:
        res = route_voice_command(phrase, dict(ctx))
        assert res['canonical_command'] in set(CORE_COMMANDS) | {'help'}


def test_confidence_map_respected_when_present(ctx):
    pytest.importorskip('qiso.confidence_map')
    ctx = dict(ctx)
    ctx['use_confidence_map'] = True
    ctx['picks'] = ctx['picks'] + [{'sport': 'soccer', 'away': 'Arsenal', 'home': 'Chelsea', 'pick': 'Arsenal',
                                    'pick_prob': 0.80, 'sport_status': 'active'}]
    res = route_voice_command("show picks", ctx)
    assert res['canonical_command'] == 'show picks'
    assert all(str(r.get('sport')) != 'soccer' for r in res['data'])
    assert res['confidence_map']['quieted'] >= 1


def test_line_shop_weather_and_injuries_under_what_moved(ctx, tmp_path):
    shop = tmp_path / 'shop.json'
    shop.write_text(json.dumps({'alerts': [], 'misprice_count': 0}))
    ctx['line_shop_path'] = shop
    assert route_voice_command("shop lines", ctx)['intent'] == 'line_shop'
    assert route_voice_command("weather", ctx)['intent'] == 'weather'
    inj = route_voice_command("injuries", ctx)
    assert inj['canonical_command'] == 'what moved' and inj['intent'] == 'injuries'


def test_bet_log_under_my_record(ctx):
    res = route_voice_command("read my bet log", ctx)
    assert res['canonical_command'] == 'my record'
    assert res['intent'] == 'bet_log'
    assert 'bet log' in res['spoken_text'].lower()


def test_clv_under_my_record(ctx):
    res = route_voice_command("clv", ctx)
    assert res['canonical_command'] == 'my record' and res['intent'] == 'clv'
