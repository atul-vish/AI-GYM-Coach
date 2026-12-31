"""AI Real-time GYM Trainer: login page (entry point).

Run with:  streamlit run app.py
"""
from pathlib import Path

import streamlit as st

import sessions
from auth import current_user, get_or_create_user, login
from ui.login_ui import render_login

BASE = Path(__file__).parent

# Where users land right after login (relative to this file).
HOME_PAGE = "pages/Overview.py"

st.set_page_config(
    page_title="AI Real-time GYM Trainer",
    page_icon=":material/fitness_center:",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def go_home() -> None:
    if (BASE / HOME_PAGE).exists():
        st.switch_page(HOME_PAGE)
    st.error(f"Missing page: {HOME_PAGE}")
    st.stop()


# Already signed in during this browser session: skip the login screen.
if current_user():
    go_home()

name = render_login()  # returns a valid name only after a successful submit
if name:
    with st.spinner("Warming up your coach..."):
        name = get_or_create_user(name)      # also creates the database on first run
        sessions.abandon_stale(name)         # close sessions left open by a closed tab
    login(name)
    go_home()
