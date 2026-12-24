"""An error read from one run is said to be one within that run, and an
occupancy's error waits for 10 formations.

A motion slower than the run can repeat a few times is lost in the noise of
the correlation, so the error read past it is too small. A check that reads a
run's slowest motions was registered and counted
(`preregistration/stopping-calibration.md`, the fourth remedy) and not
adopted, because it also withheld fair errors of long equilibrations. So
nothing more is withheld of a mean, and what its error leaves out is said.
"""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from fastmdxplora import statistics
from fastmdxplora.statistics import WITHIN_ONE_RUN, mean_record, summarise
from fastmdxplora.validation.stopping_calibration import FastAndSlow

SLOW = FastAndSlow(1.0, 0.05, 9 / 11, math.exp(-1 / 400), 0.2)


def _series(seed: int, n: int = 2000, process=SLOW) -> np.ndarray:
    rng = np.random.default_rng((31, seed))
    return process.more(rng, process.start(rng), n)


def test_a_slow_motion_is_not_withheld_and_the_rules_are_five() -> None:
    """The case the check was made for: it still gives an error, and the
    words beside it are what says the error does not see the slow mode."""
    assert statistics.MEAN_RULES == 5
    assert not hasattr(statistics, "SLOW_MOTION_LIMIT")
    given = [mean_record(_series(i)) for i in range(40)]
    stated = [r for r in given if not r.get("not_a_measurement")]
    assert len(stated) >= 30
    assert all(np.isfinite(r["standard_error"]) for r in stated)


def test_the_words_say_what_such_an_error_does_not_see() -> None:
    """The three things it names, and the documentation saying the same."""
    for said in ("slower than a fiftieth", "a state the run did not visit",
                 "Runs from different starts"):
        assert said in WITHIN_ONE_RUN
    docs = (Path(statistics.__file__).parents[2] / "docs" / "results.md"
            ).read_text(encoding="utf-8")
    assert "An error from one run is one within that run." in docs
    flowed = " ".join(docs.lower().split())
    for said in ("a state the run did not visit", "runs from different starts",
                 "a 50th"):
        assert said in flowed


@pytest.mark.parametrize("seen, given", [(9, False), (10, True)])
def test_an_occupancy_has_an_error_from_ten_formations(seen, given) -> None:
    """Two formations gave an error whose interval held the truth in a
    third of runs; 10 is what the registration counted."""
    from fastmdxplora.analysis.interaction_summary import occupancies

    contacts = [SimpleNamespace(kind="hbond", ligand_atom=0, protein_atom=1,
                                frame=20 * k + j)
                for k in range(seen) for j in range(8)]
    found = occupancies(contacts, 400)[0]
    assert found.episodes == seen and np.isfinite(found.uncertainty) == given


def test_a_contact_seen_five_times_is_still_well_sampled() -> None:
    """The fraction is readable from 5; only the error asks for 10."""
    from fastmdxplora.analysis.interaction_summary import occupancies

    contacts = [SimpleNamespace(kind="hbond", ligand_atom=0, protein_atom=1,
                                frame=20 * k + j)
                for k in range(5) for j in range(8)]
    found = occupancies(contacts, 400)[0]
    assert found.is_well_sampled and not np.isfinite(found.uncertainty)


def test_the_methods_say_it_beside_the_estimator() -> None:
    from fastmdxplora.report.methods import _estimator_sentences

    said = " ".join(_estimator_sentences({"rmsd": {"degrees_of_freedom": 20.0,
                                                   "rules": 5}}))
    assert WITHIN_ONE_RUN in said
    # And nothing claims a check that is not there.
    assert "cosine" not in said


def _recorded(root: Path, name: str, series: np.ndarray) -> dict:
    """One analysis folder with a determined mean, as an analysis writes it."""
    import json

    folder = root / "analysis" / name
    folder.mkdir(parents=True, exist_ok=True)
    np.savetxt(folder / f"{name}.dat", series)
    record = mean_record(series)
    assert not record.get("not_a_measurement")
    (folder / "options.json").write_text(json.dumps(
        {"analysis": name, "findings": {"mean": record}}, default=float),
        encoding="utf-8")
    return record


def test_the_slides_say_it_under_the_findings(tmp_path) -> None:
    from fastmdxplora.report.slides import _findings_bullets

    _recorded(tmp_path, "rg", _series(0))
    assert WITHIN_ONE_RUN in "\n".join(_findings_bullets(tmp_path))


def test_the_record_answer_says_it_under_the_means(tmp_path) -> None:
    from fastmdxplora.gui.records_answer import _found

    _recorded(tmp_path, "rg", _series(0))
    assert WITHIN_ONE_RUN in _found(tmp_path)


def test_it_is_not_said_where_no_error_was_given(tmp_path) -> None:
    """A page of withheld means has nothing for the sentence to be about."""
    import json

    from fastmdxplora.gui.records_answer import _found
    from fastmdxplora.report.document import _convergence_section
    from fastmdxplora.report.slides import _findings_bullets

    folder = tmp_path / "analysis" / "rmsd"
    folder.mkdir(parents=True)
    short = np.cumsum(np.random.default_rng(2).normal(0, 1, 40))
    np.savetxt(folder / "rmsd.dat", short)
    record = mean_record(short)
    assert record.get("not_a_measurement")
    (folder / "options.json").write_text(json.dumps(
        {"analysis": "rmsd", "findings": {"mean": record}}, default=float),
        encoding="utf-8")
    assert WITHIN_ONE_RUN not in _found(tmp_path)
    assert WITHIN_ONE_RUN not in _convergence_section(tmp_path)
    assert WITHIN_ONE_RUN not in "\n".join(_findings_bullets(tmp_path))


def test_the_study_page_s_run_table_says_it(tmp_path) -> None:
    import json

    from fastmdxplora.gui.report_page import _so_far

    run = tmp_path / "runs" / "a"
    folder = run / "analysis" / "rg"
    folder.mkdir(parents=True)
    (folder / "options.json").write_text(json.dumps(
        {"analysis": "rg", "findings": {"mean": {
            "mean": 1.0, "standard_error": 0.004, "unit": "nm"}}}), encoding="utf-8")
    runs = [{"run_id": "a", "path": str(run), "values": {}}]
    assert WITHIN_ONE_RUN in _so_far(tmp_path, runs, runs)


def test_the_comparison_of_runs_and_the_dashboard_say_it() -> None:
    """These two print it from the same constant; the dashboard holds a copy
    of its words, which this catches if either moves."""
    here = Path(statistics.__file__).parent
    assert "WITHIN_ONE_RUN" in (here / "batch" / "compare.py").read_text(encoding="utf-8")
    page = (here / "gui" / "templates" / "dashboard.html").read_text(encoding="utf-8")
    assert WITHIN_ONE_RUN in page
    # And only where an error is shown: the paragraph starts hidden and the
    # page unhides it where a mean was determined.
    assert 'id="analysis-results-within-run" hidden' in page
    script = (here / "gui" / "static" / "analysis-page.js").read_text(encoding="utf-8")
    assert "withinRun.hidden = !determined" in script
    guidance = (here / "mcp" / "content.py").read_text(encoding="utf-8")
    assert "one within that run" in guidance


def test_the_report_prints_it_where_a_mean_is_determined(tmp_path) -> None:
    from fastmdxplora.report.document import _convergence_section

    _recorded(tmp_path, "rg", _series(0))
    said = _convergence_section(tmp_path)
    assert WITHIN_ONE_RUN in said


def test_the_slow_case_still_gets_its_error() -> None:
    """The registration counted 82% of such runs given an error. Nothing is
    withheld for it here, so the share stays high and the words are the
    whole change."""
    given = 0
    for seed in range(60):
        equilibrated, why = summarise(_series(seed))
        assert why is None or "slowest motions" not in str(why)
        if why is None and np.isfinite(equilibrated.standard_error):
            given += 1
    assert given >= 45


def _compared(tmp_path, error):
    """The comparison of runs, with one mean that has an error or has none."""
    from fastmdxplora.batch.compare import _write_markdown

    md = tmp_path / "comparison_report.md"
    _write_markdown(
        md, {"sweep": {}},
        [{"run_id": "a", "sweep_values": {}}], None, {}, {}, ["rg"],
        {"a": {"rg": {"mean": 1.0, "error": error, "recorded": True,
                      "qualified": False}}},
        tmp_path / "runs.csv")
    return md.read_text(encoding="utf-8")


def test_the_comparison_of_runs_says_it_beside_an_error(tmp_path) -> None:
    said = _compared(tmp_path, 0.004)
    assert "\u00b1" in said and WITHIN_ONE_RUN in said


def test_and_not_where_no_run_recorded_one(tmp_path) -> None:
    said = _compared(tmp_path, None)
    assert "\u00b1" not in said and WITHIN_ONE_RUN not in said


def test_the_study_page_s_table_says_it_only_with_an_error(tmp_path) -> None:
    import json

    from fastmdxplora.gui.report_page import _so_far

    run = tmp_path / "runs" / "a"
    folder = run / "analysis" / "rg"
    folder.mkdir(parents=True)
    (folder / "options.json").write_text(json.dumps(
        {"analysis": "rg", "findings": {"mean": {"mean": 1.0, "unit": "nm"}}}),
        encoding="utf-8")
    runs = [{"run_id": "a", "path": str(run), "values": {}}]
    assert WITHIN_ONE_RUN not in _so_far(tmp_path, runs, runs)


@pytest.mark.parametrize("hatched, pale, both, said", [
    (0, 0, 0, []),
    (3, 0, 0, ["3 hatched"]),
    (0, 3, 0, ["3 pale", "withheld, not small"]),
    # Every hatched bar also has no error: five bars, not ten.
    (5, 5, 5, ["5 hatched", "withheld, not small"]),
    (4, 9, 4, ["4 hatched", "5 more pale", "withheld, not small"]),
    # A record an earlier release wrote can hold an error for a hatched bar.
    (1, 1, 0, ["1 hatched", "1 more pale", "withheld, not small"]),
])
def test_the_figure_counts_its_two_kinds_of_bar_apart(hatched, pale, both, said) -> None:
    from fastmdxplora.analysis.interaction_summary import bar_notes

    notes = bar_notes(hatched, pale, both)
    assert bar_notes(hatched, pale, both, mark="dashed") == [
        note.replace("hatched", "dashed") for note in notes]
    assert len(notes) == len(said)
    for note, want in zip(notes, said):
        assert want in note
    # Never a count a reader would add to more bars than there are.
    numbers = [int(word) for note in notes for word in note.split() if word.isdigit()]
    assert sum(n for n in numbers if n != 10) <= max(hatched, pale) + hatched
