# SPDX-License-Identifier: AGPL-3.0-or-later
"""Account photos: what is accepted, who sees them, where they show."""
import re

import pytest

from app.avatars import MAX_BYTES, jpeg_size


def jpeg(width=256, height=256, tail=b""):
    """As much of a JPEG as the server reads: an APP0 segment, then the frame."""
    app0 = b"\xff\xe0" + (16).to_bytes(2, "big") + b"JFIF\0" + bytes(9)
    frame = (b"\xff\xc0" + (17).to_bytes(2, "big") + b"\x08"
             + height.to_bytes(2, "big") + width.to_bytes(2, "big") + bytes(10))
    return b"\xff\xd8" + app0 + frame + tail


def save(client, data):
    return client.post("/account/photo", data=data, content_type="image/jpeg")


@pytest.fixture()
def second_user(app, logged_in):
    r = logged_in.post("/users", data={"username": "bob", "password": "bob-password-1", "role": "user"})
    assert r.get_json()["ok"]
    other = app.test_client()
    assert other.post("/login", data={"username": "bob", "password": "bob-password-1"}).status_code == 302
    return other


def test_a_photo_replaces_the_initial(logged_in):
    url = save(logged_in, jpeg()).get_json()["url"]
    html = logged_in.get("/").get_data(as_text=True)
    # The sidebar, the picker and the list of users.
    assert html.count(f'<img src="{url}" alt="">') == 3
    r = logged_in.get(url)
    assert r.data == jpeg()
    assert r.mimetype == "image/jpeg"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "private" in r.headers["Cache-Control"]
    assert save(logged_in, jpeg(tail=b"new")).get_json()["url"] != url


def test_removing_it_brings_the_initial_back(app, logged_in):
    url = save(logged_in, jpeg()).get_json()["url"]
    assert logged_in.post("/account/photo/delete").get_json() == {"ok": True}
    assert logged_in.get(url).status_code == 404
    assert 'data-my-avatar>A</span>' in logged_in.get("/").get_data(as_text=True)


@pytest.mark.parametrize("data", [
    b"", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"\x89PNG\r\n\x1a\n" + bytes(40),
    jpeg()[:20], jpeg(513, 100), jpeg(100, 513), jpeg(0, 100),
    b"\xff\xd8\xff" + jpeg()[2:],  # padding: a browser would read past it
], ids=["empty", "svg", "png", "cut-short", "too-wide", "too-tall", "no-width", "padded"])
def test_anything_but_a_small_jpeg_is_refused(logged_in, data):
    r = save(logged_in, data)
    assert r.status_code == 400
    assert r.get_json()["error"] == "The photo must be a JPEG of at most 512 by 512 pixels."


def test_a_large_file_is_refused(logged_in):
    assert save(logged_in, jpeg(tail=bytes(MAX_BYTES))).status_code == 413


def test_the_size_is_read_from_the_frame():
    assert jpeg_size(jpeg(300, 200)) == (300, 200)


def test_only_its_owner_and_admins_see_it(app, logged_in, second_user):
    mine = save(logged_in, jpeg()).get_json()["url"]
    theirs = save(second_user, jpeg()).get_json()["url"]
    assert logged_in.get(theirs).status_code == 200
    assert second_user.get(theirs).status_code == 200
    assert second_user.get(mine).status_code == 404
    assert logged_in.get("/users/999/photo").status_code == 404
    assert app.test_client().get(mine).status_code == 302


def test_the_photo_is_sent_with_the_csrf_header(app, logged_in):
    """The body is the photo itself, so the token travels in a header."""
    app.config["WTF_CSRF_ENABLED"] = True
    assert save(logged_in, jpeg()).status_code == 400
    token = re.search(r'name="csrf_token" value="([^"]+)"', logged_in.get("/").get_data(as_text=True)).group(1)
    r = logged_in.post("/account/photo", data=jpeg(), content_type="image/jpeg", headers={"X-CSRFToken": token})
    assert r.get_json()["ok"]
