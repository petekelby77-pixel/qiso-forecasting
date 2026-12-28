import importlib.util
import json
from pathlib import Path

import pytest

from qiso import intuition

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('sync_intuition_from_live', ROOT / 'scripts' / 'sync_intuition_from_live.py')
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)


def backup(entries):
    return {'kind': 'qiso-human-intuition-backup', 'version': 1, 'entries': entries, 'count': len(entries),
            'last_auto_grade': None}


def write(path, entries):
    path.write_text(json.dumps({'version': 1, 'entries': entries}), encoding='utf-8')


def entries(path):
    return json.loads(path.read_text(encoding='utf-8'))['entries']


def test_merge_adds_updates_and_is_idempotent(tmp_path):
    p = tmp_path / 'human_intuition.json'
    write(p, [
        {'id': 'a', 'grade': 'PENDING', 'graded_at': None},
        {'id': 'b', 'grade': 'LOSS', 'graded_at': '2026-12-28T17:00:00+00:00'},
        {'id': 'local', 'grade': 'WIN', 'graded_at': '2026-12-28T17:00:00+00:00'},
    ])
    live = backup([
        {'id': 'a', 'grade': 'WIN', 'graded_at': '2026-12-28T18:00:00+00:00', 'final_score': '20-10'},
        {'id': 'b', 'grade': 'PENDING', 'graded_at': None},
        {'id': 'new', 'grade': 'PENDING', 'graded_at': None},
    ])
    assert S.sync(p, live) == {'added': 1, 'updated': 1, 'count': 4, 'live_count': 3}
    by_id = {e['id']: e for e in entries(p)}
    assert by_id['a']['grade'] == 'WIN' and by_id['a']['final_score'] == '20-10'
    assert by_id['b']['grade'] == 'LOSS'
    before = p.read_bytes()
    assert S.sync(p, live)['added'] == 0
    assert p.read_bytes() == before
    S.sync(p, backup([]))
    assert p.read_bytes() == before


def test_newer_live_regrade_is_saved(tmp_path):
    p = tmp_path / 'human_intuition.json'
    write(p, [{'id': 'a', 'grade': 'WIN', 'graded_at': '2026-12-28T17:00:00+00:00'}])
    S.sync(p, backup([{'id': 'a', 'grade': 'LOSS', 'graded_at': '2026-12-28T18:00:00+00:00'}]))
    assert entries(p)[0]['grade'] == 'LOSS'
    S.sync(p, backup([{'id': 'a', 'grade': 'WIN', 'graded_at': '2026-12-28T17:00:00+00:00'}]))
    assert entries(p)[0]['grade'] == 'LOSS'


def test_failures_leave_local_log_unchanged(tmp_path, monkeypatch):
    p = tmp_path / 'human_intuition.json'
    write(p, [{'id': 'a', 'grade': 'LOSS'}])
    before = p.read_bytes()
    for bad in ({}, {'kind': 'qiso-human-intuition-backup', 'entries': ['bad']},
                dict(backup([]), count=2)):
        with pytest.raises(ValueError):
            S.sync(p, bad)
        assert p.read_bytes() == before

    def fail(url):
        raise RuntimeError('offline')
    monkeypatch.setattr(S, 'fetch', fail)
    monkeypatch.setattr('sys.argv', ['sync', '--path', str(p)])
    assert S.main() == 1
    assert p.read_bytes() == before

    p.write_text('not json', encoding='utf-8')
    with pytest.raises(ValueError):
        S.sync(p, backup([]))
    assert p.read_text(encoding='utf-8') == 'not json'


def test_restored_dec27_combo_is_readable(tmp_path, monkeypatch):
    data = json.loads((ROOT / 'data' / 'human_intuition.json').read_text(encoding='utf-8'))
    slip = next(e for e in data['entries'] if e['id'] == '9ab20bbec1e0')
    valid, error = intuition.validate_entry(slip)
    assert error is None and valid is not None
    assert slip['grade'] == 'LOSS'
    assert slip['cost'] == 56.28 and slip['max_payout'] == 214.72
    assert len(slip['legs']) == 7
    assert sum(leg['grade'] == 'WIN' for leg in slip['legs']) == 5
    p = tmp_path / 'copy.json'
    write(p, [slip])
    monkeypatch.setenv('QISO_INTUITION_LOG', str(p))
    assert intuition.export_backup()['entries'] == [slip]
    assert intuition.summary(intuition.load_entries())['record']['loss'] == 1
