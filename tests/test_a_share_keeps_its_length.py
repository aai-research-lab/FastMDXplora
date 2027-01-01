"""A share leaves checkpoints out. A study in pieces opened from one was
counted short: 2 ps for 3."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from fastmdxplora.analysis.joining import frames_missing
from fastmdxplora.sharing.pack import chosen_files
from fastmdxplora.simulation.resume import (
    extend_study,
    extended_production,
    extension_planned,
    production_done_ns,
)


def _piece(folder: Path, *, asked_ns: float, ran: int, finished: bool, record: bool,
           checkpoint: bool = False) -> None:
    where = folder / "simulation"
    where.mkdir(parents=True)
    (folder / "resolved_config.yml").write_text(yaml.safe_dump(
        {"simulation": {"duration_ns": asked_ns, "timestep_fs": 2.0}}), encoding="utf-8")
    if record:
        (where / "checkpoint.chk.json").write_text(json.dumps(
            {"stage": "production", "step": ran, "finished": finished,
             "timestep_fs": 2.0,
             "trajectory_interval_steps": 100}), encoding="utf-8")
    if finished:
        (where / "simulation_parameters.json").write_text(json.dumps(
            {"duration_ns_actual": ran * 2e-6}), encoding="utf-8")
    if checkpoint:
        (where / "checkpoint.chk").write_bytes(b"state")


def _opened(study: Path, **piece) -> Path:
    """2 ps and 1 ps more. The join writes the whole length in the study's
    own config."""
    _piece(study, asked_ns=0.003, ran=1000, finished=True, **piece)
    _piece(study / "segment-001", asked_ns=0.001, ran=500, finished=True, **piece)
    (study / "shared_from.json").write_text("{}", encoding="utf-8")
    return study


@pytest.mark.parametrize("record", [True, False], ids=["now", "packed-before"])
def test_an_extended_study_opens_at_the_length_it_ran(tmp_path, record):
    study = _opened(tmp_path / "study", record=record)

    assert production_done_ns(study) == pytest.approx(0.003)
    assert extended_production(study) == (pytest.approx(0.003), 2)


def test_a_piece_that_was_killed_is_counted_to_its_last_record(tmp_path):
    study = tmp_path / "study"
    _piece(study, asked_ns=0.012, ran=750, finished=False, record=True)
    _piece(study / "segment-001", asked_ns=0.0105, ran=5250, finished=True, record=True)
    (study / "shared_from.json").write_text("{}", encoding="utf-8")

    assert extended_production(study) == (pytest.approx(0.012), 2)


def test_a_run_of_a_study_of_several_too(tmp_path):
    run = tmp_path / "study" / "runs" / "one"
    _piece(run, asked_ns=0.003, ran=1000, finished=True, record=False)
    _piece(run / "segment-001", asked_ns=0.001, ran=500, finished=True, record=False)
    (tmp_path / "study" / "shared_from.json").write_text("{}", encoding="utf-8")

    assert extended_production(run) == (pytest.approx(0.003), 2)


def test_the_share_takes_each_record_and_no_checkpoint(tmp_path):
    study = tmp_path / "study"
    _piece(study, asked_ns=0.002, ran=1000, finished=True, record=True, checkpoint=True)

    names = {entry["path"] for entry in chosen_files(study)}

    assert "simulation/checkpoint.chk.json" in names
    assert "simulation/checkpoint.chk" not in names


def test_an_older_share_with_a_stopped_piece_is_not_summed_short(tmp_path):
    study = tmp_path / "study"
    _piece(study, asked_ns=0.012, ran=1000, finished=True, record=False)
    _piece(study / "segment-001", asked_ns=0.004, ran=500, finished=False, record=False)
    _piece(study / "segment-002", asked_ns=0.004, ran=2000, finished=True, record=False)
    (study / "shared_from.json").write_text("{}", encoding="utf-8")

    assert extended_production(study) is None


def test_extending_an_opened_share_says_it_has_no_checkpoint(tmp_path):
    """Not that the trajectories it left out are missing."""
    study = _opened(tmp_path / "study", record=True)
    (study / "resolved_config.yml").write_text(
        "systems: [{system: pep.pdb}]\nsimulation: {duration_ns: 0.003}\n", encoding="utf-8")

    plan, _, said = extension_planned(study, more_ns=0.001)
    refusal = said or plan.refusal

    assert "opened from a share" in refusal and "is not there" not in refusal


def test_a_refused_extension_renames_nothing_in_an_opened_share(tmp_path):
    study = _opened(tmp_path / "study", record=True)
    _piece(study / "segment-002", asked_ns=0.001, ran=500, finished=True, record=True)
    (study / "resolved_config.yml").write_text(
        "systems: [{system: pep.pdb}]\nsimulation: {duration_ns: 0.004}\n", encoding="utf-8")
    before = sorted(p.name for p in study.iterdir() if not p.name.startswith("."))

    extend_study(study, more_ns=0.001)

    assert sorted(p.name for p in study.iterdir() if not p.name.startswith(".")) == before


def test_a_lost_trajectory_beside_its_checkpoint_is_still_said(tmp_path):
    """A share packed with `--share-all` holds both."""
    study = _opened(tmp_path / "study", record=True, checkpoint=True)

    assert "is not there" in frames_missing(study)
