"""Checks for the public research dataset (dataset/qiso_track_record.csv)."""
import csv
import re
from pathlib import Path

import export_research_dataset as ex

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'dataset' / 'qiso_track_record.csv'


def load():
    with open(DATA, newline='') as fh:
        reader = csv.DictReader(fh)
        return reader.fieldnames, list(reader)


def test_columns_and_ids():
    cols, rows = load()
    assert cols == ex.COLUMNS
    ids = [r['record_id'] for r in rows]
    assert len(ids) == len(set(ids))
    assert len(rows) > 0


def test_values_are_valid():
    _, rows = load()
    for r in rows:
        assert r['source'] in {'prospective_ledger', 'daily_picks_csv', 'notion_qiso_runs'}
        assert r['pick_type'] in {'winner', 'spread', 'total'}
        assert r['result'] in {'win', 'loss', 'push'}
        assert r['sport'] in {'NFL', 'NBA', 'CFB', 'CBB', 'NHL', 'SOCCER'}
        assert re.fullmatch(r'\d{4}-\d{2}-\d{2}', r['game_date'])
        assert re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z', r['pregame_timestamp'])
        assert re.fullmatch(r'\d+-\d+', r['final_score'])
        assert r['confidence_label'] in {'', 'High', 'Medium', 'Low'}
        assert r['tier_abc'] in {'', 'A', 'B', 'C'}
        assert None not in r.values() and all(v is not None for v in r.values())


def test_no_private_fields():
    text = DATA.read_text().lower()
    for bad in ['notion.com', 'http', 'bankroll', 'stake', '$', 'reason', '@gmail', 'kelby']:
        assert bad not in text, bad
    cols, _ = load()
    assert not any(c in cols for c in ['notes', 'reason', 'stake', 'bankroll', 'url'])


def test_known_records():
    _, rows = load()
    daily = [r for r in rows if r['source'] == 'daily_picks_csv']
    assert sum(r['result'] == 'win' for r in daily) == 170
    assert sum(r['result'] == 'loss' for r in daily) == 140
    ledger = [r for r in rows if r['source'] == 'prospective_ledger']
    assert len(ledger) == 1334


def test_daily_score_parser_handles_names_with_digits_and_prefixes():
    abbr = {}
    assert ex.daily_scores('76ers 93, Rockets 131', '76ers', 'Rockets', 'NBA', abbr) == (93, 131)
    assert ex.daily_scores('Georgia Tech 0, Georgia 63', 'Georgia Tech', 'Georgia', 'CFB', abbr) == (0, 63)
    assert ex.daily_scores('TOR 117-111 (total 228)', 'Hornets', 'Raptors', 'NBA',
                           {('nba', 'TOR'): 'Toronto Raptors', ('nba', 'CHA'): 'Charlotte Hornets'}) == (111, 117)
    assert ex.pick_side('georgia', 'Georgia Tech', 'Georgia') == (False, True)
