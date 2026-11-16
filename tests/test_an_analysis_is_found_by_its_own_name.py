"""An analysis is found in the palette by its own name, as its files are.

Typed "rg", the palette listed the radius of gyration's files
(`analysis/rg/rg.dat`) and, as the only analysis, "Energy, temperature
and density", whose heading holds the letters; the radius of gyration
itself was found only by its heading's words.
"""

from __future__ import annotations

import pytest

from tests.test_the_drawing_scripts_run_in_a_browser import _open, _write_study


@pytest.fixture(scope="module")
def dashboard(tmp_path_factory):
    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_an_analysis_is_drawn_from_its_numbers import _figure
    from tests.test_the_analysis_page_reads_as_a_whole import _analysis, _ar1, _manifest

    study = _write_study(tmp_path_factory.mktemp("palette-names") / "study")
    _manifest(study, {"rg": {"status": "ok"}, "sasa": {"status": "ok"},
                      "end_to_end": {"status": "ok"}})
    _analysis(study, "rg", 1.10 + 0.002 * _ar1(500, 0.5, 1))
    _analysis(study, "sasa", 30.0 + 0.2 * _ar1(500, 0.5, 2), unit="nm²")
    _analysis(study, "end_to_end", 2.0 + 0.01 * _ar1(500, 0.5, 3))
    _figure(study / "analysis" / "rg" / "rg.png")
    _figure(study / "analysis" / "end_to_end" / "end_to_end.png")
    _figure(study / "analysis" / "sasa" / "sasa.png")
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    yield session
    session.server.shutdown()


@pytest.fixture
def page(dashboard):
    pytest.importorskip("playwright.sync_api")
    for opened in _open(dashboard, "#overview"):
        opened.set_default_timeout(60000)
        opened.wait_for_function("() => window.FastMDXPalette && window.FastMDXDashboard")
        opened.wait_for_selector('.analysis-card[data-analysis="rg"]', state="attached")
        opened.wait_for_selector('.analysis-card[data-analysis="sasa"]', state="attached")
        opened.wait_for_selector('.analysis-card[data-analysis="end_to_end"]', state="attached")
        yield opened


def _first_analysis(page) -> str:
    return page.evaluate("""() => {
        const lines = [...document.querySelectorAll('#palette-list li')];
        const at = lines.findIndex((li) => li.classList.contains('palette-group')
                                   && li.textContent === 'Analysis');
        const next = at >= 0 ? lines[at + 1] : null;
        return next ? next.querySelector('.palette-label').textContent : '';
    }""")


@pytest.mark.parametrize(("typed", "heading"), [("rg", "Radius of gyration"),
                                                ("sasa", "Solvent accessible surface area"),
                                                ("end_to_end", "End-to-end distance")])
def test_an_analysis_typed_by_its_name_comes_first(page, typed, heading) -> None:
    page.keyboard.press("Control+k")
    page.wait_for_selector("#palette:not([hidden])")
    page.keyboard.type(typed)
    first = page.eval_on_selector("#palette-list .palette-item .palette-label",
                                  "(line) => line.textContent")
    assert first == heading
    assert _first_analysis(page) == heading
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.documentElement.dataset.page === 'analysis'")
    assert not page.errors
