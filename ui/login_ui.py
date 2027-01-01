"""Login screen: tracking preview (embedded component) + native Streamlit form."""
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

import auth
from auth import PASSWORD_MAX, PASSWORD_MIN, AuthError, validate_name
from ui.theme_toggle import render_theme_toggle

HERE = Path(__file__).parent
STAGE_HEIGHT = 720  # px; CSS below stretches it to the window

BRAND_HTML = """
<div class="gym-brand">
  <div class="gym-mark">
    <svg width="26" height="26" viewBox="0 0 26 26" fill="none"><path d="M2 13h4M20 13h4M6 7v12M20 7v12M9 4v18M17 4v18M9 13h8" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/><circle cx="13" cy="13" r="2.4" fill="#2D5BFF"/></svg>
  </div>
  <div><span>AI Gym Trainer</span><small>Real-time form coach</small></div>
</div>
<h1 class="gym-title">Start training</h1>
<p class="gym-lede">Your sets and history are saved under your name.</p>
"""

PERKS_HTML = """
<ul class="gym-perks">
  <li><b>Form check</b><span>Joint angles tracked live from your camera</span></li>
  <li><b>Voice coaching</b><span>Spoken cues while you move</span></li>
  <li><b>Rep counting</b><span>Every set logged to your name</span></li>
</ul>
<p class="gym-fine">Your browser asks for the camera when you start a workout</p>
"""

SIGN_IN, SIGN_UP, RESET = "Sign in", "Sign up", "Reset password"
HINTS = {
    SIGN_IN: "New here? Choose Sign up above.",
    SIGN_UP: f"Name: letters, numbers and underscores. Password: at least {PASSWORD_MIN} characters.",
    RESET: "We email you a code. It works for 5 minutes, so check your spam folder too.",
}


# The login screen is full-bleed: no header and no sidebar. Signed-in pages keep both.
LOGIN_ONLY_CSS = """
.st-key-theme_toggle { position: fixed !important; top: 16px; right: 16px; z-index: 100; width: auto !important; }
[data-testid="stMainMenuPopover"] { opacity: 0 !important; pointer-events: none; }  /* pressed by the theme button */
@media (max-width: 640px) { [data-testid="stMainBlockContainer"] { padding-top: 72px !important; } }
[data-testid="stHeader"], [data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"] { display: none !important; }
iframe { height: calc(100vh - 48px) !important; min-height: 560px; max-height: 880px; border-radius: 16px; box-shadow: 0 0 0 1px var(--line); }
@media (max-width: 640px) { iframe { height: 440px !important; min-height: 0; } [data-testid="stElementContainer"]:has(> iframe) { height: auto !important; flex-basis: auto !important; } }
"""


def _inject_css() -> None:
    css = (HERE / "styles.css").read_text(encoding="utf-8") + LOGIN_ONLY_CSS
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def render_login() -> str | None:
    """Draw the login screen. Returns the username once the password is accepted, else None."""
    _inject_css()
    render_theme_toggle()
    stage_col, form_col = st.columns([1.55, 1], gap="large")

    with stage_col:
        stage_html = (HERE / "login_stage.html").read_text(encoding="utf-8")
        components.html(stage_html, height=STAGE_HEIGHT)

    result = None
    with form_col:
        st.markdown(BRAND_HTML, unsafe_allow_html=True)
        mode = st.segmented_control("Account", [SIGN_IN, SIGN_UP, RESET], default=SIGN_IN, key="login_mode", label_visibility="collapsed") or SIGN_IN
        sent_to = st.session_state.get("reset_email") if mode == RESET else None
        name = code = password = ""
        with st.form("login_form", clear_on_submit=False):
            if mode == SIGN_UP:
                name = st.text_input("Name (unique)", placeholder="e.g. princekh", max_chars=24, key="login_name").strip()
            email = sent_to or st.text_input("Email", key="login_email", autocomplete="email").strip()
            if sent_to:
                code = st.text_input(f"Code sent to {sent_to}", key="login_code", autocomplete="one-time-code").strip()
            if mode != RESET or sent_to:
                password = st.text_input("New password" if sent_to else "Password", type="password", max_chars=PASSWORD_MAX, key="login_password",
                                         autocomplete="current-password" if mode == SIGN_IN else "new-password")
            submitted = st.form_submit_button("Email me a code" if mode == RESET and not sent_to else "Save and sign in" if sent_to else mode)
        if sent_to:
            st.button("Use another email or get a new code", key="reset_again", type="tertiary", on_click=st.session_state.pop, args=("reset_email", None))

        error = None
        if submitted:
            error = (validate_name(name) if mode == SIGN_UP else None) or (None if "@" in email else "Enter your email.")
        if submitted and not error:
            try:
                with st.spinner("Warming up your coach..."):
                    if mode == SIGN_UP:
                        result = auth.sign_up(name, email, password)  # also creates the tables on first run
                    elif mode == SIGN_IN:
                        result = auth.sign_in(email, password)
                    elif not sent_to:
                        auth.send_reset_code(email)
                        st.session_state["reset_email"] = email
                        st.rerun()
                    else:
                        auth.reset_password(email, code, password)
                        st.session_state.pop("reset_email")
                        result = auth.sign_in(email, password)
            except AuthError as e:
                error = str(e)
        if error:
            st.markdown(f'<p class="gym-hint err">{error}</p>', unsafe_allow_html=True)
        else:
            st.markdown(f'<p class="gym-hint">{HINTS[mode]}</p>', unsafe_allow_html=True)

        st.markdown(PERKS_HTML, unsafe_allow_html=True)
    return result
