"""A study stopped while it was carried on is resumed as a study.

The second stop said `fastmdx resume STUDY/segment-001`. Followed, that made
a study inside the piece: its analyses and report left out what ran before
it, the study itself was left as it was, and the command exited 0.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from fastmdxplora.refusals import StudyError
from fastmdxplora.simulation import resume, runner


@pytest.fixture
def study(tmp_path: Path) -> Path:
    root = tmp_path / "study"
    for folder in (root, root / "segment-001"):
        (folder / "simulation").mkdir(parents=True)
        (folder / "resolved_config.yml").write_text(yaml.safe_dump({
            "systems": [{"system": "p.pdb"}], "output": str(folder),
            "simulation": {"production_steps": 100}}))
        (folder / "manifest.json").write_text(json.dumps({"phases": [
            {"name": "simulation", "status": "error", "message": "Production was stopped.",
             "refusal": {"code": "simulation.run.stopped", "retryable": True}}]}))
    return root


def _held(root: Path) -> dict[str, bytes]:
    return {str(path.relative_to(root)): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def _stopped(folder: Path, *, on_frame: bool, step: int, monkeypatch) -> str:
    monkeypatch.setattr(runner, "_write_checkpoint_set", lambda *_a, **_k: None)
    monkeypatch.setattr(runner, "_time_ps", lambda _s: 1.0)
    stop = runner._StopRequests(folder)
    stop.signal, stop.at_step, stop.on_frame = 15, step, on_frame
    with pytest.raises(StudyError) as said:
        runner._end_the_stopped_run(
            None, stop, checkpoint=folder / "simulation" / "checkpoint.chk", sidecar={},
            planned_steps=100, trajectory_interval_steps=10, timestep_fs=2.0)
    return str(said.value)


@pytest.mark.parametrize("on_frame, step", [(True, 50), (True, 100), (False, 50)])
def test_a_stop_in_a_piece_names_the_study(study, monkeypatch, on_frame, step):
    said = _stopped(study / "segment-001", on_frame=on_frame, step=step, monkeypatch=monkeypatch)
    assert f"`fastmdx resume {study}`" in said and f"at step {step} of segment-001 (" in said
    first = _stopped(study, on_frame=on_frame, step=step, monkeypatch=monkeypatch)
    assert f"`fastmdx resume {study}`" in first and f"at step {step} (" in first


def test_a_run_of_a_study_of_several_names_its_study(study, monkeypatch):
    several = study.parent / "several"
    run = several / "runs" / "a"
    run.parent.mkdir(parents=True)
    study.rename(run)
    (several / "batch_manifest.json").write_text(json.dumps({"planned": [{"run_id": "a"}]}))
    for folder in (run, run / "segment-001"):
        assert f"`fastmdx resume {several}`" in _stopped(
            folder, on_frame=True, step=50, monkeypatch=monkeypatch)


def test_a_folder_of_one_s_own_named_so_is_a_study(study):
    alone = study.parent / "segment-007"
    study.rename(alone)
    assert runner.study_of_a_piece(alone) is None and resume.a_piece_of(alone) is None


def test_a_piece_is_not_resumed_and_its_study_is_named(study, capsys):
    from fastmdxplora.cli.main import main

    before = _held(study)
    assert main(["resume", str(study / "segment-001"), "--json"]) == 1
    answer = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert "is a piece of the study in" in answer["error"] and answer["study"] == str(study)
    assert [one["command"] for one in answer["remedies"]] == [f"fastmdx resume {study}"]
    assert _held(study) == before


@pytest.mark.parametrize("dry", [False, True])
def test_a_piece_is_not_extended(study, tmp_path, capsys, dry):
    from fastmdxplora.cli.main import main

    before = _held(study)
    config = tmp_path / "more.yml"
    config.write_text(yaml.safe_dump({"output": str(study), "simulation": {
        "resume_from": str(study / "segment-001"), "extra_ns": 0.1}}))
    assert main(["explore", "-c", str(config), *(["--dry-run"] if dry else [])]) != 0
    assert f"Name the study, {study}." in capsys.readouterr().err
    assert _held(study) == before
    # From Python, and as the GUI plans it.
    assert "is a piece of" in resume.extend_study(study / "segment-001", more_ns=0.1)["error"]
    assert "is a piece of" in resume.extension_planned(study / "segment-001", more_ns=0.1)[2]


def test_a_piece_opened_alone_offers_its_study_s_resume(study):
    from fastmdxplora.gui.telemetry import _resumed_by
    from fastmdxplora.remedies import remedies_of

    assert _resumed_by(study / "segment-001") == study == _resumed_by(study)
    assert {one.command for one in remedies_of(study / "segment-001")} == {
        f"fastmdx resume {study}"}


def test_a_piece_within_a_piece_is_the_outermost_study_s(study):
    """Carried on alone, a piece got pieces of its own."""
    inner = study / "segment-001" / "segment-001"
    inner.mkdir()
    assert runner.study_of_a_piece(inner) == study
    assert f"Name the study, {study}." in resume.a_piece_of(inner)


def test_a_piece_moved_elsewhere_and_linked_back_is_still_one(study, tmp_path):
    moved = tmp_path / "moved"
    (study / "segment-001").rename(moved)
    (study / "segment-001").symlink_to(moved, target_is_directory=True)
    assert resume.a_piece_of(study / "segment-001")
    assert resume.resume_study(study / "segment-001")["study"] == str(study)


@pytest.mark.parametrize("dry", [False, True])
def test_a_linked_piece_is_not_extended_from_a_config(study, tmp_path, dry):
    from fastmdxplora import FastMDXplora

    moved = tmp_path / "moved"
    (study / "segment-001").rename(moved)
    (study / "segment-001").symlink_to(moved, target_is_directory=True)
    before = _held(study), _held(moved)
    said = FastMDXplora(config_data={"output": str(study), "simulation": {
        "resume_from": str(study / "segment-001"), "extra_ns": 0.1}}).explore(dry_run=dry)
    assert "is a piece of" in str(said)
    assert (_held(study), _held(moved)) == before


def test_a_run_s_piece_is_resumed_by_the_whole_study(study):
    several = study.parent / "several"
    run = several / "runs" / "a"
    run.parent.mkdir(parents=True)
    study.rename(run)
    (several / "batch_manifest.json").write_text(json.dumps({"planned": [{"run_id": "a"}]}))
    said = resume.resume_study(run / "segment-001")
    assert said["study"] == str(several) and said["error"].endswith(f"Name the study, {several}.")
    # An extension is of the run: a study of several is not extended.
    assert resume.a_piece_of(run / "segment-001").endswith(f"Name the study, {run}.")


def test_a_piece_s_fix_is_checked_over_its_study(study):
    from fastmdxplora.gui.fixes_view import study_of

    assert study_of(study / "segment-001") == study == study_of(study)
