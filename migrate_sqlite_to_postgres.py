"""One-time idempotent migration from local SQLite (instance/espodia.db) to PostgreSQL.

Usage:
    set DATABASE_URL=postgresql://user:pass@host/db?sslmode=require
    python migrate_sqlite_to_postgres.py

Options:
    --sqlite-path <path>     Source SQLite database (default: instance/espodia.db)
    --include-runtime-state  Also copy programme_participants, programme_teams,
                             results, captain_slaps, runner_scores, gallery_images
    --dry-run                Inspect source rows without connecting to PostgreSQL
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

from database import _connect_postgres, _load_postgres_schema_sql, _seed_defaults, normalize_database_url

CORE_TABLES = [
    "admin_settings",
    "programme_categories",
    "teams",
    "candidates",
    "programmes",
]

RUNTIME_TABLES = [
    "programme_participants",
    "programme_teams",
    "results",
    "gallery_images",
    "captain_slaps",
    "runner_scores",
]

SERIAL_TABLES = [
    "admin_settings",
    "programme_categories",
    "teams",
    "candidates",
    "programmes",
    "programme_participants",
    "programme_teams",
    "results",
    "gallery_images",
    "runner_scores",
]


def _copy_table(src: sqlite3.Connection, dst, table: str) -> int:
    rows = src.execute(f"SELECT * FROM {table}").fetchall()
    if not rows:
        return 0
    cols = list(rows[0].keys())
    col_list = ", ".join(cols)
    placeholders = ", ".join("%s" for _ in cols)

    if table == "admin_settings":
        sql = (
            f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at"
        )
    elif table == "captain_slaps":
        sql = (
            f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) "
            "ON CONFLICT (slug) DO UPDATE SET slap_count = GREATEST(captain_slaps.slap_count, EXCLUDED.slap_count), "
            "updated_at = EXCLUDED.updated_at"
        )
    else:
        sql = (
            f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) "
            "ON CONFLICT DO NOTHING"
        )

    cur = dst._conn.cursor()
    data = [tuple(r[c] for c in cols) for r in rows]
    cur.executemany(sql, data)
    return len(data)


def _reset_sequence(dst, table: str) -> None:
    cur = dst._conn.cursor()
    cur.execute(
        f"""
        SELECT setval(
            pg_get_serial_sequence('{table}', 'id'),
            COALESCE((SELECT MAX(id) FROM {table}), 1),
            (SELECT COUNT(*) > 0 FROM {table})
        )
        """
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate ESPODIA SQLite data to PostgreSQL.")
    parser.add_argument("--sqlite-path", default="instance/espodia.db")
    parser.add_argument("--database-url", default="")
    parser.add_argument("--include-runtime-state", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    sqlite_path = Path(args.sqlite_path)
    if not sqlite_path.is_file():
        print(f"ERROR: SQLite file not found: {sqlite_path}", file=sys.stderr)
        return 1

    tables = CORE_TABLES + (RUNTIME_TABLES if args.include_runtime_state else [])

    src = sqlite3.connect(f"file:{sqlite_path.as_posix()}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row

    try:
        print(f"Source SQLite: {sqlite_path}")
        for t in tables:
            cnt = src.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            print(f"  {t}: {cnt} rows")

        if args.dry_run:
            print("Dry run complete — no changes written.")
            return 0

        db_url = normalize_database_url(
            args.database_url
            or os.environ.get("DATABASE_URL")
            or os.environ.get("POSTGRES_URL")
            or os.environ.get("POSTGRES_URL_NON_POOLING")
            or ""
        )
        if not db_url:
            print(
                "ERROR: Set DATABASE_URL (or pass --database-url) to your PostgreSQL connection string.",
                file=sys.stderr,
            )
            return 2

        dst = _connect_postgres(db_url)
        try:
            dst.executescript(_load_postgres_schema_sql())
            for t in tables:
                copied = _copy_table(src, dst, t)
                print(f"Migrated {t}: {copied} source rows processed")
            _seed_defaults(dst)
            for t in SERIAL_TABLES:
                _reset_sequence(dst, t)
            dst.commit()
            print("Migration completed successfully.")
            print("PostgreSQL row counts:")
            for t in CORE_TABLES + RUNTIME_TABLES:
                cnt = dst.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                print(f"  {t}: {cnt}")
        except Exception:
            dst.rollback()
            raise
        finally:
            dst.close()
    finally:
        src.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
