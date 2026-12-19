"""Durable local paper-only QMI observations; source timestamps are asserted."""
import json
import sqlite3
from contextlib import closing
from challenger.qmi import compare
from challenger.prospective_ledger import stamp

class MarketLedger:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ':memory:': raise ValueError('file required')
        with closing(self.connect()) as db, db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('''CREATE TABLE IF NOT EXISTS observations (
                provider TEXT NOT NULL, contract TEXT NOT NULL, observed TEXT NOT NULL,
                version TEXT NOT NULL, forecast TEXT NOT NULL, quote TEXT NOT NULL,
                as_of TEXT NOT NULL, comparison TEXT NOT NULL,
                PRIMARY KEY(provider,contract,observed,version))''')
            db.execute('''CREATE TABLE IF NOT EXISTS outcomes (
                provider TEXT NOT NULL, contract TEXT NOT NULL, settled TEXT NOT NULL,
                result TEXT NOT NULL CHECK(result IN ('won','lost','void')),
                source TEXT NOT NULL, PRIMARY KEY(provider,contract))''')
    def connect(self):
        db=sqlite3.connect(self.path, timeout=15)
        db.execute('PRAGMA synchronous=FULL')
        return db
    def record(self, forecast, quote, *, as_of):
        result=compare(forecast,quote,as_of=as_of)
        keys=(quote['provider'],quote['contract_id'],stamp(quote['observed']),forecast['version'])
        if not all(isinstance(k,str) and k.strip() for k in keys): raise ValueError('missing identity')
        encode=lambda x:json.dumps(x,sort_keys=True,allow_nan=False)
        row=keys+(encode(forecast),encode(quote),stamp(as_of),encode(result))
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT * FROM observations WHERE provider=? AND contract=? AND observed=? AND version=?',keys).fetchone()
            if old is not None:
                if old!=row: raise ValueError('conflicting observation')
                return False
            if db.execute('SELECT 1 FROM outcomes WHERE provider=? AND contract=?',keys[:2]).fetchone(): raise ValueError('already settled')
            for f, in db.execute('SELECT forecast FROM observations WHERE provider=? AND contract=?',keys[:2]):
                prior=json.loads(f)
                if any(prior.get(k)!=forecast.get(k) for k in ('sport','event','selection','settlement','line')) or stamp(prior['start'])!=stamp(forecast['start']): raise ValueError('contract identity changed')
            db.execute('INSERT INTO observations VALUES(?,?,?,?,?,?,?,?)',row)
        return True
    def settle(self,provider,contract,*,settled,result,source):
        t=stamp(settled)
        if result not in ('won','lost','void') or not isinstance(source,str) or not source.strip(): raise ValueError('invalid outcome')
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute('SELECT forecast FROM observations WHERE provider=? AND contract=?',(provider,contract)).fetchall()
            if not rows or any(t<=stamp(json.loads(r[0])['start']) for r in rows): raise ValueError('invalid settlement chronology')
            db.execute('INSERT INTO outcomes VALUES(?,?,?,?,?)',(provider,contract,t,result,source))
    def report(self):
        with closing(self.connect()) as db:
            rows=db.execute('SELECT COALESCE(result,\'pending\'),COUNT(*) FROM (SELECT DISTINCT provider,contract FROM observations) LEFT JOIN outcomes USING(provider,contract) GROUP BY 1').fetchall()
        return {**dict.fromkeys(('pending','won','lost','void'),0),**dict(rows)}
