# SPDX-License-Identifier: AGPL-3.0-or-later
"""Signing out asks first, and stays a POST."""


def test_the_sidebar_asks_before_signing_out(logged_in):
    html = logged_in.get("/").get_data(as_text=True)
    assert 'popovertarget="signout-ask" data-tip="Sign out"' in html
    box = html[html.index('id="signout-ask"'):]
    box = box[:box.index("</form>")]
    assert 'action="/logout" method="post"' in box
    assert "Sign out of TS Pro Backup?" in box
    # The only way out of the console's pages is through the question.
    assert html.count('action="/logout"') == 1


def test_signing_out(logged_in):
    assert logged_in.get("/logout").status_code == 405
    assert logged_in.post("/logout").headers["Location"].endswith("/login")
    assert logged_in.get("/").status_code == 302
