"""Live workout controls: timer card, Start/Pause/End, live stats, session setup, today's plan shortcuts."""
import streamlit as st

import plans
import sessions
from ui.components import compact, fmt_duration, tiles
from ui.controls import render_target_controls
from ui.state import elapsed, end, pause, save_prefs, start


def _live_card() -> None:
    """Status chip, timer and progress. Runs as a fragment so only this card ticks every second."""
    s = st.session_state
    if s.running:
        status, cls = "Live", "live"
    elif s.sid is not None:
        status, cls = "Paused", "paused"
    else:
        status, cls = "Ready", "idle"
    t = sessions.exercise_progress(s.sid, s.exercise)
    goal = max(s.target_reps * s.target_sets, 1)
    proc = s.get("cam_proc")
    done = t["amount"] + (proc.set_count() if proc and s.sid is not None else 0)  # saved sets + the one in progress
    pct = min(100, round(100 * done / goal))
    set_label = "All sets done" if t["sets"] >= s.target_sets else f"Set {t['sets'] + 1} of {s.target_sets}"
    st.markdown(
        compact(
            f"""
            <div class="sb-live {cls}">
              <div class="sb-live-top"><span class="sb-chip {cls}"><i></i>{status}</span>
                <span class="sb-set">{set_label}</span></div>
              <div class="sb-timer">{fmt_duration(elapsed())}</div>
              <div class="sb-exercise">{s.exercise}</div>
              <div class="sb-bar"><span style="width:{pct}%"></span></div>
              <div class="sb-bar-note">{done} of {goal} {sessions.unit(s.exercise)}</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def _live_stats() -> None:
    """Reps (hold time during a hold), sets, form and calories. A fragment, so it can refresh while the camera saves sets."""
    t = sessions.totals(st.session_state.sid)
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


def render_live_panel(user: str) -> None:
    s = st.session_state
    with st.container(key="live_panel"):
        st.fragment(_live_card, run_every=1 if s.running else None)()

        if s.sid is None:
            st.button("Start session", type="primary", icon=":material/play_arrow:", key="btn_start", on_click=start, args=(user,))
        else:
            c1, c2 = st.columns(2)
            with c1:
                if s.running:
                    st.button("Pause", icon=":material/pause:", key="btn_pause", on_click=pause)
                else:
                    st.button("Resume", type="primary", icon=":material/play_arrow:", key="btn_resume", on_click=start, args=(user,))
            with c2:
                st.button("End", icon=":material/stop:", key="btn_end", on_click=end)

        st.markdown('<p class="sb-label">Live stats</p>', unsafe_allow_html=True)
        st.fragment(_live_stats, run_every=1.5 if s.running else None)()

        todays = plans.today_progress(user)
        if todays:
            st.markdown("<p class=\"sb-label\">Today's plan</p>", unsafe_allow_html=True)
            for i, it in enumerate(todays):
                tick = ":material/check_circle:" if it["done"] else ":material/play_circle:"
                st.button(
                    f'{it["exercise"]}  {it["target_sets"]} x {it["target_reps"]}{"s" if sessions.unit(it["exercise"]) == "sec" else ""}  ({it["done_sets"]}/{it["target_sets"]} sets)',
                    key=f"plan_pick_{i}", icon=tick, disabled=s.sid is not None,
                    on_click=_use_plan_item, args=(it["exercise"], it["target_sets"], it["target_reps"], user),
                    help="Loads this exercise into the session setup." if s.sid is None else "End the current session to switch exercise.",
                )

        with st.expander("Session setup", expanded=False, icon=":material/tune:"):
            render_target_controls(user)
