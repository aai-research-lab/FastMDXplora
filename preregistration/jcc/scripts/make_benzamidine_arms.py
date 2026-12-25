#!/usr/bin/env python3
"""The two benzamidine chemistry files the protonation case study compares.

    python make_benzamidine_arms.py [OUT_DIR]

Downloads the ideal coordinates of component BEN from the RCSB chemical
component dictionary and writes:

  BEN_neutral.sdf    the dictionary's own file, unchanged: the neutral amidine
  BEN_amidinium.sdf  the same heavy atoms at the same coordinates, with the
                     imine nitrogen protonated: the amidinium cation, net +1,
                     the state present at pH 7.4 (pKa 11.6)

Both carry the dictionary's heavy-atom order, which is the order of BEN in
3PTB, so the pose can be taken from the structure. Needs RDKit.
"""

import sys
import urllib.request
from pathlib import Path

from rdkit import Chem

URL = "https://files.rcsb.org/ligands/download/BEN_ideal.sdf"


def main(argv):
    out = Path(argv[0] if argv else "ligands").expanduser()
    out.mkdir(parents=True, exist_ok=True)
    ideal = out / "BEN_neutral.sdf"
    with urllib.request.urlopen(URL, timeout=60) as response:
        ideal.write_bytes(response.read())

    neutral = Chem.MolFromMolFile(str(ideal), removeHs=False)
    heavy = Chem.RemoveHs(neutral)
    imine = [a for a in heavy.GetAtoms() if a.GetSymbol() == "N"
             and any(b.GetBondTypeAsDouble() == 2.0 for b in a.GetBonds())]
    if len(imine) != 1:
        raise SystemExit(f"expected one imine nitrogen, found {len(imine)}")
    imine[0].SetFormalCharge(1)
    imine[0].SetNoImplicit(False)
    Chem.SanitizeMol(heavy)
    charged = Chem.AddHs(heavy, addCoords=True)
    charged.SetProp("_Name", "BEN")

    before = neutral.GetConformer().GetPositions()[
        [a.GetIdx() for a in neutral.GetAtoms() if a.GetAtomicNum() > 1]]
    after = charged.GetConformer().GetPositions()[
        [a.GetIdx() for a in charged.GetAtoms() if a.GetAtomicNum() > 1]]
    shift = abs(before - after).max()
    if shift > 1e-6:
        raise SystemExit(f"heavy atoms moved by {shift} A")
    writer = Chem.SDWriter(str(out / "BEN_amidinium.sdf"))
    writer.write(charged)
    writer.close()

    for name, mol in (("BEN_neutral.sdf", neutral), ("BEN_amidinium.sdf", charged)):
        print(f"{out / name}: {Chem.MolToSmiles(Chem.RemoveHs(mol))}, "
              f"{mol.GetNumAtoms()} atoms, net charge "
              f"{sum(a.GetFormalCharge() for a in mol.GetAtoms()):+d}")
    print(f"heavy-atom coordinates unchanged (largest shift {shift:.1e} A)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
