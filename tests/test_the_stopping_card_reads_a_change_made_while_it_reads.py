"""The stopping card reads again a change asked for while it was reading.

`stopping.js` sends one request at a time, and a load asked for while one
was in flight returned at once. When that request had read `stopping.json`
before the change that asked, the card stayed on the old record until the
next half-minute poll (measured: 29.7 s with one answer slowed by 3 s). A
load asked for in flight is now asked once the request ends.
"""

from __future__ import annotations

import json
import shutil

import pytest

from tests.test_a_study_running_until_it_knows_is_drawn import finished  # noqa: F401

SLOW_THE_FIRST = """() => {
    const real = window.fetch;
    window.__stoppingRead = false;
    let slowed = false;
    window.fetch = (url, options) => {
        if (!slowed && String(url).includes('/api/stopping')) {
            slowed = true;
            return real(url, options).then((answer) => {
                window.__stoppingRead = true;
                return new Promise((done) => setTimeout(() => done(answer), 3000));
            });
        }
        return real(url, options);
    };
}"""


def test_a_change_asked_for_while_reading_is_shown_within_seconds(finished, tmp_path):  # noqa: F811
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session

    root, mid = finished
    # Not known to be running, so no poll of a running study asks again
    # within the test's few seconds.
    left = tmp_path / "left"
    shutil.copytree(root, left)
    (left / "stopping.json").write_text(json.dumps(mid), encoding="utf-8")
    session = start_dashboard_session(output=str(left), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1400, "height": 1000})
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_selector("#stopping-card:not([hidden]) .stopping-measure")
            before = page.text_content("#stopping-outcome")
            page.evaluate(SLOW_THE_FIRST)
            # A request that reads the record as it stands, its answer slowed.
            page.evaluate("() => { window.FastMDXStopping.load(); }")
            page.wait_for_function("() => window.__stoppingRead")
            # The record changes, and the change asks for a reload while
            # that request is still in flight.
            shutil.copy(root / "stopping.json", left / "stopping.json")
            page.evaluate("() => { window.FastMDXStopping.load(); }")
            page.wait_for_function(
                "() => document.getElementById('stopping-outcome').textContent"
                " === 'Determined as asked'", timeout=8000)
            after = page.text_content("#stopping-outcome")
            browser.close()
    finally:
        session.server.shutdown()
    assert before == "Not finished when this was written", before
    assert after == "Determined as asked"
    assert errors == []
