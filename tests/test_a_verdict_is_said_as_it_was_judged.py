"""What is said of a mean agrees with how it was judged.

A ratio of variances was said as a scatter; segments apart by chance were
told that their errors were too small; a quantity that never changed was told
to run longer; and a reweighted mean refused for holding under 25 independent
samples could say that it held more.
"""

from __future__ import annotations

import math
import re

import numpy as np
import pytest

from fastmdxplora.statistics import (
    _beyond_chance,
    correlation_is_resolved,
    mean_record,
    statistical_inefficiency,
    summarise_segments,
)

CONSTANTS = [3.0, 0.0, 0.1, 0.3, 1 / 3, 298.15, 1e-9]


def _series(inefficiency: float, frames: int, seed: int) -> np.ndarray:
    phi = (inefficiency - 1) / (inefficiency + 1)
    x = np.random.default_rng(seed).normal(size=frames)
    for i in range(1, frames):
        x[i] = phi * x[i - 1] + math.sqrt(1 - phi * phi) * x[i]
    return x


def _weights(frames: int):
    from fastmdxplora.analysis.reweight import Weights

    weights = Weights.__new__(Weights)
    object.__setattr__(weights, "values", np.ones(frames))
    try:
        object.__setattr__(weights, "effective_sample_size", float(frames))
    except AttributeError:
        pass
    return weights


@pytest.mark.parametrize("value", CONSTANTS)
def test_a_constant_is_said_constant(value) -> None:
    from fastmdxplora.analysis.reweight import reweighted_estimate

    record = mean_record(np.full(401, value))
    assert record["withheld_code"] == "analysis.sampling.no_variance"
    assert record["mean"] == value and record["standard_deviation"] == 0.0
    assert record["discard"] == 0 and "shortfall" not in record
    _pooled, why = summarise_segments(np.full(90, value), [30, 60])
    assert why.refusal.code == "analysis.sampling.no_variance"
    assert reweighted_estimate(np.full(90, value), _weights(90))[
        "refusal"] == "analysis.sampling.no_variance"


def test_one_constant_segment_is_not_said_unresolved() -> None:
    x = np.concatenate([_series(1.0, 400, 1), np.full(400, 0.3)])
    _pooled, why = summarise_segments(x, [400])
    assert why.refusal.code == "analysis.sampling.no_variance"
    assert "numbered 1 from zero" in str(why)


def test_the_report_s_checks_leave_a_constant_out() -> None:
    from fastmdxplora.report.convergence import assess_run

    held, moving = np.full(400, 0.3), _series(1.0, 400, 2)
    both = assess_run({"rg": held, "rmsd": moving})
    assert any("same in every frame" in f for f in both["findings"])
    assert not any("Too " in f for f in both["findings"])
    checks = {c["check"]: c for c in both["checks"]}
    assert checks["correlation"]["passed"] and checks["sampled"]["passed"]
    assert "Rg" not in checks["correlation"]["detail"]
    assert both["interpretable"]
    alone = assess_run({"rg": held})
    assert not alone["interpretable"]
    assert {c["check"]: c["passed"] for c in alone["checks"]}["sampled"] is None


def test_a_joined_run_partly_constant_is_not_said_constant() -> None:
    from fastmdxplora.report.convergence import assess_run

    for x in (np.concatenate([_series(1.0, 200, 3), np.full(200, 0.3)]),
              np.concatenate([np.full(200, 0.3), np.full(200, 1.3)])):
        said = assess_run({"rg": x, "rmsd": _series(1.0, 400, 2)}, joins=[200])
        assert not any("same in every frame averaged" in f for f in said["findings"])
        assert not said["interpretable"]


def test_a_constant_s_convergence_view_leaves_nothing_out() -> None:
    from fastmdxplora.statistics import convergence_of

    view = convergence_of(np.full(400, 0.1))
    assert view["equilibration"]["discard_frames"] == 0
    assert view["running_mean"]["frames"][-1] == 400
    assert view["histogram"]["discarded"] is None


def test_a_single_frame_is_not_said_constant() -> None:
    from fastmdxplora.report.convergence import assess_run

    past = {"mean": 0.3, "discard": 500, "effective_samples": 1.0,
            "not_a_measurement": "Too few.", "rules": 5}
    for held, records in ((np.array([0.3]), {}), (_series(1.0, 300, 5), {"rg": past})):
        said = assess_run({"rg": held, "rmsd": _series(1.0, 400, 2)}, records=records)
        assert not any("same in every frame" in f for f in said["findings"])
        assert not said["interpretable"]


def test_a_short_constant_and_an_older_record_of_one() -> None:
    from fastmdxplora.report.convergence import assess_run

    old = {"mean": 0.3, "discard": 0, "effective_samples": 1.0, "standard_deviation": 0.0,
           "not_a_measurement": "This run is not long against its own correlation time: "
                                "...", "rules": 5}
    for frames, records in ((4, {}), (400, {"rg": old})):
        said = assess_run({"rg": np.full(frames, 0.3)}, records=records)
        assert len(said["findings"]) == 1
        assert "The same in every frame averaged" in said["findings"][0]


def test_a_scatter_is_said_as_one_and_not_as_a_ratio_of_variances() -> None:
    x = np.concatenate([_series(1.0, 400, 1), _series(1.0, 400, 2) + 0.5])
    pooled, why = summarise_segments(x, [400])
    assert why is None
    assert f"{math.sqrt(pooled.heterogeneity):.1f} times as far" in pooled.qualification
    assert "cannot tell a drift" in pooled.qualification


@pytest.mark.parametrize("count, critical", [
    (2, 3.841), (3, 5.991), (4, 7.815), (5, 9.488), (6, 11.070), (9, 15.507), (10, 16.919)])
def test_chance_is_the_chi_square_s(count, critical) -> None:
    """The 95th percentiles of the published tables."""
    assert not _beyond_chance((critical - 0.02) / (count - 1), count)
    assert _beyond_chance((critical + 0.02) / (count - 1), count)


def test_two_segments_apart_by_chance_are_not_said_to_disagree() -> None:
    for seed in range(200):
        pooled, why = summarise_segments(_series(1.0, 800, seed), [400])
        if why is None and 2.0 < pooled.heterogeneity < 3.8:
            assert "chance alone can do" in pooled.qualification
            assert "disagree" not in pooled.qualification
            return
    raise AssertionError("no such pair in 200")


def test_a_reweighted_refusal_quotes_what_it_was_judged_on() -> None:
    from fastmdxplora.analysis.reweight import reweighted_estimate

    seen = 0
    for seed in range(400):
        x = _series(3.0, 80, seed)
        if 80 / statistical_inefficiency(x) > 25 and not correlation_is_resolved(x):
            # Values that are not finite are no frames of it.
            for given in (x, np.concatenate([x, np.full(20, np.nan)])):
                record = reweighted_estimate(given, _weights(given.size))
                said = re.search(r"so ([\d.]+) of them", record["not_a_measurement"])
                assert float(said.group(1)) < 25
            record = reweighted_estimate(x, _weights(80))
            assert record["independent_samples"] < 25
            seen += 1
    assert seen


def test_the_table_the_summary_and_the_slides_agree_with_the_checks(
        monkeypatch, tmp_path) -> None:
    from fastmdxplora.report import document, slides
    from fastmdxplora.report.convergence import assess_run

    # Long, too short to say anything of drift, and beside one that moves.
    for held, others in ((np.full(400, 0.3), {}), (np.full(4, 0.3), {}),
                         (np.full(400, 0.3), {"rmsd": _series(1.0, 400, 2)})):
        said = assess_run({"rg": held, **others})
        assert said["observables"]["rg"]["equilibrated"] is None
        assert said["observables"]["rg"]["constant"] is True
        assert not any("Too short to say" in f for f in said["findings"])
        monkeypatch.setattr(document, "_assess_this_run", lambda _root, said=said: said)
        table = document._convergence_section(tmp_path)
        row = next(r for r in table.splitlines() if r.startswith("| Rg |"))
        assert row.endswith("| not judged, the same in every frame averaged |")
        summary = document._what_the_run_supports(tmp_path)
        assert "1 was the same in every frame averaged and not judged" in summary
        assert "All" not in summary and "could not be judged" not in summary
        bullet = next(b for b in slides._findings_bullets(tmp_path) if b.startswith("rg"))
        assert "same in every frame" in bullet and "too short" not in bullet


def test_a_constant_withheld_as_drifting_is_said_to_drift() -> None:
    from fastmdxplora.report.convergence import assess_run

    steps = np.concatenate([np.full(400, v) for v in (1.0, 2.0, 3.0)] + [np.full(2000, 4.0)])
    moved = {"mean": 4.0, "discard": 1200, "effective_samples": 1.0, "rules": 5,
             "not_a_measurement": "Its segments drift.",
             "withheld_code": "analysis.sampling.drifting"}
    said = assess_run({"rg": steps}, records={"rg": moved}, joins=[400, 800, 1200])
    rg = said["observables"]["rg"]
    assert rg["equilibrated"] is False and rg["constant"] is False
    assert not any("same in every frame" in f for f in said["findings"])


def test_the_overview_keeps_a_drift_whose_last_frames_are_constant(tmp_path) -> None:
    from fastmdxplora.gui.analysis_overview import _recorded

    rng = np.random.default_rng(0)
    x = np.concatenate([rng.normal(v, 0.1, 300) for v in range(5)] + [np.full(1000, 0.3)])
    record = mean_record(x, joins=[300, 600, 900, 1200, 1500], start_at_least=1500)
    assert record["withheld_code"] == "analysis.sampling.drifting"
    said = _recorded(tmp_path, "rg", record, False)
    assert said["drifting"] is True and said["constant"] is False
