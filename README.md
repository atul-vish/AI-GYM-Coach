<div align="center">

# AI Gym Coach

**A real-time home-workout coach that runs in the browser. It watches you through your webcam, counts your reps, scores your form and talks you through each set.**

[![Live demo](https://img.shields.io/badge/Live_demo-Streamlit-FF4B4B?logo=streamlit&logoColor=white)](https://ai-gym-trainee.streamlit.app/)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![MediaPipe](https://img.shields.io/badge/Pose-MediaPipe-0097A7)
![Postgres on Neon](https://img.shields.io/badge/Postgres-Neon-4169E1?logo=postgresql&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[Live demo](https://ai-gym-trainee.streamlit.app/) · [Quick start](#quick-start) · [How it works](#how-it-works) · [Deployment](#deployment) · [Development](#development)

<img src="docs/images/login.webp" alt="Sign-in screen with an animated squat preview showing knee angle and rep count" width="900">

</div>

## Overview

AI Gym Coach needs a webcam and some floor space. Video streams from the browser to a Python worker, where a pretrained MediaPipe model finds 33 body points per frame. Exercise-specific rules then turn those points into reps, hold time, a 0 to 100 form score and a coaching cue. Finished sets are saved to Postgres, so your plan, streak and progress are there next time you sign in.

No model is trained in this repository. Counting and scoring are explicit geometry (joint angles, body ratios and timing), which keeps every decision explainable, tunable and testable without a camera.

## Features

- **Rep counting for 15 exercises**, including timed holds for Plank and Wall sit.
- **Form scoring** from depth, posture and tempo, with cues such as "Chest up" or "Lower your hips".
- **Voice coach** that speaks reps, hold time and corrections using the browser's own speech engine.
- **Automatic logging.** A set saves itself when it reaches its target, and an unfinished set is kept if you end early.
- **Practice mode.** With no session running, the camera counts but saves nothing.
- **Weekly plans.** Six starter plans over three levels, each editable day by day.
- **Progress dashboard** with streaks, a 12-week activity grid, weekly volume, best sets and session history.
- **Accounts** with email and password sign-in and emailed reset codes, through Neon Auth.
- **Light and dark themes.**

| Overview | Workout plan |
|---|---|
| ![Overview page with today's plan, this week, activity grid and weekly progress](docs/images/overview.webp) | ![Workout plan page with starter plans and a day-by-day editor](docs/images/plan.webp) |

<sub>Screenshots use generated sample data.</sub>

## Supported exercises

| Group | Exercises |
|---|---|
| Legs | Squat, Lunge, Glute bridge, Wall sit (hold) |
| Upper body | Push-up, Chair dips, Pike push-up |
| Core | Plank (hold), Sit-up, Mountain climbers, Bicycle crunch |
| Cardio | Jumping jacks, High knees, Burpees, Skater jumps |

**Camera position:** keep your whole body in view, 2 to 3 metres away. Face the camera for Bicycle crunch and all four cardio exercises. Stand or lie side-on for everything else.

## How it works

```mermaid
flowchart LR
    Cam["Browser camera"] -->|WebRTC| Recv["Video worker<br/>ui/video.py"]
    Recv --> Pose["MediaPipe pose<br/>33 body points"]
    Pose --> Rules["Exercise engine<br/>analysis.py"]
    Rules --> Overlay["Skeleton, count,<br/>form and cue"]
    Overlay -->|WebRTC| Screen["Browser video"]
    Rules --> Coach["Voice coach<br/>coach.py"]
    Coach --> Speech["Browser speech"]
    Rules -->|finished set| Queue["Background save"]
    Queue --> DB[("Postgres<br/>on Neon")]
    DB --> Pages["Dashboard, plan<br/>and history"]
```

### Counting

Each exercise is assigned one of four small engines:

| Engine | Used for | A rep counts when |
|---|---|---|
| `CycleEngine` | Squat, Push-up, Sit-up, Burpees and similar | An angle or body ratio goes from rest to effort and back |
| `AltEngine` | High knees, Mountain climbers, Bicycle crunch | One side passes its threshold, then resets |
| `SwayEngine` | Skater jumps | The hips move far enough to a new side |
| `HoldEngine` | Plank, Wall sit | No reps: a timer runs while the pose is correct |

Guards reject lookalike movements. For example, Sit-ups require you to be lying down, and Chair dips require your hands to stay planted. If a needed joint is out of view, the app names it instead of guessing.

### Form score

For exercises that go from rest to effort and back, each rep starts at 100 and loses points for:

- **Depth:** up to 25 for stopping short of the ideal position.
- **Posture:** up to 40, for example for leaning too far or sagging hips.
- **Tempo:** 10 when a strength rep takes less than 0.6 seconds.

The other engines score against their own ideal position. The score is a coaching heuristic, not a clinical measurement.

### Design decisions

| Decision | Reason |
|---|---|
| Rules on top of a pretrained pose model | No labelled dataset is needed, and a wrong count can be traced to a specific threshold |
| `analysis.py` has no Streamlit or database dependency | Every exercise can be tested with simulated body points |
| Sets are saved on a background thread | A slow network cannot freeze the video |
| Frames are dropped when analysis falls behind | Feedback stays current instead of lagging |
| Smoothing depends on elapsed time, not frame count | Behaviour stays consistent when the camera's frame rate changes |
| One module owns the database | Pooling, caching, transactions and migrations live in `db.py` only |

## Tech stack

| Layer | Technology |
|---|---|
| Interface | Streamlit |
| Video | streamlit-webrtc, OpenCV |
| Pose estimation | MediaPipe Pose Landmarker (lite) |
| Data | Neon Postgres, psycopg 3 |
| Accounts | Neon Auth |
| Testing | pytest with a throwaway local Postgres |

## Quick start

You need Python 3.13 (the version this project is tested on), a webcam, and a [Neon](https://neon.com) project with Auth turned on.

**1. Get the code and install it**

```bash
git clone https://github.com/atul-vish/AI-GYM-Coach.git
cd AI-GYM-Coach
python -m venv .venv
```

Activate the environment with `.venv\Scripts\activate` on Windows or `source .venv/bin/activate` on macOS and Linux, then:

```bash
pip install -r requirements.txt
```

On Linux, also install the system libraries listed in [`packages.txt`](packages.txt).

**2. Add your settings**

Create `.streamlit/secrets.toml`. Git ignores this file, and it must never be committed.

```toml
DATABASE_URL = "postgresql://..."
NEON_AUTH_BASE_URL = "https://..."
```

- `DATABASE_URL`: in the Neon console press **Connect** and keep **Connection pooling** on.
- `NEON_AUTH_BASE_URL`: the Auth URL in the Neon console under **Settings**, then **Better Auth**. Keep **Allow Localhost** on there, including for a hosted app.

**3. Run it**

```bash
streamlit run app.py
```

Open http://localhost:8501 and choose **Sign up**. Tables are created on first use, and the pose model is already in `models/`.

**4. Train**

Open **Live workout**, press **Start camera**, allow access, then press **Start session**.

## Configuration

| Setting | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | Yes | Neon Postgres connection string |
| `NEON_AUTH_BASE_URL` | Yes | Neon Auth address |
| `TZ` | When hosted | Your time zone, so "today" and streaks are right, for example `IST-5:30` |
| `CLOUDFLARE_TURN_KEY_ID` | When hosted | Camera relay key |
| `CLOUDFLARE_TURN_KEY_API_TOKEN` | When hosted | Camera relay token |
| `GYM_REP_LOG` | No | Set to `1` to record body point numbers for debugging |

Settings can come from environment variables or `.streamlit/secrets.toml`. Set `GYM_REP_LOG` as an environment variable. If a value is in both places, the secrets file wins under `streamlit run`, and the environment wins in scripts.

## Deployment

The live demo runs on Streamlit Community Cloud:

1. Push your copy to GitHub and sign in at [share.streamlit.io](https://share.streamlit.io).
2. Create an app from the repository with branch `main` and main file `app.py`.
3. Under **Advanced settings**, choose Python 3.13 and paste the settings above as secrets.

A hosted camera usually needs a TURN relay, because the browser cannot reach the server directly. In the Cloudflare dashboard, open **Realtime**, then **TURN Server**, and create a key. Without it the app falls back to STUN, which fails on many networks.

Neon's shared email sender has low limits. For more than a few users, add your own SMTP server in the Neon Auth settings.

## Development

### Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

Tests need no camera, pose model or Neon account. They start a temporary local Postgres and use simulated movement for every exercise.

### Project structure

```text
app.py              Entry point and sign-in
analysis.py         Pose estimation, rep counting, form scoring
coach.py            Chooses what the voice coach says
auth.py             Neon Auth sign-in, sign-up and reset
db.py               Connection pool, cache, migrations
sessions.py         Exercise library, sessions and sets
plans.py            Starter plans and weekly plan
stats.py            Streaks, weekly totals, best sets
prefs.py            Saved user settings
replog.py           Optional rep debug log
pages/              Overview, Live workout, Workout plan, Settings
ui/                 Video worker, live panel, sidebar, theme
scripts/            Database, model and debugging tools
tests/              Test suite
```

### Database tool

These commands act on the database in `DATABASE_URL`.

| Command | What it does |
|---|---|
| `python scripts/db_tool.py status` | Shows the server, schema version and row counts |
| `python scripts/db_tool.py backup` | Writes every app table to JSON in `data/backups/` |
| `python scripts/db_tool.py seed` | Adds `demo_user` with sample sessions |
| `python scripts/db_tool.py link NAME` | Gives an existing name without an account an email and password |
| `python scripts/db_tool.py import` | Copies an old SQLite `data/gym.db` into an empty database |
| `python scripts/db_tool.py reset --yes` | **Deletes every training profile and its history** |

To change the schema, append a script to `MIGRATIONS` in `db.py` and never edit an existing one. New scripts run automatically at the next start.

### Adding an exercise

1. Add it to `_LIBRARY` in `sessions.py`.
2. Give it an engine in `_make_engine` in `analysis.py`, and add it to `_is_hold` if it is timed.
3. Add it to `_SIDE_ON` in `ui/video.py` if it is filmed from the side.
4. Add a simulated-movement test in `tests/test_pose.py`.

## Troubleshooting

| Problem | Try this |
|---|---|
| Reps are not counted | Check the camera position above. Then start the app with `GYM_REP_LOG=1`, train, and run `python scripts/replay_log.py` |
| Camera works locally but not when hosted | Add both Cloudflare TURN settings |
| Camera is blocked on a phone | Use HTTPS. Browsers block cameras on plain HTTP, except on localhost |
| "Pose model needed" appears | Run `python scripts/get_model.py` |
| An old name cannot sign in | Run `python scripts/db_tool.py link NAME` |

## Privacy and security

- The app does not save video. Frames are processed in memory on the server running it, which is your own computer when you run it locally.
- The optional debug log stores body point numbers, never images.
- Neon Auth stores emails and passwords. The app's own tables link to an account by its ID.
- After five wrong attempts, sign-in for that email pauses for one minute.

## Limitations

- One person at a time. Accuracy depends on lighting, camera angle and a clear view of the body.
- Thresholds are hand-tuned and have not been benchmarked against a labelled dataset.
- Email addresses are not verified at sign-up.
- Calories are rough per-rep estimates.
- This is a training aid, not medical advice. Stop if an exercise hurts.

## Contributing

Issues and pull requests are welcome. Please run `pytest -q` before opening one, and add a test for any change to counting or scoring.

## License

Released under the [MIT License](LICENSE). Built by [Atul Vishwakarma](https://github.com/atul-vish).
