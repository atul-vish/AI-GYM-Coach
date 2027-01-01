# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Streamlit home-workout coach: the webcam streams through Python, MediaPipe finds body points, rules count reps and score form, and results go to Postgres on Neon. No model is trained here.

## Commands

The virtualenv is `.venv` (Windows: `.venv\Scripts\python.exe`). Run everything from the repository root. No linter, formatter or build step is configured.

```
pip install -r requirements-dev.txt                            # app plus pytest
streamlit run app.py
pytest -q                                                      # needs no camera or pose model
pytest -q tests/test_pose.py                                   # one file
pytest -q tests/test_pose.py::test_every_exercise_has_an_engine   # one test
python scripts/get_model.py                                    # download the pose model into models/
python scripts/db_tool.py status | backup | import | seed | link NAME | reset --yes
python scripts/replay_log.py [file]                            # replay a rep debug log
```

`DATABASE_URL` (environment, or `.streamlit/secrets.toml`, which is git-ignored) is the Neon address. Tests never use it: `tests/conftest.py` starts a throwaway local Postgres and empties it before each test. `GYM_REP_LOG=1` makes each camera run write body point numbers (no video) to `data/debug/`.

## Architecture

**Layering.** `db.py` is the only module that opens the database; use `db.query()` (cached for up to 10 s, cleared by every write) and `db.transaction()`. Placeholders are `%s`. The domain modules (`auth`, `sessions`, `plans`, `stats`, `prefs`) sit on top of it, and `ui/` and `pages/` sit on top of those. `analysis.py` has no Streamlit or database dependency, so it is tested with synthetic keypoints.

**Frame pipeline.** `ui/video.py` `GymVideoProcessor.recv` runs in a streamlit-webrtc worker thread, which must not touch `st.session_state`. The page pushes settings in with `configure()` on each rerun, and shared fields are guarded by `_lock`. Each frame goes `PoseEstimator.detect` → `Analyzer.update` → overlay. A `FrameResult.completed` set is saved with `sessions.log_set` on a one-thread background queue, so the network cannot freeze the video, and the UI picks it up through timed `st.fragment`s in `ui/live_panel.py`. A pose or save error is shown on the overlay and must never stop the video. The browser changes resolution mid-stream, so `recv` first resizes every frame to `FRAME_LONG_SIDE`.

**Voice.** `coach.py` (pure, tested) picks each line in the worker thread; `ui/voice.py` polls `spoken()` and speaks it with the browser's `speechSynthesis`.

**Set lifecycle.** A set completes only while a session is running. While paused or in practice, `Analyzer` counts separately and holds the real set aside (`held`). `ui.state.end()` calls `flush_partial_set()` to save the unfinished set *before* closing the session. Holds (Plank, Wall sit) are measured in seconds and stored in the `reps` column; `sessions.unit()` says which unit applies. `sessions.add_up()` keeps `reps` and `seconds` apart, so use it for any total. Switching exercise or stopping the camera saves the unfinished set, and `start_session` closes any session the user left open.

**Page contract.** Each signed-in page starts with `st.set_page_config`, then `require_login("app.py")`, `inject_theme()`, `render_sidebar(user)`. `render_sidebar` calls `init_state`, which seeds `st.session_state` and loads saved preferences, so read state only after it. A widget that edits a saved setting takes `key=widget_key(name)` and `on_change=setting_changed`, never the setting's own name, because Streamlit drops widget keys on page changes. Buttons mutate state through `on_click` callbacks so numbers are never one rerun behind. A button inside an `st.fragment` redraws only that fragment: if it changes the exercise, trigger a full rerun as `ui/live_panel.py` does, or the camera keeps the old one. AppTest always reruns the whole page, so check this in a real browser.

**Navigation.** `ui/sidebar.py` defines the menu (Overview, Live workout, Workout plan, Settings), and `.streamlit/config.toml` hides Streamlit's automatic page list.

**Sign-in.** `auth.py` calls Neon Auth over HTTP (`NEON_AUTH_BASE_URL`), which keeps emails and passwords; `users.auth_user_id` links an account to a training name, and everything else still keys on the name. `get_or_create_user` and `link_name` do not check who is asking, so only scripts and tests may call them. Names without `auth_user_id` cannot sign in until `db_tool.py link NAME` is run. `users.password_hash` is a leftover nobody reads. Tests replace `auth._call` with a fake. Under `streamlit run` the secrets file overrides the environment, so add `--secrets.files none.toml` to run against another database.

**Hosting.** Runs on Streamlit Community Cloud: `packages.txt` holds the Linux libraries, and root-level secrets become environment variables (`DATABASE_URL`, `NEON_AUTH_BASE_URL`, `TZ`, the Cloudflare TURN pair). The README has the steps.

## Changing things

- **Schema:** append a script to `MIGRATIONS` in `db.py`; never edit an existing one.
- **Adding an exercise** takes more than one edit: `_LIBRARY` in `sessions.py`; an engine in `analysis._make_engine` (plus `_is_hold` if timed); `_SIDE_ON` in `ui/video.py` if filmed side-on; and a simulated-movement test in `tests/test_pose.py`. Removing one also needs a migration for saved plans and preferences.
- **Guards:** each engine takes `(left joint numbers, both sides?)`, and `missing_cue` names what is unseen. Posture rules (`rest_valid`, `valid`, `anchored`) stop other movements counting.
- **Tuning detection:** thresholds live in `analysis.py`, one engine per exercise (`CycleEngine`, `AltEngine`, `HoldEngine`, `SwayEngine`). Run `pytest -q` afterwards, since helpers are shared between exercises.
- **Target limits** are declared in several places that do not agree: DB checks and `plans._clean` allow 20 sets and 100 reps, while `ui/controls.py` sliders are narrower. Keep them in mind when writing values into `st.session_state`.
- A "training day" (streaks, weekly view) is a day in server local time (set by the `TZ` secret when hosted) with at least one logged set.
