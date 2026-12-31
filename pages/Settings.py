"""Settings: camera, voice and overlay switches plus the defaults used when you start a session."""
import streamlit as st

import sessions
from auth import require_login
from ui.sidebar import render_sidebar
from ui.controls import render_target_controls
from ui.state import setting_changed, widget_key
from ui.theme import inject_theme

st.set_page_config(page_title="Settings", page_icon=":material/fitness_center:", layout="wide", initial_sidebar_state="expanded")
user = require_login("app.py")
inject_theme()
render_sidebar(user)

stats = sessions.user_stats(user)

st.markdown('<h1 class="page-title">Settings</h1>', unsafe_allow_html=True)
st.markdown('<p class="page-sub">Changes save automatically and are remembered next time you sign in.</p>', unsafe_allow_html=True)

left, right = st.columns(2, gap="large")
with left:
    st.markdown('<p class="sb-label">Live workout</p>', unsafe_allow_html=True)
    with st.container(border=True, key="set_live"):
        st.toggle("Camera", key=widget_key("camera_on"), help="Show the live camera on the Live workout page.",
                  on_change=setting_changed, args=("camera_on", user))
        st.toggle("Skeleton overlay", key=widget_key("overlay_on"), help="Draw the body points and cues on the video.",
                  on_change=setting_changed, args=("overlay_on", user))
        st.toggle("Voice coach", key=widget_key("voice_on"), help="Spoken form tips during a set.",
                  on_change=setting_changed, args=("voice_on", user))
with right:
    st.markdown('<p class="sb-label">Session defaults</p>', unsafe_allow_html=True)
    with st.container(border=True, key="set_defaults"):
        render_target_controls(user, "Starting exercise")

st.markdown('<p class="sb-label">Account</p>', unsafe_allow_html=True)
since = f"{stats['member_since']:%d %b %Y}" if stats["member_since"] else "today"
st.markdown(
    f'<div class="set-account"><div class="sb-avatar">{user[:1].upper()}</div>'
    f'<div><b>{user}</b><small>Member since {since} &middot; {stats["sessions"]} sessions &middot; {stats["reps"]} reps</small></div></div>',
    unsafe_allow_html=True,
)
