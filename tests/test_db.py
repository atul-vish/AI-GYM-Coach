"""Run with:  pytest -q   (from the project folder)"""
import sys
import time
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import auth  # noqa: E402
import db  # noqa: E402
import prefs  # noqa: E402
import sessions  # noqa: E402


def test_migrations_apply_and_are_idempotent():
    assert db.init_db() == db.SCHEMA_VERSION
    assert db.init_db() == db.SCHEMA_VERSION
    tables = {r["name"] for r in db.query("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = 'public'")}
    assert {"users", "sessions", "sets", "user_settings"} <= tables


def test_usernames_are_unique_ignoring_case():
    assert auth.get_or_create_user("Princekh") == "Princekh"
    assert auth.get_or_create_user("princekh") == "Princekh"  # same person, stored spelling returned
    assert db.query("SELECT COUNT(*) AS n FROM users")[0]["n"] == 1


def test_bad_values_are_rejected():
    auth.get_or_create_user("alice")
    sid = sessions.start_session("alice")
    with pytest.raises(psycopg.IntegrityError):
        with db.transaction() as conn:
            conn.execute("INSERT INTO sets (session_id, exercise, reps, avg_form, created_at) VALUES (%s, 'Squat', 0, 90, %s)", (sid, time.time()))  # reps = 0
    with pytest.raises(psycopg.IntegrityError):
        with db.transaction() as conn:
            conn.execute("INSERT INTO users VALUES ('ab', 0, 0)")  # name too short
    with pytest.raises(psycopg.IntegrityError):
        sessions.start_session("nobody")  # unknown user


def test_log_set_clamps_form_and_totals():
    auth.get_or_create_user("alice")
    sid = sessions.start_session("alice")
    sessions.log_set("alice", sid, "Squat", 10, 120)  # clamped to 100
    sessions.log_set("alice", sid, "Squat", 10, 80)
    t = sessions.totals("alice", sid)
    assert (t["reps"], t["sets"], round(t["avg_form"])) == (20, 2, 90)
    assert round(t["kcal"], 1) == 6.4
    assert sessions.exercise_breakdown("alice", sid)[0]["reps"] == 20


def test_end_session_only_once():
    auth.get_or_create_user("alice")
    sid = sessions.start_session("alice")
    sessions.end_session("alice", sid, 60)
    sessions.end_session("alice", sid, 999)  # ignored, already done
    assert sessions.get_session("alice", sid)["duration_s"] == 60


def test_abandon_stale_closes_old_sessions_only():
    auth.get_or_create_user("alice")
    old, fresh = sessions.start_session("alice"), sessions.start_session("alice")
    sessions.log_set("alice", old, "Squat", 5, 90)
    with db.transaction() as conn:
        conn.execute("UPDATE sessions SET started_at = %s, status = 'active' WHERE id = %s", (time.time() - 20 * 3600, old))
    assert sessions.abandon_stale("alice") == 1
    assert sessions.get_session("alice", old)["status"] == "abandoned"
    assert sessions.get_session("alice", fresh)["status"] == "active"


def test_deleting_a_user_removes_their_data():
    auth.get_or_create_user("alice")
    sid = sessions.start_session("alice")
    sessions.log_set("alice", sid, "Squat", 5, 90)
    prefs.save("alice", exercise="High knees")
    with db.transaction() as conn:
        conn.execute("DELETE FROM users WHERE username = 'alice'")
    for table in ("sessions", "sets", "user_settings"):
        assert db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"] == 0


def test_prefs_roundtrip_and_defaults():
    auth.get_or_create_user("alice")
    assert prefs.load("alice") == prefs.DEFAULTS
    prefs.save("alice", exercise="Jumping jacks", target_reps=20, camera_on=False)
    prefs.save("alice", target_sets=5)  # partial update keeps the rest
    got = prefs.load("alice")
    assert got["exercise"] == "Jumping jacks" and got["target_reps"] == 20 and got["target_sets"] == 5
    assert got["camera_on"] is False and got["voice_on"] is True


def test_recent_sessions_and_stats():
    auth.get_or_create_user("alice")
    a = sessions.start_session("alice")
    sessions.log_set("alice", a, "Squat", 12, 95)
    sessions.end_session("alice", a, 100)
    stats = sessions.user_stats("alice")
    assert stats["sessions"] == 1 and stats["reps"] == 12 and stats["streak"] == 1
    rows = sessions.recent_sessions("alice")
    assert rows[0]["reps"] == 12 and rows[0]["sets"] == 1


# ---------- plans and overview stats ----------
import datetime as dt  # noqa: E402

import plans  # noqa: E402
import stats  # noqa: E402


def _user(name="shin"):
    return auth.get_or_create_user(name)


def test_plan_table_exists_and_starters_are_valid():
    db.init_db()
    assert "plan_items" in {r["name"] for r in db.query("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = 'public'")}
    for starter in plans.STARTERS.values():
        for items in starter["days"].values():
            assert all(ex in sessions.EXERCISES for ex, _, _ in items)


def test_apply_starter_replaces_plan_and_cleans_bad_rows():
    u = _user()
    plans.apply_starter(u, "Beginner full body")
    p = plans.get_plan(u)
    assert [len(p[i]) for i in range(7)] == [3, 0, 3, 0, 3, 0, 0]
    plans.save_plan(u, {1: [("Squat", 99, 0), ("Nonsense", 3, 10)]})
    p = plans.get_plan(u)
    assert len(p[1]) == 1 and p[1][0]["target_sets"] == 20 and p[1][0]["target_reps"] == 1
    assert plans.has_plan(u) and not plans.get_plan(u)[0]
    plans.clear_plan(u)
    assert not plans.has_plan(u)


def test_plan_is_deleted_with_user():
    u = _user()
    plans.apply_starter(u, "Advanced full body")
    with db.transaction() as conn:
        conn.execute("DELETE FROM users WHERE username = %s", (u,))
    assert db.query("SELECT COUNT(*) AS n FROM plan_items")[0]["n"] == 0


def test_today_progress_counts_logged_sets():
    u = _user()
    today = dt.date.today()
    plans.save_plan(u, {today.weekday(): [("Squat", 3, 10), ("High knees", 2, 20)]})
    sid = sessions.start_session(u)
    sessions.log_set("shin", sid, "Squat", 10, 90)
    sessions.log_set("shin", sid, "Squat", 10, 92)
    sessions.log_set("shin", sid, "Squat", 10, 94)
    sessions.log_set("shin", sid, "High knees", 20, 80)
    prog = plans.today_progress(u)
    assert [(p["exercise"], p["done_sets"], p["done"]) for p in prog] == [("Squat", 3, True), ("High knees", 1, False)]
    strip = plans.week_strip(u)
    assert len(strip) == 7 and sum(d["today"] for d in strip) == 1
    assert next(d for d in strip if d["today"])["trained"]


def test_streak_and_overview():
    d = dt.date(2026, 12, 20)
    days = {d: 5, d - dt.timedelta(days=1): 5, d - dt.timedelta(days=3): 5}
    assert stats.streak(days, d) == 2
    assert stats.streak(days, d + dt.timedelta(days=1)) == 2   # trained yesterday: still alive
    assert stats.streak(days, d + dt.timedelta(days=2)) == 0
    u = _user()
    o = stats.overview(u)
    assert o["days_trained"] == 0 and o["avg_form"] is None and o["streak"] == 0
    sid = sessions.start_session(u)
    sessions.log_set("shin", sid, "Squat", 10, 80)
    sessions.log_set("shin", sid, "Squat", 10, 100)
    sessions.end_session("shin", sid, 60)
    o = stats.overview(u)
    assert o["days_trained"] == 1 and o["reps"] == 20 and o["avg_form"] == 90 and o["sessions"] == 1 and o["streak"] == 1


# ---------- exercise library and level plans ----------
def test_exercise_library_is_complete():
    assert len(sessions.EXERCISES) == 15
    assert {i["group"] for i in sessions.EXERCISE_INFO.values()} == set(sessions.GROUPS)
    for name, info in sessions.EXERCISE_INFO.items():
        assert info["unit"] in ("reps", "sec") and info["kcal"] > 0 and info["tip"]
        lo, hi, step = sessions.amount_range(name)
        assert lo <= info["default"] <= hi, name
    assert sessions.unit("Plank") == "sec" and sessions.unit("Squat") == "reps"
    assert sessions.amount_label("Plank", 30) == "30 sec" and sessions.amount_label("Squat", 12) == "12 reps"


def test_every_level_has_two_valid_plans():
    assert list(plans.LEVELS) == ["Beginner", "Intermediate", "Advanced"]
    for level in plans.LEVELS:
        assert len(plans.starters_for(level)) == 2
    for name, info in plans.STARTERS.items():
        for weekday, items in info["days"].items():
            assert 0 <= weekday <= 6 and items, name
            for ex, sets, amount in items:
                assert ex in sessions.EXERCISES, (name, ex)
                lo, hi, step = sessions.amount_range(ex)
                assert 1 <= sets <= 8 and lo <= amount <= hi and amount % step == 0, (name, ex, amount)


def test_levels_get_harder():
    def moves(name):
        return sum(len(items) for items in plans.STARTERS[name]["days"].values())
    assert moves("Beginner full body") < moves("Intermediate full body") < moves("Advanced full body")
    assert moves("Beginner cardio and core") < moves("Intermediate cardio and core") < moves("Advanced HIIT and core")


# ---------- sessions left open ----------
def test_starting_again_closes_the_old_session():
    u, other = _user(), _user("alice")
    theirs = sessions.start_session(other)
    old = sessions.start_session(u)
    new = sessions.start_session(u)
    assert [sessions.get_session(who, i)["status"] for who, i in ((u, old), (u, new), (other, theirs))] == ["abandoned", "active", "active"]
    sessions.log_set("shin", old, "Squat", 5, 90)  # a second tab still on the old session loses nothing
    assert len(sessions.session_sets("shin", old)) == 1


# ---------- one user's session IDs are useless to another ----------
@pytest.mark.parametrize("call", [
    lambda who, sid: sessions.get_session(who, sid),
    lambda who, sid: sessions.session_sets(who, sid),
    lambda who, sid: sessions.totals(who, sid),
    lambda who, sid: sessions.exercise_progress(who, sid, "Squat"),
    lambda who, sid: sessions.exercise_breakdown(who, sid),
    lambda who, sid: sessions.log_set(who, sid, "Squat", 5, 90),
    lambda who, sid: sessions.end_session(who, sid, 60),
])
def test_another_users_session_is_refused(call):
    alice, bob = _user("alice"), _user("bob")
    sid = sessions.start_session(bob)
    sessions.log_set(bob, sid, "Squat", 10, 90)
    for who in (alice, None):
        for given in (sid, str(sid), sid + 1000):  # a browser can send the ID as text
            with pytest.raises(PermissionError, match="403"):
                call(who, given)
    assert sessions.get_session(bob, sid)["status"] == "active"
    assert [s["reps"] for s in sessions.session_sets(bob, sid)] == [10]


def test_empty_sessions_are_not_counted():
    u = _user()
    sessions.end_session("shin", sessions.start_session(u), 60)
    assert stats.overview(u)["sessions"] == 0 and sessions.user_stats(u)["sessions"] == 0


# ---------- reps and hold time are separate ----------
def test_holds_are_not_added_to_reps():
    u = _user()
    sid = sessions.start_session(u)
    sessions.log_set("shin", sid, "Plank", 60, 90)
    sessions.log_set("shin", sid, "Squat", 10, 50)
    sessions.end_session("shin", sid, 60)
    for got in (sessions.totals("shin", sid), stats.overview(u)):
        assert (got["reps"], got["seconds"], got["avg_form"]) == (10, 60, 70)
        assert round(got["kcal"], 1) == 7.4  # 60 s x 0.07 + 10 x 0.32
    assert sessions.user_stats(u)["reps"] == 10
    row = sessions.recent_sessions(u)[0]
    assert (row["reps"], row["seconds"], row["sets"]) == (10, 60, 2)
    assert list(stats.active_days(u).values()) == [2]  # sets that day


def test_hold_only_session_still_counts():
    u = _user()
    sid = sessions.start_session(u)
    sessions.log_set("shin", sid, "Plank", 30, 80)
    sessions.end_session("shin", sid, 40)
    o = stats.overview(u)
    assert (o["reps"], o["seconds"], o["avg_form"], o["days_trained"], o["streak"]) == (0, 30, 80, 1, 1)


def test_exercise_progress_is_per_exercise():
    sid = sessions.start_session(_user())
    sessions.log_set("shin", sid, "Squat", 12, 90)
    sessions.log_set("shin", sid, "Squat", 10, 90)
    assert sessions.exercise_progress("shin", sid, "Squat") == {"amount": 22, "sets": 2}
    assert sessions.exercise_progress("shin", sid, "Plank") == {"amount": 0, "sets": 0}
    assert sessions.exercise_progress("shin", None, "Squat") == {"amount": 0, "sets": 0}


# ---------- what to do next, and progress over time ----------
def test_next_item_is_the_first_unfinished_one():
    u, today = _user(), dt.date.today()
    assert plans.next_item(u) is None  # rest day
    plans.save_plan(u, {today.weekday(): [("Squat", 1, 10), ("Plank", 1, 30)]})
    assert plans.next_item(u)["exercise"] == "Squat"
    sid = sessions.start_session(u)
    sessions.log_set("shin", sid, "Squat", 10, 90)
    assert plans.next_item(u)["exercise"] == "Plank"
    sessions.log_set("shin", sid, "Plank", 30, 90)
    assert plans.next_item(u) is None


def _log_on(sid, day, exercise, reps, form):
    sessions.log_set("shin", sid, exercise, reps, form)
    at = dt.datetime.combine(day, dt.time(12)).timestamp()
    with db.transaction() as conn:
        conn.execute("UPDATE sets SET created_at = %s WHERE id = (SELECT MAX(id) FROM sets)", (at,))


def test_weekly_amounts_include_empty_weeks():
    today = dt.date(2026, 12, 30)  # a Wednesday
    sid = sessions.start_session(_user())
    _log_on(sid, dt.date(2026, 12, 14), "Squat", 10, 80)  # Monday, two weeks back
    _log_on(sid, dt.date(2026, 12, 20), "Squat", 12, 90)  # Sunday of that week
    _log_on(sid, dt.date(2026, 12, 28), "Squat", 15, 95)
    _log_on(sid, dt.date(2026, 12, 28), "Plank", 60, 50)  # another exercise
    _log_on(sid, dt.date(2026, 10, 1), "Squat", 99, 99)   # too old
    rows = stats.weekly("shin", "Squat", today=today)
    assert len(rows) == 8 and [r["amount"] for r in rows[:5]] == [0] * 5
    assert rows[-3:] == [
        {"week": dt.date(2026, 12, 14), "amount": 22, "form": 85},
        {"week": dt.date(2026, 12, 21), "amount": 0, "form": None},
        {"week": dt.date(2026, 12, 28), "amount": 15, "form": 95},
    ]


def test_bests_are_single_sets_not_sums():
    u = _user()
    assert stats.bests(u) == {}
    sid = sessions.start_session(u)
    for exercise, amount in (("Squat", 10), ("Squat", 14), ("Squat", 12), ("Plank", 45)):
        sessions.log_set("shin", sid, exercise, amount, 90)
    assert stats.bests(u) == {"Squat": 14, "Plank": 45}


# ---------- moving from the old SQLite file ----------
OLD_SCHEMA = """
CREATE TABLE users (username TEXT PRIMARY KEY COLLATE NOCASE, created_at REAL, last_login REAL);
CREATE TABLE sessions (id INTEGER PRIMARY KEY, username TEXT, started_at REAL, ended_at REAL, duration_s REAL, status TEXT);
CREATE TABLE sets (id INTEGER PRIMARY KEY, session_id INTEGER, exercise TEXT, reps INTEGER, avg_form REAL, created_at REAL);
CREATE TABLE user_settings (username TEXT PRIMARY KEY, exercise TEXT, target_reps INTEGER, target_sets INTEGER,
                            camera_on INTEGER, voice_on INTEGER, overlay_on INTEGER, updated_at REAL);
CREATE TABLE plan_items (id INTEGER PRIMARY KEY, username TEXT, weekday INTEGER, position INTEGER, exercise TEXT,
                         target_sets INTEGER, target_reps INTEGER);
INSERT INTO users VALUES ('Shin', 1.5, 2.5);
INSERT INTO sessions VALUES (7, 'Shin', 1767225600.123456, NULL, 0, 'active');
INSERT INTO sets VALUES (41, 7, 'Squat', 12, 93.25, 1767225700.5);
PRAGMA user_version = 4;
"""


def test_import_copies_the_old_file_once(tmp_path):
    import sqlite3

    from scripts.db_tool import import_sqlite

    path = tmp_path / "old gym.db"
    old = sqlite3.connect(path)
    old.executescript(OLD_SCHEMA)
    old.close()
    before = path.read_bytes()
    assert import_sqlite(path) == {"users": 1, "sessions": 1, "sets": 1, "user_settings": 0, "plan_items": 0}
    assert sessions.get_session("Shin", 7)["started_at"] == 1767225600.123456
    assert sessions.session_sets("Shin", 7)[0]["id"] == 41
    assert path.read_bytes() == before
    assert sessions.start_session("Shin") == 8  # ids go on after the copied ones
    with pytest.raises(ValueError):
        import_sqlite(path)
    assert db.query("SELECT COUNT(*) AS n FROM users")[0]["n"] == 1


def test_only_one_session_is_active_when_two_tabs_start_together():
    from concurrent.futures import ThreadPoolExecutor

    u = _user()
    with ThreadPoolExecutor(4) as tabs:
        list(tabs.map(sessions.start_session, [u] * 8))
    assert db.query("SELECT COUNT(*) AS n FROM sessions WHERE status = 'active'")[0]["n"] == 1


def test_repeated_reads_are_cached_until_a_write():
    sid = sessions.start_session(_user())
    sessions.log_set("shin", sid, "Squat", 10, 90)
    first = sessions.session_sets("shin", sid)
    first[0]["reps"] = 999  # a caller changing its copy must not change the cache
    with db._ready_pool().connection() as conn:
        conn.execute("UPDATE sets SET reps = 11")  # another server: not seen until the cache expires
    assert sessions.session_sets("shin", sid)[0]["reps"] == 10
    sessions.log_set("shin", sid, "Squat", 12, 90)
    assert [r["reps"] for r in sessions.session_sets("shin", sid)] == [11, 12]
