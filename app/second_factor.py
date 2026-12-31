# SPDX-License-Identifier: AGPL-3.0-or-later
"""Two-factor sign-in on an account, as in TS Pro's
``app/models/second_factor.py``."""
import json

from sqlalchemy import Boolean, Column, LargeBinary, Text

from . import totp


class SecondFactor:
    """A second factor from any standard authenticator app (TOTP).

    ``mfa_required`` is the master switch: set by an admin, by default on new
    admin accounts, and by enrolling. ``mfa_enabled`` says the account has
    enrolled, so a secret is stored. One that is required but not enrolled is
    shown a setup page at its next sign-in.

    The secret is stored encrypted. Recovery codes are a JSON list of
    single-use SHA-256 hashes; the codes themselves are shown once."""

    mfa_required = Column(Boolean, nullable=False, default=False)
    mfa_enabled = Column(Boolean, nullable=False, default=False)
    mfa_secret_enc = Column(LargeBinary)
    mfa_recovery_codes_json = Column(Text)

    def mfa_active(self):
        """Whether signing in asks for a code."""
        return bool(self.mfa_required and self.mfa_enabled and self.mfa_secret_enc)

    @property
    def mfa_state(self):
        """``on``, ``pending`` (required but not set up yet) or ``off``."""
        if self.mfa_active():
            return "on"
        return "pending" if self.mfa_required else "off"

    def enroll_mfa(self, secret_b32):
        """Turn two-factor on with this secret and return fresh recovery
        codes in plain text, to be shown exactly once."""
        from .crypto import encrypt
        self.mfa_secret_enc = encrypt(secret_b32)
        self.mfa_enabled = True
        self.mfa_required = True
        return self.new_recovery_codes()

    def new_recovery_codes(self):
        """A fresh set in plain text; the old ones stop working."""
        codes = totp.generate_recovery_codes()
        self.mfa_recovery_codes_json = json.dumps(totp.hash_recovery_codes(codes))
        return codes

    def clear_mfa(self):
        """Forget the secret and the codes. Two-factor is then off, except
        for an admin, who must have it: they set it up again at their next
        sign-in."""
        self.mfa_required = self.is_admin()
        self.mfa_enabled = False
        self.mfa_secret_enc = None
        self.mfa_recovery_codes_json = None

    def _recovery_hashes(self):
        try:
            return json.loads(self.mfa_recovery_codes_json or "[]")
        except (ValueError, TypeError):
            return []

    def recovery_codes_left(self):
        return len(self._recovery_hashes())

    def check_second_factor(self, code):
        """What a code is: ``"app"`` for the one the authenticator app shows,
        ``"recovery"`` for an unused recovery code, or ``""``. A recovery code
        is used up; the caller commits."""
        from .crypto import decrypt
        if totp.verify(decrypt(self.mfa_secret_enc), code):
            return "app"
        hashes, given = self._recovery_hashes(), totp.hash_recovery_code(code)
        if given not in hashes:
            return ""
        hashes.remove(given)
        self.mfa_recovery_codes_json = json.dumps(hashes)
        return "recovery"
