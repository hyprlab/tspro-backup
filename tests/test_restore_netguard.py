# SPDX-License-Identifier: AGPL-3.0-or-later
"""Remote restore never reaches loopback, private or link-local addresses
unless TSPB_RESTORE_ALLOW_PRIVATE opts in, and link-local not even then:
checked when the site registers and on every connection the push makes."""
import pytest

from conftest import make_site
from test_restore_push import _make_backup, _Recorder, _serve


def _auth(key):
    return {"Authorization": f"Bearer {key}"}


def _register(client, key, url):
    return client.post("/api/v1/register", headers=_auth(key), json={
        "callback_url": url, "restore_token": "tok", "restore_enabled": "1"})


@pytest.mark.parametrize("url", [
    "https://127.0.0.1",
    "https://localhost:8443",
    "https://10.0.0.5",
    "https://192.168.1.20",
    "https://169.254.169.254",
    "https://[::1]",
    "https://[fe80::1]",
    "https://[::ffff:127.0.0.1]",
])
def test_register_refuses_non_public_hosts(app, client, url):
    from app.models import Site, db
    site_id, key = make_site(app)
    r = _register(client, key, url)
    assert r.status_code == 400
    assert "not a public address" in r.get_json()["error"]
    with app.app_context():
        assert db.session.get(Site, site_id).restore_callback_url is None


def test_register_accepts_public_address(app, client):
    _, key = make_site(app)
    assert _register(client, key, "https://93.184.215.14").status_code == 200


def test_opt_in_allows_lan_but_never_link_local(app, client, monkeypatch):
    monkeypatch.setenv("TSPB_RESTORE_ALLOW_PRIVATE", "1")
    _, key = make_site(app)
    assert _register(client, key, "https://192.168.1.20").status_code == 200
    assert _register(client, key, "https://127.0.0.1:8443").status_code == 200
    assert _register(client, key, "https://169.254.169.254").status_code == 400
    assert _register(client, key, "https://[fe80::1]").status_code == 400


def _push_to(app, url):
    from app import restore_push
    from app.models import Backup, Site, db
    site_id, _ = make_site(app, restore_enabled=True)
    backup_id = _make_backup(app, site_id)
    with app.app_context():
        site = db.session.get(Site, site_id)
        site.restore_callback_url = url
        site.set_restore_token("secret-token")
        db.session.commit()
        return restore_push.push_restore(
            app, site, db.session.get(Backup, backup_id), "tspsk_private")


def test_push_refuses_loopback_and_sends_nothing(app):
    from app.restore_push import RestorePushError
    target = _serve(_Recorder)
    with pytest.raises(RestorePushError, match="not a public address"):
        _push_to(app, f"http://127.0.0.1:{target.server_address[1]}")
    assert target.hits == []
    target.shutdown()


def test_push_checks_the_connected_address(app, monkeypatch):
    """A lookup that answered public (DNS rebinding) still can't connect to
    a private peer: the socket's own address is checked."""
    from app import netguard, restore_push
    monkeypatch.setattr(netguard, "check_host", lambda *a, **k: None)
    monkeypatch.setattr(restore_push, "check_host", lambda *a, **k: None)
    target = _serve(_Recorder)
    with pytest.raises(restore_push.RestorePushError, match="not a public address"):
        _push_to(app, f"http://127.0.0.1:{target.server_address[1]}")
    assert target.hits == []
    target.shutdown()


def test_push_reaches_lan_site_with_opt_in(app, monkeypatch):
    monkeypatch.setenv("TSPB_RESTORE_ALLOW_PRIVATE", "1")
    target = _serve(_Recorder)
    result = _push_to(app, f"http://127.0.0.1:{target.server_address[1]}")
    assert result["ok"] is True
    assert [hit[0] for hit in target.hits] == ["/api/v1/restore"]
    target.shutdown()


def test_is_refused_unwraps_mapped_addresses(monkeypatch):
    from app.netguard import is_refused
    monkeypatch.delenv("TSPB_RESTORE_ALLOW_PRIVATE", raising=False)
    assert is_refused("::ffff:169.254.169.254")
    assert is_refused("::ffff:10.1.2.3")
    assert is_refused("0.0.0.0")
    assert not is_refused("93.184.215.14")
    assert not is_refused("2606:4700::1111")
