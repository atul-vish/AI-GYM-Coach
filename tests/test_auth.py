"""Passwords: who gets in, who does not, and the login screen itself."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import auth
import db

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def no_old_tries():
    auth._tries.clear()


def test_sign_up_then_sign_in():
    assert auth.sign_up("Princekh", "correct horse") == "Princekh"
    assert auth.sign_in("princekh", "correct horse") == "Princekh"  # any case, stored spelling returned
    stored = db.query("SELECT password_hash FROM users")[0]["password_hash"]
    assert "correct horse" not in stored
    for name, password in (("Princekh", "wrong horse"), ("Princekh", ""), ("nobody", "correct horse")):
        with pytest.raises(auth.AuthError, match="Wrong name or password"):
            auth.sign_in(name, password)


def test_a_taken_name_cannot_be_signed_up_again():
    auth.sign_up("alice", "first password")
    auth.get_or_create_user("old_name")  # made before passwords
    for name in ("ALICE", "old_name"):
        with pytest.raises(auth.AuthError, match="taken"):
            auth.sign_up(name, "second password")
    assert auth.sign_in("alice", "first password") == "alice"


def test_a_name_without_password_is_closed_until_one_is_set():
    auth.get_or_create_user("old_name")
    for password in ("", "anything at all"):
        with pytest.raises(auth.AuthError, match="no password yet"):
            auth.sign_in("old_name", password)
    assert auth.set_password("OLD_NAME", "now it has one") == "old_name"
    assert auth.sign_in("old_name", "now it has one") == "old_name"
    with pytest.raises(auth.AuthError, match="no user"):
        auth.set_password("nobody", "long enough")


def test_short_passwords_are_refused():
    with pytest.raises(auth.AuthError, match="8 to 128"):
        auth.sign_up("alice", "short")
    assert not db.query("SELECT 1 FROM users")


def test_guessing_is_slowed_down(monkeypatch):
    auth.sign_up("alice", "right password")
    for _ in range(auth.MAX_TRIES):
        with pytest.raises(auth.AuthError, match="Wrong"):
            auth.sign_in("alice", "guess guess")
    with pytest.raises(auth.AuthError, match="Too many"):
        auth.sign_in("Alice", "right password")
    monkeypatch.setattr(auth, "LOCK_S", -1)  # the minute is over
    assert auth.sign_in("alice", "right password") == "alice"


def _submit(at: AppTest, name: str, password: str) -> AppTest:
    at.text_input(key="login_name").set_value(name)
    at.text_input(key="login_password").set_value(password)
    return at.button[-1].click().run()


def test_login_screen():
    def page():
        return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()

    at = page()
    at.segmented_control(key="login_mode").set_value("Create account").run()
    _submit(at, "shin", "long enough")
    assert not at.exception and at.session_state["username"] == "shin"

    at = _submit(page(), "shin", "not the one")
    assert "username" not in at.session_state
    assert any("Wrong name or password." in m.value for m in at.markdown)
    assert _submit(at, "shin", "long enough").session_state["username"] == "shin"
