"""Email and password sign-in with Neon Auth (a Better Auth server that Neon runs next to the database).

Neon Auth keeps the accounts and passwords. Our users table keeps the training name, linked by auth_user_id.
Names are unique ignoring upper/lower case, so "Princekh" and "princekh" are the same person. A name made before
accounts existed cannot sign in until the owner of the database runs  python scripts/db_tool.py link NAME
"""
import json
import re
import threading
import time
import urllib.error
import urllib.request

import streamlit as st

import db

NAME_RE = re.compile(r"^[A-Za-z0-9_]{3,24}$")
PASSWORD_MIN, PASSWORD_MAX = 8, 128   # Neon Auth's own limits
MAX_TRIES, LOCK_S = 5, 60             # wrong passwords or codes, per email
MAX_SENDS, SEND_S = 5, 15 * 60        # reset emails, and sign-ups, per email
MAX_ALL, ALL_S = 20, 60 * 60          # the same two for everyone together, so changing the email does not help

# Neon Auth limits tries per address, and every visitor reaches it from this server's address. So count here,
# per email and in total. Not per visitor: Streamlit's ip_address is easy to fake.
# shortcut: counted in this process only, move to the database if the app ever runs on several servers
_tries: dict[tuple[str, str], tuple[int, float]] = {}   # (what, lower-case email) -> (tries, time of the first one)
_tries_lock = threading.Lock()

MESSAGES = {
    "INVALID_EMAIL_OR_PASSWORD": "Wrong email or password.",
    "USER_ALREADY_EXISTS_USE_ANOTHER_EMAIL": "That email already has an account. Sign in instead.",
    "PASSWORD_TOO_SHORT": f"Your password needs at least {PASSWORD_MIN} characters.",
    "VALIDATION_ERROR": "Enter a full email address.",
    "INVALID_OTP": "That code is wrong. Check the newest email.",
    "OTP_EXPIRED": "That code has expired. Ask for a new one.",
    "TOO_MANY_ATTEMPTS": "Too many wrong codes. Ask for a new one.",
}


class AuthError(Exception):
    """Sign-in or sign-up was refused. The text is shown to the user."""

    def __init__(self, text: str, code: str = "") -> None:
        super().__init__(text)
        self.code = code


def validate_name(name: str) -> str | None:
    """Return an error message, or None when the name is valid."""
    name = (name or "").strip()
    if len(name) < 3:
        return "Your name needs at least 3 characters."
    if not NAME_RE.match(name):
        return "Use only letters, numbers and underscores (max 24)."
    return None


def _call(path: str, **body: str) -> dict:
    """POST to Neon Auth. Any refusal becomes an AuthError with a text for the user."""
    request = urllib.request.Request(
        db.secret("NEON_AUTH_BASE_URL").rstrip("/") + path, data=json.dumps(body).encode(),
        # Neon Auth wants a trusted Origin. It trusts localhost by default ("Allow Localhost"), and we send no cookies.
        headers={"Content-Type": "application/json", "Origin": "http://localhost", "User-Agent": "ai-gym-coach"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise AuthError("Too many people are signing in right now. Wait a few seconds, then try again.") from e
        try:
            code = json.load(e).get("code", "")
        except ValueError:
            code = ""
        raise AuthError(MESSAGES.get(code, "The sign-in service had a problem. Try again."), code) from e
    except OSError as e:
        raise AuthError("The sign-in service cannot be reached. Try again in a moment.") from e


def _count(what: str, email: str, most: int, window: float, text: str) -> None:
    """Count one try, or refuse it with this text when there were already `most` in the window."""
    key, now = (what, email.lower()), time.time()
    with _tries_lock:  # counted before the call, so parallel tries cannot slip past the limit
        tries, first = _tries.get(key, (0, now))
        if now - first > window:
            tries, first = 0, now
        if tries >= most:
            raise AuthError(text)
        if len(_tries) > 10_000:
            for old in [k for k, (_, t) in _tries.items() if now - t > ALL_S]:
                del _tries[old]
        _tries[key] = (tries + 1, first)


def _limited(email: str, path: str, **body: str) -> dict:
    """_call for anything that can be guessed: at most MAX_TRIES wrong ones per email, then a pause."""
    _count("guess", email, MAX_TRIES, LOCK_S, "Too many wrong tries. Wait a minute, then try again.")
    answer = _call(path, email=email, **body)
    with _tries_lock:
        _tries.pop(("guess", email.lower()), None)
    return answer


def _count_send(what: str, email: str) -> None:
    """Limit sign-ups and reset emails, which cost something even when nothing is guessed."""
    _count(what, email, MAX_SENDS, SEND_S, "Too many requests for this email. Wait 15 minutes, then try again.")
    _count(what, "", MAX_ALL, ALL_S, "Too many requests right now. Try again in an hour.")


def _account(name: str, email: str, password: str) -> str:
    """The id of a new Neon Auth account, or of the existing one when this is its password."""
    _count_send("sign-up", email)
    try:
        return _call("/sign-up/email", email=email, password=password, name=name)["user"]["id"]
    except AuthError as e:
        if not e.code.startswith("USER_ALREADY_EXISTS"):
            raise
        taken = e
    try:
        return _limited(email, "/sign-in/email", password=password)["user"]["id"]
    except AuthError as e:
        raise (taken if e.code == "INVALID_EMAIL_OR_PASSWORD" else e) from None


def _link(conn, name: str, email: str, password: str) -> None:
    account = _account(name, email, password)
    if conn.execute("SELECT 1 FROM users WHERE auth_user_id = %s", (account,)).fetchone():
        raise AuthError(MESSAGES["USER_ALREADY_EXISTS_USE_ANOTHER_EMAIL"])
    conn.execute("UPDATE users SET auth_user_id = %s WHERE lower(username) = lower(%s)", (account, name))


def sign_up(name: str, email: str, password: str) -> str:
    """Create an account and its training name. A taken name is refused, also one that is not linked yet."""
    now = time.time()
    with db.transaction() as conn:  # the name is given back if Neon Auth refuses the account
        created = conn.execute(
            "INSERT INTO users (username, created_at, last_login) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (name, now, now)
        ).rowcount == 1
        if not created:
            raise AuthError("That name is taken. Choose another.")
        _link(conn, name, email, password)
    return name


def sign_in(email: str, password: str) -> str:
    """Check the password with Neon Auth and refresh last_login. Returns the training name."""
    account = _limited(email, "/sign-in/email", password=password)["user"]["id"]
    with db.transaction() as conn:
        user = conn.execute("UPDATE users SET last_login = %s WHERE auth_user_id = %s RETURNING username", (time.time(), account)).fetchone()
    if not user:  # the account exists but picking a name failed halfway
        raise AuthError("This account has no name yet. Choose Sign up and use the same email and password.")
    return user["username"]


def send_reset_code(email: str) -> None:
    """Email a code for a new password. Neon Auth answers the same for unknown emails."""
    _count_send("reset", email)
    _call("/email-otp/request-password-reset", email=email)


def reset_password(email: str, code: str, password: str) -> None:
    _limited(email, "/email-otp/reset-password", otp=code, password=password)


def link_name(name: str, email: str, password: str) -> str:
    """Give a name made before accounts an account. Only for scripts/db_tool.py: it does not ask whose name it is."""
    with db.transaction() as conn:
        user = conn.execute("SELECT username, auth_user_id FROM users WHERE lower(username) = lower(%s) FOR UPDATE", (name,)).fetchone()
        if not user:
            raise AuthError(f"There is no user called {name}.")
        if user["auth_user_id"]:
            raise AuthError(f"{user['username']} already has an account. Use Reset password in the app.")
        _link(conn, user["username"], email, password)
    return user["username"]


def get_or_create_user(name: str) -> str:
    """Find or create a user without an account check. For scripts and tests only, pages use sign_in and sign_up."""
    now = time.time()
    with db.transaction() as conn:
        conn.execute("INSERT INTO users (username, created_at, last_login) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (name, now, now))
        return conn.execute("SELECT username FROM users WHERE lower(username) = lower(%s)", (name,)).fetchone()["username"]


def login(name: str) -> None:
    st.session_state["username"] = name


def logout() -> None:
    st.session_state.clear()  # the next person in this tab must not see the last session, plan edits or setup


def current_user() -> str | None:
    return st.session_state.get("username")


def require_login(login_page: str = "app.py") -> str:
    """Put this at the top of every page that needs a signed-in user."""
    user = current_user()
    if not user:
        st.switch_page(login_page)
        st.stop()
    return user
