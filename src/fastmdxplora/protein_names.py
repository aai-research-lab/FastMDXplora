"""What MDTraj's `protein` keyword covers, made the whole protein.

MDTraj decides a residue is protein by its name alone, against one set
(`mdtraj.core.residue_names._PROTEIN_RESIDUES`), and that set lacks
residue names the force fields this package prepares with write for
ordinary amino acids: AMBER's disulfide cysteine CYX, its protonated
aspartate ASH, its histidine tautomers HID, HIE and the protonated HSP,
the C-terminal amide caps NHE and NH2, and (MDTraj 1.10) CHARMM's HSD.
GROMACS writes a few more for the same residues.

So on a system with a disulfide, `topology.select("protein")` returned a
protein with every bridged cysteine cut out: trypsin's twelve CYX left the
SASA of 211 residues of 223, with the neighbours of each hole exposed (96.2
against 92.5 nm2), its DSSP changed at 38 residues, its radius of gyration
1.1% large, and the protein side of every ligand-interaction analysis
blind to them. `backbone`, `sidechain` and every other keyword MDTraj
builds on `Residue.is_protein` missed them the same way, so the names are
added to MDTraj's own set rather than to one keyword's expansion: one
definition, which every selection, typed or written in the code, reads.

They are added the moment MDTraj's topology module is imported, by a hook
`fastmdxplora/__init__.py` installs (:func:`recognise_from_the_first_import`),
or at once where MDTraj is already loaded, so a selection gives the same
atoms whatever was imported before it; adding them where the analysis
package happened to be imported gave a restraint on `protein` 8 atoms in
one process and 20 in another. Each name is given its one-letter code
beside it (CYX is C, HIE is H; a cap has none), which `Residue.code` and
`Topology.to_fasta` read and which raised on an unlisted name. One name is
taken out: CAL, which CHARMM and NAMD give a calcium ion. Counted as protein, it
was in the radius of gyration, the surface and the first peak of g(r).

A few names are a residue's of a force field and a ligand's of the Protein Data
Bank as well (TYM, ADE). Whose a residue is, is told by its atoms: `protein` and
`nucleic` ask :func:`is_protein` and :func:`is_nucleotide` here.
"""

from __future__ import annotations

import importlib.abc
import sys
from typing import Any

#: Amino-acid residue names that force fields write and MDTraj does not
#: count as protein, each with its one-letter code (None for a cap):
#: AMBER (CYX, ASH, HID, HIE, HSP; the NHE and NH2 caps), CHARMM (HSD in
#: MDTraj 1.10; ASPP, GLUP) and GROMACS, whose own force fields and those
#: it carries name a residue by its protons (HISD, HISE, HISH, HISA, HISB, HIS1,
#: HIS2, CYS1, CYS2, CYSH, CYSS, LYSH, LYSN, ASPH, GLUH). A residue
#: missing here is left out of `protein`: with two LYSH a radius of gyration
#: read 1.217 nm for 1.265.
VARIANT_CODES: dict[str, str | None] = {
    "CYX": "C", "ASH": "D", "HID": "H", "HIE": "H", "HSP": "H", "HSD": "H",
    "NHE": None, "NH2": None,
    "HISD": "H", "HISE": "H", "HISH": "H", "CYS1": "C", "CYS2": "C",
    "LYSN": "K", "ASPH": "D", "GLUH": "E",
    "HISA": "H", "HISB": "H", "HIS1": "H", "HIS2": "H", "HISP": "H",
    "CYSH": "C", "CYSS": "C", "LYSH": "K", "ARGN": "R",
    "ASPP": "D", "GLUP": "E",
}

_THREE_LETTERS = {
    "A": "ALA", "R": "ARG", "N": "ASN", "D": "ASP", "C": "CYS", "Q": "GLN", "E": "GLU",
    "G": "GLY", "H": "HIS", "I": "ILE", "L": "LEU", "K": "LYS", "M": "MET", "F": "PHE",
    "P": "PRO", "S": "SER", "T": "THR", "W": "TRP", "Y": "TYR", "V": "VAL",
}
# AMBER's names of a chain's first and last residue, as its libraries and
# GROMACS's older copies of them write them: NALA, CGLU.
VARIANT_CODES.update({end + name: code for code, name in _THREE_LETTERS.items()
                      for end in ("N", "C")})
VARIANT_CODES.update({end + name: code for end in ("N", "C") for name, code in (
    ("CYX", "C"), ("HID", "H"), ("HIE", "H"), ("HIP", "H"))})

#: A neutral lysine, a tyrosine's anion and a second glutamine of force
#: fields, which are ligands of the Protein Data Bank as well: a residue of a
#: protein only where it has no heavy atom that such a residue lacks.
BY_ITS_ATOMS = {"LSN": "LYS", "TYM": "TYR", "QLN": "GLN"}
_OF_ANY_RESIDUE = frozenset("N CA C O CB OXT OT1 OT2 OC1 OC2 O1 O2".split())
_HEAVY_ATOMS = {
    "LSN": _OF_ANY_RESIDUE | {"CG", "CD", "CE", "NZ"},
    "TYM": _OF_ANY_RESIDUE | {"CG", "CD1", "CD2", "CE1", "CE2", "CZ", "OH"},
    "QLN": _OF_ANY_RESIDUE | {"CG", "CD", "OE1", "NE2"},
}

#: Nucleotides: MDTraj 1.11's names, AMBER's for the first, the last and one
#: alone among them, with the names that it lacks, CHARMM's (ADE) and AMBER's
#: older ones. MDTraj 1.10 and before know none.
_NUCLEOTIDES = {
    **{first + base + end: base for first in ("", "D", "R") for base in "ACGU"
       for end in ("", "3", "5", "N")},
    **{"DT" + end: "T" for end in ("", "3", "5", "N")},
    "T": "T", "I": "I", "DI": "I", "DAP": "A", "DCP": "C",
    "ADE": "A", "CYT": "C", "GUA": "G", "THY": "T", "URA": "U",
}
#: A base alone is a ligand by these names; MDTraj calls it A on reading a file.
BASES = {"A": "ADE", "C": "CYT", "G": "GUA", "U": "URA", "DA": "ADE", "DC": "CYT",
         "DG": "GUA", "DT": "THY"}

#: The other names MDTraj itself counts, whose residue is one of the twenty.
_ALSO = {"CYM": "CYS", "HIP": "HIS", "HSE": "HIS", "GLH": "GLU", "LYN": "LYS"}

#: Names MDTraj counts as protein that are an ion's: CHARMM's calcium.
NOT_PROTEIN = frozenset({"CAL"})


def standard_name(name: str) -> str | None:
    """Which of the twenty amino acids a residue is, whatever force field named
    it; None for a cap and for any other."""
    name = str(name).strip().upper()
    if name in _ALSO:
        return _ALSO[name]
    if name in BY_ITS_ATOMS:
        return BY_ITS_ATOMS[name]
    code = VARIANT_CODES.get(name)
    if code is not None:
        return _THREE_LETTERS[code]
    return name if name in _THREE_LETTERS.values() else None


def _symbol(atom: Any) -> str:
    return getattr(atom.element, "symbol", "") or ""


def is_protein(residue: Any) -> bool:
    """MDTraj's answer by the name, and by the atoms where a ligand has it too."""
    import mdtraj.core.topology as topology

    if residue.name in topology._PROTEIN_RESIDUES:
        return True
    of = _HEAVY_ATOMS.get(residue.name)
    if of is None:
        return False
    heavy = {atom.name for atom in residue.atoms if _symbol(atom) != "H"}
    return bool(heavy) and heavy <= of


def is_base_alone(residue: Any) -> bool:
    """The atoms of a base (four carbons, two nitrogens or more) and nothing of a
    sugar or a phosphate: a bound adenine."""
    if any("'" in atom.name or "*" in atom.name or atom.name == "P" for atom in residue.atoms):
        return False
    symbols = [_symbol(atom) for atom in residue.atoms]
    return symbols.count("C") >= 4 and symbols.count("N") >= 2


def is_nucleotide(residue: Any) -> bool:
    """A nucleotide by its name and by what it holds: ADE is adenine as well, IN
    and I are ions. CHARMM's names count where the sugar or the phosphate is."""
    name = str(getattr(residue, "name", "")).strip().upper()
    if name not in _NUCLEOTIDES:
        return False
    names = {atom.name for atom in residue.atoms}
    if any("'" in one or "*" in one or one == "P" for one in names):
        return True
    return name not in ("ADE", "CYT", "GUA", "THY", "URA") and name not in names \
        and not is_base_alone(residue)

PROTEIN_VARIANTS: frozenset[str] = frozenset(VARIANT_CODES)

#: The alpha carbons of the protein. `name CA` alone also takes a calcium
#: ion, whose residue and atom PDB and OpenMM both name CA: on 3PTB a
#: rigid protein beside a calcium that moved 1.5 nm read an RMSD of 0.1 nm
#: and an RMSF row for the ion.
ALPHA_CARBONS = "protein and name CA"

_TOPOLOGY = "mdtraj.core.topology"


def recognise_variants() -> None:
    """Add :data:`VARIANT_CODES` to MDTraj's protein residues and codes, and
    have `protein` and `nucleic` ask the atoms where a name does not say.

    Idempotent. `Residue.is_protein` reads `_PROTEIN_RESIDUES` from
    `mdtraj.core.topology`'s namespace at each call, which is where the
    selection language's keywords look, so that name is replaced (and
    `residue_names`' kept in step); `_AMINO_ACID_CODES` is one dict both
    modules hold, extended in place.
    """
    import mdtraj.core.residue_names as names
    import mdtraj.core.topology as topology

    for name, code in VARIANT_CODES.items():
        names._AMINO_ACID_CODES.setdefault(name, code)
    for name, called in BY_ITS_ATOMS.items():
        names._AMINO_ACID_CODES[name] = next(
            code for code, three in _THREE_LETTERS.items() if three == called)
    nucleic = getattr(names, "_NUCLEIC_ACID_CODES", None)
    if nucleic is not None:
        for name, code in _NUCLEOTIDES.items():
            nucleic.setdefault(name, code)
    topology.Residue.is_protein = property(is_protein)
    topology.Residue.is_nucleic = property(is_nucleotide)
    _select_nucleic()
    wanted = (frozenset(topology._PROTEIN_RESIDUES) | PROTEIN_VARIANTS) - NOT_PROTEIN
    if wanted != topology._PROTEIN_RESIDUES:
        topology._PROTEIN_RESIDUES = wanted
    if wanted != names._PROTEIN_RESIDUES:
        names._PROTEIN_RESIDUES = wanted


def _select_nucleic() -> None:
    """Have MDTraj's selections read `nucleic` where they do not: 1.10, which
    Python 3.10 has, takes it for a residue's name and refuses it."""
    import mdtraj.core.selection as selection

    words = selection.SelectionKeyword.keyword_aliases
    if "nucleic" in words:
        return
    for word in ("nucleic", "is_nucleic"):
        words[word] = selection._chain("residue", "is_nucleic")
    # Its grammar is made of the words at its first use.
    selection.parse_selection.is_initialized = False


class _WhenMDTrajLoads(importlib.abc.MetaPathFinder):
    """Recognises the names as soon as MDTraj's topology module has run,
    without importing MDTraj before anything asks for it."""

    def find_spec(self, fullname: str, path: Any, target: Any = None) -> Any:
        if fullname != _TOPOLOGY:
            return None
        for finder in sys.meta_path:
            if finder is self or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(fullname, path, target)
            if spec is not None:
                break
        else:
            return None
        loader = spec.loader
        run = getattr(loader, "exec_module", None)
        if loader is None or run is None:
            return spec

        def exec_module(module: Any) -> None:
            run(module)
            sys.modules[fullname] = module
            recognise_variants()

        loader.exec_module = exec_module  # type: ignore[method-assign]
        _uninstall()
        return spec


_HOOK = _WhenMDTrajLoads()


def _uninstall() -> None:
    try:
        sys.meta_path.remove(_HOOK)
    except ValueError:
        pass


def recognise_from_the_first_import() -> None:
    """At once if MDTraj's topology is loaded; otherwise when it is."""
    if _TOPOLOGY in sys.modules:
        recognise_variants()
    elif _HOOK not in sys.meta_path:
        sys.meta_path.insert(0, _HOOK)
