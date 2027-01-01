"""Remembered sidebar setup (exercise, targets, camera / voice / overlay switches) per user."""
import time

import db

DEFAULTS = {
    "exercise": "Squat",
    "target_reps": 12,
    "target_sets": 3,
    "camera_on": True,
    "voice_on": True,
    "overlay_on": True,
}
_BOOLS = ("camera_on", "voice_on", "overlay_on")


def load(username: str) -> dict:
    """Saved setup for this user, or the defaults if they have not saved one yet."""
    rows = db.query("SELECT * FROM user_settings WHERE username = %s", (username,))
    if not rows:
        return dict(DEFAULTS)
    row = rows[0]
    out = {key: row[key] for key in DEFAULTS}
    for key in _BOOLS:
        out[key] = bool(out[key])
    return out


def save(username: str, **values) -> None:
    """Save (insert or update) the given settings. Unknown keys are ignored."""
    merged = load(username)
    merged.update({k: v for k, v in values.items() if k in DEFAULTS})
    with db.transaction() as conn:
        conn.execute(
            """INSERT INTO user_settings
                   (username, exercise, target_reps, target_sets, camera_on, voice_on, overlay_on, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT(username) DO UPDATE SET
                   exercise = excluded.exercise, target_reps = excluded.target_reps,
                   target_sets = excluded.target_sets, camera_on = excluded.camera_on,
                   voice_on = excluded.voice_on, overlay_on = excluded.overlay_on,
                   updated_at = excluded.updated_at""",
            (
                username, merged["exercise"], int(merged["target_reps"]), int(merged["target_sets"]),
                int(bool(merged["camera_on"])), int(bool(merged["voice_on"])), int(bool(merged["overlay_on"])),
                time.time(),
            ),
        )
