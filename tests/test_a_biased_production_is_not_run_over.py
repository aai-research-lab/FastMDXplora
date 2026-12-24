"""A metadynamics or steered production is never run again over itself.

Neither may be run in pieces, and what had run of one was read as nothing:
`fastmdx resume` of a study whose production was finished, stopped in its
analyses or report, ran it again over its trajectory and hills, and said
that production had not begun. A study its budget refused read finished.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from fastmdxplora import FastMDXplora
from fastmdxplora.orchestrator import RunResult
from fastmdxplora.simulation.resume import (extension_of, production_done_ns, resume_study,
                                            segmentability, why_not_carried_on)

BIASES = {"metadynamics": {"collective_variable": "radius_of_gyration", "selection": "protein",
                           "sigma": 0.01},
          "steered": {"collective_variable": "radius_of_gyration", "selection": "protein",
                      "to": 0.35}}


def _frames(where: Path, count: int) -> None:
    md, np = pytest.importorskip("mdtraj"), pytest.importorskip("numpy")
    top = md.Topology()
    top.add_atom("CA", md.element.carbon, top.add_residue("ALA", top.add_chain()))
    md.Trajectory(np.zeros((count, 1, 3), dtype="float32"), top).save_dcd(str(where))


def _study(root: Path, bias: str, step: int, *, checkpoint: bool = True) -> Path:
    simulation = root / "simulation"
    simulation.mkdir(parents=True)
    (root / "x.pdb").write_text("END\n", encoding="utf-8")
    (root / "resolved_config.yml").write_text(yaml.safe_dump({
        "systems": [{"system": str(root / "x.pdb")}], "output": str(root),
        "simulation": {bias: BIASES[bias], "production_steps": 4000, "timestep_fs": 2.0,
                       "nvt_steps": 0, "npt_steps": 50, "trajectory_interval_steps": 50}}),
        encoding="utf-8")
    _frames(simulation / "production.dcd", max(step, 50) // 50)
    if checkpoint:
        (simulation / "checkpoint.chk").write_bytes(b"state")
        (simulation / "checkpoint.chk.json").write_text(json.dumps({
            "stage": "production", "step": step, "ensemble": "npt",
            "trajectory_interval_steps": 50, "finished": step >= 4000}), encoding="utf-8")
    return root


@pytest.fixture
def explored(monkeypatch):
    """What a resume runs, stood in for."""
    ran: list[dict] = []

    def explore(self, **kw):
        ran.append(dict(self._config_data))
        return [RunResult(run_id="a", system="x.pdb", status="ok", output_dir=self.output_dir)]

    monkeypatch.setattr(FastMDXplora, "explore", explore)
    return ran


@pytest.mark.parametrize("bias", BIASES)
def test_what_ran_is_read_and_nothing_may_follow(tmp_path, bias):
    root = _study(tmp_path / "s", bias, 1000)
    plan = extension_of(root)
    assert not plan.possible and "cannot be split" in plan.refusal
    assert plan.production_done_ns == pytest.approx(0.002)
    assert production_done_ns(root) == pytest.approx(0.002)
    assert not extension_of(root, more_ns=1.0).possible


@pytest.mark.parametrize("bias", BIASES)
def test_a_finished_one_is_analysed_and_not_run_again(tmp_path, explored, bias):
    root = _study(tmp_path / "s", bias, 4000)
    answer = resume_study(root)
    assert answer["ok"] and answer["did"] == "analysed"
    assert [one["include_phase"] for one in explored] == [["analysis", "report"]]
    assert why_not_carried_on(root) is None


@pytest.mark.parametrize("bias", BIASES)
def test_one_cut_short_is_refused_with_what_runs_it_again(tmp_path, explored, bias):
    root = _study(tmp_path / "my study", bias, 1000)
    answer = resume_study(root)
    assert not answer["ok"] and explored == []
    assert "2 ps of its 8 ps of production is written" in answer["error"]
    assert f"--output '{root}' --rerun`" in answer["error"]
    assert why_not_carried_on(root) in answer["error"]


def test_one_with_no_checkpoint_is_not_run_over_either(tmp_path, explored):
    root = _study(tmp_path / "s", "metadynamics", 0, checkpoint=False)
    answer = resume_study(root)
    assert not answer["ok"] and explored == []
    assert f"fastmdx analyze --output {root} --rerun" in answer["error"]
    (root / "simulation" / "production.dcd").unlink()
    assert resume_study(root)["did"] == "restarted"
    assert "include_phase" not in explored[0]


@pytest.mark.parametrize("bias", [*BIASES, None])
def test_one_finished_at_three_femtoseconds_is_finished(tmp_path, explored, bias):
    """1,333 steps of 3 fs come 1 fs short of the 4 ps asked for."""
    root = _study(tmp_path / "s", bias or "steered", 1333)
    record = yaml.safe_load((root / "resolved_config.yml").read_text())
    record["simulation"].update(timestep_fs=3.0, duration_ns=0.004, production_steps=None,
                                trajectory_interval_steps=31)
    if bias is None:
        del record["simulation"]["steered"]
    (root / "resolved_config.yml").write_text(yaml.safe_dump(record))
    side = json.loads((root / "simulation" / "checkpoint.chk.json").read_text())
    (root / "simulation" / "checkpoint.chk.json").write_text(json.dumps(
        {**side, "trajectory_interval_steps": 31, "finished": True}))
    _frames(root / "simulation" / "production.dcd", 43)
    assert resume_study(root)["did"] == "analysed"
    assert explored[0]["include_phase"] == ["analysis", "report"]


def test_a_hill_cut_as_it_was_written_is_left_out(tmp_path):
    from fastmdxplora.simulation.metad_surface import read_hills

    whole = ("#! FIELDS time cv sigma_cv height biasf\n" + "".join(
        f" {i} 0.{i} 0.05 1.2 10\n" for i in range(1, 6)))
    (tmp_path / "HILLS").write_text(whole + " 6 0.6 0.05")
    hills = read_hills(tmp_path / "HILLS")
    (tmp_path / "HILLS").write_text(whole)
    same = read_hills(tmp_path / "HILLS")
    assert len(hills) == len(same) == 5 and hills.bias_factor == same.bias_factor


@pytest.mark.parametrize("written", [6, 0])
def test_hills_a_killed_run_never_wrote_are_said(tmp_path, explored, written):
    root = _study(tmp_path / "s", "metadynamics", 4000)
    simulation = root / "simulation"
    (simulation / "plumed.dat").write_text("metad: METAD ARG=cv PACE=500 FILE=HILLS\n")
    (simulation / "HILLS").write_text("#! FIELDS time cv sigma_cv height biasf\n" + "".join(
        f" {i} 0.{i} 0.05 1.2 10\n" for i in range(1, written + 1)))
    assert resume_study(root)["ok"]
    record = json.loads((simulation / "metadynamics_surface.json").read_text())
    assert record["hills_lost"] == 7 - written
    assert ("before PLUMED had written any" in str(record["refused"])) is (written == 0)


def test_an_output_folder_with_a_space_is_one_name_for_plumed(tmp_path):
    from fastmdxplora.simulation.plumed import adjust_plumed_output_paths

    folder = tmp_path / "my work"
    said = adjust_plumed_output_paths("PRINT ARG=cv FILE=COLVAR STRIDE=5", folder)
    assert said == f"PRINT ARG=cv FILE={{{folder.as_posix()}/COLVAR}} STRIDE=5"
    assert adjust_plumed_output_paths(said, tmp_path) == (
        f"PRINT ARG=cv FILE={tmp_path.as_posix()}/COLVAR STRIDE=5")


def test_a_run_of_several_is_said_apart_from_those_a_resume_runs(tmp_path):
    from fastmdxplora.remedies import remedies_of

    study = tmp_path / "study"
    run = _study(study / "runs" / "a", "metadynamics", 1000)
    stopped = {"code": "simulation.run.stopped", "message": "stopped", "retryable": True}
    (run / "manifest.json").write_text(json.dumps({"phases": [
        {"name": "simulation", "status": "error", "refusal": stopped}]}))
    shutil.copy(run / "resolved_config.yml", study / "resolved_config.yml")
    (study / "batch_manifest.json").write_text(json.dumps({"runs": [
        {"run_id": "a", "status": "error", "output_dir": str(run), "refusal": stopped,
         "phases": [{"name": "simulation", "status": "error", "refusal": stopped}]},
        {"run_id": "b", "status": "skipped", "message": "Not started: stopped"}]}))
    said = {remedy.where: remedy.fix for remedy in remedies_of(study)}
    assert f"move {run} out of the study's folder" in said["a"]
    assert not any("carried on from" in fix for fix in said.values())


@pytest.mark.parametrize("in_pieces", [True, False])
def test_the_stop_line_says_whether_it_can_be_carried_on(in_pieces):
    from fastmdxplora.simulation.runner import _stops_at, _StopRequests

    said = _stops_at(_StopRequests(in_pieces=in_pieces))
    assert ("where it can be carried on" in said) is in_pieces
    assert ("cannot be carried on" in said) is not in_pieces


def test_an_umbrella_window_may_still_be_run_in_pieces():
    assert segmentability({"simulation": {"umbrella": {"centre": 1.0}}}).allowed


@pytest.mark.parametrize("several", [False, True])
def test_a_study_its_budget_refused_is_not_said_finished(tmp_path, several):
    from fastmdxplora.agent import run_in_stages
    from fastmdxplora.cost import calibrate

    calibrate(particles=30_000, steps=5_000, seconds=42.0, platform_name="CUDA",
              precision="mixed")
    out = tmp_path / "out"
    name = "batch_manifest.json" if several else "manifest.json"

    def explore(*, config, output_dir, **_given):
        phases = config["include_phase"]
        folder = out / ("runs/a" if several else "")
        (folder / "setup").mkdir(parents=True, exist_ok=True)
        (folder / "setup" / "setup_parameters.json").write_text('{"n_atoms_solvated": 30000}')
        for where in {out, folder}:
            (where / "resolved_config.yml").write_text(yaml.safe_dump({
                "systems": config["systems"], "include_phase": phases}))
        (out / name).write_text(json.dumps({"phases": [], "runs": []}))

    config = {"systems": [{"id": "a", "system": "x.pdb"}],
              "simulation": {"production_steps": 3_000_000}}
    if several:
        config["systems"].append({"id": "b", "system": "x.pdb"})
        (out / "runs" / "b" / "setup").mkdir(parents=True)
        (out / "runs" / "b" / "setup" / "setup_parameters.json").write_text(
            '{"n_atoms_solvated": 30000}')
    staged = run_in_stages(config, out, budget_hours=0.01, explore=explore,
                           platform_name="CUDA", precision="mixed")
    assert staged.refusal.code == "environment.budget.exhausted"
    answer = resume_study(out)
    assert not answer["ok"] and "its budget is 0.01" in answer["error"]
    # Run after all, its records say so.
    explore(config={**config, "include_phase": ["setup", "simulation"]}, output_dir=out)
    from fastmdxplora.agent.staged import simulation_not_started

    assert simulation_not_started(out) is None
