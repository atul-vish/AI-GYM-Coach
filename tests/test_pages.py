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
def fresh_db(tmp_path, monkeypatch):
    db.configure(tmp_path / "test.db")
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
    sessions.log_set(sid, "Plank", 90, 90)
    sessions.log_set(sid, "Squat", 10, 90)
    sessions.end_session(sid, 200)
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
    sessions.log_set(at.session_state["sid"], "Squat", 12, 90)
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
    sessions.log_set(sid, "Squat", 10, 90)
    sessions.log_set(sid, "Plank", 40, 90)
    at = open_page("Overview")
    assert at.selectbox(key="ov_exercise").options == ["Squat", "Plank"]
    assert "10 reps" in " ".join(m.value for m in at.markdown)
    at.selectbox(key="ov_exercise").set_value("Plank").run()
    assert not at.exception
    assert "Best set <b>40 sec</b>" in " ".join(m.value for m in at.markdown)
