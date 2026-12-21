"""Every time on the page follows Settings' Time choice, 12 or 24 hours.

A remote job's "sent" time and the Agent's "Running version 1, started"
line said the hour as the browser's locale does ("07:05 AM" in an en-US
browser set to 24 hours), while the other pages followed Settings. Both
now say "07:05" in 24 hours and "7:05 AM" in 12, as the status bar does.
"""

from __future__ import annotations

import json
import re

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_a_run_is_confirmed_and_said_where_it_was_asked import (  # noqa: E402
    CONFIG,
    _send,
    ui,  # noqa: F401
)

JOBS = {"ok": True, "machines": [{"name": "aailab01", "kind": "workstation"}],
        "jobs": [{"name": "trp-cage-1", "machine": "aailab01", "state": "running",
                  "submitted_at": "2026-12-20T07:05:00Z", "results": "/tmp/trp-cage-1"}]}


def _hours(page, said: str) -> None:
    page.evaluate("""(said) => { const s = document.getElementById('setting-time-format');
        s.value = said; s.dispatchEvent(new Event('change', {bubbles: true})); }""", said)


def test_a_remote_job_s_sent_time_follows_the_setting(tmp_path):
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session

    session = start_dashboard_session(output=str(tmp_path / "workspace"), host="127.0.0.1",
                                      port=0, home_mode=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            # The job was sent at 07:05 UTC: read on a UTC clock, in en-US,
            # whose own default is 12 hours.
            page = browser.new_context(viewport={"width": 1400, "height": 900},
                                       locale="en-US", timezone_id="UTC").new_page()
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/api/remote/machines*", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(JOBS)))
            page.goto(session.url + "#studies", wait_until="domcontentloaded")
            row = "#remote-jobs .remote-job[data-job='trp-cage-1'] .remote-job-top"
            page.wait_for_selector(row)
            _hours(page, "24h")
            page.evaluate("() => window.FastMDXRemote.refresh('studies')")
            page.wait_for_function(
                f"() => /07:05/.test(document.querySelector(\"{row}\").textContent)")
            twenty_four = page.text_content(row)
            _hours(page, "12h")
            page.evaluate("() => window.FastMDXRemote.refresh('studies')")
            page.wait_for_function(
                f"() => /AM/.test(document.querySelector(\"{row}\").textContent)")
            twelve = page.text_content(row)
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert re.search(r"sent Dec 20, 2026, 07:05$", twenty_four), twenty_four
    assert re.search(r"sent Dec 20, 2026, 7:05\s?AM$", twelve), twelve


def test_the_agent_s_running_line_follows_the_setting(ui) -> None:  # noqa: F811
    page = ui.page
    _hours(page, "24h")
    ui.replies += [CONFIG, {"ok": False, "action": "run", "where": "", "confirm": False}]
    _send(page, "chignolin for 2 ns")
    page.wait_for_selector("#agent-thread .agent-study:not([hidden])")
    _send(page, "run it")
    page.wait_for_selector("#agent-thread .agent-running")
    twenty_four = page.text_content("#agent-thread .agent-running-said")
    _hours(page, "12h")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("#agent-thread .agent-running")
    twelve = page.text_content("#agent-thread .agent-running-said")
    assert ui.errors == []
    assert re.search(r"started \d\d:\d\d$", twenty_four), twenty_four
    assert not re.search(r"[AP]M", twenty_four, re.I), twenty_four
    assert re.search(r"at ([1-9]|1[0-2]):\d\d\s?[AP]M$", twelve, re.I), twelve


def test_the_status_bar_s_clock_follows_the_setting_in_an_en_gb_browser(tmp_path):
    """The status bar's "updated" clock said the browser's own hours: in an
    en-GB browser with Settings at 12 hours it said "15:53:16"."""
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "ubiquitin", system="1UBQ")
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_context(viewport={"width": 1400, "height": 900},
                                       locale="en-GB").new_page()
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            clock = "document.getElementById('refreshed-at').textContent"
            page.wait_for_function(f"() => /\\d:\\d\\d/.test({clock})")
            _hours(page, "12h")
            page.wait_for_function(f"() => /[ap]m/i.test({clock})", timeout=15000)
            twelve = page.evaluate(f"() => {clock}")
            _hours(page, "24h")
            page.wait_for_function(f"() => !/[ap]m/i.test({clock})", timeout=15000)
            twenty_four = page.evaluate(f"() => {clock}")
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert re.fullmatch(r"([1-9]|1[0-2]):\d\d:\d\d\s?[ap]m", twelve, re.I), twelve
    assert re.fullmatch(r"\d\d:\d\d:\d\d", twenty_four), twenty_four
