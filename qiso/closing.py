"""Research-only closing benchmarks from validated manual two-sided snapshots."""
from datetime import datetime
from .sportsbook import paired_benchmarks


def closing_comparisons(rows, max_close_minutes=15):
    groups = {}
    for row in paired_benchmarks(rows):
        key = tuple(row[k] for k in ('provider','sport','event_id','market','canonical_line','start_utc'))
        groups.setdefault(key, []).append(row)
    results = []
    for group in groups.values():
        group.sort(key=lambda r: datetime.fromisoformat(r['observed_utc']))
        entry, close = group[0], group[-1]
        if len(group) < 2 or entry['observed_utc'] == close['observed_utc']:
            continue
        minutes = (datetime.fromisoformat(close['start_utc']) - datetime.fromisoformat(close['observed_utc'])).total_seconds()/60
        if not 0 < minutes <= max_close_minutes:
            continue
        results.append(dict(entry=entry, closing=close, minutes_before_start=minutes,
            probability_change_pp={s:100*(p-entry['normalized_probabilities'][s]) for s,p in close['normalized_probabilities'].items()},
            status='manual_unverified_proxy', executable=False, research_flag=False))
    return results
