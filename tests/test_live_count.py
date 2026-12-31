"""Practice reps stay out of real sets, and the side panel shows the set in progress."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analysis as A  # noqa: E402
import auth  # noqa: E402
import db  # noqa: E402
import sessions  # noqa: E402
from tests.test_pose import FPS, squat, wave  # noqa: E402
from ui import video  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    db.configure(tmp_path / "test.db")


def reps(an, n, start):
    """Do n squats and return the last frame's result and the time afterwards."""
    for i, theta in enumerate(wave(85, 175, n, 2.0)):
        r = an.update(squat(theta), "Squat", start + i / FPS)
    return r, start + 100.0


def test_practice_reps_do_not_count_in_the_first_real_set():
    an = A.Analyzer()
    an.configure(10, False)
    _, t = reps(an, 4, 0.0)
    an.configure(10, True)
    assert an.update(squat(175), "Squat", t).rep_count == 0


def test_reps_done_while_paused_are_ignored_and_earlier_reps_are_kept():
    an = A.Analyzer()
    an.configure(10, True)
    _, t = reps(an, 2, 0.0)
    an.configure(10, False)
    _, t = reps(an, 3, t)
    an.configure(10, True)
    assert an.update(squat(175), "Squat", t).rep_count == 2


def test_ending_while_paused_saves_only_the_real_reps():
    an = A.Analyzer()
    an.configure(10, True)
    _, t = reps(an, 2, 0.0)
    an.configure(10, False)
    reps(an, 3, t)
    assert an.partial().reps == 2
    assert an.partial() is None


def test_a_new_session_does_not_inherit_the_previous_set():
    proc = video.GymVideoProcessor()
    proc.configure("Squat", True, False, sid=1, running=True, target=10)
    _, t = reps(proc.analyzer, 2, 0.0)
    proc.configure("Squat", True, False, sid=1, running=False, target=10)  # paused
    proc.configure("Squat", True, False, sid=2, running=True, target=10)   # different session
    assert proc.analyzer.update(squat(175), "Squat", t).rep_count == 0


def test_side_panel_shows_reps_of_the_set_in_progress():
    from streamlit.testing.v1 import AppTest

    user = auth.get_or_create_user("shin")
    sid = sessions.start_session(user)

    def app(sid):
        import streamlit as st

        from ui.live_panel import _live_card

        class Proc:
            def set_count(self):
                return 4

        st.session_state.update(sid=sid, running=True, started_at=0.0, elapsed_before=0.0,
                                exercise="Squat", target_reps=12, target_sets=3, cam_proc=Proc())
        _live_card()

    at = AppTest.from_function(app, args=(sid,)).run(timeout=30)
    assert not at.exception
    assert "4 of 36 reps" in at.markdown[0].value


def live_card(sid, exercise, reps, sets):
    from streamlit.testing.v1 import AppTest

    def app(sid, exercise, reps, sets):
        import streamlit as st

        from ui.live_panel import _live_card

        st.session_state.update(sid=sid, running=True, started_at=0.0, elapsed_before=0.0,
                                exercise=exercise, target_reps=reps, target_sets=sets)
        _live_card()

    at = AppTest.from_function(app, args=(sid, exercise, reps, sets)).run(timeout=30)
    assert not at.exception
    return at.markdown[0].value


def test_card_ignores_other_exercises():
    sid = sessions.start_session(auth.get_or_create_user("shin"))
    for _ in range(3):
        sessions.log_set(sid, "Squat", 12, 90)
    card = live_card(sid, "Plank", 30, 3)
    assert "Set 1 of 3" in card and "0 of 90 sec" in card


def test_card_says_when_all_sets_are_done():
    sid = sessions.start_session(auth.get_or_create_user("shin"))
    for _ in range(3):
        sessions.log_set(sid, "Squat", 12, 90)
    assert "All sets done" in live_card(sid, "Squat", 12, 3)
