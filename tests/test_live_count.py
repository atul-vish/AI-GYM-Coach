"""Practice reps stay out of real sets, and the side panel shows the set in progress."""
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analysis as A  # noqa: E402
import auth  # noqa: E402
import db  # noqa: E402
import sessions  # noqa: E402
from tests.test_pose import FPS, squat, wave  # noqa: E402
from ui import video  # noqa: E402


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
    proc.configure("shin", "Squat", True, False, sid=1, running=True, target=10)
    _, t = reps(proc.analyzer, 2, 0.0)
    proc.configure("shin", "Squat", True, False, sid=1, running=False, target=10)  # paused
    proc.configure("shin", "Squat", True, False, sid=2, running=True, target=10)   # different session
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

        st.session_state.update(username="shin", sid=sid, running=True, started_at=0.0, elapsed_before=0.0,
                                exercise="Squat", target_reps=12, target_sets=3, cam_proc=Proc())
        _live_card()

    at = AppTest.from_function(app, args=(sid,)).run(timeout=30)
    assert not at.exception
    assert "4 of 36 reps" in at.markdown[0].value


def live_card(sid, exercise, reps, sets, in_progress=0, running=True):
    from streamlit.testing.v1 import AppTest

    def app(sid, exercise, reps, sets, in_progress, running):
        from types import SimpleNamespace

        import streamlit as st

        from ui.live_panel import _live_card

        st.session_state.update(username="shin", sid=sid, running=running, started_at=0.0, elapsed_before=0.0,
                                exercise=exercise, target_reps=reps, target_sets=sets,
                                cam_proc=SimpleNamespace(set_count=lambda: in_progress))
        _live_card()

    at = AppTest.from_function(app, args=(sid, exercise, reps, sets, in_progress, running)).run(timeout=30)
    assert not at.exception
    return at.markdown[0].value


def test_card_ignores_other_exercises():
    sid = sessions.start_session(auth.get_or_create_user("shin"))
    for _ in range(3):
        sessions.log_set("shin", sid, "Squat", 12, 90)
    card = live_card(sid, "Plank", 30, 3)
    assert "Set 1 of 3" in card and "0 of 90 sec" in card


def test_card_says_when_all_sets_are_done():
    sid = sessions.start_session(auth.get_or_create_user("shin"))
    for _ in range(3):
        sessions.log_set("shin", sid, "Squat", 12, 90)
    assert "All sets done" in live_card(sid, "Squat", 12, 3)


# ---------- rest timer ----------
def saved_set(seconds_ago):
    """A session with one squat set, saved this long ago."""
    sid = sessions.start_session(auth.get_or_create_user("shin"))
    sessions.log_set("shin", sid, "Squat", 12, 90)
    with db.transaction() as conn:
        conn.execute("UPDATE sets SET created_at = %s", (time.time() - seconds_ago,))
    return sid


def test_card_counts_down_the_rest_after_a_set():
    # The card is drawn a moment after the set is saved, so allow for a slow computer.
    left = int(re.search(r"Rest (\d+)s", live_card(saved_set(15), "Squat", 12, 3)).group(1))
    assert 25 <= left <= 30


def test_no_rest_when_it_is_over_or_the_sets_are_done():
    assert "Rest" not in live_card(saved_set(46), "Squat", 12, 3)
    assert "Rest" not in live_card(saved_set(5), "Squat", 12, 1)


def test_rest_ends_when_the_next_set_starts():
    assert "Rest" not in live_card(saved_set(5), "Squat", 12, 3, in_progress=2)


def test_no_rest_while_paused():
    assert "Rest" not in live_card(saved_set(5), "Squat", 12, 3, running=False)


# ---------- switching exercise from the side panel ----------
@pytest.mark.parametrize("part", ["_card_and_next", "_plan_buttons"])
def test_picking_a_plan_item_redraws_the_whole_page(part):
    """The panel parts are fragments. Without a full rerun the camera keeps counting the old exercise."""
    from streamlit.testing.v1 import AppTest

    sid = sessions.start_session(auth.get_or_create_user("shin"))

    def app(sid, part):
        from unittest import mock

        import streamlit as st

        from ui import live_panel
        from ui.state import init_state

        init_state("shin")
        st.session_state.update(username="shin", sid=sid, running=True, exercise="Squat", target_reps=12, target_sets=1)
        live_panel._use_plan_item("Plank", 2, 30, "shin")  # the button's callback, which runs before the fragment
        with mock.patch.object(st, "rerun") as rerun:
            getattr(live_panel, part)("shin")
            getattr(live_panel, part)("shin")
        st.session_state.reruns = rerun.call_count

    at = AppTest.from_function(app, args=(sid, part)).run(timeout=30)
    assert not at.exception
    assert at.session_state["reruns"] == 1  # once, not on every tick
