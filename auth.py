"""Tiny username-only auth: a unique name per user, stored in Postgres (see db.py).

No passwords, to match the current "Name (unique)" flow. Names are unique ignoring
upper/lower case, so "Princekh" and "princekh" are the same person.
"""
import re
import time

import streamlit as st

import db

NAME_RE = re.compile(r"^[A-Za-z0-9_]{3,24}$")


def validate_name(name: str) -> str | None:
    """Return an error message, or None when the name is valid."""
    name = (name or "").strip()
    if len(name) < 3:
        return "Your name needs at least 3 characters."
    if not NAME_RE.match(name):
        return "Use only letters, numbers and underscores (max 24)."
    return None


def get_or_create_user(name: str) -> str:
    """Create the user if new, otherwise refresh last_login. Returns the stored spelling of the name."""
    now = time.time()
    with db.transaction() as conn:
        created = conn.execute(
            "INSERT INTO users (username, created_at, last_login) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (name, now, now)
        ).rowcount == 1
        if not created:
            conn.execute("UPDATE users SET last_login = %s WHERE lower(username) = lower(%s)", (now, name))
        return conn.execute("SELECT username FROM users WHERE lower(username) = lower(%s)", (name,)).fetchone()["username"]


def login(name: str) -> None:
    st.session_state["username"] = name


def logout() -> None:
    st.session_state.pop("username", None)
    st.session_state.pop("prefs_user", None)  # so the next person's saved setup is loaded


def current_user() -> str | None:
    return st.session_state.get("username")


def require_login(login_page: str = "app.py") -> str:
    """Put this at the top of every page that needs a signed-in user."""
    user = current_user()
    if not user:
        st.switch_page(login_page)
        st.stop()
    return user
