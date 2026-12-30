"""Decide what to do with the non-standard residues in a structure.

A crystal structure arrives carrying whatever was in the drop: the ligand the
depositors cared about, the buffer that kept the protein soluble, the glycerol
that stopped it freezing, ions, and water. Preparing a system means deciding
which of those to simulate, and getting that decision wrong is not a cosmetic
error. Discarding a bound ligand silently produces an apo trajectory that reads
as holo; retaining a cryoprotectant simulates something nobody intended.

The rule this module follows is that an ambiguity is never resolved by
guessing. Every heterogen is either

* ``SIMULATE``  -- kept, with a defensible reason,
* ``DISCARD``   -- dropped, with a defensible reason, or
* ``STOP``      -- neither, because the structure does not determine the
  answer. Setup halts and tells the user what to decide.

The third outcome is the point. A tool that quietly picks one interpretation
of an ambiguous structure produces results that look fine and are not.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from fastmdxplora.utils.logging import get_logger
from fastmdxplora.refusals import CodedError, StudyError

logger = get_logger("setup.heterogens")


class Action(str, Enum):
    """What preparation should do with a heterogen."""

    SIMULATE = "simulate"
    DISCARD = "discard"
    STOP = "stop"


# Solvent, under every name crystallographers and force fields use for it.
WATER_NAMES = frozenset({"HOH", "WAT", "H2O", "DOD", "TIP", "TIP3", "TIP4", "SOL"})

# Monatomic ions. Whether these matter depends on whether they are coordinated
# by the protein, which is a question about geometry rather than about names,
# so they are resolved separately below.
ION_NAMES = frozenset({
    "NA", "K", "LI", "RB", "CS", "MG", "CA", "SR", "BA", "ZN", "MN", "FE",
    "FE2", "CO", "NI", "CU", "CU1", "CD", "HG", "CL", "BR", "IOD", "F",
})

# Substances added to make crystals grow, freeze, or stay soluble. None of
# these is the subject of anyone's experiment. The list is drawn from the
# components that appear most often across the PDB in that role; it does not
# need to be exhaustive, because anything unrecognised is treated as a ligand
# rather than discarded.
CRYSTALLIZATION_ADDITIVES = frozenset({
    # cryoprotectants and polyols
    "GOL", "EDO", "PGE", "PG4", "1PE", "2PE", "P6G", "PEG", "MPD", "TRD",
    "DMS", "MRD", "BU3", "IPA", "EOH", "ACN",
    # buffers
    "EPE", "MES", "TRS", "BTB", "CAC", "IMD", "BIS", "TAM", "PIN", "HEZ",
    # salts and small counter-ions from the crystallization liquor
    "SO4", "PO4", "NO3", "ACT", "CIT", "FLC", "TLA", "MLA", "MLI", "FMT",
    "OXL", "SCN", "AZI", "PER", "BCT", "CO3",
    # reductants and detergents
    "BME",
    # 2-hydroxyethyl disulfide: the oxidised dimer of BME, which is already
    # here. Present in 181L and many other structures reduced with
    # mercaptoethanol, where it is what the reducing agent became.
    "HED", "DTT", "DTU", "TCE", "LDA", "C8E", "OCT", "BOG", "LMT",
    # miscellaneous handling reagents
    "NH4", "EDT",
})

# Sugars are the one class that cannot be judged by name at all. The same
# N-acetylglucosamine is a glycosylation site in one structure and a spectator
# in another; sucrose and trehalose are usually cryoprotectants but are
# substrates for the enzymes that act on them. Guessing would either delete a
# covalent modification or simulate an antifreeze molecule, so the question is
# handed back.
#: Residues that carry a glycan. N-linked glycans attach to asparagine,
#: O-linked to serine or threonine; a LINK naming one of these identifies the
#: sugar as a glycosylation site rather than a free molecule.
GLYCOSYLATION_RESIDUES = frozenset({"ASN", "SER", "THR", "HYP", "TRP"})

#: How near a sugar's C1 must be to an asparagine's ND2 to be read as the
#: N-glycosidic bond where no LINK record names it, in angstrom. Many
#: depositions leave that LINK out: 1HZH, an IgG1, LINKs every sugar of its
#: two glycans to the next and neither to Asn 314, whose ND2 sits 2.45 and
#: 2.64 A from the first NAG's C1 (the bond is 1.45 A, long at that
#: resolution). A carbon and a nitrogen not bonded come no nearer than
#: about 3.2 A, the sum of their van der Waals radii, so 2.8 A takes in a
#: bond refined long and no contact. Distance alone, and not the N-X-S/T
#: sequon as well: 1HZH numbers past the two residues after Asn 314.
N_GLYCOSIDIC_CUTOFF_A = 2.8

SUGARS = frozenset({
    "NAG", "NDG", "BMA", "MAN", "BGC", "GLC", "GAL", "GLA", "FUC", "FUL",
    "XYP", "XYS", "XYL", "SIA", "NGA", "RIP", "RAM", "ARA", "ARB",
    "SUC", "TRE", "MAL", "LAT", "CBI",
})

# Cofactors and prosthetic groups that need parameters a general small-molecule
# force field does not supply. Most of these do have published parameters:
# CHARMM36 covers heme and NAD/NADH natively, CGenFF and CHARMM-GUI's Ligand
# Reader cover FAD and FMN, and AmberTools' MCPB.py builds bonded models for
# metal centres. What none of them do is apply automatically, because PDB atom
# names do not match the force field templates. So these are real, essential,
# and outside what this pipeline can assign unaided.
UNPARAMETERIZABLE = {
    "HEM": "heme", "HEC": "heme c", "HEB": "heme b", "HAS": "heme as",
    "SRM": "siroheme", "CLA": "chlorophyll a", "CHL": "chlorophyll b",
    "BCL": "bacteriochlorophyll", "PHO": "pheophytin",
    "NAD": "NAD+", "NAI": "NADH", "NAP": "NADP+", "NDP": "NADPH",
    "FAD": "FAD", "FMN": "FMN", "FDA": "dihydro-FAD",
    "SF4": "iron-sulfur cluster", "FES": "iron-sulfur cluster",
    "F3S": "iron-sulfur cluster", "CLF": "iron-sulfur cluster",
    "MOO": "molybdate cofactor", "MGD": "molybdopterin",
    "B12": "cobalamin", "COB": "cobalamin", "CNC": "cobalamin",
    "PQQ": "PQQ", "TPQ": "topaquinone",
}

# Residue codes that mean "this is not identified". No chemical
# definition exists, so nothing downstream can parameterize them.
UNKNOWN_NAMES = frozenset({"UNL", "UNK", "UNX", "LIG", "DRG"})

# Distance below which a metal is taken to be coordinated by the protein
# rather than sitting adventitiously in the solvent, in angstrom. Metal-ligand
# bonds to N, O, and S donors are typically 1.9-2.6 A.
COORDINATION_CUTOFF_A = 2.8

# Occupancies closer than this are treated as indistinguishable, so an
# alternate conformation cannot be resolved by preferring the major one.
OCCUPANCY_TIE_TOLERANCE = 0.10


def _indistinguishable(first: float, second: float) -> bool:
    """Two occupancies too close to prefer one. Compared at the precision a
    PDB writes them: in floating point 0.55 - 0.45 is a hair over 0.10 and
    0.60 - 0.50 a hair under, so one pair resolved and the other tied."""
    return round(abs(float(first) - float(second)), 6) < OCCUPANCY_TIE_TOLERANCE


@dataclass(frozen=True)
class Atom:
    """One ATOM or HETATM record, reduced to what classification needs."""

    name: str
    resname: str
    chain: str
    resseq: int
    icode: str
    altloc: str
    occupancy: float
    element: str
    x: float
    y: float
    z: float

    @property
    def key(self) -> tuple[str, str, int, str]:
        """Identity of the residue this atom belongs to."""
        return (self.resname, self.chain, self.resseq, self.icode)

    @property
    def identity(self) -> tuple[str, str, int, str, str, str]:
        """Which record this is: its residue, its name and its alternate location."""
        return (*self.key, self.name, self.altloc)


def atom_from_record(raw: str) -> Atom:
    """One ATOM or HETATM line, read by the legacy PDB columns.

    Raises ``ValueError`` for a line whose numbers do not parse. Shared, so
    that a structure filtered by what the classifier decided reads each line
    exactly as the classifier did.
    """
    return Atom(
        name=raw[12:16].strip(),
        resname=raw[17:20].strip().upper(),
        chain=raw[21:22].strip(),
        resseq=int(raw[22:26]),
        icode=raw[26:27],
        altloc=raw[16:17],
        occupancy=float(raw[54:60] or 1.0),
        element=(raw[76:78].strip() or raw[12:14].strip()).upper(),
        x=float(raw[30:38]),
        y=float(raw[38:46]),
        z=float(raw[46:54]),
    )


@dataclass(frozen=True)
class Heterogen:
    """One instance of a non-standard residue in the structure."""

    resname: str
    chain: str
    resseq: int
    icode: str
    atoms: tuple[Atom, ...]
    covalent_to: tuple[str, ...] = ()
    #: The residues on the other end of each LINK, as (resname, chain,
    #: resseq, icode): which residue, not only what kind, so a glycan can be
    #: followed from the protein through its sugars.
    linked_to: tuple[tuple, ...] = ()
    #: What the polymer is bonded to it by, read from the distances
    #: (`chain_or_not`).
    place: "Place | None" = None

    @property
    def key(self) -> tuple:
        return (self.resname, self.chain, self.resseq, self.icode)

    @property
    def altlocs(self) -> frozenset[str]:
        return frozenset(a.altloc for a in self.atoms if a.altloc.strip())

    @property
    def occupancy_by_altloc(self) -> dict[str, float]:
        best: dict[str, float] = {}
        for atom in self.atoms:
            code = atom.altloc.strip() or " "
            best[code] = max(best.get(code, 0.0), atom.occupancy)
        return best

    @property
    def label(self) -> str:
        icode = self.icode.strip()
        return f"{self.resname} {self.chain}{self.resseq}{icode}"


@dataclass
class Decision:
    """What to do with one chemical component, and why."""

    resname: str
    action: Action
    reason: str
    instances: tuple[Heterogen, ...] = field(default_factory=tuple)
    #: The refusal's own code, where a STOP is one that has it.
    code: str | None = None

    @property
    def count(self) -> int:
        return len(self.instances)

    @property
    def is_monatomic(self) -> bool:
        """One atom, so there is no chemistry to look up.

        Bond orders, formal charges and aromaticity are what a PDB cannot
        express and what an SDF supplies. A lone ion has none of them: a force
        field carries its parameters directly, and asking somebody to fetch
        `ZN_ideal.sdf` asks for a file describing bonds that do not exist.

        Decided from the structure rather than from a list of names, because
        a list would need every ion anybody simulates and would be wrong for
        whichever was missing.
        """
        if not self.instances:
            return False
        if not all(len(i.atoms) == 1 for i in self.instances):
            return False
        # One atom is not enough on its own: a lone carbon is a ligand
        # somebody wrote badly, not an ion, and treating it as one would keep
        # a broken component silently. The element has to be one that occurs
        # as a monatomic ion, which is what a force field has parameters for.
        return self.resname.strip().upper() in ION_NAMES


class AmbiguousStructureError(CodedError, RuntimeError):
    """The structure does not determine what should be simulated.

    Raised rather than resolved, so that no trajectory is ever produced from
    a guess about what the depositors meant.
    """

    default_code = "setup.structure.undetermined"


def _standard_residues() -> frozenset[str]:
    """Names of polymer residues. The modified ones among them can also be a
    free molecule's (`chain_or_not`)."""
    return _SURELY_POLYMER | _MODIFIED


def _names() -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    amino = (
        "ALA ARG ASN ASP CYS GLN GLU GLY HIS ILE LEU LYS MET PHE PRO SER THR "
        "TRP TYR VAL HID HIE HIP HSD HSE HSP CYX CYM ASH GLH LYN MSE SEC PYL "
        "ACE NME NHE NH2 FOR NMA"
    ).split()
    # Modified residues are polymer, not ligands. Preparation substitutes the
    # standard equivalent, so classifying them here would refuse a structure
    # that is about to be made perfectly ordinary. An oxidised cysteine in a
    # protease is not a bound ligand, and reporting it as a covalent adduct
    # helps nobody.
    modified = (
        "CSO CSD OCS CSS CME CSX SEP TPO PTR HYP PCA MLY M3L KCX ALY "
        "LLP CGU CIR DAL DAR DAS DCY DGL DGN DHI DIL DLE DLY DPN DPR "
        "DSG DSN DTH DTR DTY DVA FME TYS SMC SAH NLE ABA AIB ORN"
    ).split()
    nucleic = (
        "A C G U T I DA DC DG DT DU DI RA RC RG RU "
        "A3 A5 C3 C5 G3 G5 U3 U5 T3 T5 DA3 DA5 DC3 DC5 DG3 DG5 DT3 DT5"
    ).split()
    return frozenset(amino + nucleic), frozenset(modified), frozenset(nucleic)


_SURELY_POLYMER, _MODIFIED, NUCLEIC_NAMES = _names()

#: Covalent radii in angstrom (Cordero et al., Dalton Trans. 2008, 2832); an
#: element not here is taken for a carbon.
_RADII = {"C": 0.76, "N": 0.71, "O": 0.66, "F": 0.57, "P": 1.07, "S": 1.05, "CL": 1.02,
          "SE": 1.20, "BR": 1.20, "I": 1.39, "B": 0.84, "SI": 1.11, "AS": 1.19}
#: Two atoms closer than their radii and this are bonded: C-N within 1.72, C-S
#: within 2.06. A bond of a refined structure is within a tenth of its length;
#: a close contact is longer (1AKE's Ap5A has an oxygen 2.00 from an
#: arginine's nitrogen, and no bond).
_BOND_SLACK_A = 0.25
#: More bonds than this between two residues is one lying over the other, as
#: overlapping copies do, and says nothing of what is bonded.
_BONDS_AT_MOST = 2
#: The longest there is: two iodines.
_LONGEST_A = 2 * 1.39 + _BOND_SLACK_A
#: Closer than any bond: one atom at two locations, or two readings of one.
_OVERLAID_A = 0.9


@dataclass(frozen=True)
class Place:
    """Where a residue stands: whether the polymer's backbone is bonded to it
    before and after, itself or through others like it, and the polymer's
    residues it is bonded to in any other way. ``peptide`` names the standard
    residues of its chain where they are few and other chains hold more."""

    before: bool = False
    after: bool = False
    beside: tuple[tuple, ...] = ()
    peptide: tuple[str, ...] = ()

    @property
    def in_the_chain(self) -> bool:
        return self.before and self.after


def chain_or_not(atoms: list[Atom], ends: list[tuple[str, int]] = (),
                 declared: dict[tuple, str] | None = None,
                 linked: dict[tuple, set[tuple]] | None = None) -> dict[tuple, Place | None]:
    """For each residue, None where it is the polymer's, else its `Place`.

    ``atoms`` in the file's order, without water and ions; ``ends`` the TER
    records, as (chain, how many atoms stood before it); ``declared`` the
    standard parent that a MODRES record gives a residue; ``linked`` the
    residues that LINK records bond.

    A name settles most. The rest is told by bonds, by distance to the
    polymer wherever in the file it is written: some programs write every
    HETATM last. A chromophore stands between two residues, bonded to both. A
    modified residue's name can be a free molecule's as well (SAH, what a
    methyltransferase leaves of its cofactor, or a D amino acid): it is the
    chain's where it is bonded to it, or stands in a gap of it.
    """
    rows: dict[tuple, list[Atom]] = defaultdict(list)
    starts: dict[tuple, int] = {}
    for i, atom in enumerate(atoms):
        rows[atom.key].append(atom)
        starts.setdefault(atom.key, i)
    found: dict[tuple, Place | None] = {key: None for key in rows}
    open_ = {key for key in rows if key[0] not in _SURELY_POLYMER}
    if not open_:
        return found
    bonds = _bonds_of(open_, rows)

    before = {k for k in open_ for mine, other, theirs in bonds[k]
              if other not in open_ and theirs in ("C", "O3'", "O3*")}
    after = {k for k in open_ for mine, other, theirs in bonds[k]
             if other not in open_ and theirs in ("N", "P")}
    joined: dict[tuple, set[tuple]] = {
        k: {other for _mine, other, _theirs in bonds[k] if other in open_} for k in open_}
    for side in (before, after):
        waiting = list(side)
        while waiting:
            for one in joined[waiting.pop()] - side:
                side.add(one)
                waiting.append(one)

    seeds: dict[str, list[tuple[tuple[int, str], int]]] = defaultdict(list)
    for key in rows:
        if key[0] in _SURELY_POLYMER:
            seeds[key[1]].append((key[2:], starts[key]))
    longest = max((len(held) for held in seeds.values()), default=0)
    short = {chain: tuple(key[0] for key in rows if key[1] == chain and key[0] in _SURELY_POLYMER)
             for chain, held in seeds.items() if len(held) <= _A_PEPTIDE < longest}
    for key in open_:
        name, chain, names = key[0], key[1], {a.name for a in rows[key]}
        place = Place(key in before, key in after, tuple(sorted(
            {other for _mine, other, theirs in bonds[key]
             if other not in open_ and theirs not in ("C", "N", "P", "O3'", "O3*")})),
            peptide=short.get(chain, ()))
        parent = (declared or {}).get(key)
        if parent in NUCLEIC_NAMES:
            declared_so = {"C3'", "C4'"} <= names or {"C3*", "C4*"} <= names
        else:
            # A chromophore made of three residues is declared modified too,
            # and is not one residue's worth: it has no backbone of its own.
            declared_so = parent is not None and {"N", "CA", "C"} <= names
        attached = bool(bonds[key]) or any(
            one[0] in _SURELY_POLYMER for one in (linked or {}).get(key, ()))
        if name in _MODIFIED or declared_so:
            if not attached:
                attached = _in_a_gap(key, names, starts[key], seeds[chain],
                                     [at for c, at in ends if c == chain])
            if attached:
                continue
        found[key] = place
    return found


#: A chain of no more standard residues than this, beside a longer one, is a
#: peptide bound to it as far as the advice goes.
_A_PEPTIDE = 10
#: How far past the last residue seen a chain may go on unseen, in residues.
_UNSEEN_AT_MOST = 30


def _in_a_gap(key: tuple, names: set[str], start: int,
              seeds: list[tuple[tuple[int, str], int]], ends: list[int]) -> bool:
    """Whether a modified residue bonded to nothing is a chain's, its
    neighbours not seen, rather than a molecule of its own."""
    if not seeds or key[0] == "SAH":  # a nucleoside, in no chain
        return False
    numbers = [number for number, _start in seeds]
    # A free amino acid has both oxygens of its acid, and a number of its own.
    if "OXT" in names or key[2:] in numbers:
        return False
    if not {"N", "CA", "C"} <= names:
        return True  # part of a residue: a free molecule is seen whole
    if min(numbers) < key[2:] < max(numbers):
        return True
    if any(at <= start for at in ends) and not any(first > start for _n, first in seeds):
        return False
    return (min(numbers)[0] - _UNSEEN_AT_MOST <= key[2]
            <= max(numbers)[0] + _UNSEEN_AT_MOST)


def _bonds_of(some: set[tuple], rows: dict[tuple, list[Atom]]
              ) -> dict[tuple, list[tuple[str, tuple, str]]]:
    """For each of ``some``, its bonds to other residues, by distance: its own
    atom's name, the other residue, and that one's atom's name. Atoms at
    alternate locations of two letters are never there together."""
    cells: dict[tuple[int, int, int], list[Atom]] = defaultdict(list)
    size = _LONGEST_A
    for one in rows.values():
        for atom in one:
            if atom.element not in ("H", "D"):
                cells[int(atom.x // size), int(atom.y // size), int(atom.z // size)].append(atom)
    found: dict[tuple, list[tuple[str, tuple, str]]] = {}
    near = [(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)]
    for key in some:
        bonds: set[tuple[str, tuple, str]] = set()
        overlaid: set[tuple] = set()
        for a in rows[key]:
            if a.element in ("H", "D"):
                continue
            at = int(a.x // size), int(a.y // size), int(a.z // size)
            for step in near:
                for b in cells.get((at[0] + step[0], at[1] + step[1], at[2] + step[2]), ()):
                    # Two names at one number are two readings of one residue.
                    if b.key[1:] == key[1:] or (
                            a.altloc.strip() and b.altloc.strip() and a.altloc != b.altloc):
                        continue
                    apart = math.dist((a.x, a.y, a.z), (b.x, b.y, b.z))
                    if apart <= _OVERLAID_A:
                        overlaid.add(b.key)
                    elif apart < (_RADII.get(a.element, 0.76) + _RADII.get(b.element, 0.76)
                                  + _BOND_SLACK_A):
                        bonds.add((a.name, b.key, b.name))
        many = Counter(other for _mine, other, _theirs in bonds)
        found[key] = [bond for bond in sorted(bonds)
                      if bond[1] not in overlaid and many[bond[1]] <= _BONDS_AT_MOST]
    return found


#: The partner of a LINK record too malformed to name one.
UNNAMED_PARTNER = ("", "", 0, " ")


def parse_structure(pdb_path: str | Path) -> tuple[list[Atom], list[Atom], dict[tuple, set[tuple]]]:
    """Read a PDB file into polymer atoms, heterogen atoms, and covalent links.

    Only the first model is read. An NMR entry holds twenty or more, and
    reading them all counted every heterogen once per model: a zinc became
    twenty zincs, not one ion, and setup asked for an SDF to describe it.
    Every later step prepares the first model too.

    Returns
    -------
    polymer, heterogens, linked
        ``linked`` maps each residue key named in a LINK record to the keys
        of the residues on the other end. The partner is recorded, not merely
        the fact of a link, because a LINK to a monatomic ion means
        coordination while a LINK to an amino acid means covalency, and the
        two demand opposite answers; and which residue it is, so a glycan
        can be followed sugar by sugar from the protein.
    """
    return _read_structure(pdb_path)[:3]


def _read_structure(pdb_path: str | Path) -> tuple[
        list[Atom], list[Atom], dict[tuple, set[tuple]], dict[tuple, Place | None]]:
    """What :func:`parse_structure` gives, and :func:`chain_or_not` of it."""
    return read_lines(Path(pdb_path).read_text(encoding="utf-8", errors="ignore").splitlines(),
                      Path(pdb_path).name)


def read_lines(lines: list[str], called: str = "The structure") -> tuple[
        list[Atom], list[Atom], dict[tuple, set[tuple]], dict[tuple, Place | None]]:
    """:func:`_read_structure`, of a PDB file's lines."""
    everything: list[Atom] = []
    ends_of_chains: list[tuple[str, int]] = []
    declared: dict[tuple, str] = {}
    polymer: list[Atom] = []
    heteroatoms: list[Atom] = []
    linked: dict[tuple, set[tuple]] = defaultdict(set)
    models = 0

    for raw in lines:
        record = raw[:6].strip()

        if record == "MODEL":
            models += 1
            if models > 1:
                logger.info("%s holds more than one model; the first is the "
                            "one read, as it is the one prepared.", called)
                break
            continue
        if record == "ENDMDL":
            # LINK records precede the coordinates, so nothing after the
            # first model is needed.
            break

        if record == "LINK":
            # LINK records name the two partners of a bond by residue. Columns
            # follow the legacy PDB specification. Both ends are read together
            # so each can be told what it is bonded to.
            ends = []
            for start in (17, 47):
                resname = raw[start:start + 3].strip().upper()
                chain = raw[start + 4:start + 5].strip()
                seq = raw[start + 5:start + 9].strip()
                # A LINK record trimmed before its symmetry columns leaves no
                # insertion code, and an absent one is a blank, not a different
                # value. Without this the key never matches the residue it
                # names and the bond is lost without a word.
                icode = raw[start + 9:start + 10] or " "
                if resname and seq.lstrip("-").isdigit():
                    ends.append((resname, chain, int(seq), icode))
            if len(ends) == 2:
                first, second = ends
                linked[first].add(second)
                linked[second].add(first)
            elif len(ends) == 1:
                # A malformed half-record still announces that something is
                # bonded here; record it without a partner name.
                linked[ends[0]].add(UNNAMED_PARTNER)
            continue

        if record == "TER" and everything:
            ends_of_chains.append((raw[21:22].strip() or everything[-1].chain, len(everything)))
            continue
        if record == "MODRES":
            seq = raw[18:22].strip()
            if raw[24:27].strip().upper() in _SURELY_POLYMER and seq.lstrip("-").isdigit():
                declared[raw[12:15].strip().upper(), raw[16:17].strip(), int(seq),
                         raw[22:23] or " "] = raw[24:27].strip().upper()
            continue
        if record not in {"ATOM", "HETATM"}:
            continue

        try:
            atom = atom_from_record(raw)
        except ValueError:
            # A malformed record is not worth failing the whole run over, but
            # it must not be silently treated as absent either.
            logger.debug("skipping unparsable coordinate line: %s", raw[:30])
            continue

        # Modified residues are deposited as HETATM: an oxidised cysteine in
        # a protease is written that way, and requiring an ATOM record meant
        # the list of known polymer residues never applied to any of them.
        # The name settles it, not the record type; where a name can be either
        # a chain's or a free molecule's, what it is bonded to does.
        if atom.resname in WATER_NAMES or atom.resname in ION_NAMES:
            heteroatoms.append(atom)
        else:
            everything.append(atom)

    sides = chain_or_not(everything, ends_of_chains, declared, linked)
    for atom in everything:
        (polymer if sides[atom.key] is None else heteroatoms).append(atom)

    return polymer, heteroatoms, linked, sides


def group_heterogens(
    heteroatoms: list[Atom], linked: dict[tuple, set[tuple]],
    places: dict[tuple, Place | None] | None = None,
) -> list[Heterogen]:
    """Collect heterogen atoms into residue instances."""
    places = places or {}
    grouped: dict[tuple, list[Atom]] = defaultdict(list)
    for atom in heteroatoms:
        grouped[atom.key].append(atom)

    out: list[Heterogen] = []
    for (resname, chain, resseq, icode), atoms in sorted(grouped.items()):
        ends = tuple(sorted(linked.get((resname, chain, resseq, icode), ())))
        partners = tuple(sorted(end[0] for end in ends))
        out.append(
            Heterogen(
                resname=resname,
                chain=chain,
                resseq=resseq,
                icode=icode,
                atoms=_one_position_per_ion(resname, atoms),
                covalent_to=partners,
                linked_to=ends,
                place=places.get((resname, chain, resseq, icode)),
            )
        )
    return out


def _one_position_per_ion(resname: str, atoms: list[Atom]) -> tuple[Atom, ...]:
    """An ion written at alternate locations, as the one atom it is.

    A zinc modelled at locations A and B inside one residue is two records
    for one atom. Counted as two atoms it is not monatomic, and setup would
    ask for a ZN SDF describing bonds that do not exist. The location of
    highest occupancy is taken. Where the two lead by less than the tie
    tolerance the atoms are left as they are, and the classifier stops on
    them as it does for any tie: the first of a tie was taken here, while
    the same tie between two residues stopped.
    """
    if resname not in ION_NAMES or len(atoms) < 2:
        return tuple(atoms)
    codes = [a.altloc.strip() for a in atoms]
    if len({a.name for a in atoms}) != 1 or not all(codes) \
            or len(set(codes)) != len(codes):
        return tuple(atoms)
    ranked = sorted(atoms, key=lambda a: a.occupancy, reverse=True)
    if _indistinguishable(ranked[0].occupancy, ranked[1].occupancy):
        return tuple(atoms)
    chosen = ranked[0]
    logger.info(
        "%s %s%s%s: alternate locations %s of one ion; location %s, at "
        "occupancy %.2f, is the one kept.",
        resname, chosen.chain, chosen.resseq, chosen.icode.strip(),
        " and ".join(codes), chosen.altloc, chosen.occupancy)
    return (chosen,)


def _held_by_link(het: Heterogen) -> tuple[str, ...]:
    """The LINK partners that hold an ion in place: anything but water and
    other ions, which setup removes or places afresh. A partner the record
    was too malformed to name still counts, as it always has."""
    return tuple(partner for partner in het.covalent_to
                 if partner not in WATER_NAMES and partner not in ION_NAMES)


def _min_distance_to_polymer(het: Heterogen, polymer: list[Atom]) -> float:
    """Closest approach to a protein N, O, or S donor atom, in angstrom."""
    donors = [a for a in polymer if a.element in {"N", "O", "S"}]
    if not donors:
        return math.inf
    best = math.inf
    for atom in het.atoms:
        for donor in donors:
            d = math.dist((atom.x, atom.y, atom.z), (donor.x, donor.y, donor.z))
            if d < best:
                best = d
                if best < 1.0:  # already unambiguous
                    return best
    return best



#: Two ions closer than this are alternate positions for one site rather than
#: two sites: even the shortest metal-metal contacts in real structures are
#: longer, and anything this close cannot be simultaneously occupied.
SAME_SITE_CUTOFF_A = 1.5


def _shared_sites(instances: list[Heterogen]) -> list[list[Heterogen]]:
    """Copies of one component that share a site, one list per site.

    Two copies within SAME_SITE_CUTOFF_A share a site, and so do copies
    joined through a chain of such pairs. Copies that are not joined are
    separate sites and separate questions: two split zincs 20 A apart are
    two ions, each with its own alternate positions, not four positions for
    one. Only sites holding more than one copy are returned, in file order.
    """
    def close(first: Heterogen, second: Heterogen) -> bool:
        return any(
            math.dist((a.x, a.y, a.z), (b.x, b.y, b.z)) < SAME_SITE_CUTOFF_A
            for a in first.atoms for b in second.atoms
        )

    sites: list[list[Heterogen]] = []
    placed: set[int] = set()
    for start in range(len(instances)):
        if start in placed:
            continue
        placed.add(start)
        site, frontier = [start], [start]
        while frontier:
            here = frontier.pop()
            for other in range(len(instances)):
                if other not in placed and close(instances[here], instances[other]):
                    placed.add(other)
                    site.append(other)
                    frontier.append(other)
        if len(site) > 1:
            sites.append([instances[i] for i in sorted(site)])
    return sites


def _occupancy(het: Heterogen) -> float:
    """A copy's occupancy, the highest of its atoms'."""
    return max((a.occupancy for a in het.atoms), default=0.0)


def _resolve_by_occupancy(site: list[Heterogen]) -> tuple[Heterogen | None, str]:
    """The copy a shared site keeps and why, or None where occupancy ties."""
    ranked = sorted(site, key=_occupancy, reverse=True)
    best, runner_up = _occupancy(ranked[0]), _occupancy(ranked[1])
    if _indistinguishable(best, runner_up):
        return None, ", ".join(f"{_occupancy(h):.2f}" for h in ranked)
    others = ", ".join(f"{h.label} at {_occupancy(h):.2f}" for h in ranked[1:])
    return ranked[0], (
        f"{ranked[0].label} at occupancy {best:.2f} kept over {others}; "
        "they occupy one site."
    )


def _altloc_decision(het: Heterogen) -> tuple[bool, str]:
    """Whether alternate conformations can be resolved by occupancy.

    Returns ``(resolved, explanation)``. Two conformations at equal occupancy
    carry no information about which the depositors considered real, so that
    case is not resolved.
    """
    codes = het.altlocs
    if len(codes) <= 1:
        return True, ""
    occupancies = het.occupancy_by_altloc
    ranked = sorted(occupancies.items(), key=lambda kv: kv[1], reverse=True)
    (top_code, top_occ), (next_code, next_occ) = ranked[0], ranked[1]
    if _indistinguishable(top_occ, next_occ):
        return False, (
            f"alternate conformations {top_code} and {next_code} have "
            f"indistinguishable occupancies ({top_occ:.2f} and {next_occ:.2f})"
        )
    return True, f"conformation {top_code} at occupancy {top_occ:.2f}"


def classify(
    heterogens: list[Heterogen],
    polymer: list[Atom],
    *,
    keep_water: bool = False,
) -> list[Decision]:
    """Decide the fate of every heterogen, refusing to guess.

    Components are grouped by name, because the decision is chemical rather
    than positional, except for metals where coordination is judged per
    instance.
    """
    by_name: dict[str, list[Heterogen]] = defaultdict(list)
    for het in heterogens:
        by_name[het.resname].append(het)

    decisions: list[Decision] = []
    glycan = _glycan_residues(heterogens, polymer)
    for resname, instances in sorted(by_name.items()):
        decisions.append(
            _classify_one(resname, instances, polymer, keep_water,
                          glycan=glycan)
        )
    return decisions


def _glycan_residues(
    heterogens: list[Heterogen], polymer: list[Atom] = ()
) -> dict[tuple, str]:
    """Each sugar that is part of a glycan, and the residue the glycan is on.

    An N-glycan is a chain: only its first sugar is bonded to the protein and
    the rest hang off each other. So the glycan is followed from each sugar
    LINKed to an asparagine, serine, threonine, hydroxyproline or tryptophan,
    sugar to sugar through their own LINK records. A sugar not reached that
    way is not part of a glycan, whatever its name and whatever else in the
    structure is glycosylated: a free NAG beside a glycosylated asparagine,
    or a lactose bonded only to itself, is a free sugar.

    A sugar with no such LINK whose C1 is bonded to an asparagine's ND2 by
    distance (`N_GLYCOSIDIC_CUTOFF_A`) is the first sugar of an N-glycan
    too, and is said to be one by distance. An amide nitrogen carries one
    sugar: an ND2 a LINK bonds to a sugar already takes none by distance,
    and of two sugars near one ND2 only the one whose C1 is nearer is its
    glycan. The other is not a second glycan on that asparagine; reached by
    no other way, it is a free sugar and asked about.
    """
    sugars = {het.key: het for het in heterogens if het.resname in SUGARS}
    linked = {(end[1], end[2], end[3].strip()) for het in sugars.values()
              for end in het.linked_to if end[0] == "ASN"}
    amides = [a for a in polymer if a.resname == "ASN" and a.name == "ND2"
              and (a.chain, a.resseq, a.icode.strip()) not in linked]
    carried: dict[tuple, str] = {}
    queue: list[tuple] = []
    unlinked: list[tuple] = []
    for key, het in sorted(sugars.items()):
        sites = sorted(f"{end[0]} {end[1]}{end[2]}{end[3].strip()}"
                       for end in het.linked_to if end[0] in GLYCOSYLATION_RESIDUES)
        if sites:
            carried[key] = sites[0]
            queue.append(key)
        else:
            unlinked.append(key)
    # Paired by distance once, nearest first: each sugar and each ND2 has at
    # most one partner. Each sugar was given its nearest ND2 on its own, so
    # two sugars near one ND2 were both read as glycans on it.
    pairs = sorted(
        (math.dist((c1.x, c1.y, c1.z), (n.x, n.y, n.z)), key, index)
        for key in unlinked for c1 in sugars[key].atoms if c1.name == "C1"
        for index, n in enumerate(amides))
    taken: set[int] = set()
    for distance, key, index in pairs:
        if distance > N_GLYCOSIDIC_CUTOFF_A:
            break
        if key in carried or index in taken:
            continue
        n = amides[index]
        taken.add(index)
        carried[key] = (f"ASN {n.chain}{n.resseq}{n.icode.strip()} (bonded by "
                        f"distance, {distance:.2f} A; no LINK record names it)")
        queue.append(key)
    while queue:
        key = queue.pop(0)
        for end in sugars[key].linked_to:
            if end in sugars and end not in carried:
                carried[end] = carried[key]
                queue.append(end)
    return carried


#: What to do about a residue of a chain that nothing here can prepare.
_IN_THE_CHAIN = (
    "Keep it (`setup.keep_heterogens: true`) with a force field that has parameters for it, "
    "named as its own files (`setup.force_field`), or take it out of the structure yourself "
    "and say so in the paper")


def _classify_one(
    resname: str,
    instances: list[Heterogen],
    polymer: list[Atom],
    keep_water: bool,
    *,
    glycan: dict[tuple, str] | None = None,
) -> Decision:
    pack = tuple(instances)

    if resname in WATER_NAMES:
        if keep_water:
            return Decision(resname, Action.SIMULATE, "crystallographic water retained on request", pack)
        return Decision(resname, Action.DISCARD, "solvent; the system is re-solvated", pack)

    if resname in ION_NAMES:
        # Two ions of one element sitting almost on top of each other are
        # alternate positions for a single site, not two sites: partially
        # occupied metals on a symmetry axis are ordinary in the PDB. Keeping
        # both puts two atoms within bonding distance, which the force field
        # rejects, and would be wrong even if it did not. Each site is decided
        # by its own copies, and keeps exactly the one it chose.
        # An ion written at two locations of one residue that tie: kept as
        # both by _one_position_per_ion, and a question like any other tie.
        within = [f"{h.label}: {explanation}" for h in instances
                  if len(h.altlocs) > 1
                  for resolved, explanation in [_altloc_decision(h)] if not resolved]
        if within:
            return Decision(
                resname,
                Action.STOP,
                f"{'; '.join(within)}, so they are two readings of one ion and "
                "the structure does not say which is real. Choose one",
                pack,
            )
        tied: list[str] = []
        superseded: list[Heterogen] = []
        explanations: list[str] = []
        for site in _shared_sites(instances):
            kept, explanation = _resolve_by_occupancy(site)
            if kept is None:
                tied.append(
                    f"{len(site)} copies occupy the same site "
                    f"({', '.join(h.label for h in site)}) at "
                    f"indistinguishable occupancy ({explanation})"
                )
                continue
            superseded.extend(h for h in site if h is not kept)
            explanations.append(explanation)
        if tied:
            return Decision(
                resname,
                Action.STOP,
                f"{'; '.join(tied)}, so they are alternate positions for one "
                "ion and the structure does not say which is real. Choose one"
                + (" in each site" if len(tied) > 1 else ""),
                pack,
            )
        if superseded:
            instances = [h for h in instances if h not in superseded]
            pack = tuple(instances)
            for explanation in explanations:
                logger.info("%s: %s", resname, explanation)

        # A LINK record naming a monatomic ion describes coordination, not a
        # covalent bond: the legacy PDB format uses one record type for both,
        # and only mmCIF distinguishes them (struct_conn.conn_type_id is
        # "metalc" for a metal and "covale" for a covalent bond). Reading
        # every LINK as covalent made every metalloprotein refuse, which is
        # most of the zinc, iron, magnesium, and calcium structures in the
        # PDB. The geometric test below is the one that answers the question.
        # A LINK counts only to something that stays in the system: a water
        # or another ion is removed or placed again, so an ion LINKed to
        # nothing else was kept "coordinated by the protein" 30 A from it.
        linked = [h for h in instances if _held_by_link(h)]
        coordinated = [
            h for h in instances
            if _held_by_link(h)
            or _min_distance_to_polymer(h, polymer) <= COORDINATION_CUTOFF_A
        ]
        # An ion is one atom. A copy of an ion's name holding several atoms
        # is not one ion, and kept as it stands it matched no force field
        # template; from a local file it was sent for chemistry that only a
        # PDB entry can supply. Which ions its atoms are is not the
        # structure's to say, so a copy that would be kept is a question.
        crowded = [h for h in coordinated if len(h.atoms) > 1]
        if crowded:
            said = "; ".join(
                f"{h.label} holds {len(h.atoms)} atoms "
                f"({', '.join(a.name for a in h.atoms)})" for h in crowded)
            return Decision(
                resname,
                Action.STOP,
                f"{said}, and an ion is one atom, so the structure does not "
                "say which ions these are. Give each ion a residue of its "
                "own, or, for a molecule that is not an ion, a residue name "
                "of its own and its chemistry as a ligand file",
                pack,
            )
        if coordinated and len(coordinated) == len(instances):
            partners = sorted({p for h in linked for p in _held_by_link(h)})
            by = ("by the protein" if not partners or all(
                p in _standard_residues() for p in partners) else "")
            how = (f"named in a LINK record to {', '.join(p or '?' for p in partners)}"
                   if linked else f"within {COORDINATION_CUTOFF_A} A")
            return Decision(resname, Action.SIMULATE,
                            f"coordinated {by} ({how})".replace("  ", " "), pack)
        if not coordinated:
            return Decision(resname, Action.DISCARD,
                            "not coordinated by the protein; from the "
                            "crystallization liquor", pack)
        return Decision(
            resname,
            Action.STOP,
            f"{len(coordinated)} of {len(instances)} copies are coordinated by the "
            "protein and the rest are not, so keeping or dropping the component as "
            "a whole would be wrong either way. Select the copies explicitly",
            pack,
        )

    # Checked before the covalent rule: a haem is bonded to its protein, and
    # being told it is "a covalent adduct" is true but useless. What the user
    # needs to know is that it is a haem and needs haem parameters.
    if resname in UNPARAMETERIZABLE:
        return Decision(
            resname,
            Action.STOP,
            f"{UNPARAMETERIZABLE[resname]} needs dedicated parameters that are "
            "not assigned automatically. Parameters exist for most cofactors "
            "(CHARMM36 covers heme and NAD/NADH; CGenFF and CHARMM-GUI's Ligand "
            "Reader cover FAD and FMN; AmberTools' MCPB.py builds metal-centre "
            "models), but they must be supplied deliberately. Provide them, or "
            "exclude this component",
            pack,
        )

    if resname in SUGARS:
        # The three readings of a sugar are not equally uncertain. A LINK
        # record to an asparagine, serine or threonine says this one is a
        # glycosylation site: that is the structure answering the question, not
        # withholding it. What follows is settled rather than guessed -- the
        # glycan is a covalent modification, carbohydrate parameters are
        # required to simulate it, and none of the force fields here supply
        # them -- the AMBER14 bundle carries protein, nucleic acid and lipid
        # templates and no sugar ones -- so the protein is prepared without
        # it. Deglycosylating is the ordinary
        # choice and what a protein-only force field can represent; refusing
        # instead would stop every glycoprotein over a question the deposition
        # already answered.
        # Copy by copy: one NAG on an asparagine says nothing about another
        # NAG in the active site.
        glycan = glycan or {}
        on = [h for h in instances if h.key in glycan]
        free = [h for h in instances if h.key not in glycan]
        attached = sorted({glycan[h.key] for h in on})
        if on and free:
            return Decision(
                resname,
                Action.STOP,
                f"{', '.join(h.label for h in on)} "
                f"{'is' if len(on) == 1 else 'are'} part of a glycan on "
                f"{', '.join(attached)}, and {', '.join(h.label for h in free)} "
                f"{'is' if len(free) == 1 else 'are'} bonded to no glycosylated "
                "residue, so a free sugar that can be a substrate or a "
                "cryoprotectant. The glycan is prepared without; state the "
                "intent for the free copies: keep them with --setup-ligand "
                "and carbohydrate parameters, or exclude the component with "
                "--setup-heterogens drop",
                pack,
            )
        if on:
            return Decision(
                resname,
                Action.DISCARD,
                f"a glycan, attached to {', '.join(attached)}. The protein is "
                "prepared without it: simulating a glycan needs carbohydrate "
                "parameters (GLYCAM, or the CHARMM36 carbohydrate files) that "
                "this pipeline does not assign. Supply them with --setup-ligand "
                "to keep it",
                pack,
            )

        # Unattached, the question stands: a free sugar in a pocket is a
        # substrate, and the same sugar on the surface is a cryoprotectant.
        return Decision(
            resname,
            Action.STOP,
            "a free sugar, attached to nothing, can be a substrate or a "
            "cryoprotectant, and the structure does not say which. Simulating "
            "it as a substrate needs carbohydrate parameters (GLYCAM, or the "
            "CHARMM36 carbohydrate files) rather than a small-molecule force "
            "field. State the intent: keep it with --setup-ligand and suitable "
            "parameters, or exclude it with --setup-heterogens drop",
            pack,
        )

    within = [h for h in instances if h.place is not None and h.place.in_the_chain]
    if within:
        return Decision(
            resname,
            Action.STOP,
            f"{', '.join(h.label for h in within)} "
            f"{'is' if len(within) == 1 else 'are'} part of the chain, bonded to the residues "
            "before and after, so not a ligand: given as one, it would leave a hole in the "
            f"chain. No standard residue is known to put in its place. {_IN_THE_CHAIN}",
            pack,
            code="setup.structure.residue_unreplaceable",
        )

    # A LINK to a monatomic ion is coordination, not covalency -- the same rule
    # the ion branch above applies, seen from the other end. Both partners of a
    # LINK are recorded, so a nucleotide chelating a magnesium was marked linked
    # and refused as a covalent adduct: 5P21 (Ras with GppNHp and Mg) and 1ATP
    # (protein kinase A with ATP and Mn) are the canonical cases, and neither
    # ligand is bonded to anything. Only a partner that is not an ion makes the
    # component part of the macromolecule.
    covalent = [
        h for h in instances
        if any(partner not in ION_NAMES for partner in h.covalent_to)
    ]
    if covalent:
        bonded_to = sorted({
            partner
            for h in covalent
            for partner in h.covalent_to
            if partner and partner not in ION_NAMES
        })
        attachment = f" to {', '.join(bonded_to)}" if bonded_to else ""
        return Decision(
            resname,
            Action.STOP,
            f"covalently bonded{attachment} ({', '.join(h.label for h in covalent)}). "
            "A covalent adduct is part of the macromolecule and cannot be treated "
            "as a free ligand; prepare it with a force field that describes the "
            "linkage, or remove it deliberately",
            pack,
        )

    if resname in UNKNOWN_NAMES:
        return Decision(
            resname,
            Action.STOP,
            "the structure does not say what this molecule is, so it cannot be "
            "parameterized. Supply it explicitly with --setup-ligand, or exclude it",
            pack,
        )

    if resname in CRYSTALLIZATION_ADDITIVES:
        return Decision(resname, Action.DISCARD, "crystallization additive", pack)

    beside = [h for h in instances if h.place is not None
              and (h.place.before or h.place.after or h.place.beside)]
    if beside:
        to = sorted({f"{o[0]} {o[1]}{o[2]}{o[3].strip()}" for h in beside for o in h.place.beside})
        chain, peptide = beside[0].chain, beside[0].place.peptide
        advice = (
            f"With {', '.join(dict.fromkeys(peptide))} of chain {chain} it is one molecule: take "
            f"all of chain {chain} out of the structure, and to simulate the molecule give it "
            "whole as one ligand file"
            if peptide and not to else
            "A covalent adduct is part of the macromolecule and cannot be treated as a free "
            "ligand; prepare it with a force field that describes the linkage, or remove it "
            "deliberately")
        return Decision(
            resname,
            Action.STOP,
            f"bonded to {', '.join(to) if to else f'an end of chain {chain}'} "
            f"({', '.join(h.label for h in beside)}; read from the distance, a "
            f"bond's length, as no LINK record says so). {advice}",
            pack,
        )

    unresolved = []
    for het in instances:
        resolved, explanation = _altloc_decision(het)
        if not resolved:
            unresolved.append(f"{het.label}: {explanation}")
    if unresolved:
        return Decision(
            resname,
            Action.STOP,
            "alternate conformations cannot be ranked by occupancy "
            f"({'; '.join(unresolved)}). Choose one before simulating",
            pack,
        )

    return Decision(resname, Action.SIMULATE, "treated as a ligand of interest", pack)


def summarize(decisions: list[Decision]) -> str:
    """A short, readable account of every decision, for the log and manifest."""
    lines = []
    for d in sorted(decisions, key=lambda x: (x.action.value, x.resname)):
        copies = f" x{d.count}" if d.count > 1 else ""
        lines.append(f"  {d.action.value:8} {d.resname}{copies}: {d.reason}")
    return "\n".join(lines)


def resolve(
    pdb_path: str | Path, *, keep_water: bool = False
) -> list[Decision]:
    """Inventory a structure and decide what to simulate.

    Raises
    ------
    AmbiguousStructureError
        If any component's fate is not determined by the structure. The
        message names every such component and what must be decided.
    """
    decisions = decide(pdb_path, keep_water=keep_water)
    refuse_undetermined(decisions)
    return decisions


def decide(pdb_path: str | Path, *, keep_water: bool = False) -> list[Decision]:
    """Every component's decision, those that STOP included, refusing nothing.

    For a caller that takes only some decisions from here: with a ligand's
    chemistry supplied as a file, setup decides the ions by these rules and
    leaves the other components as it always has, so only the ions' STOP
    is passed to `refuse_undetermined`.
    """
    polymer, heteroatoms, linked, sides = _read_structure(pdb_path)
    heterogens = group_heterogens(heteroatoms, linked, sides)
    return classify(heterogens, polymer, keep_water=keep_water)


def refuse_undetermined(decisions: list[Decision]) -> None:
    """Refuse if any of these decisions is STOP, naming each one."""
    blocking = [d for d in decisions if d.action is Action.STOP]
    if blocking and all(d.code for d in blocking):
        said = " ".join(d.reason.replace(_IN_THE_CHAIN, "").strip() for d in blocking)
        raise StudyError(
            f"{said}\n\n{_IN_THE_CHAIN}. Nothing has been simulated.", code=blocking[0].code,
            residues=[h.label for d in blocking for h in d.instances], step=f"{_IN_THE_CHAIN}.")
    if blocking:
        detail = "\n".join(f"  - {d.resname}: {d.reason}" for d in blocking)
        raise AmbiguousStructureError(
            "This structure does not determine what should be simulated:\n"
            f"{detail}\n"
            "Nothing has been simulated. Resolve each item above, either by "
            "editing the input structure or by stating your intent with "
            "--setup-ligand and --setup-keep-heterogens."
        )
