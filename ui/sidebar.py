"""Left sidebar: brand, user card and the five menu items.

Call once near the top of every signed-in page:

    user = require_login("app.py")
    inject_theme()
    render_sidebar(user)
"""
import streamlit as st

import sessions
from auth import logout
from ui.components import compact
from ui.state import end, init_state

OVERVIEW = "pages/Overview.py"
LIVE = "pages/Live_workout.py"
PLAN = "pages/Workout_plan.py"
SETTINGS = "pages/Settings.py"


def render_sidebar(user: str) -> None:
    init_state(user)
    s = st.session_state
    stats = sessions.user_stats(user)
    since = f"Member since {stats['member_since']:%b %Y}" if stats["member_since"] else "New member"
    streak = f"{stats['streak']}-day streak" if stats["streak"] else "Start your streak today"

    with st.sidebar:
        st.markdown(
            compact(
                f"""
                <div class="sb-brand"><div class="sb-mark">
                  <svg width="22" height="22" viewBox="0 0 26 26" fill="none"><path d="M2 13h4M20 13h4M6 7v12M20 7v12M9 4v18M17 4v18M9 13h8" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/><circle cx="13" cy="13" r="2.4" fill="#2D5BFF"/></svg>
                </div><div><b>AI Gym Trainer</b><small>Real-time form coach</small></div></div>
                <div class="sb-user"><div class="sb-avatar">{user[:1].upper()}</div>
                  <div><b>{user}</b><small>{since}</small><small class="hot">{streak}</small></div></div>
                <p class="sb-label">Menu</p>
                """
            ),
            unsafe_allow_html=True,
        )

        st.page_link(OVERVIEW, label="Overview", icon=":material/space_dashboard:")
        st.page_link(LIVE, label="Live workout", icon=":material/videocam:")
        st.page_link(PLAN, label="Workout plan", icon=":material/event_note:")
        st.page_link(SETTINGS, label="Settings", icon=":material/settings:")

        if s.sid is not None:
            st.markdown(
                '<div class="sb-now"><span class="sb-chip live"><i></i>Session in progress</span></div>',
                unsafe_allow_html=True,
            )

        st.markdown('<div class="sb-spacer"></div>', unsafe_allow_html=True)
        if st.button("Log out", icon=":material/logout:", key="btn_logout"):
            if s.sid is not None:
                end()
            logout()
            st.switch_page("app.py")
