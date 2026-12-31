"""A mean withheld because the run was somewhere else just before its frames.

It has its independent samples. The report's Summary, the footnotes of the tables,
the replicas' line, a chart's caption and the Overview's lead said all the same that
it had too few, or that the run was too short, and named a longer run as the remedy.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from fastmdxplora.statistics import NOT_DETERMINED, mean_record

ELSEWHERE = "somewhere else until just before the frames averaged"


def _jump(seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.where(np.arange(2000) < 1000, 0.0, 5.0) + rng.standard_normal(2000)


def _slow(seed: int = 3) -> np.ndarray:
    rng, x = np.random.default_rng(seed), [0.0]
    for _ in range(199):
        x.append(0.97 * x[-1] + rng.standard_normal())
    return np.array(x)


@pytest.mark.parametrize("series, said, not_said", [
    ({"rg": _jump()}, f"its mean is not determined: it was {ELSEWHERE}; see", "too few"),
    ({"rg": _jump(), "rmsd": _jump(2)},
     f"their means are not determined: they were {ELSEWHERE}; see", "too few")])
def test_the_summary_says_why(tmp_path, monkeypatch, series, said, not_said) -> None:
    from fastmdxplora.report import document
    from fastmdxplora.report.convergence import assess_run

    monkeypatch.setattr(document, "_assess_this_run", lambda root: assess_run(series))
    text = document._how_many_equilibrated(tmp_path)
    assert said in text and not_said not in text


def test_two_reasons_are_each_counted(tmp_path, monkeypatch) -> None:
    from fastmdxplora.report import document

    rows = [{"equilibrated": True, "determined": False, "changed_state": i == 0} for i in range(3)]
    monkeypatch.setattr(document, "_assess_this_run", lambda root: {
        "observables": dict(enumerate(rows))})
    text = document._how_many_equilibrated(tmp_path)
    assert "too few independent samples of 2 of them, or does not resolve their" in text
    assert f", and 1 was {ELSEWHERE}; see" in text


def test_the_replicas_line_says_why() -> None:
    from fastmdxplora.batch.aggregate import _spread_not_an_error

    all_three = _spread_not_an_error(3, 3, 3, changed=3)
    assert "too short" not in all_three
    assert f"runs that were {ELSEWHERE} can each be caught in one state." in all_three
    mixed = _spread_not_an_error(2, 3, 2, changed=1)
    assert "too short to resolve" in mixed and f"a run that was {ELSEWHERE} can be caught" in mixed


def test_every_footnote_names_it() -> None:
    import fastmdxplora

    root = Path(fastmdxplora.__file__).parent
    assert ELSEWHERE in NOT_DETERMINED
    script = (root / "gui/static/runs-compared.js").read_text(encoding="utf-8")
    assert " ".join(NOT_DETERMINED.split()) in " ".join(script.replace('" +\n', "").replace(
        '        "', "").split())


def _study(root: Path, series: dict[str, np.ndarray]) -> Path:
    for name, values in series.items():
        folder = root / "analysis" / name
        folder.mkdir(parents=True)
        np.savetxt(folder / f"{name}.dat", values)
        (folder / "options.json").write_text(json.dumps({"analysis": name, "findings": {
            "mean": mean_record(values, frame_interval_ns=0.001)}}, default=str), encoding="utf-8")
    (root / "analysis" / "analysis_manifest.json").write_text(json.dumps({
        "n_frames": 2000, "results": {name: {"status": "ok"} for name in series}}))
    return root


def test_a_chart_s_caption_says_why(tmp_path) -> None:
    from fastmdxplora.gui.report_dashboard import _what_the_analysis_found as caption

    _study(tmp_path, {"rg": _jump()})
    said = caption(tmp_path / "analysis" / "rg" / "rg.dat")
    assert f"not determined: it was {ELSEWHERE}" in said and "too short" not in said


def test_the_overview_does_not_name_a_longer_run(tmp_path) -> None:
    from fastmdxplora.gui.overview_view import overview_payload
    from fastmdxplora.gui.records_answer import _no_figure

    root = _study(tmp_path, {"rg": _jump(), "rmsd": _jump(2)})
    lead = overview_payload(root)["lead"]
    assert f"were {ELSEWHERE}, so the remedy is runs from different starting structures" \
        in lead["said"]
    assert "more production" not in lead["said"] and lead["more_ns"] is None
    assert ELSEWHERE in _no_figure(root) and "no figure for how much more" not in _no_figure(root)


def test_the_agent_asks_first_for_other_runs(tmp_path) -> None:
    from fastmdxplora.gui.records_answer import _strengthen

    said = _strengthen(_study(tmp_path, {"rg": _jump(), "rmsd": _jump(2)}))
    assert ELSEWHERE in said and "\n\nReplicas" in said
    assert "A longer run first" not in said and "Then replicas" not in said


def test_what_the_energy_asks_for_is_not_counted_among_the_means(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace

    from fastmdxplora.gui import overview_view
    from fastmdxplora.simulation import sampling_ask

    monkeypatch.setattr(sampling_ask, "sampling_asked_for", lambda root: SimpleNamespace(
        analyses=["rmsd", "density"], more_ns=2.1, lower_bound=False, seconds=None, platform=""))
    said = overview_view._lead(tmp_path, 2, 0, changed=["Radius of gyration"])["said"]
    assert "should determine the 1 withheld for want of sampling" in said
    said = overview_view._lead(tmp_path, 2, 0, drifting=["RMSD", "Radius of gyration"])["said"]
    assert "more production" not in said and "are drifting between" in said


def test_a_longer_run_is_named_for_the_others_only(tmp_path) -> None:
    from fastmdxplora.gui.overview_view import overview_payload

    root = _study(tmp_path, {"rg": _jump(), "rmsd": _slow()})
    said = overview_payload(root)["lead"]["said"]
    assert "more production should determine the 1 withheld for want of sampling" in said
    assert f"was {ELSEWHERE}" in said
