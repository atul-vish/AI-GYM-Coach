"""Workout plan: pick a starter plan, then edit it day by day."""
import datetime as dt

import pandas as pd
import streamlit as st

import plans
import sessions
from auth import require_login
from ui.components import compact
from ui.sidebar import render_sidebar
from ui.theme import inject_theme

st.set_page_config(page_title="Workout plan", page_icon=":material/fitness_center:", layout="wide", initial_sidebar_state="expanded")
user = require_login("app.py")
inject_theme()
render_sidebar(user)
s = st.session_state
s.setdefault("plan_ver", 0)  # bump to reset the editors after a save or a new starter plan

st.markdown('<h1 class="page-title">Workout plan</h1>', unsafe_allow_html=True)
st.markdown(
    '<p class="page-sub">Choose a week that fits you, then change any day. Your plan shows on the Overview page and in Live workout.</p>',
    unsafe_allow_html=True,
)

# ---- starter plans -----------------------------------------------------------------
have = plans.has_plan(user)


def _apply(name: str) -> None:
    plans.apply_starter(user, name)
    s.plan_ver += 1
    s.pop("pending_starter", None)
    s["plan_notice"] = f"Your plan is now {name}."


def _ask(name: str) -> None:
    if have:
        s["pending_starter"] = name
    else:
        _apply(name)


st.markdown('<p class="sb-label">Starter plans</p>', unsafe_allow_html=True)
level = st.segmented_control("Level", list(plans.LEVELS), default="Beginner", key="plan_level", label_visibility="collapsed") or "Beginner"
st.caption(plans.LEVELS[level])
choices = plans.starters_for(level)
cols = st.columns(2, gap="medium")
for col, (name, info) in zip(cols, choices.items()):
    with col:
        days = " ".join(
            f'<i class="{"on" if i in info["days"] else ""}">{plans.WEEKDAYS[i][0]}</i>' for i in range(7)
        )
        moves = sorted({ex for items in info["days"].values() for ex, _, _ in items}, key=sessions.EXERCISES.index)
        st.markdown(
            compact(
                f'<div class="ov-card starter"><h3>{name}</h3><p>{info["blurb"]}</p>'
                f'<div class="starter-days">{days}</div><small>{len(info["days"])} training days a week &middot; {len(moves)} exercises</small>'
                f'<div class="starter-moves">{"".join(f"<span>{m}</span>" for m in moves)}</div></div>'
            ),
            unsafe_allow_html=True,
        )
        st.button("Use this plan", key=f"starter_{name}", on_click=_ask, args=(name,))

if s.get("pending_starter"):
    st.warning(f'Replace your current plan with "{s.pending_starter}"? Your edits will be lost.', icon=":material/warning:")
    c1, c2, _ = st.columns([1, 1, 3])
    c1.button("Replace plan", type="primary", key="starter_yes", on_click=_apply, args=(s.pending_starter,))
    c2.button("Cancel", key="starter_no", on_click=lambda: s.pop("pending_starter", None))

if s.get("plan_notice"):
    st.success(s.pop("plan_notice"), icon=":material/check_circle:")

# ---- editor ------------------------------------------------------------------------
st.markdown('<p class="sb-label ov-section">Your week</p>', unsafe_allow_html=True)
st.caption(f"Today is {dt.date.today():%A}. Add rows to a day to train, or leave it empty for a rest day.")

plan = plans.get_plan(user)
tabs = st.tabs([d[:3] for d in plans.WEEKDAYS])
for i, tab in enumerate(tabs):
    with tab:
        df = pd.DataFrame(
            [{"Exercise": r["exercise"], "Sets": r["target_sets"], "Reps or sec": r["target_reps"]} for r in plan[i]],
            columns=["Exercise", "Sets", "Reps or sec"],
        ).astype({"Sets": "Int64", "Reps or sec": "Int64"})
        st.data_editor(
            df,
            key=f"plan_day_{i}_{s.plan_ver}",
            num_rows="dynamic",
            hide_index=True,
            width="stretch",
            column_config={
                "Exercise": st.column_config.SelectboxColumn("Exercise", options=sessions.EXERCISES, required=True),
                "Sets": st.column_config.NumberColumn("Sets", min_value=1, max_value=20, step=1, default=3),
                "Reps or sec": st.column_config.NumberColumn("Reps or sec", help="Reps for most exercises. Seconds for Plank and Wall sit.", min_value=1, max_value=100, step=1, default=12),
            },
        )
        if not plan[i]:
            st.markdown('<p class="sb-empty">Rest day. Add a row to train.</p>', unsafe_allow_html=True)


def _collect() -> dict:
    """Read every day's editor back from the widget state and apply its edits to the stored rows."""
    out: dict[int, list] = {}
    for i in range(7):
        rows = [(r["exercise"], r["target_sets"], r["target_reps"]) for r in plan[i]]
        state = s.get(f"plan_day_{i}_{s.plan_ver}") or {}
        for k, patch in (state.get("edited_rows") or {}).items():  # edits refer to the original row positions
            k = int(k)
            if k < len(rows):
                ex, st_, rp = rows[k]
                rows[k] = (patch.get("Exercise", ex), patch.get("Sets", st_) or st_, patch.get("Reps or sec", rp) or rp)
        for idx in sorted((int(k) for k in state.get("deleted_rows", [])), reverse=True):
            if idx < len(rows):
                rows.pop(idx)
        for new in state.get("added_rows", []):
            if new.get("Exercise"):
                rows.append((new["Exercise"], new.get("Sets") or 3, new.get("Reps or sec") or 12))
        out[i] = rows
    return out


def _save() -> None:
    plans.save_plan(user, _collect())
    s.plan_ver += 1
    s["plan_notice"] = "Plan saved."


st.button("Save plan", type="primary", icon=":material/save:", key="plan_save", on_click=_save)


# ---- exercise library -----------------------------------------------------------------
st.markdown('<p class="sb-label ov-section">Exercise library</p>', unsafe_allow_html=True)
st.caption(f"{len(sessions.EXERCISES)} home exercises. Chair dips need a sturdy chair and Wall sit needs a wall. Nothing else.")
lib_cols = st.columns(len(sessions.GROUPS), gap="medium")
for col, group in zip(lib_cols, sessions.GROUPS):
    rows = "".join(
        f'<div class="lib-ex"><b>{name}{"<em>hold</em>" if info["unit"] == "sec" else ""}</b><small>{info["tip"]}</small></div>'
        for name, info in sessions.EXERCISE_INFO.items() if info["group"] == group
    )
    with col:
        st.markdown(compact(f'<div class="ov-card lib"><div class="ov-head"><h3>{group}</h3></div>{rows}</div>'), unsafe_allow_html=True)
