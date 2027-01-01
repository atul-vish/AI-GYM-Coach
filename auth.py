"""Name and password sign-in, stored in Postgres (see db.py).

Names are unique ignoring upper/lower case, so "Princekh" and "princekh" are the same person.
Only a salted scrypt hash of the password is stored. A name made before passwords existed has no hash:
it cannot sign in until the owner of the database runs  python scripts/db_tool.py password NAME
"""
import hashlib
import hmac
import os
import re
import threading
import time

import streamlit as st

import db

NAME_RE = re.compile(r"^[A-Za-z0-9_]{3,24}$")
PASSWORD_MIN, PASSWORD_MAX = 8, 128
MAX_TRIES, LOCK_S = 5, 60
SCRYPT = {"n": 2**14, "r": 8, "p": 5}

# shortcut: wrong tries are counted in this process only, move them to the database if the app ever runs on several servers
_tries: dict[str, tuple[int, float]] = {}   # lower-case name -> (wrong tries, time of the last one)
_tries_lock = threading.Lock()


class AuthError(Exception):
    """Sign-in or sign-up was refused. The text is shown to the user."""


def validate_name(name: str) -> str | None:
    """Return an error message, or None when the name is valid."""
    name = (name or "").strip()
    if len(name) < 3:
        return "Your name needs at least 3 characters."
    if not NAME_RE.match(name):
        return "Use only letters, numbers and underscores (max 24)."
    return None


def _hash(password: str, salt: bytes) -> str:
    return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, **SCRYPT).hex()}"


def _new_hash(password: str) -> str:
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        raise AuthError(f"Your password needs {PASSWORD_MIN} to {PASSWORD_MAX} characters.")
    return _hash(password, os.urandom(16))


def sign_up(name: str, password: str) -> str:
    """Create a new account. Raises AuthError when the name is taken, also by a name without a password."""
    now, hashed = time.time(), _new_hash(password)
    with db.transaction() as conn:
        created = conn.execute(
            "INSERT INTO users (username, created_at, last_login, password_hash) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (name, now, now, hashed),
        ).rowcount == 1
    if not created:
        raise AuthError("That name is taken. Choose another, or sign in if it is yours.")
    return name


def sign_in(name: str, password: str) -> str:
    """Check the password and refresh last_login. Returns the stored spelling of the name."""
    key, now = name.lower(), time.time()
    with _tries_lock:  # counted before the check, so parallel guesses cannot slip past the limit
        wrong, last = _tries.get(key, (0, 0.0))
        if now - last > LOCK_S:
            wrong = 0
        if wrong >= MAX_TRIES:
            raise AuthError("Too many wrong tries. Wait a minute, then try again.")
        if len(_tries) > 10_000:
            _tries.clear()
        _tries[key] = (wrong + 1, now)
    with db.transaction() as conn:
        user = conn.execute("SELECT username, password_hash FROM users WHERE lower(username) = lower(%s)", (name,)).fetchone()
        if user and not user["password_hash"]:
            raise AuthError("This name has no password yet. The app's owner has to set one first.")
        if not user or not hmac.compare_digest(_hash(password, bytes.fromhex(user["password_hash"].split("$")[0])), user["password_hash"]):
            raise AuthError("Wrong name or password.")
        conn.execute("UPDATE users SET last_login = %s WHERE username = %s", (now, user["username"]))
    with _tries_lock:
        _tries.pop(key, None)
    return user["username"]


def set_password(name: str, password: str) -> str:
    """Set or replace a password without the old one. Only for scripts/db_tool.py, never call it from a page."""
    hashed = _new_hash(password)
    with db.transaction() as conn:
        user = conn.execute("UPDATE users SET password_hash = %s WHERE lower(username) = lower(%s) RETURNING username", (hashed, name)).fetchone()
    if not user:
        raise AuthError(f"There is no user called {name}.")
    return user["username"]


def get_or_create_user(name: str) -> str:
    """Find or create a user without a password check. For scripts and tests only, pages use sign_in and sign_up."""
    now = time.time()
    with db.transaction() as conn:
        conn.execute("INSERT INTO users (username, created_at, last_login) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (name, now, now))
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
