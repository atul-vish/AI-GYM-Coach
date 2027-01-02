"""Live camera card using streamlit-webrtc, with pose tracking, rep counting and automatic set saving.

    from ui.video import render_video
    render_video()          # call on the Live workout page

The browser opens the camera and streams frames to a Python worker thread
(`GymVideoProcessor.recv`). Each frame goes through analysis.py (pose points, rep count, form score),
the overlay is drawn on it, and the video streams back to the page. When a set reaches its target
and a session is running, the set is saved with sessions.log_set(...).
"""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import av
import cv2
import streamlit as st
from streamlit_webrtc import WebRtcMode, VideoProcessorBase, webrtc_streamer
from streamlit_webrtc.credentials import get_available_ice_servers

import analysis
import replog
import sessions
from analysis import Analyzer, FrameResult, PoseEstimator
from auth import current_user
from coach import Coach

_logger = logging.getLogger(__name__)

# Prefer a front camera at 720p, but accept anything the device can give.
MEDIA_CONSTRAINTS = {
    "video": {
        "facingMode": "user",
        "width": {"ideal": 1280},
        "height": {"ideal": 720},
        "frameRate": {"ideal": 30, "max": 30},
    },
    "audio": False,
}

# The browser changes resolution mid-stream to suit the network and CPU. Every frame is resized to this
# long side, so the labels (drawn in pixels) and the body coordinates keep the same scale.
FRAME_LONG_SIDE = 960

ACCENT = (255, 91, 45)    # cobalt #2D5BFF in BGR
INK = (26, 23, 23)        # graphite #17171A in BGR
GOOD, OK, LOW = (61, 128, 21), (6, 119, 217), (38, 38, 220)   # form chip colours in BGR
WHITE = (255, 255, 255)
SKELETON_LINKS = [        # MediaPipe pose indices
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24), (23, 24),
    (23, 25), (25, 27), (24, 26), (26, 28),
]


class GymVideoProcessor(VideoProcessorBase):
    """Runs in a worker thread. The page writes settings with configure(); recv() reads them per frame."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.exercise = ""
        self.overlay = True
        self.mirror = True
        self.user = ""
        self.sid: int | None = None
        self.logging = False
        self.target = 12
        self.estimator = PoseEstimator()
        self.analyzer = Analyzer()
        self.coach = Coach()
        self._line = (0, "")   # (how many lines so far, the latest one)
        self.latest = FrameResult()
        self.fps = 0.0
        self.error = ""
        self.saved_sets = 0
        self._saver = ThreadPoolExecutor(1)  # the database is remote: a slow save must not freeze the video
        self.replog = replog.open_log()  # None unless GYM_REP_LOG is set
        self._last = time.perf_counter()

    def configure(self, user: str, exercise: str, overlay: bool, mirror: bool, sid: int | None, running: bool, target: int) -> None:
        unfinished = None
        with self._lock:
            if sid != self.sid:
                self.analyzer.discard_held()
            elif sid is not None and exercise != self.exercise:  # switching mid-set must not drop the reps done so far
                unfinished = self.exercise, self.analyzer.partial()
            self.user = user
            self.exercise, self.overlay, self.mirror, self.sid, self.target = exercise, overlay, mirror, sid, int(target)
            self.logging = sid is not None and running
            self.analyzer.configure(self.target, self.logging)
        if unfinished and unfinished[1]:
            self._saver.submit(self._save, user, sid, *unfinished).result()

    def snapshot(self) -> tuple[FrameResult, float]:
        with self._lock:
            return self.latest, self.fps

    def spoken(self) -> tuple[int, str]:
        """The latest line for the voice coach. The number goes up each time there is a new one."""
        with self._lock:
            return self._line

    def set_count(self) -> int:
        with self._lock:
            return self.analyzer.set_count()

    def _fail(self, text: str, e: Exception) -> None:
        """Plain text on the video. Only the kind of error is logged, because its message can hold user data."""
        if self.error != text:  # once, not on every frame
            _logger.warning("%s: %s", text, type(e).__name__)
        self.error = text

    def _save(self, user: str, sid: int, exercise: str, done: analysis.SetResult) -> None:
        amount = done.reps if sessions.unit(exercise) == "reps" else max(1, round(done.seconds))
        try:
            sessions.log_set(user, sid, exercise, amount, done.form)
            self.saved_sets += 1
        except Exception as e:  # e.g. the session was just ended; never break the video
            self._fail("Could not save the set", e)

    def flush(self, sid: int, exercise: str) -> None:
        """Save the unfinished set (called when the session ends early)."""
        with self._lock:
            user, part = self.user, self.analyzer.partial()
        if part:
            self._saver.submit(self._save, user, sid, exercise, part).result()

    def on_ended(self) -> None:
        """Called by streamlit-webrtc when the camera stops: keep the reps done so far."""
        with self._lock:
            sid, exercise = self.sid, self.exercise
            log, self.replog = self.replog, None
        if log:
            log.close()
        if sid is not None:
            self.flush(sid, exercise)

    def recv(self, frame: av.VideoFrame) -> av.VideoFrame:
        img = frame.to_ndarray(format="bgr24")
        with self._lock:
            user, exercise, overlay, mirror, sid, logging, target = (
                self.user, self.exercise, self.overlay, self.mirror, self.sid, self.logging, self.target,
            )
        scale = FRAME_LONG_SIDE / max(img.shape[:2])
        if scale != 1:
            img = cv2.resize(img, (round(img.shape[1] * scale), round(img.shape[0] * scale)))
        if mirror:
            img = cv2.flip(img, 1)

        pts = None
        started = time.perf_counter_ns()
        try:
            pts = self.estimator.detect(img, time.monotonic() * 1000)
            if self.error.startswith("Pose"):
                self.error = ""
        except FileNotFoundError:
            self.error = "Pose model missing"
        except Exception as e:  # a pose problem must never freeze the video
            self._fail("Pose error", e)

        pose_ms = (time.perf_counter_ns() - started) / 1e6
        now = time.perf_counter()
        with self._lock:
            try:
                result = self.analyzer.update(pts, exercise, now)
            except Exception as e:
                result = FrameResult(feedback="Analysis error")
                self._fail("Analysis error", e)
            fps = 1.0 / max(now - self._last, 1e-3)
            self._last = now
            self.fps = fps if self.fps == 0 else 0.9 * self.fps + 0.1 * fps
            self.latest = result
            line = self.coach.next_line(result, now)
            if line:
                self._line = (self._line[0] + 1, line)
            shown_fps = self.fps
            if self.replog:
                try:
                    self.replog.write(now, exercise, pts, result, self.analyzer.engine, (img.shape[1], img.shape[0]), pose_ms)
                except OSError:
                    self.replog = None  # a full disk must not stop the video
        if result.completed and sid is not None:
            self._saver.submit(self._save, user, sid, exercise, result.completed)

        if overlay:
            _draw(img, result, exercise, shown_fps, target, logging, self.error)
        return av.VideoFrame.from_ndarray(img, format="bgr24")


def _text(img, s, org, scale, color, thick=1):
    cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)


def _chip(img, s, x, y, bg, fg, scale=0.55, pad=9):
    (tw, th), _ = cv2.getTextSize(s, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    cv2.rectangle(img, (x, y - th - pad), (x + tw + 2 * pad, y + pad), bg, -1)
    _text(img, s, (x + pad, y), scale, fg, 1)
    return x + tw + 2 * pad


def _draw(img, result: FrameResult, exercise: str, fps: float, target: int, logging: bool, error: str) -> None:
    h, w = img.shape[:2]
    pts = result.keypoints
    if len(pts) == 33:
        for a, b in SKELETON_LINKS:
            if pts[a] and pts[b]:
                cv2.line(img, pts[a], pts[b], ACCENT, 3, cv2.LINE_AA)
    for p in pts:
        if p:
            cv2.circle(img, p, 4, WHITE, -1, cv2.LINE_AA)

    # Top bar: exercise name and fps.
    bar = img.copy()
    cv2.rectangle(bar, (0, 0), (w, 38), INK, -1)
    cv2.addWeighted(bar, 0.55, img, 0.45, 0, img)
    _text(img, exercise, (14, 26), 0.65, WHITE, 1)
    label = f"{fps:4.0f} FPS"
    (tw, _), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
    _text(img, label, (w - tw - 14, 25), 0.55, WHITE, 1)

    # Counter and form chip, bottom left.
    hold = result.unit == "sec"
    count = f"{result.hold_seconds:.0f}" if hold else f"{result.rep_count}"
    goal = f" / {target}" + (" s" if hold else "") if target else ""
    box = img.copy()
    cv2.rectangle(box, (14, h - 150), (14 + 220, h - 90), INK, -1)
    cv2.addWeighted(box, 0.6, img, 0.4, 0, img)
    _text(img, "Seconds" if hold else "Reps", (26, h - 130), 0.45, WHITE, 1)
    _text(img, count + goal, (26, h - 100), 1.0, WHITE, 2)
    if result.form_score is not None:
        f = result.form_score
        _chip(img, f"Form {f:.0f}", 14, h - 162, GOOD if f >= 85 else OK if f >= 70 else LOW, WHITE)

    # Status lines under the top bar.
    y = 66
    if error:
        _chip(img, error, 14, y, LOW, WHITE)
    elif not logging:
        _chip(img, "Practice: press Start session to save sets", 14, y, INK, WHITE, 0.5, 8)

    if result.feedback:  # coaching cue at the bottom
        (tw, th), _ = cv2.getTextSize(result.feedback, cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2)
        size = 0.9 * min(1.0, (w - 40) / tw)
        (tw, th), _ = cv2.getTextSize(result.feedback, cv2.FONT_HERSHEY_SIMPLEX, size, 2)
        x, y = max(14, (w - tw) // 2), h - 28
        cv2.rectangle(img, (x - 14, y - th - 12), (x + tw + 14, y + 12), WHITE, -1)
        _text(img, result.feedback, (x, y), size, INK, 2)


def _placeholder(title: str, text: str) -> None:
    st.markdown(f'<div class="cam-card"><div><b>{title}</b><span>{text}</span></div></div>', unsafe_allow_html=True)


def flush_partial_set() -> None:
    """Save the unfinished set when the session ends early. Called from ui.state.end() before the session closes."""
    s = st.session_state
    proc = s.get("cam_proc")
    if proc is not None and s.get("sid") is not None:
        try:
            proc.flush(s.sid, s.exercise)
        except Exception:
            pass


def _model_card() -> None:
    st.markdown(
        '<p class="sb-empty"><b>Pose model needed.</b> Rep counting uses a free 6 MB MediaPipe model that is downloaded once.</p>',
        unsafe_allow_html=True,
    )
    if st.button("Download pose model", icon=":material/download:", key="dl_model"):
        with st.spinner("Downloading about 6 MB..."):
            try:
                analysis.download_model()
            except Exception as e:
                _logger.warning("Pose model download failed: %s", type(e).__name__)
                st.error("The download failed. Try again in a moment.")
                return
        st.rerun()


def render_video() -> None:
    """Draw the camera card. Respects the Camera and Skeleton overlay switches in Settings."""
    s = st.session_state
    st.markdown('<p class="sb-label">Live camera</p>', unsafe_allow_html=True)

    if not s.get("camera_on", True):
        _placeholder("Camera is off", "Turn on <b>Camera</b> in <b>Settings</b>.")
        return

    if not analysis.model_ready():
        _model_card()

    ctx = webrtc_streamer(
        key="gym-camera",
        mode=WebRtcMode.SENDRECV,
        # A hosted app needs a TURN relay. This uses Cloudflare's when its two secrets are set (see README), else plain STUN.
        # Passed on every rerun because the library would otherwise keep the first, short-lived credentials forever.
        rtc_configuration={"iceServers": get_available_ice_servers()},
        media_stream_constraints=MEDIA_CONSTRAINTS,
        video_processor_factory=GymVideoProcessor,
        async_processing=True,           # slow analysis drops frames instead of lagging
        desired_playing_state=None,
        video_html_attrs={"autoPlay": True, "playsInline": True, "muted": True, "controls": False,
                          "style": {"width": "100%", "borderRadius": "14px"}},
        translations={"start": "Start camera", "stop": "Stop camera", "select_device": "Choose camera",
                      "device_ask_permission": "Allow camera access in your browser, then choose a camera.",
                      "device_not_available": "No camera found. Plug one in or check browser permissions.",
                      "device_access_denied": "Camera access was blocked. Allow it in the address bar and reload."},
    )

    proc = ctx.video_processor
    s["cam_proc"] = proc
    if proc:
        proc.configure(
            user=current_user(), exercise=s.get("exercise", ""), overlay=s.get("overlay_on", True), mirror=True,
            sid=s.get("sid"), running=s.get("running", False), target=s.get("target_reps", 12),
        )

    state = ctx.state
    if state.playing:
        _, fps = proc.snapshot() if proc else (None, 0.0)
        mode = "Sets are saved automatically." if (s.get("sid") is not None and s.get("running")) else "Practice mode: press Start session to save sets."
        st.caption(f"Camera live{f' at about {fps:.0f} fps' if fps else ''}. {mode}")
        st.caption(
            "Stand 2 to 3 metres back with your whole body in view. "
            + ("Side-on to the camera works best for this exercise." if s.get("exercise") in _SIDE_ON else "Face the camera for this exercise.")
        )
    elif state.signalling:
        st.caption("Connecting to your camera...")
    else:
        st.markdown(
            '<p class="sb-empty">Press <b>Start camera</b>, then allow access in the browser prompt. '
            "On a phone, use HTTPS, because browsers block the camera on plain http.</p>",
            unsafe_allow_html=True,
        )


_SIDE_ON = {"Squat", "Lunge", "Glute bridge", "Wall sit", "Push-up", "Pike push-up", "Chair dips", "Sit-up", "Plank", "Mountain climbers"}
