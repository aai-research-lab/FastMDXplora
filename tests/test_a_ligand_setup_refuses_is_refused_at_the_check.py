"""The check refuses the ligand that setup refuses as it starts.

Trypsin's file with no chemistry for its benzamidine, and with a file of it
and no `ligand_name`, were each said "Checks pass" in New study, and the run
failed in under a second. The words are setup's own.
"""

from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path

import pytest

from fastmdxplora.config.before_run import refused_before_a_run

DATA = Path(__file__).parent / "data"
BEN = DATA / "ligands_real" / "BEN_ideal.sdf"


@pytest.fixture
def folder(tmp_path) -> Path:
    (tmp_path / "3PTB.pdb").write_bytes(
        gzip.decompress((DATA / "assemblies" / "3PTB.pdb.gz").read_bytes()))
    (tmp_path / "ben.sdf").write_bytes(BEN.read_bytes())
    return tmp_path


def _refused(folder: Path, base: Path | None, own: dict | None = None, **setup):
    config = {"systems": [{"id": "a", "system": "3PTB.pdb", "setup": own or {}}], "setup": setup}
    return refused_before_a_run(config, config, None, base=base)


def test_a_ligand_with_no_chemistry_is_refused_in_setup_s_words(folder, caplog) -> None:
    before = sorted(folder.iterdir())
    with caplog.at_level(logging.DEBUG):
        refused = _refused(folder, folder)
    assert refused.refusal.code == "setup.ligand.chemistry_needed"
    assert "`--ligand BEN_ideal.sdf --ligand-name BEN`" in str(refused)
    # A check: nothing written beside the structure, and setup's own words not said.
    assert sorted(folder.iterdir()) == before
    assert "Heterogen decisions" not in caplog.text


def test_one_named_for_no_residue_is_refused_and_followed_passes(folder) -> None:
    pytest.importorskip("rdkit")
    refused = _refused(folder, folder, ligand="ben.sdf")
    assert refused.refusal.code == "setup.ligand.place_unsaid"
    assert "ben.sdf (residue name LIG) has no place in 3PTB.pdb" in str(refused)
    assert _refused(folder, folder, ligand="ben.sdf", ligand_name="BEN") is None
    assert _refused(folder, folder, ligand="ben.sdf", ligand_pose="file") is None
    # A system's own settings are read over the study's.
    assert _refused(folder, folder, {"ligand_name": "BEN"}, ligand="ben.sdf") is None


def test_the_file_put_right_is_read_again(folder) -> None:
    assert _refused(folder, folder) is not None
    path = folder / "3PTB.pdb"
    path.write_text("".join(line for line in path.read_text().splitlines(keepends=True)
                            if line[17:20] != "BEN"))
    assert _refused(folder, folder) is None


@pytest.mark.parametrize("config", [
    {"setup": {"heterogens": "drop"}},
    {"exclude_phase": ["setup"]},
    {"simulation": {"setup_from": "elsewhere"}},
    {"sweep": {"setup.heterogens": ["auto", "drop"]}},
])
def test_a_study_whose_setup_would_not_refuse_it_is_not_refused(folder, config) -> None:
    from fastmdxplora.config.before_run import _refuse_ligands_setup_refuses

    asked = {"systems": [{"id": "a", "system": "3PTB.pdb"}], **config}
    _refuse_ligands_setup_refuses(asked, folder)
    # Nor where no folder is known to read it from (a hosted GUI).
    _refuse_ligands_setup_refuses({"systems": [{"id": "a", "system": "3PTB.pdb"}]}, None)


def test_a_large_assembly_of_copies_is_left_to_setup(folder, monkeypatch) -> None:
    """Built to be checked, one of 24 copies took 19 s at each change of the form."""
    path = folder / "3PTB.pdb"
    lines = [line for line in path.read_text().splitlines() if not line.startswith("REMARK 350")]
    made = ["REMARK 350 BIOMOLECULE: 1", "REMARK 350 AUTHOR DETERMINED BIOLOGICAL UNIT: 24-MERIC",
            "REMARK 350 APPLY THE FOLLOWING TO CHAINS: A"]
    for n in range(24):
        for row in range(3):
            turn = [float(row == column) for column in range(3)]
            made.append(f"REMARK 350   BIOMT{row + 1}{n + 1:4d}{turn[0]:10.6f}{turn[1]:10.6f}"
                        f"{turn[2]:10.6f}{100.0 * n * (row == 0):15.5f}")
    path.write_text("\n".join(made + lines) + "\n")

    def built(*_args, **_kwargs):
        raise AssertionError("built")

    monkeypatch.setattr("fastmdxplora.setup.assembly.build_assembly", built)
    assert _refused(folder, folder) is None


def test_no_folder_to_check_in_refuses_nothing(folder, monkeypatch) -> None:
    import tempfile

    monkeypatch.setattr(tempfile, "TemporaryDirectory",
                        lambda **_: (_ for _ in ()).throw(FileNotFoundError("no temporary folder")))
    assert _refused(folder, folder) is None


def _within(workspace: Path):
    """A hosted GUI's rule for a path: it, inside the workspace, or None."""
    def inside(given):
        path = (workspace / str(given)).resolve()
        return path if workspace.resolve() in path.parents else None
    return inside


def test_a_hosted_check_opens_nothing_outside_its_workspace(folder, tmp_path_factory) -> None:
    """Its refusal would say what that file holds."""
    from fastmdxplora.gui.config_builder import check_config_file

    elsewhere = _within(tmp_path_factory.mktemp("workspace"))
    (folder / "study.yml").write_text("systems: [{system: 3PTB.pdb}]\n")
    asked = {"to_run": True, "base": folder}
    assert not check_config_file(str(folder / "study.yml"), **asked)["ok"]
    said = check_config_file(str(folder / "study.yml"), may_open=elsewhere, **asked)
    assert "outside it" in said["error"] and "chemistry" not in said["error"], said
    assert not check_config_file(str(folder / "study.yml"),
                                 may_open=_within(folder), **asked)["ok"]
    # Nor a ligand's file outside it, for a structure inside.
    outside = tmp_path_factory.mktemp("outside") / "other.sdf"
    outside.write_bytes(BEN.read_bytes())
    (folder / "study.yml").write_text(json.dumps(
        {"systems": [{"id": "a", "system": "3PTB.pdb"}], "setup": {"ligand": str(outside)}}))
    said = check_config_file(str(folder / "study.yml"), may_open=_within(folder), **asked)
    assert "setup.ligand names one outside it" in said["error"], said


def test_the_hosted_agent_s_check_opens_nothing_outside_its_workspace(
        folder, tmp_path_factory) -> None:
    from fastmdxplora.agent.tools import Toolbox, checked_config

    config = {"systems": [{"id": "a", "system": str(folder / "3PTB.pdb")}]}
    with pytest.raises(Exception, match="chemistry"):
        checked_config(Toolbox(), config)
    elsewhere = _within(tmp_path_factory.mktemp("workspace"))
    with pytest.raises(Exception, match="outside it") as refused:
        checked_config(Toolbox(path_for=elsewhere, hosted=True), config)
    assert "chemistry" not in str(refused.value)
    with pytest.raises(Exception, match="chemistry"):
        checked_config(Toolbox(path_for=_within(folder), hosted=True), config)


def _runtime(workspace: Path, monkeypatch):
    from fastmdxplora.gui.exploration import DashboardRuntime

    # What a run needs installed is not asked here.
    monkeypatch.setattr("fastmdxplora.gui.exploration._missing_for", lambda *_: [])
    runtime = DashboardRuntime(workspace_root=workspace, exploration_root=workspace)
    monkeypatch.setattr(runtime, "_spawn", lambda *a, **k: {"ok": True, "launched": True})
    return runtime


@pytest.mark.parametrize("as_it_stands", [False, True])
def test_a_hosted_run_opens_nothing_outside_its_workspace(
        folder, tmp_path_factory, monkeypatch, as_it_stands) -> None:
    from types import SimpleNamespace

    workspace = tmp_path_factory.mktemp("workspace")
    runtime = _runtime(workspace, monkeypatch)
    runtime.hosting = SimpleNamespace(
        workspace=workspace, inside=_within(workspace), shown=str, scrub=str)

    def run(structure: Path, name: str) -> dict:
        config = {"systems": [{"id": "a", "system": str(structure)}], "output": name}
        (workspace / "study.yml").write_text(json.dumps(config))
        if as_it_stands:
            return runtime.launch_existing_config(str(workspace / "study.yml"), output=name)
        return runtime.launch_from_config(None, config=config)

    # Refused for where it is, its ligands not read.
    said = run(folder / "3PTB.pdb", "outside")
    assert "outside it" in said["error"] and "chemistry" not in said["error"], said
    (workspace / "3PTB.pdb").write_bytes((folder / "3PTB.pdb").read_bytes())
    assert "chemistry" in run(workspace / "3PTB.pdb", "within")["error"]


def test_an_ai_app_s_start_checks_the_ligand(folder, monkeypatch) -> None:
    """Its runtime holds results inside the workspace as a hosted one does."""
    from fastmdxplora.mcp.tools import _Inside
    from fastmdxplora.mcp.workspace import Workspace

    runtime = _runtime(folder, monkeypatch)
    runtime.hosting = _Inside(Workspace(folder))
    said = runtime.launch_from_config(
        None, config={"systems": [{"id": "a", "system": "3PTB.pdb"}], "output": "study"})
    assert "chemistry" in said["error"], said


def test_nothing_of_setup_is_said_by_a_check_in_a_new_process(folder) -> None:
    # Its loggers were made after the check began to hold them.
    import subprocess
    import sys

    said = subprocess.run(
        [sys.executable, "-m", "fastmdxplora", "explore", "--system", "3PTB.pdb", "--dry-run"],
        cwd=folder, capture_output=True, text=True, timeout=300)
    assert said.returncode == 2
    assert "has no chemistry" in said.stdout + said.stderr or "chemistry" in said.stderr
    assert "biological assembly" not in said.stdout + said.stderr
