"""A study stopped part-way is carried on to its end, by one command.

A rented GPU can be taken back mid-run, a machine can restart, a job can reach
its time limit. `fastmdx resume STUDY` reads how far the study got and does
what is left, once: nothing if it finished; the analyses and report if
production did; the rest of production from the last sealed checkpoint if it
had begun; the whole study again if it had not. A study that stopped with a
refusal is not run again, since that was its answer. A service runs the same
command every time a job restarts, so running it twice must do the work once.

The decision is checked on studies laid out as each case leaves them; the
continuation is checked on a real run, stopped for real in production.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import pytest
import yaml

from fastmdxplora.simulation import resume as resume_module
from fastmdxplora.simulation.resume import Continuation, resume_study

try:
    import mdtraj  # noqa: F401
    import openmm  # noqa: F401
    import pdbfixer  # noqa: F401
    HAS_BACKENDS = True
except ImportError:  # pragma: no cover - the backends are optional
    HAS_BACKENDS = False


def _study(folder: Path, *, duration_ns: float = 1.0) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "resolved_config.yml").write_text(yaml.safe_dump({
        "systems": [{"id": "tri", "system": "tri.pdb"}],
        "simulation": {"duration_ns": duration_ns},
    }), encoding="utf-8")
    return folder


def _manifest(folder: Path, phases: list[dict]) -> None:
    (folder / "manifest.json").write_text(json.dumps({"phases": phases}), encoding="utf-8")


EVERY_PHASE = [{"name": p, "status": "ok"} for p in ("setup", "simulation", "analysis", "report")]


@pytest.fixture()
def ran(monkeypatch):
    """What a resume asked to run, instead of running it."""
    class Calls(list):
        """What was run, and what the next run from the start ends with."""

    calls: Calls = Calls()

    class Recorder:
        def __init__(self, *, config_data, output_dir):
            self.config, self.output = config_data, output_dir

        def explore(self, force=False):
            calls.append(("explore", {"config": self.config, "output": self.output,
                                      "force": force}))
            from types import SimpleNamespace

            return [SimpleNamespace(status=explored["status"], message=explored["message"])]

    explored = {"status": "ok", "message": ""}
    calls.explored = explored  # type: ignore[attr-defined]

    import fastmdxplora

    monkeypatch.setattr(fastmdxplora, "FastMDXplora", Recorder)
    monkeypatch.setattr(resume_module, "extend_study",
                        lambda study, **_: calls.append(("extend", {"study": study}))
                        or {"ok": True, "segment": "segment-001"})
    return calls


def _progress(monkeypatch, *, done: float, planned: float, refusal: str | None) -> None:
    monkeypatch.setattr(resume_module, "extension_of", lambda study: Continuation(
        parent=str(study), checkpoint="", production_done_ns=done,
        production_planned_ns=planned, config={}, refusal=refusal))


class TestWhatIsLeftDecidesWhatRuns:

    def test_a_finished_study_is_left_alone(self, tmp_path, ran) -> None:
        study = _study(tmp_path / "s")
        _manifest(study, [*EVERY_PHASE[:3], {"name": "report", "status": "skipped"}])
        answer = resume_study(study)
        assert (answer["ok"], answer["did"]) == (True, "nothing")
        assert ran == []

    def test_a_manifest_missing_a_planned_phase_is_not_an_ending(self, tmp_path, ran, monkeypatch) -> None:
        study = _study(tmp_path / "s")
        _manifest(study, EVERY_PHASE[:2])
        _progress(monkeypatch, done=1.0, planned=1.0, refusal="production already reached")
        assert resume_study(study)["did"] == "analysed"

    def test_a_plan_without_a_report_finishes_without_one(self, tmp_path, ran) -> None:
        study = _study(tmp_path / "s")
        config = yaml.safe_load((study / "resolved_config.yml").read_text())
        config["exclude_phase"] = ["report"]
        (study / "resolved_config.yml").write_text(yaml.safe_dump(config))
        _manifest(study, EVERY_PHASE[:3])
        assert resume_study(study)["did"] == "nothing"

    def test_production_begun_is_carried_on_from_its_checkpoint(self, tmp_path, ran, monkeypatch) -> None:
        study = _study(tmp_path / "s")
        _progress(monkeypatch, done=0.4, planned=1.0, refusal=None)
        answer = resume_study(study)
        assert (answer["ok"], answer["did"]) == (True, "continued")
        assert ran == [("extend", {"study": study.resolve()})]
        assert (answer["production_done_before_ns"], answer["production_planned_ns"]) == (0.4, 1.0)

    def test_production_complete_runs_the_analyses_and_report_only(self, tmp_path, ran, monkeypatch) -> None:
        study = _study(tmp_path / "s")
        (study / "simulation").mkdir()
        (study / "simulation" / "trajectory_topology.pdb").write_text("END\n")
        _progress(monkeypatch, done=1.0, planned=1.0, refusal="production already reached")
        answer = resume_study(study)
        assert (answer["ok"], answer["did"]) == (True, "analysed")
        (kind, call), = ran
        assert kind == "explore" and call["force"] is True
        assert call["config"]["include_phase"] == ["analysis", "report"]
        assert call["config"]["analysis"]["trajectory"] == str(
            study.resolve() / "simulation" / "production.dcd")
        assert call["config"]["analysis"]["topology"].endswith("trajectory_topology.pdb")

    def test_a_moved_study_is_analysed_from_where_it_is(self, tmp_path, ran, monkeypatch) -> None:
        # The record names the study's frames by the path it had when it
        # ran; carried on after a move, it analysed what sat at the old one.
        study = _study(tmp_path / "moved")
        config = yaml.safe_load((study / "resolved_config.yml").read_text())
        was = tmp_path / "was_here"
        config.update(output=str(was), analysis={
            "trajectory": str(was / "simulation" / "production.dcd"),
            "topology": str(was / "simulation" / "trajectory_topology.pdb")})
        (study / "resolved_config.yml").write_text(yaml.safe_dump(config))
        _progress(monkeypatch, done=1.0, planned=1.0, refusal="production already reached")
        assert resume_study(study)["did"] == "analysed"
        (_, call), = ran
        assert call["config"]["analysis"]["trajectory"] == str(
            study.resolve() / "simulation" / "production.dcd")
        assert "topology" not in call["config"]["analysis"]

    def test_production_not_begun_runs_the_study_from_its_start(self, tmp_path, ran, monkeypatch) -> None:
        study = _study(tmp_path / "s")
        _progress(monkeypatch, done=0.0, planned=1.0,
                  refusal="the study has no checkpoint; checkpoints are written during production")
        answer = resume_study(study)
        assert (answer["ok"], answer["did"]) == (True, "restarted")
        (kind, call), = ran
        assert kind == "explore" and call["force"] is True
        assert call["output"] == str(study.resolve())
        assert "include_phase" not in call["config"]

    def test_a_run_from_the_start_that_fails_again_says_so(self, tmp_path, ran, monkeypatch) -> None:
        """It was reported as run whatever became of it."""
        study = _study(tmp_path / "s")
        _progress(monkeypatch, done=0.0, planned=1.0, refusal="no checkpoint")
        ran.explored.update(status="error", message="setup: a residue no template matches")
        answer = resume_study(study)
        assert (answer["ok"], answer["did"]) == (False, "restarted")
        assert answer["error"] == "setup: a residue no template matches"

    def test_production_that_cannot_be_continued_is_not_thrown_away(self, tmp_path, ran, monkeypatch) -> None:
        """Written production is not discarded by starting again; the
        reason it cannot be continued is said instead."""
        study = _study(tmp_path / "s")
        _progress(monkeypatch, done=0.3, planned=1.0, refusal="the checkpoint is off the frame grid")
        answer = resume_study(study)
        assert answer["ok"] is False and ran == []
        assert "0.300 ns of production is written" in answer["error"]
        assert "off the frame grid" in answer["error"]


@pytest.mark.parametrize("settings, named", [
    ({"friction_per_ps": 0}, "a friction of 0"),
    ({"integrator": "verlet"}, "the verlet integrator")])
class TestAnOlderRunWithNoThermostat:
    """Such a study is refused where it is started now. Read as nothing
    done, an older one gave its plan's length as what it ran, was run again
    from its start over its frames, and its analyses could not be run."""

    def _study(self, tmp_path, settings, *, step=None, planned=1000):
        from fastmdxplora.simulation.runner import write_checkpoint_sidecar

        study = _study(tmp_path / "s", duration_ns=planned * 2e-6)
        config = yaml.safe_load((study / "resolved_config.yml").read_text())
        config["simulation"].update(settings)
        (study / "resolved_config.yml").write_text(yaml.safe_dump(config))
        (study / "simulation").mkdir()
        (study / "setup").mkdir()
        (study / "setup" / "system.xml").write_text("")
        if step is not None:
            (study / "simulation" / "production.dcd").write_bytes(b"x")
            checkpoint = study / "simulation" / "checkpoint.chk"
            checkpoint.write_bytes(b"x")
            write_checkpoint_sidecar(checkpoint, stage="production", step=step,
                                     ensemble="npt", temperature_K=300.0,
                                     timestep_fs=2.0, study=str(study))
        return study

    def test_its_length_is_what_it_ran(self, tmp_path, settings, named) -> None:
        from fastmdxplora.simulation.resume import continuation_of, production_done_ns

        study = self._study(tmp_path, settings, step=400)
        assert production_done_ns(study) == pytest.approx(400 * 2e-6)
        plan = continuation_of(study)
        assert plan.production_planned_ns == pytest.approx(1000 * 2e-6)
        assert named in plan.refusal

    @pytest.mark.parametrize("step", [400, None])
    def test_stopped_it_is_refused_and_not_run_again(self, tmp_path, ran, settings,
                                                     named, step) -> None:
        """In production, and before its first checkpoint."""
        study = self._study(tmp_path, settings, step=step)
        answer = resume_study(study)
        assert answer["ok"] is False and answer["did"] == "nothing"
        assert named in answer["error"] and "no thermostat" in answer["error"]
        assert f"`setup_from: {study.resolve()}`" in answer["error"]
        assert ran == []
        assert not list(study.glob("segment-*"))

    def test_with_its_production_whole_its_analyses_are_run(self, tmp_path, ran,
                                                            settings, named) -> None:
        study = self._study(tmp_path, settings, step=1000)
        answer = resume_study(study)
        assert (answer["ok"], answer["did"]) == (True, "analysed"), answer
        (kind, call), = ran
        assert kind == "explore"
        assert call["config"]["include_phase"] == ["analysis", "report"]

    def test_the_prepared_system_named_is_one_there(self, tmp_path, settings, named) -> None:
        """A study made with `setup_from` has none of its own to name."""
        from fastmdxplora.simulation.resume import continuation_of

        study = self._study(tmp_path, {**settings, "setup_from": "/w/prepared"}, step=400)
        (study / "setup" / "system.xml").unlink()
        assert "`setup_from: /w/prepared`" in continuation_of(study).refusal


class TestFramesLostAfterTheRun:
    """A piece's trajectory cut short since: refused before anything runs or
    is moved, and `fastmdx resume` is not offered after refusing."""

    def _piece(self, folder, *, frames, step, finished=True):
        import numpy as np

        md = pytest.importorskip("mdtraj")
        from fastmdxplora.simulation.runner import write_checkpoint_sidecar

        simulation = folder / "simulation"
        simulation.mkdir(parents=True, exist_ok=True)
        top = md.Topology()
        top.add_atom("AR", md.element.argon, top.add_residue("AR", top.add_chain()))
        md.Trajectory(np.zeros((frames, 1, 3), np.float32), top).save_dcd(
            str(simulation / "production.dcd"))
        (simulation / "checkpoint.chk").write_bytes(b"x")
        write_checkpoint_sidecar(simulation / "checkpoint.chk", stage="production",
                                 step=step, ensemble="npt", temperature_K=300.0,
                                 timestep_fs=2.0, finished=finished,
                                 trajectory_interval_steps=100)

    def test_an_extension_is_refused_before_it_runs(self, tmp_path) -> None:
        from fastmdxplora.simulation.resume import extend_study

        study = _study(tmp_path / "s", duration_ns=0.002)
        self._piece(study, frames=7, step=1000)
        before = sorted(p.name for p in study.iterdir())
        answer = extend_study(study, more_ns=0.002)
        assert answer["ok"] is False and answer["stage"] == "planning"
        assert "holds 7 frames; its run recorded 10" in answer["error"]
        assert answer["refusal"]["code"] == "simulation.resume.frames_missing"
        assert not list(study.glob("segment-*")), before

    def test_a_record_from_before_the_interval_was_written(self, tmp_path) -> None:
        """Its interval read from the study's config, as the join reads it:
        the whole extension ran before the join refused it."""
        from fastmdxplora.simulation.resume import extend_study, why_not_carried_on

        study = _study(tmp_path / "s", duration_ns=0.004)
        config = yaml.safe_load((study / "resolved_config.yml").read_text())
        config["simulation"]["trajectory_interval_steps"] = 100
        (study / "resolved_config.yml").write_text(yaml.safe_dump(config))
        self._piece(study, frames=7, step=1000, finished=False)
        side = study / "simulation" / "checkpoint.chk.json"
        record = json.loads(side.read_text())
        del record["trajectory_interval_steps"]
        side.write_text(json.dumps(record))
        assert "its run recorded 10" in why_not_carried_on(study)
        answer = extend_study(study, more_ns=0.002)
        assert answer["refusal"]["code"] == "simulation.resume.frames_missing"
        assert not list(study.glob("segment-*"))

    def _in_pieces(self, tmp_path, *, planned_ns=0.004, last_step=1000,
                   last_finished=True):
        """A study and its extension, their join and its analyses owed."""
        study = _study(tmp_path / "s", duration_ns=planned_ns)
        self._piece(study, frames=10, step=1000)
        _study(study / "segment-001", duration_ns=0.002)
        self._piece(study / "segment-001", frames=last_step // 100, step=last_step,
                    finished=last_finished)
        for phase in ("analysis", "report"):
            (study / phase).mkdir()
            (study / phase / f"{phase}_manifest.json").write_text('{"status": "ok"}')
        (study / "joined").mkdir()
        (study / "joined" / "analysis_owed.json").write_text("{}")
        for folder in (study, study / "segment-001"):
            (folder / "simulation" / "live_status.json").write_text(json.dumps(
                {"status": "completed", "stage": "complete", "progress": 1.0}))
        return study

    @pytest.mark.parametrize("piece, left, refused", [
        (0, "short", True), (0, "empty", True), (0, "gone", True),
        (1, "short", False), (1, "empty", True), (1, "gone", True)])
    def test_an_owed_join(self, tmp_path, ran, monkeypatch, piece, left, refused) -> None:
        """Refused before anything is moved, and `fastmdx resume` not
        offered; a last piece cut short is joined as it is."""
        from fastmdxplora.remedies import remedies_of
        from fastmdxplora.simulation.resume import why_not_carried_on

        study = self._in_pieces(tmp_path)
        joined = []
        monkeypatch.setattr(resume_module, "_join_and_analyse",
                            lambda *a, **k: joined.append(a) or {"ok": True})
        folder = study / ("segment-001" if piece else "")
        file = folder / "simulation" / "production.dcd"
        if left == "gone":
            file.unlink()
        elif left == "empty":
            file.write_bytes(b"")
        else:
            self._piece(folder, frames=7, step=1000)
        why = why_not_carried_on(study)
        offered = remedies_of(study)
        answer = resume_study(study)
        if not refused:
            assert why is None and joined and answer["ok"]
            return
        assert answer["ok"] is False and not joined
        assert answer["refusal"]["code"] == "simulation.resume.frames_missing"
        assert answer["error"] == why and file.as_posix() in why
        assert (study / "analysis" / "analysis_manifest.json").is_file()
        assert (study / "report" / "report_manifest.json").is_file()
        assert not (study / "previous").exists()
        assert offered, "the study says nothing of what stops it"
        assert not any(each.argv[:1] == ("resume",) for each in offered)
        assert any("Put the whole file back" in each.fix for each in offered)

    def test_the_report_says_what_its_joined_trajectory_lacks(self, tmp_path) -> None:
        from fastmdxplora.report.document import _study_in_one_paragraph

        study = self._in_pieces(tmp_path)
        for missing, said in ((3, "The last 3 frames of it are missing"), (0, "2 pieces.")):
            (study / "joined" / "joined.json").write_text(
                json.dumps({"segments": [0, 1], "missing_at_the_end": missing}))
            text = _study_in_one_paragraph(study)
            assert said in text and ("missing" in text) is bool(missing)

    def test_a_last_piece_with_more_to_run_after_it(self, tmp_path, ran) -> None:
        """Its extension stopped short of what it was asked for, past the
        study's plan: more runs after it, so its own frames count."""
        from fastmdxplora.simulation.resume import why_not_carried_on

        study = self._in_pieces(tmp_path, planned_ns=0.002, last_step=600,
                                last_finished=False)
        (study / "joined" / "analysis_owed.json").unlink()
        assert why_not_carried_on(study) is None
        self._piece(study / "segment-001", frames=4, step=600, finished=False)
        assert "holds 4 frames; its run recorded 6" in why_not_carried_on(study)
        assert resume_study(study)["refusal"]["code"] == "simulation.resume.frames_missing"
        assert ran == []

    def test_a_segment_never_checkpointed_is_left_where_it_is(self, tmp_path, ran) -> None:
        study = _study(tmp_path / "s", duration_ns=0.004)
        self._piece(study, frames=7, step=1000)
        _study(study / "segment-001", duration_ns=0.002)
        (study / "segment-001" / "simulation").mkdir()
        answer = resume_study(study)
        assert answer["refusal"]["code"] == "simulation.resume.frames_missing"
        assert (study / "segment-001").is_dir() and ran == []

    @pytest.mark.parametrize("place", ["outside", "inside"])
    def test_one_piece_analysed_from_another_file_is_carried_on(self, tmp_path, ran,
                                                                place) -> None:
        """Its frames converted and the first file deleted: nothing is
        joined, and the analysis reads the other file."""
        from fastmdxplora.analysis.joining import frames_missing
        from fastmdxplora.simulation.resume import why_not_carried_on

        study = _study(tmp_path / "s", duration_ns=0.002)
        self._piece(study, frames=10, step=1000)
        other = (tmp_path if place == "outside" else study / "simulation") / "prod.xtc"
        other.write_bytes(b"x")
        config = yaml.safe_load((study / "resolved_config.yml").read_text())
        config["analysis"] = {"trajectory": str(other)}
        (study / "resolved_config.yml").write_text(yaml.safe_dump(config))
        (study / "simulation" / "production.dcd").unlink()
        assert why_not_carried_on(study) is None
        answer = resume_study(study)
        assert (answer["ok"], answer["did"]) == (True, "analysed"), answer
        (_kind, call), = ran
        assert call["config"]["analysis"]["trajectory"] == str(other)
        # More production would be joined to frames that are not there.
        assert "is not there" in frames_missing(study)
        # Its own recorded place is not another file, moved or not.
        config["analysis"] = {"trajectory": str(study / "simulation" / "production.dcd")}
        (study / "resolved_config.yml").write_text(yaml.safe_dump(config))
        assert "is not there" in why_not_carried_on(study)

    def _read_from(self, tmp_path, name, *, output=None):
        study = _study(tmp_path / "s", duration_ns=0.002)
        self._piece(study, frames=10, step=1000)
        config = yaml.safe_load((study / "resolved_config.yml").read_text())
        config["analysis"] = {"trajectory": str(name)}
        config["output"] = str(output or study)
        (study / "resolved_config.yml").write_text(yaml.safe_dump(config))
        return study

    def test_a_copy_reads_its_own_file_and_not_the_original_s(self, tmp_path) -> None:
        from fastmdxplora.simulation.resume import _another_trajectory_named

        old = tmp_path / "original"
        (old / "simulation").mkdir(parents=True)
        (old / "simulation" / "prod.xtc").write_bytes(b"the original's")
        study = self._read_from(tmp_path, old / "simulation" / "prod.xtc", output=old)
        assert _another_trajectory_named(study) is None
        (study / "simulation" / "prod.xtc").write_bytes(b"its own")
        assert _another_trajectory_named(study) == str(
            (study / "simulation" / "prod.xtc").resolve())

    def test_a_relative_name_is_not_read_where_the_resume_is_run(self, tmp_path,
                                                                 monkeypatch) -> None:
        from fastmdxplora.simulation.resume import _another_trajectory_named

        study = self._read_from(tmp_path, "prod.xtc")
        other = tmp_path / "another_protein"
        other.mkdir()
        (other / "prod.xtc").write_bytes(b"x")
        monkeypatch.chdir(other)
        assert _another_trajectory_named(study) is None
        # Where its analysis read it, it is found.
        first = tmp_path / "here"
        first.mkdir()
        (first / "prod.xtc").write_bytes(b"y")
        (study / "analysis").mkdir()
        (study / "analysis" / "analysis_manifest.json").write_text(
            json.dumps({"trajectory_input": "prod.xtc",
                        "trajectory_read_at": str(first / "prod.xtc")}))
        assert _another_trajectory_named(study) == str((first / "prod.xtc").resolve())

    @pytest.mark.parametrize("name, topology", [
        ("prod.xtc", "top.pdb"), ("../data/prod.xtc", "../data/top.pdb")])
    def test_an_analysis_stopped_part_way_says_where_it_read(
            self, tmp_path, ran, monkeypatch, name, topology) -> None:
        """Killed before the analysis wrote its record: the config written as
        it began says which folder its names were typed in."""
        from fastmdxplora.config import write_resolved_config
        from fastmdxplora.simulation.resume import (
            _another_trajectory_named,
            why_not_carried_on,
        )

        (tmp_path / "all" / "x" / "here").mkdir(parents=True)
        study = self._read_from(tmp_path / "all", name)
        (study / "simulation" / "production.dcd").unlink()
        first = tmp_path / "all" / "x" / "here"
        for each in (name, topology):
            (first / each).parent.mkdir(exist_ok=True)
            (first / each).write_bytes(b"y")
        config = yaml.safe_load((study / "resolved_config.yml").read_text())
        run = {"system": "1UBQ", "output": str(study), "options": {
            "simulation": config["simulation"],
            "analysis": {"trajectory": name, "topology": topology}}}
        assert "is not there" in why_not_carried_on(study)
        monkeypatch.chdir(first)
        write_resolved_config(run, study)
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        monkeypatch.chdir(elsewhere)
        assert why_not_carried_on(study) is None
        # Written again where the name means nothing, the folder is kept.
        write_resolved_config(run, study)
        answer = resume_study(study)
        assert (answer["ok"], answer["did"]) == (True, "analysed"), answer
        (_kind, call), = ran
        assert call["config"]["analysis"]["trajectory"] == str((first / name).resolve())
        assert call["config"]["analysis"]["topology"] == str((first / topology).resolve())
        # Copied or moved with what it reads, its own; edited, the other name.
        shutil.copytree(tmp_path / "all", tmp_path / "copy")
        copy = tmp_path / "copy" / "s"
        own = (tmp_path / "copy" / "x" / "here" / name).resolve()
        assert _another_trajectory_named(copy) == str(own)
        record = copy / "resolved_config.yml"
        record.write_text(record.read_text().replace("prod.xtc", "other.xtc"))
        assert _another_trajectory_named(copy) is None

    @pytest.mark.parametrize("folder", ["w", "run (copy)"])
    def test_a_study_moved_beside_another_file_of_the_name_asks_which(
            self, tmp_path, ran, monkeypatch, folder) -> None:
        from fastmdxplora.config import write_resolved_config
        from fastmdxplora.simulation.resume import why_not_carried_on

        (tmp_path / folder).mkdir()
        study = self._read_from(tmp_path / folder, "prod.xtc")
        config = yaml.safe_load((study / "resolved_config.yml").read_text())
        for name in ("prod.xtc", "top.pdb"):
            (tmp_path / folder / name).write_bytes(b"its own")
        monkeypatch.chdir(tmp_path / folder)
        write_resolved_config({"system": "1UBQ", "output": str(study), "options": {
            "simulation": config["simulation"],
            "analysis": {"trajectory": "prod.xtc", "topology": "top.pdb"}}}, study)
        monkeypatch.chdir(tmp_path)
        (tmp_path / "w2").mkdir()
        moved = Path(shutil.move(study, tmp_path / "w2" / "s"))
        (tmp_path / "w2" / "prod.xtc").write_bytes(b"another protein's")
        answer = resume_study(moved)
        assert answer["ok"] is False and ran == []
        for place in (folder, "w2"):
            assert str(tmp_path / place / "prod.xtc") in answer["error"]
        assert why_not_carried_on(moved) == answer["error"]
        # Its own alone, with the topology beside it and not another's.
        (tmp_path / "w2" / "prod.xtc").rename(tmp_path / "w2" / "top.pdb")
        assert resume_study(moved)["ok"]
        (_kind, call), = ran
        for key, name in (("trajectory", "prod.xtc"), ("topology", "top.pdb")):
            assert Path(call["config"]["analysis"][key]) == (tmp_path / folder / name).resolve()

    def test_a_file_of_the_study_named_whole_is_carried_on_with_its_topology(
            self, tmp_path, ran) -> None:
        study = self._read_from(tmp_path, tmp_path / "s" / "simulation" / "conv.xtc")
        (study / "simulation" / "conv.xtc").write_bytes(b"x")
        (study / "simulation" / "top.pdb").write_bytes(b"x")
        _config = yaml.safe_load((study / "resolved_config.yml").read_text())
        _config["analysis"]["topology"] = str(study / "simulation" / "top.pdb")
        (study / "resolved_config.yml").write_text(yaml.safe_dump(_config))
        assert resume_study(study)["ok"]
        (_kind, call), = ran
        assert call["config"]["analysis"]["trajectory"].endswith("conv.xtc")

    def test_an_older_record_s_relative_name_is_told_by_its_frames(self, tmp_path,
                                                                   monkeypatch) -> None:
        import shutil

        from fastmdxplora.simulation.resume import _another_trajectory_named

        study = self._read_from(tmp_path, "prod.dcd")
        shutil.copy(study / "simulation" / "production.dcd", tmp_path / "prod.dcd")
        (study / "analysis").mkdir()
        monkeypatch.chdir(tmp_path)
        for frames, found in ((10, True), (9, False)):
            (study / "analysis" / "analysis_manifest.json").write_text(json.dumps(
                {"trajectory_input": "prod.dcd", "n_frames": frames}))
            assert (_another_trajectory_named(study) is not None) is found

    def test_a_copy_of_a_study_run_through_a_link_reads_its_own(self, tmp_path) -> None:
        """Its record names the link; its original is still behind it."""
        from fastmdxplora.simulation.resume import _another_trajectory_named, _in_the_study_now

        real, link = tmp_path / "real", tmp_path / "link"
        (real / "S" / "simulation").mkdir(parents=True)
        link.symlink_to(real)
        (real / "S" / "simulation" / "production.dcd").write_bytes(b"the original's")
        (real / "S" / "simulation" / "top.pdb").write_text("the original's")
        for named, output in ((link, link), (real, link), (link, real)):
            study = self._read_from(
                tmp_path / f"{named.name}-{output.name}",
                named / "S" / "simulation" / "production.dcd", output=output / "S")
            assert _another_trajectory_named(study) is None
            assert _in_the_study_now(
                study, str(named / "S" / "simulation" / "top.pdb"), str(output / "S")
            ) == study.resolve() / "simulation" / "top.pdb"

    def test_a_page_held_to_the_study_does_not_bar_its_resume(self, tmp_path) -> None:
        """It does not look outside the study, so it cannot say the file
        named there is gone."""
        from fastmdxplora.record_access import confined_records
        from fastmdxplora.simulation.resume import why_not_carried_on

        other = tmp_path / "prod.xtc"
        other.write_bytes(b"x")
        study = self._read_from(tmp_path, other)
        (study / "simulation" / "production.dcd").unlink()
        assert why_not_carried_on(study) is None
        with confined_records(study, lambda path: path.is_relative_to(study.resolve())) as scope:
            assert why_not_carried_on(study) is None
        assert not scope.denied

    @pytest.mark.parametrize("first_finished", [True, False])
    def test_pieces_converted_and_deleted_still_count(self, tmp_path, first_finished) -> None:
        """The report of an extended study said the length of the pieces whose
        trajectories were there."""
        from fastmdxplora.simulation.resume import extended_production, production_done_ns

        study = self._in_pieces(tmp_path)
        self._piece(study, frames=10, step=1000, finished=first_finished)
        before = production_done_ns(study), extended_production(study)
        assert before[0] > 0 and before[1] is not None
        for trajectory in study.glob("**/simulation/production.dcd"):
            trajectory.unlink()
        assert (production_done_ns(study), extended_production(study)) == before

    def test_what_was_joined_before_is_said_to_be_there(self, tmp_path) -> None:
        from fastmdxplora.analysis.joining import frames_missing

        study = self._in_pieces(tmp_path)
        (study / "simulation" / "production.dcd").unlink()
        assert "What was joined" not in frames_missing(study)
        (study / "joined" / "production.dcd").write_bytes(b"x")
        (study / "joined" / "joined.json").write_text("{}")
        said = frames_missing(study)
        assert f"fastmdx analyze --rerun --output {study.as_posix()}`" in said
        assert "What was joined before is still in" in said

    def test_a_run_its_study_s_resume_refused_is_given_its_fix(self, tmp_path) -> None:
        from fastmdxplora.batch.explorer import _what_would_fix_it
        from fastmdxplora.remedies import remedies_of
        from fastmdxplora.simulation.resume import why_not_carried_on

        sweep = tmp_path / "sweep"
        run = _study(sweep / "runs" / "s1__a", duration_ns=0.004)
        self._piece(run, frames=7, step=1000, finished=False)
        (sweep / "batch_manifest.json").write_text(json.dumps({"runs": [
            {"run_id": "s1__a", "status": "error", "error_type": "ResumeRefused",
             "message": why_not_carried_on(run), "output_dir": str(run)}]}))
        (found,) = remedies_of(sweep)
        assert found.code == "simulation.resume.frames_missing"
        assert "move s1__a out" in found.fix and found.price is None
        assert _what_would_fix_it(sweep)
        assert _what_would_fix_it(sweep, said=f"s1__a: {why_not_carried_on(run)}") == []

    def test_the_report_says_one_piece_lost_frames(self, tmp_path) -> None:
        from fastmdxplora.report.document import _frames_missing_from

        study = _study(tmp_path / "s", duration_ns=0.002)
        self._piece(study, frames=7, step=1000)
        assert _frames_missing_from(study, joined=False) == 3
        # Analysed while it was whole, it is covered whole.
        (study / "analysis").mkdir()
        manifest = study / "analysis" / "analysis_manifest.json"
        for read, missing in ((10, 0), (7, 3)):
            manifest.write_text(json.dumps({"n_frames": read}))
            assert _frames_missing_from(study, joined=False) == missing
        self._piece(study, frames=10, step=1000)
        assert _frames_missing_from(study, joined=False) == 0

    def test_one_piece_cut_short_is_analysed_and_said(self, tmp_path, ran) -> None:
        said = []
        import logging

        handler = logging.Handler()
        handler.emit = lambda record: said.append(record.getMessage())
        logger = logging.getLogger("fastmdx.simulation.resume")
        logger.addHandler(handler)
        try:
            study = _study(tmp_path / "s", duration_ns=0.002)
            self._piece(study, frames=7, step=1000)
            assert resume_study(study)["did"] == "analysed"
        finally:
            logger.removeHandler(handler)
        assert any("holds 7 frames where its run recorded 10" in line for line in said), said

    def test_a_run_of_several_is_not_told_to_start_a_new_folder(self, tmp_path) -> None:
        """Nor offered the resume that refused it, where no run can be
        carried on."""
        from fastmdxplora.remedies import _not_to_be_resumed
        from fastmdxplora.simulation.resume import why_not_carried_on

        sweep = tmp_path / "sweep"
        run = _study(sweep / "runs" / "s1__a", duration_ns=0.004)
        whole = _study(sweep / "runs" / "s1__b", duration_ns=0.004)
        (sweep / "batch_manifest.json").write_text(json.dumps(
            {"runs": [{"run_id": "s1__a"}, {"run_id": "s1__b"}]}))
        self._piece(run, frames=7, step=1000, finished=False)
        self._piece(whole, frames=10, step=1000, finished=False)
        why = why_not_carried_on(run)
        assert "move s1__a out of the study's `runs` folder" in why
        assert f"`fastmdx resume {sweep.as_posix()}`" in why and "new folder" not in why
        assert "move s1__a out" in _not_to_be_resumed([run], sweep)
        assert _not_to_be_resumed([run, whole], sweep) is None

    def test_a_refusal_just_printed_is_not_printed_again(self, tmp_path, capsys) -> None:
        from fastmdxplora.cli.main import main

        study = _study(tmp_path / "s", duration_ns=0.004)
        self._piece(study, frames=7, step=1000, finished=False)
        assert main(["resume", str(study)]) == 1
        assert capsys.readouterr().err.count("its run recorded 10") == 1

    def test_the_fix_named_is_not_the_command_refused(self, tmp_path) -> None:
        from fastmdxplora.refusals import MissingResultError, refusal_of
        from fastmdxplora.remedies import remedy_for

        stopped = refusal_of(MissingResultError(
            "Stopped here, as asked.", code="simulation.run.stopped"))
        study = _study(tmp_path / "s", duration_ns=0.004)
        self._piece(study, frames=10, step=1000, finished=False)
        offered = remedy_for(stopped, study=study)
        assert offered.argv[:1] == ("resume",)
        self._piece(study, frames=7, step=1000, finished=False)
        offered = remedy_for(stopped, study=study)
        assert not offered.command and not offered.argv
        assert "Put the whole file back" in offered.fix


class TestWhatIsNotRunAgain:

    def test_a_folder_that_is_not_a_study(self, tmp_path, ran) -> None:
        answer = resume_study(tmp_path)
        assert answer["ok"] is False and "no resolved_config.yml" in answer["error"]
        assert ran == []

    def test_a_study_still_running(self, tmp_path, ran, monkeypatch) -> None:
        from fastmdxplora.gui import exploration
        from fastmdxplora.orchestrator import RUN_PROCESS_FILE

        study = _study(tmp_path / "s")
        # Another live process: the resume's own number is never the run's.
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            (study / RUN_PROCESS_FILE).write_text(json.dumps({"pid": other.pid}))
            monkeypatch.setattr(exploration, "_process_is_this_run",
                                lambda pid, root, argv=None: True)
            answer = resume_study(study)
        finally:
            other.kill()
            other.wait()
        assert answer["ok"] is False and "still going" in answer["error"]
        assert ran == []

    def test_a_study_that_stopped_with_a_refusal(self, tmp_path, ran) -> None:
        study = _study(tmp_path / "s")
        _manifest(study, [{"name": "setup", "status": "error",
                           "message": "Ligand BNZ clashes with the protein",
                           "refusal": {"code": "setup.structure.clash", "retryable": False}}])
        answer = resume_study(study)
        assert answer["ok"] is False and ran == []
        assert "setup: Ligand BNZ clashes with the protein" in answer["error"]

    def test_a_refusal_worth_retrying_is_an_interruption(self, tmp_path, ran, monkeypatch) -> None:
        """A GPU that went away looks, from inside a run, like this."""
        study = _study(tmp_path / "s")
        _manifest(study, [{"name": "simulation", "status": "error",
                           "message": "the CUDA platform is unavailable",
                           "refusal": {"code": "environment.platform.unavailable",
                                       "retryable": True}}])
        _progress(monkeypatch, done=0.4, planned=1.0, refusal=None)
        assert resume_study(study)["did"] == "continued"

    def test_a_manifest_older_than_the_run_is_not_its_ending(self, tmp_path, ran, monkeypatch) -> None:
        """A study run again over an earlier one keeps the earlier Manifest
        until it ends. A run that is killed leaves its record of itself
        behind, and a Manifest older than that run says nothing about how
        it ended."""
        from datetime import datetime, timezone

        from fastmdxplora.orchestrator import RUN_PROCESS_FILE

        study = _study(tmp_path / "s")
        _manifest(study, EVERY_PHASE)
        earlier = time.time() - 60
        os.utime(study / "manifest.json", (earlier, earlier))
        (study / RUN_PROCESS_FILE).write_text(json.dumps(
            {"pid": 2 ** 22 + 7, "started_at": datetime.now(timezone.utc).isoformat()}))
        _progress(monkeypatch, done=0.4, planned=1.0, refusal=None)
        assert resume_study(study)["did"] == "continued"


class TestTheCommand:

    def test_it_says_what_it_did_and_exits_zero(self, tmp_path, ran, capsys) -> None:
        from fastmdxplora.cli.main import main

        study = _study(tmp_path / "s")
        _manifest(study, EVERY_PHASE)
        assert main(["resume", str(study)]) == 0
        assert "Nothing to do: the study finished." in capsys.readouterr().out

    def test_json_for_a_program(self, tmp_path, ran, capsys) -> None:
        from fastmdxplora.cli.main import main

        study = _study(tmp_path / "s")
        _manifest(study, EVERY_PHASE)
        assert main(["resume", str(study), "--json"]) == 0
        answer = json.loads(capsys.readouterr().out)
        assert (answer["ok"], answer["did"]) == (True, "nothing")

    def test_a_refusal_exits_one_and_says_why(self, tmp_path, ran, capsys) -> None:
        from fastmdxplora.cli.main import main

        assert main(["resume", str(tmp_path)]) == 1
        said = capsys.readouterr().err
        assert said.startswith("fastmdx: ") and "no resolved_config.yml" in said


@unittest.skipUnless(HAS_BACKENDS, "OpenMM, PDBFixer and MDTraj are needed")
class TestAStudyStoppedInProductionIsFinished(unittest.TestCase):
    """A real run, stopped 250 steps into a 300-step production, after its
    checkpoint at step 200, as a process that is killed leaves it: no
    Manifest. Resumed once, it holds the 300 planned steps and its report;
    resumed again, nothing more is run."""

    @classmethod
    def setUpClass(cls):
        from unittest import mock

        pytest.importorskip("openmm.app")
        import openmm.app

        from fastmdxplora import FastMDXplora
        from tests.test_a_real_study_runs_end_to_end import TRI_ALANINE

        root = Path(tempfile.mkdtemp())
        pdb = root / "tri-ala.pdb"
        pdb.write_text(TRI_ALANINE)
        config = {
            "systems": [{"id": "tri", "system": str(pdb)}],
            "setup": {"ph": 7.0, "solvent_padding_nm": 1.2, "nonbonded_cutoff_nm": 0.9},
            "simulation": {"platform": "CPU", "production_steps": 300,
                           "nvt_steps": 100, "npt_steps": 100, "timestep_fs": 2,
                           "trajectory_interval_steps": 50,
                           "checkpoint_interval_steps": 100,
                           "telemetry_interval": 50},
            "analysis": {"include": ["rmsd"]},
            "report": {"document": True, "slides": False, "pdf": False, "bundle": False},
        }
        real_step = openmm.app.Simulation.step
        taken = {"steps": 0}

        def step_until_killed(simulation, steps):
            if taken["steps"] >= 200 + 250:
                raise RuntimeError("killed")
            taken["steps"] += int(steps)
            return real_step(simulation, steps)

        cls.killed = root / "killed"
        with mock.patch.object(openmm.app.Simulation, "step", step_until_killed):
            FastMDXplora(config_data=config, output_dir=str(cls.killed)).explore()
        # A process that is killed writes no Manifest; this one ended by an
        # exception, which does, so the Manifest goes as a kill leaves it.
        (cls.killed / "manifest.json").unlink()

    def copy(self) -> Path:
        target = Path(tempfile.mkdtemp()) / "study"
        shutil.copytree(self.killed, target)
        return target

    def test_it_is_carried_on_to_its_end_and_reported(self):
        import mdtraj

        study = self.copy()
        answer = resume_study(study)
        self.assertTrue(answer["ok"], answer.get("error"))
        self.assertEqual(answer["did"], "continued")
        joined = mdtraj.load(str(study / "joined" / "production.dcd"),
                             top=str(study / "simulation" / "trajectory_topology.pdb"))
        self.assertEqual(joined.n_frames, 6)  # 300 steps at 50, each frame once
        self.assertTrue((study / "report" / "report.md").is_file())

    def test_resuming_again_runs_nothing(self):
        study = self.copy()
        self.assertTrue(resume_study(study)["ok"])
        before = sorted(p.name for p in study.iterdir())
        again = resume_study(study)
        self.assertEqual((again["ok"], again["did"]), (True, "nothing"))
        self.assertEqual(sorted(p.name for p in study.iterdir()), before)
