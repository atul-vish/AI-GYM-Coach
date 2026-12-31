"""Pose tracking, rep counting and form scoring for the 15 home exercises.

Flow, once per camera frame (called from ui/video.py in the WebRTC worker thread):

    pts = PoseEstimator().detect(frame_bgr, t_ms)         # 33 body points, or None
    result = Analyzer().update(pts, exercise, now)         # counts reps / hold time, scores form

`Analyzer.update` returns a FrameResult for the overlay. When a set reaches its target it also
sets `result.completed`, and the video code saves it with sessions.log_set(...).

How counting works
- Cycle moves (squat, push-up, sit-up, burpees...): one joint angle or body ratio goes from a rest
  value to an effort value and back. The rep counts only if the effort value was reached.
- Alternating moves (high knees, mountain climbers, bicycle crunch): each leg or side counts once.
- Holds (plank, wall sit): a timer runs while the pose is correct.
- Form score (0-100) per rep = 100 - depth shortfall - posture problems - tempo (too fast).

Best camera position: whole body in view, 2 to 3 metres away. Side-on for squats, lunges, push-ups,
dips, sit-ups, glute bridges, planks and wall sits. Facing the camera for jumping jacks, high
knees, skater jumps and bicycle crunches. The numbers below are starting points: tune them with
real footage of yourself if a rep is missed or counted too easily.
"""
from __future__ import annotations

import math
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

# MediaPipe pose landmark numbers (right side = left side + 1).
NOSE, L_SH, R_SH, L_EL, R_EL, L_WR, R_WR = 0, 11, 12, 13, 14, 15, 16
L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN = 23, 24, 25, 26, 27, 28

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task"
)
MODEL_PATH = Path(__file__).parent / "models" / "pose_landmarker_lite.task"
MIN_VIS = 0.5          # a body point below this visibility is treated as not seen
SMOOTH_TAU = 0.048     # seconds; at 30 fps this keeps half of the previous value
FRAME_HINT = "Step back so your whole body is in view"
# Body parts from lowest to highest: when one or two cannot be seen, the lowest is named.
_PARTS = ((L_AN, "feet"), (L_KN, "knees"), (L_HIP, "hips"), (L_WR, "hands"), (L_EL, "elbows"), (L_SH, "shoulders"))


# ----------------------------------------------------------------------------------------
# Results
# ----------------------------------------------------------------------------------------
@dataclass
class SetResult:
    reps: int            # reps in the set (0 for holds)
    seconds: float       # hold time in seconds (0 for rep exercises)
    form: float          # average form 0-100


@dataclass
class FrameResult:
    keypoints: list = field(default_factory=list)   # 33 x ((x, y) pixels or None if not seen)
    feedback: str = ""                              # short coaching cue for the overlay
    form_score: float | None = None                 # latest rep or hold form, 0-100
    rep_count: int = 0                              # reps so far in the current set
    hold_seconds: float = 0.0                       # hold time so far in the current set
    unit: str = "reps"
    phase: str = ""
    tracking: bool = False                          # a full enough body was found
    completed: SetResult | None = None              # set on the one frame a set reaches its target


# ----------------------------------------------------------------------------------------
# Pose model
# ----------------------------------------------------------------------------------------
def _legacy_available() -> bool:
    try:
        import mediapipe as mp

        return hasattr(mp, "solutions")
    except Exception:
        return False


def model_ready() -> bool:
    """True when pose tracking can start now (old MediaPipe with built-in model, or the model file is present)."""
    return _legacy_available() or (MODEL_PATH.exists() and MODEL_PATH.stat().st_size > 1_000_000)


def download_model() -> None:
    """Download the official MediaPipe pose model (about 6 MB) next to the app. Raises OSError on failure."""
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = MODEL_PATH.with_suffix(".part")
    with urllib.request.urlopen(MODEL_URL, timeout=60) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 16):
            f.write(chunk)
    if tmp.stat().st_size < 1_000_000:
        tmp.unlink(missing_ok=True)
        raise OSError("Downloaded file is too small to be the pose model.")
    tmp.replace(MODEL_PATH)


class PoseEstimator:
    """Finds 33 body points in a BGR frame. Created once per camera stream (it holds the model)."""

    def __init__(self) -> None:
        self._legacy = None
        self._tasks = None
        self._last_ms = 0

    def _load(self) -> None:
        import mediapipe as mp

        if hasattr(mp, "solutions"):  # older MediaPipe ships the model inside the package
            self._legacy = mp.solutions.pose.Pose(model_complexity=1, smooth_landmarks=True)
            return
        from mediapipe.tasks import python as mpt
        from mediapipe.tasks.python import vision

        opts = vision.PoseLandmarkerOptions(
            base_options=mpt.BaseOptions(model_asset_path=str(MODEL_PATH)),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=1,
        )
        self._tasks = vision.PoseLandmarker.create_from_options(opts)

    def detect(self, frame_bgr: np.ndarray, t_ms: float | None = None) -> np.ndarray | None:
        """Returns a (33, 3) array of x pixels, y pixels, visibility; or None if nobody is found."""
        import mediapipe as mp

        if self._legacy is None and self._tasks is None:
            self._load()
        h, w = frame_bgr.shape[:2]
        rgb = np.ascontiguousarray(frame_bgr[:, :, ::-1])
        if self._legacy is not None:
            res = self._legacy.process(rgb)
            lms = res.pose_landmarks.landmark if res.pose_landmarks else None
        else:
            ts = int(t_ms if t_ms is not None else time.monotonic() * 1000)
            self._last_ms = max(ts, self._last_ms + 1)  # the model needs strictly rising timestamps
            res = self._tasks.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), self._last_ms)
            lms = res.pose_landmarks[0] if res.pose_landmarks else None
        if not lms:
            return None
        return np.array([[l.x * w, l.y * h, getattr(l, "visibility", 1.0) or 0.0] for l in lms], dtype=float)


# ----------------------------------------------------------------------------------------
# Geometry helpers (all in pixel units, so angles stay correct on a 16:9 frame)
# ----------------------------------------------------------------------------------------
def _xy(p, i):
    return p[i, :2]


def angle(a, b, c) -> float:
    """Angle at b in degrees between the lines b-a and b-c."""
    v1, v2 = np.asarray(a) - np.asarray(b), np.asarray(c) - np.asarray(b)
    n = np.linalg.norm(v1) * np.linalg.norm(v2)
    if n < 1e-6:
        return 180.0
    return math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(v1, v2) / n)))))


def dist(a, b) -> float:
    return float(np.linalg.norm(np.asarray(a) - np.asarray(b)))


def _mid(p, i, j):
    return (p[i, :2] + p[j, :2]) / 2


def _vis(p, *idx) -> float:
    return float(min(p[i, 2] for i in idx))


def _side(p, *left):
    """The left or right version of these points, whichever the camera sees better."""
    right = tuple(i + 1 for i in left)
    return left if _vis(p, *left) >= _vis(p, *right) else right


def _side_vis(p, *left) -> float:
    return max(_vis(p, *left), _vis(p, *(i + 1 for i in left)))


def _torso(p) -> float:
    return dist(_mid(p, L_SH, R_SH), _mid(p, L_HIP, R_HIP))


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def _lean(p) -> float:
    """How far the shoulders-over-hips line tilts from vertical, in degrees."""
    d = _mid(p, L_SH, R_SH) - _mid(p, L_HIP, R_HIP)
    return math.degrees(math.atan2(abs(d[0]), abs(d[1]) + 1e-6))


def _horizontality(p) -> float:
    """0 = body upright, 1 = body flat (shoulder to ankle line)."""
    sh, an = _side(p, L_SH, L_AN)
    d = _xy(p, an) - _xy(p, sh)
    return 1.0 - abs(d[1]) / (np.linalg.norm(d) + 1e-6)


def _body_line(p) -> float:
    sh, hip, an = _side(p, L_SH, L_HIP, L_AN)
    return angle(_xy(p, sh), _xy(p, hip), _xy(p, an))


def _hip_offset(p) -> float:
    """Hip height above (+) or below (-) the shoulder to ankle line, as a fraction of its length."""
    sh, hip, an = _side(p, L_SH, L_HIP, L_AN)
    s, h, a = _xy(p, sh), _xy(p, hip), _xy(p, an)
    if abs(a[0] - s[0]) < 1e-3:
        return 0.0
    line_y = s[1] + (a[1] - s[1]) * (h[0] - s[0]) / (a[0] - s[0])
    return float((line_y - h[1]) / (np.linalg.norm(a - s) + 1e-6))


def missing_cue(p, left_idx: tuple[int, ...], both: bool) -> str:
    """"" when every needed joint is seen, else what to tell the user. left_idx are left-side joint numbers;
    both=True needs left and right, both=False is happy with whichever side the camera sees better."""
    seen = tuple(i + s for i in left_idx for s in (0, 1)) if both else _side(p, *left_idx)
    hidden = {i - (i + 1) % 2 for i in seen if p[i, 2] < MIN_VIS}  # right-side numbers are even
    names = [name for i, name in _PARTS if i in hidden]
    if not names:
        return ""
    if len(names) > 2:
        return FRAME_HINT
    fix = "Step back or tilt the camera down" if names[0] in ("feet", "knees") else "Step back a little"
    return f"I can't see your {names[0]}. {fix}"


# ----------------------------------------------------------------------------------------
# Engines: each turns one pose per frame into reps / hold time / cues
# ----------------------------------------------------------------------------------------
@dataclass
class Out:
    reps: list = field(default_factory=list)   # form score of each rep finished this frame
    hold_dt: float = 0.0                       # seconds of correct hold this frame
    cue: str = ""
    tracking: bool = True
    phase: str = ""
    live_form: float | None = None


def _form(x: float) -> float:
    return round(_clip(x, 0.0, 100.0), 1)


class CycleEngine:
    """Rest -> effort -> rest, from one number that rises or falls (an angle, openness, ...)."""

    def __init__(self, signal, need, rest, rest_thr, effort_thr, ideal, posture=None, valid=None, valid_cue="",
                 strength=True, depth_cue="Go deeper", max_depth_pen=25.0, min_dur=0.45, rest_valid=None, anchored=False):
        # rest_valid: checked only in the rest position. anchored: the hands must stay put during a rep.
        self.rest_valid, self.ready, self.anchored, self.trail = rest_valid, False, anchored, []
        self.signal, self.need, self.rest = signal, need, rest
        self.rest_thr, self.effort_thr, self.ideal = rest_thr, effort_thr, ideal
        self.posture, self.valid, self.valid_cue = posture, valid, valid_cue
        self.strength, self.depth_cue, self.max_depth_pen, self.min_dur = strength, depth_cue, max_depth_pen, min_dur
        self.state, self.v, self.t0, self.extreme, self.samples = "rest", None, 0.0, 0.0, []
        self.last_cue, self.last_cue_until = "", 0.0

    def _at_rest(self, v):
        return v > self.rest_thr if self.rest == "high" else v < self.rest_thr

    def _in_effort(self, v):
        return v < self.effort_thr if self.rest == "high" else v > self.effort_thr

    def update(self, p, now, dt) -> Out:
        out = Out()
        if hint := missing_cue(p, *self.need):
            out.tracking, out.cue = False, hint
            return out
        if self.valid and not self.valid(p):
            out.cue, out.phase = self.valid_cue, "get ready"
            self.state = "rest"
            return out
        raw = self.signal(p)
        # Light smoothing against jitter, by elapsed time so that a slow camera does not flatten fast reps.
        self.v = raw if self.v is None else self.v + (1 - math.exp(-max(dt, 1e-3) / SMOOTH_TAU)) * (raw - self.v)
        v = self.v
        if self.rest_valid and self.state == "rest":
            if self._at_rest(v):
                self.ready = self.rest_valid(p)
            if not self.ready:
                out.cue, out.phase = self.valid_cue, "get ready"
                return out
        if self.state == "rest" and not self._at_rest(v):
            self.trail = []
            self.state, self.t0, self.extreme, self.samples = "out", now, v, []
        if self.state == "out":
            self.trail.append(p)
            self.extreme = min(self.extreme, v) if self.rest == "high" else max(self.extreme, v)
            if self.posture:
                self.samples.append(self.posture(p))
            out.phase = "down" if self._in_effort(v) else "moving"
            live = self._live_cue()
            if live:
                out.cue = live
            if self._at_rest(v):
                self._finish(now, out)
        else:
            out.phase = "ready"
        if not out.cue and now < self.last_cue_until:
            out.cue = self.last_cue
        return out

    def _live_cue(self) -> str:
        if not self.samples:
            return ""
        worst = max(self.samples[-1], default=(0, ""), key=lambda t: t[0])
        return worst[1] if worst[0] >= 8 else ""

    def _finish(self, now, out: Out) -> None:
        reached = self._in_effort(self.extreme) or self.extreme == self.effort_thr
        dur = now - self.t0
        self.state = "rest"
        if reached and self.anchored and not _hands_planted(self.trail):
            self.last_cue, self.last_cue_until = self.valid_cue, now + 1.5
            return
        if not reached:  # moved but never got to the effort position
            self.last_cue, self.last_cue_until = self.depth_cue, now + 1.5
            return
        if dur < min(self.min_dur, 0.3) and not self.strength:
            return  # a twitch, not a rep
        span = abs(self.effort_thr - self.ideal) or 1.0
        short = _clip(abs(self.extreme - self.ideal) / span, 0.0, 1.0)
        worse_side = (self.extreme > self.ideal) if self.rest == "high" else (self.extreme < self.ideal)
        depth_pen = short * self.max_depth_pen if worse_side else 0.0
        cue, post_pen = "", 0.0
        if self.samples:
            by_cue: dict[str, list[float]] = {}
            total = []
            for frame in self.samples:
                total.append(sum(pen for pen, _ in frame))
                for pen, c in frame:
                    by_cue.setdefault(c, []).append(pen)
            post_pen = min(40.0, float(np.mean(total)))
            if post_pen >= 6:
                cue = max(by_cue, key=lambda c: np.mean(by_cue[c]))
        if not cue and depth_pen >= 10:
            cue = self.depth_cue
        tempo_pen = 10.0 if (self.strength and dur < 0.6) else 0.0
        if tempo_pen and not cue:
            cue = "Slow down"
        form = _form(100 - depth_pen - post_pen - tempo_pen)
        out.reps.append(form)
        out.live_form = form
        self.last_cue, self.last_cue_until = (cue or "Good rep"), now + 1.5


class AltEngine:
    """Each side or leg counts once when its score passes `up`, and re-arms after it drops below `reset`."""

    def __init__(self, scores, need, up, reset, ideal, cue_low, posture=None, valid=None, valid_cue="", min_gap=0.15):
        self.scores, self.need, self.up, self.reset, self.ideal = scores, need, up, reset, ideal
        self.cue_low, self.posture, self.valid, self.valid_cue, self.min_gap = cue_low, posture, valid, valid_cue, min_gap
        self.armed = {k: True for k in scores}
        self.peak = {k: -1e9 for k in scores}
        self.last_rep = -1e9
        self.last_cue, self.last_cue_until = "", 0.0

    def update(self, p, now, dt) -> Out:
        out = Out()
        if hint := missing_cue(p, *self.need):
            out.tracking, out.cue = False, hint
            return out
        if self.valid and not self.valid(p):
            out.cue, out.phase = self.valid_cue, "get ready"
            return out
        out.phase = "go"
        for key, fn in self.scores.items():
            s = fn(p)
            if self.armed[key]:
                self.peak[key] = max(self.peak[key], s)
                if s > self.up and now - self.last_rep >= self.min_gap:
                    self.armed[key], self.last_rep = False, now
                    pen = _clip((self.ideal - self.peak[key]) / ((self.ideal - self.up) or 1.0), 0.0, 1.0) * 25.0
                    post = self.posture(p) if self.posture else []
                    post_pen = min(40.0, sum(x for x, _ in post))
                    cue = max(post, key=lambda t: t[0])[1] if post and post_pen >= 6 else (self.cue_low if pen >= 10 else "")
                    out.reps.append(_form(100 - pen - post_pen))
                    out.live_form = out.reps[-1]
                    self.last_cue, self.last_cue_until = (cue or "Good rep"), now + 1.2
            elif s < self.reset:
                self.armed[key], self.peak[key] = True, -1e9
        if now < self.last_cue_until:
            out.cue = self.last_cue
        return out


class HoldEngine:
    """Runs a timer while `evaluate(p)` says the pose is correct. evaluate returns (ok, form 0-100, cue)."""

    def __init__(self, evaluate, need):
        self.evaluate, self.need = evaluate, need

    def update(self, p, now, dt) -> Out:
        out = Out()
        if hint := missing_cue(p, *self.need):
            out.tracking, out.cue = False, hint
            return out
        ok, form, cue = self.evaluate(p)
        out.cue, out.live_form = cue, _form(form)
        out.phase = "holding" if ok else "get ready"
        out.hold_dt = dt if ok else 0.0
        return out


class SwayEngine:
    """Skater jumps: each hop to a new side counts once."""

    def __init__(self, thr=0.3, ideal=0.6):
        self.thr, self.ideal = thr, ideal
        self.base, self.side, self.peak = None, 0, 0.0
        self.last_cue, self.last_cue_until = "", 0.0

    def update(self, p, now, dt) -> Out:
        out = Out()
        if hint := missing_cue(p, (L_SH, L_HIP), True):
            out.tracking, out.cue = False, hint
            return out
        sw = dist(_xy(p, L_SH), _xy(p, R_SH)) or 1.0
        x = float(_mid(p, L_HIP, R_HIP)[0])
        self.base = x if self.base is None else self.base + _clip(dt * 0.5, 0.0, 1.0) * (x - self.base)
        dev = (x - self.base) / sw
        out.phase = "go"
        if abs(dev) > self.thr:
            new = 1 if dev > 0 else -1
            self.peak = max(self.peak, abs(dev)) if new == self.side else abs(dev)
            if new != self.side:
                self.side = new
                pen = _clip((self.ideal - abs(dev)) / (self.ideal - self.thr), 0.0, 1.0) * 25.0
                out.reps.append(_form(100 - pen))
                out.live_form = out.reps[-1]
                self.last_cue, self.last_cue_until = ("Jump wider" if pen >= 10 else "Good rep"), now + 1.2
        if now < self.last_cue_until:
            out.cue = self.last_cue
        return out


# ----------------------------------------------------------------------------------------
# The 15 exercises
# ----------------------------------------------------------------------------------------
def _knee_angle(p):
    h, k, a = _side(p, L_HIP, L_KN, L_AN)
    return angle(_xy(p, h), _xy(p, k), _xy(p, a))


def _elbow_angle(p):
    s, e, w = _side(p, L_SH, L_EL, L_WR)
    return angle(_xy(p, s), _xy(p, e), _xy(p, w))


def _hip_angle(p):
    s, h, k = _side(p, L_SH, L_HIP, L_KN)
    return angle(_xy(p, s), _xy(p, h), _xy(p, k))


# Joints each exercise must see: (left-side numbers, whether both sides are needed).
NEED_LEG = ((L_HIP, L_KN, L_AN), False)
NEED_ARM = ((L_SH, L_EL, L_WR), False)
NEED_HIP = ((L_SH, L_HIP, L_KN), False)
NEED_PLANK = ((L_SH, L_HIP, L_AN), False)
NEED_BOTH_LEGS = ((L_HIP, L_KN, L_AN), True)
NEED_HIPS_KNEES = ((L_SH, L_HIP, L_KN), True)
NEED_JACKS = ((L_SH, L_WR, L_AN), True)
NEED_CRUNCH = ((L_SH, L_HIP, L_EL, L_KN), True)
NEED_BODY = ((L_SH, L_AN), True)


def _squat_posture(p):
    pens = []
    lean = _lean(p)
    if lean > 50:
        pens.append((min(30.0, lean - 50.0), "Chest up"))
    sw = dist(_xy(p, L_SH), _xy(p, R_SH))
    ankle_dx = abs(p[L_AN, 0] - p[R_AN, 0])
    if sw > 0 and ankle_dx > 0.8 * sw and _vis(p, L_KN, R_KN, L_AN, R_AN) > MIN_VIS:  # seen from the front
        if abs(p[L_KN, 0] - p[R_KN, 0]) / ankle_dx < 0.75:
            pens.append((15.0, "Push your knees out"))
    return pens


def _lunge_signal(p):
    return min(angle(_xy(p, L_HIP), _xy(p, L_KN), _xy(p, L_AN)), angle(_xy(p, R_HIP), _xy(p, R_KN), _xy(p, R_AN)))


def _lunge_posture(p):
    lean = _lean(p)
    return [(min(30.0, (lean - 30.0) * 1.0), "Stay upright")] if lean > 30 else []


def _pushup_valid(p):
    return _horizontality(p) > 0.5


def _pushup_posture(p):
    line = _body_line(p)
    return [(min(30.0, (165.0 - line) * 1.2), "Keep your body straight")] if line < 165 else []


def _pike_posture(p):
    sh, hip = _mid(p, L_SH, R_SH), _mid(p, L_HIP, R_HIP)
    up = (sh[1] - hip[1]) / (_torso(p) + 1e-6)  # hips above shoulders = positive
    return [(20.0, "Lift your hips high")] if up < 0.1 else []


def _jack_open(p):
    sw = dist(_xy(p, L_SH), _xy(p, R_SH)) or 1.0
    t = _torso(p) or 1.0
    spread = abs(p[L_AN, 0] - p[R_AN, 0]) / sw
    arms = (_mid(p, L_SH, R_SH)[1] - (p[L_WR, 1] + p[R_WR, 1]) / 2) / t
    return 0.5 * _clip((spread - 1.1) / 0.9, 0, 1) + 0.5 * _clip((arms + 0.3) / 1.2, 0, 1)


def _knee_lift(knee, hip):
    return lambda p: float((p[hip, 1] - p[knee, 1]) / (_torso(p) + 1e-6))


def _tall(p):
    lean = _lean(p)
    return [(min(20.0, lean - 25.0), "Stay tall")] if lean > 25 else []


def _climber_score(knee):
    return lambda p: -dist(_xy(p, knee), _mid(p, L_SH, R_SH)) / (_torso(p) + 1e-6)


def _climber_valid(p):
    return _horizontality(p) > 0.35


def _climber_posture(p):
    off = abs(_hip_offset(p))
    return [(15.0, "Keep your hips level")] if off > 0.12 else []


def _crunch_score(elbow, knee):
    return lambda p: -dist(_xy(p, elbow), _xy(p, knee)) / (_torso(p) + 1e-6)


def _verticality(p):
    sh, an = _mid(p, L_SH, R_SH), _mid(p, L_AN, R_AN)
    d = an - sh
    return float(abs(d[1]) / (np.linalg.norm(d) + 1e-6))


def _plank_eval(p):
    if _horizontality(p) < 0.5:
        return False, 0.0, "Get into plank position"
    sh, el, wr = _side(p, L_SH, L_EL, L_WR)
    if _side_vis(p, L_SH, L_EL) >= MIN_VIS and max(p[el, 1], p[wr, 1]) - p[sh, 1] < 0.3 * _torso(p):
        return False, 0.0, "Push up onto your forearms"
    off, line = _hip_offset(p), _body_line(p)
    form = 100.0 - _clip(abs(off) * 300.0, 0, 40) - _clip((170.0 - line) * 1.0, 0, 20)
    if abs(off) > 0.2:
        return False, form, "Get into plank position"
    if off > 0.06:
        return True, form, "Lower your hips"
    if off < -0.06:
        return True, form, "Lift your hips"
    return True, form, ""


def _wall_sit_eval(p):
    ang = _knee_angle(p)
    form = 100.0 - abs(ang - 90.0) * 1.5
    if ang > 115:
        return False, form, "Slide lower, thighs level"
    if ang < 70:
        return False, form, "Come up a little"
    return True, form, ""


def _hands_planted(frames) -> bool:
    """True when the hands stayed put while the shoulders moved, as they do on a chair or the floor."""
    sh, wr = _side(frames[0], L_SH, L_WR)

    def travel(i):
        a = np.array([p[i, :2] for p in frames])
        return float(np.linalg.norm(a.max(0) - a.min(0)))

    return travel(wr) < 0.5 * travel(sh)


def _lying(p) -> bool:
    return _lean(p) >= 50


def _make_engine(name: str):
    if name == "Squat":
        return CycleEngine(_knee_angle, NEED_LEG, "high", 155, 115, 90, posture=_squat_posture)
    if name == "Lunge":
        return CycleEngine(_lunge_signal, NEED_BOTH_LEGS, "high", 155, 115, 90, posture=_lunge_posture)
    if name == "Glute bridge":
        return CycleEngine(_hip_angle, NEED_HIP, "low", 140, 160, 175, depth_cue="Lift your hips higher", rest_valid=_lying, valid_cue="Lie on your back")
    if name == "Push-up":
        return CycleEngine(_elbow_angle, NEED_ARM, "high", 155, 100, 80, posture=_pushup_posture, valid=_pushup_valid,
                           valid_cue="Get into push-up position")
    if name == "Chair dips":
        return CycleEngine(_elbow_angle, NEED_ARM, "high", 150, 100, 85, anchored=True, valid_cue="Keep your hands on the chair")
    if name == "Pike push-up":
        return CycleEngine(_elbow_angle, NEED_ARM, "high", 155, 105, 85, posture=_pike_posture, anchored=True,
                           valid_cue="Keep your hands on the floor")
    if name == "Sit-up":
        return CycleEngine(_hip_angle, NEED_HIP, "high", 120, 90, 65, depth_cue="Curl up higher", rest_valid=_lying, valid_cue="Lie on your back")
    if name == "Jumping jacks":
        return CycleEngine(_jack_open, NEED_JACKS, "low", 0.25, 0.65, 0.95, strength=False, depth_cue="Arms and legs wider",
                           max_depth_pen=20.0)
    if name == "Burpees":
        return CycleEngine(_verticality, NEED_BODY, "high", 0.75, 0.45, 0.2, strength=False, depth_cue="Chest to the floor",
                           min_dur=0.5)
    if name == "High knees":
        return AltEngine({"L": _knee_lift(L_KN, L_HIP), "R": _knee_lift(R_KN, R_HIP)}, NEED_HIPS_KNEES, up=-0.1, reset=-0.5,
                         ideal=0.1, cue_low="Knees higher", posture=_tall)
    if name == "Mountain climbers":
        return AltEngine({"L": _climber_score(L_KN), "R": _climber_score(R_KN)}, NEED_PLANK, up=-1.35, reset=-1.65,
                         ideal=-1.0, cue_low="Drive your knees closer", posture=_climber_posture, valid=_climber_valid,
                         valid_cue="Get into plank position")
    if name == "Bicycle crunch":
        return AltEngine({"A": _crunch_score(L_EL, R_KN), "B": _crunch_score(R_EL, L_KN)}, NEED_CRUNCH, up=-0.6, reset=-0.95,
                         ideal=-0.35, cue_low="Elbow to the opposite knee")
    if name == "Skater jumps":
        return SwayEngine()
    if name == "Plank":
        return HoldEngine(_plank_eval, NEED_PLANK)
    if name == "Wall sit":
        return HoldEngine(_wall_sit_eval, NEED_LEG)
    raise KeyError(name)


# ----------------------------------------------------------------------------------------
# Analyzer: one per camera stream
# ----------------------------------------------------------------------------------------
def _is_hold(name: str) -> bool:
    return name in ("Plank", "Wall sit")


class Analyzer:
    """Counts the current set and says when it is complete. Call update() once per frame."""

    def __init__(self) -> None:
        self.exercise: str | None = None
        self.engine = None
        self.target, self.logging = 0, False
        self.last_t: float | None = None
        self._reset_set()
        self.banner_until = 0.0
        self.last_form: float | None = None   # form of the latest rep (or hold), kept between reps
        self.held: tuple | None = None        # the real set, put aside while paused or in practice

    def configure(self, target: int, logging: bool) -> None:
        """target = reps (or seconds for holds) per set; logging = a session is running, so sets can complete."""
        logging = bool(logging)
        if logging != self.logging:  # keep practice reps and the real set apart
            if logging:
                if self.held:
                    self._load_set(self.held)
                else:
                    self._reset_set()
                self.held = None
            else:
                self.held = self._current_set()
                self._reset_set()
        self.target, self.logging = int(target), logging

    def _reset_set(self) -> None:
        self.reps, self.hold, self.forms, self.hold_form_sum = 0, 0.0, [], 0.0

    def _current_set(self) -> tuple:
        return self.reps, self.hold, self.forms, self.hold_form_sum

    def _load_set(self, counts: tuple) -> None:
        self.reps, self.hold, self.forms, self.hold_form_sum = counts

    def discard_held(self) -> None:
        """Forget the set put aside (it belongs to a session that is over)."""
        self.held = None

    def set_count(self) -> int:
        """Reps (or seconds for holds) in the real set in progress, also while paused."""
        reps, hold = (self.reps, self.hold) if self.logging else (self.held or (0, 0.0))[:2]
        return int(hold) if _is_hold(self.exercise or "") else reps

    def partial(self) -> SetResult | None:
        """The unfinished set so far (for when the session ends early); clears the counters."""
        if not self.logging:  # paused: the counters hold practice reps, the real set is in `held`
            if self.held is None:
                return None
            practice = self._current_set()
            self._load_set(self.held)
            self.held = None
            res = self._take_partial()
            self._load_set(practice)
            return res
        return self._take_partial()

    def _take_partial(self) -> SetResult | None:
        hold = _is_hold(self.exercise or "")
        if (hold and self.hold >= 5.0) or (not hold and self.reps >= 1):
            res = self._build_result(hold)
            self._reset_set()
            return res
        return None

    def _build_result(self, hold: bool) -> SetResult:
        if hold:
            form = self.hold_form_sum / self.hold if self.hold else 85.0
            return SetResult(reps=0, seconds=round(self.hold, 1), form=_form(form))
        return SetResult(reps=self.reps, seconds=0.0, form=_form(float(np.mean(self.forms)) if self.forms else 85.0))

    def update(self, pts: np.ndarray | None, exercise: str, now: float) -> FrameResult:
        if exercise != self.exercise:
            self.exercise, self.engine = exercise, _make_engine(exercise)
            self._reset_set()
            self.held = None
            self.last_form = None
            self.last_t = None
        dt = 0.0 if self.last_t is None else _clip(now - self.last_t, 0.0, 0.5)
        self.last_t = now
        hold = _is_hold(exercise)
        res = FrameResult(unit="sec" if hold else "reps")

        if pts is None:
            res.feedback = "No one in view. Step into the frame."
        else:
            res.keypoints = [(int(x), int(y)) if v >= MIN_VIS else None for x, y, v in pts]
            out = self.engine.update(pts, now, dt)
            if out.live_form is not None:
                self.last_form = out.live_form
            res.tracking, res.phase, res.feedback, res.form_score = out.tracking, out.phase, out.cue, self.last_form
            if out.tracking:
                self.reps += len(out.reps)
                self.forms += out.reps
                self.hold += out.hold_dt
                if out.hold_dt and out.live_form is not None:
                    self.hold_form_sum += out.live_form * out.hold_dt
        res.rep_count, res.hold_seconds = self.reps, round(self.hold, 1)

        if self.logging and self.target > 0:
            done = (self.hold >= self.target) if hold else (self.reps >= self.target)
            if done:
                res.completed = self._build_result(hold)
                if hold:
                    res.completed.seconds = float(self.target)
                else:
                    res.completed.reps = self.target
                self._reset_set()
                self.banner_until = now + 3.0
                res.rep_count, res.hold_seconds = 0, 0.0
        if now < self.banner_until:
            res.feedback = "Set saved. Rest"
        return res
