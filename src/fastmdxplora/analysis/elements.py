"""The elements of a file that gives none, read from the atoms' names.

A GRO file has no elements, and a PDB file may leave its column empty. MDTraj
then takes the first letter of the name: a chlorine is carbon, a bromine boron,
sodium nitrogen, and magnesium has neither an element nor a mass. A ligand lost
its halogen bonds, and what holds the ions a part of its mass, with no word.

A file's own elements are never touched: the CA of one is as it says.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

__all__ = ["elements_are_guessed", "name_the_elements"]

#: An ion by its atom's or its residue's name, as the Protein Data Bank, AMBER,
#: GROMACS and CHARMM (SOD, CLA, POT, CAL) write it.
_IONS = {
    "NA": "Na", "SOD": "Na", "CL": "Cl", "CLA": "Cl", "K": "K", "POT": "K",
    "MG": "Mg", "CA": "Ca", "CAL": "Ca", "ZN": "Zn", "MN": "Mn", "FE": "Fe",
    "CU": "Cu", "NI": "Ni", "CO": "Co", "CD": "Cd", "BR": "Br", "RB": "Rb", "RUB": "Rb",
    "CS": "Cs", "CES": "Cs", "LI": "Li", "LIT": "Li", "BA": "Ba", "BAR": "Ba", "SR": "Sr",
    "AL": "Al", "AG": "Ag", "HG": "Hg", "PB": "Pb", "IOD": "I", "I": "I", "F": "F",
}
#: Chlorine and bromine in a molecule: CL1, BR, CL2', and PRODRG's CLAA. A name
#: such as CLA is a carbon's as often.
_HALOGEN = re.compile(r"(CL|BR)(\d*['*]*|A[A-Z])")
#: Residues that say no more than that the atom is an ion: GROMACS's and AMBER's.
_ANY_ION = frozenset({"ION", "IM", "IP", "CIO"})
#: A metal in a heme or a chlorophyll. FE is a fluorine beside FD.
_METALS = {"FE": "Fe", "MG": "Mg", "ZN": "Zn", "MN": "Mn"}


def elements_are_guessed(path: str | Path) -> bool:
    """Whether the elements of a topology read from ``path`` are MDTraj's guess."""
    suffix = Path(path).suffix.lower()
    if suffix == ".gro":
        return True
    if suffix not in (".pdb", ".ent"):
        return False
    with open(path, encoding="utf-8", errors="replace") as held:
        for line in held:
            if line.startswith("ENDMDL"):
                break
            if line.startswith(("ATOM", "HETATM")) and line[76:78].strip().isalpha():
                return False  # Digits there are a line's number, of the older layout.
    return True


def name_the_elements(topology: Any) -> int:
    """Give the atoms whose names say more than their first letter the element
    that they name, in place. How many."""
    from mdtraj.core import element

    changed = 0
    for residue in topology.residues:
        if residue.is_water:
            continue
        atoms = list(residue.atoms)
        # FE1 to FE4 and S1 to S4; FE1 elsewhere is as likely a fluorine.
        cluster = all(re.fullmatch(r"(FE|S)\d", atom.name.upper()) for atom in atoms)
        for atom in atoms:
            name, symbol = atom.name.strip().upper(), None
            if len(atoms) == 1:
                ion = re.sub(r"[\d+-]+$", "", residue.name.strip().upper())
                symbol = _IONS.get(ion) or (
                    _IONS.get(re.sub(r"[\d+-]+$", "", name)) if ion in _ANY_ION else None)
            elif name == "SE" and residue.name in ("MSE", "SEC", "CSE"):
                symbol = "Se"
            elif residue.is_protein or residue.is_nucleic:
                continue
            elif found := _HALOGEN.fullmatch(name):
                symbol = found.group(1).capitalize()
            elif cluster and name.startswith("FE"):
                symbol = "Fe"
            elif name in _METALS and not any(a.name.upper() == "FD" for a in atoms):
                symbol = _METALS[name]
            if symbol and getattr(atom.element, "symbol", None) != symbol:
                atom.element = element.get_by_symbol(symbol)
                changed += 1
    return changed
