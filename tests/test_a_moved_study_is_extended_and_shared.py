"""A study that was moved or renamed is still one study.

A piece killed before its record names its study by the folder it was in.
Once that was renamed, more production was simulated whole and then refused
at the join: "2 different sets of settings".
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from fastmdxplora.analysis.joining import (
    refuse_pieces_of_two_studies,
    survey_segments,
)
from fastmdxplora.config.loader import ConfigError
from fastmdxplora.refusals import StudyError

SYSTEM = "<System/>"
SHA = hashlib.sha256(SYSTEM.encode()).hexdigest()


def _piece(folder: Path, simulation: dict, *, recorded: bool, sha: str = SHA,
           ran_at: float = 310.0, ensemble: str = "npt", used: float | None = None) -> None:
    where = folder / "simulation"
    where.mkdir(parents=True)
    (where / "production.dcd").write_bytes(b"frames")
    (folder / "resolved_config.yml").write_text(yaml.safe_dump({"simulation": simulation}))
    (where / "checkpoint.chk").write_bytes(b"state")
    (where / "checkpoint.chk.json").write_text(json.dumps(
        {"stage": "production", "step": 100, "finished": recorded, "system_digest": sha,
         "temperature_K": ran_at, "timestep_fs": 2.0,
         "ensemble": ensemble}))
    if recorded:
        (where / "simulation_parameters.json").write_text(json.dumps({"prepared_system": {
            "system_xml_sha256": sha, "relative_to_run": "../setup"},
            **({} if used is None else {"pressure_bar_used": used})}))


def _study(root: Path, was: str, *, last: str = SHA) -> Path:
    """Its first run, a piece that ended, and one that was killed."""
    _piece(root, {"temperature_K": 310, "random_seed": 4}, recorded=False)
    (root / "setup").mkdir()
    for name, text in (("system.xml", SYSTEM), ("state.xml", "s"), ("topology.pdb", "t")):
        (root / "setup" / name).write_text(text)
    more = {"temperature_K": 310, "setup_from": was, "prepared_from": was}
    _piece(root / "segment-001", more, recorded=True)
    _piece(root / "segment-002", more, recorded=False, sha=last)
    return root


@pytest.mark.parametrize("where", ["study", "renamed", "far/away/other"])
def test_a_killed_piece_is_of_the_study_it_is_in(tmp_path, where):
    root = _study(tmp_path / where, str(tmp_path / "study"))
    pieces = survey_segments(root)
    assert len({piece.config_digest for piece in pieces}) == 1 and pieces[0].config_digest
    refuse_pieces_of_two_studies(root, pieces)


def test_another_study_where_this_one_was_is_not_taken_for_it(tmp_path):
    root = _study(tmp_path / "renamed", str(tmp_path / "study"))
    other = _study(tmp_path / "study", str(tmp_path / "study"))
    (other / "resolved_config.yml").write_text("simulation: {temperature_K: 280}\n")
    (other / "setup" / "system.xml").write_text("<Another/>")
    assert len({piece.config_digest for piece in survey_segments(root)}) == 1


def test_a_piece_of_another_system_is_refused_before_more_is_run(tmp_path, monkeypatch):
    from fastmdxplora import FastMDXplora
    from fastmdxplora.simulation.resume import extend_study, extension_planned

    root = _study(tmp_path / "renamed", str(tmp_path / "study"), last="f" * 64)
    with pytest.raises(StudyError, match="not all from the same study"):
        refuse_pieces_of_two_studies(root, survey_segments(root))
    monkeypatch.setattr(FastMDXplora, "explore", lambda *_a, **_k: pytest.fail("it ran"))
    answer = extend_study(root, more_ns=1.0)
    assert not answer["ok"] and answer["stage"] == "planning"
    assert "Nothing was run" in answer["error"]
    assert not (root / "segment-003").exists() and not (root / "segment-003.yml").exists()
    assert "Not as the first: segment-002." in answer["error"]
    # And a dry run says so.
    assert "not all from the same study" in extension_planned(root, more_ns=1.0)[2]


def test_a_moved_study_s_join_is_read_with_the_topology_beside_it(tmp_path):
    from fastmdxplora.sharing.pack import _opens_with

    run = tmp_path / "moved" / "runs" / "a"
    for name in ("simulation/trajectory_topology.pdb", "joined/production.dcd"):
        (run / name).parent.mkdir(parents=True, exist_ok=True)
        (run / name).write_text("x")
    (run / "joined" / "joined.json").write_text(json.dumps(
        {"topology": "/where/it/was/runs/a/simulation/trajectory_topology.pdb"}))
    root = tmp_path / "moved"
    assert _opens_with(root, "runs/a/joined/production.dcd", [str(root)]) == (
        "runs/a/simulation/trajectory_topology.pdb")


@pytest.mark.parametrize("held, entry", [
    ("setup/input.pdb", {"system": "pep.pdb"}),
    ("shared_setup/setup/input.pdb", {"system": "pep.pdb"}),
    ("runs/b__random-seed-1/setup/input.pdb", {"id": "b", "system": "pep.pdb"})])
def test_a_record_whose_structure_did_not_come_along_says_where_it_is(tmp_path, held, entry):
    from fastmdxplora.config.before_run import refuse_what_can_be_seen

    study, here = tmp_path / "study", tmp_path / "here"
    here.mkdir()
    (study / held).parent.mkdir(parents=True)
    (study / held).write_text("END\n")
    (study / "runs" / "bb").mkdir(parents=True, exist_ok=True)
    source = study / "resolved_config.yml"
    source.write_text("# FastMDXplora resolved configuration\n")
    config = {"systems": [entry]}
    with pytest.raises(ConfigError) as refused:
        refuse_what_can_be_seen(config, base=here, source=source)
    assert f"write `system: {study / held}`" in str(refused.value)
    assert refused.value.code == "environment.path.not_found"
    # As it says; and a Config a person wrote says nothing of a study.
    refuse_what_can_be_seen({"systems": [{**entry, "system": str(study / held)}]},
                            base=here, source=source)
    source.write_text("systems: pep.pdb\n")
    with pytest.raises(ConfigError) as refused:
        refuse_what_can_be_seen(config, base=here, source=source)
    assert "record of the study" not in str(refused.value)


@pytest.mark.parametrize("recorded", [True, False])
def test_the_same_system_at_another_temperature_is_another_study(tmp_path, recorded):
    root = _study(tmp_path / "renamed", str(tmp_path / "study"))
    _piece(root / "segment-003", {"temperature_K": 350, "setup_from": str(tmp_path / "hot")},
           recorded=recorded, ran_at=350.0)
    with pytest.raises(StudyError, match=r"segment-003, which ran at temperature \(K\) 350\."):
        refuse_pieces_of_two_studies(root, survey_segments(root))


def test_a_record_that_says_another_temperature_than_ran_is_no_other_study(tmp_path):
    """A 2.6.1 record could say 300 K of a run at 310."""
    root = _study(tmp_path / "study", str(tmp_path / "study"))
    (root / "resolved_config.yml").write_text("simulation: {temperature_K: 300}\n")
    assert len({piece.config_digest for piece in survey_segments(root)}) == 1


def test_a_piece_killed_before_its_first_checkpoint_does_not_keep_the_study(tmp_path):
    """It is set aside; judged by the folder its study was in, it had the
    renamed study refused."""
    from fastmdxplora.simulation.resume import _before_extending

    root = _study(tmp_path / "renamed", str(tmp_path / "study"))
    _piece(root / "segment-003", {"setup_from": str(tmp_path / "study")}, recorded=False)
    for left in (root / "segment-003" / "simulation").glob("checkpoint*"):
        left.unlink()
    refused = _before_extending(root)[1]
    assert refused is None or "same study" not in refused["error"]


def test_the_command_line_says_where_a_record_s_structure_is(tmp_path, monkeypatch, capsys):
    from fastmdxplora.cli.main import main

    study = tmp_path / "study"
    held = study / "runs" / "s2__random-seed-1" / "setup" / "input.pdb"
    held.parent.mkdir(parents=True)
    held.write_text("END\n")
    (tmp_path / "one.pdb").write_text("END\n")
    (study / "resolved_config.yml").write_text(
        "# FastMDXplora resolved configuration\nsystems:\n- system: one.pdb\n- system: pep.pdb\n")
    monkeypatch.chdir(tmp_path)
    assert main(["explore", "--config", str(study / "resolved_config.yml"), "--dry-run"])
    assert f"write `system: {held}`" in capsys.readouterr().err


@pytest.mark.parametrize("held, one", [(1000.0, False), (1.0, True), (None, True)])
def test_the_same_system_at_another_pressure_is_another_study(tmp_path, held, one):
    root = _study(tmp_path / "study", str(tmp_path / "study"))
    (root / "simulation" / "simulation_parameters.json").write_text('{"pressure_bar_used": 1.0}')
    _piece(root / "segment-003", {"setup_from": str(tmp_path / "study"), "pressure_bar": held},
           recorded=False)
    assert (len({piece.config_digest for piece in survey_segments(root)}) == 1) is one


@pytest.mark.parametrize("ensemble, first_recorded, one", [
    ("npt", True, False),
    # No barostat held the pressure a constant-volume run's record gives.
    ("nvt", True, True),
    # The first run was killed: its config can have been written since.
    ("npt", False, True)])
def test_a_pressure_nothing_held_is_not_compared(tmp_path, ensemble, first_recorded, one):
    root = tmp_path / "study"
    _piece(root, {"temperature_K": 310}, recorded=first_recorded, ensemble=ensemble, used=5.0)
    _piece(root / "segment-001", {"setup_from": str(root)}, recorded=True, ensemble=ensemble,
           used=1.0)
    assert (len({piece.config_digest for piece in survey_segments(root)}) == 1) is one


@pytest.mark.parametrize("said", [{"temperature_K": 300.0}, {}])
def test_a_killed_run_is_carried_on_at_what_it_ran_at(tmp_path, said):
    """Planned at the 300 K its record said, the piece ran and was refused."""
    from fastmdxplora.simulation.resume import continuation_of

    root = tmp_path / "study"
    _piece(root, {**said, "duration_ns": 1.0, "timestep_fs": 2.0},
           recorded=False)
    plan = continuation_of(root, more_ns=0.5)
    assert plan.possible, plan.refusal
    assert plan.config["simulation"]["temperature_K"] == 310.0


def test_a_piece_whose_checkpoint_says_nothing_is_set_aside_not_judged(tmp_path):
    from fastmdxplora.simulation.resume import _before_extending

    root = _study(tmp_path / "renamed", str(tmp_path / "study"))
    _piece(root / "segment-003", {"setup_from": str(tmp_path / "study")}, recorded=False)
    (root / "segment-003" / "simulation" / "checkpoint.chk.json").unlink()
    refused = _before_extending(root)[1]
    assert refused is None or "same study" not in refused["error"]
