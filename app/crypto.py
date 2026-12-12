# SPDX-License-Identifier: AGPL-3.0-or-later
"""Encryption of secrets stored in the database.

Mirrors TS Pro's ``app/crypto.py``. The Cloudflare Turnstile secret, each
site's restore token and the short-lived one-time reveals are stored in
``*_enc`` columns, encrypted with AES-256-GCM. A stored value is::

    b'TSPS2:' + base64url(nonce (12 bytes) || ciphertext || tag (16 bytes))

The AES key is derived with HKDF-SHA512 from the install's key:
``TSPB_FERNET_KEY`` if set, otherwise ``secret.key`` in the data
directory, generated once and reused on every boot. The names date from
when the values were Fernet tokens; the key is the same one. Losing it
(or changing ``TSPB_FERNET_KEY``) makes previously-stored secrets
unreadable: re-enter them to recover.

Before 2.0 the values were Fernet tokens (AES-128-CBC with HMAC-SHA256)
under that key. Those are still read, and ``reencrypt_legacy_secrets``
rewrites them at boot.
"""
import base64
import logging
import os
import sqlite3
import time

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from flask import current_app

logger = logging.getLogger(__name__)

PREFIX = b"TSPS2:"
_NONCE_LEN = 12
_HKDF_INFO = b"tspro-backup stored secrets v2 aes-256-gcm"
# The database as it was before its secrets were re-encrypted, in the data
# directory. It is what a return to 1.x would restore.
PRE_UPGRADE_COPY = "tspro_backup-before-2.0.db"


def _aes_key(fernet_key: bytes) -> bytes:
    """The 256-bit AES key for an install key (a Fernet key: 32 random
    bytes, base64url)."""
    raw = base64.urlsafe_b64decode(fernet_key)
    return HKDF(algorithm=hashes.SHA512(), length=32, salt=None, info=_HKDF_INFO).derive(raw)


def init_fernet(app):
    key = os.environ.get("TSPB_FERNET_KEY")
    if not key:
        data_dir = app.config["DATA_DIR"]
        path = os.path.join(data_dir, "secret.key")
        if os.path.exists(path):
            with open(path, "rb") as f:
                key = f.read().decode()
        else:
            key = Fernet.generate_key().decode()
            with open(path, "wb") as f:
                f.write(key.encode())
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
    key = key.strip().encode() if isinstance(key, str) else key.strip()
    # Fernet reads values stored before 2.0; AES-256-GCM is what is written.
    app.config["FERNET"] = Fernet(key)
    app.config["SECRETS_AEAD"] = AESGCM(_aes_key(key))


def _as_bytes(token) -> bytes:
    if isinstance(token, str):
        return token.encode()
    return bytes(token)


def is_legacy(token) -> bool:
    """True for a stored value that is not in the current format."""
    return bool(token) and not _as_bytes(token).startswith(PREFIX)


def _seal(aead, value: str) -> bytes:
    nonce = os.urandom(_NONCE_LEN)
    sealed = aead.encrypt(nonce, (value or "").encode(), PREFIX)
    return PREFIX + base64.urlsafe_b64encode(nonce + sealed)


def encrypt(value: str) -> bytes:
    return _seal(current_app.config["SECRETS_AEAD"], value)


def decrypt(token: bytes) -> str:
    if not token:
        return ""
    try:
        token = _as_bytes(token)
        if token.startswith(PREFIX):
            blob = base64.urlsafe_b64decode(token[len(PREFIX):])
            return current_app.config["SECRETS_AEAD"].decrypt(
                blob[:_NONCE_LEN], blob[_NONCE_LEN:], PREFIX).decode()
        return current_app.config["FERNET"].decrypt(token).decode()
    except Exception:
        try:
            current_app.logger.warning(
                "Stored secret could not be decrypted — encrypted column unreadable. "
                "Most likely cause: TSPB_FERNET_KEY or secret.key was "
                "changed after this value was stored. Re-enter the affected "
                "secret to re-encrypt under the current key."
            )
        except Exception:
            pass
        return ""


def _claim(partial) -> bool:
    """Create ``partial`` exclusively, so that of the workers booting at the
    same moment only one makes the copy. A partial older than five minutes
    was left by a boot that died mid-copy and is replaced."""
    for _ in range(2):
        try:
            os.close(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            return True
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(partial) < 300:
                    return False
                os.unlink(partial)
            except OSError:
                return False
    return False


def _copy_before_upgrade(app) -> bool:
    """Copy the database, once, before any stored secret is rewritten. True
    when the copy exists afterwards; False when it could not be made, or
    another worker is making it right now (that worker does the rewrite)."""
    target = os.path.join(app.config["DATA_DIR"], PRE_UPGRADE_COPY)
    partial = target + ".partial"
    if os.path.exists(target):
        return True
    if not _claim(partial):
        return False
    src = dst = None
    try:
        if os.path.exists(target):  # finished by another worker since the check above
            return True
        src = sqlite3.connect(app.config["DB_PATH"])
        dst = sqlite3.connect(partial)
        src.backup(dst)
        dst.close()
        dst = None
        os.replace(partial, target)
        logger.warning("wrote %s before re-encrypting stored secrets", target)
        return True
    except Exception as e:  # noqa: BLE001
        logger.error("could not copy the database before re-encrypting stored secrets: %s", e)
        return False
    finally:
        for conn in (dst, src):
            if conn is not None:
                try:
                    conn.close()
                except Exception:  # noqa: BLE001
                    pass
        try:
            os.unlink(partial)
        except OSError:
            pass


def reencrypt_legacy_secrets(app):
    """Rewrite every stored secret still in the pre-2.0 Fernet format as
    AES-256-GCM. Runs at each boot and does nothing once none are left.

    A value that the current key cannot open (the key was changed since)
    is left as it is. Before the first rewrite the database is copied to
    ``tspro_backup-before-2.0.db`` in the data directory: an older version
    cannot read the new format, so that copy is the way back. No copy, no
    rewrite.

    Returns ``(rewritten, unreadable)``. Never raises."""
    from sqlalchemy import LargeBinary, select, update
    from .models import db
    try:
        fernet, aead = app.config["FERNET"], app.config["SECRETS_AEAD"]
        pending = []
        for table in db.metadata.sorted_tables:
            cols = [c for c in table.columns
                    if c.name.endswith("_enc") and isinstance(c.type, LargeBinary)]
            keys = list(table.primary_key.columns)
            if not cols or len(keys) != 1:
                continue
            for row in db.session.execute(select(keys[0], *cols)):
                for col, value in zip(cols, row[1:]):
                    if is_legacy(value):
                        pending.append((table, keys[0], row[0], col, bytes(value)))
        db.session.rollback()
        if not pending:
            return 0, 0
        if not _copy_before_upgrade(app):
            return 0, 0
        rewritten = unreadable = 0
        for table, key, row_id, col, old in pending:
            try:
                plain = fernet.decrypt(old).decode()
            except Exception:  # noqa: BLE001
                unreadable += 1
                continue
            # Only if the value is still the one read: another worker
            # booting at the same moment may have rewritten it already.
            done = db.session.execute(
                update(table).where(key == row_id, col == old)
                .values({col.name: _seal(aead, plain)}))
            rewritten += done.rowcount or 0
        db.session.commit()
        if rewritten:
            logger.warning("re-encrypted %d stored secret(s) with AES-256-GCM", rewritten)
        if unreadable:
            logger.warning(
                "%d stored secret(s) could not be read with the current key and were "
                "left as they are; re-enter them in the console", unreadable)
        return rewritten, unreadable
    except Exception:  # noqa: BLE001
        db.session.rollback()
        logger.exception("re-encrypting stored secrets failed; they stay readable as they are")
        return 0, 0
