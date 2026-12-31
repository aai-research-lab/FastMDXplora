"""The ligand of a trajectory of one's own, named by its residue.

`fastmdx analyze --ligand-resname` was in the documentation and refused every
time: no setting of the analysis took it. And a name that starts with a digit, as
many of the Protein Data Bank's do, selected nothing: the analyses of that ligand
failed, and the others left it out without a word.
"""

from __future__ import annotations

import json
from pathlib import Path

import mdtraj as md
import numpy as np
import pytest

from fastmdxplora.cli.main import main
from fastmdxplora.ligand_detection import resname_selection


def _written(folder: Path, name: str) -> list[str]:
    """Ten frames of a chain of three glycines beside a ligand of six atoms."""
    top, xyz = md.Topology(), []
    chain = top.add_chain()
    for i in range(3):
        residue = top.add_residue("GLY", chain)
        for j, atom in enumerate(("N", "CA", "C", "O")):
            top.add_atom(atom, md.element.get_by_symbol(atom[0]), residue)
            xyz.append([0.13 * (4 * i + j), 0.05 * (j % 2), 0.0])
    ligand = top.add_residue(name, top.add_chain())
    for k in range(6):
        top.add_atom(f"C{k + 1}", md.element.carbon, ligand)
        xyz.append([0.6 + 0.14 * np.cos(k), 0.45 + 0.14 * np.sin(k), 0.02 * k])
    frames = np.repeat(np.array(xyz)[None], 10, axis=0)
    frames += np.random.default_rng(0).normal(0, 0.005, frames.shape)
    trajectory = md.Trajectory(frames, top)
    trajectory[0].save_pdb(str(folder / "top.pdb"))
    trajectory.save_dcd(str(folder / "traj.dcd"))
    return ["--trajectory", str(folder / "traj.dcd"), "--topology", str(folder / "top.pdb"),
            "--saving-interval-ps", "1"]


@pytest.mark.parametrize("name", ["BEN", "1N1", "123"])
def test_the_ligand_named_is_analysed(tmp_path, name) -> None:
    given = _written(tmp_path, name)
    out = tmp_path / "study"
    assert main(["analyze", *given, "--ligand-resname", name, "--analyses", "rg", "pl_contacts",
                 "--output", str(out)]) == 0
    made = json.loads((out / "analysis" / "analysis_manifest.json").read_text())["results"]
    assert made["pl_contacts"]["status"] == "ok"
    # `scope`, the solute, holds it: 12 atoms of the chain and its own 6.
    frames = md.load(given[1], top=given[3])
    masses = np.array([a.element.mass for a in frames.top.atoms])[None, :, None]
    away = frames.xyz - (frames.xyz * masses).sum(1, keepdims=True) / masses.sum()
    whole = np.sqrt((away ** 2 * masses).sum((1, 2)) / masses.sum())
    assert np.loadtxt(out / "analysis" / "rg" / "rg.dat").ravel()[-10:] == pytest.approx(
        whole, abs=1e-5)


def test_one_that_is_not_there_is_refused_with_what_is(tmp_path, capsys) -> None:
    given = _written(tmp_path, "BEN")
    assert main(["analyze", *given, "--ligand-resname", "BNZ", "--analyses", "rg",
                 "--output", str(tmp_path / "study")]) != 0
    said = capsys.readouterr()
    assert "names BNZ, which this trajectory does not hold" in said.out + said.err
    assert "could be a ligand: BEN" in said.out + said.err


def test_only_a_name_that_needs_it_is_quoted() -> None:
    assert resname_selection("BEN") == "resname BEN"
    assert resname_selection("AAA 7VF") == "resname AAA '7VF'"
    assert resname_selection("NA+") == "resname 'NA+'"


@pytest.mark.parametrize("selection, numbers", [
    ("resname 1N1", ["1N1"]), ("protein or (resname BEN 7VF)", ["7VF"]),
    ("protein or resname '1N1'", []), ("resname BEN and resSeq 7", []), ("resSeq 1 to 20", []),
    ('resname "123" or resSeq 4', [])])
def test_a_selection_that_names_it_without_quotes_is_refused(selection, numbers) -> None:
    from fastmdxplora.config.before_run import refuse_what_can_be_seen
    from fastmdxplora.config.loader import ConfigError
    from fastmdxplora.ligand_detection import names_read_as_numbers

    assert names_read_as_numbers(selection) == numbers
    config = {"system": "1L2Y", "analysis": {"select_atoms": selection}}
    if not numbers:
        return refuse_what_can_be_seen(config)
    with pytest.raises(ConfigError, match=f"{numbers[0]} without quotes"):
        refuse_what_can_be_seen(config)


def test_select_says_why_it_matched_nothing(tmp_path, capsys) -> None:
    given = _written(tmp_path, "1N1")
    assert main(["select", "resname 1N1", "--structure", given[3]]) == 1
    assert "write `resname '1N1'`" in capsys.readouterr().out
