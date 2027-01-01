# AI Gym Trainer: Streamlit login, sidebar and sessions

```
pip install -r requirements.txt
streamlit run app.py
```
Needs Streamlit 1.51 or newer. To run the tests: `pip install -r requirements-dev.txt`, then `pytest -q`.

## Files

| File | What it does |
|---|---|
| `app.py` | Entry point. Shows the login, saves the user, opens `HOME_PAGE` (Overview). |
| `db.py` | Postgres (Neon) setup: connection pool, versioned migrations, `query()` and `transaction()`. |
| `auth.py` | Sign-in, sign-up and password reset through Neon Auth, `require_login()` guard. |
| `sessions.py` | `start_session`, `log_set`, `end_session`, plus totals, history, streak and cleanup of abandoned sessions. |
| `prefs.py` | Remembers each user's sidebar setup (exercise, targets, switches). |
| `scripts/db_tool.py` | Command line helper: `init`, `status`, `backup`, `import`, `seed`, `link`, `reset`. |
| `tests/` | Tests for the database, rep counting, camera thread and pages (`pytest -q`). |
| `ui/login_ui.py`, `ui/login_stage.html`, `ui/theme_toggle.py` | Login screen: squat-tracking preview, native Streamlit form and the light/dark button. |
| `ui/sidebar.py` | The sidebar: user card, page menu and log out. |
| `ui/session_view.py` | Session details: summary tiles, per-exercise table, reps-per-set chart, set log. |
| `ui/components.py` | Small HTML helpers (stat tiles, duration and date formatting). |
| `ui/theme.py`, `ui/styles.css`, `ui/sidebar.css` | Colours and layout for light and dark mode. |
| `.streamlit/config.toml` | Theme colors, hides Streamlit's default page list. |

## Wiring your camera code

On every signed-in page:

```python
user = require_login("app.py")
inject_theme()
render_sidebar(user)
```

Settings from the sidebar are in `st.session_state`: `exercise`, `target_reps`, `target_sets`, `camera_on`, `voice_on`, `overlay_on`, and `sid` (the active session id, or `None`).

When your pipeline finishes a set, log it and the sidebar and details update:

```python
sessions.log_set(st.session_state["sid"], exercise, reps=12, avg_form=93.5)
```

For sample data, run `python scripts/db_tool.py seed`. Calories are a rough per-rep estimate (`KCAL_PER_REP` in `sessions.py`).

## Database

The data lives in Postgres on [Neon](https://neon.com), so the app needs an internet connection. Put the address in
`.streamlit/secrets.toml`, which git ignores (or set the `DATABASE_URL` environment variable; under `streamlit run` the file wins, in scripts the variable does):

```toml
DATABASE_URL = "postgresql://..."
```

Copy it from the Neon console: open the project, press *Connect*, keep *Connection pooling* on. It contains a password, so never
commit it. Tables are created on first run: `users`, `sessions`, `sets`, `user_settings`, `plan_items`.

- Usernames are unique ignoring upper/lower case. Deleting a user deletes their sessions, sets and settings.
- Values are checked by the database itself (reps above 0, form 0 to 100, valid status).
- Repeated reads come from memory for up to 10 seconds. Any write by the app clears that at once.
- Sessions left open by a closed tab are marked `abandoned` at the next login (after 12 hours).
- Change the schema by appending a new script to `MIGRATIONS` in `db.py`. It runs once, automatically. Never edit an old one.

```
python scripts/db_tool.py status    # server, schema version and row counts
python scripts/db_tool.py backup    # all tables as JSON in data/backups/
python scripts/db_tool.py import    # copy an old data/gym.db into an empty database
python scripts/db_tool.py seed      # demo_user with a week of sample sessions
python scripts/db_tool.py link NAME   # give a name made before accounts an email and password
python scripts/db_tool.py reset --yes
```

Earlier versions kept everything in the SQLite file `data/gym.db`. `import` only reads it, so it stays as a backup.

## Accounts

People sign in with an email and password. [Neon Auth](https://neon.com/docs/auth/overview) keeps both (in the `neon_auth` schema of the
same database) and emails the code for *Reset password*. The training name is ours: `users.auth_user_id` links it to the account.

- It needs one more line in `.streamlit/secrets.toml`, the Auth URL from the Neon console (*Settings*, then *Better Auth*):
  `NEON_AUTH_BASE_URL = "https://..."`
- Names made before accounts existed cannot sign in until you run the `link` command for them. Their history stays.
- Five wrong tries lock an email for one minute.
- Keep *Allow Localhost* on in Neon's Better Auth settings: the app's server identifies itself that way.
- Emails are not verified at sign-up, and codes come from Neon's shared sender, which has low limits. For many users, add your own SMTP there.

## Put it online (Streamlit Community Cloud)

1. Push `main` to GitHub, then open [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
2. Create an app from this repository: branch `main`, main file `app.py`.
3. In *Advanced settings* choose Python 3.13 and paste the secrets:

```toml
DATABASE_URL = "postgresql://..."      # these two are the same lines as in .streamlit/secrets.toml
NEON_AUTH_BASE_URL = "https://..."
TZ = "IST-5:30"                        # your clock, so "today" and streaks are right (this is India)
CLOUDFLARE_TURN_KEY_ID = "..."         # camera relay, see below
CLOUDFLARE_TURN_KEY_API_TOKEN = "..."
```

The camera usually needs a TURN relay there, because the browser cannot reach the host directly. Cloudflare has a free
allowance: in its dashboard open *Realtime*, then *TURN Server*, and create a key. Without the two secrets the app falls back to STUN only.

`packages.txt` lists the Linux libraries MediaPipe and OpenCV need. `libglib2.0-0t64` is the name on Debian trixie, which the host uses.


## Live camera, rep counting and form score

The Live workout page streams the camera through Python (streamlit-webrtc). Every frame goes through `analysis.py`:
MediaPipe finds 33 body points, the exercise's rule counts reps (or times a hold), and a form score from 0 to 100 is
worked out for each rep. The overlay shows the skeleton, the rep counter, the form score and a coaching cue.

- **Sets save themselves.** While a session is running, a set is saved when it reaches the target (reps, or seconds for
  Plank and Wall sit). If you press End early, the unfinished set is saved too. Without a running session the camera is in
  practice mode: it counts, but saves nothing.
- **The pose model** (about 6 MB) is in `models/`. If it is missing, press *Download pose model* on the Live workout page, or run
  `python scripts/get_model.py`. If the download is blocked, save
  `https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task`
  as `models/pose_landmarker_lite.task`. Older MediaPipe versions with `mp.solutions` need no download.
- **If reps are not counted:** start the app with `GYM_REP_LOG=1` (PowerShell: `$env:GYM_REP_LOG=1; streamlit run app.py`),
  train, then run `python scripts/replay_log.py`. The log in `data/debug/` holds body point numbers only, no video.
- **What counts:** sit-ups and glute bridges need you lying down, chair dips and pike push-ups need your hands planted,
  and a plank needs your shoulders up off the floor. If a needed body part is out of view, the app names it.
- **Camera position:** whole body in view, 2 to 3 metres back. Side-on for squat, lunge, glute bridge, wall sit, push-up,
  pike push-up, chair dips, sit-up, plank and mountain climbers. Facing the camera for the rest.
- **Tuning:** all thresholds (angles for rest and effort, depth, posture limits) are in `analysis.py`, one engine per
  exercise in `_make_engine`. If a rep is missed or counted too easily, change the numbers there. `pytest -q` replays
  simulated movement for every exercise, so you can check a change did not break another exercise.
- **Phones need HTTPS.** Browsers block the camera on plain http, except on localhost.
- **Hosting:** if video connects locally but not once deployed, add the two Cloudflare TURN secrets (see *Put it online*).
- Install: `pip install -r requirements.txt`.
- **Voice coach:** while the camera runs, the browser speaks rep numbers, hold time, form cues and "Set done". Turn it off with Voice coach in Settings. The sound comes from the device running the browser.

## Pages and navigation

After login the user lands on **Overview**. The left sidebar is navigation only:

| Menu item | File | What it shows |
|---|---|---|
| Overview | `pages/Overview.py` | Today's plan, days trained, streak, totals, this week, 12-week activity grid (sets per day), weekly progress and best set per exercise, full session history |
| Live workout | `pages/Live_workout.py` | Camera, session timer and Start/Pause/End, live stats, session setup, today's plan shortcuts |
| Workout plan | `pages/Workout_plan.py` | Six editable starter plans and a day-by-day editor |
| Settings | `pages/Settings.py` | Camera, overlay and voice switches, session defaults, account |
| Log out | sidebar button | Ends any open session and returns to login |

- **Reps and hold time** are always totalled separately, and average form counts every set equally.
- A **training day** is a calendar day with at least one logged set. Streak and "days trained" use that rule (`stats.py`).
- The plan lives in the new `plan_items` table (migration v3, applied automatically on first start). Starter plans are defined in `plans.py`; add your own there.
- Change where users land after login with `HOME_PAGE` in `app.py`.


## Exercises and plans by level

- **15 home exercises** in four groups (Legs, Upper body, Core, Cardio) are defined in `sessions.py` (`_LIBRARY`). Add one line there to add an exercise: group, unit, calories per rep, default amount and a how-to cue. It then appears in the exercise picker, the plan editor and the Exercise library.
- **Timed holds** (Plank, Wall sit) are stored in seconds. The sets table keeps the number in the `reps` column, and the app shows it as "sec".
- **Six starter plans**, two per level (Beginner, Intermediate, Advanced), are in `plans.py` (`STARTERS`). Each one is a full week you can edit after choosing it.
- **Camera counting** works for all 15 exercises (see the camera section above).
- "Overhead press" needed weights and was removed. Existing plans and saved setups that used it are switched to "Pike push-up" automatically (migration v4). Old history keeps its record.
