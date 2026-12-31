"""The report of a run killed in production says that it was cut short.

A kill writes no record of its own. The Summary read as if the run had ended, and
"What would support it" gave a Config with `extra_ns` where `fastmdx resume` is the
step.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import yaml

from fastmdxplora.report.document import _cut_short_said, _what_more_sampling_needs
from fastmdxplora.simulation.resume import cut_short
from fastmdxplora.statistics import mean_record
from tests.test_a_piece_stopped_off_an_energy_row_is_read_by_its_clock import (
    VARIABLE, _checkpoint, _piece, _record)

STEADY = {**VARIABLE, "integrator": "langevin_middle", "timestep_fs": 2.0}


def _killed(tmp_path: Path, simulation: dict, step: int = 1500) -> Path:
    """A study of 3,000 steps as a kill leaves it, ``step`` in its checkpoint."""
    root = tmp_path / "a study"
    own = _piece(root, None)
    _checkpoint(own, step, finished=step == 3000, time_ps=step * 0.002)
    (root / "resolved_config.yml").write_text(yaml.safe_dump({
        "systems": [{"id": "tri", "system": "tri.pdb"}],
        "simulation": {**simulation, "production_steps": 3000,
                       "nvt_steps": 100, "npt_steps": 100}}), encoding="utf-8")
    folder = root / "analysis" / "rg"
    folder.mkdir(parents=True)
    rng, slow = np.random.default_rng(1), [0.0]
    for _ in range(199):
        slow.append(0.98 * slow[-1] + rng.normal())
    (folder / "options.json").write_text(json.dumps({"analysis": "rg", "findings": {
        "mean": mean_record(np.array(slow), frame_interval_ns=1e-5)}}, default=str),
        encoding="utf-8")
    return root


def test_it_says_how_much_was_kept_and_what_carries_it_on(tmp_path) -> None:
    root = _killed(tmp_path, STEADY)
    said = _cut_short_said(root)
    assert "**Production was cut short:** 3 ps of the 6 ps asked for was kept" in said
    assert f"`fastmdx resume '{root}'` carries it on" in said
    more = _what_more_sampling_needs(root)
    assert "What would support it" in more and "This run has not ended: 3 ps of the 6 ps" in more
    assert "fastmdx resume" in more and "extra_ns" not in more


@pytest.mark.parametrize("own, kept", [(1500, "4 ps of the 6 ps"), (3000, "7 ps of the 9 ps")])
def test_one_whose_next_piece_was_cut_too_is_counted_whole(tmp_path, own, kept) -> None:
    """Killed and its resume killed, or extended and the extension killed: it read
    as if it had ended, and the rest was dropped without a word."""
    root = _killed(tmp_path, STEADY, step=own)
    if own == 3000:
        _record(root, {**STEADY, "production_steps": 3000}, {"production_steps": 3000})
    piece = _piece(root, "segment-001")
    _checkpoint(piece, 500, finished=False, time_ps=1.0)
    (root / "segment-001" / "resolved_config.yml").write_text(yaml.safe_dump({
        "systems": [{"id": "tri", "system": "tri.pdb"}],
        "simulation": {**STEADY, "duration_ns": 0.003, "nvt_steps": 0, "npt_steps": 0}}))
    said = _cut_short_said(root)
    assert f"{kept} asked for was kept" in said and "fastmdx resume" in said


def test_one_stopped_before_its_production_kept_none(tmp_path) -> None:
    root = _killed(tmp_path, STEADY)
    for file in (root / "simulation").glob("checkpoint.chk*"):
        file.unlink()
    said = _cut_short_said(root)
    assert "**No production was kept:**" in said and "of the 6 ps asked for" in said
    assert "fastmdx resume" in said


def test_the_summary_holds_it_and_a_window_names_its_study(tmp_path, monkeypatch) -> None:
    from fastmdxplora.batch import explorer
    from fastmdxplora.report.document import PhaseContext, _summary_section

    root = _killed(tmp_path, STEADY)
    phases = PhaseContext.__new__(PhaseContext)
    monkeypatch.setattr(PhaseContext, "is_analysis_from_existing_trajectory", False,
                        raising=False)
    assert "Production was cut short" in _summary_section(phases, root)
    monkeypatch.setattr(explorer, "campaign_of", lambda run: tmp_path / "campaign")
    assert f"`fastmdx resume {tmp_path / 'campaign'}`" in _cut_short_said(root)


def test_a_varying_step_gives_no_length(tmp_path) -> None:
    said = _cut_short_said(_killed(tmp_path, VARIABLE))
    assert "stopped before the end asked for" in said and " ps " not in said


def test_one_that_no_resume_carries_on_is_not_told_to(tmp_path, monkeypatch) -> None:
    from fastmdxplora.simulation import resume

    root = _killed(tmp_path, STEADY)
    monkeypatch.setattr(resume, "_where_it_stands",
                        lambda *a, **k: (False, "Energy is NaN", False, None))
    assert "cut short" in _cut_short_said(root) and "fastmdx resume" not in _cut_short_said(root)


def test_a_piece_with_no_checkpoint_is_run_again(tmp_path) -> None:
    root = _killed(tmp_path, STEADY)
    _piece(root, "segment-001")
    (root / "segment-001" / "resolved_config.yml").write_text(yaml.safe_dump({
        "systems": [{"id": "tri", "system": "tri.pdb"}],
        "simulation": {**STEADY, "duration_ns": 0.003, "nvt_steps": 0, "npt_steps": 0}}))
    said = _cut_short_said(root)
    assert "3 ps of the 6 ps asked for was kept" in said and "fastmdx resume" in said


def test_nothing_is_said_of_a_share(tmp_path) -> None:
    root = _killed(tmp_path, STEADY)
    (root / "shared_from.json").write_text("{}")
    assert cut_short(root) is None


@pytest.mark.parametrize("state", ["ended", "going"])
def test_nothing_is_said_of_one_that_ended_or_is_going(tmp_path, monkeypatch, state) -> None:
    from fastmdxplora.simulation import resume

    root = _killed(tmp_path, STEADY, step=3000 if state == "ended" else 1500)
    if state == "ended":
        _record(root, {**STEADY, "production_steps": 3000}, {"production_steps": 3000})
    else:
        monkeypatch.setattr(resume, "being_carried_on", lambda root: True)
    assert cut_short(root) is None and _cut_short_said(root) == ""
