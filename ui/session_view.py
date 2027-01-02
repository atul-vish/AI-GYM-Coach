"""Session details: summary tiles, per-exercise breakdown, set log and an amount-per-set chart."""
import datetime as dt
import time

import pandas as pd
import streamlit as st

import sessions
from auth import current_user
from ui.components import compact, fmt_duration, tiles


def render_session_details(session_id: int, live_seconds: float | None = None) -> None:
    user = current_user()
    try:
        sess = sessions.get_session(user, session_id)
    except PermissionError:  # the browser sends the picked ID, so it can be tampered with
        st.error("403: you do not have access to this session.")
        return
    totals = sessions.totals(user, session_id)
    sets = sessions.session_sets(user, session_id)

    if live_seconds is not None:
        duration = live_seconds
    elif sess["status"] in ("done", "abandoned"):
        duration = sess["duration_s"]
    else:
        duration = time.time() - sess["started_at"]
    started = dt.datetime.fromtimestamp(sess["started_at"])
    status = {"active": "In progress", "done": "Completed"}.get(sess["status"], "Ended early")

    st.markdown(
        compact(
            f"""
            <div class="sv-head"><div><h3>Session #{session_id}</h3>
              <p>{started:%A, %d %b %Y} &middot; started {started:%H:%M}</p></div>
              <span class="sb-chip {'live' if sess['status'] == 'active' else 'idle'}"><i></i>{status}</span></div>
            """
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        tiles(
            [
                ("Duration", fmt_duration(duration), ""),
                ("Reps", totals["reps"], ""),
                ("Hold time", fmt_duration(totals["seconds"]) if totals["seconds"] else "--", ""),
                ("Sets", totals["sets"], ""),
                ("Avg form", f"{totals['avg_form']:.0f}%" if sets else "--", "good"),
                ("Calories (est.)", f"{totals['kcal']:.0f}" if sets else "--", "hot"),
            ],
            cols=6,
        ),
        unsafe_allow_html=True,
    )
    if not sets:
        st.markdown('<p class="sb-empty">No sets logged in this session yet.</p>', unsafe_allow_html=True)
        return

    left, right = st.columns([1, 1], gap="large")
    with left:
        st.markdown('<p class="sb-label">By exercise</p>', unsafe_allow_html=True)
        by_ex = pd.DataFrame(sessions.exercise_breakdown(user, session_id)).rename(
            columns={"exercise": "Exercise", "sets": "Sets", "reps": "Reps or sec", "avg_form": "Avg form %"}
        )
        by_ex["Avg form %"] = by_ex["Avg form %"].round(0).astype(int)
        st.dataframe(by_ex, hide_index=True, width="stretch")
    with right:
        st.markdown('<p class="sb-label">Amount per set</p>', unsafe_allow_html=True)
        chart = pd.DataFrame({"Set": [f"{i + 1}" for i in range(len(sets))], "Reps or sec": [s["reps"] for s in sets]})
        st.bar_chart(chart, x="Set", y="Reps or sec", color="#2D5BFF", height=220)

    st.markdown('<p class="sb-label">Set log</p>', unsafe_allow_html=True)
    log = pd.DataFrame(
        {
            "Set": range(1, len(sets) + 1),
            "Exercise": [s["exercise"] for s in sets],
            "Amount": [sessions.amount_label(s["exercise"], s["reps"]) for s in sets],
            "Form %": [round(s["avg_form"]) for s in sets],
            "Time": [dt.datetime.fromtimestamp(s["created_at"]).strftime("%H:%M:%S") for s in sets],
        }
    )
    st.dataframe(log, hide_index=True, width="stretch")
