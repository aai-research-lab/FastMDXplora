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


def _a_page(pw, url: str, where: str, *, locale: str, at=None):
    browser = pw.chromium.launch()
    context = browser.new_context(viewport={"width": 1400, "height": 900}, locale=locale,
                                  timezone_id="UTC")
    page = context.new_page()
    if at is not None:
        # The page's clock held at a morning hour, one figure in 12 hours.
        page.clock.install(time=at)
    page.set_default_timeout(60000)
    page.errors = []
    page.on("pageerror", lambda error: page.errors.append(str(error)))
    page.goto(url + where, wait_until="domcontentloaded")
    return browser, page


def test_the_clock_says_24_hours_with_two_figures_in_any_browser(tmp_path):
    """At 24 hours a ja-JP browser said the status bar's clock "9:05:07"
    while every other time on the page said "09:05"."""
    from datetime import datetime, timezone

    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "ubiquitin", system="1UBQ")
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser, page = _a_page(pw, session.url, "#overview", locale="ja-JP",
                                    at=datetime(2026, 12, 21, 9, 5, 7, tzinfo=timezone.utc))
            clock = "document.getElementById('refreshed-at').textContent"
            page.wait_for_function(f"() => /\\d:\\d\\d/.test({clock})")
            _hours(page, "24h")
            page.wait_for_timeout(300)
            said = page.evaluate(f"() => {clock}")
            errors = page.errors
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert re.fullmatch(r"09:05:\d\d", said), said


def test_the_overview_s_last_update_in_full_follows_the_setting(tmp_path):
    """The Overview's last update said its time in the setting's hours and,
    on hover, in the browser's: "12/20/2026, 11:53:46 PM" at 24 hours."""
    from datetime import datetime, timezone

    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_drawing_scripts_run_in_a_browser import _write_study

    root = _write_study(tmp_path / "study")
    at = datetime.now(timezone.utc).replace(hour=19, minute=5, second=0, microsecond=0)
    (root / "simulation" / "live_status.json").write_text(json.dumps({
        "status": "completed", "stage": "production", "current_step": 2500,
        "total_planned_steps": 2500, "last_update_timestamp": at.isoformat()}),
        encoding="utf-8")
    session = start_dashboard_session(output=str(root), host="127.0.0.1", port=0)
    seen = {}
    try:
        with sync_playwright() as pw:
            for locale, hours in (("en-US", "24h"), ("en-GB", "12h")):
                browser, page = _a_page(pw, session.url, "#overview", locale=locale)
                cell = "document.getElementById('live-lastupdate-cell')"
                page.wait_for_function(f"() => /\\d:\\d\\d/.test({cell}.textContent)")
                _hours(page, hours)
                shown = "/19:05/" if hours == "24h" else "/7:05\\s?pm/i"
                page.wait_for_function(f"() => {shown}.test({cell}.textContent)")
                page.wait_for_timeout(300)
                seen[hours] = page.evaluate(f"() => {cell}.title"), page.errors
                browser.close()
    finally:
        session.server.shutdown()
    title, errors = seen["24h"]
    assert errors == [] and re.search(r"19:05:00", title), title
    assert not re.search(r"[ap]m", title, re.I), title
    title, errors = seen["12h"]
    assert errors == [] and re.search(r"(^|\D)7:05:00\s?pm", title, re.I), title


def test_a_study_s_last_active_in_full_follows_the_setting(tmp_path):
    """All studies said a study's last active time, on hover, in the
    browser's hours whatever Settings said."""
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    _study(tmp_path / "helix", system="1UAO", started="2026-09-03T19:05:00+00:00")
    session = start_dashboard_session(output=str(tmp_path / "helix"), host="127.0.0.1", port=0)
    seen = {}
    try:
        with sync_playwright() as pw:
            for locale, hours in (("en-US", "24h"), ("en-GB", "12h")):
                browser, page = _a_page(pw, session.url, "#studies", locale=locale)
                _hours(page, hours)
                page.evaluate(f"() => window.FastMDXStudies.load({str(tmp_path)!r})")
                page.wait_for_selector("#studies-table tbody tr.studies-row td.studies-active")
                seen[hours] = page.get_attribute(
                    "#studies-table tbody tr.studies-row td.studies-active", "title"), page.errors
                browser.close()
    finally:
        session.server.shutdown()
    title, errors = seen["24h"]
    assert errors == [] and "begun Sep 3, 2026, 19:05:00" in title, title
    assert not re.search(r"[ap]m", title, re.I), title
    title, errors = seen["12h"]
    assert errors == [] and re.search(r"begun 3 Sept? 2026, 7:05:00\s?pm", title, re.I), title


def test_a_remote_job_s_asked_at_follows_the_setting(tmp_path):
    """"Asked at" said the browser's own hours after asking a machine."""
    from datetime import datetime, timezone

    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session

    session = start_dashboard_session(output=str(tmp_path / "workspace"), host="127.0.0.1",
                                      port=0, home_mode=True)
    seen = {}
    try:
        with sync_playwright() as pw:
            for locale, hours in (("en-US", "24h"), ("en-GB", "12h")):
                browser = pw.chromium.launch()
                page = browser.new_context(viewport={"width": 1400, "height": 900},
                                           locale=locale, timezone_id="UTC").new_page()
                page.clock.install(time=datetime(2026, 12, 21, 9, 5, 7, tzinfo=timezone.utc))
                page.set_default_timeout(60000)
                errors: list[str] = []
                page.on("pageerror", lambda error, into=errors: into.append(str(error)))
                page.route("**/api/remote/machines*", lambda route: route.fulfill(
                    status=200, content_type="application/json", body=json.dumps(JOBS)))
                page.route("**/api/remote/job?*", lambda route: route.fulfill(
                    status=200, content_type="application/json",
                    body=json.dumps({"ok": True, "job": JOBS["jobs"][0]})))
                page.goto(session.url + "#studies", wait_until="domcontentloaded")
                _hours(page, hours)
                row = "#remote-jobs .remote-job[data-job='trp-cage-1']"
                page.wait_for_selector(row)
                page.click(f"{row} button:has-text('Ask how it is doing')")
                page.wait_for_function(
                    f"() => /Asked at/.test(document.querySelector(\"{row}\").textContent)")
                seen[hours] = page.text_content(f"{row} .remote-job-said"), errors
                browser.close()
    finally:
        session.server.shutdown()
    said, errors = seen["24h"]
    assert errors == [] and re.search(r"Asked at 09:05:\d\d\.", said), said
    said, errors = seen["12h"]
    assert errors == [] and re.search(r"Asked at 9:05:\d\d\s?am\.", said, re.I), said


def test_the_log_and_the_notices_follow_the_setting(tmp_path):
    """The side panel's log said every time in 24 hours ("19:04:07") beside a
    clock saying 7:04 PM; the notices list did too."""
    from datetime import datetime, timezone

    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "ubiquitin", system="1UBQ")
    events = {"events": [{"timestamp": "2026-12-21T19:04:07+00:00", "level": "info",
                          "message": "Production began"}]}
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    seen = {}
    try:
        with sync_playwright() as pw:
            browser, page = _a_page(pw, session.url, "#overview", locale="en-GB",
                                    at=datetime(2026, 12, 21, 19, 4, 30, tzinfo=timezone.utc))
            page.route("**/api/events*", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(events)))
            page.reload(wait_until="domcontentloaded")
            page.evaluate("() => window.FastMDXFrame.setCollapsed(false)")
            page.evaluate("() => window.FastMDXFrame.showTab('log')")
            stamp = "document.querySelector('#side-log .side-log-ts')"
            page.wait_for_function(f"() => {stamp} && /19:04/.test({stamp}.textContent)")
            page.evaluate("() => window.FastMDXNotices.add('info', 'A study was saved.')")
            page.evaluate("() => window.FastMDXNotices.open()")
            when = "document.querySelector('.notice-when')"
            page.wait_for_function(f"() => {when} && /\\d:\\d\\d/.test({when}.textContent)")
            seen["24h"] = page.evaluate(f"() => [{stamp}.textContent, {when}.textContent]")
            _hours(page, "12h")
            page.wait_for_function(f"() => /pm/i.test({stamp}.textContent)", timeout=10000)
            seen["12h"] = page.evaluate(f"() => [{stamp}.textContent, {when}.textContent]")
            errors = page.errors
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert seen["24h"][0] == "19:04:07" and re.fullmatch(r"19:04", seen["24h"][1]), seen
    assert re.fullmatch(r"7:04:07\s?pm", seen["12h"][0], re.I), seen
    assert re.fullmatch(r"7:04\s?pm", seen["12h"][1], re.I), seen


def test_files_says_a_time_in_full_as_its_cell_says_it(tmp_path):
    """Files' hover title said "0:05:05" in ja-JP at 24 hours and "09:05:05 am"
    in en-GB at 12, while its cell said "00:05" and "9:05 am"."""
    from datetime import datetime, timezone

    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "ubiquitin", system="1UBQ")
    for path in study.rglob("*"):
        stamp = datetime(2026, 12, 21, 0, 5, 5, tzinfo=timezone.utc).timestamp()
        __import__("os").utime(path, (stamp, stamp))
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    seen = {}
    try:
        with sync_playwright() as pw:
            for locale, hours in (("ja-JP", "24h"), ("en-GB", "12h")):
                browser, page = _a_page(pw, session.url, "#files", locale=locale)
                page.wait_for_selector("#files-page time[data-when]", state="attached")
                _hours(page, hours)
                page.evaluate("() => window.FastMDXDashboard.navigate('files')")
                page.wait_for_timeout(300)
                seen[hours] = page.evaluate(
                    "() => [...document.querySelectorAll('#files-page time[data-when]')]"
                    ".map((t) => t.title)"), page.errors
                browser.close()
    finally:
        session.server.shutdown()
    titles, errors = seen["24h"]
    assert errors == [] and titles and all("00:05:05" in t for t in titles), titles
    titles, errors = seen["12h"]
    assert errors == [] and titles and all(re.search(r"(^|\D)12:05:05\s?am", t, re.I)
                                           for t in titles), titles


def test_the_overview_s_last_update_follows_the_setting_with_no_answer_from_the_server(tmp_path):
    """The Overview's last update, the line under the study's name that
    repeats it, and the status bar's clock took a change of Settings' hours
    from the next status answer: a change made while a poll was in flight
    could keep the old hours. They now follow the change at once, whatever
    the server is doing (its answers held here)."""
    from datetime import datetime, timezone

    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_drawing_scripts_run_in_a_browser import _write_study

    root = _write_study(tmp_path / "study")
    at = datetime.now(timezone.utc).replace(hour=19, minute=5, second=0, microsecond=0)
    (root / "simulation" / "live_status.json").write_text(json.dumps({
        "status": "completed", "stage": "production", "current_step": 2500,
        "total_planned_steps": 2500, "last_update_timestamp": at.isoformat()}),
        encoding="utf-8")
    session = start_dashboard_session(output=str(root), host="127.0.0.1", port=0)
    held = []
    try:
        with sync_playwright() as pw:
            browser, page = _a_page(pw, session.url, "#overview", locale="en-US")
            cell = "document.getElementById('live-lastupdate-cell')"
            _hours(page, "24h")
            page.wait_for_function(f"() => /19:05/.test({cell}.textContent)")
            # Every status answer from now on held: none comes.
            page.route(re.compile(r".*/api/status(\?.*)?$"), lambda route: held.append(route))
            # A poll asked before the hold is answered first.
            page.wait_for_timeout(1500)
            _hours(page, "12h")
            page.wait_for_timeout(1500)
            said = page.evaluate(f"() => [{cell}.textContent, {cell}.title]")
            line = page.text_content("#verdict-facts")
            clock = page.text_content("#refreshed-at")
            errors = page.errors
            for route in held:
                try:
                    route.abort()
                except Exception:  # noqa: BLE001 - the page may be gone
                    pass
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert re.search(r"(^|\D)7:05\s?PM", said[0]), said
    assert re.search(r"(^|\D)7:05:00\s?PM", said[1]), said
    # The Overview's line under the study's name, and the status bar's
    # clock, say the same hours at once.
    assert "7:05" in line and "19:05" not in line, line
    assert re.search(r"[AP]M", clock), clock


def test_a_study_with_no_record_yet_keeps_no_time_of_the_one_left(tmp_path):
    """Switched to a study with no live record yet, the Overview's last
    update said nothing and kept the study left's time in full on hover, and
    its checkpoint cell kept that study's checkpoint."""
    from datetime import datetime, timezone

    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_drawing_scripts_run_in_a_browser import _write_study

    first = _write_study(tmp_path / "first")
    second = _write_study(tmp_path / "second")
    at = datetime.now(timezone.utc).replace(hour=19, minute=5, second=0, microsecond=0)
    (first / "simulation" / "live_status.json").write_text(json.dumps({
        "status": "running", "stage": "production", "current_step": 1200,
        "total_planned_steps": 2500, "last_update_timestamp": at.isoformat(),
        "current_checkpoint_path": str(first / "simulation" / "checkpoint.chk")}),
        encoding="utf-8")
    (first / "simulation" / "checkpoint.chk").write_bytes(b"chk")
    session = start_dashboard_session(output=str(first), host="127.0.0.1", port=0)
    cells = """() => ['live-lastupdate-cell', 'live-checkpoint-cell'].map((id) => {
        const c = document.getElementById(id); return [c.textContent, c.title]; })"""
    try:
        with sync_playwright() as pw:
            browser, page = _a_page(pw, session.url, "#overview", locale="en-US")
            page.wait_for_function(
                "() => /19:05/.test(document.getElementById('live-lastupdate-cell').title)")
            before = page.evaluate(cells)

            def no_record(route):
                # The study switched to has no live record yet.
                answer = route.fetch().json()
                answer["status"] = {}
                route.fulfill(json=answer)

            page.route(re.compile(r".*/api/status(\?.*)?$"), no_record)
            page.evaluate("""(folder) => fetch('/api/explore/switch', {method: 'POST',
                headers: {'content-type': 'application/json'},
                body: JSON.stringify({folder})})""", str(second))
            page.wait_for_function(
                "() => document.getElementById('live-lastupdate-cell').textContent === '\\u2014'")
            page.wait_for_timeout(500)
            after = page.evaluate(cells)
            errors = page.errors
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert before[1][1].endswith("checkpoint.chk"), before
    assert after == [["\u2014", ""], ["\u2014", ""]], after
