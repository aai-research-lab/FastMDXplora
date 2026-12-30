"""A Config whose value has the wrong shape is refused with its name, not
thrown as a traceback by a check that reads it before the validator does."""
from __future__ import annotations

import pytest

from fastmdxplora.cli.main import main
from fastmdxplora.config.before_run import phases_planned

PDB = "ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00  0.00           C\nEND\n"

WRONG = [
    ("include_phase: 5", "include_phase"),
    ("include_phase: true", "include_phase"),
    ("exclude_phase: 5", "exclude_phase"),
    ("analysis: {include: 5}", "include"),
    ("analysis: {exclude: 5}", "exclude"),
    ("analysis: 5", "analysis"),
    ("simulation: 5", "simulation"),
    ("simulation: text", "simulation"),
    ("sweep: 5", "sweep"),
    ("systems: 5", "systems"),
    ("systems: true", "systems"),
]


@pytest.mark.parametrize("setting, named", WRONG)
def test_the_setting_is_named(tmp_path, monkeypatch, capsys, setting, named):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pep.pdb").write_text(PDB)
    given = setting if setting.startswith("systems") else f"systems: [{{system: pep.pdb}}]\n{setting}"
    (tmp_path / "study.yml").write_text(given + "\n")

    status = main(["explore", "-c", "study.yml", "--output", "study", "--dry-run"])

    assert status == 2
    said = capsys.readouterr().err
    assert "config error" in said and named in said


FLAGS = [
    ("simulation: 5", ["--simulate-temperature-K", "300"]),
    ("analysis: 5", ["--analyze-analyses", "rmsd"]),
    ("sweep: 5", ["--sweep", "simulation.temperature_K=300,310"]),
    ("exclude_phase: 5", ["--no-report"]),
    ("simulation: 5", ["--dashboard"]),
    ("simulation: 5", ["--rerun-window", "1", "--rerun-force-constant", "100"]),
    ("execution: 5", ["--execution-workers", "1"]),
]


@pytest.mark.parametrize("setting, flags", FLAGS)
def test_a_flag_laid_over_it_does_not_throw(tmp_path, monkeypatch, capsys, setting, flags):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pep.pdb").write_text(PDB)
    (tmp_path / "study.yml").write_text(f"systems: [{{system: pep.pdb}}]\n{setting}\n")

    status = main(["explore", "-c", "study.yml", "--output", "study", "--dry-run", *flags])

    assert status == 2
    assert setting.split(":")[0] in capsys.readouterr().err


@pytest.mark.parametrize("kind", [list, tuple, set])
def test_phases_named_from_python_are_read_in_any_collection(kind):
    named = kind(("analysis", "report"))
    assert phases_planned({"include_phase": named}) == ["analysis", "report"]
    assert phases_planned({"exclude_phase": named}) == ["setup", "simulation"]


@pytest.mark.parametrize("length", ["1e-3", "1 ns", [1], float("inf"), 1.0e308])
def test_a_length_that_is_no_number_is_named_where_analyses_are(
        tmp_path, monkeypatch, capsys, length):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pep.pdb").write_text(PDB)
    said = {float("inf"): ".inf", 1.0e308: "1.0e+308"}[length] if isinstance(length, float) else repr(length)
    (tmp_path / "study.yml").write_text(
        "systems: [{system: pep.pdb}]\nanalysis: {include: [rmsd]}\n"
        f"simulation: {{duration_ns: {said}}}\n")

    status = main(["explore", "-c", "study.yml", "--output", "study", "--dry-run"])

    assert status == 2
    assert "duration_ns" in capsys.readouterr().err
