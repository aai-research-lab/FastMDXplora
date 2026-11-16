"""New study's Run buttons not yet offered look alike, quiet, in each scheme.

"Run on this machine as it is", under a config file not yet checked, was
the accent at 45% opacity: in Dark a filled button that read as offered,
beside the summary's Run, quiet as Send is with nothing written.
"""

from __future__ import annotations

import pytest

from tests.test_the_builder_runs_what_it_shows import (  # noqa: F401 - fixtures
    _builder,
    _own_folders,
    browser,
    home_gui,
)

pytest.importorskip("playwright.sync_api")

LOOKS = """() => Object.fromEntries(['run-as-is', 'run-start-button'].map((id) => {
    const button = document.getElementById(id);
    const style = getComputedStyle(button);
    return [id, {disabled: button.disabled, background: style.backgroundColor,
                 color: style.color, opacity: style.opacity}];
}))"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_run_as_it_stands_is_quiet_until_the_file_checks(browser, home_gui, scheme) -> None:  # noqa: F811
    _, _, url = home_gui
    page = _builder(browser, url, scheme=scheme, system=None)
    page.evaluate("() => window.FastMDXRun.setStart('config')")
    page.wait_for_selector("#run-as-is", state="visible")
    looks = page.evaluate(LOOKS)
    page.context.close()
    asis, run = looks["run-as-is"], looks["run-start-button"]
    assert asis["disabled"] and run["disabled"], looks
    assert asis["background"] == run["background"] == "rgba(0, 0, 0, 0)", looks
    assert asis["color"] == run["color"] and asis["opacity"] == "1", looks
