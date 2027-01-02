"""AI Real-time GYM Trainer: login page (entry point).

Run with:  streamlit run app.py
"""
import streamlit as st

import sessions
from auth import current_user, login
from ui.login_ui import render_login

# Where users land right after login (relative to this file).
HOME_PAGE = "pages/Overview.py"

st.set_page_config(
    page_title="AI Real-time GYM Trainer",
    page_icon=":material/fitness_center:",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def go_home() -> None:
    st.switch_page(HOME_PAGE)


# Already signed in during this browser session: skip the login screen.
if current_user():
    go_home()

name = render_login()  # returns a name only once the password was accepted
if name:
    sessions.abandon_stale(name)  # close sessions left open by a closed tab
    login(name)
    go_home()
