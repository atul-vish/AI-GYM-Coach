"""Small HTML helpers shared by the sidebar and the session pages."""
import datetime as dt
from html import escape


def compact(html: str) -> str:
    """Strip indentation and newlines. Streamlit's markdown treats indented lines as code."""
    return "".join(line.strip() for line in html.splitlines())


def fmt_duration(seconds: float) -> str:
    s = int(max(seconds, 0))
    h, rest = divmod(s, 3600)
    m, sec = divmod(rest, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def work_label(reps: int, seconds: int) -> str:
    """'10 reps', '01:30 hold' or '10 reps + 01:30 hold'."""
    parts = [f"{reps} reps"] if reps or not seconds else []
    return " + ".join(parts + ([f"{fmt_duration(seconds)} hold"] if seconds else []))


def human_date(ts: float) -> str:
    d = dt.datetime.fromtimestamp(ts)
    today = dt.date.today()
    if d.date() == today:
        return f"Today, {d:%H:%M}"
    if d.date() == today - dt.timedelta(days=1):
        return f"Yesterday, {d:%H:%M}"
    return f"{d:%d %b, %H:%M}"


def tiles(items: list[tuple], cols: int = 2) -> str:
    """items: (label, value, tone) where tone is '', 'hot' or 'good'."""
    cells = "".join(
        f'<div class="sb-tile {tone}"><small>{escape(label)}</small><strong>{escape(str(value))}</strong></div>'
        for label, value, tone in items
    )
    return compact(f'<div class="sb-tiles cols-{cols}">{cells}</div>')
