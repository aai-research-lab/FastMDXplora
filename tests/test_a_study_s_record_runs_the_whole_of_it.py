"""`resolved_config.yml` runs the study again, as its header says.

Run one phase at a time, a study was recorded as its first phase alone, or in
its bundle as its last.
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest

from tests._bundled import as_bundled
import yaml

pytest.importorskip("mdtraj")

RECORDED = Path(__file__).parent / "data" / "report_traced" / "clean-tri-alanine"
STRUCTURE = Path(__file__).parent / "data" / "ligands_real" / "2gqg_1N1.pdb"
WHOLE = ["setup", "simulation", "analysis", "report"]


@pytest.fixture
def fastmdx(tmp_path, monkeypatch):
    """The command line, its setup, simulation and analysis stood in by
    recorded ones."""
    from fastmdxplora.cli.main import main
    from fastmdxplora.orchestrator import FastMDXplora

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    real = FastMDXplora._resolve_phase_runner

    def stood_in(phase):
        if phase == "report":
            return real(phase)

        def run(*, orchestrator, output_dir, **options):
            shutil.copytree(RECORDED / phase, output_dir, dirs_exist_ok=True)
            return []
        return run

    monkeypatch.setattr(FastMDXplora, "_resolve_phase_runner", staticmethod(stood_in))
    shutil.copy(STRUCTURE, tmp_path / "p.pdb")
    return lambda *line: main([str(word) for word in line])


def _record(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_phases_run_one_by_one_are_recorded_as_the_study_they_make(fastmdx, tmp_path) -> None:
    study = tmp_path / "one"
    fastmdx("setup", "-s", "p.pdb", "--output", "one", "--heterogens", "drop")
    assert _record(study / "resolved_config.yml")["include_phase"] == ["setup"]
    for command, so_far in (("simulate", 2), ("analyze", 3), ("report", 4)):
        fastmdx(command, "--output", "one")
        record = _record(study / "resolved_config.yml")
        assert record["include_phase"] == WHOLE[:so_far], command
        assert "exclude_phase" not in record
    with zipfile.ZipFile(study / "report" / "project_bundle.zip") as bundle:
        assert bundle.read("resolved_config.yml") == as_bundled(study, "resolved_config.yml")
    # One of them again: still the whole.
    fastmdx("report", "--output", "one", "--rerun")
    assert _record(study / "resolved_config.yml")["include_phase"] == WHOLE


def test_a_trajectory_from_elsewhere_analysed_then_reported_is_no_simulation(
        fastmdx, tmp_path) -> None:
    (tmp_path / "theirs").mkdir()
    for name in ("t.dcd", "t.pdb"):
        (tmp_path / "theirs" / name).write_bytes(b"x")
    fastmdx("analyze", "--output", "read", "--trajectory", "theirs/t.dcd", "--topology", "theirs/t.pdb")
    # The page's own record, of a study watched as it is analysed.
    (tmp_path / "read" / "simulation").mkdir(exist_ok=True)
    (tmp_path / "read" / "simulation" / "live_status.json").write_text("{}", encoding="utf-8")
    fastmdx("report", "--output", "read")
    record = _record(tmp_path / "read" / "resolved_config.yml")
    assert record["include_phase"] == ["analysis", "report"]


def test_the_runs_of_a_sweep_run_phase_by_phase_too(fastmdx, tmp_path) -> None:
    (tmp_path / "sweep.yml").write_text(yaml.safe_dump({
        "systems": [{"system": "p.pdb"}], "output": "sweep",
        "include_phase": ["setup", "simulation"], "setup": {"heterogens": "drop"},
        "sweep": {"simulation.temperature_K": [300, 310]}}), encoding="utf-8")
    fastmdx("explore", "-c", "sweep.yml")
    fastmdx("analyze", "--output", "sweep")
    fastmdx("report", "--output", "sweep")
    study = tmp_path / "sweep"
    records = [study / "resolved_config.yml", *sorted(study.glob("runs/*/resolved_config.yml"))]
    assert len(records) == 3
    for record in records:
        assert _record(record)["include_phase"] == WHOLE, record
