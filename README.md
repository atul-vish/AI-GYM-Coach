<div align="center">

# AI Gym Coach

A home workout coach that watches you through your webcam, counts your reps and tells you when your form slips.

[![Live demo](https://img.shields.io/badge/Live_demo-Streamlit-FF4B4B?logo=streamlit&logoColor=white)](https://ai-gym-trainee.streamlit.app/)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![MediaPipe](https://img.shields.io/badge/Pose-MediaPipe-0097A7)
![Postgres on Neon](https://img.shields.io/badge/Postgres-Neon-4169E1?logo=postgresql&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[Live demo](https://ai-gym-trainee.streamlit.app/) · [Quick start](#quick-start) · [How it works](#how-it-works) · [Deployment](#deployment) · [Development](#development)

<img src="docs/images/login.webp" alt="Sign-in screen with an animated squat preview showing knee angle and rep count" width="900">

</div>

## What it does

You pick an exercise, stand where the webcam can see you, and start. The app draws a skeleton over your video and counts out loud. If you cut a squat short it says "Go deeper". When you hit your target, the set is saved and you can rest.

It knows 15 exercises. None of them need gym equipment, though chair dips do need a sturdy chair and a wall sit needs a wall.

I didn't train a model for this. Google's MediaPipe finds 33 points on your body in each frame, and everything after that is plain geometry: joint angles, body ratios and how long a rep took. When the count is wrong, there is a number in `analysis.py` you can go and look at.

Around the camera there's a normal training app:

- Six starter plans, from beginner to advanced. You can edit any day.
- An overview page with your streak, a 12-week activity grid, weekly totals, best sets and past sessions.
- A practice mode: if you haven't started a session, it counts but doesn't save.
- Accounts with email sign-in and password reset.
- A light and a dark theme.

| Overview | Workout plan |
|---|---|
| ![Overview page with today's plan, this week, activity grid and weekly progress](docs/images/overview.webp) | ![Workout plan page with starter plans and a day-by-day editor](docs/images/plan.webp) |

<sub>The numbers in these screenshots are made-up sample data.</sub>

## Exercises

| Group | Exercises |
|---|---|
| Legs | Squat, Lunge, Glute bridge, Wall sit (hold) |
| Upper body | Push-up, Chair dips, Pike push-up |
| Core | Plank (hold), Sit-up, Mountain climbers, Bicycle crunch |
| Cardio | Jumping jacks, High knees, Burpees, Skater jumps |

Stand 2 to 3 metres back so your whole body is in the picture. Face the camera for bicycle crunches and the four cardio moves, and turn side-on for everything else. If reps go missing, check this first.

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

### Counting reps

There are four kinds of counter, and each exercise uses one:

| Counter | Exercises | What it looks for |
|---|---|---|
| `CycleEngine` | Squat, Push-up, Sit-up, Burpees and five others | An angle or body ratio that goes from rest to effort and back |
| `AltEngine` | High knees, Mountain climbers, Bicycle crunch | Each knee or elbow passing a threshold, one side at a time |
| `SwayEngine` | Skater jumps | Hips moving far enough to the other side |
| `HoldEngine` | Plank, Wall sit | A correct pose. A timer runs for as long as you hold it |

Bending your knees in front of the camera shouldn't count as a sit-up, so some exercises have extra checks. Sit-ups only count if you start lying down. Chair dips only count if your hands stay put. And if an exercise needs your feet in view and they aren't, the app says so and stops counting until it can see them.

### Scoring form

For most exercises, a rep starts at 100 and loses points:

- up to 25 if you don't go deep enough
- up to 40 for posture, such as leaning too far forward in a squat
- 10 for rushing a strength rep in under 0.6 seconds

Holds, skater jumps and the alternating moves are scored a little differently, against their own ideal position. Treat the score as a nudge. I chose the thresholds by hand and haven't measured them against labelled video.

### Why it's built this way

`analysis.py` knows nothing about Streamlit or the database. That means the tests can feed it simulated body points and check every exercise without anyone doing push-ups in front of a laptop.

The database is on the internet, so a save can be slow. Sets are saved on a background thread to keep the video moving. If the pose model can't keep up, the app drops frames, because a correction that arrives two seconds late is useless.

Webcams also change frame rate when they feel like it. The smoothing goes by elapsed time, so a slow camera doesn't flatten a fast rep.

## Built with

Streamlit for the pages, streamlit-webrtc and OpenCV for the video, and MediaPipe Pose Landmarker (the lite model) for the body points. Data is in Postgres on Neon, and Neon Auth handles sign-in. The voice is the one built into your browser.

## Quick start

If you only want to try it, use the [live demo](https://ai-gym-trainee.streamlit.app/). To run it yourself you need a webcam, Python 3.13 (the version I test with) and a [Neon](https://neon.com) project with Auth turned on.

### 1. Install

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

### 2. Add your Neon details

Create `.streamlit/secrets.toml`. It will hold your database password, so never commit it. Git already ignores it.

```toml
DATABASE_URL = "postgresql://..."
NEON_AUTH_BASE_URL = "https://..."
```

Both come from the Neon console. For the first, press *Connect* and leave *Connection pooling* on. The second is the Auth URL under *Settings*, then *Better Auth*. Leave *Allow Localhost* on there, even for a hosted app, because that's how the server identifies itself.

### 3. Run it

```bash
streamlit run app.py
```

Open http://localhost:8501 and sign up. The app creates its own tables the first time, and the pose model is already in the repo.

### 4. Train

Go to *Live workout*, press *Start camera* and allow access. Press *Start session* when you want sets to be saved.

## Settings

| Setting | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | Yes | Neon Postgres connection string |
| `NEON_AUTH_BASE_URL` | Yes | Neon Auth address |
| `TZ` | When hosted | Your time zone, such as `IST-5:30`. Without it, "today" follows the server's clock |
| `CLOUDFLARE_TURN_KEY_ID` | When hosted | Camera relay key |
| `CLOUDFLARE_TURN_KEY_API_TOKEN` | When hosted | Camera relay token |
| `GYM_REP_LOG` | No | Set to `1` to record body point numbers for debugging |

Put these in `.streamlit/secrets.toml` or in environment variables. `GYM_REP_LOG` has to be an environment variable. One thing to watch: if a value is set in both places, `streamlit run` uses the file and the scripts use the environment.

## Deployment

The live demo is on Streamlit Community Cloud. To host your own:

1. Push your copy to GitHub and sign in at [share.streamlit.io](https://share.streamlit.io).
2. Create an app from the repository with branch `main` and main file `app.py`.
3. In *Advanced settings*, choose Python 3.13 and paste in the settings above as secrets.

The camera is the part most likely to give you trouble. A hosted server usually can't be reached directly from your browser, so the video needs a TURN relay. Cloudflare has one: in its dashboard open *Realtime*, then *TURN Server*, and create a key. If you skip this, the camera may work on some networks and not on others.

Password reset emails go through Neon's shared sender, which has low limits. Add your own SMTP server in Neon if you expect more than a few users.

## Development

### Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

You don't need a camera or a Neon account for the tests. They start a temporary Postgres on your computer and never touch your real data.

### Where things are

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

Careful: these run against whatever `DATABASE_URL` points to, which may be your real data.

| Command | What it does |
|---|---|
| `python scripts/db_tool.py status` | Shows the server, schema version and row counts |
| `python scripts/db_tool.py backup` | Writes every app table to JSON in `data/backups/` |
| `python scripts/db_tool.py seed` | Adds `demo_user` with sample sessions |
| `python scripts/db_tool.py link NAME` | Gives an existing name without an account an email and password |
| `python scripts/db_tool.py import` | Copies an old SQLite `data/gym.db` into an empty database |
| `python scripts/db_tool.py reset --yes` | **Deletes every training profile and its history** |

To change the tables, add a script to the end of `MIGRATIONS` in `db.py`. It runs by itself the next time the app starts. Don't edit the old ones, since they won't run again.

### Adding an exercise

1. Add it to `_LIBRARY` in `sessions.py`.
2. Give it an engine in `_make_engine` in `analysis.py`, and add it to `_is_hold` if it is timed.
3. Add it to `_SIDE_ON` in `ui/video.py` if it is filmed from the side.
4. Add a simulated-movement test in `tests/test_pose.py`.

## When something goes wrong

| Problem | Try this |
|---|---|
| Reps aren't counted | Check where you're standing first. If that's fine, start the app with `GYM_REP_LOG=1`, do a few reps, then run `python scripts/replay_log.py` to see what the counter saw |
| The camera works locally but not online | Add both Cloudflare settings |
| Your phone blocks the camera | Open the app over HTTPS. Browsers only allow plain HTTP on localhost |
| It says "Pose model needed" | Run `python scripts/get_model.py` |
| An old name can't sign in | Run `python scripts/db_tool.py link NAME` |

## Your video and data

The app never saves your video. But pose detection happens on the server, so if you use a hosted copy, your camera stream does leave your computer. Run it locally if you don't want that.

Neon Auth keeps the emails and passwords. The app's own tables hold your training name, plan, preferences and workout history. Five wrong passwords or codes lock an email for a minute. Sign-ups and reset emails are limited too: five per email in 15 minutes, and 20 an hour for everyone together.

## What it can't do yet

- It follows one person at a time, and poor light or a bad camera angle will throw it off.
- I don't have an accuracy figure for the rep counts.
- It doesn't check that the email you sign up with is yours.
- Calories are a rough guess per rep.

It also isn't a physio. If an exercise hurts, stop.

## Contributing

Bug reports and pull requests are welcome. If you change how something is counted or scored, add a test for it and run `pytest -q`, because several exercises share the same code.

## License

[MIT](LICENSE). Made by [Atul Vishwakarma](https://github.com/atul-vish).
