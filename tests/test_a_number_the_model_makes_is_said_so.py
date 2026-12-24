"""A number the AI model makes is not shown as if the study had recorded it.

"The density is 1.234 g/mL, determined, with an error of 0.001" stood over a
study whose record says 1.012, not determined, like any other answer.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest

from fastmdxplora.gui.citations import numbers_of_its_own
from tests._agent_page import ready

RECORDED = Path(__file__).parent / "data" / "report_traced" / "clean-tri-alanine"
SAID = "Numbers here are as I give them, not read from the study's records."


@pytest.mark.parametrize("answer", [
    "The density is 1.234 g/mL, determined, with an error of 0.001.",
    "It ran at 310K.", "About 40% of it is folded.", "Near -7.5 kcal/mol.",
    "It took 1,200 frames.", "1. Extend it to 200 ns.", "Some 1e6 steps."])
def test_a_number_nothing_it_was_told_holds_is_its_own(answer) -> None:
    assert numbers_of_its_own(answer, "What is the density?", None, "status: completed")


@pytest.mark.parametrize("answer", [
    "Yes, it has converged.", "1L2Y with CHARMM36 and TIP3P water.",
    "1. Extend it.\n2. Analyze it again.", "Set `duration_ns: 200` in the Config.",
    "```\nsimulation:\n  duration_ns: 200\n```", "See https://doi.org/10.1021/ct300400x", ""])
def test_an_answer_with_no_number_says_nothing(answer) -> None:
    assert not numbers_of_its_own(answer)


def test_a_number_it_was_told_is_not_its_own() -> None:
    told = ("Is 100 ns enough?", "density: 1.0123 g/mL over 1,200 frames")
    assert not numbers_of_its_own("100 ns gave 1200 frames at 1.01 g/mL.", *told)
    assert numbers_of_its_own("100 ns gave 1200 frames at 1.02 g/mL.", *told) == "some"
    assert numbers_of_its_own("It is 1.02 g/mL.", *told) == "all"


def test_a_number_in_another_unit_is_the_same_number() -> None:
    told = "production: 40 ps of 40 ps; helix 0.4012; every 0.1 ns"
    assert not numbers_of_its_own("It made 0.04 ns, 40% helical, saved every 100 ps.", told)
    assert numbers_of_its_own("It made 0.05 ns.", told)


def test_a_long_or_strange_text_is_read_in_a_moment() -> None:
    import time

    began = time.monotonic()
    numbers_of_its_own("\n" * 200_000 + "1e" + "9" * 9000 + " " + "7.1 " * 5000, "8 " * 20_000)
    assert time.monotonic() - began < 5


def test_it_is_said_under_the_answer_and_when_the_conversation_is_read_again(
        tmp_path, monkeypatch) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    import fastmdxplora.agent as agent_mod
    from fastmdxplora.agent.turns import Turn, Usage
    from fastmdxplora.gui.server import start_dashboard_session

    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", tempfile.mkdtemp())
    study = tmp_path / "study"
    shutil.copytree(RECORDED, study)
    replies = ["The density is 1.234 g/mL.", "Yes, it is well folded.",
               "The RMSD is 9.87 nm.", "You asked about 55 ns.",
               "As I said, 1.234 g/mL."]

    def complete(prompt: str) -> str:
        raise AssertionError("asked in text")

    complete.turn = lambda *a, **k: Turn(replies.pop(0), (), Usage(calls=1))
    monkeypatch.setattr(agent_mod, "completion_for", lambda *a, **k: complete)
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.set_default_timeout(60000)
            page.goto(session.url + "#agent", wait_until="domcontentloaded")
            for n, asked in enumerate(("Its density?", "Is it folded?", "Its RMSD?",
                                       "Is 55 ns enough?", "Sure?")):
                ready(page)
                page.fill("#agent-request", asked)
                page.keyboard.press("Enter")
                page.wait_for_function(
                    f"() => document.querySelectorAll('#agent-thread .agent-answer').length > {n}")
            ready(page)

            def under() -> list:
                return page.evaluate("""() => [...document.querySelectorAll(
                    '#agent-thread .agent-answer')].map(a => {
                      const line = a.parentElement.querySelector('.agent-own-numbers');
                      return line ? line.textContent : ''; })""")

            # A record cited stands under the third, and the fourth was
            # told its number; the last says its own again.
            live = under()
            page.reload(wait_until="domcontentloaded")
            page.wait_for_function(
                "() => document.querySelectorAll('#agent-thread .agent-answer').length === 5")
            again = under()
            browser.close()
    finally:
        session.server.shutdown()
    assert live == again == [SAID, "", "", "", SAID]
