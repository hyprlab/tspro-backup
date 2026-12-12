# SPDX-License-Identifier: AGPL-3.0-or-later
"""The API side of the hybrid (TSPEPK02) keys: what a site is issued, what
/ping tells each generation of TS Pro, and what the upload gate accepts."""
import io
import os
import uuid

from conftest import make_site

from app import pubkey

NEW_CLIENT = {"X-TSPro-E2EE": "TSPEPK01, TSPEPK02"}


def _auth(key, **extra):
    return {"Authorization": f"Bearer {key}", **extra}


def _site_with_key(app, legacy=False):
    """A site with a keypair; returns (site_id, api_key, public, private)."""
    from app.models import Site, db
    site_id, key = make_site(app)
    with app.app_context():
        site = db.session.get(Site, site_id)
        if legacy:
            public, private = pubkey.generate_keypair_v1()
            site.e2ee_public_key = public
        else:
            private = site.issue_keypair()
            public = site.e2ee_public_key
        db.session.commit()
    return site_id, key, public, private


def _envelope(tmp_path, public, data=b"archive bytes" * 1000):
    src = tmp_path / "plain.zip"
    src.write_bytes(data)
    enc = tmp_path / f"{uuid.uuid4().hex}.enc"
    pubkey.encrypt_to_pubkey(str(src), str(enc), public)
    return enc.read_bytes()


def _upload(client, key, blob, **headers):
    return client.post("/api/v1/backups", headers=_auth(key, **headers), data={
        "scope": "full", "file": (io.BytesIO(blob), "tsp-export.zip.enc")})


def test_issued_keypairs_are_hybrid(app):
    from app.models import Site, db
    site_id, _, public, private = _site_with_key(app)
    assert public.startswith("tsppk2_") and private.startswith("tspsk2_")
    with app.app_context():
        site = db.session.get(Site, site_id)
        assert site.e2ee_post_quantum
        assert site.e2ee_public_key == public  # the long key survives the column
        assert len(site.e2ee_fingerprint) == 49


def test_ping_gives_a_new_client_the_hybrid_key(app, client):
    _, key, public, _ = _site_with_key(app)
    r = client.get("/api/v1/ping", headers=_auth(key, **NEW_CLIENT))
    body = r.get_json()
    assert r.status_code == 200
    assert body["e2ee_alg"] == "TSPEPK02" and body["e2ee_post_quantum"] is True
    assert body["e2ee_public_key"] == public


def test_ping_tells_an_old_client_to_update(app, client):
    _, key, _, _ = _site_with_key(app)
    r = client.get("/api/v1/ping", headers=_auth(key))  # TS Pro 3.14: no header
    assert r.status_code == 426
    assert "Update TS Pro to 3.15" in r.get_json()["error"]


def test_legacy_site_keeps_working_for_any_client(app, client, tmp_path):
    _, key, public, _ = _site_with_key(app, legacy=True)
    for headers in ({}, NEW_CLIENT):
        r = client.get("/api/v1/ping", headers=_auth(key, **headers))
        body = r.get_json()
        assert r.status_code == 200
        assert body["e2ee_alg"] == "TSPEPK01" and body["e2ee_post_quantum"] is False
        assert body["e2ee_public_key"] == public
    r = _upload(client, key, _envelope(tmp_path, public))
    assert r.status_code == 201, r.get_json()
    assert len(r.get_json()["backup"]["e2ee_fingerprint"]) == 19


def test_hybrid_upload_accepted_and_fingerprinted(app, client, tmp_path):
    _, key, public, _ = _site_with_key(app)
    r = _upload(client, key, _envelope(tmp_path, public), **NEW_CLIENT)
    assert r.status_code == 201, r.get_json()
    assert r.get_json()["backup"]["e2ee_fingerprint"] == pubkey.fingerprint(public)


def test_gate_refuses_what_the_saved_key_cannot_open(app, client, tmp_path):
    _, key, public, _ = _site_with_key(app)
    other, _ = pubkey.generate_keypair()
    legacy, _ = pubkey.generate_keypair_v1()
    good = _envelope(tmp_path, public)
    for blob, why in (
        (b"PK\x03\x04 plain zip", "not a TS Pro Backup public-key envelope"),
        (_envelope(tmp_path, other), "different key"),
        (_envelope(tmp_path, legacy), "older TSPEPK01 envelope"),
        (good[:pubkey.HEADER_LEN + 4], "truncated"),
    ):
        r = _upload(client, key, blob, **NEW_CLIENT)
        assert r.status_code == 422, r.get_json()
        assert why in r.get_json()["error"]


def test_gate_refuses_a_hybrid_envelope_on_a_legacy_site(app, client, tmp_path):
    _, key, _, _ = _site_with_key(app, legacy=True)
    newer, _ = pubkey.generate_keypair()
    r = _upload(client, key, _envelope(tmp_path, newer), **NEW_CLIENT)
    assert r.status_code == 422
    assert "older TSPEPK01 key" in r.get_json()["error"]


def test_chunked_hybrid_upload_passes_the_gate(app, client, tmp_path):
    _, key, public, private = _site_with_key(app)
    blob = _envelope(tmp_path, public, os.urandom(300_000))
    upload_id = str(uuid.uuid4())
    parts = [blob[:100_000], blob[100_000:]]
    for i, part in enumerate(parts):
        r = client.post("/api/v1/backups/chunk", headers=_auth(key, **NEW_CLIENT), data={
            "upload_id": upload_id, "chunk_index": str(i), "total_chunks": "2",
            "chunk": (io.BytesIO(part), "chunk")})
        assert r.status_code == 200, r.get_json()
    r = client.post("/api/v1/backups/finalize", headers=_auth(key, **NEW_CLIENT), data={
        "upload_id": upload_id, "scope": "full", "filename": "tsp-export.zip.enc",
        "total_chunks": "2"})
    assert r.status_code == 201, r.get_json()
    backup_id = r.get_json()["backup"]["id"]

    # What comes back is what went in, and the private key opens it.
    r = client.get(f"/api/v1/backups/{backup_id}/download", headers=_auth(key, **NEW_CLIENT))
    assert r.status_code == 200 and r.data == blob
    got = tmp_path / "got.enc"
    got.write_bytes(r.data)
    pubkey.decrypt_with_privkey(str(got), str(tmp_path / "got.zip"), private)
    assert len((tmp_path / "got.zip").read_bytes()) == 300_000


def test_rotating_a_legacy_site_moves_it_to_a_hybrid_key(app, logged_in):
    from app.models import Site, db
    site_id, _, _, _ = _site_with_key(app, legacy=True)
    page = logged_in.get(f"/sites/{site_id}").get_data(as_text=True)
    assert "is not post-quantum" in page
    r = logged_in.post(f"/sites/{site_id}/rotate-keypair", follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "tspsk2_" in html and "is not post-quantum" not in html
    with app.app_context():
        assert db.session.get(Site, site_id).e2ee_post_quantum
