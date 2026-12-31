"""Overview: the landing page after login. Today's plan, how often you train, and your history."""
import datetime as dt

import pandas as pd
import streamlit as st

import plans
import sessions
import stats
from auth import require_login
from ui.components import fmt_duration, human_date, tiles, work_label
from ui.overview_view import heatmap_card, today_card, week_card
from ui.session_view import render_session_details
from ui.sidebar import LIVE, PLAN, render_sidebar
from ui.theme import inject_theme

st.set_page_config(page_title="Overview", page_icon="🏋️", layout="wide", initial_sidebar_state="expanded")
user = require_login("app.py")
inject_theme()
render_sidebar(user)
s = st.session_state

o = stats.overview(user)
hour = dt.datetime.now().hour
greeting = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"

head, cta = st.columns([3, 1], gap="large", vertical_alignment="bottom")
with head:
    st.markdown(f'<h1 class="page-title">{greeting}, {user}</h1>', unsafe_allow_html=True)
    st.markdown(
        f'<p class="page-sub">{o["days_this_week"]} training {"day" if o["days_this_week"] == 1 else "days"} this week. '
        f'{"Keep the streak going." if o["streak"] else "Today is a good day to start."}</p>',
        unsafe_allow_html=True,
    )
with cta:
    if s.sid is not None:
        label = "Back to live workout"
    else:
        label = "Start live workout"
    if st.button(label, type="primary", icon=":material/play_arrow:", key="ov_start"):
        st.switch_page(LIVE)

st.markdown(
    tiles(
        [
            ("Days trained", o["days_trained"], "hot"),
            ("Day streak", o["streak"], ""),
            ("Sessions", o["sessions"], ""),
            ("Total reps", f'{o["reps"]:,}', ""),
            ("Hold time", fmt_duration(o["seconds"]) if o["seconds"] else "--", ""),
            ("Avg form", f'{o["avg_form"]:.0f}%' if o["avg_form"] is not None else "--", "good"),
            ("Calories (est.)", f'{o["kcal"]:,.0f}' if o["days_trained"] else "--", ""),
        ],
        cols=7,
    ),
    unsafe_allow_html=True,
)

a, b = st.columns([1.2, 1], gap="large")
with a:
    st.markdown(today_card(user), unsafe_allow_html=True)
    if not plans.has_plan(user):
        st.page_link(PLAN, label="Set up my workout plan", icon=":material/event_note:")
with b:
    st.markdown(week_card(user), unsafe_allow_html=True)

c, d = st.columns([1.2, 1], gap="large")
with c:
    st.markdown(heatmap_card(o["by_day"]), unsafe_allow_html=True)
with d:
    with st.container(border=True, key="ov_chart"):
        st.markdown('<div class="ov-head"><h3>Weekly progress</h3><span>Last 8 weeks</span></div>', unsafe_allow_html=True)
        bests = stats.bests(user)
        if bests:
            done = list(bests)
            picked = st.selectbox("Exercise", done, index=done.index(s.exercise) if s.exercise in done else 0, key="ov_exercise")
            rows = stats.weekly(user, picked)
            unit = {"reps": "Reps", "sec": "Seconds"}[sessions.unit(picked)]
            weeks = [f'{r["week"]:%d %b}' for r in rows]
            chart = pd.DataFrame({"Week of": pd.Categorical(weeks, categories=weeks, ordered=True), unit: [r["amount"] for r in rows]})
            st.bar_chart(chart, x="Week of", y=unit, color="#2D5BFF", height=200)
            form = rows[-1]["form"]
            st.markdown(
                f'<p class="sb-empty">Best set <b>{sessions.amount_label(picked, bests[picked])}</b>'
                f'{f" &middot; form this week <b>{form:.0f}%</b>" if form is not None else ""}</p>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown('<p class="sb-empty">Your totals per exercise show up after your first set. Holds are shown as hold time.</p>', unsafe_allow_html=True)

st.markdown('<p class="sb-label ov-section">History</p>', unsafe_allow_html=True)
history = [r for r in sessions.recent_sessions(user, limit=50) if r["id"] != s.sid]
if not history:
    st.markdown(
        '<p class="sb-empty">No finished sessions yet. Start a live workout and every session will be listed here with its sets.</p>',
        unsafe_allow_html=True,
    )
else:
    labels = {r["id"]: f'{human_date(r["started_at"])}  ·  {work_label(r["reps"], r["seconds"])}  ·  {r["sets"]} {"set" if r["sets"] == 1 else "sets"}' for r in history}
    chosen = st.selectbox("Session", list(labels), format_func=labels.get, key="history_pick")
    render_session_details(chosen)
