"""Which atoms are hydrophobic here, and that they are not ProLIF's.

The docstring said ProLIF's pattern encodes the same rule, and the documents
that the counts agree at matched settings. ProLIF leaves out methyl carbons:
a contact in 99.5% of frames here was in none there.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from fastmdxplora.analysis.interactions import hydrophobic_atoms

DOCS = Path(__file__).resolve().parents[1] / "docs"

#: A residue as SMILES with its heavy atoms in order, and which are taken
#: here and by ProLIF 2.2.1.
RESIDUES = {
    "ALA": ("CC(N)C(=O)O", ["CB", "CA", "N", "C", "O", "OXT"], {"CB"}, set()),
    "VAL": ("CC(C)C(N)C(=O)O", ["CG1", "CB", "CG2", "CA", "N", "C", "O", "OXT"],
            {"CB", "CG1", "CG2"}, {"CB"}),
    "LEU": ("CC(C)CC(N)C(=O)O", ["CD1", "CG", "CD2", "CB", "CA", "N", "C", "O", "OXT"],
            {"CB", "CG", "CD1", "CD2"}, {"CB", "CG"}),
    "ILE": ("CCC(C)C(N)C(=O)O", ["CD1", "CG1", "CB", "CG2", "CA", "N", "C", "O", "OXT"],
            {"CB", "CG1", "CG2", "CD1"}, {"CB", "CG1"}),
    "MET": ("CSCCC(N)C(=O)O", ["CE", "SD", "CG", "CB", "CA", "N", "C", "O", "OXT"],
            {"CB"}, {"CB", "CG", "SD"}),
    "CYS": ("SCC(N)C(=O)O", ["SG", "CB", "CA", "N", "C", "O", "OXT"], set(), {"CB"}),
    "PRO": ("C1CCNC1C(=O)O", ["CB", "CG", "CD", "N", "CA", "C", "O", "OXT"],
            {"CB", "CG"}, set()),
}

#: The table of the documents beyond the residues: a molecule, and the
#: indices of the atoms taken here and by ProLIF 2.2.1.
MOLECULES = {
    "threonine": ("CC(O)C(N)C(=O)O", {0}, set()),
    "disulfide": ("CCSSCC", {0, 5}, {1, 2, 3, 4}),
    "ethyl methyl sulfide": ("CCSC", {0}, {1, 2}),
    "thiane": ("C1CCSCC1", {0, 1, 5}, {3}),
    "tetralin": ("C1CCCc2ccccc12", set(range(10)), set(range(4, 10))),
    "cyclohexene": ("C1CCC=CC1", set(range(6)), set()),
    "propene": ("C=CC", {0, 1, 2}, {1}),
    "pent-2-yne": ("CC#CCC", set(range(5)), {1, 2, 3}),
    "propyne": ("CC#C", {0, 1, 2}, {1}),
    "chlorobenzene": ("Clc1ccccc1", set(range(2, 7)), set(range(1, 7))),
    "bromobenzene": ("Brc1ccccc1", set(range(2, 7)), set(range(7))),
    "iodobenzene": ("Ic1ccccc1", set(range(2, 7)), set(range(7))),
    "fluorobenzene": ("Fc1ccccc1", set(range(2, 7)), set(range(2, 7))),
    "chloroethane": ("ClCC", {2}, {1}),
    "triethylphosphine": ("CCP(CC)CC", {0, 4, 6}, {1, 3, 5}),
    "dihydrothiophene": ("C1CC=CS1", {1, 2}, {4}),
    "dimethylthiourea": ("CNC(=S)NC", set(), {3}),
    "thiophene": ("c1ccsc1", {0, 1}, set(range(5))),
}


def _taken_here(mol) -> set[int]:
    md = pytest.importorskip("mdtraj")
    top = md.Topology()
    residue = top.add_residue("LIG", top.add_chain())
    atoms = [top.add_atom(f"{a.GetSymbol()}{a.GetIdx()}",
                          md.element.Element.getBySymbol(a.GetSymbol()), residue)
             for a in mol.GetAtoms()]
    for bond in mol.GetBonds():
        top.add_bond(atoms[bond.GetBeginAtomIdx()], atoms[bond.GetEndAtomIdx()])
    return set(hydrophobic_atoms(top, range(top.n_atoms)))


@pytest.mark.parametrize("name", MOLECULES)
def test_a_ligand_s_atoms(name) -> None:
    Chem = pytest.importorskip("rdkit.Chem")
    smiles, ours, theirs = MOLECULES[name]
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    assert _taken_here(mol) == ours
    plf = pytest.importorskip("prolif")

    def taken(**given):
        pattern = plf.interactions.Hydrophobic(**given).lig_pattern
        return {match[0] for match in mol.GetSubstructMatches(pattern)}

    assert taken() == theirs
    # The atoms the documents say to give it are the ones taken here.
    text = (DOCS / "interactions_design.md").read_text(encoding="utf-8")
    given = text.split('"hydrophobic": "')[1].split('"')[0]
    assert taken(hydrophobic=given) == ours


@pytest.mark.parametrize("name", RESIDUES)
def test_the_atoms_taken_here(name) -> None:
    Chem = pytest.importorskip("rdkit.Chem")
    smiles, names, ours, _theirs = RESIDUES[name]
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    assert {names[i] for i in _taken_here(mol)} == ours


@pytest.mark.parametrize("name", RESIDUES)
def test_the_atoms_prolif_takes(name) -> None:
    """The table in the documents, held to the tool where it is installed."""
    Chem = pytest.importorskip("rdkit.Chem")
    plf = pytest.importorskip("prolif")
    smiles, names, _ours, theirs = RESIDUES[name]
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    found = mol.GetSubstructMatches(plf.interactions.Hydrophobic().lig_pattern)
    assert {names[match[0]] for match in found} == theirs


def test_neither_the_code_nor_the_documents_say_they_agree() -> None:
    assert "It is not ProLIF's" in hydrophobic_atoms.__doc__
    for name in ("interactions.md", "interactions_design.md", "validation.md"):
        text = " ".join((DOCS / name).read_text(encoding="utf-8").split())
        assert "Hydrophobic contacts do not agree" in text, name
        assert "McDonald" not in text, name
