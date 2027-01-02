"""Every page opens, and the setup chosen on one page is still there on the next. The camera is stubbed."""
import datetime as dt
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

import auth  # noqa: E402
import db  # noqa: E402
import plans  # noqa: E402
import prefs  # noqa: E402
import sessions  # noqa: E402
from ui import video  # noqa: E402


@pytest.fixture(autouse=True)
def setup(fresh_db, monkeypatch):
    stopped = SimpleNamespace(video_processor=None, state=SimpleNamespace(playing=False, signalling=False))
    monkeypatch.setattr(video, "webrtc_streamer", lambda **kwargs: stopped)  # needs a real browser


def open_page(name: str, user: str = "shin") -> AppTest:
    auth.get_or_create_user(user)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["username"] = user
    return at.switch_page(f"pages/{name}.py").run()


@pytest.mark.parametrize("page", sorted(p.stem for p in (ROOT / "pages").glob("*.py")))
def test_every_page_opens(page):
    assert not open_page(page).exception


def test_live_page_has_no_demo_button():
    at = open_page("Live_workout")
    at.button(key="btn_start").click().run()
    assert not at.exception
    assert not [b for b in at.button if "demo" in b.label.lower()]


def test_settings_survive_page_changes():
    at = open_page("Settings")
    at.toggle(key="w_voice_on").set_value(False).run()
    at.selectbox(key="w_exercise").set_value("Plank").run()
    at.slider(key="w_target_sets").set_value(5).run()
    for page in ("Overview", "Live_workout", "Settings", "Live_workout"):
        at.switch_page(f"pages/{page}.py").run()
        at.run()
        s = at.session_state
        assert (s["voice_on"], s["exercise"], s["target_reps"], s["target_sets"]) == (False, "Plank", 30, 5), page


def test_unknown_saved_exercise_falls_back_to_squat():
    auth.get_or_create_user("shin")
    prefs.save("shin", exercise="Gone")
    at = open_page("Settings")
    assert not at.exception
    assert at.session_state["exercise"] == "Squat"


def test_overview_shows_hold_time_apart_from_reps():
    user = auth.get_or_create_user("shin")
    sid = sessions.start_session(user)
    sessions.log_set("shin", sid, "Plank", 90, 90)
    sessions.log_set("shin", sid, "Squat", 10, 90)
    sessions.end_session("shin", sid, 200)
    at = open_page("Overview")
    assert not at.exception
    page = " ".join(m.value for m in at.markdown)
    assert "<small>Total reps</small><strong>10</strong>" in page
    assert "<small>Hold time</small><strong>01:30</strong>" in page
    assert at.selectbox(key="history_pick").options[0].endswith("10 reps + 01:30 hold  ·  2 sets")


@pytest.mark.parametrize("voice", [True, False])
def test_live_page_opens_with_a_camera_and_voice(monkeypatch, voice):
    proc = SimpleNamespace(configure=lambda **kw: None, spoken=lambda: (1, "1"), set_count=lambda: 0, snapshot=lambda: (None, 0.0))
    playing = SimpleNamespace(video_processor=proc, state=SimpleNamespace(playing=True, signalling=False))
    monkeypatch.setattr(video, "webrtc_streamer", lambda **kwargs: playing)
    auth.get_or_create_user("shin")
    prefs.save("shin", voice_on=voice)
    assert not open_page("Live_workout").exception


def test_next_exercise_is_offered_when_all_sets_are_done():
    user = auth.get_or_create_user("shin")
    plans.save_plan(user, {dt.date.today().weekday(): [("Squat", 1, 12), ("Plank", 2, 30)]})
    prefs.save(user, exercise="Squat", target_reps=12, target_sets=1)
    at = open_page("Live_workout")
    at.button(key="btn_start").click().run()
    assert not [b for b in at.button if b.key == "btn_next"]
    sessions.log_set("shin", at.session_state["sid"], "Squat", 12, 90)
    at.run()
    assert at.button(key="btn_next").label == "Next: Plank"
    at.button(key="btn_next").click().run()
    assert not at.exception
    s = at.session_state
    assert (s["exercise"], s["target_reps"], s["target_sets"]) == ("Plank", 30, 2)
    assert not [b for b in at.button if b.key == "btn_next"]


def test_plan_buttons_work_during_a_session():
    user = auth.get_or_create_user("shin")
    plans.save_plan(user, {dt.date.today().weekday(): [("Squat", 1, 12), ("Plank", 2, 30)]})
    at = open_page("Live_workout")
    at.button(key="btn_start").click().run()
    at.button(key="plan_pick_1").click().run()
    assert not at.exception and at.session_state["exercise"] == "Plank"


def test_overview_shows_weekly_progress_and_best_set():
    user = auth.get_or_create_user("shin")
    sid = sessions.start_session(user)
    sessions.log_set("shin", sid, "Squat", 10, 90)
    sessions.log_set("shin", sid, "Plank", 40, 90)
    at = open_page("Overview")
    assert at.selectbox(key="ov_exercise").options == ["Squat", "Plank"]
    assert "10 reps" in " ".join(m.value for m in at.markdown)
    at.selectbox(key="ov_exercise").set_value("Plank").run()
    assert not at.exception
    assert "Best set <b>40 sec</b>" in " ".join(m.value for m in at.markdown)


# ---------- two users ----------
def two_users():
    """Alice and Bob, one finished session each. Returns their session IDs."""
    ids = []
    for name, reps in (("alice", 11), ("bob", 77)):
        sid = sessions.start_session(auth.get_or_create_user(name))
        sessions.log_set(name, sid, "Squat", reps, 90)
        sessions.end_session(name, sid, 60)
        ids.append(sid)
    return ids


def text(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown if not m.value.startswith("<style>"))


def test_a_tampered_history_pick_is_refused(monkeypatch):
    """The browser sends the picked session as text. Streamlit drops text that is not in the list, and our own check is behind it."""
    from streamlit.proto.WidgetStates_pb2 import WidgetState
    from streamlit.testing.v1.element_tree import Selectbox

    alices, bobs = two_users()
    at = open_page("Overview", "alice")
    assert f"Session #{alices}" in text(at) and not at.error

    real = Selectbox._widget_state.fget
    monkeypatch.setattr(Selectbox, "_widget_state", property(
        lambda box: WidgetState(id=box.id, string_value=str(bobs)) if box.key == "history_pick" else real(box)))
    at.run()
    assert not at.exception and f"Session #{bobs}" not in text(at) and "77" not in text(at)

    def app(sid):
        import streamlit as st

        from ui.session_view import render_session_details

        st.session_state["username"] = "alice"
        render_session_details(sid)

    for given in (bobs, str(bobs)):  # as if the ID had got past Streamlit
        at = AppTest.from_function(app, args=(given,)).run(timeout=30)
        assert "403" in at.error[0].value and not at.markdown and not at.exception


def test_logging_out_leaves_nothing_for_the_next_user():
    auth.get_or_create_user("alice")
    at = open_page("Live_workout", "alice")
    at.button(key="btn_start").click().run()
    sid = at.session_state["sid"]
    sessions.log_set("alice", sid, "Squat", 77, 90)
    at.button(key="btn_end").click().run()
    assert f"Session #{sid}" in text(at)  # Alice sees her own summary
    at.button(key="btn_logout").click().run()
    assert "username" not in at.session_state and "last_sid" not in at.session_state

    at.session_state["username"] = auth.get_or_create_user("bob")
    at.switch_page("pages/Live_workout.py").run()
    assert not at.exception and not at.error
    assert f"Session #{sid}" not in text(at) and "77" not in text(at)


@pytest.mark.parametrize("page", sorted(p.stem for p in (ROOT / "pages").glob("*.py")))
def test_pages_need_a_sign_in(page):
    two_users()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).switch_page(f"pages/{page}.py").run()
    assert not at.exception and "Start training" in text(at) and "Session #" not in text(at)


def test_a_crash_shows_no_details():
    import tomllib

    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert config["client"]["showErrorDetails"] == "none" and config["browser"]["gatherUsageStats"] is False
