# SPDX-License-Identifier: AGPL-3.0-or-later
"""Each instance keeps its own cookies, so another Flask app on the same host
(cookies ignore the port) can't overwrite them and break the CSRF check."""


def _new_app(tmp_path, monkeypatch, secret, name):
    monkeypatch.setenv("TSPB_DATA_DIR", str(tmp_path / name))
    monkeypatch.setenv("TSPB_DEBUG", "1")
    monkeypatch.setenv("TSPB_SECRET_KEY", secret)
    from app import create_app
    return create_app()


def test_cookie_names_follow_the_secret_key(tmp_path, monkeypatch):
    a = _new_app(tmp_path, monkeypatch, "secret-one", "a")
    b = _new_app(tmp_path, monkeypatch, "secret-two", "b")
    for app in (a, b):
        assert app.config["SESSION_COOKIE_NAME"].startswith("tspb_session_")
        assert app.config["REMEMBER_COOKIE_NAME"].startswith("tspb_remember_")
    assert a.config["SESSION_COOKIE_NAME"] != b.config["SESSION_COOKIE_NAME"]
    again = _new_app(tmp_path, monkeypatch, "secret-one", "c")
    assert again.config["SESSION_COOKIE_NAME"] == a.config["SESSION_COOKIE_NAME"]


def test_sign_in_page_sets_the_named_cookie(app):
    r = app.test_client().get("/login")
    cookie = r.headers.get("Set-Cookie", "")
    assert cookie.startswith(app.config["SESSION_COOKIE_NAME"] + "=")


def test_cookie_names_can_be_set(tmp_path, monkeypatch):
    monkeypatch.setenv("TSPB_SESSION_COOKIE_NAME", "custom_session")
    monkeypatch.setenv("TSPB_REMEMBER_COOKIE_NAME", "custom_remember")
    app = _new_app(tmp_path, monkeypatch, "secret-one", "d")
    assert app.config["SESSION_COOKIE_NAME"] == "custom_session"
    assert app.config["REMEMBER_COOKIE_NAME"] == "custom_remember"
