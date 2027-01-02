"""Live workout controls: timer card, Start/Pause/End, live stats, session setup, today's plan shortcuts."""
import math
import time

import streamlit as st

import plans
import sessions
from auth import current_user
from ui.components import compact, fmt_duration, tiles
from ui.controls import render_target_controls
from ui.state import elapsed, end, pause, save_prefs, start

REST_SECONDS = 45


def _rest_left(sid: int | None) -> int:
    """Seconds of rest left after the newest saved set."""
    sets = sessions.session_sets(current_user(), sid) if sid is not None else []
    return max(0, math.ceil(sets[-1]["created_at"] + REST_SECONDS - time.time())) if sets else 0


def _live_card() -> bool:
    """Status chip, timer and progress. Returns True once all sets of this exercise are done."""
    s = st.session_state
    if s.running:
        status, cls = "Live", "live"
    elif s.sid is not None:
        status, cls = "Paused", "paused"
    else:
        status, cls = "Ready", "idle"
    t = sessions.exercise_progress(current_user(), s.sid, s.exercise)
    goal = max(s.target_reps * s.target_sets, 1)
    proc = s.get("cam_proc")
    in_progress = proc.set_count() if proc and s.sid is not None else 0
    done = t["amount"] + in_progress
    pct = min(100, round(100 * done / goal))
    all_done = t["sets"] >= s.target_sets
    set_label = "All sets done" if all_done else f"Set {t['sets'] + 1} of {s.target_sets}"
    rest = _rest_left(s.sid) if s.running and not all_done and not in_progress else 0  # counting goes on while resting
    st.markdown(
        compact(
            f"""
            <div class="sb-live {cls}">
              <div class="sb-live-top"><span class="sb-chip {cls}"><i></i>{status}</span>
                <span class="sb-set">{set_label}</span></div>
              <div class="sb-timer">{fmt_duration(elapsed())}</div>
              <div class="sb-exercise">{s.exercise}</div>
              {f'<div class="sb-rest">Rest {rest}s</div>' if rest else ""}
              <div class="sb-bar" style="--n:{s.target_sets}"><span style="width:{pct}%"></span></div>
              <div class="sb-bar-note">{done} of {goal} {sessions.unit(s.exercise)}</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
    return all_done


def _card_and_next(user: str) -> None:
    """The card, then a shortcut to the next planned exercise. A fragment, so it ticks and the button appears by itself."""
    _redraw_page_if_picked()
    if _live_card() and st.session_state.sid is not None and (it := plans.next_item(user)):
        st.button(f'Next: {it["exercise"]}', type="primary", icon=":material/skip_next:", key="btn_next",
                  on_click=_use_plan_item, args=(it["exercise"], it["target_sets"], it["target_reps"], user))


def _live_stats() -> None:
    """Reps (hold time during a hold), sets, form and calories. A fragment, so it can refresh while the camera saves sets."""
    t = sessions.totals(current_user(), st.session_state.sid)
    hold = sessions.unit(st.session_state.exercise) == "sec"
    st.markdown(
        tiles(
            [
                ("Hold time", fmt_duration(t["seconds"]), "") if hold else ("Reps", t["reps"], ""),
                ("Sets", t["sets"], ""),
                ("Avg form", f"{t['avg_form']:.0f}%" if t["sets"] else "--", "good"),
                ("Calories", f"{t['kcal']:.0f}" if t["sets"] else "--", "hot"),
            ]
        ),
        unsafe_allow_html=True,
    )


def _use_plan_item(exercise: str, sets: int, reps: int, user: str) -> None:
    s = st.session_state
    s.exercise, s.target_sets, s.target_reps = exercise, sets, reps
    save_prefs(user)
    s.plan_picked = True


def _redraw_page_if_picked() -> None:
    """A click in a fragment redraws only that fragment, but the camera gets its exercise from the whole page."""
    if st.session_state.pop("plan_picked", False):
        st.rerun()


def _plan_buttons(user: str) -> None:
    """Today's plan. A fragment, so the set counts follow the camera."""
    _redraw_page_if_picked()
    for i, it in enumerate(plans.today_progress(user)):
        tick = ":material/check_circle:" if it["done"] else ":material/play_circle:"
        st.button(
            f'{it["exercise"]}  {it["target_sets"]} x {it["target_reps"]}{"s" if sessions.unit(it["exercise"]) == "sec" else ""}  ({it["done_sets"]}/{it["target_sets"]} sets)',
            key=f"plan_pick_{i}", icon=tick,
            on_click=_use_plan_item, args=(it["exercise"], it["target_sets"], it["target_reps"], user),
            help="Loads this exercise into the session setup.",
        )


def render_live_panel(user: str) -> None:
    s = st.session_state
    with st.container(key="live_panel"):
        st.fragment(_card_and_next, run_every=1 if s.running else None)(user)

        if s.sid is None:
            st.button("Start session", type="primary", icon=":material/play_arrow:", key="btn_start", on_click=start, args=(user,))
        else:
            c1, c2 = st.columns(2, gap="xsmall")
            with c1:
                if s.running:
                    st.button("Pause", icon=":material/pause:", key="btn_pause", on_click=pause)
                else:
                    st.button("Resume", type="primary", icon=":material/play_arrow:", key="btn_resume", on_click=start, args=(user,))
            with c2:
                st.button("End", icon=":material/stop:", key="btn_end", on_click=end)

        st.markdown('<p class="sb-label">Live stats</p>', unsafe_allow_html=True)
        st.fragment(_live_stats, run_every=1.5 if s.running else None)()

        if plans.today_progress(user):
            st.markdown("<p class=\"sb-label\">Today's plan</p>", unsafe_allow_html=True)
            st.fragment(_plan_buttons, run_every=2 if s.running else None)(user)

        with st.expander("Session setup", expanded=False, icon=":material/tune:"):
            render_target_controls(user)
