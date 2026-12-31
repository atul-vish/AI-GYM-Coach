"""Training history numbers for the Overview page.

A "training day" is a calendar day (server local time) with at least one logged set.
"""
import datetime as dt

import sessions


def active_days(username: str) -> dict[dt.date, int]:
    """{day: sets logged that day} for every day the user logged a set."""
    return _days(sessions.user_sets(username))


def _days(sets: list[dict]) -> dict[dt.date, int]:
    days: dict[dt.date, int] = {}
    for s in sets:
        d = dt.date.fromtimestamp(s["created_at"])
        days[d] = days.get(d, 0) + 1
    return days


def streak(days, today: dt.date | None = None) -> int:
    """Consecutive training days ending today (or yesterday, so the streak is not lost before you train)."""
    today = today or dt.date.today()
    have = set(days)
    cursor = today if today in have else today - dt.timedelta(days=1)
    n = 0
    while cursor in have:
        n += 1
        cursor -= dt.timedelta(days=1)
    return n


def overview(username: str) -> dict:
    sets = sessions.user_sets(username)
    days, total = _days(sets), sessions.add_up(sets)
    today = dt.date.today()
    monday = today - dt.timedelta(days=today.weekday())
    return {
        "days_trained": len(days),
        "streak": streak(days, today),
        "sessions": sessions.session_count(username),
        "reps": total["reps"],
        "seconds": total["seconds"],
        "avg_form": total["avg_form"] if sets else None,
        "kcal": total["kcal"],
        "days_this_week": sum(1 for d in days if monday <= d <= today),
        "by_day": days,
    }


def weekly(username: str, exercise: str, weeks: int = 8, today: dt.date | None = None) -> list[dict]:
    """Reps (or seconds) and average form per week, oldest first. `week` is the Monday; form is None if untrained."""
    today = today or dt.date.today()
    this_monday = today - dt.timedelta(days=today.weekday())
    by_week: dict[dt.date, list[dict]] = {this_monday - dt.timedelta(weeks=i): [] for i in reversed(range(weeks))}
    for s in sessions.user_sets(username):
        day = dt.date.fromtimestamp(s["created_at"])
        monday = day - dt.timedelta(days=day.weekday())
        if s["exercise"] == exercise and monday in by_week:
            by_week[monday].append(s)
    return [
        {"week": monday, "amount": sum(s["reps"] for s in sets), "form": sessions.add_up(sets)["avg_form"] if sets else None}
        for monday, sets in by_week.items()
    ]


def bests(username: str) -> dict[str, int]:
    """Largest single set of each exercise (seconds for holds)."""
    out: dict[str, int] = {}
    for s in sessions.user_sets(username):
        out[s["exercise"]] = max(out.get(s["exercise"], 0), s["reps"])
    return out
