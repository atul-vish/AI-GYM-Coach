"""Workout sessions and sets (tables live in the Postgres database managed by db.py).

Your camera / form-analysis code only needs three calls:

    sid = sessions.start_session(username)
    sessions.log_set(username, sid, "Squat", reps=12, avg_form=93.5)
    sessions.end_session(username, sid, duration_s)

A session ID that is not this user's raises PermissionError, in every function that takes one.
The sidebar and the Sessions page read everything back from here.
"""
import datetime as dt
import time

import db

GROUPS = ["Legs", "Upper body", "Core", "Cardio"]

# name: (group, unit, kcal per rep or per second, default amount, how-to cue)
# unit "sec" means a timed hold: the number stored in `reps` is seconds. Calories are rough estimates.
_LIBRARY = {
    "Squat": ("Legs", "reps", 0.32, 12, "Feet shoulder-width apart, sit back and down, chest up."),
    "Lunge": ("Legs", "reps", 0.30, 10, "Step forward, lower the back knee toward the floor, switch legs."),
    "Glute bridge": ("Legs", "reps", 0.20, 12, "Lie on your back, push your hips up and squeeze at the top."),
    "Wall sit": ("Legs", "sec", 0.08, 30, "Back flat on a wall, thighs parallel to the floor. Hold."),
    "Push-up": ("Upper body", "reps", 0.45, 10, "Hands under shoulders, body in a straight line. Drop to your knees to make it easier."),
    "Chair dips": ("Upper body", "reps", 0.35, 10, "Hands on a sturdy chair behind you, bend your elbows and lower your hips."),
    "Pike push-up": ("Upper body", "reps", 0.40, 8, "Hips high in an upside-down V, bend your elbows to lower your head."),
    "Plank": ("Core", "sec", 0.07, 30, "Forearms on the floor, body in a straight line. Hold."),
    "Sit-up": ("Core", "reps", 0.25, 12, "Knees bent, curl up with your abs, lower with control."),
    "Mountain climbers": ("Core", "reps", 0.20, 20, "From a push-up position, drive your knees to your chest, alternating fast."),
    "Bicycle crunch": ("Core", "reps", 0.15, 16, "Bring an elbow to the opposite knee, alternate sides slowly."),
    "Jumping jacks": ("Cardio", "reps", 0.20, 20, "Jump your feet out and arms overhead, then back together."),
    "High knees": ("Cardio", "reps", 0.15, 20, "Run on the spot, lifting your knees to hip height."),
    "Burpees": ("Cardio", "reps", 0.50, 8, "Squat, kick back to a plank, jump in, then jump up."),
    "Skater jumps": ("Cardio", "reps", 0.30, 16, "Leap side to side, landing on one leg like a speed skater."),
}
EXERCISE_INFO = {
    name: {"group": g, "unit": u, "kcal": k, "default": d, "tip": tip} for name, (g, u, k, d, tip) in _LIBRARY.items()
}
EXERCISES = list(EXERCISE_INFO)
HOLDS = tuple(name for name, info in EXERCISE_INFO.items() if info["unit"] == "sec")
# Calories per rep (per second for holds). "Overhead press" is kept only so old history still counts.
KCAL_PER_REP = {name: info["kcal"] for name, info in EXERCISE_INFO.items()} | {"Overhead press": 0.25}


def unit(exercise: str) -> str:
    return EXERCISE_INFO.get(exercise, {}).get("unit", "reps")


def amount_range(exercise: str) -> tuple[int, int, int]:
    """(min, max, step) for the per-set target: seconds for holds, reps otherwise."""
    return (10, 90, 5) if unit(exercise) == "sec" else (4, 50, 1)


def default_amount(exercise: str) -> int:
    return EXERCISE_INFO.get(exercise, {}).get("default", 12)


def amount_label(exercise: str, n: int) -> str:
    return f"{n} {unit(exercise)}"


# ---------- writing ----------
# Closes sessions that were never ended. The end time is the last logged set, or the start if there is none.
_ABANDON = """UPDATE sessions SET
                  status = 'abandoned',
                  ended_at = COALESCE((SELECT MAX(created_at) FROM sets WHERE session_id = sessions.id), started_at),
                  duration_s = GREATEST(0, COALESCE((SELECT MAX(created_at) FROM sets WHERE session_id = sessions.id), started_at) - started_at)
              WHERE username = %s AND status = 'active'"""


def start_session(username: str) -> int:
    """Open a session. Any session this user left open is closed first, so only one is ever active."""
    with db.transaction() as conn:
        conn.execute("SELECT 1 FROM users WHERE username = %s FOR UPDATE", (username,))  # one start at a time per user
        conn.execute(_ABANDON, (username,))
        cur = conn.execute("INSERT INTO sessions (username, started_at) VALUES (%s, %s) RETURNING id", (username, time.time()))
        return cur.fetchone()["id"]


def log_set(username: str, session_id: int, exercise: str, reps: int, avg_form: float) -> None:
    """Record one finished set. avg_form is 0 to 100."""
    with db.transaction() as conn:
        saved = conn.execute(
            """INSERT INTO sets (session_id, exercise, reps, avg_form, created_at)
               SELECT id, %s, %s, %s, %s FROM sessions WHERE id = %s AND username = %s""",
            (exercise, int(reps), max(0.0, min(100.0, float(avg_form))), time.time(), session_id, username),
        ).rowcount
    if not saved:
        raise PermissionError("403: not this user's session")


def end_session(username: str, session_id: int, duration_s: float) -> None:
    get_session(username, session_id)
    with db.transaction() as conn:
        conn.execute(
            "UPDATE sessions SET ended_at = %s, duration_s = %s, status = 'done' WHERE id = %s AND status = 'active'",
            (time.time(), max(0.0, float(duration_s)), session_id),
        )


def abandon_stale(username: str, max_age_hours: float = 12) -> int:
    """Close sessions left 'active' (tab closed, laptop slept). Returns how many were closed.

    Their end time is the last logged set, or the start if no set was logged.
    """
    cutoff = time.time() - max_age_hours * 3600
    with db.transaction() as conn:
        return conn.execute(_ABANDON + " AND started_at < %s", (username, cutoff)).rowcount


# ---------- reading ----------
def get_session(username: str, session_id: int) -> dict:
    """The one ownership check. A missing session and someone else's look the same, so IDs cannot be probed."""
    rows = db.query("SELECT * FROM sessions WHERE id = %s AND username = %s", (session_id, username))
    if not rows:
        raise PermissionError("403: not this user's session")
    return rows[0]


def session_sets(username: str, session_id: int) -> list[dict]:
    get_session(username, session_id)
    return db.query("SELECT * FROM sets WHERE session_id = %s ORDER BY id", (session_id,))


def totals(username: str, session_id: int | None) -> dict:
    """Reps, hold seconds, sets, average form per set and estimated calories for one session."""
    return add_up(session_sets(username, session_id) if session_id is not None else [])


def add_up(sets: list[dict]) -> dict:
    """Totals for any list of sets. Hold time is kept apart from reps, and every set counts equally for form."""
    return {
        "reps": sum(s["reps"] for s in sets if unit(s["exercise"]) == "reps"),
        "seconds": sum(s["reps"] for s in sets if unit(s["exercise"]) == "sec"),
        "sets": len(sets),
        "avg_form": sum(s["avg_form"] for s in sets) / len(sets) if sets else 0.0,
        "kcal": sum(KCAL_PER_REP.get(s["exercise"], 0.2) * s["reps"] for s in sets),
    }


def exercise_progress(username: str, session_id: int | None, exercise: str) -> dict:
    """Reps (or seconds) and sets of one exercise in a session."""
    sets = [s for s in session_sets(username, session_id) if s["exercise"] == exercise] if session_id is not None else []
    return {"amount": sum(s["reps"] for s in sets), "sets": len(sets)}


def user_sets(username: str) -> list[dict]:
    """Every set this user has logged, oldest first."""
    return db.query(
        "SELECT t.* FROM sets t JOIN sessions s ON s.id = t.session_id WHERE s.username = %s ORDER BY t.id", (username,)
    )


def exercise_breakdown(username: str, session_id: int) -> list[dict]:
    out: dict[str, dict] = {}
    for s in session_sets(username, session_id):
        row = out.setdefault(s["exercise"], {"exercise": s["exercise"], "sets": 0, "reps": 0, "form_x_reps": 0.0})
        row["sets"] += 1
        row["reps"] += s["reps"]
        row["form_x_reps"] += s["avg_form"] * s["reps"]
    return [
        {"exercise": r["exercise"], "sets": r["sets"], "reps": r["reps"], "avg_form": r["form_x_reps"] / max(r["reps"], 1)}
        for r in out.values()
    ]


def recent_sessions(username: str, limit: int = 5, exclude_id: int | None = None) -> list[dict]:
    holds = ", ".join(["%s"] * len(HOLDS))
    rows = db.query(
        f"""SELECT s.id, s.started_at, s.duration_s, s.status, COUNT(t.id) AS sets,
                  COALESCE(SUM(CASE WHEN t.exercise IN ({holds}) THEN 0 ELSE t.reps END), 0) AS reps,
                  COALESCE(SUM(CASE WHEN t.exercise IN ({holds}) THEN t.reps ELSE 0 END), 0) AS seconds
           FROM sessions s LEFT JOIN sets t ON t.session_id = s.id
           WHERE s.username = %s GROUP BY s.id ORDER BY s.started_at DESC LIMIT %s""",
        (*HOLDS, *HOLDS, username, limit + 1),
    )
    rows = [r for r in rows if r["id"] != exclude_id]
    return rows[:limit]


def session_count(username: str) -> int:
    """Finished sessions with at least one set."""
    return db.query(
        """SELECT COUNT(*) AS n FROM sessions s WHERE s.username = %s AND s.status != 'active'
           AND EXISTS (SELECT 1 FROM sets t WHERE t.session_id = s.id)""",
        (username,),
    )[0]["n"]


def user_stats(username: str) -> dict:
    """Numbers for the sidebar user card: sessions, reps, streak, member since."""
    import stats  # local import: stats imports this module

    sess = session_count(username)
    user = db.query("SELECT created_at FROM users WHERE username = %s", (username,))
    return {
        "sessions": sess,
        "reps": add_up(user_sets(username))["reps"],
        "streak": stats.streak(stats.active_days(username)),
        "member_since": dt.datetime.fromtimestamp(user[0]["created_at"]) if user else None,
    }
