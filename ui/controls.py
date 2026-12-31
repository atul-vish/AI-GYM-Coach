"""Exercise, amount and sets controls. Used by the Live workout setup and by Settings."""
import streamlit as st

import sessions
from ui.state import save_prefs, setting_changed, widget_key


def _on_exercise(user: str) -> None:
    """A new exercise has its own sensible amount (seconds for holds, reps otherwise)."""
    setting_changed("exercise", user)
    st.session_state.target_reps = sessions.default_amount(st.session_state.exercise)
    save_prefs(user)


def render_target_controls(user: str, exercise_label: str = "Exercise") -> None:
    s = st.session_state
    st.selectbox(
        exercise_label,
        sessions.EXERCISES,
        key=widget_key("exercise"),
        format_func=lambda e: f"{e}  ·  {sessions.EXERCISE_INFO[e]['group']}",
        on_change=_on_exercise,
        args=(user,),
    )
    lo, hi, step = sessions.amount_range(s.exercise)
    s.target_reps = max(lo, min(hi, round(s.target_reps / step) * step))  # keep the saved value inside the slider
    hold = sessions.unit(s.exercise) == "sec"
    st.slider("Seconds per set" if hold else "Reps per set", lo, hi, step=step, key=widget_key("target_reps"),
              on_change=setting_changed, args=("target_reps", user))
    s.target_sets = min(s.target_sets, 8)  # a plan may ask for more than the slider allows
    st.slider("Sets", 1, 8, key=widget_key("target_sets"), on_change=setting_changed, args=("target_sets", user))
    st.caption(sessions.EXERCISE_INFO[s.exercise]["tip"])
