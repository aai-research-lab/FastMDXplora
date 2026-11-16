"""The page head's place names the study as its card does.

The study's name is first the folder's or the system file's stem, from the
first poll of its status, and becomes the system's four capitals once its
results are read ("trajectory_topology", then "TRAJ"). The place was drawn
again only on a new status or page, and kept the first name beside a card
saying the second.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_every_page_says_where_it_is import _serve  # noqa: E402
from tests.test_the_drawing_scripts_run_in_a_browser import _write_study  # noqa: E402

NAMES = """() => ({
    card: document.getElementById('topbar-run-title').textContent.trim(),
    places: [...document.querySelectorAll('.page[data-page] .place:not([hidden]) .place-study')]
        .map((crumb) => crumb.textContent.trim()),
})"""

#: The places as they stand when the card first says the new name: read at
#: the end of the task that renamed it, before any later poll can draw
#: them again.
WATCH = """document.addEventListener('DOMContentLoaded', () => {
    const title = document.getElementById('topbar-run-title');
    new MutationObserver(() => {
        if (window.__renamed || title.textContent.trim() !== 'TRAJ') return;
        window.__renamed = [...document.querySelectorAll(
            '.page[data-page] .place:not([hidden]) .place-study')].map((c) => c.textContent.trim());
    }).observe(title, {childList: true, characterData: true, subtree: true});
});"""


def test_the_place_follows_the_name_its_results_give(tmp_path) -> None:
    study = _write_study(tmp_path / "ala_study")
    # As a study of a trajectory records it: the system is its topology.
    (study / "manifest.json").write_text(json.dumps({
        "system": "simulation/trajectory_topology.pdb", "output_dir": ".",
        "phases": [{"name": "analysis", "status": "ok"}]}), encoding="utf-8")

    def look(page, url):
        # The results held back until the place is drawn from the status,
        # as a slow read of them leaves it.
        held = []
        page.add_init_script(WATCH)
        page.route("**/api/results*", lambda route: held.append(route))
        page.goto(url + "#overview", wait_until="domcontentloaded")
        page.wait_for_function("() => document.querySelector('.page:not([hidden]) .place-study')")
        first = page.evaluate(NAMES)
        for route in held:
            route.continue_()
        page.unroute("**/api/results*")
        page.wait_for_function("() => window.__renamed")
        return first, page.evaluate("() => window.__renamed")

    first, said = _serve(study, look)
    assert first["card"] == "trajectory_topology"
    assert set(first["places"]) == {"trajectory_topology"}
    assert said and set(said) == {"TRAJ"}
