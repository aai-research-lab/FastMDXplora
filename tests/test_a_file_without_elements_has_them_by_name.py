"""A file that gives no elements has them read from its atoms' names.

MDTraj takes the first letter: CL1 is carbon, BR1 boron, sodium nitrogen, and
magnesium nothing at all. A ligand lost its halogen bonds with no word.
"""

from __future__ import annotations

from pathlib import Path

import mdtraj as md
import numpy as np
import pytest

from fastmdxplora.analysis.loading import load_trajectory

_ION = [("NA", "NA", "Na"), ("NA+", "NA+", "Na"), ("SOD", "SOD", "Na"), ("CL", "CL", "Cl"),
        ("CL-", "CL-", "Cl"), ("CLA", "CLA", "Cl"), ("POT", "POT", "K"), ("K", "K", "K"),
        ("MG", "MG", "Mg"), ("ZN", "ZN", "Zn"), ("ZN2", "ZN", "Zn"), ("CA", "CA", "Ca"),
        ("CAL", "CAL", "Ca"), ("ION", "NA", "Na"), ("IM", "Cl-", "Cl"), ("CIO", "Cs+", "Cs"),
        # One atom of a protein or of a model is not an ion.
        ("ALA", "CA", "C"), ("GLY", "CA", "C")]
_IN = [("LIG", "CL1", "Cl"), ("LIG", "CL", "Cl"), ("LIG", "BR1", "Br"), ("LIG", "CL2'", "Cl"),
       ("LIG", "CLAA", "Cl"), ("LIG", "CA", "C"), ("LIG", "CLA", "C"), ("LIG", "NA1", "N"),
       ("LIG", "C1'", "C"), ("HEM", "FE", "Fe"), ("HEM", "NA", "N"), ("MSE", "SE", "Se"),
       # A protein's own names, and a sulphur E.
       ("LIG", "SE", "S"), ("TYR", "CL1", "C"), ("LIG", "FE1", "F"),
       ("ALA", "CB", "C")]


def _file(tmp_path: Path, atoms: list[tuple[str, str]], suffix: str, elements: bool) -> str:
    topology = md.Topology()
    chain = topology.add_chain()
    residue = None
    for i, (name, atom) in enumerate(atoms):
        if residue is None or residue.name != name:
            residue = topology.add_residue(name, chain, i + 1)
        topology.add_atom(atom, md.element.carbon, residue)
    frame = md.Trajectory(np.arange(3 * len(atoms), dtype=np.float32).reshape(1, -1, 3) / 10,
                          topology)
    path = tmp_path / f"top.{suffix}"
    frame.save(str(path))
    if suffix == "pdb" and not elements:
        path.write_text("".join(
            (line[:76].rstrip() + "\n") if line.startswith("ATOM") else line
            for line in path.read_text().splitlines(keepends=True)))
    return str(path)


def _read(path: str) -> list[str]:
    return [a.element.symbol for a in load_trajectory(path, path).topology.atoms]


@pytest.mark.parametrize("suffix", ["gro", "pdb"])
@pytest.mark.parametrize(("residue", "atom", "element"), _ION)
def test_a_lone_atom_is_the_ion_it_is_named_for(
        tmp_path: Path, residue: str, atom: str, element: str, suffix: str) -> None:
    assert _read(_file(tmp_path, [(residue, atom)], suffix, False)) == [element]


@pytest.mark.parametrize("suffix", ["gro", "pdb"])
@pytest.mark.parametrize(("residue", "atom", "element"), _IN)
def test_an_atom_of_a_molecule_is_what_its_name_says(
        tmp_path: Path, residue: str, atom: str, element: str, suffix: str) -> None:
    path = _file(tmp_path, [(residue, "C2"), (residue, atom)], suffix, False)
    assert _read(path) == ["C", element]


def test_a_file_s_own_elements_are_left(tmp_path: Path) -> None:
    path = _file(tmp_path, [("LIG", "C2"), ("LIG", "CL1"), ("CL", "CL")], "pdb", True)
    assert _read(path) == ["C", "C", "C"]


def test_a_line_s_number_is_no_element(tmp_path: Path) -> None:
    """The older layout has the entry's name and the line's number there."""
    path = Path(_file(tmp_path, [("LIG", "C2"), ("LIG", "CL1")], "pdb", False))
    path.write_text("".join(
        f"{line.rstrip():<72s}1ABC{i + 100:4d}\n" if line.startswith("ATOM") else line
        for i, line in enumerate(path.read_text().splitlines(keepends=True))))
    assert _read(str(path)) == ["C", "Cl"]


def test_a_cluster_s_irons_are_iron(tmp_path: Path) -> None:
    path = _file(tmp_path, [("SF4", "FE1"), ("SF4", "FE2"), ("SF4", "S1")], "gro", False)
    assert _read(path) == ["Fe", "Fe", "S"]


def test_a_fifth_fluorine_is_no_iron(tmp_path: Path) -> None:
    path = _file(tmp_path, [("LIG", "FD"), ("LIG", "FE")], "gro", False)
    assert _read(path) == ["F", "F"]
