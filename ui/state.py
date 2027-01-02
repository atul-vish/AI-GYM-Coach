"""Session state shared by every signed-in page: live session timer, setup, saved preferences.

Settings you can read anywhere in your camera code:
    st.session_state["exercise"], ["target_reps"], ["target_sets"],
    ["camera_on"], ["voice_on"], ["overlay_on"], ["sid"] (active session id or None)
"""
import time

import streamlit as st

import prefs
import sessions
from auth import current_user

DEFAULTS = {
    "sid": None,            # id of the active session, None when no session is open
    "running": False,       # timer running (False while paused)
    "started_at": 0.0,      # wall-clock time the timer last started
    "elapsed_before": 0.0,  # seconds banked before the last pause
    "last_sid": None,       # the session that just ended, for the summary
    "camera_on": True,
    "voice_on": True,
    "overlay_on": True,
    "exercise": sessions.EXERCISES[0],
    "target_reps": 12,
    "target_sets": 3,
}


def init_state(user: str) -> None:
    for key, value in DEFAULTS.items():
        st.session_state.setdefault(key, value)
    # Load this user's saved setup once per login (exercise, targets, switches).
    if st.session_state.get("prefs_user") != user:
        st.session_state.update(prefs.load(user))
        st.session_state["prefs_user"] = user
    if st.session_state.exercise not in sessions.EXERCISES:  # e.g. one removed from the library
        st.session_state.exercise = sessions.EXERCISES[0]


def save_prefs(user: str) -> None:
    s = st.session_state
    prefs.save(
        user,
        exercise=s.exercise, target_reps=s.target_reps, target_sets=s.target_sets,
        camera_on=s.camera_on, voice_on=s.voice_on, overlay_on=s.overlay_on,
    )


# Streamlit forgets a widget's own key when its page is left. So the setup lives under its plain name
# ("voice_on"), and the widget that edits it uses a separate key ("w_voice_on").
def widget_key(name: str) -> str:
    """Key for the widget that edits this setting, filled with the current value. Call it just before the widget."""
    st.session_state[f"w_{name}"] = st.session_state[name]
    return f"w_{name}"


def setting_changed(name: str, user: str) -> None:
    """on_change callback: copy the widget's value into the setting and remember it for next time."""
    st.session_state[name] = st.session_state[f"w_{name}"]
    save_prefs(user)


def elapsed() -> float:
    s = st.session_state
    return s.elapsed_before + ((time.time() - s.started_at) if s.running else 0.0)


# Button callbacks: they run before the page re-renders, so numbers are never one click behind.
def start(user: str) -> None:
    s = st.session_state
    if s.sid is None:
        s.sid = sessions.start_session(user)
        s.elapsed_before = 0.0
    s.started_at = time.time()
    s.running = True
    s.last_sid = None


def pause() -> None:
    s = st.session_state
    s.elapsed_before = elapsed()
    s.running = False


def end() -> None:
    s = st.session_state
    from ui.video import flush_partial_set  # local import: ui.video needs the camera libraries

    flush_partial_set()  # keep reps from a set that was not finished
    sessions.end_session(current_user(), s.sid, elapsed())
    s.last_sid, s.sid = s.sid, None
    s.running, s.elapsed_before = False, 0.0
