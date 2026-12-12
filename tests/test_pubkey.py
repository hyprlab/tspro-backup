# SPDX-License-Identifier: AGPL-3.0-or-later
"""The public-key envelopes: the current hybrid ``TSPEPK02`` and the legacy
``TSPEPK01``, which must keep decrypting."""
import base64
import hashlib
import json
import os

import pytest

from app import pubkey as p

HERE = os.path.dirname(os.path.abspath(__file__))
VECTORS = json.load(open(os.path.join(HERE, "pubkey_vectors.json")))
PLAIN = base64.b64decode(VECTORS["plaintext_b64"])
M = p._BLOCK
H = p.HEADER_LEN
S = p._SEALED


def _write(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


def _roundtrip(tmp_path, data, pub, priv):
    src = _write(tmp_path, "plain", data)
    enc, out = str(tmp_path / "enc"), str(tmp_path / "out")
    p.encrypt_to_pubkey(src, enc, pub)
    p.decrypt_with_privkey(enc, out, priv)
    return enc, open(out, "rb").read()


def _rejects(tmp_path, blob, priv):
    src = _write(tmp_path, "bad.enc", blob)
    with pytest.raises((p.E2EEDecryptError, p.E2EEKeyError)):
        p.decrypt_with_privkey(src, str(tmp_path / "bad.out"), priv)


def _flip(blob, i):
    b = bytearray(blob)
    b[i] ^= 1
    return bytes(b)


# ── keys ────────────────────────────────────────────────────────────────
def test_new_keypairs_are_hybrid():
    pub, priv = p.generate_keypair()
    assert pub.startswith("tsppk2_") and priv.startswith("tspsk2_")
    assert p.key_version(pub) == p.key_version(priv) == 2
    assert p.is_post_quantum(pub) and p.algorithm(pub) == "TSPEPK02"
    assert p.public_from_private(priv) == pub
    assert len(priv) == 50  # a 32-byte seed: no longer than a legacy key
    assert len(p.fingerprint(pub).replace(":", "")) == 40
    assert p.generate_keypair()[0] != pub


def test_legacy_keys_still_recognised():
    pub, priv = p.generate_keypair_v1()
    assert p.key_version(pub) == p.key_version(priv) == 1
    assert not p.is_post_quantum(pub) and p.algorithm(pub) == "TSPEPK01"
    assert p.public_from_private(priv) == pub
    assert len(p.fingerprint(pub).replace(":", "")) == 16


@pytest.mark.parametrize("bad", ["", "nonsense", "tspsk2_AAAA", "tspsk_AAAA", "tspsk2_" + "A" * 80])
def test_bad_private_keys_rejected(bad):
    with pytest.raises(p.E2EEKeyError):
        p.public_from_private(bad)


@pytest.mark.parametrize("bad", ["", "tsppk2_AAAA", "tsppk_AAAA",
                                 "tsppk2_" + p._b64e(b"\0" * p._PUB_LEN)])
def test_bad_public_keys_rejected(tmp_path, bad):
    src = _write(tmp_path, "plain", b"x")
    with pytest.raises(p.E2EEKeyError):
        p.encrypt_to_pubkey(src, str(tmp_path / "enc"), bad)


def test_fingerprint_of_nothing():
    assert p.fingerprint("") == p.fingerprint("tsppk2_AAAA") == p.fingerprint("nonsense") == "—"


# ── known answers: the formats are pinned ──────────────────────────────
def test_known_answer_v2(tmp_path):
    v = VECTORS["v2"]
    pub = p.public_from_private(v["private_key"])
    assert hashlib.sha256(pub.encode()).hexdigest() == v["public_key_sha256"]
    assert p.fingerprint(pub) == v["fingerprint"]
    enc = _write(tmp_path, "kat.enc", base64.b64decode(v["envelope_b64"]))
    assert p.envelope_version(enc) == 2
    assert p.envelope_problem(enc, pub) is None
    assert p.envelope_key_hint(enc) == v["fingerprint"][:19]
    p.decrypt_with_privkey(enc, str(tmp_path / "kat.out"), v["private_key"])
    assert (tmp_path / "kat.out").read_bytes() == PLAIN


def test_known_answer_v1_from_released_code(tmp_path):
    v = VECTORS["v1"]
    assert p.public_from_private(v["private_key"]) == v["public_key"]
    assert p.fingerprint(v["public_key"]) == v["fingerprint"]
    enc = _write(tmp_path, "kat1.enc", base64.b64decode(v["envelope_b64"]))
    assert p.envelope_version(enc) == 1
    assert p.envelope_problem(enc, v["public_key"]) is None
    p.decrypt_with_privkey(enc, str(tmp_path / "kat1.out"), v["private_key"])
    assert (tmp_path / "kat1.out").read_bytes() == PLAIN


def test_both_copies_of_the_module_match():
    """tspro and tspro-backup must carry the same file. Checked where both
    repositories sit side by side, as on the maintainer's machine."""
    other = os.path.join(os.path.dirname(HERE), "..", "tspro", "app", "pubkey.py")
    if not os.path.exists(other):
        pytest.skip("no sibling tspro checkout")
    mine = os.path.join(os.path.dirname(HERE), "app", "pubkey.py")
    assert open(mine, "rb").read() == open(other, "rb").read(), \
        "app/pubkey.py differs from ../tspro/app/pubkey.py"


# ── round trips ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", [0, 1, M - 1, M, M + 1, 3 * M, 3 * M + 12345])
def test_roundtrip_v2(tmp_path, size):
    pub, priv = p.generate_keypair()
    data = os.urandom(size)
    enc, out = _roundtrip(tmp_path, data, pub, priv)
    assert out == data
    chunks = max(1, -(-size // M))
    assert os.path.getsize(enc) == H + size + 16 * chunks
    assert p.envelope_version(enc) == 2 and p.is_encrypted(enc)
    assert p.envelope_problem(enc, pub) is None
    assert p.file_is_well_formed_envelope(enc)


@pytest.mark.parametrize("size", [0, 1, M + 1])
def test_roundtrip_v1(tmp_path, size):
    pub, priv = p.generate_keypair_v1()
    data = os.urandom(size)
    enc, out = _roundtrip(tmp_path, data, pub, priv)
    assert out == data
    assert p.envelope_version(enc) == 1 and p.file_is_well_formed_envelope(enc)


def test_two_encryptions_differ(tmp_path):
    pub, _ = p.generate_keypair()
    src = _write(tmp_path, "plain", b"same")
    p.encrypt_to_pubkey(src, str(tmp_path / "a"), pub)
    p.encrypt_to_pubkey(src, str(tmp_path / "b"), pub)
    assert (tmp_path / "a").read_bytes() != (tmp_path / "b").read_bytes()


# ── tampering ───────────────────────────────────────────────────────────
@pytest.fixture()
def sealed(tmp_path):
    pub, priv = p.generate_keypair()
    data = os.urandom(3 * M + 500)
    enc, _ = _roundtrip(tmp_path, data, pub, priv)
    return pub, priv, data, open(enc, "rb").read()


@pytest.mark.parametrize("name,mutate", [
    ("magic", lambda b: _flip(b, 0)),
    ("key id", lambda b: _flip(b, 9)),
    ("ML-KEM ciphertext", lambda b: _flip(b, 100)),
    ("ephemeral X25519 key", lambda b: _flip(b, H - 5)),
    ("first chunk", lambda b: _flip(b, H + 10)),
    ("last tag", lambda b: _flip(b, len(b) - 1)),
    ("cut at a chunk boundary", lambda b: b[:H + 2 * S]),
    ("cut to one chunk", lambda b: b[:H + S]),
    ("cut mid chunk", lambda b: b[:-7]),
    ("header only", lambda b: b[:H]),
    ("shorter than a tag", lambda b: b[:H + 5]),
    ("bytes appended", lambda b: b + b"x" * 40),
    ("chunk appended", lambda b: b + b[H:H + S]),
    ("chunks swapped", lambda b: b[:H] + b[H + S:H + 2 * S] + b[H:H + S] + b[H + 2 * S:]),
    ("first chunk removed", lambda b: b[:H] + b[H + S:]),
])
def test_tampering_rejected(tmp_path, sealed, name, mutate):
    _, priv, _, blob = sealed
    _rejects(tmp_path, mutate(blob), priv)


def test_spliced_archives_rejected(tmp_path, sealed):
    pub, priv, _, blob = sealed
    other_src = _write(tmp_path, "other", os.urandom(2 * M))
    p.encrypt_to_pubkey(other_src, str(tmp_path / "other.enc"), pub)
    other = (tmp_path / "other.enc").read_bytes()
    _rejects(tmp_path, other[:H] + blob[H:], priv)
    _rejects(tmp_path, blob[:H] + other[H:], priv)


def test_wrong_key_rejected_and_named(tmp_path, sealed):
    pub, _, _, blob = sealed
    _, other_priv = p.generate_keypair()
    src = _write(tmp_path, "bad.enc", blob)
    with pytest.raises(p.E2EEDecryptError) as exc:
        p.decrypt_with_privkey(src, str(tmp_path / "o"), other_priv)
    # The error names the key the archive needs.
    assert p.fingerprint(pub)[:19] in str(exc.value)


def test_no_plaintext_from_an_unverified_chunk(tmp_path, sealed):
    _, priv, data, blob = sealed
    src = _write(tmp_path, "bad.enc", _flip(blob, H + S + 10))
    out = tmp_path / "partial"
    with pytest.raises(p.E2EEDecryptError):
        p.decrypt_with_privkey(src, str(out), priv)
    assert out.read_bytes() == data[:M]


def test_key_generation_mismatch_is_explained(tmp_path):
    pub2, priv2 = p.generate_keypair()
    pub1, priv1 = p.generate_keypair_v1()
    src = _write(tmp_path, "plain", b"hello")
    p.encrypt_to_pubkey(src, str(tmp_path / "e2"), pub2)
    p.encrypt_to_pubkey(src, str(tmp_path / "e1"), pub1)
    with pytest.raises(p.E2EEDecryptError, match="post-quantum key"):
        p.decrypt_with_privkey(str(tmp_path / "e2"), str(tmp_path / "o"), priv1)
    with pytest.raises(p.E2EEDecryptError, match="older key"):
        p.decrypt_with_privkey(str(tmp_path / "e1"), str(tmp_path / "o"), priv2)
    with pytest.raises(p.E2EEKeyError):
        p.decrypt_with_privkey(str(tmp_path / "e2"), str(tmp_path / "o"), pub2)


# ── what the server can check without a private key ────────────────────
def test_envelope_problem(tmp_path):
    pub2, _ = p.generate_keypair()
    other2, _ = p.generate_keypair()
    pub1, _ = p.generate_keypair_v1()
    src = _write(tmp_path, "plain", os.urandom(1000))
    e2, e1 = str(tmp_path / "e2"), str(tmp_path / "e1")
    p.encrypt_to_pubkey(src, e2, pub2)
    p.encrypt_to_pubkey(src, e1, pub1)
    assert p.envelope_problem(e2, pub2) is None
    assert p.envelope_problem(e1, pub1) is None
    assert "different key" in p.envelope_problem(e2, other2)
    assert "older TSPEPK01 envelope" in p.envelope_problem(e1, pub2)
    assert "older TSPEPK01 key" in p.envelope_problem(e2, pub1)
    assert "not a TS Pro Backup" in p.envelope_problem(src)
    assert "not a TS Pro Backup" in p.envelope_problem(_write(tmp_path, "tiny", b"abc"))
    cut = _write(tmp_path, "cut", open(e2, "rb").read()[:H + 3])
    assert "truncated" in p.envelope_problem(cut)
    assert not p.file_is_well_formed_envelope(cut)
    assert p.envelope_version(src) == 0 and not p.is_encrypted(src)
    assert p.head_is_e2ee(b"TSPEPK01") and p.head_is_e2ee(b"TSPEPK02xx") and not p.head_is_e2ee(b"PK\x03\x04")
