"""Idempotent migration script: SQLite prospective.db -> PostgreSQL (DATABASE_URL).

Copies every table and every row from data/ledger/prospective.db into PostgreSQL
using ON CONFLICT DO NOTHING and verifies exact row-level parity (including conflicts).

Usage:
  DATABASE_URL="postgresql://..." python migrate_ledger_to_postgres.py
  python migrate_ledger_to_postgres.py --sqlite data/ledger/prospective.db --database-url "postgresql://..."
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from challenger.ledger_db import get_database_url, is_postgres_url, open_ledger_connection

ROOT = Path(__file__).resolve().parent
DEFAULT_SQLITE_PATH = ROOT / "data/ledger/prospective.db"

TABLES = (
    (
        "forecasts",
        ("sport", "event", "version", "generated", "start", "p", "baseline"),
        ("sport", "event", "version"),
    ),
    (
        "settlements",
        ("sport", "event", "settled", "outcome"),
        ("sport", "event"),
    ),
)


def read_sqlite_tables(sqlite_path: Path) -> Dict[str, list]:
    """Read all rows from forecasts and settlements in the SQLite ledger."""
    p = Path(sqlite_path)
    if not p.is_file():
        raise FileNotFoundError(f"SQLite ledger not found: {p}")
    con = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        data: Dict[str, list] = {}
        for table, cols, _ in TABLES:
            col_sql = ", ".join(cols)
            rows = con.execute(f"SELECT {col_sql} FROM {table}").fetchall()
            data[table] = rows
        return data
    finally:
        con.close()


def verify_target_rows(conn: Any, src_data: Dict[str, list]) -> Dict[str, Any]:
    """Compare every source row with its target row using the table primary key."""
    checked: Dict[str, int] = {}
    mismatches = []
    for table, cols, pk_cols in TABLES:
        select_sql = ", ".join(cols)
        where_sql = " AND ".join(f"{key}=?" for key in pk_cols)
        checked[table] = 0
        for source_row in src_data[table]:
            row = dict(zip(cols, source_row))
            key_values = tuple(row[key] for key in pk_cols)
            target = conn.execute(
                f"SELECT {select_sql} FROM {table} WHERE {where_sql}", key_values
            ).fetchone()
            checked[table] += 1
            if target is None:
                mismatches.append({"table": table, "key": list(key_values), "reason": "missing"})
                continue
            target_values = tuple(target)
            if target_values != tuple(source_row):
                differing = [
                    col for col, expected, actual in zip(cols, source_row, target_values)
                    if expected != actual
                ]
                mismatches.append({
                    "table": table, "key": list(key_values),
                    "reason": "value_mismatch", "columns": differing,
                })
    return {"checked_counts": checked, "mismatches": mismatches, "exact_match": not mismatches}


def migrate_sqlite_to_postgres(
    sqlite_path: Path = DEFAULT_SQLITE_PATH,
    database_url: Optional[str] = None,
    only_if_empty: bool = False,
    target_conn: Any = None,
) -> Dict[str, Any]:
    """Copy all rows from SQLite prospective.db into PostgreSQL idempotently.

    Returns a summary dict with source_counts, target_counts, inserted_counts, and parity_ok.
    Raises RuntimeError if any source row is missing or differs in the target.
    """
    url = database_url if database_url is not None else get_database_url()
    if target_conn is None and not is_postgres_url(url):
        raise ValueError("A valid PostgreSQL DATABASE_URL (postgres:// or postgresql://) is required")

    src_data = read_sqlite_tables(Path(sqlite_path))
    source_counts = {t: len(rows) for t, rows in src_data.items()}

    owns_conn = target_conn is None
    conn = target_conn if target_conn is not None else open_ledger_connection(
        database_url=url, read_only=False, init_schema=True, timeout=15.0
    )
    try:
        if target_conn is not None:
            conn.init_schema()

        existing_counts = {}
        for table, _, _ in TABLES:
            existing_counts[table] = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

        if only_if_empty and all(existing_counts[t] >= source_counts[t] and source_counts[t] > 0 for t, _, _ in TABLES):
            verification = verify_target_rows(conn, src_data)
            if not verification["exact_match"]:
                raise RuntimeError(
                    "Existing target contains conflicting or missing source rows: "
                    + json.dumps(verification["mismatches"][:20], sort_keys=True)
                )
            return {
                "skipped": True,
                "reason": "target_already_populated_and_verified",
                "backend": getattr(conn, "backend", "postgres"),
                "source_counts": source_counts,
                "target_counts": existing_counts,
                "inserted_counts": {t: 0 for t, _, _ in TABLES},
                "row_verification": verification,
                "parity_ok": True,
            }

        inserted_counts: Dict[str, int] = {}
        for table, cols, pk_cols in TABLES:
            rows = src_data[table]
            before = existing_counts[table]
            if rows:
                col_sql = ", ".join(cols)
                placeholders = ", ".join("?" for _ in cols)
                pk_sql = ", ".join(pk_cols)
                sql = (
                    f"INSERT INTO {table} ({col_sql}) VALUES ({placeholders}) "
                    f"ON CONFLICT ({pk_sql}) DO NOTHING"
                )
                with conn.transaction():
                    conn.executemany(sql, rows)
            after = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            inserted_counts[table] = max(0, after - before)

        target_counts = {
            table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table, _, _ in TABLES
        }
        row_verification = verify_target_rows(conn, src_data)
        parity_ok = row_verification["exact_match"]
        if not parity_ok:
            raise RuntimeError(
                "Row-level parity check failed: "
                + json.dumps(row_verification["mismatches"][:20], sort_keys=True)
            )

        return {
            "skipped": False,
            "backend": getattr(conn, "backend", "postgres"),
            "source_counts": source_counts,
            "target_counts": target_counts,
            "inserted_counts": inserted_counts,
            "row_verification": row_verification,
            "parity_ok": parity_ok,
        }
    finally:
        if owns_conn:
            conn.close()


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", type=Path, default=DEFAULT_SQLITE_PATH)
    parser.add_argument("--database-url", type=str, default=None)
    parser.add_argument("--only-if-empty", action="store_true")
    args = parser.parse_args(argv)
    summary = migrate_sqlite_to_postgres(
        sqlite_path=args.sqlite,
        database_url=args.database_url,
        only_if_empty=args.only_if_empty,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
