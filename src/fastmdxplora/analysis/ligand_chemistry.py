"""How the ligand's chemistry was known, and what that supports.

Deciding whether a nitrogen donates a hydrogen bond, whether a ring is
aromatic, whether a group carries a charge -- none of that is in a trajectory.
It is chemistry, and a trajectory carries coordinates.

Other tools perceive it from the coordinates every time, because they accept
arbitrary PDB files and have nothing else to go on. This software often has
something else: setup resolves the ligand's chemistry from the Chemical
Component Dictionary and determines its protonation against the pocket, then
writes it to ``setup/ligands/<resname>.sdf``. A ligand file given to setup is
kept there too, under its own name, and simulated as it is. Setup records
which file each ligand came from, and that file is the one read here: its
chemistry is not a guess, though only the first kind had its protonation
decided for the pH.

A file's atoms are matched to the trajectory's by their bonds, not by their
position in the file. An SDF that lists the same atoms in another order is
the usual case rather than the exception (RDKit and the dictionary put
hydrogens where they please), and taken by position an acetate written
C, H, H, H, C, O, O put its carboxylate on two methyl hydrogens.

Where it does not -- a trajectory from GROMACS, from AMBER, from somebody
else's script, which is most trajectories -- the routes are tried in order and
**the one that worked is recorded**. A reader deserves to know whether an
interaction rests on chemistry that was resolved or chemistry that was
inferred from where the atoms happened to be, because a wrong bond order moves
a hydrogen and invents or destroys a hydrogen bond.
"""

from __future__ import annotations

import hashlib
import json
import warnings
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from fastmdxplora import record_access
from fastmdxplora.refusals import CodedError, StudyError

__all__ = ["ResolvedChemistry", "resolve_ligand_chemistry",
           "deposit_perceived_chemistry", "SOURCES"]


#: The routes, best first. Ordered by how much of the answer was decided by
#: somebody who knew, rather than inferred from coordinates.
SOURCES = ("supplied", "run", "perceived")

#: What each route means for a reader of the results.
_CONFIDENCE = {
    "supplied": "stated by you",
    "run": "read from the ligand file in the study's setup folder",
    "perceived": "inferred from the coordinates -- bond orders are a guess",
}


#: Where setup's file came from (`ResolvedChemistry.protonation`), and so
#: what may be said of its protonation.
_PROTONATION = {
    "setup": "resolved during setup, protonated for {ph}",
    "setup in part": "resolved during setup, protonated for {ph} where there "
                     "is an ionizable group",
    "no group": "resolved during setup; it has no ionizable group, so its "
                "protonation does not depend on pH",
    "file": "read from {file}, given to setup, with the protonation it has "
            "there; no pKa was computed for it",
}

#: Marks a file this module wrote from chemistry it perceived, so that a
#: later read does not take the guess for setup's own answer.
_PERCEIVED_MARK = "FastMDXplora_perceived"


@dataclass(frozen=True)
class ResolvedChemistry:
    """A ligand's chemistry, and where it came from."""

    mol: Any                  # an RDKit Mol
    source: str
    detail: str
    resname: str
    n_atoms: int
    #: More than one net charge gave a molecule that sanitises, so the one
    #: used was chosen rather than determined.
    charge_was_ambiguous: bool = False
    #: Of chemistry read from setup's file: "setup" where setup fetched the
    #: ligand and set its protonation from computed pKa values, "no group"
    #: where it fetched one with nothing to titrate, "setup in part" where
    #: several were fetched and some have nothing to titrate, "file" where the file
    #: was given to it. None where setup's record does not say.
    protonation: str | None = None
    #: The pH setup protonated it for, where it did.
    ph: float | None = None
    #: The name of setup's file, or of its files where there are several.
    file: str | None = None
    #: Why the file setup recorded was not used, where there was one.
    not_used: str | None = None
    #: Why the file the person gave was not used, where it was not.
    supplied_not_used: str | None = None

    @property
    def confidence(self) -> str:
        """Where the chemistry came from, as a report says it."""
        said = _PROTONATION.get(self.protonation or "")
        if self.source != "run" or said is None:
            return _CONFIDENCE[self.source]
        return said.format(file=self.file or "the ligand file",
                           ph=f"pH {self.ph:g}" if self.ph is not None
                           else "the pH simulated")

    @property
    def is_perceived(self) -> bool:
        """True where the bond orders were inferred rather than stated."""
        return self.source == "perceived"

    def as_record(self) -> dict[str, Any]:
        """For the analysis manifest, so the results carry their own caveat."""
        return {
            "resname": self.resname,
            "source": self.source,
            "confidence": self.confidence,
            "detail": self.detail,
            "n_atoms": self.n_atoms,
            "bond_orders_perceived": self.is_perceived,
            "charge_was_ambiguous": self.charge_was_ambiguous,
            # The charge the interactions were judged with. It decides every
            # salt bridge, and it differs by route: read from a file, or
            # chosen among the ones that balance.
            "formal_charge": _formal_charge(self.mol),
            "protonation": self.protonation,
            **({"not_used": self.not_used} if self.not_used else {}),
            **({"supplied_not_used": self.supplied_not_used}
               if self.supplied_not_used else {}),
        }


def _formal_charge(mol: Any) -> int | None:
    try:
        from rdkit import Chem

        return int(Chem.GetFormalCharge(mol))
    except Exception:  # noqa: BLE001 - a record is worth writing without it
        return None


def _graph(atomic_numbers: Any, bonds: Any) -> Any:
    """A molecule made of elements and single bonds only, for matching."""
    from rdkit import Chem

    built = Chem.RWMol()
    for number in atomic_numbers:
        atom = Chem.Atom(int(number))
        atom.SetNoImplicit(True)
        built.AddAtom(atom)
    for first, second in bonds:
        built.AddBond(int(first), int(second), Chem.BondType.SINGLE)
    graph = built.GetMol()
    graph.UpdatePropertyCache(strict=False)
    return graph


def _topology_order(mol: Any, topology: Any, atom_indices: Any) -> list[int] | None:
    """For each ligand atom in the trajectory, the file atom that is it.

    Matched by the topology's bonds where it carries the ligand's bonds:
    the file's graph of elements and bonds must be the topology's, and the
    match says which file atom each trajectory atom is. Where the topology
    has no bonds inside the ligand there is nothing to match, and the
    elements must then agree one by one in the order given. None where
    neither holds, which is a different molecule or one that cannot be
    placed.
    """
    order = [int(i) for i in atom_indices]
    if mol.GetNumAtoms() != len(order):
        return None
    where = {index: position for position, index in enumerate(order)}
    numbers = []
    for index in order:
        element = topology.atom(index).element
        numbers.append(int(element.atomic_number) if element is not None else 0)
    bonds = {
        tuple(sorted((where[b[0].index], where[b[1].index])))
        for b in topology.bonds
        if b[0].index in where and b[1].index in where
    }
    in_file = [a.GetAtomicNum() for a in mol.GetAtoms()]

    if not bonds:
        return list(range(len(order))) if in_file == numbers else None

    file_bonds = {tuple(sorted((b.GetBeginAtomIdx(), b.GetEndAtomIdx())))
                  for b in mol.GetBonds()}
    if len(file_bonds) != len(bonds):
        return None
    # The file's own order where it is already the topology's; otherwise
    # the first match, which for a symmetric molecule is one of several
    # equivalent ones.
    if in_file == numbers and file_bonds == bonds:
        return list(range(len(order)))
    match = _graph(numbers, bonds).GetSubstructMatch(_graph(in_file, file_bonds))
    if len(match) != len(order):
        return None
    # match[file atom] = topology position; invert it.
    inverse = [0] * len(order)
    for file_atom, position in enumerate(match):
        inverse[position] = file_atom
    return inverse


def _from_sdf(
    path: Path, resname: str, topology: Any, atom_indices: Any, *, stated: bool = False
) -> tuple[ResolvedChemistry, bool] | None:
    """A file's molecule with its atoms in the trajectory's order, and
    whether they had to be reordered; None where it is not this ligand."""
    from rdkit import Chem

    try:
        supplier = Chem.SDMolSupplier(str(path), removeHs=False, sanitize=True)
        mol = next((m for m in supplier if m is not None), None)
    except Exception:  # noqa: BLE001 - a bad file is a route that did not work
        return None
    if mol is None or (mol.HasProp(_PERCEIVED_MARK) and not stated):
        # (Given by the person, ``stated``, it is their word, corrected or not.)
        # A guess saved by an earlier analysis is made again rather than read
        # back as an answer: read back, it lost what makes it a guess.
        return None
    # A definition of a different molecule is worse than no definition: it
    # would put donors and rings on atoms that are not there. So is the
    # right molecule mapped onto the wrong atoms, which an atom count alone
    # cannot tell apart from the right mapping.
    order = _topology_order(mol, topology, atom_indices)
    if order is None:
        return None
    reordered = order != list(range(len(order)))
    if reordered:
        mol = Chem.RenumberAtoms(mol, order)
    return ResolvedChemistry(
        mol=mol, source="", detail="", resname=resname, n_atoms=mol.GetNumAtoms()
    ), reordered


#: Charges to try when nobody has said what the ligand's is. Ordered by how
#: common they are among drug-like molecules, neutral first.
_CHARGES_TO_TRY = (0, -1, 1, -2, 2)


def _rdkit_is_absent() -> bool:
    """Whether the refusal should say so, rather than blaming perception."""
    import importlib.util

    return importlib.util.find_spec("rdkit") is None


def _perceive(
    traj: Any, atom_indices: Any, resname: str, net_charge: int | None
) -> tuple[Any, int, list[int]] | None:
    """Bond orders from the coordinates, as other profilers do every time.

    Not a poor route -- it is what PLIP and ProLIF do for every structure --
    but it is a guess, and a guess about bond order decides which nitrogen
    donates and which ring is aromatic.

    The net charge has to be right or the orders come out wrong: assuming
    neutral, acetate perceives as having no double bond at all, because the
    carboxylate's charge has to go somewhere and without it the valences do not
    balance. A carboxylate is exactly what forms a salt bridge, so this is the
    case where guessing wrong costs most. Where nobody has said, a few charges
    are tried and the one that worked is reported rather than assumed.
    """
    import tempfile

    try:
        from rdkit import Chem
        from rdkit.Chem import rdDetermineBonds
    except ImportError:
        # Perception is the last thing tried, and it is the only one that
        # needs RDKit. A bare import here escaped `resolve_ligand_chemistry`
        # as a ModuleNotFoundError, so the carefully written refusal below --
        # which names everything that was tried and says to supply an SDF --
        # could never fire on the one path where it was most needed. The
        # user got a traceback instead of a next step, which is the single
        # place "it refuses rather than guesses" was not true.
        #
        # None here, and the caller adds "perception from the coordinates"
        # to `tried` exactly as it does for any other failed route.
        return None

    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "ligand.pdb"
        traj.atom_slice(atom_indices)[0].save_pdb(str(path))
        source = Chem.MolFromPDBFile(str(path), removeHs=False, sanitize=False)
    if source is None:
        return None

    charges = (net_charge,) if net_charge is not None else _CHARGES_TO_TRY

    # Every charge that balances, not the first. More than one usually does,
    # and the first is not reliably the right one: guanidinium is +1, and both
    # -1 and +1 give a molecule that sanitises. Taking the first would make it
    # an anion, which is the opposite of the charge that forms its salt
    # bridges. Phenol is neutral, and 0 and -2 both balance -- there the first
    # happens to be right, which is luck rather than a method.
    balanced: list[tuple[Any, int]] = []
    for charge in charges:
        mol = Chem.Mol(source)
        try:
            # Connectivity first, then orders: separating them means a failure
            # to assign orders still leaves a usable graph rather than nothing.
            rdDetermineBonds.DetermineConnectivity(mol)
            rdDetermineBonds.DetermineBondOrders(mol, charge=charge)
            Chem.SanitizeMol(mol)
        except Exception:  # noqa: BLE001 - this charge does not balance
            continue
        balanced.append((mol, charge))

    if balanced:
        # Neutral where it is among them, because most ligands are; but the
        # caller is told how many balanced, so an ambiguous answer is visible
        # rather than presented as a determination.
        chosen = next((pair for pair in balanced if pair[1] == 0), balanced[0])
        return chosen[0], chosen[1], [q for _m, q in balanced]

    # Nothing balanced. A graph without orders still supports the geometric
    # rules that do not need them, and saying so beats returning nothing.
    mol = Chem.Mol(source)
    try:
        rdDetermineBonds.DetermineConnectivity(mol)
        Chem.SanitizeMol(mol, Chem.SanitizeFlags.SANITIZE_ALL
                         ^ Chem.SanitizeFlags.SANITIZE_KEKULIZE)
    except Exception:  # noqa: BLE001
        return None
    return mol, 0, []


def deposit_perceived_chemistry(
    chemistry: "ResolvedChemistry", run_dir: "str | Path | None"
) -> "Path | None":
    """Write a perceived molecule where the next reader will find it.

    Chemistry resolved from a file is already on disk; chemistry inferred
    from coordinates is not, and it is the weaker of the two. So a run
    whose ligand was perceived leaves nothing behind, every later analysis
    perceives it again, and the one route the software itself labels
    "bond orders are a guess" is the one route with no record of what was
    guessed.

    Written into `setup/ligands/` and marked in the file as perceived. It
    is a statement of what was used, not a claim that the chemistry is
    certain, and `resolve_ligand_chemistry` does not read it back: read as
    any other file there, a guess was called resolved by setup the second
    time an analysis ran.

    Returns the path written, or None where there was nothing to write or
    nowhere to put it.
    """
    if run_dir is None or chemistry.mol is None:
        return None
    if not chemistry.is_perceived:
        return None

    from pathlib import Path as _Path

    ligands = _Path(run_dir) / "setup" / "ligands"
    target = ligands / f"{chemistry.resname}.sdf"
    if target.exists():
        return target

    try:
        from rdkit import Chem

        ligands.mkdir(parents=True, exist_ok=True)
        writer = Chem.SDWriter(str(target))
        try:
            marked = Chem.Mol(chemistry.mol)
            marked.SetProp(_PERCEIVED_MARK, chemistry.detail)
            writer.write(marked)
        finally:
            writer.close()
    except Exception:  # noqa: BLE001 - a deposit must not fail a run
        # The analysis has its chemistry either way; what is lost is only
        # the record, and losing a run to save a record is the wrong
        # trade.
        return None
    return target


def _setup_folder(run_dir: str | Path) -> Path | None:
    """The setup folder of the system simulated: ``run_dir`` where it is
    one, else the one the run's records name."""
    from fastmdxplora.simulation.pipeline import setup_records_of

    folder = Path(run_dir)
    if record_access.is_file(folder / "setup_parameters.json"):
        return folder
    try:
        return setup_records_of(folder)
    except CodedError:
        # The system the run names is not the one there now. The run's own
        # setup, where it has one, is still matched atom by atom.
        own = folder / "setup"
        return own if record_access.is_file(own / "setup_parameters.json") else None


def _setup_record(folder: Path | None) -> dict[str, Any]:
    if folder is None:
        return {}
    try:
        record = json.loads(record_access.read_text(
            folder / "setup_parameters.json", encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def _protonated_by(record: dict[str, Any], resname: str) -> tuple[str | None, float | None]:
    """How the protonation of setup's file for ``resname`` was decided, and
    for which pH (`ResolvedChemistry.protonation`)."""
    wanted = set(resname.upper().split())
    parameters = record.get("parameters")
    parameters = parameters if isinstance(parameters, dict) else {}
    given = parameters.get("_ligand_protonation")
    decided = [d for d in (given if isinstance(given, list) else [])
               if isinstance(d, dict)
               and str(d.get("resname", "")).strip().upper() in wanted]
    if decided:
        computed = [d for d in decided if d.get("computed")]
        if not computed:
            return "no group", None
        ph = computed[0].get("ph")
        return ("setup" if len(computed) == len(decided) else "setup in part",
                float(ph) if isinstance(ph, (int, float)) else None)
    # Studies set up before that was recorded: a component of the structure
    # that setup chose to simulate is one it fetched and protonated, but
    # which of the two it was is not known.
    if any(isinstance(d, dict) and str(d.get("action", "")).lower() == "simulate"
           and str(d.get("component", "")).strip().upper() in wanted
           for d in record.get("heterogen_decisions") or []):
        return None, None
    return ("file", None) if _recorded(record) else (None, None)


def _recorded(record: dict[str, Any]) -> list[dict[str, Any]]:
    """The ligands setup recorded with their files, in the order placed."""
    poses = record.get("ligand_poses")
    if not isinstance(poses, list):
        return []
    # A record from before each pose held its net charge: the study's.
    parameters = record.get("parameters")
    stated = parameters.get("ligand_net_charge") if isinstance(parameters, dict) else None
    if not isinstance(stated, list):
        # One charge stated for copies of one ligand is each copy's.
        names = {str(p.get("name")).strip().upper() for p in poses if isinstance(p, dict)}
        stated = [stated] * len(poses) if len(names) == 1 else []
    found = []
    for index, pose in enumerate(poses):
        if isinstance(pose, dict) and pose.get("file") and pose.get("name"):
            if pose.get("net_charge") is None and len(stated) == len(poses):
                pose = {**pose, "net_charge": stated[index]}
            found.append(pose)
    return found


def _signed(charge: int | None) -> str:
    return "none" if charge is None else f"{charge:+d}" if charge else "0"


def _from_mol2(path: Path, resname: str, topology: Any, atom_indices: Any,
               net_charge: Any) -> tuple[ResolvedChemistry, bool] | str:
    """A MOL2's molecule in the trajectory's order, or why it is not read.

    For studies set up before the molecule was saved as an SDF too. A MOL2
    has no formal charges: RDKit works them out from the atom types, and what
    it finds is used only where it sums to the net charge setup recorded.
    """
    from rdkit import Chem

    try:
        mol = Chem.MolFromMol2File(str(path), removeHs=False)
    except Exception:  # noqa: BLE001 - a bad file is a route that did not work
        mol = None
    if mol is None:
        return f"{path.name} could not be read as a molecule"
    order = _topology_order(mol, topology, atom_indices)
    if order is None:
        return (f"{path.name} could not be matched to the atoms of {resname} in the "
                "trajectory")
    read = _formal_charge(mol)
    if not isinstance(net_charge, int) or isinstance(net_charge, bool):
        return (f"{path.name} is a MOL2, which states no formal charges, and setup "
                "recorded no net charge to check them against")
    if read != net_charge:
        return (f"{path.name} is a MOL2, which states no formal charges, and those "
                f"worked out from its atom types sum to {_signed(read)} where setup "
                f"recorded {_signed(net_charge)}")
    if mol.HasSubstructMatch(Chem.MolFromSmarts("[#7-]~[#6]~[#7+]")):
        # A neutral amidine or guanidine typed as its cation (C.cat): RDKit
        # gives one nitrogen +1 and the other -1, which sum to the right 0
        # and would make a salt bridge of a neutral group.
        return (f"{path.name} is a MOL2 whose atom types make a neutral amidine or "
                "guanidine a pair of opposite charges")
    reordered = order != list(range(len(order)))
    if reordered:
        mol = Chem.RenumberAtoms(mol, order)
    return ResolvedChemistry(mol, "", "", resname, mol.GetNumAtoms()), reordered


def _from_recorded(poses: list[dict[str, Any]], folder: Path, resname: str,
                   topology: Any, atom_indices: Any
                   ) -> tuple[ResolvedChemistry | None, str | None]:
    """The chemistry of the files setup recorded for these atoms, or why
    they were not used.

    One residue at a time: several ligands, and several copies of one, are
    analysed together, and each has the file it was placed from (two copies
    can be protonated differently). A residue takes the first file recorded
    for its name, in the order setup placed them, that is its molecule and
    that no earlier residue took: a trajectory may hold only some copies.
    """
    from rdkit import Chem

    residues: dict[int, list[int]] = {}
    for index in atom_indices:
        residues.setdefault(topology.atom(int(index)).residue.index, []).append(int(index))
    if [i for atoms in residues.values() for i in atoms] != [int(i) for i in atom_indices]:
        return None, "the ligand's atoms are not listed residue by residue"
    by_name: dict[str, list[dict[str, Any]]] = {}
    for pose in poses:
        by_name.setdefault(str(pose["name"]).strip().upper(), []).append(pose)
    parts, names, moved = [], [], False
    for index, atoms in residues.items():
        name = str(topology.residue(index).name).strip().upper()
        if not by_name.get(name):
            given = sum(str(p["name"]).strip().upper() == name for p in poses)
            return None, (f"setup recorded {given or 'no'} "
                          f"file{'s' if given > 1 else ''} for {name}"
                          + (", fewer than the trajectory has copies" if given else ""))
        found, why = None, []
        for pose in by_name[name]:
            # Relative to the setup folder; absolute where setup could not
            # copy it there. The molecule as simulated, where setup saved it
            # as an SDF beside a file of another format.
            given = folder / str(pose["file"])
            for key, sealed in (("chemistry_file", "chemistry_sha256"), ("file", "sha256")):
                if not isinstance(pose.get(key), str):
                    continue
                path = folder / pose[key]
                now = _sha256(path)
                if now is None:
                    why.append(f"{path.name} could not be read")
                elif pose.get(sealed) and now != pose[sealed]:
                    why.append(f"{path.name} has changed since setup used it")
                elif path.suffix.lower() == ".mol2":
                    read = _from_mol2(path, name, topology, atoms, pose.get("net_charge"))
                    if not isinstance(read, str):
                        found = read
                        break
                    why.append(read)
                else:
                    found = _from_sdf(path, name, topology, atoms)
                    if found is not None:
                        break
                    why.append(f"{path.name} could not be matched to the atoms of "
                               f"{name} in the trajectory")
            if found is not None:
                break
        if found is None:
            return None, "; ".join(why)
        by_name[name].remove(pose)
        parts.append(found[0].mol)
        moved = moved or found[1]
        if given.name not in names:
            names.append(given.name)
    if not parts:
        return None, None
    whole = parts[0]
    for part in parts[1:]:
        whole = Chem.CombineMols(whole, part)
    if len(parts) > 1:
        Chem.SanitizeMol(whole)
    files_said = " and ".join(names)
    detail = f"{files_said}, as setup recorded in {folder}" + (
        " (atoms matched to the topology by their bonds)" if moved else "")
    return ResolvedChemistry(whole, "run", detail, resname, whole.GetNumAtoms(),
                             file=files_said), None


def _sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(record_access.read_bytes(path)).hexdigest()
    except (OSError, ValueError):
        return None


def _why_not_the_supplied(path: Path, topology: Any, atom_indices: Any) -> str:
    """Why the file given is not this ligand's chemistry, in its reader's words."""
    from rdkit import Chem

    if not path.expanduser().is_file():
        return f"{path.name} was not found"
    n_atoms = len(atom_indices)
    residues = {topology.atom(int(i)).residue.index for i in atom_indices}
    if len(residues) > 1:
        return (f"{path.name} is one molecule, and {len(residues)} are analyzed "
                "together under the ligand's name")
    try:
        mol = next((m for m in Chem.SDMolSupplier(str(path), removeHs=False)
                    if m is not None), None)
    except Exception:  # noqa: BLE001 - missing, or not an SDF
        mol = None
    if mol is None:
        return f"{path.name} could not be read as an SDF"
    if mol.GetNumAtoms() != n_atoms:
        return (f"{path.name} holds {mol.GetNumAtoms()} atoms and the ligand simulated "
                f"has {n_atoms}, its hydrogens included"
                + ("; every hydrogen has to be in the file"
                   if mol.GetNumAtoms() < n_atoms else ""))
    return (f"the atoms of {path.name}, their bonds or their order do not match the "
            "ligand simulated")


def resolve_ligand_chemistry(
    traj: Any,
    resname: str,
    atom_indices: Any,
    *,
    supplied: str | Path | None = None,
    run_dir: str | Path | None = None,
    net_charge: int | None = None,
    allow_fetch: bool = True,
) -> ResolvedChemistry:
    """The ligand's chemistry, by the best route that works.

    Parameters
    ----------
    traj : mdtraj.Trajectory
        The trajectory the ligand is in. Only the first frame is used, and
        only where the chemistry has to be perceived.
    resname : str
        The ligand's residue name, which is also its Chemical Component
        Dictionary code where it came from a deposited structure.
    atom_indices : sequence of int
        The ligand's atoms.
    supplied : path, optional
        An SDF you are giving. Nothing should stop somebody stating the
        chemistry of their own ligand.
    run_dir : path, optional
        A run this software produced, whose setup phase already resolved this.
    net_charge : int, optional
        The ligand's net charge, where you know it. Only used when the
        chemistry has to be perceived, and it matters there: assuming neutral
        gives a carboxylate no double bond, which is the group that forms salt
        bridges.
    allow_fetch : bool, default True
        Accepted so existing calls keep working, and has no effect: nothing
        is fetched here. Looking a residue name up in the Chemical Component
        Dictionary needs the deposited entry, chain and residue number the
        setup phase has and a trajectory does not, and the call this made
        without them failed every time.

    Raises
    ------
    ValueError
        Where no route works, saying which would.
    """
    tried: list[str] = []
    supplied_not_used: str | None = None
    # Read only where there is a file to match against it.
    topology = traj.topology if (supplied or run_dir) else None

    def described(where: str, reordered: bool) -> str:
        return (f"{where} (atoms matched to the topology by their bonds)"
                if reordered else where)

    if supplied:
        found = _from_sdf(Path(supplied), resname, topology, atom_indices, stated=True)
        tried.append(f"the file you gave ({supplied})")
        if found:
            chemistry, reordered = found
            return ResolvedChemistry(chemistry.mol, "supplied",
                                     described(str(supplied), reordered),
                                     resname, chemistry.n_atoms)

        supplied_not_used = (None if _rdkit_is_absent() else
                             _why_not_the_supplied(Path(supplied), topology, atom_indices))
    not_used: str | None = None
    if run_dir:
        folder = _setup_folder(run_dir)
        record = _setup_record(folder)
        # The file setup recorded for this residue name, whatever the file is
        # called: looked for by name alone, `hit1.sdf` simulated as BEN was
        # missed and its charge guessed. Where setup recorded its ligands, a
        # file it did not record is not its answer. Only a study from before
        # that record is searched by name.
        poses = _recorded(record)
        if folder is not None and poses:
            tried.append("the ligand files setup recorded")
            chemistry, not_used = _from_recorded(
                poses, folder, resname, topology, atom_indices)
            if chemistry is not None:
                protonation, ph = _protonated_by(record, resname)
                return replace(chemistry, protonation=protonation, ph=ph,
                               supplied_not_used=supplied_not_used)
        else:
            for candidate in sorted(
                    Path(run_dir).glob(f"**/ligands/{resname}*.sdf")):
                found = _from_sdf(candidate, resname, topology, atom_indices)
                tried.append(f"this run's setup ({candidate.name})")
                if found:
                    chemistry, reordered = found
                    protonation, ph = _protonated_by(record, resname)
                    return ResolvedChemistry(
                        chemistry.mol, "run", described(str(candidate), reordered),
                        resname, chemistry.n_atoms, protonation=protonation, ph=ph,
                        file=candidate.name, supplied_not_used=supplied_not_used)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        found = _perceive(traj, atom_indices, resname, net_charge)
    if _rdkit_is_absent():
        tried.append(
            "perception from the coordinates (RDKit is not installed; "
            "`conda install -c conda-forge rdkit`)")
    else:
        tried.append("perception from the coordinates")
    if found:
        mol, charge, balanced = found
        if net_charge is not None:
            how = f"at the net charge you stated, {charge:+d}"
        elif len(balanced) > 1:
            others = ", ".join(f"{q:+d}" for q in balanced if q != charge)
            how = (f"at net charge {charge:+d}, but {others} would also "
                   f"balance -- state the charge to decide it")
        else:
            how = f"at net charge {charge:+d}, the only one that balances"
        return ResolvedChemistry(
            mol, "perceived",
            f"bond orders inferred from the coordinates {how}",
            resname, mol.GetNumAtoms(), charge_was_ambiguous=len(balanced) > 1,
            not_used=not_used, supplied_not_used=supplied_not_used,
        )

    raise StudyError(
        f"The chemistry of {resname!r} could not be established. Tried: "
        + "; ".join(tried)
        + ". Supply an SDF for it whose atoms and bonds are this ligand's."
    , code="setup.chemistry.uninterpretable")
