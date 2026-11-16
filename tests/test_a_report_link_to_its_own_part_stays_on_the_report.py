"""A link in the report to another of its parts goes there on the Report page.

"See Convergence" in a report changed the GUI's address to "#convergence",
which names no page: the report scrolled, but reloaded, or opened from the
address, the GUI showed the Overview.
"""

from __future__ import annotations

import pytest

from tests.test_the_report_has_an_outline_and_its_numbers_traced import (  # noqa: F401
    REPORT,
    _own_cache,
    _payload,
    study,
)


def test_a_link_to_a_part_keeps_the_report_s_address(study):  # noqa: F811
    pytest.importorskip("playwright.sync_api")
    (study / "report" / "report.md").write_text(
        REPORT.replace("## Results", "See [Convergence](#convergence) for how long it ran.\n\n"
                                     "## Results")
        + "".join(f"\nA line after it, {n}, so the report scrolls to it.\n" for n in range(40)),
        encoding="utf-8")
    _payload(study)
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session

    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1440, "height": 700})
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(session.url + "#report", wait_until="domcontentloaded")
            page.wait_for_selector("body.state-ready")
            page.wait_for_selector("#report-outline .outline-item", state="attached")
            page.evaluate("() => window.FastMDXFrame.setCollapsed(true)")
            page.click('#report-document a[href="#convergence"]')
            page.wait_for_function("() => (document.querySelector('#report-outline "
                                   ".outline-item[aria-current]') || {}).textContent"
                                   " === '3Convergence'")
            went = page.evaluate("""() => {
                const heading = document.querySelector('#report-document #convergence');
                return {hash: location.hash, page: document.documentElement.dataset.page,
                        top: Math.round(heading.getBoundingClientRect().top)};
            }""")
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("body.state-ready")
            again = page.evaluate("() => document.documentElement.dataset.page")
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert went["hash"] == "#report" and went["page"] == "report", went
    assert 0 <= went["top"] < 300, went
    assert again == "report"
