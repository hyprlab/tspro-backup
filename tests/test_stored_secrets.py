# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stored secrets in AES-256-GCM, the one-time rewrite of the Fernet values
an older version left, and SHA-512 signing of sessions and CSRF tokens."""
import hashlib
import os
import re

from cryptography.fernet import Fernet
from flask.sessions import SecureCookieSessionInterface
from itsdangerous import URLSafeTimedSerializer

from conftest import ADMIN_PASSWORD, make_site

from app import crypto


def test_new_values_are_aes_256_gcm(app):
    with app.app_context():
        token = crypto.encrypt("s3cret value")
        assert token.startswith(b"TSPS2:") and not crypto.is_legacy(token)
        assert crypto.decrypt(token) == "s3cret value"
        assert crypto.encrypt("s3cret value") != token  # fresh nonce each time
        assert crypto.decrypt(token[:-4] + b"AAAA") == ""  # tampered: refused
        assert crypto.decrypt(b"") == "" and crypto.decrypt(None) == ""


def test_values_from_an_older_version_still_read(app):
    with app.app_context():
        old = app.config["FERNET"].encrypt(b"from 1.3")
        assert crypto.is_legacy(old)
        assert crypto.decrypt(old) == "from 1.3"
        assert crypto.decrypt(old.decode()) == "from 1.3"


def test_boot_rewrites_legacy_secrets_once(app):
    from app.models import Setting, Site, db
    site_id, _ = make_site(app)
    with app.app_context():
        fernet = app.config["FERNET"]
        site = db.session.get(Site, site_id)
        site.restore_token_enc = fernet.encrypt(b"tsprt_old-token")
        settings = Setting.get()
        settings.turnstile_secret_key_enc = fernet.encrypt(b"turnstile-secret")
        db.session.commit()

        copy = os.path.join(app.config["DATA_DIR"], crypto.PRE_UPGRADE_COPY)
        assert not os.path.exists(copy)
        assert crypto.reencrypt_legacy_secrets(app) == (2, 0)
        assert os.path.exists(copy)

        db.session.expire_all()
        site = db.session.get(Site, site_id)
        assert bytes(site.restore_token_enc).startswith(b"TSPS2:")
        assert site.restore_token == "tsprt_old-token"
        assert bytes(Setting.get().turnstile_secret_key_enc).startswith(b"TSPS2:")
        assert crypto.decrypt(Setting.get().turnstile_secret_key_enc) == "turnstile-secret"
        # Nothing left to do, and the copy is not overwritten.
        stamp = os.path.getmtime(copy)
        assert crypto.reencrypt_legacy_secrets(app) == (0, 0)
        assert os.path.getmtime(copy) == stamp


def test_a_value_under_another_key_is_left_alone(app):
    from app.models import Site, db
    site_id, _ = make_site(app)
    with app.app_context():
        foreign = Fernet(Fernet.generate_key()).encrypt(b"unreadable here")
        site = db.session.get(Site, site_id)
        site.restore_token_enc = foreign
        db.session.commit()
        assert crypto.reencrypt_legacy_secrets(app) == (0, 1)
        db.session.expire_all()
        assert bytes(db.session.get(Site, site_id).restore_token_enc) == foreign


def test_sessions_are_signed_with_sha512(app, client):
    assert app.session_interface.digest_method is hashlib.sha512
    # A session signed the old way (HMAC-SHA1) no longer signs anyone in.
    old_style = SecureCookieSessionInterface().get_signing_serializer(app)
    from app.models import AdminUser
    with app.app_context():
        admin_id = AdminUser.query.first().get_id()
    forged = old_style.dumps({"_user_id": admin_id, "_fresh": True})
    client.set_cookie(app.config.get("SESSION_COOKIE_NAME", "session"), forged)
    r = client.get("/sites")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_csrf_tokens_are_signed_with_sha512_and_still_work(app):
    app.config["WTF_CSRF_ENABLED"] = True
    client = app.test_client()
    page = client.get("/login").get_data(as_text=True)
    token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page).group(1)
    # The token verifies under SHA-512 and not under itsdangerous's SHA-1.
    sha512 = URLSafeTimedSerializer(app.secret_key, salt="wtf-csrf-token",
                                    signer_kwargs={"digest_method": hashlib.sha512})
    sha1 = URLSafeTimedSerializer(app.secret_key, salt="wtf-csrf-token",
                                  signer_kwargs={"digest_method": hashlib.sha1})
    assert sha512.loads(token)
    assert not sha1.loads_unsafe(token)[0]
    r = client.post("/login", data={"username": "admin", "password": ADMIN_PASSWORD,
                                    "csrf_token": token})
    assert r.status_code == 302 and "/login" not in r.headers["Location"]
    r = client.post("/login", data={"username": "admin", "password": ADMIN_PASSWORD})
    assert r.status_code == 400  # no token: still refused
