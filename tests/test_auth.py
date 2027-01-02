"""Accounts: who gets in, who does not, and the login screen itself. Neon Auth is replaced by a small fake."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import auth
import db
import sessions

ROOT = Path(__file__).resolve().parent.parent
MAIL, PW = "a@example.com", "correct horse"


@pytest.fixture(autouse=True)
def accounts(monkeypatch):
    """Answers like the real service did on a test branch. Returns {email: [id, password]}."""
    known: dict[str, list[str]] = {}

    def call(path, email, password="", otp="", name=""):
        def refuse(code):
            raise auth.AuthError(auth.MESSAGES[code], code)
        email = email.lower()
        if path == "/sign-up/email":
            if len(password) < 8:
                refuse("PASSWORD_TOO_SHORT")
            if email in known:
                refuse("USER_ALREADY_EXISTS_USE_ANOTHER_EMAIL")
            known[email] = [f"id-{len(known)}", password]
        elif path == "/sign-in/email":
            if known.get(email, ["", None])[1] != password:
                refuse("INVALID_EMAIL_OR_PASSWORD")
        elif path == "/email-otp/reset-password":
            if otp != "123456" or email not in known:
                refuse("INVALID_OTP")
            known[email][1] = password
        else:
            assert path == "/email-otp/request-password-reset"
            return {"success": True}
        return {"user": {"id": known[email][0]}}

    auth._tries.clear()
    monkeypatch.setattr(auth, "_call", call)
    return known


def test_sign_up_then_sign_in():
    assert auth.sign_up("Princekh", MAIL, PW) == "Princekh"
    assert auth.sign_in("A@example.com", PW) == "Princekh"
    for email, password in ((MAIL, "wrong horse"), (MAIL, ""), ("nobody@example.com", PW)):
        with pytest.raises(auth.AuthError, match="Wrong email or password"):
            auth.sign_in(email, password)


def test_taken_names_and_emails_are_refused(accounts):
    auth.sign_up("alice", MAIL, PW)
    auth.get_or_create_user("old_name")  # made before accounts
    for name in ("ALICE", "old_name"):
        with pytest.raises(auth.AuthError, match="name is taken"):
            auth.sign_up(name, "b@example.com", PW)
    for password in (PW, "someone else"):
        with pytest.raises(auth.AuthError, match="already has an account"):
            auth.sign_up("bob", MAIL, password)
    assert list(accounts) == [MAIL]
    assert {r["username"] for r in db.query("SELECT username FROM users")} == {"alice", "old_name"}  # bob was given back


def test_a_refused_account_keeps_the_name_free():
    with pytest.raises(auth.AuthError, match="at least 8"):
        auth.sign_up("alice", MAIL, "short")
    assert auth.sign_up("alice", MAIL, PW) == "alice"


def test_an_account_without_a_name_can_finish_sign_up(accounts):
    accounts[MAIL] = ["lost", PW]
    with pytest.raises(auth.AuthError, match="no name yet"):
        auth.sign_in(MAIL, PW)
    assert auth.sign_up("alice", MAIL, PW) == "alice"
    assert auth.sign_in(MAIL, PW) == "alice"


def test_linking_an_old_name_keeps_its_history():
    sid = sessions.start_session(auth.get_or_create_user("Old_name"))
    sessions.log_set("Old_name", sid, "Squat", 10, 90)
    assert auth.link_name("old_name", MAIL, PW) == "Old_name"
    assert [s["reps"] for s in sessions.user_sets(auth.sign_in(MAIL, PW))] == [10]
    with pytest.raises(auth.AuthError, match="already has an account"):
        auth.link_name("old_name", "b@example.com", PW)
    auth.get_or_create_user("other")
    with pytest.raises(auth.AuthError, match="already has an account"):
        auth.link_name("other", MAIL, PW)  # one account, one name
    with pytest.raises(auth.AuthError, match="no user"):
        auth.link_name("nobody", "b@example.com", PW)


def test_guessing_is_slowed_down(monkeypatch):
    auth.sign_up("alice", MAIL, PW)
    for _ in range(auth.MAX_TRIES):
        with pytest.raises(auth.AuthError, match="Wrong"):
            auth.sign_in(MAIL, "guess guess")
    for guess in (lambda: auth.sign_in(MAIL.upper(), PW), lambda: auth.reset_password(MAIL, "123456", PW)):
        with pytest.raises(auth.AuthError, match="Too many"):
            guess()
    monkeypatch.setattr(auth, "LOCK_S", -1)  # the minute is over
    assert auth.sign_in(MAIL, PW) == "alice"


def test_reset_emails_and_sign_ups_are_limited(monkeypatch):
    for _ in range(auth.MAX_SENDS):
        auth.send_reset_code(MAIL)
    with pytest.raises(auth.AuthError, match="Wait 15 minutes"):
        auth.send_reset_code(MAIL.upper())
    for i in range(auth.MAX_SENDS):
        with pytest.raises(auth.AuthError, match="at least 8"):
            auth.sign_up(f"alice{i}", MAIL, "short")
    with pytest.raises(auth.AuthError, match="Wait 15 minutes"):
        auth.sign_up("alice", MAIL, PW)
    assert db.query("SELECT 1 FROM users") == []  # a refused name is given back
    monkeypatch.setattr(auth, "SEND_S", -1)  # the 15 minutes are over
    assert auth.sign_up("alice", MAIL, PW) == "alice"


def test_changing_the_email_does_not_get_around_the_limit():
    for i in range(auth.MAX_ALL):
        auth.send_reset_code(f"{i}@example.com")
        auth.sign_up(f"user_{i}", f"{i}@example.com", PW)
    with pytest.raises(auth.AuthError, match="in an hour"):
        auth.send_reset_code("new@example.com")
    with pytest.raises(auth.AuthError, match="in an hour"):
        auth.sign_up("one_more", "new@example.com", PW)
    assert auth.sign_in("0@example.com", PW) == "user_0"  # signing in still works


def _page(mode: str) -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    return at.segmented_control(key="login_mode").set_value(mode).run()


def _submit(at: AppTest, **fields: str) -> AppTest:
    for key, value in fields.items():
        at.text_input(key=f"login_{key}").set_value(value)
    return next(b for b in at.button if b.key != "reset_again" and "theme" not in (b.key or "")).click().run()


def test_login_screen():
    at = _submit(_page("Sign up"), name="shin", email=MAIL, password=PW)
    assert not at.exception and at.session_state["username"] == "shin"

    at = _submit(_page("Sign in"), email=MAIL, password="not the one")
    assert "username" not in at.session_state
    assert any("Wrong email or password." in m.value for m in at.markdown)
    assert _submit(at, email=MAIL, password=PW).session_state["username"] == "shin"


def test_forgotten_password():
    auth.sign_up("shin", MAIL, PW)
    at = _submit(_page("Reset password"), email=MAIL)
    at = _submit(at, code="999999", password="a new password")
    assert "username" not in at.session_state and any("code is wrong" in m.value for m in at.markdown)
    at = _submit(at, code="123456", password="a new password")
    assert not at.exception and at.session_state["username"] == "shin"
    assert auth.sign_in(MAIL, "a new password") == "shin"
