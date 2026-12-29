"""The New study form, on the mistakes a new user made in it (12-29).

The status stopped at a refusal's first colon ("Will not run: analysis
options['hbonds']:"), the enhanced sampling chosen was not the card marked,
and Region highlights gave "[object Object]" as its example.
"""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from fastmdxplora.refusals import StudyError, refusal_of
from fastmdxplora.remedies import remedy_for

DATA = Path(__file__).parent / "data"


def test_what_would_fix_a_ligand_with_no_chemistry_names_it() -> None:
    """The card said "The value is yours to choose", and the way on was one
    click away, in the command line's words."""
    refusal = refusal_of(StudyError(
        "no chemistry", code="setup.ligand.chemistry_needed", components=["BEN"],
        option="setup.ligand"))
    said = remedy_for(refusal)
    assert "`setup.ligand_name: BEN`" in said.fix and "neutral form" in said.fix
    # Two copies are two files, as the refusal says; one named left the other out.
    several = refusal_of(StudyError(
        "no chemistry", code="setup.ligand.chemistry_needed", components=["BEN"],
        copies={"BEN": 2}, option="setup.ligand"))
    fix = remedy_for(several).fix
    assert "(BEN 2 times)" in fix and "leave `setup.ligand_name` out" in fix


def test_a_study_of_setup_alone_costs_no_production(tmp_path) -> None:
    from fastmdxplora.remedies import _planned

    config = tmp_path / "resolved_config.yml"
    config.write_text("include_phase: [setup]\nsimulation: {timestep_fs: 2.0}\n")
    assert _planned(tmp_path) == (0.0, 0.0)
    config.write_text("include_phase: [setup, simulation]\nsimulation: {duration_ns: 1}\n")
    assert _planned(tmp_path)[0] == 1.0


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    sync_api = pytest.importorskip("playwright.sync_api")
    from fastmdxplora.gui import preview
    from fastmdxplora.gui.server import start_dashboard_session

    root = tmp_path_factory.mktemp("mistakes")
    (root / "3PTB.pdb").write_bytes(
        gzip.decompress((DATA / "assemblies" / "3PTB.pdb.gz").read_bytes()))
    mp = pytest.MonkeyPatch()
    mp.setenv("FASTMDXPLORA_CACHE_DIR", str(root / "cache"))
    mp.setenv("FASTMDXPLORA_CONFIG_DIR", str(root / "config"))
    mp.setattr(preview, "_platform", lambda requested, precision: ("CPU", precision))
    session = start_dashboard_session(output=str(root / "study"), host="127.0.0.1", port=0)
    try:
        with sync_api.sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(60000)
            page.goto(session.url.rstrip("/") + "/#run", wait_until="domcontentloaded")
            page.wait_for_selector("#run-start [data-start='structure']", state="attached")
            page.evaluate("() => window.FastMDXRun.setStart('structure')")
            page.fill("#run-system", str(root / "3PTB.pdb"))
            yield page
            browser.close()
    finally:
        session.server.shutdown()
        mp.undo()


def _give(page, block: str, values: dict) -> dict:
    return page.evaluate("""([block, values]) => {
        window.FastMDXRun.state.values[block] = values;
        return window.FastMDXRun.fetchConfig(); }""", [block, values])


def test_the_form_refuses_the_ligand_setup_would(page) -> None:
    built = _give(page, "setup", {})
    assert not built["ok"] and built["refusal"]["code"] == "setup.ligand.chemistry_needed"
    page.wait_for_function("() => [...document.querySelectorAll('.builder-status')]"
                           ".some((one) => one.textContent.includes('Will not run'))")


def test_the_status_goes_on_past_a_name_and_its_colon(page) -> None:
    _give(page, "setup", {"heterogens": "drop"})
    _give(page, "analysis", {"include": ["hbonds"], "options": {"hbonds": {"distance_cutoff": 2.5}}})
    page.wait_for_function("() => [...document.querySelectorAll('.builder-status')]"
                           ".some((one) => one.textContent.includes('is 2.5'))")
    _give(page, "analysis", {})


def test_the_sampling_chosen_is_the_card_marked(page) -> None:
    pressed = """() => [...document.querySelectorAll('#run-settings [data-sampling]')]
        .filter((one) => one.getAttribute('aria-pressed') === 'true')
        .map((one) => one.dataset.sampling)"""
    page.evaluate("() => window.FastMDXRun.renderSettings()")
    page.evaluate("() => document.querySelector('[data-sampling=\"metadynamics\"]').click()")
    assert page.evaluate(pressed) == ["metadynamics"]
    page.evaluate("() => document.querySelector('[data-sampling=\"none\"]').click()")
    assert page.evaluate(pressed) == ["none"]


def test_no_example_is_an_object_s_name(page) -> None:
    found = page.evaluate("""() => [...document.querySelectorAll('input, textarea')]
        .map((one) => one.placeholder).filter((said) => /object Object|start: 3/.test(said))""")
    assert len(found) == 1 and "[object" not in found[0], found
