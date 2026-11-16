"""A track under the Viewer says its lowest and highest values as they are.

Hydrogen bonds, a count, were said "34.000" and "19.000" at a track's foot
and head; a radius of gyration moving in its fourth place was said "1.103"
at both.
"""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def study(tmp_path_factory) -> Path:
    from tests.test_the_cartoon_is_dssp_of_each_frame import _helical_study

    root = _helical_study(tmp_path_factory.mktemp("ranges") / "study", analyse=False)
    from fastmdxplora.analysis import AnalysisOrchestrator

    AnalysisOrchestrator(str(root / "simulation" / "production.dcd"),
                         str(root / "simulation" / "trajectory_topology.pdb"),
                         output_dir=str(root / "analysis")).run(include=["rg", "hbonds"])
    return root


RANGES = """() => Object.fromEntries([...document.querySelectorAll('.frame-track')].map((track) => [
    track.dataset.analysis,
    [...track.querySelectorAll('svg text')].map((t) => t.textContent),
]))"""


@pytest.mark.parametrize(("step", "said"), [(0.00041, ["1.1030", "1.1034"]),
                                            (2e-7, ["1.103", "1.103"])],
                         ids=["close", "float noise"])
def test_a_count_is_whole_and_close_values_are_told_apart(study, step, said):
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session

    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def narrow(route):
                # The radius's own series, its values moved to 1.10301 and
                # 1.10342 in turn.
                answer = route.fetch().json()
                answer["y"] = [1.10301 + (i % 2) * step for i in range(len(answer["y"]))]
                answer["mean"] = None
                route.fulfill(json=answer)

            def counted(route):
                # Hydrogen bonds as a run of a protein counts them, 19 to 34.
                answer = route.fetch().json()
                answer["y"] = [(19, 34, 26, 30, 21, 27)[i % 6] for i in range(len(answer["y"]))]
                answer["mean"] = None
                route.fulfill(json=answer)

            page.route("**/api/series?analysis=rg", narrow)
            page.route("**/api/series?analysis=hbonds", counted)
            page.goto(session.url + "#viewer", wait_until="domcontentloaded")
            page.wait_for_selector("#frame-series .frame-series-line", state="attached")
            if not page.query_selector('.frame-track[data-analysis="hbonds"]'):
                page.select_option("#frame-series-pick", "hbonds")
            page.wait_for_selector('.frame-track[data-analysis="hbonds"] .frame-series-line', state="attached")
            page.wait_for_selector('.frame-track[data-analysis="rg"] .frame-series-line', state="attached")
            ranges = page.evaluate(RANGES)
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert ranges["hbonds"] == ["19", "34"], ranges
    # Closer than a float's rounding, the radius is flat and said once.
    assert ranges["rg"] == said, ranges
