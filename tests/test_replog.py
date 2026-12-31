"""The rep debug log: off by default, numbers only, and replayable through the analyzer."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analysis as A  # noqa: E402
import replog  # noqa: E402
from tests.test_pose import FPS, squat, wave  # noqa: E402


def test_log_is_off_unless_asked_for(monkeypatch, tmp_path):
    monkeypatch.delenv("GYM_REP_LOG", raising=False)
    assert replog.open_log(tmp_path) is None
    assert not list(tmp_path.iterdir())


def test_logged_movement_replays_to_the_same_count(monkeypatch, tmp_path):
    monkeypatch.setenv("GYM_REP_LOG", "1")
    log = replog.open_log(tmp_path)
    an = A.Analyzer()
    for i, theta in enumerate(wave(85, 175, 3, 2.0)):
        pts = squat(theta)
        log.write(i / FPS, "Squat", pts, an.update(pts, "Squat", i / FPS), an.engine, (640, 480))
    log.write(99.0, "Squat", None, an.update(None, "Squat", 99.0), an.engine)
    log.close()

    summary = replog.summarise(log.path)
    assert summary["reps"] == 3
    assert summary["frame_sizes"] == ["640x480"]
    assert summary["frames_without_body"] == 1
    assert summary["signal_min"] < 100 and summary["signal_max"] > 160
    assert summary["typical_visibility"]["left ankle"] > 0.9


def test_log_records_how_long_the_pose_model_took(monkeypatch, tmp_path):
    monkeypatch.setenv("GYM_REP_LOG", "1")
    log = replog.open_log(tmp_path)
    an = A.Analyzer()
    for i, ms in enumerate((40.0, 60.0, 200.0)):
        log.write(i / FPS, "Squat", None, an.update(None, "Squat", i / FPS), an.engine, pose_ms=ms)
    log.close()
    assert replog.summarise(log.path)["pose_ms"] == 60.0
