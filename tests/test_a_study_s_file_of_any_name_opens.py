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
    pytest.importorskip("playwright.sync_api")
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


def test_the_standalone_dashboard_s_link_to_such_a_file_is_whole(tmp_path) -> None:
    from urllib.parse import unquote, urlsplit

    from fastmdxplora.gui.report_dashboard import _href

    for name in NAMES:
        link = _href(tmp_path / name, tmp_path / "report")
        assert unquote(urlsplit(link).path) == f"../{name}" and not urlsplit(link).fragment, link


def test_every_figure_as_svg_is_offered_where_there_is_one(tmp_path) -> None:
    """A study of runs whose figures are its runs' offered a zip that was not
    there."""
    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _replicas

    root = _replicas(tmp_path / "seeds")
    run = next(one for one in (root / "runs").iterdir() if one.is_dir())
    figure = "<svg xmlns='http://www.w3.org/2000/svg'/>"
    (run / "analysis" / "rmsd").mkdir(parents=True, exist_ok=True)
    (run / "analysis" / "rmsd" / "rmsd.svg").write_text(figure, encoding="utf-8")
    session = start_dashboard_session(output=str(root), host="127.0.0.1", port=0)
    try:
        assert b"rmsd.svg" in _get(session, "/api/files-page")
        assert b"Every figure as SVG" not in _get(session, "/api/files-page")
        (root / "analysis" / "rmsd").mkdir(parents=True)
        (root / "analysis" / "rmsd" / "rmsd.svg").write_text(figure, encoding="utf-8")
        assert b"Every figure as SVG" in _get(session, "/api/files-page")
        assert _get(session, "/analysis-figures-svg.zip")[:2] == b"PK"
    finally:
        session.stop()
