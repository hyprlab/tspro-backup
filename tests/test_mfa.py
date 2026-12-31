# SPDX-License-Identifier: AGPL-3.0-or-later
"""Two-factor sign-in: the codes, the second step, setting it up, and who can
turn it off."""
import re
import time

import pytest
from conftest import ADMIN_PASSWORD

from app import totp
from app.crypto import decrypt
from app.models import AdminUser, LoginAttempt, db

BOB = {"username": "bob", "password": "bob-password-1"}
SIGNED_IN = "/"


def code_for(secret, steps=0):
    return totp._hotp(secret, int(time.time()) // totp.PERIOD + steps)


def wrong(secret):
    """A code that none of the accepted steps shows."""
    near = {code_for(secret, s) for s in range(-3, 4)}
    return next(c for c in ("000000", "111111", "222222", "333333", "444444", "555555", "666666", "777777")
                if c not in near)


def user(username="admin"):
    return AdminUser.query.filter_by(username=username).one()


def change(app, username="admin", **values):
    with app.app_context():
        for k, v in values.items():
            setattr(user(username), k, v)
        db.session.commit()


def enroll(app, username="admin"):
    """Two-factor on, set up beforehand; returns (secret, recovery codes)."""
    secret = totp.generate_secret()
    with app.app_context():
        codes = user(username).enroll_mfa(secret)
        db.session.commit()
    return secret, codes


def password_step(client, username="admin", password=ADMIN_PASSWORD, nxt=""):
    r = client.post("/login" + nxt, data={"username": username, "password": password})
    return r.headers.get("Location")


def signed_in(client):
    return client.get("/").status_code == 200


@pytest.fixture()
def bob(app, logged_in):
    assert logged_in.post("/users", data={**BOB, "role": "user"}).get_json()["ok"]
    with app.app_context():
        return user("bob").id


# ── Codes ──────────────────────────────────────────────────────────────
def test_the_codes_of_rfc_6238():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
    for at, code in ((59, "287082"), (1111111109, "081804"), (2000000000, "279037")):
        assert totp.verify(secret, code, at=at)
        assert totp.verify(secret, code, at=at + 30)
        assert not totp.verify(secret, code, at=at + 90)
    assert totp.verify(secret, " 287 082 ", at=59)


@pytest.mark.parametrize("code", ["", "28708", "2870822", "abcdef", "２８７０８２", "²²²²²²"])
def test_what_is_no_code_is_refused(code):
    assert not totp.verify("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", code, at=59)


def test_the_secret_is_stored_encrypted(app):
    secret, codes = enroll(app)
    with app.app_context():
        assert user().mfa_secret_enc.startswith(b"TSPS2:")
        assert decrypt(user().mfa_secret_enc) == secret
        assert not any(c in user().mfa_recovery_codes_json for c in codes)


# ── The second step ────────────────────────────────────────────────────
def test_the_password_alone_does_not_sign_in(app, client):
    secret, _ = enroll(app)
    assert password_step(client, nxt="?next=/backups") == "/mfa"
    assert not signed_in(client)
    r = client.post("/mfa", data={"code": wrong(secret)})
    assert r.status_code == 200 and "That code isn&#39;t right." in r.get_data(as_text=True)
    assert not signed_in(client)
    assert client.post("/mfa", data={"code": code_for(secret)}).headers["Location"] == "/backups"
    assert signed_in(client)


def test_a_recovery_code_works_once(app, client):
    _, codes = enroll(app)
    typed = codes[0].lower().replace("-", " ")
    password_step(client)
    assert client.post("/mfa", data={"code": typed}).headers["Location"] == SIGNED_IN
    again = app.test_client()
    password_step(again)
    assert again.post("/mfa", data={"code": codes[0]}).status_code == 200
    assert not signed_in(again)
    with app.app_context():
        assert user().recovery_codes_left() == 9


def test_the_second_step_needs_the_first(client):
    for path in ("/mfa", "/mfa-setup"):
        assert client.get(path).headers["Location"] == "/login"
        assert client.post(path, data={"code": "123456", "action": "finish"}).headers["Location"] == "/login"


def test_the_first_step_runs_out(app, client, monkeypatch):
    secret, _ = enroll(app)
    password_step(client)
    now = time.time()
    monkeypatch.setattr("app.mfa.time.time", lambda: now + 601)
    assert client.post("/mfa", data={"code": code_for(secret)}).headers["Location"] == "/login"
    assert not signed_in(client)


def test_a_password_change_ends_the_first_step(app, client):
    secret, _ = enroll(app)
    password_step(client)
    change(app, session_epoch=1)
    assert client.post("/mfa", data={"code": code_for(secret)}).headers["Location"] == "/login"


def test_guessing_codes_locks_the_account(app, client):
    secret, _ = enroll(app)
    password_step(client)
    for _ in range(4):
        client.post("/mfa", data={"code": wrong(secret)})
    # The password again doesn't clear the count.
    assert password_step(client) == "/mfa"
    client.post("/mfa", data={"code": wrong(secret)})
    r = client.post("/mfa", data={"code": code_for(secret)})
    assert r.status_code == 429 and not signed_in(client)
    assert client.post("/login", data={"username": "admin", "password": ADMIN_PASSWORD}).status_code == 429


def test_signing_in_clears_the_count(app, client):
    secret, _ = enroll(app)
    password_step(client)
    client.post("/mfa", data={"code": wrong(secret)})
    client.post("/mfa", data={"code": code_for(secret)})
    with app.app_context():
        assert LoginAttempt.query.filter_by(username="admin").count() == 0


# ── Setting it up while signing in ─────────────────────────────────────
def wizard_secret(client):
    page = client.get("/mfa-setup")
    assert page.headers["Cache-Control"] == "no-store"
    return re.search(r'id="mfa-secret">([A-Z2-7]{32})<', page.get_data(as_text=True)).group(1)


def test_an_admin_has_to_set_it_up(app, client):
    change(app, mfa_required=True)
    assert password_step(client) == "/mfa-setup"
    secret = wizard_secret(client)
    assert wizard_secret(client) == secret  # a reload keeps it
    for action in ("skip", "finish"):
        client.post("/mfa-setup", data={"action": action})
        assert not signed_in(client)
    client.post("/mfa-setup", data={"action": "enroll", "code": wrong(secret)})
    r = client.post("/mfa-setup", data={"action": "enroll", "code": code_for(secret)})
    assert len(re.findall(r"<li>[A-Z2-9]{5}-[A-Z2-9]{5}</li>", r.get_data(as_text=True))) == 10
    assert not signed_in(client)  # not before the codes were seen
    assert client.post("/mfa-setup", data={"action": "finish"}).headers["Location"] == SIGNED_IN
    assert signed_in(client)


def test_the_secret_is_not_readable_in_the_cookie(app, client):
    from test_reveal_once import _session_cookie_payloads
    change(app, mfa_required=True)
    password_step(client)
    secret = wizard_secret(client)
    assert not any(secret in p for p in _session_cookie_payloads(client))


def test_a_session_left_at_the_setup_page_cannot_skip_the_code(app, client):
    """Someone with only the password, waiting while the owner sets it up."""
    change(app, mfa_required=True)
    password_step(client)
    client.get("/mfa-setup")
    enroll(app)
    for action in ("finish", "skip", "enroll"):
        assert client.post("/mfa-setup", data={"action": action}).headers["Location"] == "/mfa"
        assert not signed_in(client)
    assert client.get("/mfa-setup").headers["Location"] == "/mfa"
    assert not signed_in(client)


def test_each_visit_gets_its_own_secret(app, client):
    change(app, mfa_required=True)
    other = app.test_client()
    password_step(client)
    password_step(other)
    assert wizard_secret(client) != wizard_secret(other)


def test_a_user_can_skip_it_until_next_time(app, bob):
    change(app, "bob", mfa_required=True)
    client = app.test_client()
    assert password_step(client, **BOB) == "/mfa-setup"
    assert client.post("/mfa-setup", data={"action": "skip"}).headers["Location"] == SIGNED_IN
    assert signed_in(client)
    assert password_step(app.test_client(), **BOB) == "/mfa-setup"


# ── Settings ───────────────────────────────────────────────────────────
def test_turning_it_on_in_settings(app, logged_in):
    begun = logged_in.post("/settings/mfa/begin").get_json()
    assert begun["qr"].startswith("data:image/svg+xml;base64,")
    assert logged_in.post("/settings/mfa/enable", data={"code": wrong(begun["secret"])}).status_code == 400
    with app.app_context():
        assert user().mfa_state == "off"
    r = logged_in.post("/settings/mfa/enable", data={"code": code_for(begun["secret"])})
    assert r.get_json()["mfa"] == "on" and len(r.get_json()["recovery_codes"]) == 10
    assert r.headers["Cache-Control"] == "no-store"
    assert logged_in.post("/settings/mfa/begin").status_code == 400
    assert logged_in.post("/settings/mfa/enable", data={"code": "123456"}).status_code == 400


def test_new_recovery_codes_need_the_password_and_replace_the_old(app, logged_in):
    _, old = enroll(app)
    assert logged_in.post("/settings/mfa/recovery-codes", data={"password": "nope"}).status_code == 400
    new = logged_in.post("/settings/mfa/recovery-codes", data={"password": ADMIN_PASSWORD}).get_json()["recovery_codes"]
    with app.app_context():
        assert not user().check_second_factor(old[0])
        assert user().check_second_factor(new[0]) == "recovery"


def test_an_admin_cannot_turn_it_off(app, logged_in):
    enroll(app)
    assert logged_in.post("/settings/mfa/disable", data={"password": ADMIN_PASSWORD}).status_code == 400
    with app.app_context():
        assert user().mfa_state == "on"


def test_a_user_can_turn_it_off_with_their_password(app, bob):
    client = app.test_client()
    password_step(client, **BOB)
    enroll(app, "bob")
    assert client.post("/settings/mfa/disable", data={"password": "nope"}).status_code == 400
    assert client.post("/settings/mfa/disable", data=BOB).get_json()["mfa"] == "off"
    assert password_step(app.test_client(), **BOB) == SIGNED_IN


# ── Other people's accounts ────────────────────────────────────────────
def test_new_admins_must_have_it_and_users_need_not(app, logged_in, bob):
    r = logged_in.post("/users", data={"username": "<ada>", "password": "ada-password-1", "role": "admin"})
    assert 'data-mfa="pending"' in r.get_json()["row"] and "&lt;ada&gt;" in r.get_json()["row"]
    with app.app_context():
        assert user("bob").mfa_state == "off"


def test_an_admin_requires_and_clears_it(app, logged_in, bob):
    url = f"/users/{bob}/mfa"
    assert logged_in.post(url, data={"action": "require"}).get_json()["mfa"] == "pending"
    enroll(app, "bob")
    assert logged_in.post(url).status_code == 400
    assert logged_in.post(url, data={"action": "clear"}).get_json()["mfa"] == "off"
    with app.app_context():
        assert user("bob").mfa_secret_enc is None and user("bob").recovery_codes_left() == 0


def test_clearing_an_admins_makes_them_set_it_up_again(app, logged_in, bob):
    change(app, "bob", role="admin")
    enroll(app, "bob")
    assert logged_in.post(f"/users/{bob}/mfa", data={"action": "clear"}).get_json()["mfa"] == "pending"


def test_not_ones_own_and_not_by_a_user(app, logged_in, bob):
    with app.app_context():
        admin = user().id
    assert logged_in.post(f"/users/{admin}/mfa", data={"action": "clear"}).status_code == 400
    client = app.test_client()
    password_step(client, **BOB)
    assert client.post(f"/users/{admin}/mfa", data={"action": "clear"}).status_code == 403


# ── The install ────────────────────────────────────────────────────────
def test_the_command_lets_a_locked_out_admin_back_in(app, client):
    enroll(app)
    run = app.test_cli_runner().invoke
    assert run(args=["mfa-reset", "nobody"]).exit_code != 0
    assert "sets it up again" in run(args=["mfa-reset", "admin"]).output
    assert password_step(client) == "/mfa-setup"


def _boot(tmp_path, monkeypatch, debug):
    monkeypatch.setenv("TSPB_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("TSPB_DEBUG", debug)
    monkeypatch.setenv("TSPB_SECRET_KEY", "test-secret")
    from app import create_app
    return create_app()


def test_the_first_admin_must_have_it(tmp_path, monkeypatch):
    app = _boot(tmp_path, monkeypatch, "0")
    with app.app_context():
        assert user().mfa_state == "pending"


def test_an_upgrade_leaves_accounts_as_they_are(tmp_path, monkeypatch):
    app = _boot(tmp_path, monkeypatch, "0")
    with app.app_context():
        for col in ("mfa_required", "mfa_enabled", "mfa_secret_enc", "mfa_recovery_codes_json",
                    "avatar", "avatar_tag"):
            db.session.execute(db.text(f"ALTER TABLE admin_user DROP COLUMN {col}"))
        db.session.commit()
    app = _boot(tmp_path, monkeypatch, "0")
    with app.app_context():
        assert user().mfa_state == "off" and user().avatar_url is None
