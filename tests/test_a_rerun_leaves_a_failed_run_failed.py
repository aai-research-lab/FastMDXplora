"""What a study says of itself after some of its phases are run again.

`fastmdx report --rerun` recorded "ok" for each run whose report it wrote,
those whose simulation had failed, been killed or never begun included, and
ended "Batch complete: 4 ok". And a study carried on or extended whose
analysis failed exited 0.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from fastmdxplora.batch import explorer as batch
from fastmdxplora.batch.explorer import BatchExplorer
from fastmdxplora.orchestrator import PhaseResult, RunResult


def _phase(name: str, status: str = "ok", **more) -> dict:
    return {"name": name, "status": status, **more}


ENDED = [_phase("setup"), _phase("simulation"), _phase("analysis")]
BLEW_UP = [_phase("setup"), _phase("simulation", "error", message="It became unstable.",
                                   refusal={"code": "simulation.run.unstable"})]


@pytest.fixture
def again(tmp_path, monkeypatch):
    """A study of three runs, its report written again: each run's phases as
    given, and what its study's record said of it."""
    def run(phases: list, said: list, *, now=("report",), planned=None, fails=()):
        study = tmp_path / "study"
        structure = tmp_path / "p.pdb"
        structure.write_text("END\n")
        config = {"systems": [{"system": str(structure)}], "output": str(study),
                  "sweep": {"simulation.random_seed": list(range(1, len(phases) + 1))}}
        ids = [f"s1__random-seed-{i + 1}" for i in range(len(phases))]
        for run_id, had in zip(ids, phases):
            folder = study / "runs" / run_id
            folder.mkdir(parents=True, exist_ok=True)
            if any(p["name"] == "simulation" for p in had) or had == [_phase("setup")]:
                (folder / "simulation").mkdir()
            (folder / "manifest.json").write_text(json.dumps({"phases": had}))
        (study / "resolved_config.yml").write_text(yaml.safe_dump(
            {**config, **({"include_phase": planned} if planned else {})}))
        (study / "batch_manifest.json").write_text(json.dumps({"runs": [
            {"run_id": run_id, **one} for run_id, one in zip(ids, said) if one]}))

        def made(spec, out, *_args, **_kwargs):
            if spec["run_id"] in fails:
                return RunResult(run_id=spec["run_id"], system=spec["system"], status="error",
                                 output_dir=Path(out), sweep_values=spec["sweep_values"],
                                 error_type="MissingResultError",
                                 message="MissingResultError: it has no trajectory to analyse")
            where = Path(out) / "manifest.json"
            record = json.loads(where.read_text())
            record["phases"] = [p for p in record["phases"] if p["name"] not in now] + [
                _phase(name) for name in now]
            where.write_text(json.dumps(record))
            return RunResult(run_id=spec["run_id"], system=spec["system"], status="ok",
                             output_dir=Path(out), sweep_values=spec["sweep_values"],
                             phases=[PhaseResult(name=name, status="ok") for name in now])

        monkeypatch.setattr(batch, "_execute_run", made)
        monkeypatch.setattr(BatchExplorer, "_maybe_build_comparison", lambda self: None)
        results = BatchExplorer(config_data={**config, "include_phase": list(now)},
                                output_dir=study, force=True).run()
        return results, json.loads((study / "batch_manifest.json").read_text())["runs"], study

    return run


def test_a_run_that_failed_is_not_made_well_by_its_report(again, capsys):
    results, runs, _ = again([ENDED, BLEW_UP, ENDED], [
        {"status": "ok"}, {"status": "error", "message": "It became unstable.",
                           "error_type": "PhaseError"}, {"status": "ok"}])
    assert [run["status"] for run in runs] == ["ok", "error", "ok"]
    assert runs[1]["message"] == "It became unstable." and runs[1]["error_type"] == "PhaseError"
    # With the phase that failed, by which its fix is found.
    assert any((p.get("refusal") or {}).get("code") == "simulation.run.unstable"
               for p in runs[1]["phases"])
    said = capsys.readouterr().out
    assert "Batch complete" not in said
    assert "Run again: report. The study as it stands: 2 ok, 1 error(s), 0 skipped, 3 total" in said
    # The report was asked for and written: the command did what it was asked.
    assert [result.status for result in results] == ["ok"] * 3


def test_a_record_an_earlier_version_made_ok_is_put_right(again):
    _, runs, _ = again([ENDED, BLEW_UP], [{"status": "ok"}, {"status": "ok"}])
    assert [run["status"] for run in runs] == ["ok", "error"]
    assert runs[1]["message"] == "It became unstable."


def test_runs_killed_and_not_begun_are_said_so_and_resumed(again):
    from fastmdxplora.gui.exploration import runs_of_a_study
    from fastmdxplora.remedies import remedies_of

    _, runs, study = again([ENDED, [_phase("setup")], []], [None, None, None])
    assert [run["status"] for run in runs] == ["ok", "error", "skipped"]
    assert runs[1]["error_type"] == batch.WORKER_ENDED
    assert [run["state"] for run in runs_of_a_study(study)][2] == "not started"
    [remedy] = remedies_of(study)
    assert "resume" in str(remedy.as_record())


@pytest.mark.parametrize("begun", [False, True])
def test_a_run_killed_in_its_analysis_is_not_made_well_by_its_report(again, tmp_path, begun):
    """"3 ok", beside a comparison that said the run did not complete."""
    killed = [_phase("setup"), _phase("simulation")]
    if begun:
        (tmp_path / "study" / "runs" / "s1__random-seed-2" / "analysis" / "rg").mkdir(parents=True)
    _, runs, _ = again([ENDED, killed], [None, None])
    assert [run["status"] for run in runs] == ["ok", "error"]
    assert runs[1]["error_type"] == batch.WORKER_ENDED
    assert runs[1]["message"] == "Its process ended before its analysis did."


def test_a_run_whose_analysis_has_its_record_is_well(again, tmp_path):
    folder = tmp_path / "study" / "runs" / "s1__random-seed-2"
    (folder / "analysis").mkdir(parents=True)
    (folder / "analysis" / "analysis_manifest.json").write_text("{}")
    _, runs, _ = again([ENDED, [_phase("setup"), _phase("simulation")]], [None, None])
    assert [run["status"] for run in runs] == ["ok", "ok"]


def test_an_analysis_alone_that_ended_after_all_is_well(again, tmp_path):
    """Resumed after its worker was killed: it stayed "error" for good."""
    folder = tmp_path / "study" / "runs" / "s1__random-seed-1"
    (folder / "analysis").mkdir(parents=True)
    (folder / "analysis" / "analysis_manifest.json").write_text("{}")
    _, runs, _ = again([[_phase("analysis")], [_phase("analysis")]], [
        {"status": "error", "error_type": batch.WORKER_ENDED, "message": "Ended."}, None],
        planned=["analysis", "report"])
    assert [run["status"] for run in runs] == ["ok", "ok"]


def test_a_run_with_nothing_to_analyse_is_said_as_it_ended(again, capsys):
    """Its fix was lost: "MissingResultError ... has no trajectory", for which
    nothing is suggested, and a report after it kept that."""
    from fastmdxplora.remedies import remedies_of

    _, runs, study = again(
        [ENDED, BLEW_UP, [_phase("setup")], []], [None] * 4, now=("analysis",),
        fails=("s1__random-seed-2", "s1__random-seed-3", "s1__random-seed-4"))
    assert [run["status"] for run in runs] == ["ok", "error", "error", "skipped"]
    assert runs[1]["message"] == "It became unstable." and runs[2]["error_type"] == batch.WORKER_ENDED
    assert "1 ok, 2 error(s), 1 skipped, 4 total" in capsys.readouterr().out
    assert any("resume" in str(one.as_record()) for one in remedies_of(study))


@pytest.mark.parametrize("before", [
    {"status": "error", "error_type": "MissingResultError", "message": "no trajectory"},
    {"status": "skipped", "message": "Not started: the study was asked to stop."}])
def test_what_an_earlier_rerun_wrote_is_not_believed(again, before):
    _, runs, _ = again([BLEW_UP, [_phase("setup")]], [before, before])
    assert [run["message"] for run in runs] == [
        "It became unstable.", "Its process ended before its simulation did."]
    assert [run["error_type"] for run in runs] == ["PhaseError", batch.WORKER_ENDED]


def test_a_run_stopped_in_its_rule_s_rounds_stays_so(again):
    said = {"status": "error", "error_type": batch.STOPPED_IN_THE_ROUNDS, "message": "Stopped."}
    _, runs, _ = again([ENDED, ENDED], [{"status": "ok"}, said])
    assert (runs[1]["status"], runs[1]["error_type"]) == ("error", batch.STOPPED_IN_THE_ROUNDS)


def test_an_error_of_its_own_is_said_over_how_its_round_left_it(again):
    said = {"status": "error", "error_type": batch.STOPPED_IN_THE_ROUNDS, "message": "Stopped."}
    _, runs, _ = again([ENDED, ENDED], [{"status": "ok"}, said], now=("analysis",),
                       fails=("s1__random-seed-2",))
    assert runs[1]["error_type"] == "MissingResultError"


def test_setup_run_again_is_said_as_before(again, capsys):
    _, runs, _ = again([[], []], [{"status": "ok"}, {"status": "ok"}], now=("setup",))
    assert [run["status"] for run in runs] == ["ok", "ok"]
    assert "Batch complete: 2 ok" in capsys.readouterr().out


def test_a_whole_study_is_complete_as_before(again, capsys):
    _, runs, _ = again([ENDED, ENDED], [{"status": "ok"}, {"status": "ok"}])
    assert [run["status"] for run in runs] == ["ok", "ok"]
    assert "Batch complete: 2 ok" in capsys.readouterr().out


def test_analyses_that_failed_and_are_made_again_are_well(again):
    failed = [_phase("setup"), _phase("simulation"), _phase("analysis", "error", message="No.")]
    _, runs, _ = again([ENDED, failed], [{"status": "ok"}, {"status": "error", "message": "No."}],
                       now=("analysis", "report"))
    assert [run["status"] for run in runs] == ["ok", "ok"]


def test_a_study_that_simulates_nothing_owes_no_simulation(again):
    _, runs, _ = again([[_phase("analysis")], [_phase("analysis")]], [None, {"status": "ok"}],
                       planned=["analysis", "report"])
    assert [run["status"] for run in runs] == ["ok", "ok"]


def _analysed(folder: Path, **results: str) -> Path:
    (folder / "analysis").mkdir(parents=True)
    (folder / "analysis" / "analysis_manifest.json").write_text(json.dumps({"default_plan": [
        "rg", "rmsd", "sasa"], "results": {
        name: {"status": "error", "message": why} if why else {"status": "ok"}
        for name, why in results.items()}}))
    return folder


@pytest.mark.parametrize("why, code", [
    ("", 0), ("rmsd: the reference is not there", 1),
    # Too short a run for it is no failure, as of a study run whole.
    ("needs at least 10 frames, and there are 4", 0)])
def test_a_study_carried_on_exits_as_its_analyses_went(tmp_path, monkeypatch, capsys, why, code):
    from fastmdxplora.cli.main import main

    study = _analysed(tmp_path / "study", rg="", rmsd=why)
    (study / "resolved_config.yml").write_text("analysis: {include: [rg, rmsd]}\n")
    answer = {"ok": True, "did": "continued", "study": str(study), "production_done_ns": 1.0}
    monkeypatch.setattr("fastmdxplora.simulation.resume.resume_study", lambda *_a, **_k: answer)
    assert main(["resume", str(study)]) == code
    assert ("1 of its analyses failed: rmsd" in capsys.readouterr().err) is bool(code)
    assert main(["resume", str(study), "--json"]) == code
    said = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert ("analyses_failed" in said) is bool(code)
    # Nothing was run: nothing failed now.
    answer["did"] = "nothing"
    assert main(["resume", str(study)]) == 0


@pytest.mark.parametrize("why, code", [("", 0), ("rmsd: the reference is not there", 1)])
def test_an_extension_exits_as_its_analyses_went(tmp_path, monkeypatch, why, code):
    from fastmdxplora.cli.main import main

    study = _analysed(tmp_path / "study", rmsd=why)
    (study / "resolved_config.yml").write_text(
        "systems: [{system: p.pdb}]\nanalysis: {include: [rmsd]}\n")
    config = tmp_path / "more.yml"
    config.write_text(yaml.safe_dump({"output": str(study), "simulation": {
        "resume_from": str(study), "extra_ns": 1}}))
    monkeypatch.setattr("fastmdxplora.simulation.extending.extend_as_configured",
                        lambda *_a, **_k: {"ok": True, "segment": str(study / "segment-001"),
                                           "joined": {}, "analysed": True, "trajectory": "t"})
    assert main(["explore", "--config", str(config)]) == code


@pytest.mark.parametrize("analysis, code", [
    # The plan of a run that names none, as its record lists it.
    ({"include": ["rg", "rmsd"]}, 0), ({"include": ["rmsd"], "exclude": ["rg"]}, 0),
    # Named: part of it, one beside it, or by its options.
    ({"include": ["rmsd"]}, 1),
    ({"include": ["rg", "rmsd"], "options": {"rmsd": {"ref": 500}}}, 1)])
def test_a_plan_nobody_named_is_no_failure_as_of_a_study_run_whole(
        tmp_path, monkeypatch, capsys, analysis, code):
    from fastmdxplora.cli.main import main

    study = _analysed(tmp_path / "study", rmsd="rmsd: 2 atoms are too few to align")
    record = study / "analysis" / "analysis_manifest.json"
    record.write_text(json.dumps({**json.loads(record.read_text()), "default_plan": ["pmf", "rg", "rmsd"]}))
    (study / "resolved_config.yml").write_text(yaml.safe_dump({"analysis": analysis}))
    monkeypatch.setattr("fastmdxplora.simulation.resume.resume_study", lambda *_a, **_k: {
        "ok": True, "did": "continued", "study": str(study)})
    assert main(["resume", str(study)]) == code
    assert "1 of its analyses failed: rmsd" in capsys.readouterr().err


def test_the_analyses_record_the_plan_of_a_run_that_names_none(tmp_path):
    md = pytest.importorskip("mdtraj")
    import numpy as np

    from fastmdxplora.analysis.orchestrator import AnalysisOrchestrator

    top = md.Topology()
    chain = top.add_chain()
    for _ in range(4):
        residue = top.add_residue("ALA", chain)
        for name, kind in (("N", "N"), ("CA", "C"), ("C", "C"), ("O", "O")):
            top.add_atom(name, getattr(md.element, {"N": "nitrogen", "C": "carbon",
                                                    "O": "oxygen"}[kind]), residue)
    traj = md.Trajectory(np.random.default_rng(1).random((6, top.n_atoms, 3)), top)
    traj.save_dcd(str(tmp_path / "t.dcd"))
    traj[0].save_pdb(str(tmp_path / "t.pdb"))
    AnalysisOrchestrator(trajectory=str(tmp_path / "t.dcd"), topology=str(tmp_path / "t.pdb"),
                         output_dir=tmp_path / "analysis").run(include=["rg"])
    record = json.loads((tmp_path / "analysis" / "analysis_manifest.json").read_text())
    assert record["plan"] == ["rg"] and {"rg", "rmsd"} <= set(record["default_plan"])


@pytest.mark.parametrize("extended, code", [(None, 0), (False, 0), (True, 1)])
def test_a_finished_study_of_several_resumed_again_exits_0(tmp_path, monkeypatch, extended, code):
    """But for one whose stopping rule extended its finished runs."""
    from fastmdxplora.cli.main import main
    from fastmdxplora.simulation.resume import NOTHING_TO_CARRY_ON

    study = _analysed(tmp_path / "study", rmsd="rmsd: no")
    (study / "resolved_config.yml").write_text("analysis: {include: [rmsd]}\n")
    structure = tmp_path / "p.pdb"
    structure.write_text("END\n")
    (study / "resolved_config.yml").write_text(yaml.safe_dump({
        "systems": [{"system": str(structure)}], "analysis": {"include": ["rmsd"]},
        "sweep": {"simulation.random_seed": [1, 2]}}))
    (study / "batch_manifest.json").write_text(json.dumps({"runs": [], "planned": [
        {"run_id": f"s1__random-seed-{n}"} for n in (1, 2)]}))

    def ran(self):
        if extended is not None:
            self._rule_extended = extended
        return [RunResult(run_id=spec.run_id, system=spec.system, status="ok",
                          message=NOTHING_TO_CARRY_ON) for spec in self.run_specs]

    monkeypatch.setattr(BatchExplorer, "run", ran)
    assert main(["resume", str(study)]) == code
