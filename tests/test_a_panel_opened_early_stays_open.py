"""A side panel the person opened is not closed by the study's first status.

A finished study's panel is closed once its status says so. On a slow
machine that answer comes after the page is in use: a panel opened by its
keyboard shortcut was shut under the person.
"""

from __future__ import annotations

from urllib.parse import urlsplit

import pytest

pytest.importorskip("playwright.sync_api")


def test_a_panel_opened_by_its_key_before_the_first_status_stays_open(tmp_path):
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "ubiquitin", system="1UBQ")
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            held: list = []
            released: list = []
            page.route(lambda url: urlsplit(url).path == "/api/status",
                       lambda route: route.continue_() if released else held.append(route))
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_function("() => !!(window.FastMDXFrame && window.FastMDXDashboard)")
            page.evaluate("() => window.FastMDXDashboard.on('status-updated',"
                          " () => { window.__told = true; })")
            closed = "document.body.classList.contains('panel-collapsed')"
            page.keyboard.press("Control+Alt+b")
            page.wait_for_function(f"() => {closed}")
            page.keyboard.press("Control+Alt+b")
            page.wait_for_function(f"() => !{closed}")
            assert not page.evaluate("() => !!window.__told")
            released.append(True)
            while held:
                held.pop().continue_()
            page.wait_for_function("() => window.__told === true")
            assert not page.evaluate(f"() => {closed}")
            assert errors == []
            browser.close()
    finally:
        session.server.shutdown()
