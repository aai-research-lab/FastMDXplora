"""The study left does not stand under the new one's name.

Another window opens another study: the name changed at once, and Analysis,
Report and Files kept what they held of the study left until each had read
the new one, one to three seconds, longer on a slow machine. Each now says
that the study is being read.
"""

from __future__ import annotations

import numpy as np
import pytest

from tests.test_a_run_s_study_is_told_from_one_opened_elsewhere import _switch_elsewhere
from tests.test_open_studies_have_tabs import _open, _study, browser  # noqa: F401
from tests.test_the_analysis_page_reads_as_a_whole import _analysis, _ar1, _manifest

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# What each page shows of a study, the reads it takes it from, and what holds it.
PAGES = {
    "analysis": (["0.123", "0.567"], ["**/api/results**", "**/api/analysis-overview**"],
                 "#analysis-results"),
    "report": (["ALPHAWORD", "BETAWORD"], ["**/api/report"], "#report-document"),
    "files": (["AlphaNotes", "BetaNotes"], ["**/api/files-page**"], "#files-page"),
}


@pytest.fixture
def site(tmp_path, monkeypatch):
    from fastmdxplora.gui.server import start_dashboard_session

    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "config"))
    root = tmp_path / "workspace"
    studies = []
    for name, mean in (("Alpha", 0.1235), ("Beta", 0.5675)):
        study = _study(root / name.lower(), name)
        _manifest(study, {"rmsd": {"status": "ok"}})
        _analysis(study, "rmsd", mean + 0.0001 * np.zeros(2000) + 0.00001 * _ar1(2000, 0.3, 1))
        (study / "report").mkdir()
        (study / "report" / "report.md").write_text(f"# Report\n\n{name.upper()}WORD\n")
        (study / f"{name}Notes.txt").write_text("x")
        studies.append(study)
    session = start_dashboard_session(output=str(studies[0]), exploration_root=root,
                                      host="127.0.0.1", port=0)
    yield {"session": session, "studies": studies}
    session.stop()


def _named_beta(page):
    page.wait_for_function(
        "() => /beta/i.test(document.getElementById('topbar-run-title').textContent)",
        timeout=45000)


@pytest.mark.parametrize("view", list(PAGES))
def test_a_page_says_the_study_is_being_read(browser, site, view):  # noqa: F811
    (left, new), reads, holds = PAGES[view]
    page = _open(browser, site)
    page.evaluate("view => { location.hash = view; }", view)
    shown = page.locator(f'.page[data-page="{view}"]')
    expect(shown).to_contain_text(left, timeout=30000)
    expect(page.locator(holds)).to_be_visible()
    held = []
    for read in reads:
        page.route(read, lambda route: held.append(route))
    _switch_elsewhere(site["session"], site["studies"][1])
    _named_beta(page)
    # Read at once, not waited for: the reads are held, so nothing new is there.
    assert not page.locator(holds).is_visible()
    assert "Reading the study" in shown.evaluate("e => getComputedStyle(e, '::after').content")
    while held:
        held.pop().continue_()
    for read in reads:
        page.unroute(read)
    expect(page.locator(holds)).to_be_visible(timeout=45000)
    expect(page.locator(holds)).to_contain_text(new, timeout=45000)
    expect(page.locator(holds)).not_to_contain_text(left)
    assert page.errors == []
    page.context.close()


@pytest.mark.parametrize("view", ["report", "files"])
def test_a_read_of_the_study_left_answered_late_is_not_shown(browser, site, view):  # noqa: F811
    (left, new), (read,), _holds = PAGES[view]
    page = _open(browser, site)
    late = []
    holding = []

    def first_held(route):
        if not holding:
            holding.append(True)
            late.append((route, route.fetch()))
        else:
            route.continue_()

    page.route(read, first_held)
    page.evaluate("view => { location.hash = view; }", view)
    for _ in range(300):
        if late:
            break
        page.wait_for_timeout(100)
    assert late
    _switch_elsewhere(site["session"], site["studies"][1])
    _named_beta(page)
    shown = page.locator(f'.page[data-page="{view}"]')
    expect(shown).to_contain_text(new, timeout=45000)
    route, answer = late[0]
    with page.expect_response(read):
        route.fulfill(response=answer)
    page.wait_for_timeout(500)
    expect(shown).to_contain_text(new)
    expect(shown).not_to_contain_text(left)
    assert page.errors == []
    page.context.close()


def test_the_header_and_the_runs_compared_of_the_study_left_go_with_it(browser, site):  # noqa: F811
    """The report's date and downloads stood over a study with no report,
    and the runs compared of a study of several over a study of one."""
    alpha, beta = site["studies"]
    (alpha / "report" / "report.md").write_text("# Report\n\n_Generated: 2026-01-01 10:00_\n\nALPHAWORD\n")
    (beta / "report" / "report.md").unlink()
    page = _open(browser, site)
    page.route("**/api/runs-compared", lambda route: route.fulfill(json={
        "ok": True, "axes": [], "measures": [],
        "runs": [{"run_id": "one", "label": "one", "state": "completed", "values": {}}]}))
    page.evaluate("() => { location.hash = 'report'; }")
    expect(page.locator("#report-subtitle")).to_contain_text("2026-01-01", timeout=30000)
    page.evaluate("() => { location.hash = 'analysis'; }")
    expect(page.locator("#runs-compared")).to_be_visible(timeout=30000)
    page.unroute("**/api/runs-compared")
    _switch_elsewhere(site["session"], beta)
    _named_beta(page)
    expect(page.locator("#runs-compared")).to_be_hidden(timeout=30000)
    page.evaluate("() => { location.hash = 'report'; }")
    expect(page.locator("#report-empty")).to_be_visible(timeout=30000)
    expect(page.locator("#report-subtitle")).not_to_contain_text("2026-01-01")
    expect(page.locator("#report-downloads")).to_be_empty()
    assert page.errors == []
    page.context.close()


@pytest.mark.parametrize("view, read", [("analysis", "**/api/results**"), ("report", "**/api/report")])
def test_a_study_that_cannot_be_read_is_said(browser, site, view, read):  # noqa: F811
    page = _open(browser, site)
    page.evaluate("view => { location.hash = view; }", view)
    shown = page.locator(f'.page[data-page="{view}"]')
    expect(shown).to_contain_text(PAGES[view][0][0], timeout=30000)
    page.route(read, lambda route: route.abort())
    _switch_elsewhere(site["session"], site["studies"][1])
    _named_beta(page)
    page.wait_for_function(
        "e => getComputedStyle(e, '::after').content.includes('could not be read')",
        arg=shown.element_handle(), timeout=45000)
    # Said as text: a class the All studies page styles as a link made the
    # whole page dotted-underlined.
    assert shown.evaluate("e => getComputedStyle(e).textDecorationLine") == "none"
    page.unroute(read)
    expect(page.locator(PAGES[view][2])).to_be_visible(timeout=45000)
    assert page.errors == []
    page.context.close()


def test_the_keyboard_stays_in_the_files_search(browser, site):  # noqa: F811
    page = _open(browser, site)
    page.evaluate("() => { location.hash = 'files'; }")
    find = page.locator("#files-page [data-find]")
    find.click(timeout=30000)
    _switch_elsewhere(site["session"], site["studies"][1])
    _named_beta(page)
    expect(page.locator("#files-page")).to_contain_text("BetaNotes", timeout=45000)
    expect(find).to_be_focused(timeout=20000)
    assert page.errors == []
    page.context.close()
