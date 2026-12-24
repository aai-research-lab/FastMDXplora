"""`setup()`, `simulate()`, `analyze()` and `report()` of a study in Python
write its Manifest, its Config and its end, as `explore()` does.

A study made with them had none: the GUI said "Running" for good, the
bundle held nothing to run it again from, and one stopped in `simulate()`
and then analysed could not be resumed ("Nothing to do").
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

pytest.importorskip("mdtraj")

RECORDED = Path(__file__).parent / "data" / "report_traced" / "clean-tri-alanine"
STRUCTURE = Path(__file__).parent / "data" / "ligands_real" / "2gqg_1N1.pdb"
PHASES = ["setup", "simulation", "analysis", "report"]


@pytest.fixture
def study(tmp_path, monkeypatch):
    """A study whose setup, simulation and analysis are recorded ones."""
    from fastmdxplora.orchestrator import FastMDXplora

    monkeypatch.setenv("HOME", str(tmp_path))
    real = FastMDXplora._resolve_phase_runner

    def stood_in(phase):
        if phase == "report":
            return real(phase)

        def run(*, orchestrator, output_dir, **_options):
            if phase in stood_in.wrong:
                raise stood_in.wrong[phase]
            shutil.copytree(RECORDED / phase, output_dir, dirs_exist_ok=True)
            if phase == "simulation":
                (output_dir / "production.dcd").write_bytes(b"frames")
            return []
        return run

    stood_in.wrong = {}
    monkeypatch.setattr(FastMDXplora, "_resolve_phase_runner", staticmethod(stood_in))
    structure = tmp_path / "p.pdb"
    shutil.copy(STRUCTURE, structure)
    made = FastMDXplora(system=str(structure), output_dir=str(tmp_path / "study"), options={
        "setup": {"ph": 7.0}, "simulation": {"temperature_K": 310, "production_steps": 1000},
        "report": {"pdf": False, "slides": False}})
    made.wrong = stood_in.wrong
    return made


def _phases(root: Path) -> list[tuple[str, str]]:
    return [(one["name"], one["status"]) for one in json.loads(
        (root / "manifest.json").read_text(encoding="utf-8"))["phases"]]


def _config(root: Path) -> dict:
    return yaml.safe_load((root / "resolved_config.yml").read_text(encoding="utf-8"))


def test_each_phase_is_added_to_the_record(study) -> None:
    root = study.output_dir
    assert study.setup(ph=6).status == "ok"
    assert _phases(root) == [("setup", "ok")]
    assert _config(root)["include_phase"] == ["setup"]
    study.simulate(production_steps=600)
    study.analyze()
    assert study.report().status == "ok"
    assert _phases(root) == [(phase, "ok") for phase in PHASES]
    config = _config(root)
    assert config["include_phase"] == PHASES
    page = (root / "report" / "dashboard.html").read_text(encoding="utf-8")
    assert "Completed" in page and "the manifest is written when the run ends" not in page
    from fastmdxplora.gui.workspace import card_of

    assert card_of(root)["state"] == "completed"
    from fastmdxplora.gui.telemetry import read_study_status

    # The simulation's own record says the others skipped: it ran none of them.
    states = read_study_status(root)["stage_states"]
    assert [states[one] for one in ("setup", "analysis", "report")] == ["completed"] * 3


def test_a_study_only_prepared_is_not_a_trajectory_analysed(study) -> None:
    from fastmdxplora.gui.exploration import _analysed_only, _prepared_only

    study.setup()
    assert _prepared_only(study.output_dir) and not _analysed_only(study.output_dir)
    study.wrong["setup"] = RuntimeError("no parameters")
    study.setup()
    assert not _prepared_only(study.output_dir) and not _analysed_only(study.output_dir)


def test_the_live_record_says_the_simulation_ended(study) -> None:
    study.setup()
    study.simulate()
    live = json.loads((study.output_dir / "simulation" / "live_status.json").read_text(
        encoding="utf-8"))
    assert live["status"] == "completed", live


def test_one_that_failed_is_recorded_as_failed(study) -> None:
    study.wrong["simulation"] = RuntimeError("Particle coordinate is NaN")
    study.setup()
    answer = study.simulate()
    assert (answer.status, answer.message) == ("error", "Particle coordinate is NaN")
    assert _phases(study.output_dir) == [("setup", "ok"), ("simulation", "error")]


def test_one_stopped_then_analysed_is_still_the_whole_study(study) -> None:
    from fastmdxplora.refusals import RunStopped

    study.wrong["simulation"] = RunStopped("SIGTERM")
    study.setup()
    assert study.simulate().status == "error"
    (study.output_dir / "simulation" / "production.dcd").write_bytes(b"frames")
    study.explore(include_phase=["analysis", "report"], force=True)
    assert _config(study.output_dir)["include_phase"] == PHASES
    assert ("simulation", "error") in _phases(study.output_dir)


@pytest.mark.parametrize("again, left", [
    ("setup", ["setup"]), ("simulate", ["setup", "simulation"]),
    ("analyze", ["setup", "simulation", "analysis"])])
def test_what_was_written_from_the_one_before_is_set_aside_with_it(
        study, again, left) -> None:
    """The analyses of a trajectory replaced stood as the study's, complete,
    beside a Config of the new one."""
    for phase in ("setup", "simulate", "analyze", "report"):
        getattr(study, phase)()
    getattr(study, again)()
    root = study.output_dir
    assert _phases(root) == [(phase, "ok") for phase in left]
    # The study is still the whole it recorded, prepared anew excepted: that
    # is another one.
    assert _config(root)["include_phase"] == (left if again == "setup" else PHASES)
    if again == "setup":
        assert not (root / "simulation").exists() and not (root / "analysis").exists()
    # Never removed: beside what they were written from.
    assert not (root / "report").exists()
    assert (root / "previous" / "report" / "report.md").is_file()
    if again != "analyze":
        assert (root / "previous" / "analysis" / "analysis_manifest.json").is_file()
        assert (root / "previous" / "simulation" / "simulation_parameters.json").is_file()


def test_what_a_phase_is_given_to_read_is_not_moved_from_under_it(study) -> None:
    study.setup()
    study.simulate()
    checkpoint = study.output_dir / "simulation" / "checkpoint.chk"
    checkpoint.touch()
    study.analyze()
    study.simulate(resume_from=str(checkpoint))
    assert checkpoint.is_file()
    assert _phases(study.output_dir) == [("setup", "ok"), ("simulation", "ok")]


def test_an_attempt_that_made_nothing_does_not_replace_what_was_saved(study) -> None:
    study.setup()
    study.simulate()
    frames = study.output_dir / "simulation" / "production.dcd"
    frames.write_bytes(b"good")
    study.wrong["simulation"] = RuntimeError("no CUDA here")
    study.simulate()
    study.simulate()
    del study.wrong["simulation"]
    study.simulate()
    assert (study.output_dir / "previous" / "simulation" / "production.dcd"
            ).read_bytes() == b"good"
    # One stopped with frames of its own is saved as any.
    frames.write_bytes(b"stopped")
    study.simulate()
    assert (study.output_dir / "previous" / "simulation" / "production.dcd"
            ).read_bytes() == b"stopped"


def test_a_phase_run_again_replaces_its_own_record(study) -> None:
    study.setup()
    study.wrong["setup"] = RuntimeError("no parameters")
    assert study.setup(ph=5).status == "error"
    assert _phases(study.output_dir) == [("setup", "error")]


def test_what_explore_refuses_a_phase_alone_refuses_with_nothing_moved(study) -> None:
    """A mistyped trajectory was "analysed", ok, with the good report set aside."""
    from fastmdxplora.refusals import MissingResultError

    for phase in ("setup", "simulate", "analyze", "report"):
        getattr(study, phase)()
    with pytest.raises(MissingResultError, match="nope.dcd"):
        study.analyze(trajectory="nope.dcd", topology="nope.pdb")
    study.options["analysis"] = {"trajectory": "/another/study/production.dcd"}
    with pytest.raises(ValueError, match="names another trajectory"):
        study.simulate()
    assert (study.output_dir / "report" / "report.md").is_file()
    assert _phases(study.output_dir) == [(phase, "ok") for phase in PHASES]
