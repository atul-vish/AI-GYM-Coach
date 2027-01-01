"""Weekly workout plan: starter plans, saving, and today's progress.

Weekdays follow Python: 0 = Monday ... 6 = Sunday.
"""
import datetime as dt

import db
import sessions
import stats

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

LEVELS = {
    "Beginner": "New to exercise, or coming back after a break. Short sessions with rest days in between.",
    "Intermediate": "You train regularly. More volume, harder moves and shorter rests.",
    "Advanced": "You are fit and want a challenge. High volume, long holds and explosive moves.",
}

# days: {weekday: [(exercise, sets, reps or seconds), ...]}  (Monday = 0). Holds are in seconds.
STARTERS: dict[str, dict] = {
    "Beginner full body": {
        "level": "Beginner",
        "blurb": "Legs, push and core in three easy days. Build the basics first.",
        "days": {
            0: [("Squat", 3, 10), ("Glute bridge", 3, 12), ("Plank", 3, 20)],
            2: [("Push-up", 3, 6), ("Lunge", 2, 8), ("Sit-up", 3, 10)],
            4: [("Squat", 3, 12), ("Chair dips", 3, 8), ("Wall sit", 3, 20)],
        },
    },
    "Beginner cardio and core": {
        "level": "Beginner",
        "blurb": "Light cardio and core work to build stamina and a steady routine.",
        "days": {
            1: [("Jumping jacks", 3, 20), ("High knees", 3, 20), ("Sit-up", 3, 10)],
            3: [("Glute bridge", 3, 12), ("Plank", 3, 20), ("Bicycle crunch", 3, 12)],
            5: [("Jumping jacks", 3, 25), ("Mountain climbers", 3, 12), ("Plank", 3, 25)],
        },
    },
    "Intermediate full body": {
        "level": "Intermediate",
        "blurb": "Four days alternating legs and upper body, with longer holds.",
        "days": {
            0: [("Squat", 4, 15), ("Lunge", 3, 12), ("Glute bridge", 3, 15), ("Wall sit", 3, 40)],
            1: [("Push-up", 4, 10), ("Chair dips", 3, 12), ("Pike push-up", 3, 8)],
            3: [("Lunge", 4, 12), ("Squat", 3, 20), ("Plank", 3, 40)],
            4: [("Push-up", 4, 12), ("Pike push-up", 3, 10), ("Chair dips", 3, 15), ("Sit-up", 3, 15)],
        },
    },
    "Intermediate cardio and core": {
        "level": "Intermediate",
        "blurb": "Burpees, skater jumps and core circuits four days a week.",
        "days": {
            0: [("Burpees", 3, 8), ("High knees", 4, 30), ("Mountain climbers", 3, 20)],
            2: [("Skater jumps", 3, 16), ("Jumping jacks", 4, 30), ("Bicycle crunch", 3, 20)],
            3: [("Plank", 3, 45), ("Sit-up", 3, 20), ("Mountain climbers", 3, 24)],
            5: [("Burpees", 4, 10), ("Skater jumps", 3, 20), ("High knees", 3, 30)],
        },
    },
    "Advanced full body": {
        "level": "Advanced",
        "blurb": "Five heavy-volume days, Monday to Friday, with the weekend to recover.",
        "days": {
            0: [("Squat", 5, 20), ("Lunge", 4, 16), ("Wall sit", 3, 60), ("Glute bridge", 4, 20)],
            1: [("Push-up", 5, 15), ("Pike push-up", 4, 12), ("Chair dips", 4, 20)],
            2: [("Burpees", 4, 12), ("Skater jumps", 4, 24), ("Plank", 3, 60)],
            3: [("Lunge", 5, 16), ("Squat", 4, 25), ("Glute bridge", 4, 25), ("Wall sit", 3, 75)],
            4: [("Push-up", 5, 20), ("Pike push-up", 4, 15), ("Chair dips", 4, 20), ("Mountain climbers", 4, 30)],
        },
    },
    "Advanced HIIT and core": {
        "level": "Advanced",
        "blurb": "Six days of high-intensity intervals, power moves and long core holds.",
        "days": {
            0: [("Burpees", 5, 12), ("High knees", 5, 40), ("Mountain climbers", 4, 30)],
            1: [("Plank", 4, 75), ("Bicycle crunch", 4, 30), ("Sit-up", 4, 25)],
            2: [("Skater jumps", 5, 30), ("Jumping jacks", 5, 40), ("Burpees", 4, 15)],
            3: [("Push-up", 4, 20), ("Pike push-up", 4, 12), ("Mountain climbers", 4, 40)],
            4: [("Burpees", 5, 15), ("Skater jumps", 4, 30), ("High knees", 5, 40)],
            5: [("Plank", 4, 90), ("Sit-up", 4, 30), ("Bicycle crunch", 4, 40)],
        },
    },
}


def starters_for(level: str) -> dict[str, dict]:
    return {name: info for name, info in STARTERS.items() if info["level"] == level}


def get_plan(username: str) -> dict[int, list[dict]]:
    plan: dict[int, list[dict]] = {i: [] for i in range(7)}
    for r in db.query("SELECT * FROM plan_items WHERE username = %s ORDER BY weekday, position, id", (username,)):
        plan[r["weekday"]].append(r)
    return plan


def has_plan(username: str) -> bool:
    return bool(db.query("SELECT 1 FROM plan_items WHERE username = %s LIMIT 1", (username,)))


def _clean(items) -> list[tuple[str, int, int]]:
    out = []
    for ex, sets, reps in items:
        if ex in sessions.EXERCISES:
            out.append((ex, max(1, min(20, int(sets))), max(1, min(100, int(reps)))))
    return out


def save_plan(username: str, days: dict[int, list]) -> None:
    """Replace the whole plan. days = {weekday: [(exercise, sets, reps), ...]}; missing days become rest days."""
    with db.transaction() as conn:
        conn.execute("SELECT 1 FROM users WHERE username = %s FOR UPDATE", (username,))  # two tabs saving must not mix plans
        conn.execute("DELETE FROM plan_items WHERE username = %s", (username,))
        conn.cursor().executemany(  # sent together: one round trip, not one per exercise
            "INSERT INTO plan_items (username, weekday, position, exercise, target_sets, target_reps) VALUES (%s, %s, %s, %s, %s, %s)",
            [
                (username, weekday, pos, *item)
                for weekday, items in days.items() if 0 <= weekday <= 6
                for pos, item in enumerate(_clean(items))
            ],
        )


def apply_starter(username: str, name: str) -> None:
    save_plan(username, STARTERS[name]["days"])


def clear_plan(username: str) -> None:
    save_plan(username, {})


def sets_done_on(username: str, day: dt.date) -> dict[str, int]:
    """{exercise: sets logged} on a given day."""
    out: dict[str, int] = {}
    for r in db.query(
        "SELECT t.exercise, t.created_at FROM sets t JOIN sessions s ON s.id = t.session_id WHERE s.username = %s",
        (username,),
    ):
        if dt.date.fromtimestamp(r["created_at"]) == day:
            out[r["exercise"]] = out.get(r["exercise"], 0) + 1
    return out


def today_progress(username: str, day: dt.date | None = None) -> list[dict]:
    day = day or dt.date.today()
    done = sets_done_on(username, day)
    items = get_plan(username)[day.weekday()]
    left = dict(done)
    out = []
    for it in items:  # the same exercise twice in a day shares the sets in order
        got = min(left.get(it["exercise"], 0), it["target_sets"])
        left[it["exercise"]] = left.get(it["exercise"], 0) - got
        out.append({**it, "done_sets": got, "done": got >= it["target_sets"]})
    return out


def next_item(username: str, day: dt.date | None = None) -> dict | None:
    """The first of today's planned exercises that is not done, or None (all done, or a rest day)."""
    return next((it for it in today_progress(username, day) if not it["done"]), None)


def week_strip(username: str, today: dt.date | None = None) -> list[dict]:
    """Monday to Sunday of the current week: date, planned exercise count, trained flag."""
    today = today or dt.date.today()
    monday = today - dt.timedelta(days=today.weekday())
    plan = get_plan(username)
    trained = set(stats.active_days(username))
    return [
        {
            "date": monday + dt.timedelta(days=i),
            "label": WEEKDAYS[i][:3],
            "planned": len(plan[i]),
            "trained": (monday + dt.timedelta(days=i)) in trained,
            "today": (monday + dt.timedelta(days=i)) == today,
            "future": (monday + dt.timedelta(days=i)) > today,
        }
        for i in range(7)
    ]
