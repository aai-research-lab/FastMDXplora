"""The bonds of a protein whose residues are named as a force field names them.

MDTraj bonds a residue read from a PDB or a GRO file by a template of its name,
and its templates are of the Protein Data Bank's names. GROMACS writes HISD,
HISE and CYS2 for ordinary histidines and disulfides, AMBER ASH, GLH and LYN:
such a residue was counted as protein and had no bonds, so its hydrogens could
not donate a hydrogen bond, its torsions and its N-H were left out, and its
hydrogens' surface was of no class. With no word: 14.7 hydrogen bonds for 17.0.

Where a file does not say where one chain ends and the next begins, MDTraj also
bonds the end of one to the start of the other.

Only what is missing is added. A topology whose residues have their bonds (one
prepared here, a PRMTOP, a PSF) is left as it is, and so is a bond between two
atoms that are as near as one.
"""

from __future__ import annotations

from typing import Any

from fastmdxplora.protein_names import standard_name
from fastmdxplora.utils.logging import get_logger

logger = get_logger("analysis.connectivity")

__all__ = ["complete_protein_bonds", "has_polar_hydrogens", "ends_a_chain", "split_at_chain_ends"]

#: The two oxygens of a chain's last carboxylate, as each program names them:
#: the Protein Data Bank and AMBER (O, OXT), CHARMM (OT1, OT2), GROMACS (OC1,
#: OC2, or O1 and O2).
_LAST_OXYGENS = frozenset({"OXT", "OT1", "OT2", "OC1", "OC2", "O1", "O2"})
#: Caps, by the end of the chain they close.
_FIRST_CAPS = frozenset({"ACE"})
_LAST_CAPS = frozenset({"NME", "NMA", "NHE", "NH2"})
#: A bond between carbon and nitrogen is 0.13 nm; two chains' ends are further.
_NOT_BONDED_NM = 0.25
#: Atoms other programs name otherwise than the template: isoleucine's delta
#: carbon, and the oxygens above.
_OTHERWISE = {"CD": "CD1"}


def _templates() -> dict[str, list[tuple[str, str]]]:
    """MDTraj's own templates, read once by its own reader."""
    import mdtraj as md

    if not md.Topology._standardBonds:
        md.Topology().create_standard_bonds()
    return md.Topology._standardBonds


def _is_hydrogen(atom: Any) -> bool:
    return getattr(atom.element, "symbol", "") == "H"


def _heavy_of(hydrogen: str, heavy: dict[str, Any]) -> Any:
    """The atom a hydrogen is bonded to, by its name: HB2 to CB, HG11 to CG1,
    HD1 to a histidine's ND1; H, HN, H2 and the like to N."""
    after = hydrogen.lstrip("0123456789").removeprefix("H")
    if not after or after.isdigit() or after[0] in "NT":
        return heavy.get("N")
    found, length = None, 0
    for name, atom in heavy.items():
        place = name[1:]
        if place and after.startswith(place) and len(place) > length:
            found, length = atom, len(place)
    return found


def ends_a_chain(residue: Any, following: Any) -> bool:
    """Whether ``residue`` closes its chain though ``following`` comes after it
    in the file's: by the second oxygen of its carboxylate, a cap, or the
    charged amine or the cap that opens the next."""
    if residue.name in _LAST_CAPS or following.name in _FIRST_CAPS:
        return True
    if following.name in _LAST_CAPS:
        # A methylamide's three hydrogens are named as an amine's.
        return False
    names = {atom.name for atom in residue.atoms}
    if "C" in names and (names & {"OXT", "OT2", "OC2"} or {"O1", "O2"} <= names):
        return True
    if standard_name(following.name) is None:
        return False
    opens = {atom.name for atom in following.atoms if _is_hydrogen(atom)}
    if standard_name(following.name) == "PRO" and {"H2", "H3"} <= opens:
        return True
    return bool({"H1", "H2", "H3"} <= opens or {"H", "H2", "H3"} <= opens
                or {"HT1", "HT2", "HT3"} <= opens or {"1H", "2H", "3H"} <= opens)


def _apart(xyz: Any, box: Any, one: int, other: int) -> float:
    import numpy as np

    vector = xyz[one].astype(float) - xyz[other].astype(float)
    if box is not None:
        box = np.asarray(box, float)
        vector = vector - np.rint(vector @ np.linalg.inv(box)) @ box
    return float(np.linalg.norm(vector))


def _by_distance(residue: Any, held: set[int], xyz: Any, box: Any) -> list[tuple[Any, Any]]:
    """The bonds of a residue no template knows (a phosphoserine) that its
    atoms with none have, by how near they are in one frame."""
    import numpy as np

    atoms = list(residue.atoms)
    apart = xyz[[a.index for a in atoms]].astype(float)
    apart = apart[:, None] - apart[None]
    if box is not None:
        box = np.asarray(box, float)
        apart = apart - np.rint(apart @ np.linalg.inv(box)) @ box
    near = np.linalg.norm(apart, axis=2)
    found = []
    for i, one in enumerate(atoms):
        for j in range(i + 1, len(atoms)):
            other = atoms[j]
            if one.index in held and other.index in held:
                continue
            hydrogens = _is_hydrogen(one) + _is_hydrogen(other)
            heavier = {getattr(a.element, "symbol", "") for a in (one, other)} & {"S", "Se"}
            # An S-H is 0.134 nm and an S-S 0.206; an N-H 0.10 and a P-O 0.16.
            limit = ((0.15 if heavier else 0.125) if hydrogens
                     else 0.225 if heavier else 0.2)
            if hydrogens < 2 and near[i, j] < limit:
                found.append((one, other))
    return found


def _called_as_they_are(topology: Any) -> None:
    """Two names that are an ion's or a ligand's as often, read by the atoms: an
    AMBER last alanine cut to three letters (CAL, CHARMM's calcium), and
    GROMACS's methylamide cap (NAC, also N-acetylcysteine)."""
    for residue in topology.residues:
        if residue.name == "CAL" and {"N", "CA", "C"} <= {a.name for a in residue.atoms}:
            residue.name = "CALA"
        elif residue.name == "NAC":
            heavy = sorted(getattr(a.element, "symbol", "") for a in residue.atoms
                           if not _is_hydrogen(a))
            if heavy == ["C", "N"]:
                residue.name = "NME"


def complete_protein_bonds(topology: Any, xyz: Any = None, box: Any = None) -> tuple[int, int]:
    """Give each residue of a protein the bonds that its name kept from it, in
    place, and take out those between two chains. How many of each. ``xyz`` and
    ``box``, one frame's, for the residues that no template knows."""
    _called_as_they_are(topology)
    if topology.n_bonds == 0:
        topology.create_standard_bonds()
    templates = _templates()
    bonded = {frozenset((a.index, b.index)) for a, b in topology.bonds}
    held = {index for pair in bonded for index in pair}
    added: list[tuple[Any, Any]] = []

    def bond(one: Any, other: Any) -> None:
        pair = frozenset((one.index, other.index))
        if len(pair) == 2 and pair not in bonded:
            bonded.add(pair)
            held.update(pair)
            added.append((one, other))

    # Residues whose own bonds the file or MDTraj did not give, before any is made.
    lacking = {residue.index for residue in topology.residues
               if residue.is_protein and residue.n_atoms > 1
               and any(atom.index not in held for atom in residue.atoms)}
    between_chains: set[frozenset[int]] = set()
    for chain in topology.chains:
        residues = list(chain.residues)
        for i, residue in enumerate(residues):
            if not residue.is_protein:
                continue
            atoms = {atom.name: atom for atom in residue.atoms}
            standard = standard_name(residue.name)
            if standard is not None and residue.index in lacking and "O" not in atoms:
                # As MDTraj calls them where it knows the residue: DSSP reads the O.
                for first, second in (("O1", "O2"), ("OC1", "OC2"), ("OT1", "OT2")):
                    if first in atoms and second in atoms:
                        atoms[first].name, atoms[second].name = "O", "OXT"
                atoms = {atom.name: atom for atom in residue.atoms}
            heavy = {name: atom for name, atom in atoms.items() if not _is_hydrogen(atom)}
            if standard is not None and residue.index in lacking:
                called = dict(heavy)
                if standard == "ILE":
                    called.update({_OTHERWISE[name]: atom for name, atom in heavy.items()
                                   if name in _OTHERWISE and _OTHERWISE[name] not in heavy})
                for one, other in templates.get(standard, ()):
                    if one in called and other in called:
                        bond(called[one], called[other])
                if "C" in heavy:
                    for name in _LAST_OXYGENS & set(heavy):
                        bond(heavy["C"], heavy[name])
                for name, atom in atoms.items():
                    if _is_hydrogen(atom) and atom.index not in held:
                        to = _heavy_of(name, heavy)
                        if to is not None:
                            bond(to, atom)
            elif xyz is not None and residue.index in lacking:
                for one, other in _by_distance(residue, set(held), xyz, box):
                    bond(one, other)
            if i == 0 or not residues[i - 1].is_protein:
                continue
            before = {atom.name: atom for atom in residues[i - 1].atoms}
            if "C" in before and "N" in atoms:
                far = None if xyz is None else (
                    _apart(xyz, box, before["C"].index, atoms["N"].index) > _NOT_BONDED_NM)
                if far is not False and ends_a_chain(residues[i - 1], residue) or (
                        # Numbered afresh and nowhere near: a fusion is numbered
                        # so too, and its bond is there.
                        far and residue.resSeq < residues[i - 1].resSeq):
                    between_chains.add(frozenset((before["C"].index, atoms["N"].index)))
                elif lacking & {residue.index, residues[i - 1].index}:
                    bond(before["C"], atoms["N"])
    for one, other in added:
        topology.add_bond(one, other)
    taken = [pair for pair in topology.bonds
             if frozenset((pair[0].index, pair[1].index)) in between_chains]
    if taken:
        topology._bonds = [pair for pair in topology.bonds
                           if frozenset((pair[0].index, pair[1].index)) not in between_chains]
    if added or taken:
        logger.debug("Added %d bonds of residues a force field names its own way, and took out "
                     "%d between two chains.", len(added), len(taken))
    return len(added), len(taken)


def split_at_chain_ends(topology: Any) -> Any:
    """``topology`` with a chain for each chain of the protein, where the file
    gives them as one: where no bond joins a residue to the next. Itself where
    it does not. The atoms keep their places."""
    import mdtraj as md

    joined = {frozenset((a.residue.index, b.residue.index)) for a, b in topology.bonds}

    def apart(one: Any, other: Any) -> bool:
        if frozenset((one.index, other.index)) in joined or not (
                one.is_protein and other.is_protein):
            return False
        return (one.name in _LAST_CAPS or other.name in _FIRST_CAPS
                or (any(a.name == "C" for a in one.atoms)
                    and any(a.name == "N" for a in other.atoms)
                    and other.name not in _LAST_CAPS))

    ends = {residues[i].index for chain in topology.chains if joined
            for residues in [list(chain.residues)] for i in range(len(residues) - 1)
            if apart(residues[i], residues[i + 1])}
    if not ends:
        return topology
    made, atoms = md.Topology(), []
    for chain in topology.chains:
        now = None
        for residue in chain.residues:
            if now is None:
                now = made.add_chain()
            into = made.add_residue(residue.name, now, residue.resSeq, residue.segment_id)
            atoms += [made.add_atom(atom.name, atom.element, into, atom.serial)
                      for atom in residue.atoms]
            if residue.index in ends:
                now = None
    for one, other in topology.bonds:
        made.add_bond(atoms[one.index], atoms[other.index])
    return made


def has_polar_hydrogens(topology: Any, atoms: Any = None, *, water: bool = False) -> bool:
    """Whether a nitrogen or an oxygen among ``atoms`` has a hydrogen, without
    which no hydrogen bond can be counted: 0 is then no count of them. A
    water's count only with ``water``."""
    chosen = None if atoms is None else {int(i) for i in atoms}
    return any(
        _is_hydrogen(hydrogen) and getattr(heavy.element, "symbol", "") in ("N", "O")
        and (chosen is None or hydrogen.index in chosen)
        and (water or not heavy.residue.is_water)
        for pair in topology.bonds for hydrogen, heavy in (pair, pair[::-1]))
