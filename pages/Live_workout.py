"""Live workout: camera on the left, session controls on the right, details below."""
import streamlit as st

import sessions
from auth import require_login
from ui.live_panel import render_live_panel
from ui.session_view import render_session_details
from ui.sidebar import render_sidebar
from ui.state import elapsed
from ui.theme import inject_theme
from ui.video import render_video
from ui.voice import render_voice

st.set_page_config(page_title="Live workout", page_icon=":material/fitness_center:", layout="wide", initial_sidebar_state="expanded")
user = require_login("app.py")
inject_theme()
render_sidebar(user)
s = st.session_state

st.markdown(f'<h1 class="page-title">Live workout</h1>', unsafe_allow_html=True)
st.markdown(
    f'<p class="page-sub">{s.exercise}, {s.target_sets} sets of {sessions.amount_label(s.exercise, s.target_reps)}. '
    f'{"Voice coach on." if s.voice_on else "Voice coach off."}</p>',
    unsafe_allow_html=True,
)

cam, panel = st.columns([2.1, 1], gap="large")
with cam:
    render_video()
    render_voice()
with panel:
    render_live_panel(user)

if s.sid is None and s.last_sid is None:
    st.markdown(
        '<p class="sb-empty">Press <b>Start session</b>. Reps, form and calories appear here as you train.</p>',
        unsafe_allow_html=True,
    )
elif s.sid is not None:
    st.fragment(lambda: render_session_details(s.sid, live_seconds=elapsed()), run_every=2 if s.running else None)()
else:
    st.markdown('<p class="sb-label">Session summary</p>', unsafe_allow_html=True)
    render_session_details(s.last_sid)
