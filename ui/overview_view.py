"""HTML blocks for the Overview page: today's plan, this week, activity grid."""
import datetime as dt
from html import escape

import plans
import sessions
from ui.components import compact


def today_card(user: str) -> str:
    today = dt.date.today()
    items = plans.today_progress(user)
    head = f'<div class="ov-head"><h3>Today\'s plan</h3><span>{today:%A, %d %b}</span></div>'
    if not plans.has_plan(user):
        body = '<p class="ov-empty"><b>No plan yet.</b> Pick a starter plan or build your own, and each day\'s workout will show up here.</p>'
    elif not items:
        body = '<p class="ov-empty"><b>Rest day.</b> Recovery is part of the plan. You can still train from Live workout.</p>'
    else:
        done = sum(1 for i in items if i["done"])
        head = head.replace("</span>", f' &middot; {done} of {len(items)} done</span>')
        rows = ""
        for it in items:
            pct = round(100 * it["done_sets"] / it["target_sets"])
            rows += (
                f'<div class="plan-row{" done" if it["done"] else ""}">'
                f'<div class="pr-tick">{"&#10003;" if it["done"] else ""}</div>'
                f'<div class="pr-main"><b>{escape(it["exercise"])}</b>'
                f'<small>{it["target_sets"]} sets &times; {sessions.amount_label(it["exercise"], it["target_reps"])}</small></div>'
                f'<div class="pr-prog"><div class="sb-bar" style="--n:{it["target_sets"]}"><span style="width:{pct}%"></span></div>'
                f'<small>{it["done_sets"]}/{it["target_sets"]} sets</small></div></div>'
            )
        body = rows
    return compact(f'<div class="ov-card">{head}{body}</div>')


def week_card(user: str) -> str:
    cells = ""
    for d in plans.week_strip(user):
        if d["trained"]:
            state, note = "trained", "Done"
        elif d["planned"] and d["future"]:
            state, note = "planned", f'{d["planned"]} ex.'
        elif d["planned"]:
            state, note = "missed", "Missed" if not d["today"] else f'{d["planned"]} ex.'
        else:
            state, note = "rest", "Rest"
        cells += (
            f'<div class="wk-day {state}{" today" if d["today"] else ""}">'
            f'<small>{d["label"]}</small><b>{d["date"].day}</b><em>{note}</em></div>'
        )
    return compact(f'<div class="ov-card"><div class="ov-head"><h3>This week</h3><span>Mon to Sun</span></div><div class="wk-strip">{cells}</div></div>')


def _level(sets: int) -> int:
    return 0 if sets <= 0 else 1 if sets < 3 else 2 if sets < 6 else 3 if sets < 10 else 4


def heatmap_card(by_day: dict, weeks: int = 12) -> str:
    today = dt.date.today()
    start = today - dt.timedelta(days=today.weekday()) - dt.timedelta(weeks=weeks - 1)
    cells = ""
    for i in range(weeks * 7):  # column-major: one column per week, Monday at the top
        week, row = divmod(i, 7)
        d = start + dt.timedelta(weeks=week, days=row)
        if d > today:
            cells += '<i class="hm off"></i>'
            continue
        sets = by_day.get(d, 0)
        cells += f'<i class="hm l{_level(sets)}" title="{d:%a %d %b}: {sets} {"set" if sets == 1 else "sets"}"></i>'
    legend = "".join(f'<i class="hm l{n}"></i>' for n in range(5))
    return compact(
        f'<div class="ov-card"><div class="ov-head"><h3>Last {weeks} weeks</h3><span>Each square is a day</span></div>'
        f'<div class="heat" style="grid-template-columns:repeat({weeks},1fr)">{cells}</div>'
        f'<div class="heat-legend"><small>Less</small>{legend}<small>More</small></div></div>'
    )
