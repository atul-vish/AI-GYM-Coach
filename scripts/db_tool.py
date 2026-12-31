"""Database helper.   python scripts/db_tool.py <command>

  init     create the database and apply migrations
  status   show path, schema version, health check and row counts
  backup   copy the live database to data/backups/ (safe while the app runs)
  seed     add a demo user with a week of sample sessions
  reset    delete the database (asks for --yes)
"""
import argparse
import random
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db  # noqa: E402
import sessions  # noqa: E402
from auth import get_or_create_user  # noqa: E402

TABLES = ["users", "sessions", "sets", "user_settings"]


def cmd_init(_args) -> None:
    print(f"Database ready at {db.DB_PATH} (schema version {db.init_db()})")


def cmd_status(_args) -> None:
    db.init_db()
    conn = db.connect()
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        print(f"path           {db.DB_PATH}")
        print(f"size           {db.DB_PATH.stat().st_size / 1024:.1f} KB")
        print(f"schema         v{version} of v{db.SCHEMA_VERSION}")
        print(f"journal mode   {conn.execute('PRAGMA journal_mode').fetchone()[0]}")
        print(f"integrity      {conn.execute('PRAGMA integrity_check').fetchone()[0]}")
        bad = conn.execute("PRAGMA foreign_key_check").fetchall()
        print(f"foreign keys   {'ok' if not bad else f'{len(bad)} broken reference(s)'}")
        for table in TABLES:
            print(f"{table:<14} {conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]} rows")
    finally:
        conn.close()


def cmd_backup(args) -> None:
    db.init_db()
    out = Path(args.out) if args.out else db.DB_PATH.parent / "backups" / f"gym-{time.strftime('%Y%m%d-%H%M%S')}.db"
    out.parent.mkdir(parents=True, exist_ok=True)
    src, dest = db.connect(), sqlite3.connect(out)
    try:
        src.backup(dest)  # consistent copy even while the app is writing
    finally:
        dest.close()
        src.close()
    print(f"Backup written to {out} ({out.stat().st_size / 1024:.1f} KB)")


def cmd_seed(_args) -> None:
    user = get_or_create_user("demo_user")
    rng, now = random.Random(7), time.time()
    with db.transaction() as conn:
        for days_ago in (6, 5, 3, 2, 1, 0):
            start = now - days_ago * 86400 - rng.randint(0, 3600)
            duration = rng.randint(900, 2400)
            sid = conn.execute(
                "INSERT INTO sessions (username, started_at, ended_at, duration_s, status) VALUES (?, ?, ?, ?, 'done')",
                (user, start, start + duration, duration),
            ).lastrowid
            for i in range(rng.randint(2, 4)):
                conn.execute(
                    "INSERT INTO sets (session_id, exercise, reps, avg_form, created_at) VALUES (?, ?, ?, ?, ?)",
                    (sid, rng.choice(sessions.EXERCISES), rng.choice((8, 10, 12, 15)), rng.uniform(82, 98), start + 120 * (i + 1)),
                )
    print("Added demo_user with 6 sample sessions. Log in as demo_user to see them.")


def cmd_reset(args) -> None:
    if not args.yes:
        sys.exit("This deletes every user and session. Run again with --yes to confirm.")
    for suffix in ("", "-wal", "-shm"):
        Path(f"{db.DB_PATH}{suffix}").unlink(missing_ok=True)
    print(f"Deleted {db.DB_PATH}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init").set_defaults(fn=cmd_init)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    backup = sub.add_parser("backup")
    backup.add_argument("--out", help="where to write the copy (default data/backups/gym-<time>.db)")
    backup.set_defaults(fn=cmd_backup)
    sub.add_parser("seed").set_defaults(fn=cmd_seed)
    reset = sub.add_parser("reset")
    reset.add_argument("--yes", action="store_true")
    reset.set_defaults(fn=cmd_reset)
    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
