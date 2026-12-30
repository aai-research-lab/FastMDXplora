"""A mean whose frames begin just after a change of state is given no error.

The start of a mean is chosen where the most independent samples remain, which
for a series that changes state once or twice is just after a change: what is
left hardly moves, and its error was many times too small. Registered and
counted on two sets in ``preregistration/stopping-calibration.md``, "A fifth
remedy"."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path

import numpy as np
import pytest

from fastmdxplora import statistics
from fastmdxplora.statistics import mean_record, summarise

ROOT = Path(__file__).parent.parent
REGISTERED = ROOT / "preregistration"


def _script():
    spec = importlib.util.spec_from_file_location("arrival_rows", REGISTERED / "arrival_rows.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _changed_once(seed: int = 1, *, at: int = 1000, by: float = 5.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.where(np.arange(2000) < at, 0.0, by) + rng.standard_normal(2000)


def test_the_limits_are_the_registered_ones() -> None:
    assert (statistics.MEAN_RULES, statistics.ARRIVED_WITHIN,
            statistics.ARRIVAL_LEAST_LEFT_OUT) == (6, 8.0, 8)
    assert _script().LIMIT == 8


@pytest.mark.parametrize("discard", [0, 7, 8, 40, 600, 601])
def test_the_distance_is_the_registered_script_s(discard: int) -> None:
    values = _changed_once()
    ours = statistics._away_as_it_starts(values, discard, 0.02)
    assert ours == pytest.approx(_script().arrival(values, discard, 0.02))
    assert (ours > 0) is (discard >= 8)


def test_a_run_that_changed_state_once_has_no_error() -> None:
    record = mean_record(_changed_once(), frame_interval_ns=0.01)
    assert record["withheld_code"] == "analysis.sampling.correlation_unresolved"
    assert np.isnan(record["standard_error"]) and record["away_in_errors"] > 8
    assert "somewhere else just before" in record["not_a_measurement"]
    assert "different starting structures" in record["not_a_measurement"]


def test_a_gradual_equilibration_keeps_its_error() -> None:
    """Ten spreads away, relaxing over a tenth of the run."""
    rng, given = np.random.default_rng(4), 0
    for _ in range(20):
        fall = 10.0 * np.exp(-np.arange(2000) / 100.0)
        given += summarise(fall + rng.standard_normal(2000))[1] is None
    assert given >= 19


def test_a_run_in_one_state_keeps_its_error() -> None:
    rng = np.random.default_rng(5)
    assert all(summarise(rng.standard_normal(2000))[1] is None for _ in range(20))


def test_how_much_more_is_not_said_of_samples_it_has() -> None:
    """It holds hundreds of independent samples; 25 of them are not what it lacks."""
    from fastmdxplora.gui.problems_view import _more_sampling

    record = mean_record(_changed_once(), frame_interval_ns=0.01)
    said = _more_sampling(record["shortfall"])
    assert "somewhere else just before" in said and "from different structures" in said
    assert "independent samples" not in said and "too short" not in said
    kept = record["n_frames"] - record["discard"]
    assert record["shortfall"]["more_frames"] >= kept  # as long again, at least


def test_the_figure_does_not_say_too_few_samples(tmp_path: Path) -> None:
    from fastmdxplora.analysis.rg import Rg

    analysis = Rg(output_dir=str(tmp_path))
    said = analysis._mean_label(mean_record(_changed_once()), False)
    assert "somewhere else just before it" in said and "too few" not in said


def test_the_report_says_where_it_was_and_not_that_it_is_short(tmp_path: Path) -> None:
    from fastmdxplora.report.document import _convergence_section
    from fastmdxplora.simulation.sampling_ask import sampling_asked_for

    values = _changed_once()
    now = assess(values)
    recorded = assess(values, json.loads(json.dumps(mean_record(values), default=str)))
    assert now.changed_state and recorded.changed_state
    assert not assess(np.random.default_rng(1).standard_normal(2000)).changed_state
    for name, series in (("rg", values), ("rmsd", np.random.default_rng(1).normal(size=2000))):
        folder = tmp_path / "analysis" / name
        folder.mkdir(parents=True)
        np.savetxt(folder / f"{name}.dat", series)
        (folder / "options.json").write_text(json.dumps(
            {"analysis": name, "findings": {"mean": mean_record(series, frame_interval_ns=0.01)}},
            default=str), encoding="utf-8")
    section = _convergence_section(tmp_path)
    assert "Somewhere else until just before the frames averaged" in section
    assert "Too short to tell how correlated" not in section
    # It has its samples: no length of run is asked for them.
    assert sampling_asked_for(tmp_path) is None


def assess(values: np.ndarray, record: dict | None = None):
    from fastmdxplora.report.convergence import assess_series

    return assess_series("rg", values, record=record)


def test_a_segment_is_not_asked_where_the_run_was() -> None:
    """A joined run's segments are judged as before: the run before a segment
    is not in it."""
    from fastmdxplora.statistics import summarise_segments

    values = np.concatenate([_changed_once(), 5 + np.random.default_rng(2).normal(size=4000)])
    assert summarise(values[:2000])[1] is not None
    assert summarise_segments(values, [2000, 4000])[1] is None


def test_a_mean_taken_again_loses_what_the_last_one_said() -> None:
    from fastmdxplora.simulation.stopping import _RECOMPUTED

    assert "away_in_errors" in _RECOMPUTED


def test_the_counts_are_the_files_the_section_names() -> None:
    text = (REGISTERED / "stopping-calibration.md").read_text(encoding="utf-8")
    named = re.findall(r"`(stopping-calibration-arrival-[a-z-]+\.json)` \| `([0-9a-f]{64})`", text)
    assert len(named) == 6
    for name, sha in named:
        assert hashlib.sha256((REGISTERED / name).read_bytes()).hexdigest() == sha, name


@pytest.mark.parametrize("which", ["registered", "heldout"])
def test_the_claims_hold_in_the_counted_files(which: str) -> None:
    """Claims 1 to 5 as registered, read from what was counted."""
    held = json.loads((REGISTERED / f"stopping-calibration-arrival-rows-{which}.json").read_text())
    at = held["columns"].index
    fair = {"noise alone", "states half F20", "states half F50",
            *(f"equilibration {a} T{t}" for a in (3, 10, 30) for t in (3, 6, 10)),
            *(f"ringing {a} T{t}" for a in (10, 30) for t in (6, 10))}
    arrives = {f"arrives by a jump of {a} at {p}%" for a in (5, 10) for p in (5, 10)}
    trapped = {"states half F1", "states half F2", "jump at 0.5"}
    judged = 0
    for row in held["rows"]:
        name, hold = row[at("row")], row[at("hold")]
        wrong = row[at("given")] - hold
        if name in fair | arrives and hold >= 100:
            least = 0.8 if name in arrives else 0.95 if row[at("frames")] == 10000 else 0.98
            assert row[at("hold_with")] >= least * hold, row
            judged += 1
        elif name in trapped and wrong >= 100:
            assert row[at("given_with")] - row[at("hold_with")] <= 0.3 * wrong, row
            judged += 1
    assert judged == 122
    with_it, without = (json.loads((REGISTERED / f"stopping-calibration-arrival-{b}{which}.json")
                                   .read_text()) for b in ("", "baseline-"))
    now = {case["case"]: case for case in with_it["cases"]}
    before = {case["case"]: case for case in without["cases"]}
    for name in ("fast_one_run", "fast_three_replicas", "slow_one_run", "slow_three_replicas"):
        assert now[name]["met"]["holds"], name
    for name in ("fast_three_replicas", "slow_one_run", "transient_three_replicas"):
        assert now[name]["outcomes"]["met"] >= 0.9 * now[name]["studies"], name
    assert (before["slow_three_replicas"]["outcomes"]["met"]
            - now["slow_three_replicas"]["outcomes"]["met"]) <= 25
    for one, other in zip(without["withholding"], with_it["withholding"]):
        if one["multiple"] >= 50:
            assert other["withheld"] - one["withheld"] <= 10
    for name in ("two_states_one_start", "two_states_drawn_starts"):
        assert now[name]["false_determinations"] <= before[name]["false_determinations"]
