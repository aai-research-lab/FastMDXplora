"""`scripts/check_261.py` finds what 2.6.2 corrects, and nothing else."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_261.py"
HEAVY = "".join(f"HETATM{n:5d}  {name:<3} SEP A   3       0.000   0.000   0.000  1.00  0.00\n"
                for n, name in enumerate(("N", "CA", "C"), 1))


def _write(study: Path, version: str = "2.6.1", **files) -> Path:
    given = {"manifest.json": {"version": version, "phases": [
        {"name": name, "produced_by": {"version": version}}
        for name in ("setup", "simulation", "analysis", "report")]}, **files}
    for name, held in given.items():
        path = study / name.replace("__", "/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(held if isinstance(held, str) else
                        yaml.safe_dump(held) if name.endswith(".yml") else json.dumps(held))
    return study


def _said(folder: Path) -> str:
    done = subprocess.run([sys.executable, str(SCRIPT), str(folder)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


WINDOWS = {"umbrella": {"centres": [1, 2]}}
RAN = "simulation/simulation_parameters.json"
CURVE = {"pmf": {"free_energy": [0]}, "temperature_K": 300.0}
WINDOW = {"runs/window-00/manifest.json": {"version": "VERSION"},
          f"runs/window-00/{RAN}": {"parameters": {"temperature_K": 300}}}
CASES = {
    "1": {"setup/setup_parameters.json": {"parameters": {}}, "setup/input.pdb": HEAVY},
    "2": {"setup/setup_parameters.json": {"ligand_poses": [{"name": "BEN", "pose": "file"}]},
          "fastmdxplora.log": "INFO Removed heterogens: BEN, CA.\n"},
    "3": {"resolved_config.yml": {"simulation": {"metadynamics": {
        "variables": [{"sigma": 1}, {"sigma": 1, "pace_steps": 5}], "height": 2.0}}}},
    "4": {"resolved_config.yml": {"systems": [{"simulation": {"pressure_atm": 2}}]},
          RAN: {"pressure_bar_used": 1.5}},
    "5": {"resolved_config.yml": {"simulation": {**WINDOWS, "setup_from": "prep"}},
          "seeds/seeds.json": {}, **WINDOW},
    "6": {"resolved_config.yml": {"simulation": WINDOWS, "sweep": {"simulation.random_seed": [1, 2]}},
          "pmf.json": CURVE},
    "7": {"resolved_config.yml": {}, RAN: {
        "n_production_frames": 4, "parameters": {"friction_per_ps": 0, "integrator": "langevin_middle"}}},
    "8": {"resolved_config.yml": {"simulation": {"ensemble": "nvt"}}, RAN: {
        "n_production_frames": 4, "parameters": {"resume_from": "a/checkpoint.chk"}}},
    "10": {"simulation/HILLS": "1 2\n", "resolved_config.yml": {}},
    "11": {"resolved_config.yml": {"simulation": WINDOWS}, "pmf.json": CURVE, **WINDOW,
           f"runs/window-00/{RAN}": {"parameters": {"temperature_K": 360}}},
    "12": {"resolved_config.yml": {"simulation": WINDOWS}, "pmf.json": CURVE, **WINDOW},
    "13": {"resolved_config.yml": {}, "analysis/coordination_number/options.json": {
        "findings": {"shell": {"cutoff_from_rdf_nm": 0.5}}}},
    "14": {"resolved_config.yml": {"analysis": {"options": {"sasa": {"probe_radius": 1.4}}}}},
    "15": {"resolved_config.yml": {}, "setup/setup_parameters.json": {"parameters": {"ligand": "hit1.sdf"}},
           "analysis/pl_interactions/options.json": {"findings": {"ligand_chemistry": {
               "resname": "BNH", "source": "perceived", "formal_charge": -1}}}},
}


def _of(version: str, files: dict) -> dict:
    return json.loads(json.dumps(files).replace("VERSION", version))


@pytest.mark.parametrize("row", CASES)
def test_each_row_is_found_in_a_study_of_2_6_1_and_not_of_2_6_2(tmp_path, row) -> None:
    _write(tmp_path / "old" / "a study", **_of("2.6.1", CASES[row]))
    said = _said(tmp_path / "old")
    assert re.findall(r"^    (\d+)\. ", said, re.M) == [row], said
    _write(tmp_path / "new" / "a study", "2.6.2", **_of("2.6.2", CASES[row]))
    # A sweep's one free energy stays the last value's until it is recombined.
    assert (", 0 with something" in _said(tmp_path / "new")) is (row != "6")


def test_a_study_analyzed_again_still_owes_what_was_not_run_again(tmp_path) -> None:
    """Its windows never began from the pull, whichever version analyzed them."""
    study = _write(tmp_path / "study", **_of("2.6.1", CASES["5"]))
    (study / "manifest.json").write_text(json.dumps({"version": "2.6.2", "phases": [
        {"name": "analysis", "produced_by": {"version": "2.6.2"}}]}))
    assert "--rerun-window 0" in _said(tmp_path)


@pytest.mark.parametrize("block, name, ran", [
    ("simulation", "temperature_K", 310), ("simulation", "friction_per_ps", 5), ("setup", "ph", 5.0)])
def test_a_record_that_says_another_value_than_ran_is_found(tmp_path, block, name, ran) -> None:
    _write(tmp_path / "study", **{
        "resolved_config.yml": {block: {name: 1.0}},
        f"{block}/{block}_parameters.json": {"parameters": {name: ran}}})
    assert f"16. it ran with {name} {ran}, recorded as 1.0" in _said(tmp_path)


@pytest.mark.parametrize("version", ["2.6.1", "2.6.2"])
def test_an_analysis_of_another_study_s_frames_is_found(tmp_path, version) -> None:
    """Analyzed again with no trajectory named, it reads the other's again."""
    for name, frames in (("one", b"1"), ("two", b"2")):
        (tmp_path / name / "simulation").mkdir(parents=True)
        (tmp_path / name / "simulation" / "production.dcd").write_bytes(frames)
    read = tmp_path / "one" / "simulation" / "production.dcd"
    for name in ("one", "two"):
        _write(tmp_path / name, version, **{
            "resolved_config.yml": {}, "analysis/analysis_manifest.json": {"trajectory_input": str(read)}})
    said = _said(tmp_path)
    assert said.count("9. analyzed from") == 1 and said.index("two") < said.index("9. ")
    assert f"--trajectory {tmp_path / 'two' / 'simulation' / 'production.dcd'}" in said


def test_a_bundle_with_what_is_one_s_own_is_named_and_a_new_one_is_not(tmp_path) -> None:
    from fastmdxplora.deposit import NAMES_NOBODY as DEPOSIT
    from fastmdxplora.report.bundle import NAMES_NOBODY as BUNDLE

    study = _write(tmp_path / "study", **{"resolved_config.yml": {"simulation": {}}})
    for name, inner in (("report/project_bundle.zip", ""), ("deposit/one.zip", "one/")):
        (study / name).parent.mkdir()
        with zipfile.ZipFile(study / name, "w") as made:
            made.writestr(f"{inner}study_tags.json", "{}")
    said = _said(tmp_path)
    for name in ("report/project_bundle.zip", "deposit/one.zip"):
        assert f"{study}: {name} names your home folder and your computer, and holds your tags" in said
    for name, comment in (("report/project_bundle.zip", BUNDLE), ("deposit/one.zip", DEPOSIT)):
        with zipfile.ZipFile(study / name, "a") as made:
            made.comment = comment
    assert "1 studies and runs of studies read, 0 with something" in _said(tmp_path)


@pytest.mark.parametrize("files", [
    {"manifest.json": {"phases": 5}}, {"resolved_config.yml": {"systems": 5}},
    {"resolved_config.yml": {}, "setup/setup_parameters.json": {"parameters": {}},
     "setup/input.pdb": "HETATM\n"},
    {"resolved_config.yml": {"simulation": {"pressure_atm": "2 atm"}},
     RAN: {"pressure_bar_used": 1.0}}])
def test_an_odd_record_hides_no_other_study(tmp_path, files) -> None:
    _write(tmp_path / "a", **{"resolved_config.yml": {}, **files})
    _write(tmp_path / "Ω", **_of("2.6.1", CASES["13"]))
    run = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path)], capture_output=True,
                         env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert run.returncode == 0, run.stderr
    assert b"13. coordination number" in run.stdout


def test_a_finder_s_file_among_the_runs_is_no_window(tmp_path) -> None:
    study = _write(tmp_path / "study", **_of("2.6.1", CASES["5"]))
    (study / "runs" / ".DS_Store").write_bytes(b"x")
    assert _said(tmp_path).rstrip().split("--rerun-window ")[1].splitlines()[0] == "0"


def test_records_that_cannot_be_read_end_in_no_traceback(tmp_path) -> None:
    study = _write(tmp_path / "study", **{"resolved_config.yml": "- a list\n- ]"})
    (study / "manifest.json").write_text("[1, 2]")
    _write(tmp_path / "other", **{"resolved_config.yml": {"simulation": 5, "analysis": None,
                                                          "systems": [None, {"simulation": None}]}})
    said = _said(tmp_path)
    assert ", 0 with something" in said
    assert f"{study / 'resolved_config.yml'}" in said[said.index("Not read:"):]


def test_its_lists_are_the_software_s() -> None:
    import importlib.util

    from fastmdxplora.simulation import metadynamics as software

    spec = importlib.util.spec_from_file_location("check_261", SCRIPT)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert script.ONE == set(software.METADYNAMICS_KEYS)
    assert script.STEERED == set(software.STEERED_KEYS)
    assert script.IN_A_VARIABLE == set(software._IN_A_VARIABLE)
    assert script.HILLS == set(software._DEPOSITION_KEYS)
    assert script.INSIDE == {"walls": set(software.WALL_KEYS), "funnel": set(software.FUNNEL_KEYS)}


def test_every_row_it_names_is_in_the_page() -> None:
    page = (ROOT / "docs" / "upgrading.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d+) \|", page, re.M)
    assert rows == [str(n) for n in range(1, 20)]
    named = set(re.findall(r'"(\d+)\. ', SCRIPT.read_text(encoding="utf-8")))
    assert named == set(rows) - {"17", "19"}
