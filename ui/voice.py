"""Speaks the coach's lines with the browser's built-in voice (no paid service, nothing to install)."""
import streamlit as st

# Runs in the page each time the data changes. window.gymVoiceSaid stops a line being repeated on reruns.
_JS = """
export default function ({ data }) {
  if (!window.speechSynthesis || !data.n || window.gymVoiceSaid === data.id) return
  window.gymVoiceSaid = data.id
  if (speechSynthesis.pending) speechSynthesis.cancel()  // never fall behind the workout
  speechSynthesis.speak(new SpeechSynthesisUtterance(data.text))
}
"""
_speak = st.components.v2.component("gym_voice", js=_JS)


def _poll() -> None:
    proc = st.session_state.get("cam_proc")
    if proc is None:
        return
    n, text = proc.spoken()
    _speak(key="gym_voice", data={"id": f"{id(proc)}-{n}", "n": n, "text": text})


def render_voice() -> None:
    """Call after render_video(). Does nothing while the Voice coach switch is off."""
    if st.session_state.get("voice_on", True):
        st.fragment(_poll, run_every=0.5)()
