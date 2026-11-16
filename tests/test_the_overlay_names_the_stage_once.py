"""The Viewer's overlay names a stage once, not again as the time's clock.

While a run wrote production, the overlay read "LIVE production production
15.3 ps": the stage, then the clock the time is on, the same word.
"""

from __future__ import annotations

import pytest


def test_the_stage_and_the_clock_are_one_word_said_once():
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_frame_holds_the_study import _a_finished_study

    session = start_dashboard_session(output=_a_finished_study(), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(session.url + "#viewer", wait_until="domcontentloaded")
            page.wait_for_selector("body.state-ready")
            said = page.evaluate("""() => [
                    ['production', {production_ns: 0.0153}],
                    ['nvt', {equilibrating: true, equilibration_ns: 0.002}],
                    ['production', {}],
                ].map(([stage, times]) => {
                window.dispatchEvent(new CustomEvent('dashboard:status-updated', {detail: {
                    status: {status: 'running', stage, simulation_time_completed_ns: 0.019},
                    times}}));
                const shown = (id) => {
                    const field = document.getElementById(id);
                    return field.hidden ? '' : field.textContent;
                };
                return [shown('overlay-stage'), shown('overlay-simtime')];
            })""")
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert said == [["", "production 15.3 ps"],
                    ["nvt", "equilibration 2 ps"],
                    ["production", "sim time 19 ps"]], said
