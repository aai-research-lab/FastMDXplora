"""A nucleic acid's bonds are whole whatever force field named its residues.

MDTraj bonds a nucleotide by a template of its name and has none for AMBER's
ends (DA5, RA3) nor for CHARMM's ADE; it has no bond from one nucleotide to the
next, and reads the primed atoms of a GRO file as sites of no mass. Hydrogen
bonds were missed, and a strand in a box not much larger was torn apart.
"""

from __future__ import annotations

from pathlib import Path

import mdtraj as md
import numpy as np
import pytest

from fastmdxplora.analysis.loading import load_trajectory

pytest.importorskip("rdkit")

DNA, RNA = 6, 2


def _strand(names: list[str], flavor: int, *, older: bool = False
            ) -> tuple[md.Trajectory, set[frozenset[int]]]:
    """Adenosine, cytidine and guanosine joined, its residues called ``names``,
    with no bond in it, and the bonds that it has."""
    from rdkit import Chem
    from rdkit.Chem import AllChem

    molecule = Chem.AddHs(Chem.MolFromSequence("ACG", flavor=flavor), addResidueInfo=True)
    assert AllChem.EmbedMolecule(molecule, randomSeed=7) == 0
    AllChem.MMFFOptimizeMolecule(molecule)
    placed = molecule.GetConformer().GetPositions() / 10.0
    of = [atom.GetPDBResidueInfo().GetResidueNumber() for atom in molecule.GetAtoms()]
    order = sorted(range(len(of)), key=lambda i: of[i])
    given: list[str] = []
    topology = md.Topology()
    chain_of = topology.add_chain()
    residues = [topology.add_residue(name, chain_of, i + 1) for i, name in enumerate(names)]
    for i in order:
        atom = molecule.GetAtomWithIdx(i)
        name = atom.GetPDBResidueInfo().GetName().strip()
        if atom.GetSymbol() == "H":
            to = atom.GetNeighbors()[0]
            name = to.GetPDBResidueInfo().GetName().strip()
            name = "H" + (name[1:] if to.GetSymbol() == "C" else name if "'" in name
                          else name[1:] + "1")
            while f"{of[i]}{name}" in given:
                name = name[:-1] + str(int(name[-1]) + 1) if name[-1].isdigit() else name + "'"
            given.append(f"{of[i]}{name}")
            if "ADE" in names and flavor == RNA:  # CHARMM's names of the two at C2'
                name = {"HO2'": "H2'", "H2'": "H2''"}.get(name, name)
        if older:
            name = {"OP1": "O1P", "OP2": "O2P"}.get(name, name.replace("'", "*"))
        topology.add_atom(name, md.element.get_by_symbol(atom.GetSymbol()),
                          residues[of[i] - min(of)])
    at = {i: new for new, i in enumerate(order)}
    bonds = {frozenset((at[b.GetBeginAtomIdx()], at[b.GetEndAtomIdx()]))
             for b in molecule.GetBonds()}
    return md.Trajectory(np.array([placed[order]], np.float32), topology), bonds


def _loaded(tmp_path: Path, frames: md.Trajectory, suffix: str) -> md.Trajectory:
    top, traj = tmp_path / f"top.{suffix}", tmp_path / "frames.xtc"
    frames.save(str(top))
    md.join([frames, frames]).save_xtc(str(traj))
    return load_trajectory(str(traj), str(top))


def _bonds(topology: md.Topology) -> set[frozenset[int]]:
    return {frozenset((a.index, b.index)) for a, b in topology.bonds}


@pytest.mark.parametrize("suffix", ["gro", "pdb"])
@pytest.mark.parametrize("older", [False, True])
@pytest.mark.parametrize(("names", "flavor"), [
    (["DA5", "DC", "DG3"], DNA), (["RA5", "RC", "RG3"], RNA), (["A5", "C", "G3"], RNA),
    (["ADE", "CYT", "GUA"], DNA), (["ADE", "CYT", "GUA"], RNA),
    (["DA", "DC", "DG"], DNA), (["A", "C", "G"], RNA),
    # One in the middle that nobody's list has.
    (["DA5", "5CM", "DG3"], DNA)])
def test_every_atom_has_its_bonds(tmp_path: Path, names: list[str], flavor: int, older: bool,
                                  suffix: str) -> None:
    frames, bonds = _strand(names, flavor, older=older)
    assert _bonds(_loaded(tmp_path, frames, suffix).topology) == bonds


@pytest.mark.parametrize("names", [["DA5", "DC", "DG3"], ["DA", "DC", "DG"]])
def test_one_cut_by_the_box_is_made_whole(tmp_path: Path, names: list[str]) -> None:
    frames, bonds = _strand(names, DNA)
    box = 2.5
    frames.xyz -= frames.xyz[0, 20]
    frames.unitcell_lengths, frames.unitcell_angles = [[box] * 3], [[90.0] * 3]
    frames.xyz = np.mod(frames.xyz, box)
    pairs = np.array([sorted(bond) for bond in bonds])

    def longest(traj: md.Trajectory) -> float:
        apart = traj.xyz[:, pairs[:, 0]] - traj.xyz[:, pairs[:, 1]]
        return float(np.linalg.norm(apart, axis=2).max())

    assert longest(frames) > 2
    assert longest(_loaded(tmp_path, frames, "gro")) < 0.2


def test_its_hydrogens_can_be_seen_to_give(tmp_path: Path) -> None:
    from fastmdxplora.analysis.hbonds import HBonds

    frames, _bonds_of = _strand(["ADE", "CYT", "GUA"], DNA)
    loaded = _loaded(tmp_path, frames, "gro")
    counted = HBonds(selection="all", output_dir=str(tmp_path / "h")).compute(loaded)
    assert len(counted) == 2


@pytest.mark.parametrize("suffix", ["gro", "pdb"])
def test_a_bound_adenine_is_called_what_its_file_calls_it(tmp_path: Path, suffix: str) -> None:
    from fastmdxplora.simulation.metadynamics import detect_ligand

    frames, _all = _strand(["ADE", "CYT", "GUA"], DNA)
    base = frames.atom_slice([a.index for a in frames.topology.residue(0).atoms
                              if "'" not in a.name])
    loaded = _loaded(tmp_path, base, suffix)
    assert loaded.topology.residue(0).name == "ADE"
    assert len(loaded.topology.select("nucleic")) == 0
    assert len({i for pair in _bonds(loaded.topology) for i in pair}) == base.n_atoms
    assert detect_ligand(loaded.topology) == "ADE"


def test_nucleic_selects_it_and_protein_says_so(tmp_path: Path) -> None:
    from fastmdxplora.analysis.rg import Rg
    from fastmdxplora.refusals import StudyError

    frames, _all = _strand(["ADE", "CYT", "GUA"], RNA)
    assert len(frames.topology.select("nucleic")) == frames.n_atoms
    if hasattr(md.core.residue_names, "_NUCLEIC_ACID_CODES"):  # MDTraj 1.11
        assert frames.topology.to_fasta(0) == "ACG"
    with pytest.raises(StudyError, match="`nucleic` selects its nucleic acid"):
        Rg(selection="protein", output_dir=str(tmp_path / "r")).compute(frames)


def test_a_nucleotide_s_name_is_not_enough() -> None:
    from fastmdxplora.simulation.metadynamics import detect_ligand

    topology = md.Topology()
    chain = topology.add_chain()
    topology.add_atom("CA", md.element.carbon, topology.add_residue("GLY", chain, 1))
    for i, (name, atoms) in enumerate((("I", "I"), ("U", "U"), ("ADE", "N9 C4"))):
        residue = topology.add_residue(name, chain, i + 2)
        for atom in atoms.split():
            topology.add_atom(atom, md.element.get_by_symbol(atom[0]), residue)
        assert not residue.is_nucleic
    alone = md.Topology()
    residue = alone.add_residue("DAN", alone.add_chain(), 1)
    for atom in "C1 C2 C3 O1A N5".split():
        alone.add_atom(atom, md.element.get_by_symbol(atom[0]), residue)
    assert detect_ligand(alone) == "DAN"


def test_a_strand_and_its_ligand_are_told_apart(tmp_path: Path) -> None:
    from fastmdxplora.simulation.metadynamics import detect_ligand

    frames, _all = _strand(["DA5", "DC", "DG3"], DNA)
    residue = frames.topology.add_residue("BEN", frames.topology.add_chain(), 1)
    frames.topology.add_atom("C1", md.element.carbon, residue)
    assert detect_ligand(frames.topology) == "BEN"
    called = _strand(["DA", "DC", "DG"], DNA)[0]
    bases = called.atom_slice([a.index for a in called.topology.atoms
                               if "'" not in a.name and a.name not in ("P", "OP1", "OP2")])
    loaded = _loaded(tmp_path, bases, "pdb")
    assert [r.name for r in loaded.topology.residues] == ["DA", "DC", "DG"]


def test_two_strands_apart_are_not_joined(tmp_path: Path) -> None:
    frames, bonds = _strand(["DA5", "DC", "DG3"], DNA)
    last = [a.index for a in frames.topology.residue(2).atoms]
    frames.xyz[0, last] += [0.0, 0.0, 3.0]
    link = {pair for pair in bonds if len(pair & set(last)) == 1}
    assert len(link) == 1
    assert _bonds(_loaded(tmp_path, frames, "pdb").topology) == bonds - link


def test_a_base_or_a_nucleotide_alone_is_a_ligand() -> None:
    from fastmdxplora.analysis.connectivity import complete_protein_bonds
    from fastmdxplora.analysis.residues import _is_polymer

    frames, _all = _strand(["ADE", "CYT", "GUA"], RNA)
    assert all(map(_is_polymer, frames.topology.residues))
    alone = frames.atom_slice([a.index for a in frames.topology.residue(1).atoms])
    alone.topology.residue(0).name = "CTP"
    assert complete_protein_bonds(alone.topology, alone.xyz[0]) == (0, 0)
    base = frames.atom_slice([a.index for a in frames.topology.residue(0).atoms
                              if "'" not in a.name and a.element.symbol != "H"])
    assert base.topology.residue(0).name == "ADE"
    assert not _is_polymer(base.topology.residue(0))
    assert complete_protein_bonds(base.topology, base.xyz[0]) == (0, 0)
