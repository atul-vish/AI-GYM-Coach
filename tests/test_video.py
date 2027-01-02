"""The camera thread end to end: frames in, sets saved in the database. No camera or pose model needed."""
import sys
from pathlib import Path

import av
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import auth  # noqa: E402
import db  # noqa: E402
import sessions  # noqa: E402
from tests.test_pose import FPS, plank_pose, squat, wave  # noqa: E402
from ui import video  # noqa: E402


@pytest.fixture(autouse=True)
def setup(fresh_db, monkeypatch):
    clock = {"t": 1000.0}

    def tick():
        clock["t"] += 1.0 / FPS
        return clock["t"]

    monkeypatch.setattr(video.time, "perf_counter", tick)   # 30 frames per fake second
    yield


class FakeEstimator:
    def __init__(self, poses):
        self.poses = iter(poses)

    def detect(self, frame, t_ms=None):
        return next(self.poses)


def make(poses, exercise="Squat", target=3, running=True):
    user = auth.get_or_create_user("shin")
    sid = sessions.start_session(user)
    proc = video.GymVideoProcessor()
    proc.estimator = FakeEstimator(poses)
    proc.configure(user="shin", exercise=exercise, overlay=True, mirror=False, sid=sid, running=running, target=target)
    return proc, sid


def feed(proc, n):
    frame = av.VideoFrame.from_ndarray(np.zeros((480, 640, 3), np.uint8), format="bgr24")
    for _ in range(n):
        out = proc.recv(frame)
    proc._saver.submit(int).result()  # sets are saved in the background: wait for them
    return out


def test_sets_are_saved_when_the_target_is_reached():
    poses = [squat(t) for t in wave(85, 175, 7, 2.0)]
    proc, sid = make(poses)
    out = feed(proc, len(poses))
    rows = db.query("SELECT exercise, reps, avg_form FROM sets WHERE session_id = %s ORDER BY id", (sid,))
    assert [(r["exercise"], r["reps"]) for r in rows] == [("Squat", 3), ("Squat", 3)]
    assert all(r["avg_form"] >= 80 for r in rows)
    assert out.to_ndarray(format="bgr24").shape == (720, 960, 3)


def test_a_set_is_never_saved_into_another_users_session(caplog):
    poses = [squat(t) for t in wave(85, 175, 4, 2.0)]
    proc, sid = make(poses)
    proc.configure(auth.get_or_create_user("bob"), "Squat", True, False, sid=sid, running=True, target=3)
    feed(proc, len(poses))
    assert saved(sid) == [] and proc.error == "Could not save the set"
    assert caplog.messages == ["Could not save the set: PermissionError"]  # the kind only, no names or values


def test_hold_set_is_saved_in_seconds():
    poses = [plank_pose()] * (FPS * 12)
    proc, sid = make(poses, exercise="Plank", target=5)
    feed(proc, len(poses))
    rows = db.query("SELECT exercise, reps FROM sets WHERE session_id = %s", (sid,))
    assert [(r["exercise"], r["reps"]) for r in rows] == [("Plank", 5), ("Plank", 5)]


def test_nothing_is_saved_in_practice_mode():
    poses = [squat(t) for t in wave(85, 175, 4, 2.0)]
    proc, sid = make(poses, running=False)   # session paused
    feed(proc, len(poses))
    assert db.query("SELECT COUNT(*) AS n FROM sets")[0]["n"] == 0
    assert proc.snapshot()[0].rep_count == 4


def test_unfinished_set_is_saved_when_the_session_ends():
    poses = [squat(t) for t in wave(85, 175, 2, 2.0)]
    proc, sid = make(poses, target=5)
    feed(proc, len(poses))
    proc.flush(sid, "Squat")
    rows = db.query("SELECT reps FROM sets WHERE session_id = %s", (sid,))
    assert [r["reps"] for r in rows] == [2]
    proc.flush(sid, "Squat")                        # a second flush saves nothing more
    assert db.query("SELECT COUNT(*) AS n FROM sets")[0]["n"] == 1


def test_missing_pose_model_does_not_break_the_video():
    class Broken:
        def detect(self, frame, t_ms=None):
            raise FileNotFoundError("model")

    proc, sid = make([])
    proc.estimator = Broken()
    out = feed(proc, 5)
    assert proc.error == "Pose model missing" and out is not None


def test_overlay_draws_for_every_exercise_without_error():
    import sessions as S
    for name in S.EXERCISES:
        proc, sid = make([None] * 3, exercise=name)
        feed(proc, 3)


@pytest.mark.parametrize(
    "sizes, shown",
    [
        ([(1280, 720), (960, 540), (320, 180), (640, 360)], (960, 540)),  # browser adapting a landscape stream
        ([(720, 1280), (360, 640)], (540, 960)),                          # a phone held upright
    ],
)
def test_picture_keeps_one_size_when_the_browser_changes_resolution(sizes, shown):
    proc, _ = make([None] * len(sizes))
    out = []
    for w, h in sizes:
        frame = av.VideoFrame.from_ndarray(np.zeros((h, w, 3), np.uint8), format="bgr24")
        result = proc.recv(frame)
        out.append((result.width, result.height))
    assert out == [shown] * len(sizes)


def saved(sid):
    return [(r["exercise"], r["reps"]) for r in sessions.session_sets("shin", sid)]


@pytest.mark.parametrize("paused_first", [False, True])
def test_switching_exercise_saves_the_unfinished_set(paused_first):
    poses = [squat(t) for t in wave(85, 175, 4, 2.0)]
    proc, sid = make(poses, target=10)
    feed(proc, len(poses))
    if paused_first:
        proc.configure("shin", "Squat", True, False, sid=sid, running=False, target=10)
    proc.configure("shin", "Lunge", True, False, sid=sid, running=not paused_first, target=10)
    assert saved(sid) == [("Squat", 4)]


def test_stopping_the_camera_saves_the_unfinished_set_once():
    poses = [squat(t) for t in wave(85, 175, 2, 2.0)]
    proc, sid = make(poses, target=10)
    feed(proc, len(poses))
    proc.on_ended()
    assert saved(sid) == [("Squat", 2)]
    proc.flush(sid, "Squat")  # End pressed just after
    assert saved(sid) == [("Squat", 2)]


def test_stopping_the_camera_in_practice_saves_nothing():
    poses = [squat(t) for t in wave(85, 175, 2, 2.0)]
    proc, _ = make(poses)
    proc.configure("shin", "Squat", True, False, sid=None, running=False, target=10)
    feed(proc, len(poses))
    proc.on_ended()
    assert db.query("SELECT COUNT(*) AS n FROM sets")[0]["n"] == 0


def test_camera_thread_queues_what_the_coach_says():
    poses = [squat(t) for t in wave(85, 175, 2, 2.0)]
    proc, _ = make(poses, target=10)
    assert proc.spoken() == (0, "")
    feed(proc, len(poses))
    n, text = proc.spoken()
    assert n >= 2 and text
