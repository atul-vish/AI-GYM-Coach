"""Pose engine tests on simulated bodies (no camera or model needed).

Each helper builds the 33 MediaPipe points for a stick figure at a given joint angle, then
the test replays a movement frame by frame and checks the reps, hold time and form cues.
"""
import math

import numpy as np
import pytest

import analysis as A

FPS = 30


def blank(vis=0.99):
    p = np.zeros((33, 3))
    p[:, 0], p[:, 1], p[:, 2] = 300, 300, vis
    return p


def put(p, left_idx, xy, right_xy=None):
    p[left_idx, :2] = xy
    p[left_idx + 1, :2] = xy if right_xy is None else right_xy


def place(vertex, ref, theta, length):
    """Point `length` from `vertex` such that the angle ref-vertex-point equals theta degrees."""
    v = np.array(ref, float) - np.array(vertex, float)
    base = math.atan2(v[1], v[0])
    a = base - math.radians(theta)
    return np.array(vertex, float) + length * np.array([math.cos(a), math.sin(a)])


def wave(lo, hi, cycles, period, start_rest=True, fps=FPS):
    """Values that go hi -> lo -> hi (cosine eased) `cycles` times, `period` seconds each, plus a short rest."""
    n = int(period * fps)
    out = [hi] * (fps // 3)
    for _ in range(cycles):
        out += [lo + (hi - lo) * (0.5 + 0.5 * math.cos(2 * math.pi * i / n)) for i in range(n)]
    return out + [hi] * (fps // 3)


def squat(theta):
    p = blank()
    ankle, knee = (0, 0), (0, -100)
    hip = place(knee, ankle, theta, 100)
    sh = hip + np.array([0, -110])
    for idx, xy in ((A.L_AN, ankle), (A.L_KN, knee), (A.L_HIP, hip), (A.L_SH, sh)):
        put(p, idx, xy)
    return p


def pushup(theta, sag=0):
    p = blank()
    wrist, elbow = (0, 0), (0, -100)
    sh = place(elbow, wrist, theta, 100)
    hip, ank = sh + np.array([-200, 30 + sag]), sh + np.array([-400, 60])
    for idx, xy in ((A.L_WR, wrist), (A.L_EL, elbow), (A.L_SH, sh), (A.L_HIP, hip), (A.L_AN, ank)):
        put(p, idx, xy)
    return p


def hip_angle_pose(theta):
    p = blank()
    hip, knee = np.array([0, 0.0]), np.array([100, 0.0])
    sh = place(hip, knee, theta, 110)
    for idx, xy in ((A.L_HIP, hip), (A.L_KN, knee), (A.L_SH, sh), (A.L_AN, knee + [0, 100])):
        put(p, idx, xy)
    return p


def situp(theta):
    """Lying on the back with knees bent. theta is the shoulder-hip-knee angle."""
    p = blank()
    hip, knee = np.array([0, 0.0]), np.array([70, -70.0])
    sh = place(hip, knee, theta, 110)
    for idx, xy in ((A.L_HIP, hip), (A.L_KN, knee), (A.L_SH, sh), (A.L_AN, (130, 0))):
        put(p, idx, xy)
    return p


def bridge(theta):
    p = blank()
    hip, sh = np.array([0, 0.0]), np.array([-106, 28.0])
    knee = place(hip, sh, -theta, 100)
    for idx, xy in ((A.L_HIP, hip), (A.L_KN, knee), (A.L_SH, sh), (A.L_AN, knee + [0, 100])):
        put(p, idx, xy)
    return p


def curl(theta):
    """Standing arm bend: the shoulder stays still and the hand moves."""
    p = blank()
    sh, elbow = np.array([0, -200.0]), np.array([0, -100.0])
    wrist = place(elbow, sh, theta, 100)
    for idx, xy in ((A.L_SH, sh), (A.L_EL, elbow), (A.L_WR, wrist), (A.L_HIP, (0, -60)), (A.L_KN, (0, 40)), (A.L_AN, (0, 140))):
        put(p, idx, xy)
    return p


def jack(u):
    p = blank()
    put(p, A.L_SH, (-50, -150), (50, -150))
    put(p, A.L_HIP, (-40, 0), (40, 0))
    wy = 0 + (-350 - 0) * u
    put(p, A.L_WR, (-60 - 40 * u, wy), (60 + 40 * u, wy))
    put(p, A.L_AN, (-30 - 80 * u, 170), (30 + 80 * u, 170))
    return p


def front_body():
    p = blank()
    put(p, A.L_SH, (-50, -150), (50, -150))
    put(p, A.L_HIP, (-40, 0), (40, 0))
    return p


def high_knees_pose(lift_l, lift_r):
    p = front_body()
    put(p, A.L_KN, (-40, -lift_l * 150) if lift_l is not None else (-40, 100), (40, 100))
    p[A.R_KN, :2] = (40, -lift_r * 150) if lift_r is not None else (40, 100)
    return p


def plank_pose(sag=0, knee_x=380, knee2_x=380):
    p = blank()
    put(p, A.L_SH, (0, 0))
    put(p, A.L_HIP, (200, 12 + sag))
    put(p, A.L_AN, (400, 24))
    p[A.L_KN, :2], p[A.R_KN, :2] = (knee_x, 18), (knee2_x, 18)
    return p


def run(exercise, poses, target=0, logging=False):
    an = Analyzer = A.Analyzer()
    an.configure(target, logging)
    res = []
    for i, pose in enumerate(poses):
        res.append(an.update(pose, exercise, i / FPS))
    return an, res


def feedbacks(res):
    return {r.feedback for r in res}


# ---------------------------------------------------------------- cycle moves
def test_squat_counts_deep_reps_with_good_form():
    an, res = run("Squat", [squat(t) for t in wave(85, 175, 3, 2.0)])
    assert res[-1].rep_count == 3
    assert res[-1].form_score >= 90


def test_squat_shallow_rep_is_not_counted_and_cues_depth():
    an, res = run("Squat", [squat(t) for t in wave(135, 175, 3, 2.0)])
    assert res[-1].rep_count == 0
    assert "Go deeper" in feedbacks(res)


def test_squat_too_fast_is_penalised():
    slow = run("Squat", [squat(t) for t in wave(85, 175, 2, 2.0)])[1][-1].form_score
    fast = run("Squat", [squat(t) for t in wave(85, 175, 2, 0.5)])[1][-1]
    assert fast.rep_count == 2 and fast.form_score < slow


def test_pushup_counts_and_penalises_sagging_hips():
    good = run("Push-up", [pushup(t) for t in wave(75, 170, 3, 2.0)])[1][-1]
    assert good.rep_count == 3 and good.form_score >= 85
    bad = run("Push-up", [pushup(t, sag=70) for t in wave(75, 170, 3, 2.0)])[1]
    assert bad[-1].rep_count == 3 and bad[-1].form_score < good.form_score
    assert "Keep your body straight" in feedbacks(bad)


def test_pushup_ignored_when_standing():
    an, res = run("Push-up", [squat(t) for t in wave(85, 175, 2, 2.0)])
    assert res[-1].rep_count == 0 and "Get into push-up position" in feedbacks(res)


@pytest.mark.parametrize("name", ["Chair dips", "Pike push-up"])
def test_elbow_exercises_count(name):
    def pose(t):
        p = pushup(t)
        if name == "Pike push-up":  # hips high above the shoulders
            for idx in (A.L_HIP, A.L_HIP + 1):
                p[idx, :2] = p[A.L_SH, :2] + [-80, -160]
            p[A.L_AN, :2] = p[A.R_AN, :2] = p[A.L_SH, :2] + [-300, 100]
        return p
    an, res = run(name, [pose(t) if name == "Pike push-up" else squat_elbow(t) for t in wave(80, 170, 3, 2.0)])
    assert res[-1].rep_count == 3


def squat_elbow(t):
    p = blank()
    wrist, elbow = (0, 0), (0, -100)
    sh = place(elbow, wrist, t, 100)
    for idx, xy in ((A.L_WR, wrist), (A.L_EL, elbow), (A.L_SH, sh), (A.L_HIP, sh + [0, 150]), (A.L_AN, sh + [0, 300])):
        put(p, idx, xy)
    return p


def test_situp_and_glute_bridge_count():
    an, res = run("Sit-up", [situp(t) for t in wave(60, 140, 4, 2.0)])
    assert res[-1].rep_count == 4
    # glute bridge: hips down = small angle, hips up = large angle
    an, res = run("Glute bridge", [bridge(t) for t in reversed_wave(125, 175, 3, 2.0)])
    assert res[-1].rep_count == 3


def reversed_wave(rest, peak, cycles, period):
    return [rest + peak - v for v in wave(rest, peak, cycles, period)]


def test_lunge_counts_the_bent_leg():
    def pose(t):
        p = squat(t)
        for idx, xy in ((A.R_AN, (-60, 0)), (A.R_KN, (-60, -100)), (A.R_HIP, (-60, -200))):
            p[idx, :2] = xy  # the other leg stays straight
        return p
    an, res = run("Lunge", [pose(t) for t in wave(85, 175, 3, 2.0)])
    assert res[-1].rep_count == 3


def test_jumping_jacks_count():
    an, res = run("Jumping jacks", [jack(u) for u in reversed_wave(0.0, 1.0, 5, 1.0)])
    assert res[-1].rep_count == 5


def test_burpees_count():
    def pose(v):  # v = 1 standing ... 0.1 flat on the floor
        p = blank()
        put(p, A.L_SH, (-170 * (1 - v), -170 * v - 20), (-170 * (1 - v), -170 * v - 20))
        put(p, A.L_AN, (0, 0))
        put(p, A.L_HIP, (-85 * (1 - v), -85 * v - 10))
        return p
    an, res = run("Burpees", [pose(v) for v in wave(0.1, 1.0, 3, 3.0)])
    assert res[-1].rep_count == 3


# ---------------------------------------------------------------- alternating moves
def test_high_knees_count_each_leg():
    seq = []
    for side in ("L", "R") * 3:
        for lift in list(np.linspace(-0.6, 0.15, 8)) + list(np.linspace(0.15, -0.6, 8)):
            seq.append(high_knees_pose(lift if side == "L" else None, lift if side == "R" else None))
    an, res = run("High knees", seq)
    assert res[-1].rep_count == 6


def test_mountain_climbers_count_each_leg_and_need_plank():
    seq = []
    for side in ("L", "R") * 3:
        for x in list(np.linspace(380, 240, 6)) + list(np.linspace(240, 380, 6)):
            seq.append(plank_pose(knee_x=x if side == "L" else 380, knee2_x=x if side == "R" else 380))
    an, res = run("Mountain climbers", seq)
    assert res[-1].rep_count == 6
    an, res = run("Mountain climbers", [squat(150)] * 30)
    assert res[-1].rep_count == 0 and "Get into plank position" in feedbacks(res)


def test_bicycle_crunch_counts_alternating_sides():
    def pose(a, b):  # a, b = 1 when that elbow touches the opposite knee
        p = blank()
        put(p, A.L_SH, (-50, 0), (50, 0))
        put(p, A.L_HIP, (-40, 150), (40, 150))
        far_e, far_k = 100, 220
        p[A.L_EL, :2] = (-40 + 50 * a, 90 if a else 20)
        p[A.R_EL, :2] = (40 - 50 * b, 90 if b else 20)
        p[A.R_KN, :2] = (-10, 100) if a else (40, far_k)
        p[A.L_KN, :2] = (10, 100) if b else (-40, far_k)
        return p
    seq = []
    for k in range(6):
        for _ in range(10):
            seq.append(pose(k % 2 == 0, k % 2 == 1))
        for _ in range(8):
            seq.append(pose(0, 0))
    an, res = run("Bicycle crunch", seq)
    assert res[-1].rep_count == 6


def test_skater_jumps_count_each_hop():
    def pose(x):
        p = blank()
        put(p, A.L_SH, (x - 50, -150), (x + 50, -150))
        put(p, A.L_HIP, (x - 40, 0), (x + 40, 0))
        return p
    seq = [pose(0)] * 15   # start standing in the middle
    for k in range(6):
        seq += [pose(150 if k % 2 == 0 else -150)] * 12 + [pose(0)] * 3
    an, res = run("Skater jumps", seq)
    assert res[-1].rep_count == 6


# ---------------------------------------------------------------- holds
def test_plank_times_correct_hold_only():
    an, res = run("Plank", [plank_pose()] * (FPS * 10))
    assert 9.5 <= res[-1].hold_seconds <= 10.1 and res[-1].unit == "sec"
    an, res = run("Plank", [plank_pose(sag=60)] * (FPS * 4))
    assert "Lift your hips" in feedbacks(res)
    an, res = run("Plank", [squat(175)] * (FPS * 4))
    assert res[-1].hold_seconds == 0 and "Get into plank position" in feedbacks(res)


def test_wall_sit_times_only_at_ninety_degrees():
    an, res = run("Wall sit", [squat(90)] * (FPS * 5))
    assert res[-1].hold_seconds >= 4.5
    an, res = run("Wall sit", [squat(150)] * (FPS * 5))
    assert res[-1].hold_seconds == 0 and "Slide lower, thighs level" in feedbacks(res)


# ---------------------------------------------------------------- sets, tracking, resets
def test_set_completes_at_target_and_resets():
    an, res = run("Squat", [squat(t) for t in wave(85, 175, 7, 2.0)], target=3, logging=True)
    done = [r.completed for r in res if r.completed]
    assert [(d.reps, d.seconds) for d in done] == [(3, 0.0), (3, 0.0)]
    assert all(d.form >= 85 for d in done)
    assert res[-1].rep_count == 1   # the 7th rep starts a new set


def test_hold_set_completes_at_target_seconds():
    an, res = run("Plank", [plank_pose()] * (FPS * 12), target=5, logging=True)
    done = [r.completed for r in res if r.completed]
    assert len(done) == 2 and done[0].seconds == 5.0 and done[0].reps == 0 and done[0].form >= 85


def test_practice_mode_never_completes_a_set():
    an, res = run("Squat", [squat(t) for t in wave(85, 175, 5, 2.0)], target=3, logging=False)
    assert not any(r.completed for r in res) and res[-1].rep_count == 5


def test_partial_set_is_returned_once():
    an, res = run("Squat", [squat(t) for t in wave(85, 175, 2, 2.0)], target=5, logging=True)
    part = an.partial()
    assert part.reps == 2 and an.partial() is None
    an, res = run("Plank", [plank_pose()] * (FPS * 3))
    assert an.partial() is None   # under 5 seconds is not worth saving


def test_lost_tracking_does_not_count_and_hints():
    poses = [squat(t) for t in wave(85, 175, 2, 2.0)]
    hidden = []
    for p in poses:
        q = p.copy()
        q[:, 2] = 0.1
        hidden.append(q)
    an, res = run("Squat", hidden)
    assert res[-1].rep_count == 0 and not res[-1].tracking and A.FRAME_HINT in feedbacks(res)
    an, res = run("Squat", [None] * 5)
    assert "No one in view" in res[-1].feedback


def test_changing_exercise_resets_the_count():
    an = A.Analyzer()
    for i, t in enumerate(wave(85, 175, 2, 2.0)):
        r = an.update(squat(t), "Squat", i / FPS)
    assert r.rep_count == 2
    r = an.update(squat(175), "Lunge", 100.0)
    assert r.rep_count == 0


def test_every_exercise_has_an_engine():
    import sessions
    for name in sessions.EXERCISES:
        assert A._make_engine(name) is not None


# ---------------------------------------------------------------- say what cannot be seen
def hide(p, *left, one_side=False, vis=0.1):
    q = p.copy()
    for i in left:
        q[[i] if one_side else [i, i + 1], 2] = vis
    return q


FEET = "I can't see your feet. Step back or tilt the camera down"


@pytest.mark.parametrize("exercise, hidden, said", [
    ("Squat", (A.L_AN,), FEET),
    ("Squat", (A.L_AN, A.L_KN), FEET),
    ("Squat", (A.L_KN,), "I can't see your knees. Step back or tilt the camera down"),
    ("Push-up", (A.L_WR,), "I can't see your hands. Step back a little"),
    ("Skater jumps", (A.L_HIP,), "I can't see your hips. Step back a little"),
    ("Squat", (A.L_HIP, A.L_KN, A.L_AN), A.FRAME_HINT),
    ("Jumping jacks", (A.L_SH, A.L_WR, A.L_AN), A.FRAME_HINT),
])
def test_names_the_missing_body_part(exercise, hidden, said):
    an, res = run(exercise, [hide(squat(175), *hidden)] * 3)
    assert not res[-1].tracking and res[-1].feedback == said


def test_one_hidden_side_is_enough_for_a_squat():
    an, res = run("Squat", [hide(squat(t), A.L_HIP, A.L_KN, A.L_AN, one_side=True) for t in wave(85, 175, 2, 2.0)])
    assert res[-1].rep_count == 2


# ---------------------------------------------------------------- the wrong movement does not count
@pytest.mark.parametrize("exercise, moves", [
    ("Sit-up", [squat(t) for t in wave(70, 175, 3, 2.0)]),
    ("Glute bridge", [squat(t) for t in wave(70, 175, 3, 2.0)]),
    ("Chair dips", [curl(t) for t in wave(40, 170, 3, 2.0)]),
    ("Pike push-up", [curl(t) for t in wave(40, 170, 3, 2.0)]),
])
def test_wrong_movement_is_not_counted(exercise, moves):
    an, res = run(exercise, moves)
    assert res[-1].rep_count == 0


def test_lying_flat_is_not_a_plank():
    flat = blank()
    for i, x in ((A.L_SH, 0), (A.L_EL, 40), (A.L_WR, 80), (A.L_HIP, 200), (A.L_KN, 300), (A.L_AN, 400)):
        put(flat, i, (x, 300))
    an, res = run("Plank", [flat] * (FPS * 4))
    assert res[-1].hold_seconds == 0 and "Push up onto your forearms" in feedbacks(res)


# ---------------------------------------------------------------- slow video
@pytest.mark.parametrize("fps", [5, 7, 10, 30])
def test_fast_squats_count_on_slow_video(fps):
    an = A.Analyzer()
    for i, theta in enumerate(wave(85, 175, 6, 0.7 if fps > 5 else 1.0, fps=fps)):
        res = an.update(squat(theta), "Squat", i / fps)
    assert res.rep_count == 6


def test_glute_bridge_counts_when_the_hips_rise_steeply():
    """In a real bridge the torso tilts as the hips go up, unlike the simple figure above."""
    def pose(tilt):  # torso angle from the floor, 0 = lying flat
        p = blank()
        sh = np.array([0, 0.0])
        hip = sh + 110 * np.array([math.cos(math.radians(tilt)), -math.sin(math.radians(tilt))])
        knee, ankle = np.array([190, -80.0]), np.array([210, 0.0])
        for idx, xy in ((A.L_SH, sh), (A.L_HIP, hip), (A.L_KN, knee), (A.L_AN, ankle)):
            put(p, idx, xy)
        return p
    an, res = run("Glute bridge", [pose(t) for t in reversed_wave(0.0, 45.0, 3, 2.0)])
    assert res[-1].rep_count == 3
