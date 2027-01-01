"""Database helper.   python scripts/db_tool.py <command>

  init     create the tables and apply migrations
  status   show server, schema version and row counts
  backup   save every table to one JSON file in data/backups/
  import   copy an old SQLite data/gym.db into an empty database (the file is only read)
  seed     add a demo user with a week of sample sessions
  link     give a name made before accounts an email and password (asks for both)
  reset    empty every table (asks for --yes)
"""
import argparse
import getpass
import json
import random
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import db  # noqa: E402
import sessions  # noqa: E402
from auth import AuthError, get_or_create_user, link_name  # noqa: E402

TABLES = ["users", "sessions", "sets", "user_settings", "plan_items"]  # parents before children


def cmd_init(_args) -> None:
    print(f"Database ready (schema version {db.init_db()})")


def cmd_status(_args) -> None:
    version = db.init_db()
    info = db.query("SELECT current_database() AS name, current_setting('server_version') AS pg, "
                    "pg_size_pretty(pg_database_size(current_database())) AS size")[0]
    print(f"database       {info['name']} (Postgres {info['pg']}, {info['size']})")
    print(f"schema         v{version} of v{db.SCHEMA_VERSION}")
    for table in TABLES:
        print(f"{table:<14} {db.query(f'SELECT COUNT(*) AS n FROM {table}')[0]['n']} rows")


def cmd_backup(args) -> None:
    out = Path(args.out) if args.out else ROOT / "data" / "backups" / f"gym-{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with db.transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")  # all tables from the same moment
        rows = {table: conn.execute(f"SELECT * FROM {table}").fetchall() for table in TABLES}
    out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(f"Backup written to {out} ({out.stat().st_size / 1024:.1f} KB)")


def import_sqlite(path: Path) -> dict[str, int]:
    """Copy every row, ids included, as one unit. Returns {table: rows copied}."""
    copied = {}
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as old, db.transaction() as conn:
        old.row_factory = sqlite3.Row
        version = old.execute("PRAGMA user_version").fetchone()[0]
        if version != 4:
            raise ValueError(f"{path} has schema version {version}, expected 4. Open it once with the SQLite version of the app.")
        conn.execute("LOCK TABLE users IN EXCLUSIVE MODE")
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise ValueError("The target database already has users. Import only into an empty one.")
        for table in TABLES:
            rows = [tuple(r) for r in old.execute(f"SELECT * FROM {table}")]
            cols = [c[1] for c in old.execute(f"PRAGMA table_info({table})")]
            if rows:
                conn.cursor().executemany(
                    f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", rows)
            if "id" in cols:  # new rows continue after the copied ids
                conn.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), COALESCE(MAX(id), 0) + 1, false) FROM {table}")
            copied[table] = len(rows)
    return copied


def cmd_import(args) -> None:
    try:
        copied = import_sqlite(Path(args.file))
    except (ValueError, sqlite3.Error) as e:
        sys.exit(f"Nothing was copied. {e}")
    for table, n in copied.items():
        print(f"{table:<14} {n} rows copied")


def cmd_seed(_args) -> None:
    user = get_or_create_user("demo_user")
    rng, now = random.Random(7), time.time()
    with db.transaction() as conn:
        for days_ago in (6, 5, 3, 2, 1, 0):
            start = now - days_ago * 86400 - rng.randint(0, 3600)
            duration = rng.randint(900, 2400)
            sid = conn.execute(
                "INSERT INTO sessions (username, started_at, ended_at, duration_s, status) VALUES (%s, %s, %s, %s, 'done') RETURNING id",
                (user, start, start + duration, duration),
            ).fetchone()["id"]
            for i in range(rng.randint(2, 4)):
                conn.execute(
                    "INSERT INTO sets (session_id, exercise, reps, avg_form, created_at) VALUES (%s, %s, %s, %s, %s)",
                    (sid, rng.choice(sessions.EXERCISES), rng.choice((8, 10, 12, 15)), rng.uniform(82, 98), start + 120 * (i + 1)),
                )
    print("Added demo_user with 6 sample sessions. To log in as demo_user, first run: python scripts/db_tool.py link demo_user")


def cmd_link(args) -> None:
    email = input(f"Email for {args.name}: ").strip()
    password = getpass.getpass("New password, at least 8 characters (not shown): ")
    if password != getpass.getpass("Type it again: "):
        sys.exit("The two passwords differ. Nothing was changed.")
    try:
        print(f"{link_name(args.name, email, password)} can now sign in with {email}.")
    except AuthError as e:
        sys.exit(str(e))


def cmd_reset(args) -> None:
    if not args.yes:
        sys.exit("This deletes every user and session. Run again with --yes to confirm.")
    with db.transaction() as conn:
        conn.execute("DELETE FROM users")  # everything else belongs to a user and goes with them
    print("Deleted every user and their data.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init").set_defaults(fn=cmd_init)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    backup = sub.add_parser("backup")
    backup.add_argument("--out", help="where to write the copy (default data/backups/gym-<time>.json)")
    backup.set_defaults(fn=cmd_backup)
    imp = sub.add_parser("import")
    imp.add_argument("file", nargs="?", default=str(ROOT / "data" / "gym.db"))
    imp.set_defaults(fn=cmd_import)
    sub.add_parser("seed").set_defaults(fn=cmd_seed)
    link = sub.add_parser("link")
    link.add_argument("name")
    link.set_defaults(fn=cmd_link)
    reset = sub.add_parser("reset")
    reset.add_argument("--yes", action="store_true")
    reset.set_defaults(fn=cmd_reset)
    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
