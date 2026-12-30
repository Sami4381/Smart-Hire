"""SQLite access with parameterised queries only (NFR-02: no string-built SQL with user input).

All SQL lives in plain standard statements so the schema can be moved to MySQL or
PostgreSQL later (NFR-07) by swapping this module's connect() function.
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import click
from flask import current_app, g

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql: str, args: tuple | list = (), one: bool = False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def scalar(sql: str, args: tuple | list = ()):
    row = query(sql, args, one=True)
    return row[0] if row else None


def execute(sql: str, args: tuple | list = (), commit: bool = True) -> int:
    db = get_db()
    cur = db.execute(sql, args)
    if commit:
        db.commit()
    return cur.lastrowid


def init_schema(path: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        # WAL lets the background analysis write while pages read.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        _migrate(conn)
        conn.commit()
    finally:
        conn.close()


# Columns added after the first release: (table, column, definition). CREATE TABLE IF NOT EXISTS
# does not add columns to an existing table, so older databases get them here.
MIGRATIONS = [
    ("resumes", "text_source", "TEXT"),
]


def _migrate(conn: sqlite3.Connection) -> None:
    for table, column, definition in MIGRATIONS:
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    # Resumes stored before OCR existed were all read from their text layer.
    conn.execute("UPDATE resumes SET text_source = 'text' WHERE text_source IS NULL AND extracted_text IS NOT NULL")


def json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return []
    return value if isinstance(value, list) else []


def json_obj(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def upsert_skills(names) -> list[int]:
    """Return skill ids for the given names, creating missing ones (case-insensitive)."""
    ids: list[int] = []
    seen: set[str] = set()
    for raw in names or []:
        name = str(raw).strip()[:80]
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        row = query("SELECT skill_id FROM skills WHERE skill_name = ?", (name,), one=True)
        if row:
            ids.append(row["skill_id"])
        else:
            ids.append(execute("INSERT INTO skills (skill_name) VALUES (?)", (name,), commit=False))
    return ids


@click.command("init-db")
def init_db_command() -> None:
    """Create the database tables."""
    init_schema(current_app.config["DATABASE"])
    click.echo(f"Database ready at {current_app.config['DATABASE']}")


def init_app(app) -> None:
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
