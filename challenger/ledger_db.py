"""Dual-backend persistence layer for QISO prospective ledger (PostgreSQL + SQLite).

- When DATABASE_URL starts with postgres:// or postgresql://, connects to PostgreSQL
  using psycopg2 and auto-initializes the exact forecasts/settlements schema.
- When DATABASE_URL is unset, seamlessly falls back to SQLite (QISO_LEDGER_PATH or
  data/ledger/prospective.db).
- Never logs or exposes database credentials.
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

SCHEMA_STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS forecasts(
        sport TEXT,
        event TEXT,
        version TEXT,
        generated TEXT,
        start TEXT,
        p TEXT,
        baseline TEXT,
        PRIMARY KEY(sport, event, version)
    )""",
    """CREATE TABLE IF NOT EXISTS settlements(
        sport TEXT,
        event TEXT,
        settled TEXT,
        outcome INTEGER,
        PRIMARY KEY(sport, event)
    )""",
)

_PG_PREFIXES = ("postgres://", "postgresql://")


def is_postgres_url(value: Any) -> bool:
    """Return True if value is a PostgreSQL connection URL."""
    if not isinstance(value, str):
        return False
    low = value.strip().lower()
    return low.startswith(_PG_PREFIXES)


def get_database_url(env: Optional[dict] = None) -> Optional[str]:
    """Return DATABASE_URL from env if it is a PostgreSQL URL, else None."""
    src = os.environ if env is None else env
    val = (src.get("DATABASE_URL") or "").strip()
    return val if is_postgres_url(val) else None


def backend_name(database_url: Optional[str] = None) -> str:
    """Return 'postgres' when a PostgreSQL URL is active, otherwise 'sqlite'."""
    url = database_url if database_url is not None else get_database_url()
    return "postgres" if is_postgres_url(url) else "sqlite"


def translate_qmarks_to_pg(sql: str) -> str:
    """Translate SQLite '?' parameter placeholders to psycopg2 '%s' placeholders.

    Preserves literal '?' inside single-quoted string literals.
    """
    out = []
    in_single = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _import_psycopg2():
    try:
        import psycopg2  # type: ignore
        return psycopg2
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL backend requested via DATABASE_URL, but psycopg2 is not installed. "
            "Install psycopg2-binary."
        ) from exc


def get_integrity_errors() -> tuple:
    """Return tuple of IntegrityError exception classes across active drivers."""
    errs = [sqlite3.IntegrityError]
    try:
        import psycopg2  # type: ignore
        errs.append(psycopg2.IntegrityError)
    except ImportError:
        pass
    return tuple(errs)


class LedgerConnection:
    """Uniform connection wrapper over sqlite3 and psycopg2."""

    def __init__(self, conn: Any, backend: str):
        self._conn = conn
        self.backend = backend

    @property
    def in_transaction(self) -> bool:
        if self.backend == "sqlite":
            return bool(self._conn.in_transaction)
        return getattr(self._conn, "status", 0) == 2

    def execute(self, sql: str, params: Optional[Sequence[Any]] = None):
        if self.backend == "sqlite":
            return self._conn.execute(sql, () if params is None else params)
        pg_sql = translate_qmarks_to_pg(sql)
        cur = self._conn.cursor()
        cur.execute(pg_sql, None if params is None else tuple(params))
        return cur

    def executemany(self, sql: str, seq_of_params: Iterable[Sequence[Any]]):
        if self.backend == "sqlite":
            return self._conn.executemany(sql, seq_of_params)
        pg_sql = translate_qmarks_to_pg(sql)
        cur = self._conn.cursor()
        cur.executemany(pg_sql, [tuple(p) for p in seq_of_params])
        return cur

    def init_schema(self) -> None:
        for stmt in SCHEMA_STATEMENTS:
            self.execute(stmt)
        self.commit()

    @contextmanager
    def transaction(self):
        if self.backend == "sqlite":
            if self._conn.in_transaction:
                yield
                return
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise
        else:
            try:
                yield
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def open_ledger_connection(
    path: Optional[Any] = None,
    database_url: Optional[str] = None,
    read_only: bool = False,
    init_schema: bool = True,
    timeout: float = 5.0,
) -> LedgerConnection:
    """Open a LedgerConnection backed by PostgreSQL or SQLite.

    Precedence:
      1. Explicit database_url if it starts with postgres:// or postgresql://
      2. path if it is a postgres:// or postgresql:// string
      3. DATABASE_URL env var when path is None
      4. SQLite file at path
    """
    pg_url = None
    if is_postgres_url(database_url):
        pg_url = str(database_url).strip()
    elif is_postgres_url(path):
        pg_url = str(path).strip()
    elif path is None:
        pg_url = get_database_url()

    if pg_url:
        psycopg2 = _import_psycopg2()
        conn = psycopg2.connect(pg_url, connect_timeout=max(1, int(timeout)))
        if read_only:
            conn.set_session(readonly=True, autocommit=True)
        wrapped = LedgerConnection(conn, backend="postgres")
        if init_schema and not read_only:
            wrapped.init_schema()
        return wrapped

    if not path:
        raise ValueError("No SQLite path or PostgreSQL DATABASE_URL configured")

    p = Path(path)
    if read_only:
        conn = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=timeout)
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(p), timeout=timeout)
    wrapped = LedgerConnection(conn, backend="sqlite")
    if init_schema and not read_only:
        wrapped.init_schema()
    return wrapped
