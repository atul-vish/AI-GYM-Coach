"""SQLite setup: one place for the connection, the schema and the migrations.

Everything else (auth.py, sessions.py, prefs.py) goes through this module:

    db.query("SELECT ...", (arg,))          # read, returns a list of dicts
    with db.transaction() as conn: ...      # write, commits or rolls back as one unit

The file lives at data/gym.db. Set the GYM_DB_PATH environment variable to put it
somewhere else (for example a mounted volume when you deploy).

The schema is versioned with SQLite's built-in `PRAGMA user_version`. To change the
schema later, append a new script to MIGRATIONS. Never edit an old one. The new script
runs once, automatically, the next time the app starts.
"""
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(os.environ.get("GYM_DB_PATH") or Path(__file__).parent / "data" / "gym.db")

# Each script is one schema version (index + 1). They run inside a transaction.
MIGRATIONS: list[str] = [
    # ---- v1: users, sessions, sets ----
    """
    CREATE TABLE IF NOT EXISTS users (
        username   TEXT PRIMARY KEY COLLATE NOCASE CHECK (length(username) BETWEEN 3 AND 24),
        created_at REAL NOT NULL,
        last_login REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS sessions (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        username   TEXT NOT NULL COLLATE NOCASE REFERENCES users(username) ON DELETE CASCADE,
        started_at REAL NOT NULL,
        ended_at   REAL,
        duration_s REAL NOT NULL DEFAULT 0 CHECK (duration_s >= 0),
        status     TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'done', 'abandoned'))
    );
    CREATE TABLE IF NOT EXISTS sets (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        exercise   TEXT NOT NULL,
        reps       INTEGER NOT NULL CHECK (reps > 0),
        avg_form   REAL NOT NULL CHECK (avg_form BETWEEN 0 AND 100),
        created_at REAL NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (username, started_at);
    CREATE INDEX IF NOT EXISTS idx_sets_session  ON sets (session_id);
    """,
    # ---- v2: remembered sidebar setup per user ----
    """
    CREATE TABLE IF NOT EXISTS user_settings (
        username    TEXT PRIMARY KEY COLLATE NOCASE REFERENCES users(username) ON DELETE CASCADE,
        exercise    TEXT    NOT NULL DEFAULT 'Squat',
        target_reps INTEGER NOT NULL DEFAULT 12 CHECK (target_reps BETWEEN 1 AND 100),
        target_sets INTEGER NOT NULL DEFAULT 3  CHECK (target_sets BETWEEN 1 AND 20),
        camera_on   INTEGER NOT NULL DEFAULT 1  CHECK (camera_on  IN (0, 1)),
        voice_on    INTEGER NOT NULL DEFAULT 1  CHECK (voice_on   IN (0, 1)),
        overlay_on  INTEGER NOT NULL DEFAULT 1  CHECK (overlay_on IN (0, 1)),
        updated_at  REAL    NOT NULL
    );
    """,
    # ---- v3: weekly workout plan (weekday 0 = Monday ... 6 = Sunday) ----
    """
    CREATE TABLE IF NOT EXISTS plan_items (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        username    TEXT    NOT NULL COLLATE NOCASE REFERENCES users(username) ON DELETE CASCADE,
        weekday     INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
        position    INTEGER NOT NULL DEFAULT 0,
        exercise    TEXT    NOT NULL,
        target_sets INTEGER NOT NULL CHECK (target_sets BETWEEN 1 AND 20),
        target_reps INTEGER NOT NULL CHECK (target_reps BETWEEN 1 AND 100)
    );
    CREATE INDEX IF NOT EXISTS idx_plan_user ON plan_items (username, weekday, position);
    """,
    # ---- v4: "Overhead press" (needs weights) is replaced by a no-equipment exercise ----
    """
    UPDATE plan_items    SET exercise = 'Pike push-up' WHERE exercise = 'Overhead press';
    UPDATE user_settings SET exercise = 'Pike push-up' WHERE exercise = 'Overhead press';
    """,
]
SCHEMA_VERSION = len(MIGRATIONS)

_lock = threading.Lock()
_ready_for: Path | None = None


def configure(path: str | Path) -> None:
    """Point the app at a different database file (used by tests and the CLI)."""
    global DB_PATH, _ready_for
    DB_PATH = Path(path)
    _ready_for = None


def _raw_connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    # isolation_level=None: we start and end transactions ourselves, see transaction().
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")    # enforce REFERENCES and ON DELETE CASCADE
    conn.execute("PRAGMA busy_timeout = 8000")  # wait for a lock instead of failing at once
    conn.execute("PRAGMA journal_mode = WAL")   # readers never block the writer
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def init_db() -> int:
    """Apply any migrations that have not run yet. Safe to call as often as you like."""
    global _ready_for
    with _lock:
        conn = _raw_connect()
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
                try:
                    conn.executescript(f"BEGIN IMMEDIATE;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;")
                except Exception:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK")
                    raise
            _ready_for = DB_PATH
            return conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn.close()


def connect() -> sqlite3.Connection:
    """A ready-to-use connection (migrations are applied on first use). Close it when done."""
    if _ready_for != DB_PATH:
        init_db()
    return _raw_connect()


def query(sql: str, args: tuple = ()) -> list[dict]:
    conn = connect()
    try:
        return [dict(row) for row in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


@contextmanager
def transaction():
    """All writes inside the block commit together, or none of them do."""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
