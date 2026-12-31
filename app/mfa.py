# SPDX-License-Identifier: AGPL-3.0-or-later
"""Two-factor sign-in, as in TS Pro: the code asked for after the password,
the setup page for accounts that must have it, and managing it in Settings.

A secret being set up is not on the account yet. It waits in the session,
encrypted, since Flask's session cookie is signed but readable."""
import time

import click
from flask import (Blueprint, current_app, flash, jsonify, redirect,
                   render_template, request, session, url_for)
from flask.cli import with_appcontext
from flask_login import current_user, login_required

from . import loginguard, totp
from .auth import PENDING, SETUP_SECRET, begin_sign_in, finish_sign_in, refuse_locked
from .crypto import decrypt, encrypt
from .models import AdminUser, db
from .routes import admin_required

bp = Blueprint("mfa", __name__)

ISSUER = "TS Pro Backup"
# How long the state between the password and the second step is good for:
# enough to fetch a phone, too short for someone else to finish it later.
PENDING_TTL = 600  # seconds
_WRONG_CODE = "That code didn't match. Check the app and try again."


@bp.after_request
def _no_store(resp):
    """These pages and answers carry secrets and recovery codes."""
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _setup_secret(fresh=False):
    """The secret being set up in this session; a new one if there is none."""
    secret = "" if fresh else decrypt(session.get(SETUP_SECRET))
    if not secret:
        secret = totp.generate_secret()
        session[SETUP_SECRET] = encrypt(secret).decode()
    return secret


def _qr(user, secret):
    return totp.qr_data_uri(totp.provisioning_uri(secret, user.username, ISSUER))


# ──────────────────────────────────────────────────────────────────────
# Signing in
# ──────────────────────────────────────────────────────────────────────
def _pending():
    """``(marker, user)`` for a sign-in whose password was right, or
    ``(None, None)``. A password changed since then ends it."""
    marker = session.get(PENDING)
    if not marker or time.time() - marker.get("ts", 0) > PENDING_TTL:
        return None, None
    user = AdminUser.by_session_id(marker.get("user"))
    return (marker, user) if user else (None, None)


def _expired():
    session.pop(PENDING, None)
    flash("Your sign-in timed out. Please sign in again.", "danger")
    return redirect(url_for("auth.login"))


@bp.route("/mfa", methods=["GET", "POST"])
def challenge():
    """The second step: a code from the app, or a recovery code."""
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    marker, user = _pending()
    if not user or not user.mfa_active():
        return _expired()
    if request.method == "POST":
        ip = request.remote_addr
        # The same lockout as the password's. The password step leaves the
        # count alone, so entering it again buys no further guesses.
        refused = refuse_locked(user.username, ip, "mfa_challenge.html")
        if refused:
            return refused
        found = user.check_second_factor(request.form.get("code") or "")
        if found:
            if found == "recovery":
                current_app.logger.warning(
                    "recovery code used username=%r ip=%s left=%d",
                    user.username, ip, user.recovery_codes_left())
            return finish_sign_in(user, marker.get("next"), marker.get("remember"))
        loginguard.record_failure(user.username, ip)
        current_app.logger.info("wrong two-factor code username=%r ip=%s", user.username, ip)
        flash("That code isn't right.", "danger")
    return render_template("mfa_challenge.html")


@bp.route("/mfa-setup", methods=["GET", "POST"])
def setup():
    """Setting two-factor up while signing in, for an account that must have
    it. An admin has to; anyone else can skip it until the next sign-in."""
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    marker, user = _pending()
    if not user:
        return _expired()

    # Only the session that set it up may go on without a code. For any other
    # that got as far as the password, the account now asks for one.
    if user.mfa_state != "pending":
        if marker.get("enrolled") and request.method == "POST":
            return finish_sign_in(user, marker.get("next"), marker.get("remember"))
        return begin_sign_in(user, marker.get("next"), marker.get("remember"))

    action = request.form.get("action")
    if action == "skip" and not user.is_admin():
        return finish_sign_in(user, marker.get("next"), marker.get("remember"))
    secret = _setup_secret()
    if action == "enroll":
        if totp.verify(secret, request.form.get("code") or ""):
            codes = user.enroll_mfa(secret)
            db.session.commit()
            session.pop(SETUP_SECRET, None)
            session[PENDING] = {**marker, "enrolled": True}
            return render_template("mfa_setup.html", recovery_codes=codes)
        flash(_WRONG_CODE, "danger")
    return render_template("mfa_setup.html", qr=_qr(user, secret), secret=secret,
                           must_enroll=user.is_admin())


# ──────────────────────────────────────────────────────────────────────
# Settings > Two-factor: one's own (AJAX/JSON)
# ──────────────────────────────────────────────────────────────────────
def _refuse(error):
    return jsonify(ok=False, error=error), 400


@bp.route("/settings/mfa/begin", methods=["POST"])
@login_required
def begin():
    if current_user.mfa_active():
        return _refuse("Two-factor authentication is already on.")
    secret = _setup_secret(fresh=True)
    return jsonify(ok=True, secret=secret, qr=_qr(current_user, secret))


@bp.route("/settings/mfa/enable", methods=["POST"])
@login_required
def enable():
    """Confirm the secret with a code from the app, then turn two-factor on."""
    if current_user.mfa_active():
        return _refuse("Two-factor authentication is already on.")
    secret = decrypt(session.get(SETUP_SECRET))
    if not secret:
        return _refuse("Setup expired. Start again.")
    if not totp.verify(secret, request.form.get("code") or ""):
        return _refuse(_WRONG_CODE)
    codes = current_user.enroll_mfa(secret)
    db.session.commit()
    session.pop(SETUP_SECRET, None)
    return jsonify(ok=True, mfa=current_user.mfa_state, recovery_codes=codes)


# These two ask for the password again, so an unlocked browser left behind
# can't be used to take the second factor off.
@bp.route("/settings/mfa/disable", methods=["POST"])
@login_required
def disable():
    if current_user.is_admin():
        return _refuse("Two-factor authentication is required for admins.")
    if not current_user.check_password(request.form.get("password") or ""):
        return _refuse("That password is incorrect.")
    current_user.clear_mfa()
    db.session.commit()
    return jsonify(ok=True, mfa=current_user.mfa_state)


@bp.route("/settings/mfa/recovery-codes", methods=["POST"])
@login_required
def recovery_codes():
    """A fresh set, replacing the old one."""
    if not current_user.mfa_active():
        return _refuse("Two-factor authentication isn't on.")
    if not current_user.check_password(request.form.get("password") or ""):
        return _refuse("That password is incorrect.")
    codes = current_user.new_recovery_codes()
    db.session.commit()
    return jsonify(ok=True, mfa=current_user.mfa_state, recovery_codes=codes)


# ──────────────────────────────────────────────────────────────────────
# Settings > Users: someone else's
# ──────────────────────────────────────────────────────────────────────
@bp.route("/users/<int:uid>/mfa", methods=["POST"])
@login_required
@admin_required
def user_mfa(uid):
    """Require two-factor of an account, or clear it (see ``clear_mfa``),
    which is also the way back in for someone who lost their phone."""
    user = AdminUser.query.get_or_404(uid)
    if user.id == current_user.id:
        # It would get around the password asked for above.
        return _refuse("Change your own under Settings > Two-factor.")
    action = request.form.get("action")
    if action == "require":
        user.mfa_required = True
    elif action == "clear":
        user.clear_mfa()
    else:
        return _refuse("Unknown action.")
    db.session.commit()
    return jsonify(ok=True, mfa=user.mfa_state)


@click.command("mfa-reset")
@click.argument("username")
@with_appcontext
def mfa_reset_command(username):
    """Clear an account's two-factor sign-in, for an admin who is locked out."""
    user = AdminUser.query.filter_by(username=username).first()
    if user is None:
        raise click.ClickException(f"No account named {username}.")
    user.clear_mfa()
    db.session.commit()
    click.echo(f"Two-factor cleared for {username}."
               + (" The next sign-in sets it up again." if user.mfa_required else ""))
