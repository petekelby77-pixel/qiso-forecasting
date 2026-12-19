"""Record frozen-candidate paper forecasts for today's real fixtures into the prospective ledger.

Bridges the two halves of the project that were never connected:
  * daily_qiso.py produces pregame QISO score-model forecasts for ESPN fixtures;
  * challenger/prospective_ledger.py holds the frozen prospective protocol (v0.9 manifest).

For each pregame fixture in a daily report this script recomputes the *frozen* challenger
candidate named in challenger/results/prospective_freeze.json, using only completed ESPN
results dated before the fixture's Pacific date, and records it as the ledger forecast. The
QISO score-model three-way probability from the same report is stored as the paired baseline.

Frozen challenger code is imported, never modified (its SHA-256 is verified first).
Timestamps are the report's own generated_at_utc and are locally asserted, not authenticated.
Paper research only: no market prices, stakes or bets.
"""
import argparse, json, shutil, sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from challenger.ledger_cli import verify
from challenger.prospective_ledger import Ledger
from challenger.settlement_bridge import SPORTS
from challenger import bayesian, run as score_challenger
from challenger.distributions import probabilities as skellam_probabilities

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / 'challenger/results/prospective_freeze.json'
COLS = ['date', 'home_team', 'away_team', 'home_score', 'away_score', 'neutral_site']


def _frame(history, fixtures):
    """History (completed, strictly earlier dates) plus same-day fixtures with placeholder 0-0.

    Both frozen challengers emit a game's probability *before* applying that date's results,
    so placeholder scores on the final date never influence the fixture probabilities.
    """
    h = history[COLS].copy()
    f = fixtures[['date', 'home_team', 'away_team', 'neutral_site']].assign(home_score=0.0, away_score=0.0)[COLS]
    d = pd.concat([h, f], ignore_index=True)
    d['date'] = pd.to_datetime(d.date).dt.normalize()
    return d


def candidate(sport, history, fixtures):
    """Return {(home, away): [p_home, p_draw, p_away]} for fixtures all on one date."""
    if fixtures.empty:
        return {}
    d = _frame(history, fixtures)
    day = d.date.max()
    keys = list(zip(fixtures.home_team, fixtures.away_team))
    out = {}
    if sport in ('NFL', 'CFB', 'NBA', 'NCAAB'):
        b = bayesian.forecast(d)
        b = b[b.date.eq(day)].set_index(['home_team', 'away_team']).p_bayes
        if sport in ('NBA', 'NCAAB'):
            s = score_challenger.forecast(d)
            s = s[s.date.eq(day)].set_index(['home_team', 'away_team']).p
        for k in keys:
            if k not in b.index:
                continue
            p = float(b[k]) if sport in ('NFL', 'CFB') else (float(b[k]) + float(s[k])) / 2 if k in s.index else None
            if p is not None:
                out[k] = [p, 0.0, 1 - p]
    else:  # NHL overtime-corrected normal; soccer Skellam on the challenger score means
        s = score_challenger.forecast(d)
        s = s[s.date.eq(day)].set_index(['home_team', 'away_team'])
        for k in keys:
            if k not in s.index:
                continue
            r = s.loc[k]
            if sport == 'NHL':
                out[k] = [float(r.p + r.p_draw / 2), 0.0, float(r.p_away + r.p_draw / 2)]
            else:
                out[k] = [float(x) for x in skellam_probabilities(np.array([r.ph]), np.array([r.pa]))[0]]
    # normalise floating error so the ledger's |sum-1|<=1e-8 check holds
    return {k: [x / sum(v) for x in v] for k, v in out.items()}


def latest_report(directory):
    reports = sorted(p for p in Path(directory).glob('*.json') if p.is_file())
    if not reports:
        raise FileNotFoundError(f'no daily report in {directory}')
    return reports[-1]


def backup(db, keep=14):
    db = Path(db)
    if not db.exists():
        return None
    folder = db.parent / 'backups'; folder.mkdir(exist_ok=True)
    target = folder / f"{db.stem}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}{db.suffix}"
    src = sqlite3.connect(db); dst = sqlite3.connect(target)
    try: src.backup(dst)
    finally: src.close(); dst.close()
    for old in sorted(folder.glob(f'{db.stem}-*{db.suffix}'))[:-keep]:
        old.unlink()
    return target


def record(report_path, history_dir, db):
    verify(ROOT, MANIFEST)
    report = json.loads(Path(report_path).read_text())
    generated = report['generated_at_utc']
    backup(db)
    ledger = Ledger(db, MANIFEST)
    summary = {'report': str(report_path), 'generated_at_utc': generated, 'recorded': 0,
               'already_recorded': 0, 'rejected': [], 'no_candidate': 0, 'by_sport': {}}
    try:
        forecasts = pd.DataFrame(report['forecasts'])
        if forecasts.empty:
            return summary | {'report_ledger': ledger.report()}
        forecasts = forecasts[forecasts.get('pregame_verified', False).astype(bool)]
        for sport_key, group in forecasts.groupby('sport'):
            canonical = SPORTS[sport_key]
            path = Path(history_dir) / f'{sport_key}.csv'
            cache = pd.read_csv(path, dtype={'event_id': str, 'home_team': str, 'away_team': str})
            neutral = dict(zip(cache.event_id, cache.neutral_site.astype(str).str.lower().isin(['true', '1', '1.0'])))
            hist = cache.dropna(subset=['home_score', 'away_score'])
            group = group.assign(neutral_site=[neutral.get(str(e), False) for e in group.event_id])
            for day, fx in group.groupby('date'):
                prior = hist[pd.to_datetime(hist.date) < pd.Timestamp(day)]
                probs = candidate(canonical, prior, fx)
                for row in fx.itertuples(index=False):
                    p = probs.get((row.home_team, row.away_team))
                    if p is None:
                        summary['no_candidate'] += 1; continue
                    event = str(row.event_id)
                    if ledger.db.execute('SELECT 1 FROM forecasts WHERE sport=? AND event=? AND version=?',
                                         (canonical, event, ledger.version)).fetchone():
                        summary['already_recorded'] += 1; continue
                    base = [float(row.p_home), float(row.p_draw), float(row.p_away)]
                    base = [x / sum(base) for x in base]
                    try:
                        ledger.record(canonical, event, generated, row.start_utc, p, base)
                        ledger.db.commit()
                        summary['recorded'] += 1
                        summary['by_sport'][canonical] = summary['by_sport'].get(canonical, 0) + 1
                    except (ValueError, sqlite3.IntegrityError) as exc:
                        summary['rejected'].append([canonical, event, str(exc)])
        summary['ledger'] = ledger.report()
        return summary
    finally:
        ledger.db.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reports', type=Path, default=ROOT / 'reports/daily')
    p.add_argument('--report', type=Path, help='specific daily JSON report (default: newest in --reports)')
    p.add_argument('--history', type=Path, default=ROOT / 'data/espn_cache')
    p.add_argument('--db', type=Path, default=ROOT / 'data/ledger/prospective.db')
    a = p.parse_args()
    a.db.parent.mkdir(parents=True, exist_ok=True)
    print(json.dumps(record(a.report or latest_report(a.reports), a.history, a.db), indent=2))


if __name__ == '__main__':
    main()
