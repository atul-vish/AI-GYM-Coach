# AI Gym Trainer Improvements: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the trainer count reps reliably, never lose a user's settings or sets, and coach out loud as the login screen promises.

**Architecture:** Keep the current layers (`db.py` -> domain modules -> `ui/` -> `pages/`, with `analysis.py` pure). Fix saving first, then counting, then add coaching. No new framework and no trained model.

**Tech Stack:** Python, Streamlit, streamlit-webrtc, MediaPipe, OpenCV, SQLite, pytest.

**Spec:** None was written. The findings table below is the spec; each finding was reproduced on 2026-12-24 against a copy of the code (Python 3.13, Streamlit 1.69.0, MediaPipe 1.5.0, 58 of 58 tests passing).

## Findings

Priority = (Impact + Risk) x (6 - Effort), each scored 1 to 5.

| # | Finding | Evidence | Priority | Task |
|---|---|---|---|---|
| 1 | Saved settings revert when you change page | Set Plank, 30, 5 sets, voice off. After opening Overview: Squat, 12, 3 sets, voice on. Streamlit drops a widget's key when its page is left. | (5+4)x5 = 45 | 2 |
| 2 | The camera rarely sees the feet, and the app does not say so | Debug log: body found in 1,298 of 1,605 frames, a full leg in only 366. Ankle visibility 0.19. 3 reps counted. | (5+5)x4 = 40 | 6 |
| 3 | No version control in the uploaded copy; versions unpinned | No `.git` or `.gitignore`. `requirements.txt` allows Streamlit 1.40, but the pages use `width="stretch"`, absent from 1.40's data editor. | (3+5)x5 = 40 | 1 |
| 4 | Unfinished reps are lost | 4 squats, then switch exercise: nothing saved. From reading the code, stopping the camera before End does the same. | (4+5)x4 = 36 | 3 |
| 5 | The live card mixes exercises | After 3 squat sets, choosing Plank shows "Set 3 of 3" and "36 of 90 sec". | (4+3)x5 = 35 | 5 |
| 6 | Wrong movements are counted | Simulated: squats count as sit-ups and glute bridges, standing arm curls as chair dips and pike push-ups, lying flat as a perfect plank. | (4+4)x4 = 32 | 7 |
| 7 | Fast reps are missed on a slow camera | 6 squats at 0.7 s each: 6 counted at 10 fps, 1 at 7 fps. The user's log ran at 9.9 fps with dips to about 5. | (3+3)x5 = 30 | 8 |
| 8 | Seconds are added up as reps | 60 s plank + 10 squats = "70 reps", and form is weighted by seconds. | (3+4)x4 = 28 | 4 |
| 9 | Dead pages and a fake-data button | `pages/Workout.py` crashes on import. "Log demo set" writes invented sets into real history. | (2+3)x5 = 25 | 1 |
| 10 | Voice coach is advertised but not built | `ui/login_ui.py` promises "Spoken cues while you move". | (4+3)x3 = 21 | 9 |
| 11 | No rest timer, no "next exercise" | Plan buttons are disabled during a session. | (4+2)x3 = 18 | 10 |
| 12 | No view of progress over time | Overview shows all-time totals only. | (3+1)x4 = 16 | 11 |

## Global Constraints

- `streamlit>=1.51` (first version checked that has `st.components.v2`, used by Task 9).
- `analysis.py` imports neither Streamlit nor the database.
- `recv()` runs in a worker thread: never touch `st.session_state` there; guard shared fields with `_lock`; never let an error stop the video.
- Never edit an existing entry in `MIGRATIONS`. No task here needs a new one.
- Holds stay stored in seconds in the `reps` column.
- All detection thresholds below are starting points from simulated bodies. Confirm them with Task 12's recordings.
- Run `pytest -q` after every task.

## Review Focus

- Two tabs open for one user: starting in the second closes the first session; sets from the first tab are still saved (Task 3).
- Camera stopped and End pressed at nearly the same time: the set is saved once, not twice (Task 3).
- Preferences that hold an exercise no longer in the library: falls back to Squat (Task 2).
- User tilts the phone and only the head is visible: one general hint, not a list of parts (Task 6).
- Browser without speech support: the app works silently with no error (Task 9).

---

## Phase 1: Stop losing data (built 2026-12-24)

### Task 1: Safety net and clean-up

**Files:** Create `.gitignore`, `tests/test_pages.py`; create `.streamlit/config.toml` only if it is missing on the user's computer. Modify `requirements.txt`, `pages/Live_workout.py`, `README.md`, `CLAUDE.md`. Delete `pages/Workout.py`, `pages/Sessions.py`.

**Interfaces:** Produces `open_page(name: str, user: str = "shin") -> AppTest` in `tests/test_pages.py`. It starts from `app.py`, sets `username`, switches to `pages/<name>.py` and runs. An autouse fixture replaces `ui.video.webrtc_streamer` with a stub whose `video_processor` is `None` and whose `state.playing` and `state.signalling` are `False` (the real one fails under AppTest).

- [x] **Step 1:** Check whether the folder on the computer already has `.git` and `.streamlit/config.toml`. If not, run `git init` and commit the current state before any change.
- [x] **Step 2:** `.gitignore`: `.venv/`, `__pycache__/`, `.pytest_cache/`, `data/*.db*`, `data/debug/`, `data/backups/`, `models/*.part`, `.streamlit/secrets.toml`.
- [x] **Step 3:** Write the failing tests:

```python
@pytest.mark.parametrize("path", sorted(p.stem for p in (ROOT / "pages").glob("*.py")))
def test_every_page_opens(path):
    assert not open_page(path).exception

def test_live_page_has_no_demo_button():
    at = open_page("Live_workout")
    at.button(key="btn_start").click().run()
    assert not [b for b in at.button if "demo" in b.label.lower()]
```

- [x] **Step 4:** Run `pytest -q tests/test_pages.py`. Expected: `Workout` fails with ImportError and the demo test fails.
- [x] **Step 5:** Delete the two old pages (Overview already shows history). Remove `_log_demo_set`, its button and the unused `random` import from `Live_workout.py`. `scripts/db_tool.py seed` remains the way to get sample data.
- [x] **Step 6:** `requirements.txt`: `streamlit>=1.51,<2`, `mediapipe>=0.10.14,<2`; move `pytest` to `requirements-dev.txt`. If `config.toml` is missing, create it with `[client]` / `showSidebarNavigation = false`.
- [x] **Step 7:** Remove the old pages, the demo button and "Needs Streamlit 1.40" from both docs. Run `pytest -q`: all pass. Commit.

### Task 2: Settings survive page changes

**Files:** Modify `ui/state.py` (`init_state`). Test `tests/test_pages.py`.

- [x] **Step 1:** Failing test:

```python
def test_settings_survive_page_changes():
    at = open_page("Settings")
    at.toggle(key="voice_on").set_value(False).run()
    at.selectbox(key="exercise").set_value("Plank").run()
    at.slider(key="target_sets").set_value(5).run()
    for page in ("Overview", "Live_workout", "Settings", "Live_workout"):
        at.switch_page(f"pages/{page}.py").run()
        at.run()
        s = at.session_state
        assert (s["voice_on"], s["exercise"], s["target_reps"], s["target_sets"]) == (False, "Plank", 30, 5)
```

- [x] **Step 2:** Run it. Expected: FAIL on Overview.
- [x] **Step 3:** Keep each setting under its plain name and give the widget that edits it a separate key: `ui.state.widget_key(name) -> str` and `ui.state.setting_changed(name, user)`. The first idea, re-assigning the same keys on every page, passed this test but failed in a real browser after a second page change.

- [x] **Step 4:** Add `test_unknown_saved_exercise_falls_back_to_squat`: save an exercise named `"Gone"` in `user_settings`, open Settings, assert `exercise == "Squat"` and no exception.
- [x] **Step 5:** Run `pytest -q`. Commit.

### Task 3: Never lose an unfinished set or leave a session open

**Files:** Modify `ui/video.py` (`configure`, new `on_ended`), `sessions.py` (`start_session`), `stats.py` (`overview`). Test `tests/test_video.py`, `tests/test_db.py`.

**Interfaces:** Produces `GymVideoProcessor.on_ended() -> None` (streamlit-webrtc calls this when the video track ends) and `start_session(username) -> int`, which first marks that user's other active sessions `abandoned` using the same end-time rule as `abandon_stale`.

- [x] **Step 1:** Failing tests, using `make`, `feed`, `squat`, `wave` from `tests/test_video.py`:

```python
def test_switching_exercise_saves_the_unfinished_set():
    poses = [squat(t) for t in wave(85, 175, 4, 2.0)]
    proc, sid = make(poses, target=10)
    feed(proc, len(poses))
    proc.configure("Lunge", True, False, sid=sid, running=True, target=10)
    assert [(r["exercise"], r["reps"]) for r in sessions.session_sets(sid)] == [("Squat", 4)]

def test_stopping_the_camera_saves_once():
    poses = [squat(t) for t in wave(85, 175, 2, 2.0)]
    proc, sid = make(poses, target=10)
    feed(proc, len(poses))
    proc.on_ended()
    proc.flush(sid, "Squat")
    assert [r["reps"] for r in sessions.session_sets(sid)] == [2]
```

  In `test_db.py`: `test_starting_again_closes_the_old_session` (old is `abandoned`, new is `active`) and `test_empty_sessions_are_not_counted` (a finished session with no sets gives `overview["sessions"] == 0`).
- [x] **Step 2:** Run them. Expected: FAIL.
- [x] **Step 3:** In `configure`, when the exercise changes and `self.sid` is unchanged and not `None`, take `analyzer.partial()` under the lock and `_save` it under the old exercise after releasing the lock. `on_ended` does the same with the current `sid` and exercise, then closes `replog`. `partial()` already clears the counters, so a second call saves nothing.
- [x] **Step 4:** Implement the `start_session` and `overview` changes. `_save` already turns errors into a chip on the video.
- [x] **Step 5:** Run `pytest -q`. By hand: do 2 squats, press Stop camera, press End, and check the set is listed. Repeat by leaving for Overview instead of stopping, because whether that ends the track was not checked. Commit.

### Task 4: Reps are reps, seconds are seconds

**Files:** Modify `sessions.py`, `stats.py`, `ui/session_view.py`, `ui/overview_view.py`, `ui/live_panel.py`, `pages/Overview.py`. Test `tests/test_db.py`.

**Interfaces:** `sessions.totals()` and `stats.overview()` gain `"seconds": int`; their `"reps"` excludes holds; `"avg_form"` is the plain mean over sets. `user_stats()["reps"]` and `recent_sessions()` rows' `reps` also exclude holds. `stats.active_days(username) -> dict[date, int]` returns **sets** per day. `stats.reps_by_exercise` leaves out holds.

- [x] **Step 1:** Failing test:

```python
def test_holds_are_not_added_to_reps():
    u = _user(); sid = sessions.start_session(u)
    sessions.log_set(sid, "Plank", 60, 90)
    sessions.log_set(sid, "Squat", 10, 50)
    sessions.end_session(sid, 60)
    for got in (sessions.totals(sid), stats.overview(u)):
        assert (got["reps"], got["seconds"], got["avg_form"]) == (10, 60, 70)
    assert sessions.user_stats(u)["reps"] == 10
    assert sessions.recent_sessions(u)[0]["reps"] == 10
    assert stats.reps_by_exercise(u) == {"Squat": 10}
    assert list(stats.active_days(u).values()) == [2]
```

- [x] **Step 2:** Run it. Expected: FAIL.
- [x] **Step 3:** Implement, using `sessions.unit()` as the only test for a hold. Calories keep using the raw amount.
- [x] **Step 4:** Screens: add a "Hold time" tile beside reps on Overview and in session details; rename the live tile "Reps / sec" to "Reps"; heatmap levels become 1-2, 3-5, 6-9 and 10+ sets, with "N sets" in the tooltip; in session details rename "Reps per set" to "Amount per set".
- [x] **Step 5:** Run `pytest -q`. Commit.

### Task 5: The live card follows the current exercise

**Files:** Modify `sessions.py`, `ui/live_panel.py`. Test `tests/test_live_count.py`.

**Interfaces:** Produces `sessions.exercise_progress(session_id: int | None, exercise: str) -> dict` with keys `amount` and `sets` for that exercise in that session.

- [x] **Step 1:** Failing test `test_card_ignores_other_exercises`: log 3 squat sets of 12, render `_live_card` with Plank, 30 seconds, 3 sets. Assert `"Set 1 of 3"` and `"0 of 90 sec"` are in the markdown.
- [x] **Step 2:** Run it. Expected: FAIL showing "Set 3 of 3" and "36 of 90 sec".
- [x] **Step 3:** Use `exercise_progress` for `done` and `set_no`. When `sets >= target_sets`, show "All sets done".
- [x] **Step 4:** Run `pytest -q`. Commit.

---

## Phase 2: Count the right things (built 2026-12-24)

### Task 6: Say which body part is out of view

**Files:** Modify `analysis.py`. Test `tests/test_pose.py`.

**Interfaces:** Produces `missing_cue(p, left_idx: tuple[int, ...], both: bool) -> str`. Each engine receives the joints it needs as `(left_idx, both)` in place of today's `need` function; `both=False` accepts whichever side is seen better. All three `need` call sites use it.

- [x] **Step 1:** Failing tests: standing squat with ankles at visibility 0.1 gives exactly `"I can't see your feet. Step back or tilt the camera down"`; squat with every point at 0.1 still gives `FRAME_HINT`; wrists hidden in Push-up gives `"I can't see your hands. Step back a little"`; a leg hidden on one side only still tracks Squat.
- [x] **Step 2:** Run them. Expected: FAIL.
- [x] **Step 3:** Names: ankle "feet", knee "knees", hip "hips", wrist "hands", elbow "elbows", shoulder "shoulders". With one or two areas missing, name the lowest one on the body (order: feet, knees, hips, hands, elbows, shoulders). With three or more, use `FRAME_HINT`. Only feet and knees get the "tilt the camera down" wording.
- [x] **Step 4:** Run `pytest -q`. By hand: stand too close and check the message on the video. Commit.

### Task 7: Reject the wrong movement

**Files:** Modify `analysis.py` (`CycleEngine`, `_make_engine`, `_plank_eval`). Test `tests/test_pose.py`.

**Interfaces:** `CycleEngine` gains `rest_valid: Callable | None = None` and `anchored: bool = False`.

These rules were tried on a copy: correct simulated reps still counted and each wrong movement below gave 0.

- [x] **Step 1:** Replace the test helper `hip_angle_pose` for these two exercises, because its legs hang below the hips. Sit-up: hip `(0, 0)`, knee `(70, -70)`, ankle `(130, 0)`, shoulder `place(hip, knee, theta, 110)`. Glute bridge: hip `(0, 0)`, shoulder `(-106, 28)`, knee `place(hip, shoulder, -theta, 100)`, ankle 100 below the knee. Add `curl(theta)`: shoulder `(0, -200)`, elbow `(0, -100)`, wrist `place(elbow, shoulder, theta, 100)`, hip `(0, -60)`.
- [x] **Step 2:** Failing tests, each expecting `rep_count == 0`: `squat` poses run as Sit-up and as Glute bridge; `curl` poses run as Chair dips and as Pike push-up. A body lying flat, with shoulder, elbow, wrist, hip and ankle all at the same height, run as Plank gives `hold_seconds == 0` and the cue `"Push up onto your forearms"`.
- [x] **Step 3:** Run them. Expected: FAIL.
- [x] **Step 4:** Implement:
  - Lying means `_lean(p) >= 50`. Glute bridge and Sit-up use it as `rest_valid`, checked only at rest, so a torso that tilts during the rep is not rejected. Cue for both: "Lie on your back".
  - `anchored=True` for Chair dips and Pike push-up: over the frames of one rep, the wrists' travel must be under half the shoulders' travel. Otherwise the rep is dropped with "Keep your hands on the chair" or "Keep your hands on the floor".
  - Plank: the lower of the elbow and wrist must sit at least 0.3 torso lengths below the shoulder.
- [x] **Step 5:** Run `pytest -q`. Commit.

### Task 8: Count correctly when the video is slow

**Files:** Modify `analysis.py` (`CycleEngine.update`), `replog.py`, `ui/video.py`. Test `tests/test_pose.py`, `tests/test_replog.py`.

**Interfaces:** `RepLog.write(..., pose_ms: float | None = None)` adds `"pose_ms"` to each row; `summarise()` returns `"pose_ms"` as the median, or `None` for older logs.

- [x] **Step 1:** Failing test: 6 squats of 0.7 s at 5, 7, 10 and 30 fps each give `rep_count == 6`. Give `wave` an `fps=FPS` argument. Today: 0, 1, 6 and 6.
- [x] **Step 2:** Run it. Expected: FAIL at 5 and 7.
- [x] **Step 3:** Smooth by elapsed time instead of by frame. Tried on a copy: 6 at every rate above.

```python
SMOOTH_TAU = 0.048  # seconds; the same smoothing as today at 30 fps
self.v += (1 - math.exp(-max(dt, 1e-3) / SMOOTH_TAU)) * (raw - self.v)
```

- [x] **Step 4:** Time `estimator.detect` in `recv` and pass it to the log. Add a round-trip test for `pose_ms`. This tells us whether MediaPipe or video handling causes the roughly 10 fps; do not change resolution before seeing that number.
- [x] **Step 5:** Run `pytest -q`. Commit.

---

## Phase 3: Make it feel like a coach

### Task 9: Voice coach (built 2026-12-24)

**Files:** Create `coach.py` (pure logic) and `ui/voice.py` (browser speech). Modify `ui/video.py`, `pages/Live_workout.py`, `README.md`. Test `tests/test_coach.py`.

**Interfaces:**
- `coach.Coach().next_line(result: FrameResult, now: float) -> str | None`
- `GymVideoProcessor.spoken() -> tuple[int, str]`: a rising number and the latest line, read under `_lock`. The worker queues lines because `completed` lasts one frame and a polling page would miss it.
- `ui.voice.render_voice() -> None`: a 0.5 s fragment. It does nothing when `voice_on` is off or there is no processor.

- [x] **Step 1:** Failing tests: each new rep says its number (`"3"`); a completed set says `"Set done. Rest."`; a hold says the seconds every 10 s (`"10 seconds"`); a form cue is spoken at most every 4 s and the same cue at most every 8 s; "Good rep" is never spoken; a tracking hint is spoken after 2 s without tracking, then at most every 10 s; a completed set wins over a rep number, which wins over a cue.
- [x] **Step 2:** Run them. Expected: FAIL. Implement `coach.py`, then pass.
- [x] **Step 3:** `ui/voice.py`: register one `st.components.v2.component("gym_voice", js=...)` at module level and mount it with `data={"n": n, "text": text}`. The script returns at once if `speechSynthesis` is missing; otherwise, when `n` changes, it cancels current speech and speaks `text`. Ignore the first `n` seen after a page load so an old line is not repeated.
- [x] **Step 4:** Add `test_live_page_opens_with_voice_on_and_off` to `tests/test_pages.py`.
- [x] **Step 5:** By hand, in Chrome with sound on: press Start session, do 3 squats, hear "1", "2", "3". Turn Voice coach off and hear nothing. Sound cannot be checked by the test suite. Remove "nothing speaks yet" from README. Commit.

### Task 10: Rest timer and next exercise (built 2026-12-31)

**Files:** Modify `ui/live_panel.py`, `plans.py`. Test `tests/test_db.py`, `tests/test_live_count.py`.

**Interfaces:** Consumes Task 3's save-on-switch and Task 5's `exercise_progress`. Produces `plans.next_item(username: str, day: date | None = None) -> dict | None`: the first of today's items that is not done. `REST_SECONDS = 45` in `ui/live_panel.py`.

- [x] **Step 1:** Failing tests: `next_item` returns the second item once the first is done, and `None` when all are done or it is a rest day; the live card shows `"Rest 30s"` 15 s after a set was saved and no rest text after 45 s or once all sets are done.
- [x] **Step 2:** Implement. Rest is worked out from the newest set's `created_at`, so there is nothing new to store. Counting continues during rest, so starting early loses nothing.
- [x] **Step 3:** Enable today's plan buttons during a session. Once all sets are done and `next_item` exists, show a primary button "Next: <exercise>" that calls `_use_plan_item`.
- [x] **Step 4:** Run `pytest -q`. Commit.

### Task 11: Show progress over time (built 2026-12-31)

**Files:** Modify `stats.py`, `pages/Overview.py`. Test `tests/test_db.py`.

**Interfaces:** `stats.weekly(username: str, exercise: str, weeks: int = 8, today: date | None = None) -> list[dict]` with `week` (that Monday), `amount`, `form` (`None` if untrained), oldest first, including empty weeks. `stats.bests(username: str) -> dict[str, int]`: largest single set per exercise.

- [x] **Step 1:** Failing tests: two weeks of squats with an empty week between give the right three rows at the end; `bests` returns the largest set, not the sum.
- [x] **Step 2:** Implement. On Overview, replace the all-time bar chart with an exercise picker, a weekly bar chart labelled with `sessions.unit()`, and a "Best set" line. Keep the current empty-state text.
- [x] **Step 3:** Run `pytest -q`. Commit.

---

## Phase 4: Check with a real person

### Task 12: Tune on real recordings

**Files:** Create `tests/fixtures/*.jsonl`, `tests/test_real_logs.py`. Modify thresholds in `analysis.py` only where a recording proves it.

- [ ] **Step 1:** The user starts the app with `GYM_REP_LOG=1` and records 10 slow reps of each exercise (30 seconds for holds), from the position the app recommends. The log holds body points only, no video. The existing squat log has no frame size recorded, so it predates the current resizing code and should not be used for tuning.
- [ ] **Step 2:** Save each log as `<exercise>-<true count>.jsonl`. Test that `replog.summarise()` is within 1 rep of the true count.
- [ ] **Step 3:** Fix what fails, one exercise per commit. If ankles stay out of view even with Task 6's message, try counting squats from hip drop, and keep it only if these recordings improve.

## Not in this plan

- **Password or PIN login.** Anyone who types a name opens that person's history. That is fine on one computer. It must be fixed before the app goes online.
- **Hosting.** It needs a persistent disk, HTTPS and probably a TURN server.
- **Training a model.** Rules are enough until Task 12 shows otherwise.
