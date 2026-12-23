"""A 12-hour time says its hour as the status bar's clock does: "7:00 AM".

Files said its times "03:47 PM" while the status bar's clock said "3:53:16
PM"; Files was put right, and the Overview's last update and the Timeline's
steps still said the hour with a leading zero. Each now says it as the clock
does, and the 24-hour time is unchanged ("07:00"). Each page is read in an
en-US browser, as the words "AM" and "PM" are that locale's.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_the_drawing_scripts_run_in_a_browser import _write_study  # noqa: E402
from tests.test_the_study_has_a_timeline import study  # noqa: E402, F401

ZERO_LED = re.compile(r"\b0\d:\d\d\s?[AP]M")


def _hours(page, said: str) -> None:
    page.evaluate("""(said) => { const s = document.getElementById('setting-time-format');
        s.value = said; s.dispatchEvent(new Event('change', {bubbles: true})); }""", said)


def _session(folder):
    from fastmdxplora.gui.server import start_dashboard_session

    return start_dashboard_session(output=str(folder), host="127.0.0.1", port=0)


def test_the_overview_s_last_update_says_the_hour_as_the_clock(tmp_path):
    from playwright.sync_api import sync_playwright

    root = _write_study(tmp_path / "study")
    # Today at 7:05 on this computer's clock, the hour one figure in 12 hours.
    at = datetime.now().astimezone().replace(hour=7, minute=5, second=0, microsecond=0)
    (root / "simulation" / "live_status.json").write_text(json.dumps({
        "status": "completed", "stage": "production", "current_step": 2500,
        "total_planned_steps": 2500, "last_update_timestamp": at.isoformat()}),
        encoding="utf-8")
    session = _session(root)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_context(viewport={"width": 1440, "height": 900},
                                       locale="en-US").new_page()
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            cell = "document.getElementById('live-lastupdate-cell').textContent"
            page.wait_for_function(f"() => /\\d:\\d\\d/.test({cell})")
            _hours(page, "12h")
            page.wait_for_function(f"() => /[AP]M/i.test({cell})")
            twelve = page.evaluate(f"() => {cell}")
            _hours(page, "24h")
            page.wait_for_function(f"() => !/[AP]M/i.test({cell})")
            twenty_four = page.evaluate(f"() => {cell}")
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    # Read just after midnight, the time is said with its day: "Dec 20, 7:05 AM".
    assert re.search(r"(^|\s)7:05\s?AM$", twelve), twelve
    assert re.search(r"(^|\s)07:05$", twenty_four), twenty_four


def test_the_timeline_says_the_hour_as_the_clock(study, tmp_path):  # noqa: F811
    from playwright.sync_api import sync_playwright

    root = tmp_path / "copy"
    shutil.copytree(study, root)
    session = _session(root)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            # The steps were taken at 07:00 to 09:00 UTC; read on a UTC clock.
            context = browser.new_context(viewport={"width": 1600, "height": 900},
                                          timezone_id="UTC", locale="en-US")
            page = context.new_page()
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_selector("body.state-ready")
            _hours(page, "12h")
            page.evaluate("() => window.FastMDXFrame.setCollapsed(false)")
            page.click("#timeline-tab")
            page.wait_for_selector("#study-timeline-list .tl-when")
            whens = page.evaluate(
                "() => [...document.querySelectorAll('#study-timeline-list .tl-when')]"
                ".map((n) => n.textContent)")
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert whens and all(re.search(r"[AP]M", when) for when in whens), whens
    assert not any(ZERO_LED.search(when) for when in whens), whens
    assert any(re.search(r"\b7:\d\d\s?AM", when) for when in whens), whens
