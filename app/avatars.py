# SPDX-License-Identifier: AGPL-3.0-or-later
"""Account photos: a small square JPEG on the account's own row, so it is
backed up and deleted with the account. The same as Hyprapp's ``avatars.py``.

The browser crops and scales the photo before sending it (``account.js``), so
the server needs no image library: it takes only a JPEG and reads its
dimensions, which keeps out scripts (SVG) and pictures that are small to send
but huge to draw.
"""
import hashlib

from flask import Blueprint, Response, abort, jsonify, request
from flask_login import current_user, login_required

from .models import AdminUser, db

bp = Blueprint("avatars", __name__)

MAX_BYTES = 256 * 1024
MAX_SIDE = 512
# Tables (DHT, DAC, DQT, DRI), application data and comments.
SEGMENTS = {0xC4, 0xCC, 0xDB, 0xDD, *range(0xE0, 0xF0), 0xFE}


def jpeg_size(data):
    """A JPEG's ``(width, height)`` from its frame header; None for anything
    else, down to padding a browser would skip and so read a different header."""
    if not data.startswith(b"\xff\xd8"):
        return None
    at = 2
    while at + 9 <= len(data) and data[at] == 0xFF:
        marker = data[at + 1]
        # SOF0 to SOF15, less the three of that range that aren't frames.
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(data[at + 7:at + 9], "big"), int.from_bytes(data[at + 5:at + 7], "big")
        # Only the segments that may stand before the frame, each with a length.
        if marker not in SEGMENTS:
            return None
        at += 2 + int.from_bytes(data[at + 2:at + 4], "big")
    return None


@bp.route("/account/photo", methods=["POST"])
@login_required
def save():
    """The JPEG is the request's body."""
    data = request.stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        return jsonify(ok=False, error="That photo is too large."), 413
    size = jpeg_size(data)
    if not size or not all(0 < side <= MAX_SIDE for side in size):
        return jsonify(ok=False, error=f"The photo must be a JPEG of at most {MAX_SIDE} by {MAX_SIDE} pixels."), 400
    current_user.avatar = data
    current_user.avatar_tag = hashlib.sha256(data).hexdigest()[:12]
    db.session.commit()
    return jsonify(ok=True, url=current_user.avatar_url)


@bp.route("/account/photo/delete", methods=["POST"])
@login_required
def remove():
    current_user.avatar = current_user.avatar_tag = None
    db.session.commit()
    return jsonify(ok=True)


@bp.route("/users/<int:uid>/photo")
@login_required
def photo(uid):
    """One's own photo, or anyone's for an admin, who sees them in the user
    list."""
    if uid != current_user.id and not current_user.is_admin():
        abort(404)
    user = db.session.get(AdminUser, uid)
    if user is None or not user.avatar:
        abort(404)
    resp = Response(user.avatar, mimetype="image/jpeg")
    # The URL carries the photo's tag, so a new photo has a new URL.
    resp.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    return resp
