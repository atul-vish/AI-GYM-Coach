"""Opt-in rep debug log: body point numbers and counter state for each frame, never video.

Set GYM_REP_LOG=1 before starting the app. Each camera run writes data/debug/reps-<time>.jsonl,
which `python scripts/replay_log.py <file>` replays through the analyzer.
"""
import json
import os
import time
from pathlib import Path

import numpy as np

import analysis

FOLDER = Path(__file__).parent / "data" / "debug"
JOINTS = {
    "shoulder": analysis.L_SH, "elbow": analysis.L_EL, "wrist": analysis.L_WR,
    "hip": analysis.L_HIP, "knee": analysis.L_KN, "ankle": analysis.L_AN,
}


class RepLog:
    def __init__(self, folder: Path) -> None:
        self.path = folder / f"reps-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000000}.jsonl"
        self._file = None

    def write(self, t: float, exercise: str, pts, result, engine, size: tuple[int, int] | None = None,
              pose_ms: float | None = None) -> None:
        if self._file is None:  # opened on the first frame, so an unused stream leaves no file
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._file = open(self.path, "a", encoding="utf-8", buffering=1)
        row = {
            "t": round(t, 3),
            "exercise": exercise,
            "size": size and f"{size[0]}x{size[1]}",
            "pose_ms": None if pose_ms is None else round(pose_ms, 1),  # time the pose model took on this frame
            "pts": None if pts is None else np.round(pts, 3).tolist(),
            "reps": result.rep_count,
            "phase": result.phase,
            "cue": result.feedback,
            "signal": getattr(engine, "v", None),
            "state": getattr(engine, "state", None),
        }
        self._file.write(json.dumps(row) + "\n")

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None


def open_log(folder: Path | None = None) -> RepLog | None:
    if os.environ.get("GYM_REP_LOG", "") in ("", "0"):
        return None
    return RepLog(Path(folder or FOLDER))


def summarise(path: Path) -> dict:
    """Replay a log in practice mode and report what the counter saw."""
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    analyzer = analysis.Analyzer()
    reps, previous, missing, signals, cues, seen = 0, 0, 0, [], {}, []
    for row in rows:
        pts = None if row["pts"] is None else np.array(row["pts"], dtype=float)
        result = analyzer.update(pts, row["exercise"], row["t"])
        reps += max(result.rep_count - previous, 0)
        previous = result.rep_count
        cues[result.feedback] = cues.get(result.feedback, 0) + 1
        if pts is None:
            missing += 1
            continue
        seen.append(pts[:, 2])
        value = getattr(analyzer.engine, "v", None)
        if value is not None and result.tracking:
            signals.append(value)
    span = rows[-1]["t"] - rows[0]["t"] if len(rows) > 1 else 0.0
    typical = np.median(seen, axis=0) if seen else None
    took = [r["pose_ms"] for r in rows if r.get("pose_ms") is not None]
    return {
        "exercises": sorted({r["exercise"] for r in rows}),
        "frames": len(rows),
        "frame_sizes": list(dict.fromkeys(r["size"] for r in rows if r.get("size"))),  # in order seen
        "fps": round((len(rows) - 1) / span, 1) if span else 0.0,
        "frames_without_body": missing,
        "pose_ms": round(float(np.median(took)), 1) if took else None,
        "reps": reps,
        "signal_min": min(signals, default=None),
        "signal_max": max(signals, default=None),
        "typical_visibility": {
            f"{side} {name}": round(float(typical[index + offset]), 2)
            for side, offset in (("left", 0), ("right", 1))
            for name, index in JOINTS.items()
        } if typical is not None else {},
        "cues": {k: v for k, v in sorted(cues.items(), key=lambda c: -c[1]) if k},
    }
