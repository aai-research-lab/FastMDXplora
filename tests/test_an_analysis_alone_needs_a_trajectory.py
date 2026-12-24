"""An analysis asked for on its own, with no trajectory to read, is refused.

`fastmdx analyze` on a study only set up, or whose simulation had been
cleared, wrote that it was deferred, said "analysis complete" and exited 0;
forced, it cleared the study's earlier analyses first.
"""

from __future__ import annotations

import json

import pytest

from fastmdxplora import FastMDXplora
from fastmdxplora.cli.main import main
from fastmdxplora.refusals import MissingResultError


@pytest.fixture
def study(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "x.pdb").write_text("END\n", encoding="utf-8")
    root = tmp_path / "study"
    (root / "analysis").mkdir(parents=True)
    (root / "analysis" / "earlier.dat").write_text("1\n", encoding="utf-8")
    return root


@pytest.mark.parametrize("plan", [["analysis"], ["analysis", "report"]])
def test_it_is_refused_with_nothing_cleared(study, plan):
    with pytest.raises(MissingResultError, match="no trajectory to analyse") as refused:
        FastMDXplora(system="x.pdb", output_dir=study).explore(include=plan, force=True)
    assert refused.value.code == "analysis.data.absent"
    assert "fastmdx simulate" in str(refused.value)
    assert (study / "analysis" / "earlier.dat").is_file()


@pytest.mark.parametrize("trajectory", ["empty", "joined"])
def test_an_empty_one_is_none_and_a_joined_one_is_one(study, monkeypatch, trajectory):
    from fastmdxplora.analysis import analyze

    (study / "simulation").mkdir()
    (study / "simulation" / "production.dcd").write_bytes(b"")
    if trajectory == "empty":
        assert "is empty" in analyze.nothing_to_analyse(study, {})
        return
    joined = study / "joined.dcd"
    joined.write_bytes(b"1")
    monkeypatch.setattr(analyze, "study_trajectory", lambda root: (joined, None))
    assert analyze.nothing_to_analyse(study, {}) is None


def test_the_command_exits_with_an_error(study, capsys):
    assert main(["analyze", "--system", "x.pdb", "--output", "study", "--force-overwrite"]) == 1
    said = capsys.readouterr()
    assert "no trajectory to analyse" in said.err + said.out
    assert "analysis complete" not in said.err + said.out


@pytest.mark.parametrize("named", [
    {"trajectory": "nosuch.dcd"}, {"trajectory": "study"},
    {"trajectory": "x.pdb", "topology": "nosuch.pdb"}], ids=["none", "a folder", "topology"])
def test_a_file_named_and_not_there_is_named_back(study, named):
    with pytest.raises(MissingResultError, match=f"names {list(named.values())[-1]}, which is"):
        FastMDXplora(system="x.pdb", output_dir=study).explore(
            include=["analysis"], force=True, options={"analysis": named})
    assert (study / "analysis" / "earlier.dat").is_file()


def test_a_trajectory_of_one_s_own_is_read(study, monkeypatch):
    ran = []
    monkeypatch.setattr(FastMDXplora, "_run_phase",
                        lambda self, name, options, **kw: ran.append(name) or _ok(name))
    FastMDXplora(system="x.pdb", output_dir=study).explore(
        include=["analysis"], force=True,
        options={"analysis": {"trajectory": "x.pdb", "topology": "x.pdb"}})
    assert ran == ["analysis"]


def test_a_run_of_a_study_of_several_does_not_stop_the_others(study, monkeypatch):
    """One run of three with no trajectory: the study's analysis run again
    analyses the other two, and says the third was not."""
    (study / "batch_manifest.json").write_text(
        '{"planned": [{"run_id": "a"}, {"run_id": "b"}]}', encoding="utf-8")
    for name in ("a", "b"):
        (study / "runs" / name / "analysis").mkdir(parents=True)
        (study / "runs" / name / "analysis" / "earlier.dat").write_text("1\n", encoding="utf-8")
    (study / "runs" / "b" / "simulation").mkdir()
    (study / "runs" / "b" / "simulation" / "production.dcd").write_bytes(b"1")
    ran = []
    monkeypatch.setattr(FastMDXplora, "_run_phase", lambda self, name, options, **kw: ran.append(
        (self.output_dir.name, name)) or _ok(name))
    results = FastMDXplora(output_dir=study, config_data={
        "systems": [{"id": "a", "system": "x.pdb"}, {"id": "b", "system": "x.pdb"}]}).explore(
            include=["analysis", "report"], force=True)
    assert [one.status for one in results] == ["error", "ok"]
    assert "no trajectory to analyse" in results[0].message
    assert ran == [("b", "analysis"), ("b", "report")]
    assert (study / "runs" / "a" / "analysis" / "earlier.dat").is_file()
    assert not (study / "runs" / "a" / "resolved_config.yml").exists()
    # Named on its own, it is refused too.
    with pytest.raises(MissingResultError, match="no trajectory to analyse"):
        FastMDXplora(system="x.pdb", output_dir=study / "runs" / "a").explore(
            include=["analysis"], force=True)


def test_one_window_with_none_does_not_leave_the_others_unanalysed(study, monkeypatch):
    """An umbrella study stops at a window that fails, and one without a
    trajectory left the finished windows after it to be simulated again."""
    ran = []
    monkeypatch.setattr(FastMDXplora, "_run_phase", lambda self, name, options, **kw: ran.append(
        self.output_dir.name) or _ok(name))
    config = {"systems": [{"id": "a", "system": "x.pdb"}], "simulation": {"umbrella": {
        "collective_variable": {"type": "distance", "group_1": "resid 0", "group_2": "resid 1"},
        "centers": [0.3, 0.4, 0.5], "force_constant": 1000}}}
    windows = [one.run_id for one in FastMDXplora(
        output_dir=study, config_data=config).explore(dry_run=True)]
    for name in windows[1:]:
        (study / "runs" / name / "simulation").mkdir(parents=True)
        (study / "runs" / name / "simulation" / "production.dcd").write_bytes(b"1")
    (study / "batch_manifest.json").write_text(
        json.dumps({"planned": [{"run_id": name} for name in windows]}), encoding="utf-8")
    results = FastMDXplora(output_dir=study, config_data=config).explore(
        include=["analysis"], force=True)
    assert [one.status for one in results] == ["error", "ok", "ok"]
    assert ran == windows[1:]


def test_a_deferral_in_a_plan_that_prepares_is_not_said_complete(study):
    from fastmdxplora.orchestrator import PhaseResult, _how_it_ended

    manifest = study / "analysis" / "analysis_manifest.json"
    manifest.write_text('{"status": "deferred"}', encoding="utf-8")
    alone = PhaseResult(name="analysis", status="ok", output_dir=study / "analysis",
                        artifacts=["analysis_manifest.json"])
    said = _how_it_ended(alone)
    assert said["status"] == "warning" and "measured nothing" in said["message"]
    # One it read, and every analysis asked for failed on.
    manifest.write_text('{"analyses": {}}', encoding="utf-8")
    assert _how_it_ended(alone) == {"status": "ok"}
    assert _how_it_ended(PhaseResult(name="analysis", status="ok", artifacts=[
        "analysis_manifest.json", "rg/rg.dat"])) == {"status": "ok"}


def test_a_study_with_no_production_is_still_skipped_with_its_reason(study):
    (study / "simulation").mkdir()
    (study / "simulation" / "simulation_parameters.json").write_text(json.dumps(
        {"resolved": {"production_steps": 0}}), encoding="utf-8")
    (result,) = FastMDXplora(system="x.pdb", output_dir=study).explore(
        include=["analysis"], force=True)
    assert [phase.status for phase in result.phases] == ["skipped"]


def test_a_plan_that_simulates_is_not_refused_for_what_is_to_come(study, monkeypatch):
    ran = []
    monkeypatch.setattr(FastMDXplora, "_run_phase",
                        lambda self, name, options, **kw: ran.append(name) or _ok(name))
    FastMDXplora(system="x.pdb", output_dir=study).explore(
        include=["simulation", "analysis"], force=True)
    assert ran == ["simulation", "analysis"]


def _ok(name):
    from fastmdxplora.orchestrator import PhaseResult

    return PhaseResult(name=name, status="ok")
