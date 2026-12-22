"""A study's file is found whatever its folder is called.

The list gave each file's path as its address: `10% glycerol #2/a?b.html` was
read as an escape, a query and a place on a page, and answered 404.
"""

from __future__ import annotations

import json
from urllib.request import Request, urlopen

import pytest

NAMES = ("10% glycerol #2/a?b.txt", "%2e%2e/not up.txt", "é &amp;/c+d;e.txt", "plain/f.txt")


@pytest.fixture
def session(tmp_path):
    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "study")
    for name in NAMES:
        (study / name).parent.mkdir(exist_ok=True)
        (study / name).write_text(f"in {name}", encoding="utf-8")
    (study / "10% glycerol #2" / "page.html").write_text("<h1>Mine</h1>", encoding="utf-8")
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    yield session
    session.stop()


def _get(session, address: str) -> bytes:
    asked = Request(session.url + address, headers={"X-FastMDX-Key": session.key.key})
    with urlopen(asked, timeout=30) as answer:
        return answer.read()


def test_each_file_listed_is_served_at_its_address(session) -> None:
    listed = {one["path"]: one for one in json.loads(_get(session, "/api/artifacts"))["artifacts"]}
    for name in NAMES:
        for link in ("href", "download_href"):
            assert _get(session, listed[name][link]).decode() == f"in {name}", listed[name]
    # An ordinary name is written as it was.
    assert listed["plain/f.txt"]["href"].startswith("/artifacts/plain/f.txt?v=")


def test_a_page_in_such_a_folder_is_shown_in_the_panel(session) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(60000)
        page.goto(session.url + "#files", wait_until="domcontentloaded")
        page.wait_for_selector("body.state-ready")
        page.evaluate("() => window.FastMDXFrame.previewPath('10% glycerol #2/page.html')")
        page.frame_locator("#side-preview-body iframe").locator("h1:text('Mine')").wait_for()
        browser.close()
