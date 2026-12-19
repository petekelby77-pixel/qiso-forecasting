"""Append-only paper ledger with dual-backend persistence (PostgreSQL + SQLite).

Timestamps are asserted, not externally authenticated.
"""
import json
import math
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from challenger.freeze import digest
from challenger.ledger_db import open_ledger_connection


def stamp(value):
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if t.tzinfo is None:
        raise ValueError('timezone required')
    return t.astimezone(timezone.utc).isoformat()


class Ledger:
    def __init__(self, path=None, manifest=None, database_url=None):
        self.manifest = json.loads(Path(manifest).read_text())
        self.version = digest(Path(manifest))
        self.db = open_ledger_connection(
            path=path,
            database_url=database_url,
            read_only=False,
            init_schema=True,
        )
        self.backend = self.db.backend

    @contextmanager
    def transaction(self):
        with self.db.transaction():
            yield

    def record(self, sport, event, generated, start, p, baseline=None):
        g, s = stamp(generated), stamp(start)
        if sport not in self.manifest['sports'] or not event or not stamp(self.manifest['prospective_not_before']) <= g < s:
            raise ValueError('ineligible forecast')
        for v in [p] + ([] if baseline is None else [baseline]):
            if len(v) != 3 or not all(math.isfinite(x) and 0 <= x <= 1 for x in v) or abs(sum(v) - 1) > 1e-8:
                raise ValueError('invalid probabilities')
        with self.transaction():
            if self.db.execute('SELECT 1 FROM settlements WHERE sport=? AND event=?', (sport, event)).fetchone():
                raise ValueError('already settled')
            self.db.execute(
                'INSERT INTO forecasts VALUES(?,?,?,?,?,?,?)',
                (sport, event, self.version, g, s, json.dumps(p), json.dumps(baseline)),
            )

    def settle(self, sport, event, settled, outcome):
        t = stamp(settled)
        with self.transaction():
            starts = self.db.execute('SELECT start FROM forecasts WHERE sport=? AND event=?', (sport, event)).fetchall()
            if not starts or any(t <= s[0] for s in starts) or type(outcome) is not int or outcome not in (0, 1, 2):
                raise ValueError('invalid settlement')
            self.db.execute('INSERT INTO settlements VALUES(?,?,?,?)', (sport, event, t, outcome))

    def report(self):
        rows = self.db.execute(
            'SELECT f.sport,p,baseline,outcome FROM forecasts f LEFT JOIN settlements s USING(sport,event) WHERE version=?',
            (self.version,),
        ).fetchall()
        out = {}
        for sport in sorted({r[0] for r in rows}):
            rr = [r for r in rows if r[0] == sport]
            settled = [r for r in rr if r[3] is not None]
            paired = [r for r in settled if json.loads(r[2]) is not None]

            def metrics(rs, col):
                if not rs:
                    return None
                ps = [(json.loads(r[col]), r[3]) for r in rs]
                n = len(ps)
                return {
                    'n': n,
                    'brier': sum(sum((x - (i == y)) ** 2 for i, x in enumerate(p)) for p, y in ps) / n,
                    'log_loss': -sum(math.log(max(p[y], 1e-15)) for p, y in ps) / n,
                }

            out[sport] = {
                'pending': len(rr) - len(settled),
                'settled': len(settled),
                'candidate': metrics(settled, 1),
                'paired_candidate': metrics(paired, 1),
                'paired_baseline': metrics(paired, 2),
            }
        return out
