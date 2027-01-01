"""A ligand's charged group is one group, wherever the ligand is in the file."""

from __future__ import annotations

import pytest

from fastmdxplora.analysis.interactions import ligand_charged_groups


@pytest.mark.parametrize("before", [0, 3000])
@pytest.mark.parametrize("smiles, sign, sizes", [
    ("NC(=[NH2+])c1ccccc1", "+", [2]), ("NC(=[NH2+])N", "+", [3]), ("C[NH3+]", "+", [1]),
    ("CC(=O)[O-]", "-", [2]), ("COP(=O)([O-])[O-]", "-", [3]), ("CS(=O)(=O)[O-]", "-", [3]),
    ("COP(=O)([O-])OC", "-", [2]), ("COP(=O)([O-])O", "-", [2]),
    ("COP(=O)([O-])OP(=O)([O-])[O-]", "-", [2, 3]), ("COP(=O)(O)O", "-", [])])
def test_each_group_once(before, smiles, sign, sizes) -> None:
    Chem = pytest.importorskip("rdkit.Chem")
    from fastmdxplora.analysis.ligand_chemistry import ResolvedChemistry

    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    n = mol.GetNumAtoms()
    chemistry = ResolvedChemistry(mol=mol, source="supplied", detail="test", resname="LIG",
                                  n_atoms=n)
    positive, negative = ligand_charged_groups(chemistry, range(before, before + n))
    mine, other = (positive, negative) if sign == "+" else (negative, positive)
    assert other == [] and sorted(map(len, mine)) == sizes
    assert all(before <= i < before + n for group in mine for i in group)
