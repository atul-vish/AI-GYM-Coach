"""What the voice coach says, and when."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis import FrameResult, SetResult  # noqa: E402
from coach import Coach  # noqa: E402


def frame(**kw) -> FrameResult:
    return FrameResult(**{"tracking": True, **kw})


def test_each_new_rep_says_its_number_once():
    c = Coach()
    said = [c.next_line(frame(rep_count=n), t) for t, n in enumerate([0, 1, 1, 2])]
    assert said == [None, "1", None, "2"]


def test_counting_starts_again_after_a_set():
    c = Coach()
    c.next_line(frame(rep_count=1), 0)
    assert c.next_line(frame(rep_count=0, completed=SetResult(2, 0, 90)), 1) == "Set done. Rest."
    assert c.next_line(frame(rep_count=1), 5) == "1"


def test_hold_says_the_time_every_ten_seconds():
    c = Coach()
    said = [c.next_line(frame(unit="sec", hold_seconds=h), h) for h in (0, 9.9, 10.1, 12, 20.0)]
    assert said == [None, None, "10 seconds", None, "20 seconds"]


def test_form_cues_are_spaced_out():
    c = Coach()
    at = lambda cue, t: c.next_line(frame(feedback=cue), t)
    assert at("Chest up", 0) == "Chest up"
    assert at("Go deeper", 3) is None          # any cue: 4 s apart
    assert at("Go deeper", 4) == "Go deeper"
    assert at("Go deeper", 9) is None          # same cue: 8 s apart
    assert at("Go deeper", 12) == "Go deeper"
    assert at("Good rep", 20) is None and at("Set saved. Rest", 25) is None


def test_a_cue_does_not_talk_over_the_rep_number():
    c = Coach()
    assert c.next_line(frame(rep_count=1, feedback="Slow down"), 0) == "1"
    assert c.next_line(frame(rep_count=1, feedback="Slow down"), 0.5) is None
    assert c.next_line(frame(rep_count=1, feedback="Slow down"), 1.0) == "Slow down"


def test_lost_tracking_is_mentioned_after_two_seconds_then_every_ten():
    c = Coach()
    at = lambda t: c.next_line(frame(tracking=False, feedback="Step back"), t)
    assert [at(t) for t in (0, 1.9, 2.0, 11, 12.0)] == [None, None, "Step back", None, "Step back"]
    c.next_line(frame(), 13)
    assert at(14) is None                      # tracking came back, so the 2 s wait starts over
