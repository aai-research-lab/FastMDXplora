"""Turning a deposited structure into one that can be simulated.

Takes a raw PDB and produces a clean, fully-protonated one suitable for
solvation and parameterization. PDBFixer does the repair; what is here is
the decisions around it, which is most of the work and all of the risk:
which heterogens are chemistry and which are crystallography, which gaps
may be rebuilt and which are too long to invent, which terminal
extensions to drop rather than model, and which point mutations to apply
and whether the residue named is the one actually there.

Those decisions are why this is not a wrapper. A wrapper calls a library;
this decides what to do where the library would answer confidently and
wrongly -- rebuilding a twelve-residue loop as though it were known, or
replacing whatever sits at residue 99 because a study written against
another construct's numbering asked for it.

PDBFixer's standard sequence underneath:

  1. ``removeHeterogens`` (optional; removes everything that is not a
     standard residue, with an option to retain crystallographic waters)
  2. ``findMissingResidues`` (chain-break / loop detection)
  3. ``findMissingAtoms`` (heavy-atom completion)
  4. ``addMissingAtoms``
  5. ``addMissingHydrogens(pH)``  — places hydrogens at the specified pH

The function is strict: it raises rather than returning an error code.
This makes phase-level error
handling easy (the orchestrator's per-phase try/except records the
failure cleanly).

Requires :mod:`pdbfixer` and :mod:`openmm`, both conda-forge packages
in the optional ``[setup]`` extras group.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fastmdxplora.utils.logging import get_logger
from fastmdxplora.refusals import StudyError
from fastmdxplora.refusals import BackendUnavailable
from fastmdxplora.refusals import MissingPathError

logger = get_logger("setup.pdbfix")



# Water and monatomic ions are removed as a matter of course and are not worth
# reporting; anything else might be the ligand.
_UNREMARKABLE_RESIDUES = frozenset({
    "HOH", "WAT", "H2O", "TIP", "TIP3", "SOL", "DOD",
    "NA", "K", "CL", "MG", "CA", "ZN", "MN", "FE", "CU", "BR", "IOD", "SO4",
})


#: Residues that terminate a chain rather than sit beside it. They are not
#: standard amino acids, so PDBFixer's heterogen removal takes them -- which
#: is right for a buffer molecule and wrong for these: an acetyl and an
#: N-methylamide are what give a short peptide proper backbone neighbours
#: instead of charged termini, and removing them leaves atoms behind that
#: match no template. A real run on alanine dipeptide lost both caps and
#: failed with "no template found for ALA", which names the residue that
#: survived rather than the two that did not.
CAPPING_GROUPS = frozenset({"ACE", "NME", "NHE", "NH2", "FOR", "NMA"})


def _protect_capping_groups(topology):
    """Make PDBFixer treat capping groups as part of the chain.

    `removeHeterogens` keeps whatever is in its standard-residue list, which
    is a plain module-level list. Extending it for the duration of the call is
    contained and reversible, and it says what it means: these are polymer,
    not contaminant.
    """
    import contextlib

    @contextlib.contextmanager
    def _guard():
        present = {r.name.upper() for r in topology.residues()} & CAPPING_GROUPS
        if not present:
            yield frozenset()
            return
        try:
            from pdbfixer import pdbfixer as _pf  # noqa: PLC0415
        except ImportError:
            yield frozenset()
            return
        original = list(_pf.proteinResidues)
        _pf.proteinResidues.extend(
            name for name in sorted(present) if name not in original)
        try:
            yield frozenset(present)
        finally:
            _pf.proteinResidues[:] = original

    return _guard()


#: Heavy atoms closer than this (nm) are bonded: a peptide bond is 0.133, a
#: carbon-carbon bond 0.154, the phosphodiester bond between nucleotides 0.16,
#: a carbon-sulfur bond 0.182. Two residues merely beside each other are
#: further apart than this.
_LINKED_NM = 0.2


#: Modifications that carry a charge or a cofactor, whose loss changes the
#: system rather than tidying it: replacing one is refused unless the study
#: says to. The others (a selenomethionine, an oxidised cysteine) are
#: replaced with a warning.
#: Only the ones PDBFixer does replace (`_WHAT_A_REPLACEMENT_LOSES`): a name
#: it holds no substitution for is never replaced, so there is nothing to ask.
CHANGES_THE_CHEMISTRY = frozenset({"SEP", "TPO", "PTR", "TYS", "KCX", "LLP", "CGU"})


def _bonded_into_a_chain(fixer, *, both_sides: bool = False,
                         pairs: bool = False) -> set:
    """The residues bonded to the one before or after them, by identity.

    Part of a chain is bonded to a neighbour; a free amino acid bound as a
    ligand is not. ``both_sides`` asks for a residue bonded on either side;
    ``pairs`` gives the bonded pairs themselves (:func:`_runs_of_the_chain`).
    """
    from openmm import unit

    at = fixer.positions.value_in_unit(unit.nanometer) \
        if hasattr(fixer.positions, "value_in_unit") else fixer.positions

    def linked(before, after) -> bool:
        """Any two heavy atoms of theirs within a bond's length.

        Not the backbone by its atom names: a chromophore's bond to the chain
        is N1 to C3 (1EMA), and asking for C and N left it unbonded and so
        removed. A free amino acid or a glycan is still several Angstroms
        from the residue beside it.
        """
        for a in before.atoms():
            if getattr(a.element, "symbol", "") == "H":
                continue
            for b in after.atoms():
                if getattr(b.element, "symbol", "") == "H":
                    continue
                apart = sum((float(at[a.index][k]) - float(at[b.index][k])) ** 2
                            for k in range(3)) ** 0.5
                if apart < _LINKED_NM:
                    return True
        return False

    before_it: set[int] = set()
    after_it: set[int] = set()
    joined: set[tuple[int, int]] = set()
    for chain in fixer.topology.chains():
        residues = list(chain.residues())
        for before, after in zip(residues, residues[1:]):
            if linked(before, after):
                after_it.add(id(before))
                before_it.add(id(after))
                joined.add((id(before), id(after)))
    if pairs:
        return joined
    return before_it & after_it if both_sides else before_it | after_it


def _refuse_a_modification_left_as_it_is(found: list, *, keep_heterogens: bool) -> None:
    """Refuse where the study asked for no replacement and the removal would
    take the residue anyway: it is kept only where the heterogens are."""
    if not found or keep_heterogens:
        return
    named = _and_said([f"{residue.name} {':'.join(_numbered(residue))}"
                       for residue in found])
    raise StudyError(
        f"{named} is bonded into a chain, and "
        "`setup.replace_nonstandard_residues: false` says not to put the "
        "standard residue in its place. Nothing then keeps it: the heterogens "
        "are removed, and the chain is simulated with a hole where it was."
        "\n\nTo simulate it as the structure holds it, add "
        "`setup.keep_heterogens: true` (which keeps every other non-polymer "
        "component of the file as well) and a force field that describes it; "
        "of those shipped with OpenMM only `setup.force_field: "
        "[charmm36_2024.xml, charmm36_2024/water.xml]` holds a phosphoserine, "
        "a phosphothreonine or a phosphotyrosine, and PDBFixer fetches the "
        "hydrogens of such a residue from the Chemical Component Dictionary "
        "(a structure that carries its own, given as `setup.fixed_pdb`, is "
        "prepared without either). To simulate the standard residue instead, "
        "leave "
        "`setup.replace_nonstandard_residues` at true.",
        code="setup.structure.modification_not_replaced",
        residues=[f"{r.name} {':'.join(_numbered(r))}" for r in found])


def _runs_of_the_chain(fixer) -> dict[int, tuple[bool, bool]]:
    """For each residue, whether the polymer carries on to its left and to
    its right, through whatever is bonded in between.

    A chromophore sits between two amino acids: polymer both ways. A glycan
    is a run of sugars bonded to one another with the protein at one end
    only, however many of them there are, and removing it is the ordinary
    choice the heterogen classifier has already made and reported.
    """
    standard = _standard_residue_names() | CAPPING_GROUPS
    bonded = _bonded_into_a_chain(fixer, pairs=True)
    found: dict[int, tuple[bool, bool]] = {}
    for chain in fixer.topology.chains():
        residues = list(chain.residues())
        # The runs of residues bonded one to the next, in order.
        run: list = []
        for residue in residues + [None]:
            if run and residue is not None and (id(run[-1]), id(residue)) in bonded:
                run.append(residue)
                continue
            for member in run:
                if (member.name or "").strip().upper() in standard:
                    continue
                at = run.index(member)
                found[id(member)] = (
                    any((r.name or "").strip().upper() in standard for r in run[:at]),
                    any((r.name or "").strip().upper() in standard for r in run[at + 1:]))
            run = [residue] if residue is not None else []
    return found


def _unreplaceable_in_the_chain(fixer, modified: list, sparing: frozenset[str],
                                explained: tuple[str, ...] = (), *,
                                described: bool = False) -> list[str]:
    """Residues bonded into a chain that are neither standard nor replaceable.

    A chromophore, a methylated lysine a file declares nothing about: PDBFixer
    has no template for them and no substitution to make, so the removal took
    them and left a hole in the chain with nothing said. Named, so the run is
    refused rather than quietly simulating a shorter protein. ``described``
    asks instead for those a ligand's file was given for: taken out and put
    back as a free molecule, they leave the same hole.
    """
    # What the removal itself keeps: PDBFixer's own lists where they can be
    # read (`N` and `UNK` among them, which a low-resolution model is full
    # of), and this module's names, which are wider.
    standard = _standard_residue_names() | CAPPING_GROUPS | _UNREMARKABLE_RESIDUES
    standard |= {"N", "UNK", "HOH"}
    try:
        from pdbfixer import pdbfixer as _pf

        standard |= {str(name).upper() for name in
                     (*_pf.proteinResidues, *_pf.dnaResidues, *_pf.rnaResidues)}
    except ImportError:  # pragma: no cover - the repair needs it in any case
        pass
    replaced = {id(residue) for residue in modified}
    runs = _runs_of_the_chain(fixer)
    # Components the classifier has already decided on and reported (a
    # glycan, an additive): its answer stands.
    decided = {str(name).strip().upper() for name in explained}
    found = []
    for residue in fixer.topology.residues():
        name = (residue.name or "").strip().upper()
        if not all(runs.get(id(residue), (False, False))) or id(residue) in replaced:
            continue
        if name in standard or name in decided or (name in sparing and not described):
            continue
        if described and name not in sparing:
            continue
        found.append(f"{residue.name} {':'.join(_numbered(residue))}")
    return found


def _modified_in_the_chain(fixer) -> list:
    """The modified residues that are part of a chain, which PDBFixer is about
    to replace with their standard equivalents.

    Removed with the heterogens, a selenomethionine was gone before the step
    that replaces it: rebuilt from the sequence without its coordinates where
    the file gives one, left out at a chain's end, and simply missing from a
    file without a sequence. Part of the chain is bonded to the residue before
    or after it, so a free amino acid bound as a ligand is still a heterogen.
    """
    fixer.findNonstandardResidues()
    found = [residue for residue, standard in getattr(fixer, "nonstandardResidues", []) or []
             if str(standard).strip().upper() != (residue.name or "").strip().upper()]
    if not found:
        return []
    bonded = _bonded_into_a_chain(fixer)
    return [residue for residue in found if id(residue) in bonded]


def _remove_heterogens(fixer, *, keep_water: bool, sparing: frozenset[str],
                       modified: list = ()) -> None:
    """PDBFixer's heterogen removal, sparing the components named.

    The ligands re-added with their own parameters stay through the repair,
    so the residues built into a gap are placed around them, and go before
    the hydrogens are added. So do the ``modified`` residues of the chains,
    which are replaced after. Without either it is PDBFixer's own call.
    """
    if not sparing and not modified:
        fixer.removeHeterogens(keepWater=keep_water)
        return
    from pdbfixer import pdbfixer as _pf

    keep = set(_pf.proteinResidues) | set(_pf.dnaResidues) | set(_pf.rnaResidues)
    keep |= {"N", "UNK"} | ({"HOH"} if keep_water else set())
    spared = {id(residue) for residue in modified}
    _delete_residues(fixer, [residue for residue in fixer.topology.residues()
                             if residue.name not in keep
                             and id(residue) not in spared
                             and residue.name.upper() not in sparing])


def _delete_residues(fixer, residues) -> None:
    if not residues:
        return
    from openmm import app

    modeller = app.Modeller(fixer.topology, fixer.positions)
    modeller.delete(residues)
    fixer.topology = modeller.topology
    fixer.positions = modeller.positions


def _write_complex(fixer, target: Path, ph: float) -> None:
    """The repaired structure with its ligands, hydrogens added, for the
    ligands' pKa: the environment that will be simulated.

    Written first without hydrogens, so a failure to add them leaves the
    repaired heavy atoms, which the pKa calculation reads, rather than
    nothing.
    """
    from openmm.app import PDBFile
    from pdbfixer import PDBFixer

    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        PDBFile.writeFile(fixer.topology, fixer.positions, handle, keepIds=True)
    try:
        protonated = PDBFixer(filename=str(target))
        protonated.addMissingHydrogens(pH=float(ph))
        with open(target, "w", encoding="utf-8") as handle:
            PDBFile.writeFile(protonated.topology, protonated.positions, handle,
                              keepIds=True)
    except Exception as exc:  # noqa: BLE001 - the heavy atoms still serve
        logger.warning("Hydrogens could not be added to the complex for the pKa "
                       "calculation (%s); it reads the repaired heavy atoms.", exc)
    logger.info(" - wrote the repaired complex to %s", target)


def _heterogen_residue_counts(topology, modified: list = ()) -> dict[str, int]:
    """Count non-water, non-ion heterogen residues about to be discarded; the
    ``modified`` ones of the chains are not."""
    spared = {id(residue) for residue in modified}
    counts: dict[str, int] = {}
    standard = _standard_residue_names()
    for residue in topology.residues():
        name = (residue.name or "").strip().upper()
        if id(residue) in spared:
            continue
        if not name or name in standard or name in _UNREMARKABLE_RESIDUES:
            continue
        counts[name] = counts.get(name, 0) + 1
    return counts


def report_removed_heterogens(
    removed: dict[str, int],
    *,
    reinstated: tuple[str, ...] = (),
    explained: tuple[str, ...] = (),
) -> None:
    """Say which heterogens were removed, and which of them come back.

    ``removed`` counts residues by name. Water, common ions and capping
    groups are left out here rather than by the caller, so what setup
    filters out before PDBFixer sees the structure is reported in the same
    terms as what PDBFixer removes itself.
    """
    removed = {n: c for n, c in removed.items()
               if n.upper() not in CAPPING_GROUPS
               and n.upper() not in _UNREMARKABLE_RESIDUES}
    kept = {name.upper() for name in reinstated}
    # Components the caller has already reasoned about and reported on.
    # Warning that a buffer molecule "was removed, and might be the ligand
    # you meant to simulate" contradicts a decision just explained to the
    # user, and invites them to second-guess a correct one.
    accounted = kept | {name.upper() for name in explained}
    discarded = {n: c for n, c in removed.items() if n.upper() not in accounted}

    if kept:
        # Under the auto policy the components worth simulating have
        # already been parameterized and are added back through the
        # small-molecule path. Warning that they were "removed" would
        # describe a loss that did not happen.
        logger.info(
            "Stripped %s from the structure; they are re-added with "
            "small-molecule parameters.",
            ", ".join(sorted(kept)),
        )

    if discarded:
        summary = ", ".join(
            f"{name} ({count})" if count > 1 else name
            for name, count in sorted(discarded.items())
        )
        # Removing crystallization additives is usually right, but a bound
        # ligand looks identical to a buffer molecule at this stage. Say
        # what went, so a silently apo run cannot be mistaken for a holo
        # one.
        logger.warning(
            "Removed heterogens: %s. Pass --setup-keep-heterogens (or "
            "setup.keep_heterogens: true) to retain them, for example when "
            "one of these is the ligand you intend to simulate.",
            summary,
        )


def _standard_residue_names() -> frozenset[str]:
    """Amino acids and nucleotides, which are not heterogens."""
    amino = (
        "ALA ARG ASN ASP CYS GLN GLU GLY HIS ILE LEU LYS MET PHE PRO SER THR "
        "TRP TYR VAL HID HIE HIP HSD HSE HSP CYX ASH GLH LYN"
    ).split()
    nucleic = (
        "A C G U T I DA DC DG DT DU DI RA RC RG RU "
        "A3 A5 C3 C5 G3 G5 U3 U5 DA3 DA5 DC3 DC5 DG3 DG5 DT3 DT5"
    ).split()
    return frozenset(amino + nucleic)


def _chains_not_matched(fixer, modified: list) -> list[str]:
    """Chains whose SEQRES is longer than what was modelled and for which
    nothing is scheduled: their unresolved residues cannot be placed.

    PDBFixer matches a chain's residue names against SEQRES and allows only
    equality or a gap, so a file naming MET in SEQRES where the coordinates
    hold MSE matches nowhere, and the loops of that chain are left unbuilt
    with nothing said.
    """
    missing = getattr(fixer, "missingResidues", None) or {}
    scheduled = {key[0] for key in missing if isinstance(key, tuple) and key}
    declared: dict[str, int] = {}
    for sequence in getattr(fixer, "sequences", None) or []:
        declared[str(sequence.chainId)] = max(declared.get(str(sequence.chainId), 0),
                                              len(sequence.residues))
    # By name and number, not by identity: removing the heterogens rebuilds
    # the topology through `Modeller.delete`, so every residue is another
    # object by now, and a structure with one water read as holding none.
    spared = {(*_numbered(residue), residue.name) for residue in modified}
    found = []
    for index, chain in enumerate(fixer.topology.chains()):
        residues = list(chain.residues())
        # Only a chain holding one of the residues this spares: another is
        # PDBFixer's own matching, as it was before.
        if not any((*_numbered(residue), residue.name) in spared for residue in residues):
            continue
        if index not in scheduled and len(residues) < declared.get(str(chain.id), 0):
            found.append(str(chain.id))
    return found


def _find_missing_residues(fixer, modified: list) -> list[str]:
    """PDBFixer's search for unresolved residues, with the ``modified`` ones
    of a chain read under their standard names where its sequence gives those;
    the chains that still match nothing.

    SEQRES says MET of many a selenomethionine. The chain then matched
    nowhere, and a loop missing from it was bonded across, 4.2 A in 1AKE.
    """
    fixer.findMissingResidues()
    chains = _chains_not_matched(fixer, modified) if modified else []
    if not chains:
        return []
    spared = {(*_numbered(residue), residue.name) for residue in modified}
    fixer.findNonstandardResidues()
    renamed = [(residue, residue.name, standard)
               for residue, standard in getattr(fixer, "nonstandardResidues", []) or []
               if str(residue.chain.id) in chains
               and (*_numbered(residue), residue.name) in spared]
    try:
        for residue, _name, standard in renamed:
            residue.name = standard
        fixer.findMissingResidues()
    finally:
        for residue, name, _standard in renamed:
            residue.name = name
    chains = _chains_not_matched(fixer, modified)
    if chains:
        logger.warning(
            "The sequence the file declares for chain %s does not match the residues "
            "in its coordinates, so any that are missing from inside it are not built "
            "and the chain is bonded across the gap. Look at the prepared structure.",
            ", ".join(chains))
    return chains


def _drop_untemplated_gaps(fixer) -> None:
    """Cancel rebuilds of residues PDBFixer has no chemical template for.

    ``fixer.missingResidues`` maps an insertion point to the residue names to
    build there. A name with no template cannot be built; leaving it scheduled
    raises an ``AttributeError`` from deep inside ``addMissingAtoms`` that names
    nothing useful. Entries are dropped in place, so the surviving insertion
    indices stay consistent with the topology they were counted against.
    """
    missing = getattr(fixer, "missingResidues", None)
    if not missing:
        return

    # _getTemplate is PDBFixer's own lookup, and covers definitions downloaded
    # for non-standard components as well as the built-in set. Fall back to the
    # public dict if a future version drops the private helper.
    lookup = getattr(fixer, "_getTemplate", None)
    if lookup is None:
        lookup = getattr(fixer, "templates", {}).get

    pruned: dict = {}
    dropped: dict[str, int] = {}
    for insertion_point, names in missing.items():
        buildable = []
        for name in names:
            if lookup(name) is None:
                dropped[name] = dropped.get(name, 0) + 1
            else:
                buildable.append(name)
        if buildable:
            pruned[insertion_point] = buildable

    if not dropped:
        return

    summary = ", ".join(
        f"{name} ({count})" if count > 1 else name
        for name, count in sorted(dropped.items())
    )
    logger.info(
        "Not rebuilding %s: the deposited sequence lists them but no chemical "
        "template is available, which is expected for components removed as "
        "heterogens. The chain is prepared with those positions left as a gap.",
        summary,
    )
    fixer.missingResidues = pruned


def _drop_terminal_extensions(fixer, *, build_termini: bool = False,
                              ignoring: frozenset[str] = frozenset()) -> None:
    """Build gaps between resolved residues; do not extend a chain past its end.

    ``findMissingResidues`` compares SEQRES against what was modelled, so every
    unresolved residue is scheduled -- including the ones before the first and
    after the last that anyone could see. Those two cases are not the same
    thing.

    A gap between two resolved residues is a loop: both ends are pinned, and
    what is built has to reach from one to the other. A run past the last
    resolved residue is a disordered terminus, anchored at one end and free at
    the other, and what gets built walks wherever the builder puts it.

    6B73 is the case. SEQRES declares about 429 residues per receptor copy and
    281 and 269 were modelled, so 137 and 149 were scheduled -- mostly
    terminal. The built chains reached 54 and 59 nm from the structure, giving
    a "protein" 51 nm across for 1,104 residues, and `addMembrane` then spent
    ten minutes packing lipids across that face before failing with a NaN that
    named none of this. Its two nanobody chains, whose gaps are internal, were
    built correctly and stayed within 7 nm.

    Residues nobody observed are not restored by guessing where they went. The
    ones dropped here are named, because a methods section should say the
    termini were not modelled.
    """
    missing = getattr(fixer, "missingResidues", None)
    if not missing or build_termini:
        return

    # A ligand kept through the repair is not part of the chain it is
    # written in: counted, a run past the last residue would sit inside the
    # chain and be built as a loop.
    try:
        lengths = {
            index: sum(1 for residue in chain.residues()
                       if not ignoring or residue.name.upper() not in ignoring)
            for index, chain in enumerate(fixer.topology.chains())
        }
    except (AttributeError, TypeError):
        return

    kept: dict = {}
    dropped: dict[int, int] = {}
    for insertion_point, names in missing.items():
        try:
            chain_index, offset = insertion_point
        except (TypeError, ValueError):
            kept[insertion_point] = names
            continue
        length = lengths.get(chain_index)
        # Offset 0 inserts before the first resolved residue; offset == length
        # appends after the last. Everything between is a gap with an anchor
        # at both ends.
        if length is not None and 0 < offset < length:
            kept[insertion_point] = names
        else:
            dropped[chain_index] = dropped.get(chain_index, 0) + len(names)

    if not dropped:
        return

    summary = ", ".join(
        f"chain {index}: {count}" for index, count in sorted(dropped.items())
    )
    logger.info(
        "Not building %d unresolved residue(s) at chain termini (%s). They "
        "were never observed, and a terminus has an anchor at one end only, "
        "so what is built there is placed rather than determined. Internal "
        "gaps, which are pinned at both ends, are built as usual. Pass "
        "setup.build_missing_termini: true to build them anyway.",
        sum(dropped.values()), summary,
    )
    fixer.missingResidues = kept


#: One-letter to three-letter, for reading the convention people write
#: mutations in. PDBFixer wants three letters "to avoid possible
#: ambiguities", which is the same reason this refuses anything it cannot
#: place in the table rather than guessing.
ONE_TO_THREE = {
    "A": "ALA", "R": "ARG", "N": "ASN", "D": "ASP", "C": "CYS",
    "Q": "GLN", "E": "GLU", "G": "GLY", "H": "HIS", "I": "ILE",
    "L": "LEU", "K": "LYS", "M": "MET", "F": "PHE", "P": "PRO",
    "S": "SER", "T": "THR", "W": "TRP", "Y": "TYR", "V": "VAL",
}


def parse_mutation(text: str) -> tuple[str, int, str]:
    """Read a mutation, in either convention, as (from, number, to).

    Biochemistry writes ``L99A``; PDBFixer wants ``LEU-99-ALA``. Both are
    accepted, because the first is what appears in every paper about the
    cavity this was written for and the second is what the library
    underneath needs.
    """
    cleaned = text.strip().upper()
    if "-" in cleaned:
        parts = cleaned.split("-")
        if len(parts) != 3 or not parts[1].isdigit():
            raise StudyError(
                f"{text!r} is not a mutation. The long form is "
                "ORIGINAL-NUMBER-NEW, as in LEU-99-ALA."
            , code="setup.structure.mutation_unparseable", given=text, accepted_forms=["L99A", "LEU-99-ALA"])
        return parts[0], int(parts[1]), parts[2]

    if len(cleaned) < 3 or not cleaned[0].isalpha() \
            or not cleaned[-1].isalpha():
        raise StudyError(
            f"{text!r} is not a mutation. The short form is a one-letter "
            "original, a residue number and a one-letter replacement, as in "
            "L99A."
        , code="setup.structure.mutation_unparseable", given=text, accepted_forms=["L99A", "LEU-99-ALA"])
    digits = cleaned[1:-1]
    if not digits.isdigit():
        raise StudyError(
            f"{text!r} is not a mutation: {digits!r} is not a residue number."
        , code="setup.structure.mutation_unparseable", given=text, accepted_forms=["L99A", "LEU-99-ALA"])
    for letter in (cleaned[0], cleaned[-1]):
        if letter not in ONE_TO_THREE:
            raise StudyError(
                f"{text!r} names {letter!r}, which is not one of the twenty "
                "amino acids. Write the three-letter form if the residue is "
                "nonstandard."
            , code="setup.structure.mutation_unparseable", given=text, accepted_forms=["L99A", "LEU-99-ALA"])
    return ONE_TO_THREE[cleaned[0]], int(digits), ONE_TO_THREE[cleaned[-1]]


def _check_mutation_matches(topology, chain_id: str,
                            original: str, number: int, text: str) -> None:
    """That the residue being replaced is the one the study named.

    PDBFixer applies what it is told. A study asking for L99A against a
    structure numbered from a different construct would mutate whatever
    sits at 99, quietly, and every result afterwards would describe a
    protein nobody meant to simulate. The residue number is the part most
    likely to be wrong, because it travels between constructs and
    depositions while the name does not.
    """
    for chain in topology.chains():
        if str(chain.id) != str(chain_id):
            continue
        for residue in chain.residues():
            if int(residue.id) == number:
                if residue.name.upper() != original:
                    raise StudyError(
                        f"{text} asks to replace {original} at {number} of "
                        f"chain {chain_id}, but that position holds "
                        f"{residue.name}. Either the numbering differs from "
                        "the one the mutation was written against, or the "
                        "mutation names the wrong residue; applying it "
                        "either way would simulate a protein nobody chose."
                    , code="setup.structure.mutation_mismatch", mutation=text, found=original, position=number)
                return
        raise StudyError(
            f"{text} names residue {number} of chain {chain_id}, which this "
            "structure does not contain."
        , code="setup.structure.mutation_mismatch", mutation=text, position=number)
    raise StudyError(
        f"{text} names chain {chain_id!r}, which this structure does not "
        "contain."
    , code="setup.structure.chain_unknown", given=chain_id)


#: The protonation states a residue may be given in place of setup's own
#: choice, by the residue it is; the names are OpenMM's variants, which the
#: force fields it ships have templates for.
RESIDUE_STATES: dict[str, tuple[str, ...]] = {
    "HIS": ("HID", "HIE", "HIP"),
    "ASP": ("ASH", "ASP"),
    "GLU": ("GLH", "GLU"),
    "LYS": ("LYN", "LYS"),
}

#: What each of those states is, in words a form can show beside it.
RESIDUE_STATE_MEANING: dict[str, str] = {
    "HID": "neutral, hydrogen on ND1",
    "HIE": "neutral, hydrogen on NE2",
    "HIP": "charged, hydrogens on both",
    "ASH": "neutral",
    "ASP": "charged",
    "GLH": "neutral",
    "GLU": "charged",
    "LYN": "neutral",
    "LYS": "charged",
}

_RESIDUE_KEY = re.compile(r"^\s*([A-Za-z0-9]{1,4})\s*:\s*(-?\d+)([A-Za-z]?)\s*$")


def parse_residue_states(states: Any) -> dict[tuple[str, str, str], str]:
    """``{"A:57": "HIP"}`` as ``{("A", "57", ""): "HIP"}``, each key read as
    chain, number and insertion code; refused where a key is not one."""
    parsed: dict[tuple[str, str, str], str] = {}
    for key, state in dict(states or {}).items():
        found = _RESIDUE_KEY.match(str(key))
        if not found:
            raise StudyError(
                f"setup.residue_states names residue {key!r}, which is not a chain "
                "and a number: write it as A:57, or A:184A for an inserted residue.",
                code="setup.structure.residue_state_unparseable",
                given=str(key), accepted_forms=["A:57", "A:184A"])
        chain, number, insertion = found.groups()
        parsed[(chain, str(int(number)), insertion.upper())] = str(state).strip().upper()
    return parsed


def _apply_residue_states(fixer: Any, states: dict[tuple[str, str, str], str]) -> list[str]:
    """Have PDBFixer place each named residue's hydrogens for the state asked.

    PDBFixer chooses a variant for every residue as it adds hydrogens, and
    asks one method which to use; that method is wrapped here, for the
    residues named, and asked as before for the rest. Checked first: every
    residue named is in the structure and can take the state asked for.
    """
    if not states:
        return []
    by_key = {}
    for residue in fixer.topology.residues():
        key = (str(residue.chain.id), str(residue.id).strip(),
               str(getattr(residue, "insertionCode", "") or "").strip().upper())
        by_key[key] = residue
    chosen: dict[Any, str] = {}
    applied: list[str] = []
    for key, state in states.items():
        said = f"{key[0]}:{key[1]}{key[2]}"
        residue = by_key.get(key)
        if residue is None:
            chains = sorted({str(c.id) for c in fixer.topology.chains()})
            raise StudyError(
                f"setup.residue_states names {said}, and the structure has no residue "
                f"numbered {key[1]}{key[2]} in a chain {key[0]} (its chains: "
                f"{', '.join(chains)}). Residues are named as the structure numbers "
                "them, after any chains were left out.",
                code="setup.structure.residue_state_unmatched",
                given=said, chains=chains)
        permitted = RESIDUE_STATES.get(residue.name.upper())
        if not permitted or state not in permitted:
            allowed = permitted or ()
            raise StudyError(
                f"setup.residue_states asks for {said} ({residue.name}) as {state}, "
                + (f"which it cannot take: {residue.name} takes {', '.join(allowed)}."
                   if allowed else
                   f"and a {residue.name} has no protonation state to choose; "
                   "only HIS, ASP, GLU and LYS do."),
                code="setup.structure.residue_state_not_permitted",
                given=state, permitted=list(allowed))
        chosen[residue] = state
        applied.append(f"{said} {residue.name} as {state}")

    describe = getattr(fixer, "_describeVariant", None)
    if describe is None:
        raise BackendUnavailable(
            "setup.residue_states needs PDBFixer to say which hydrogens each residue "
            "gets, and this PDBFixer does not: update it (conda install -c "
            "conda-forge pdbfixer).", code="environment.backend.missing")

    def variant(residue, definitions):
        if residue in chosen:
            return chosen[residue]
        return describe(residue, definitions)

    fixer._describeVariant = variant
    return applied


#: What a modified residue carries that its standard equivalent does not, for
#: the common ones. Said when it is replaced: a phosphoserine simulated as a
#: serine has lost the phosphate and its charge, which is usually the point of
#: the study. Everything else is said in general terms.
#: each as (the residue it is usually replaced by, what is then lost).
_WHAT_A_REPLACEMENT_LOSES = {
    "MSE": ("MET", "its selenium becomes sulfur"),
    "SEP": ("SER", "its phosphate is not kept"),
    "TPO": ("THR", "its phosphate is not kept"),
    "PTR": ("TYR", "its phosphate is not kept"),
    "SEC": ("CYS", "its selenium becomes sulfur"),
    "HYP": ("PRO", "its hydroxyl is not kept"),
    "MLY": ("LYS", "its methyl groups are not kept"),
    "M3L": ("LYS", "its methyl groups are not kept"),
    "ALY": ("LYS", "its acetyl is not kept"),
    "KCX": ("LYS", "its carbamate is not kept"),
    "CSO": ("CYS", "its oxidation is not kept"),
    "CSD": ("CYS", "its oxidation is not kept"),
    "OCS": ("CYS", "its oxidation is not kept"),
    "CME": ("CYS", "its disulfide adduct is not kept"),
    "CSX": ("CYS", "its oxidation is not kept"),
    "CSS": ("CYS", "its sulfur adduct is not kept"),
    "CGU": ("GLU", "its second carboxyl is not kept"),
    "TYS": ("TYR", "its sulfate is not kept"),
    "LLP": ("LYS", "its pyridoxal phosphate is not kept"),
    "PCA": ("GLU", "its ring is opened"),
    "FME": ("MET", "its formyl is not kept"),
    "SMC": ("CYS", "its methyl is not kept"),
    "CIR": ("ARG", "it becomes an arginine"),
    "NLE": ("LEU", "it becomes a leucine"),
    "ABA": ("ALA", "it becomes an alanine"),
    "AIB": ("ALA", "its second methyl is not kept"),
    "ORN": ("LYS", "it becomes a lysine, one carbon longer"),
}

#: The D amino acids PDBFixer replaces with their L forms.
_D_RESIDUES = frozenset({"DAL", "DAR", "DAS", "DCY", "DGL", "DGN", "DHI", "DIL",
                         "DLE", "DLY", "DPN", "DPR", "DSG", "DSN", "DTH", "DTR",
                         "DTY", "DVA"})


def _refuse_one_written_away_from_its_chain(fixer) -> None:
    """Refuse a residue bonded into a chain and written elsewhere in the file.

    Some programs write every HETATM last. The repair goes by the file's
    order: such a phosphoserine or chromophore was removed as a heterogen, or
    taken for a ligand, and its chain bonded across the place it left.
    """
    from openmm import unit

    from fastmdxplora.setup.heterogens import _SURELY_POLYMER, Atom, _bonds_of

    at = fixer.positions.value_in_unit(unit.angstrom) \
        if hasattr(fixer.positions, "value_in_unit") else fixer.positions
    beside = _bonded_into_a_chain(fixer)
    rows: dict[tuple, list] = {}
    of = {}
    for residue in fixer.topology.residues():
        name = (residue.name or "").strip().upper()
        if name in _UNREMARKABLE_RESIDUES or name == "HOH":
            continue
        key = (name, residue.chain.index, residue.index, "")
        of[key] = residue
        rows[key] = [Atom(a.name, *key, "", 1.0, getattr(a.element, "symbol", "").upper(),
                          *(float(x) for x in at[a.index])) for a in residue.atoms()]
    some = {key for key, residue in of.items()
            if key[0] not in _SURELY_POLYMER and id(residue) not in beside}
    if not some:
        return
    found = []
    for key, bonds in _bonds_of(some, rows).items():
        ends = {"C" if theirs in ("C", "O3'", "O3*") else "N" for _mine, other, theirs in bonds
                if other[0] in _SURELY_POLYMER and theirs in ("C", "O3'", "O3*", "N", "P")}
        if len(ends) == 2:
            found.append(f"{of[key].name} {':'.join(_numbered(of[key]))}")
    if not found:
        return
    raise StudyError(
        f"{_and_said(found)} {'is' if len(found) == 1 else 'are'} bonded into a chain, to "
        "the residues before and after, and written in another part of the file. The chain "
        "is prepared in the file's order, so it would be simulated with a hole there.\n\n"
        "Move the residue's lines to their place in the chain, between the residues it is "
        "bonded to, with the chain's letter, and prepare again.",
        code="setup.structure.residue_out_of_place", residues=list(found))


def _refuse_a_chain_s_residue_as_the_ligand(found: list[str]) -> None:
    """Refuse a ligand's file for a residue the chain is bonded to on both sides."""
    if not found:
        return
    raise StudyError(
        f"{_and_said(found)} {'is' if len(found) == 1 else 'are'} bonded into a chain, "
        "to the residues before and after, and `setup.ligand` describes a free molecule. "
        "Simulated so, the chain would have a hole where it was, with the molecule loose "
        "in it.\n\n"
        "Leave out `setup.ligand` for it, and keep it in the chain "
        "(`setup.keep_heterogens: true`) with a force field that has parameters for it, "
        "named as its own files (`setup.force_field`); or take it out of the structure "
        "yourself and say so in the paper.",
        code="setup.structure.residue_unreplaceable", residues=list(found))


def _refuse_what_cannot_be_replaced(found: list[str], *, keep_water: bool) -> None:
    """Refuse a chain holding a residue that can be neither kept nor replaced."""
    if not found:
        return
    raise StudyError(
        f"{_and_said(found)} {'is' if len(found) == 1 else 'are'} bonded into a "
        "chain, and no force field here describes "
        f"{'it' if len(found) == 1 else 'them'}, nor does PDBFixer hold a "
        "standard residue to put in "
        f"{'its' if len(found) == 1 else 'their'} place. Removing "
        f"{'it' if len(found) == 1 else 'them'} would leave a hole in the chain "
        "and simulate a protein the structure does not hold.\n\n"
        "Either take the residue out of the structure yourself and say so in "
        "the paper, or keep it (`setup.keep_heterogens: true`"
        + (", `setup.keep_water: true`" if keep_water else "")
        + ") with a force field that has parameters for it, named as its own "
        "files (`setup.force_field`). A structure that already carries its "
        "own hydrogens, given as `setup.fixed_pdb`, is prepared as it stands, "
        "without PDBFixer.",
        code="setup.structure.residue_unreplaceable", residues=list(found))


def _replaceable(fixer) -> list:
    """Every residue PDBFixer would put a standard one in place of."""
    fixer.findNonstandardResidues()
    return [residue for residue, standard in getattr(fixer, "nonstandardResidues", []) or []
            if str(standard).strip().upper() != (residue.name or "").strip().upper()]


def _refuse_a_modification_the_study_did_not_choose(modified: list, *,
                                                    stated: bool) -> None:
    """Refuse to replace a modification that carries the chemistry.

    A phosphoserine simulated as a serine is a different molecule with a
    different charge, and that is usually what the study is about. The
    replacement is the right default for a selenomethionine and the wrong
    one here, so it is a question rather than a warning: the study says
    `setup.replace_nonstandard_residues` either way, and the record then
    carries the answer.
    """
    if stated:
        return
    carrying = []
    for residue in modified:
        name = (residue.name or "").strip().upper()
        if name not in CHANGES_THE_CHEMISTRY or name not in _WHAT_A_REPLACEMENT_LOSES:
            continue
        standard = _WHAT_A_REPLACEMENT_LOSES[name][0]
        carrying.append(f"{residue.name} {':'.join(_numbered(residue))} "
                        f"({_replacement_said(name, standard)})")
    if not carrying:
        return
    raise StudyError(
        f"{_and_said(carrying)} would be replaced by the standard residue, and "
        "what it carries is usually the point of the study, so this is not "
        "decided by a default.\n\n"
        "Say `setup.replace_nonstandard_residues: true` to simulate the "
        "standard residue, which is what every preparation tool does.\n\n"
        "To simulate the residue as the structure holds it, say "
        "`setup.replace_nonstandard_residues: false` with "
        "`setup.keep_heterogens: true` (which keeps every other non-polymer "
        "component of the file as well) and a force field that describes it. "
        "Of the force fields shipped with OpenMM only "
        "`setup.force_field: [charmm36_2024.xml, charmm36_2024/water.xml]` "
        "holds SEP, TPO and PTR, and the hydrogens in your file decide "
        "whether the phosphate is singly or doubly charged; the others here "
        "have parameters for none of these residues, and you would have to "
        "supply them. Hydrogens are the other half: PDBFixer adds them from "
        "the Chemical Component Dictionary, which it fetches. A structure "
        "that already carries its own hydrogens, given as "
        "`setup.fixed_pdb`, is prepared without PDBFixer and so without "
        "that fetch.",
        code="setup.structure.modification_replaced", residues=list(carrying))


def _and_said(items: list[str]) -> str:
    return " and ".join([", ".join(items[:-1]), items[-1]]) if len(items) > 1 else items[0]


def _replacement_said(name: str, standard: str) -> str:
    """What is lost where ``name`` is simulated as ``standard``.

    From the residue it is actually replaced by, which a MODRES record can
    make another than the usual one: an ornithine said to be an alanine is
    not a lysine one carbon longer.
    """
    name, standard = name.strip().upper(), standard.strip().upper()
    if name in _D_RESIDUES:
        return "it is named for the L form, at the D coordinates it was deposited at"
    usual, said = _WHAT_A_REPLACEMENT_LOSES.get(name, (None, None))
    if usual == standard and said:
        return said
    return f"its side chain becomes that of {standard}" if usual \
        else f"what distinguishes it from {standard} is not kept"


def _numbered(residue: Any) -> tuple[str, str]:
    """A residue's chain and number, insertion code included."""
    return (str(getattr(getattr(residue, "chain", None), "id", "")).strip(),
            f"{getattr(residue, 'id', '')}{getattr(residue, 'insertionCode', '') or ''}".strip())


def _scheduled(fixer: Any) -> int:
    """How many whole residues PDBFixer is to build."""
    return sum(len(names) for names in (getattr(fixer, "missingResidues", None) or {}).values())


def _what_is_built(fixer: Any, replaced: "list[tuple[tuple[str, str], str]]",
                   remade: "set[tuple[str, str]]", ends: int) -> dict[str, Any]:
    """What the repair is about to build, for the record: heavy atoms absent
    from residues that are there, whole residues absent from a chain, those at
    chain ends left unbuilt (``ends``), and the modified residues replaced.
    The atoms a replaced or mutated residue (``remade``) is given are not
    missing from the structure, and are not counted. The Methods said that
    missing heavy atoms were built of every structure, one with none missing
    included."""
    lacking: dict[tuple[Any, str, str], int] = {}
    for part in (fixer.missingAtoms, fixer.missingTerminals):
        for residue, atoms in part.items():
            where = _numbered(residue)
            if where not in remade:
                # Two chains can share a name, or have none.
                key = (getattr(getattr(residue, "chain", None), "index", None), *where)
                lacking[key] = lacking.get(key, 0) + len(atoms)
    return {"heavy_atoms": sum(lacking.values()), "in_residues": len(lacking),
            "residues": _scheduled(fixer), "ends_not_built": int(ends),
            "replaced": [said for _where, said in replaced]}


#: What a seed of 0 becomes where OpenMM would read it as "choose one".
SEED_FOR_ZERO = 2147483647


def _a_seed_openmm_reads_as_one(seed: int | None) -> int | None:
    """`seed`, with 0 turned into a seed: OpenMM reads 0 as a request to
    choose one, and a preparation given 0 then repeated everything but the
    dynamics that relieve clashes."""
    if seed is None:
        return None
    return int(seed) or SEED_FOR_ZERO


def _refuse_the_chains_residues(fixer, *, around: "frozenset[str]",
                                explained: "tuple[str, ...]", keep_heterogens: bool,
                                keep_water: bool, replace_nonstandard: bool,
                                replace_stated: bool) -> list:
    """Refuse a residue of the chains that can be neither simulated as it is
    nor replaced as asked; the modified residues to replace, else."""
    _refuse_one_written_away_from_its_chain(fixer)
    # Before anything is removed: these are the residues of the chains, and
    # the removal is what used to take them.
    in_the_chain = _modified_in_the_chain(fixer)
    modified: list = in_the_chain if replace_nonstandard else []
    # Asked of every residue that would be replaced: the chains' always, and
    # a free one (a phosphoserine as a ligand) where the heterogens are kept
    # and it is not removed first.
    if replace_nonstandard:
        _refuse_a_modification_the_study_did_not_choose(
            _replaceable(fixer) if keep_heterogens else in_the_chain,
            stated=replace_stated)
    else:
        _refuse_a_modification_left_as_it_is(in_the_chain,
                                             keep_heterogens=keep_heterogens)
    _refuse_a_chain_s_residue_as_the_ligand(
        _unreplaceable_in_the_chain(fixer, modified, around, described=True))
    if not keep_heterogens:
        _refuse_what_cannot_be_replaced(
            _unreplaceable_in_the_chain(fixer, modified, around, explained),
            keep_water=keep_water)
    return modified


def refuse_before_the_repair(input_pdb: str, *, keep_heterogens: bool, keep_water: bool,
                             reinstated: "tuple[str, ...]", explained: "tuple[str, ...]",
                             replace_nonstandard: bool, replace_stated: bool,
                             mutations: "tuple[str, ...]" = (), **_rest: Any) -> None:
    """The repair's own refusals of a chain's residues, over the structure as
    it is read, with nothing built or written: under a second, where the repair
    can take minutes. Nothing is said without PDBFixer, nor where a mutation
    changes the residues first."""
    if mutations:
        return
    try:
        from pdbfixer import PDBFixer
    except ImportError:
        return
    _refuse_the_chains_residues(
        PDBFixer(filename=str(input_pdb)),
        around=frozenset(str(name).upper() for name in reinstated), explained=explained,
        keep_heterogens=keep_heterogens, keep_water=keep_water,
        replace_nonstandard=replace_nonstandard, replace_stated=replace_stated)


def fix_pdb_with_pdbfixer(
    input_pdb: str,
    output_pdb: str,
    *,
    ph: float = 7.0,
    mutations: "tuple[str, ...] | list[str]" = (),
    mutation_chain: str | None = None,
    build_missing_termini: bool = False,
    keep_heterogens: bool = False,
    keep_water: bool = False,
    reinstated: tuple[str, ...] = (),
    explained: tuple[str, ...] = (),
    replace_nonstandard: bool = True,
    replace_stated: bool = True,
    residue_states: dict[str, str] | None = None,
    complex_pdb: str | None = None,
    seed: int | None = None,
    audit=None,
    built: dict[str, Any] | None = None,
) -> list[str]:
    """Strict PDBFixer wrapper: raises on failure.

    Returns what ``residue_states`` set, one line per residue, so the
    record can say it.

    Parameters
    ----------
    input_pdb : path-like
        Input PDB file path.
    output_pdb : path-like
        Where to write the fixed PDB. Parent directories are created.
    replace_stated : bool, default True
        Whether the study said what to do about modified residues. False, a
        modification that carries a charge or a cofactor is refused rather
        than replaced by a default (:func:`_refuse_a_modification_the_study_did_not_choose`).
    built : dict, optional
        Filled with what was absent and is built (:func:`_what_is_built`).
    ph : float, default 7.0
        pH for hydrogen placement. Determines protonation state of
        titratable residues (Asp, Glu, His, Lys, etc.) via PDBFixer's
        residue-template library.
    keep_heterogens : bool, default False
        If True, retain non-standard residues (ligands, cofactors,
        ions). Default removes them.
    keep_water : bool, default False
        If True (and ``keep_heterogens=False``), retain crystallographic
        waters during heterogen removal. Has no effect when
        ``keep_heterogens=True``.
    reinstated : tuple of str
        The components re-added afterwards with their own parameters. They
        stay in the structure while missing residues and atoms are built,
        so nothing is built into their place, and are taken out before the
        hydrogens are added.
    complex_pdb : path-like, optional
        Where to write the repaired structure with those components still
        in it, hydrogens added, for their pKa.
    seed : int, optional
        Seeds the dynamics PDBFixer runs when an atom it built is left within
        0.13 nm of another, so a repair can be repeated. Unseeded, those
        dynamics drew their own random numbers, and one `setup.random_seed`
        could give two structures.

    Raises
    ------
    ImportError
        If ``pdbfixer`` or ``openmm`` is not installed. Install the
        ``[md]`` extras: ``pip install fastmdxplora[md]``, or
        better via conda: ``conda install -c conda-forge pdbfixer openmm``.
    FileNotFoundError
        If ``input_pdb`` doesn't exist.
    Exception
        Re-raises any error from PDBFixer (residue identification
        failures, malformed input, etc.).

    Notes
    -----
    Provides a clean PDBFixer wrapper with the
    ``fix_pdb_with_pdbfixer`` exactly so users moving between the two
    tools see identical results.
    """
    try:
        from openmm.app import PDBFile
        from pdbfixer import PDBFixer
    except ImportError as exc:
        raise BackendUnavailable(
            "fix_pdb_with_pdbfixer requires pdbfixer and openmm. Install "
            "via conda (recommended): conda install -c conda-forge "
            "pdbfixer openmm — or via pip with the optional [setup] "
            "extras: pip install fastmdxplora[md]."
        , code="environment.backend.missing") from exc

    inp = Path(input_pdb)
    out = Path(output_pdb)

    if not inp.exists():
        raise MissingPathError(f"Input PDB not found: {inp}", code="environment.path.not_found")

    logger.info("Fixing PDB with PDBFixer: %s (pH=%s)", inp, ph)

    fixer = PDBFixer(filename=str(inp))
    from fastmdxplora.setup.audit import observe_fixer, residue_identity

    observe_fixer(audit, "pdbfixer_input", fixer)

    # Before anything is removed or rebuilt, because a mutation is stated
    # against the deposited numbering and removeHeterogens can renumber
    # nothing but findMissingResidues can rebuild into the gap a mutation
    # was meant to sit in.
    mutated: set[tuple[str, str]] = set()
    if mutations:
        chain_id = mutation_chain
        if chain_id is None:
            first = next(iter(fixer.topology.chains()), None)
            if first is None:
                raise StudyError(
                    "A mutation was asked for and the structure has no "
                    "chains to apply it to."
                , code="setup.structure.chain_unknown")
            chain_id = str(first.id)

        applied = []
        for text in mutations:
            original, number, replacement = parse_mutation(str(text))
            _check_mutation_matches(
                fixer.topology, chain_id, original, number, str(text))
            applied.append(f"{original}-{number}-{replacement}")
            mutated.add((str(chain_id).strip(), str(number).strip()))

        logger.info(
            "Mutating chain %s: %s. The replacement side chain is placed "
            "geometrically, not modelled: PDBFixer's own documentation says "
            "it cannot guarantee a good model, so equilibration is doing "
            "more work here than it does for a deposited structure.",
            chain_id, ", ".join(applied),
        )
        fixer.applyMutations(applied, chain_id)
        if built is not None:
            built["mutated"] = {"chain": chain_id, "applied": list(applied)}
        observe_fixer(audit, "apply_mutations", fixer,
                      {"chain": chain_id, "applied": applied})

    around = frozenset(str(name).upper() for name in reinstated)
    modified = _refuse_the_chains_residues(
        fixer, around=around, explained=explained, keep_heterogens=keep_heterogens,
        keep_water=keep_water, replace_nonstandard=replace_nonstandard,
        replace_stated=replace_stated)
    if not keep_heterogens:
        removed = _heterogen_residue_counts(fixer.topology, modified)
        with _protect_capping_groups(fixer.topology) as caps:
            _remove_heterogens(fixer, keep_water=keep_water, sparing=around,
                               modified=modified)
        if caps:
            logger.info(
                "Kept %s: capping groups terminate the chain and are part of "
                "the molecule, not heterogens.", ", ".join(sorted(caps)))
        report_removed_heterogens(removed, reinstated=reinstated,
                                  explained=explained)
        observe_fixer(audit, "remove_heterogens", fixer,
                      {"keep_water": keep_water, "protected_caps": sorted(caps),
                       "input_heterogen_counts": removed, "reinstated": reinstated,
                       "explained": explained})
    unmatched = _find_missing_residues(fixer, modified)
    observe_fixer(audit, "detected_missing_residues", fixer,
                  lambda: {
                      "scheduled": [
                          {"chain_index": key[0], "insertion_index": key[1],
                           "resnames": value}
                          for key, value in fixer.missingResidues.items()
                      ]
                  })

    # removeHeterogens() deletes components from the topology but not from
    # SEQRES, so findMissingResidues() reads the hole they leave as unresolved
    # polymer and schedules it for rebuilding. PDBFixer holds no template for a
    # component it has just discarded, and dies inside addMissingAtoms with
    # "'NoneType' object has no attribute 'topology'" -- a message that names
    # neither the residue nor the cause. 6LU7 reaches it, because its inhibitor
    # chain interleaves standard residues with 010, 02J and PJE.
    #
    # The scheduled rebuilds are pruned rather than the calls reordered.
    # Calling findMissingResidues() before removeHeterogens() also clears the
    # crash, but its keys are (chain index, residue index) counted on the
    # topology that still holds the heterogens; removing them afterwards shifts
    # every later index down by one, and a genuinely unresolved loop is then
    # rebuilt at the wrong place -- appended to the chain terminus instead of
    # inserted into its gap. That failure is silent, and a quietly wrong
    # structure is worse than a loud crash.
    if built is not None and modified:
        built["sequence_not_matched"] = unmatched
    _drop_untemplated_gaps(fixer)
    wanted = _scheduled(fixer)
    _drop_terminal_extensions(fixer, build_termini=build_missing_termini,
                              ignoring=around)
    ends = wanted - _scheduled(fixer)
    observe_fixer(audit, "missing_residue_schedule", fixer,
                  lambda: {
                      "scheduled": [
                          {"chain_index": key[0], "insertion_index": key[1],
                           "resnames": value}
                          for key, value in fixer.missingResidues.items()
                      ],
                      "build_missing_termini": build_missing_termini,
                      "note": "Existing missing-residue filters have already run.",
                  })

    # Modified residues are part of the polymer, not ligands: a selenomethionine
    # or an oxidised cysteine belongs in the chain. Left in place they reach the
    # heterogen classifier, which can only refuse them, and a structure with a
    # single modified cysteine becomes unusable. PDBFixer substitutes the
    # standard equivalent, which is the ordinary preparation choice and what
    # every comparable tool does.
    replaced: list[tuple[tuple[str, str], str]] = []
    if replace_nonstandard:
        fixer.findNonstandardResidues()
        substitutions = [(residue, standard) for residue, standard
                         in getattr(fixer, "nonstandardResidues", []) or []
                         if residue.name.upper() not in around
                         # A glycosylation site is named for the residue it
                         # already is: nothing is replaced, nothing is lost.
                         and residue.name.upper() != str(standard).strip().upper()]
        fixer.nonstandardResidues = substitutions
        if substitutions:
            replaced = [(_numbered(residue),
                         f"{residue.name} {':'.join(_numbered(residue))} to {standard} "
                         f"({_replacement_said(residue.name, standard)})")
                        for residue, standard in substitutions]
            # A warning, not a note: the modification is often what the study
            # is about, and the structure simulated no longer carries it.
            logger.warning(
                "Replaced %d modified residue(s) with their standard equivalents, "
                "with what each change costs: %s. "
                "To simulate one as it stands, both "
                "setup.replace_nonstandard_residues: false and "
                "setup.keep_heterogens: true are needed, with a force field that "
                "describes the residue; without the second it is removed and "
                "leaves a gap in the chain.",
                len(substitutions),
                "; ".join(said for _where, said in replaced),
            )
            observe_fixer(
                audit,
                "nonstandard_substitution_requests",
                fixer,
                lambda: {
                    "substitutions": [
                        {"residue": residue_identity(residue), "standard": standard}
                        for residue, standard in substitutions
                    ]
                },
            )
            fixer.replaceNonstandardResidues()
            observe_fixer(audit, "replace_nonstandard_residues", fixer)

    fixer.findMissingAtoms()
    observe_fixer(audit, "missing_atom_requests", fixer,
                  lambda: {
                      "missing_atoms": [
                          {"residue": residue_identity(residue),
                           "atoms": [atom.name for atom in atoms]}
                          for residue, atoms in fixer.missingAtoms.items()
                      ],
                      "terminal_atoms": [
                          {"residue": residue_identity(residue), "atoms": atoms}
                          for residue, atoms in fixer.missingTerminals.items()
                      ],
                  })
    if built is not None:
        built.update(_what_is_built(
            fixer, replaced, mutated | {where for where, _said in replaced}, ends))
    # 0 is OpenMM's request for a seed rather than a seed, and the clash
    # relief here runs dynamics: a study that gave `setup.random_seed: 0`
    # repeated everything but these.
    fixer.addMissingAtoms(seed=_a_seed_openmm_reads_as_one(seed))
    observe_fixer(audit, "add_missing_atoms", fixer)
    if complex_pdb is not None:
        _write_complex(fixer, Path(complex_pdb), ph)
    _delete_residues(fixer, [residue for residue in fixer.topology.residues()
                             if residue.name.upper() in around])
    applied = _apply_residue_states(fixer, parse_residue_states(residue_states))
    if applied:
        logger.info("Protonation states set by hand: %s.", "; ".join(applied))
    observe_fixer(audit, "explicit_protonation_choices", fixer, {"applied": applied})
    fixer.addMissingHydrogens(pH=float(ph))
    observe_fixer(audit, "add_missing_hydrogens", fixer,
                  {"ph": float(ph), "explicit_choices": applied,
                   "notice": "Observed hydrogen additions do not independently "
                             "verify chemical protonation states."})

    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        PDBFile.writeFile(fixer.topology, fixer.positions, f, keepIds=True)
    logger.info(" - wrote fixed PDB to %s", out)
    return applied
