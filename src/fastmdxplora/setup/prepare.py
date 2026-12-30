"""System preparation: solvate, ionize, parameterize.

Takes a fully-protonated PDB (typically the output of PDBFixer) and
produces a simulation-ready OpenMM ``System`` together with a starting
``State`` and a topology PDB. The outputs are serialized to disk so the
simulation phase can load them without re-doing any of this work.

Pipeline
--------
  1. Load the topology + positions from the prepared PDB.
  2. Build an OpenMM ``ForceField`` from the force-field XMLs.
  3. Use ``Modeller`` to add a water box (with configurable padding) and
     ions for charge neutralization + a target ionic concentration.
  4. Call ``ForceField.createSystem(...)`` to apply parameters and obtain
     an OpenMM ``System`` with all the standard constraints/options.
  5. Build an OpenMM ``Context`` to capture the initial ``State``
     (positions, velocities, box vectors).
  6. Serialize ``System`` and ``State`` to XML and write a topology PDB
     of the solvated system.

Default force fields
--------------------
``forcefield: auto``, which resolves to ``amber-openff``:
``amber14-all.xml`` + ``amber14/tip3p.xml`` with TIP3P water, and
OpenFF for any small molecule. It is the default because it is the
ligand-capable choice, so a structure with a bound ligand needs no
flags. ``charmm36`` is available by name and parameterises no ligand;
this docstring named it as the default for some time, and it never was.
Override with ``forcefield`` for a registered name, or with
``force_field`` and ``water_model`` for raw OpenMM XML.

Outputs
-------
  - ``solvated.pdb`` -- topology + positions after solvation
  - ``topology.pdb`` -- alias of ``solvated.pdb`` (the canonical
    "topology" the analysis phase consumes)
  - ``system.xml`` -- serialized OpenMM ``System`` (force field applied)
  - ``state.xml`` -- serialized initial ``State``
"""

from __future__ import annotations

import math
import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from fastmdxplora.setup.forcefields import (
    available_forcefields,
    nonbonded_scheme,
    resolve_forcefield,
)
from fastmdxplora.setup.ligand import (
    _infer_net_charge,
    charges_given,
    load_ligand,
    pose_by_policy,
)
from fastmdxplora.utils.logging import get_logger
from fastmdxplora.refusals import StudyError
from fastmdxplora.refusals import MissingResultError
from fastmdxplora.refusals import BackendUnavailable

logger = get_logger("setup.prepare")


# ---------------------------------------------------------------------------
# Defaults — sensible general-purpose biomolecular MD settings
# (The default force field now lives in setup/forcefields.py, the single
# source of truth for the named force-field registry.)
# ---------------------------------------------------------------------------
DEFAULT_PADDING_NM = 2.0
DEFAULT_IONIC_STRENGTH_M = 0.15
# DEFAULT_PH is deliberately absent. It existed here, unread by anything, and
# stayed at 7.0 when the pH default became 7.4 -- an unused constant stating a
# value that is no longer true is a trap for whoever reaches for it next. The
# pH default lives in the schema, and the setup phase reads it from there.

def _refuse_an_implausible_structure(topology: Any, positions: Any, unit: Any) -> None:
    """Stop before solvating something no protein could be.

    Nothing looked at the prepared structure before it went into a box. 6B73
    arrived 51 nm across for 1,104 residues -- rebuilt terminal residues had
    walked off in every direction -- and the first anyone heard of it was
    `addMembrane` failing with a NaN after ten minutes of packing lipids
    across that face.

    A folded protein's longest dimension grows roughly as the cube root of
    its residue count: about 3 nm for 100 residues, 7 nm for 1,000, 15 nm for
    10,000. The bound here is several times that, so an elongated fibril or a
    long coiled coil passes and only a structure that is not one object at
    all is refused. Measured before solvation, because afterwards the cost of
    finding out is minutes and the message names none of the cause.
    """
    import numpy as np

    try:
        if hasattr(positions, "value_in_unit"):
            coordinates = np.asarray(
                positions.value_in_unit(unit.nanometer), dtype=float)
        else:
            coordinates = np.asarray(
                [[float(p[0]), float(p[1]), float(p[2])] for p in positions],
                dtype=float)
        residues = sum(1 for _ in topology.residues())
    except (AttributeError, TypeError, ValueError):
        return
    if coordinates.size == 0 or residues <= 0:
        return

    extent = float(np.max(coordinates.max(axis=0) - coordinates.min(axis=0)))
    plausible = 4.0 * (residues ** (1.0 / 3.0))
    if extent <= plausible:
        return

    raise StudyError(
        f"The prepared structure is {extent:.0f} nm across for {residues} "
        f"residues, where a folded structure of that size would be under "
        f"{plausible:.0f} nm. Something in it is far from everything else.\n\n"
        "The usual cause is residues rebuilt where there was nothing to "
        "rebuild from. Unresolved residues past the end of a chain are "
        "anchored at one end only, so what is built there is placed rather "
        "than determined, and it can end up anywhere; FastMDXplora does not "
        "build them unless asked, so check setup.build_missing_termini. "
        "Solvating this would produce a box big enough to hold it, which for "
        "a membrane means packing lipids across the whole face -- minutes of "
        "work to arrive at a structure nobody would recognise.\n\n"
        "Open setup/prepared.pdb and look at what is far from the rest."
    , code="setup.structure.implausible_extent")


#: How narrow each box shape is, as the ratio of its smallest periodic
#: width to the `size` OpenMM builds it from. Read off the box vectors
#: `Modeller.addSolvent` uses: a cube is (1,0,0),(0,1,0),(0,0,1); a
#: dodecahedron (1,0,0),(0,1,0),(1/2,1/2,sqrt2/2); a truncated octahedron
#: (1,0,0),(-1/3,2sqrt2/3,0),(-1/3,-sqrt2/3,sqrt6/3). OpenMM constrains the
#: *diagonal* of that matrix, so the narrowest width is the smallest
#: diagonal entry and not the edge length the padding appears to control.
NARROWEST_WIDTH_PER_SIZE: dict[str, float] = {
    "cube": 1.0,
    "dodecahedron": 2 ** 0.5 / 2,      # 0.7071
    "octahedron": 6 ** 0.5 / 3,        # 0.8165
}

#: How much room to leave above OpenMM's hard floor of twice the cutoff.
#:
#: The floor is checked on the box as solvated, and the next phase runs a
#: barostat whose whole job is to shrink it: solvation leaves a gap around
#: the solute, and closing it is a 2-3.5% linear contraction on the systems
#: measured here. A box that clears the floor by less than that cannot
#: equilibrate to the right density, however long it runs.
#:
#: Ten percent covers the contraction with room for the barostat's own
#: fluctuations. It is a judgement about how much water to buy for safety
#: rather than a derived constant, and it is here as one number so it can
#: be argued with.
NPT_CONTRACTION_MARGIN = 1.10


def padding_that_reaches(
    *,
    smallest_nm: float,
    padding_nm: float,
    nonbonded_cutoff_nm: float,
    box_shape: str,
    margin: float = NPT_CONTRACTION_MARGIN,
) -> float:
    """The padding whose box clears twice the cutoff, with room to shrink.

    Separated from the solvation loop so the arithmetic can be checked
    without building a system, because the arithmetic is where this was
    wrong, twice.

    OpenMM (8.0 on; the floor here is 8.2) sizes a padded box from the
    solute's bounding sphere: its size is ``max(2 r + padding, 2 padding)``,
    padding counted once, as the least distance between the solute and its
    nearest periodic image. The box's narrowest width is that size times
    ``f``, the shape's factor (1 for a cube, sqrt(2)/2 for a dodecahedron).

    The first version asked for ``padding + shortfall / 2``, a cube's
    arithmetic, and undershot every dodecahedron by sqrt(2) (AUD40, which
    killed V3). The second took the width to grow by ``2 f`` per unit of
    padding, which is right only while the padding sizes the box (a solute
    smaller than the padding). For a solute that sizes it, anything larger
    than a short peptide, the width grows by ``f``, and the loop undershot by
    half: a solute 1.6 nm across at 1.0 nm of padding in a dodecahedron
    grew to 1.26 nm and reached 2.02 nm, under the 2.20 it aimed at, and
    three attempts left it at 2.11.

    So the size the box needs is worked out and the padding found from
    OpenMM's rule directly. The solute's diameter is read off the box built
    (``size - padding``); where the padding sized the box that reads too
    large, and then the answer is the other branch, half the size needed.
    """
    factor = NARROWEST_WIDTH_PER_SIZE.get(str(box_shape).lower(), 1.0)
    wanted = 2.0 * float(nonbonded_cutoff_nm) * float(margin)
    if float(smallest_nm) >= wanted:
        return float(padding_nm)
    needed_size = wanted / factor
    across = max(0.0, float(smallest_nm) / factor - float(padding_nm))
    return max(float(padding_nm), min(needed_size - across, needed_size / 2.0))


def sized_by_the_padding(*, grown_nm: float, nonbonded_cutoff_nm: float,
                         box_shape: str, margin: float = NPT_CONTRACTION_MARGIN) -> bool:
    """Whether a grown padding is the smallest box the cutoff allows at all:
    half the size the cutoff needs, so the padding and not the solute sizes
    it. Growing to it gives the least water any solute that small can have
    under this cutoff, however little padding was asked for."""
    factor = NARROWEST_WIDTH_PER_SIZE.get(str(box_shape).lower(), 1.0)
    half = float(nonbonded_cutoff_nm) * float(margin) / factor
    return abs(float(grown_nm) - half) <= 1e-9 * max(1.0, half)


def _what_would_fit(*, smallest_nm: float, padding_nm: float,
                    nonbonded_cutoff_nm: float, box_shape: str) -> str:
    """The refusal of a box too small for its cutoff, with what would run:
    the padding for this shape and for a cube, from OpenMM's own sizing."""
    shape = str(box_shape).lower()
    factor = NARROWEST_WIDTH_PER_SIZE.get(shape, 1.0)
    across = max(0.0, smallest_nm / factor - padding_nm)
    here = padding_that_reaches(smallest_nm=smallest_nm, padding_nm=padding_nm,
                                nonbonded_cutoff_nm=nonbonded_cutoff_nm, box_shape=shape)
    wanted = 2.0 * nonbonded_cutoff_nm * NPT_CONTRACTION_MARGIN
    cube = max(padding_nm, min(wanted - across, wanted / 2.0))
    text = (
        f"The box is too small for a {nonbonded_cutoff_nm:.2f} nm cutoff. A "
        f"periodic cutoff can be at most half the box's narrowest width, and "
        f"the barostat then shrinks the box by a few per cent, so it needs "
        f"{wanted:.2f} nm; with {padding_nm:.2f} nm of padding this {shape} "
        f"is {smallest_nm:.2f} nm at its narrowest. Padding is the least "
        f"distance between the solute and its nearest periodic image, and "
        f"setup adds a little by itself; this needs more than that. Any of "
        f"these will run: solvent_padding_nm: {here:.2f}")
    if shape != "cube":
        text += f"; or box_shape: cube with solvent_padding_nm: {cube:.2f}"
    return text + ("; or a shorter nonbonded_cutoff_nm, which changes the "
                   "interactions rather than the box.")


def _solvate_with_room_for_the_cutoff(
    modeller: Any,
    ff: Any,
    add_solvent_kwargs: dict[str, Any],
    *,
    nonbonded_cutoff_nm: float,
    padding_nm: float,
    nonbonded_method: Any,
    unit: Any,
    attempts: int = 3,
    most_it_may_grow_nm: float = 0.5,
) -> float:
    """Solvate, and grow the padding if the box comes out too small.

    A periodic cutoff has to be at most half the smallest box dimension --
    below that a particle sees its own image and the physics is wrong, which
    is why OpenMM refuses. Padding is measured from the solute, and a
    dodecahedron's smallest dimension is shorter than a cube's for the same
    padding, so a small solute at 1.0 nm of padding (the default before
    2.0 nm) and a 1.0 nm cutoff lands under the limit where a cube did not.

    Growing the padding is the only remedy that keeps what was asked for:
    the alternative is shrinking the cutoff, which changes the physics rather
    than the box. Said out loud, because a run that quietly used more padding
    than the config states would be reporting the config and doing something
    else.

    Only a little, though, where the solute sizes the box: somebody who
    asked for a 1.5 nm cutoff with 0.4 nm of padding around a protein has
    given settings that contradict each other, and is better told than
    quietly handed a much larger system. Past ``most_it_may_grow_nm`` this
    stops adjusting and lets the check further down say so, with what
    would run.

    Where the padding sizes the box (a solute smaller than the padding),
    the box grown to is the smallest the cutoff allows for any solute, and
    it is grown to whatever the amount. 1.0 nm of padding (the default before
    2.0 nm) in a dodecahedron with a 1.0 nm cutoff needs 1.56 nm for a peptide
    of a few residues; refusing that stopped every such study at setup.
    """
    import random

    kwargs = dict(add_solvent_kwargs)
    padding = float(padding_nm)
    # Each attempt draws the same random numbers. The waters ions take the
    # place of are drawn from this stream, so a box reached on the second
    # attempt had its ions elsewhere than the same box asked for outright,
    # which is what a rerun from the record asks for.
    drawn_from = random.getstate()
    # The solute as it was before any water. A retry starts from it: the box
    # with its water deleted still held the ions the attempt had added, and
    # they then counted as solute, sizing the next box by where they had
    # happened to land (the same study came out 2.28, 2.36 and 2.53 nm at
    # its narrowest) and staying in the system beside the next attempt's
    # own, which put 3 ion pairs where 0.15 M needs 2.
    solute = (getattr(modeller, "topology", None), getattr(modeller, "positions", None))
    for attempt in range(attempts):
        random.setstate(drawn_from)
        modeller.addSolvent(ff, **kwargs)
        # The raw setting, not the resolved key: that is derived further down,
        # after solvation, so reading it here was a use before assignment.
        if str(nonbonded_method) not in ("CutoffPeriodic", "PME", "Ewald"):
            return padding
        vectors = modeller.topology.getPeriodicBoxVectors()
        if vectors is None:
            return padding
        try:
            smallest = min(
                float(vectors[i][i].value_in_unit(unit.nanometer)) for i in range(3)
            )
        except (TypeError, ValueError, AttributeError):
            return padding
        # A box of no size is not a box to add padding to -- it means the
        # topology could not say, which is not a problem this can solve.
        if smallest <= 0.0:
            return padding
        wanted = 2.0 * nonbonded_cutoff_nm * NPT_CONTRACTION_MARGIN
        if smallest >= wanted or attempt == attempts - 1:
            return padding

        # Enough for the cutoff, and for the contraction the barostat is
        # about to apply. The shape matters: a dodecahedron's narrowest
        # width is the edge over sqrt(2), so the same padding buys sqrt(2)
        # less of it than a cube's, and `shortfall / 2` -- the cube's
        # arithmetic -- undershot every non-cubic box by that factor.
        grown = padding_that_reaches(
            smallest_nm=smallest,
            padding_nm=padding,
            nonbonded_cutoff_nm=nonbonded_cutoff_nm,
            box_shape=str(kwargs.get("boxShape", "cube")),
        )
        shape = str(kwargs.get("boxShape", "cube"))
        smallest_box = sized_by_the_padding(
            grown_nm=grown, nonbonded_cutoff_nm=nonbonded_cutoff_nm, box_shape=shape)
        if grown - float(padding_nm) > most_it_may_grow_nm and not smallest_box:
            # Said out loud, because the check further down reports the
            # padding the config asked for and knows nothing of what was
            # tried. Silent, this advised raising 0.80 nm without mentioning
            # that 1.19 had already been attempted and was still short --
            # so the obvious next guess fails the same way.
            logger.info(
                "Stopping at %.2f nm padding: reaching twice the %.2f nm "
                "cutoff would need about %.2f nm, which is %.2f nm more than "
                "the %.2f nm this will add on its own. The cutoff and the "
                "padding asked for are further apart than a small adjustment "
                "can close.",
                padding, nonbonded_cutoff_nm, grown,
                grown - float(padding_nm), most_it_may_grow_nm,
            )
            return padding
        # Up to four decimals, so the box built is the one the record gives.
        padding = math.ceil(grown * 1e4 - 1e-6) / 1e4
        logger.info(
            "Box came out %.3f nm across, under the %.3f nm that twice the %.2f nm "
            "cutoff needs with %.0f%% to spare for the barostat. Re-solvating with "
            "%.2f nm padding so no particle sees its own periodic image%s.",
            smallest, wanted, nonbonded_cutoff_nm,
            100.0 * (NPT_CONTRACTION_MARGIN - 1.0), padding,
            " (the smallest box this cutoff allows for any solute this small)"
            if smallest_box else "",
        )
        kwargs["padding"] = padding * unit.nanometer
        if solute[1] is not None:
            modeller.topology, modeller.positions = solute
        else:
            modeller.deleteWater()



def _import_openmm():
    """Lazy import of OpenMM. Raises a clean ImportError otherwise."""
    try:
        import openmm
        from openmm import unit
        from openmm.app import (
            CutoffNonPeriodic,
            CutoffPeriodic,
            Ewald,
            ForceField,
            HBonds,
            Modeller,
            NoCutoff,
            PDBFile,
            PME,
        )

        return {
            "openmm": openmm,
            "unit": unit,
            "ForceField": ForceField,
            "HBonds": HBonds,
            "Modeller": Modeller,
            "PDBFile": PDBFile,
            "PME": PME,
            "NoCutoff": NoCutoff,
            "CutoffNonPeriodic": CutoffNonPeriodic,
            "CutoffPeriodic": CutoffPeriodic,
            "Ewald": Ewald,
        }
    except ImportError as exc:
        raise BackendUnavailable(
            "Setup-phase system parameterization requires OpenMM. Install "
            "via conda (recommended): conda install -c conda-forge openmm "
            "pdbfixer — or via pip with the optional [md] extras: "
            "pip install fastmdxplora[md]."
        , code="environment.backend.missing") from exc


#: Metals that sit in a protein site rather than in the solvent, and whose
#: coordination a non-bonded force field does not hold. Sodium, potassium and
#: chloride are left out: they are the salt, they are meant to move, and a
#: warning about them would be noise.
STRUCTURAL_METALS = frozenset({
    "ZN", "MG", "CA", "MN", "FE", "FE2", "CO", "NI", "CU", "CU1", "CD", "HG",
})

#: How close a metal has to be to a protein nitrogen, oxygen or sulfur to be
#: in a site rather than passing through. Generous: Zn-N is near 2.0 A and
#: Ca-O near 2.4.
COORDINATION_CUTOFF_NM = 0.30


def _warn_metals_are_not_held(topology: Any, positions: Any) -> str | None:
    """Say when a metal is in a protein site the force field will not keep it in.

    Standard force fields treat a metal ion as a point charge with
    Lennard-Jones terms and nothing else. A carboxylate cage is deep enough to
    hold a divalent ion that way; a histidine-ligated zinc is not. So the ion
    leaves, slowly, and nothing else in a run reports it: the fold is intact,
    the RMSD is flat, the radius of gyration does not move, and the active
    site the study was about has quietly rearranged.

    Measured on thermolysin over 20 ns: all four calciums held their
    carboxylate sites to within 0.1 A from first frame to last, and the
    catalytic zinc lost His142 in the first production frame and never
    recovered it -- ending on a different set of residues from the one the
    crystal structure has.

    Not a refusal. Non-bonded metals are the right choice for many questions,
    including anything away from the site. It is a refusal to be silent.
    """
    try:
        import numpy as _np
    except ImportError:  # pragma: no cover - numpy is a hard dependency
        return None

    try:
        residues = list(topology.residues())
        # OpenMM hands back a Quantity of Vec3, so the unit is stripped from
        # the whole array rather than per component: `float()` on a Vec3
        # raises, and a broad except turned that into permanent silence.
        try:
            from openmm import unit as _unit  # noqa: PLC0415

            bare = positions.value_in_unit(_unit.nanometer)
        except Exception:  # noqa: BLE001 - already plain numbers
            bare = positions
        coordinates = _np.asarray([[float(c) for c in xyz] for xyz in bare],
                                  dtype=float)
    except Exception:  # noqa: BLE001 - a topology that will not walk
        return None

    metals, donors = [], []
    for residue in residues:
        name = residue.name.upper()
        for atom in residue.atoms():
            if name in STRUCTURAL_METALS and len(list(residue.atoms())) == 1:
                metals.append((name, atom.index))
            elif (name not in ("HOH", "WAT", "NA", "CL", "K")
                  and getattr(atom.element, "symbol", "") in ("N", "O", "S")):
                donors.append(atom.index)

    if not metals or not donors:
        return None

    donor_xyz = coordinates[donors]
    in_a_site = []
    for name, index in metals:
        separation = _np.linalg.norm(donor_xyz - coordinates[index], axis=1)
        if _np.any(separation <= COORDINATION_CUTOFF_NM):
            in_a_site.append(name)

    if not in_a_site:
        return None

    counted = ", ".join(f"{n}x{c}" if c > 1 else n
                        for n, c in sorted(Counter(in_a_site).items()))
    return (
        f"Metal ions in protein sites: {counted}. This force field holds them "
        "there with charge and Lennard-Jones terms alone. That is enough for "
        "a carboxylate cage and often not for a metal held by histidines: it "
        "can drift out of its site over a run, while the fold stays intact "
        "and nothing else reports it. If the site is what the study is "
        "about, restrain the metal to its ligands, use a bonded or "
        "dummy-atom model for it, and check the coordination at the end "
        "against the structure it started from."
    )


def crystal_waters_removed(structure: str | Path, prepared: str | Path) -> list[dict[str, Any]]:
    """The waters of the structure at each metal kept that the prepared solute
    no longer has: ``[{"metal": "CA A:480", "waters": 2}]``.

    Crystallographic water is removed and the box solvated afresh, so a
    metal's own waters go with the rest: beta-trypsin's calcium (3PTB) has two
    of its six oxygens from water, and lost both with nothing said. Read from
    the two files, which share one frame. Empty where either cannot be read.
    """
    from fastmdxplora.setup.heterogens import COORDINATION_CUTOFF_A, WATER_NAMES

    def read(path):
        metals, oxygens = {}, {}
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.startswith("ENDMDL"):
                    break
                if not line.startswith(("ATOM", "HETATM")):
                    continue
                name = line[17:20].strip().upper()
                key = (line[21].strip(), line[22:27].strip())
                at = tuple(float(line[a:a + 8]) for a in (30, 38, 46))
                if name in STRUCTURAL_METALS:
                    metals.setdefault((name, *key), []).append(at)
                elif name in WATER_NAMES and line[12:16].strip().upper().startswith("O"):
                    oxygens.setdefault(key, []).append(at)
        return metals, oxygens

    try:
        deposited, before = read(structure)
        metals, after = read(prepared)
    except (OSError, ValueError, IndexError):
        return []

    def near(at, oxygens):
        return sum(any(sum((a - b) ** 2 for a, b in zip(at, place)) ** 0.5
                       <= COORDINATION_CUTOFF_A for place in places)
                   for places in oxygens.values())

    found = []
    for (name, chain, number), places in metals.items():
        at = places[0]
        homes = deposited.get((name, chain, number)) or []
        if not any(max(abs(a - b) for a, b in zip(at, home)) <= 0.1 for home in homes):
            continue  # a solute prepared elsewhere, perhaps in another frame
        lost = near(at, before) - near(at, after)
        if lost > 0:
            found.append({"metal": f"{name} {chain}:{number}", "waters": lost})
    return found


def waters_removed_said(waters: list[dict[str, Any]]) -> str:
    """The crystal waters a metal lost, in a sentence."""
    from fastmdxplora.setup.heterogens import COORDINATION_CUTOFF_A

    listed = " and ".join(f"{w['waters']} at {w['metal']}" for w in waters)
    several = sum(int(w["waters"]) for w in waters) > 1
    return (f"Crystal water{'s' if several else ''} within "
            f"{COORDINATION_CUTOFF_A:g} A of a metal in the structure "
            f"{'were' if several else 'was'} not kept ({listed}), and the box was "
            "solvated afresh, so the site starts without that water. "
            "Where setup repairs the structure, `setup.keep_water: true` keeps all "
            "of its crystal water.")


def prepare_system(
    prepared_pdb: str | Path,
    output_dir: str | Path,
    *,
    forcefield: str | None = None,
    force_field: list[str] | None = None,
    water_model: str | None = None,
    ligand: str | Path | list[str | Path] | None = None,
    ligand_forcefield: str | None = None,
    ligand_name: str | list[str] | None = "LIG",
    ligand_net_charge: int | None = None,
    ligand_pose: str = "auto",
    check_ligand_clashes: bool = True,
    ligand_clash_threshold_nm: float = 0.15,
    solvent_padding_nm: float = DEFAULT_PADDING_NM,
    membrane: str | None = None,
    membrane_orientation_checked: bool = False,
    membrane_orient: bool = False,
    membrane_frame: str | None = None,
    membrane_center_z_nm: float | None = None,
    box_shape: str = "cube",
    ion_positive: str = "Na+",
    ion_negative: str = "Cl-",
    ion_concentration_M: float = DEFAULT_IONIC_STRENGTH_M,
    neutralize: bool = True,
    nonbonded_method: str = "PME",
    nonbonded_cutoff_nm: float | None = None,
    ewald_error_tolerance: float = 0.0005,
    use_switching_function: bool | None = None,
    switch_distance_nm: float | None = None,
    dispersion_correction: bool | None = None,
    remove_cm_motion: bool = True,
    constraints: str = "HBonds",
    rigid_water: bool = True,
    hydrogen_mass_amu: float | None = None,
    temperature_K: float = 300.0,
) -> dict[str, Path]:
    """Solvate, ionize, parameterize, and serialize an OpenMM system.

    Parameters
    ----------
    prepared_pdb : path
        Input PDB (typically the output of :func:`fix_pdb_with_pdbfixer`).
    output_dir : path
        Where to write ``solvated.pdb``, ``topology.pdb``, ``system.xml``,
        and ``state.xml``. Parent directories are created.
    force_field : list of str, optional
        Force-field XML file names recognized by OpenMM, as an escape
        hatch for a combination the registry does not name. ``None``, the
        default, means the resolved ``forcefield`` supplies them; through
        ``auto`` that is ``["amber14-all.xml", "amber14/tip3p.xml"]``.
        Pass the protein force field plus its accompanying water model.
    water_model : str, optional
        Water model name (``"tip3p"``, ``"tip4pew"``, ``"spce"``, etc.)
        used by Modeller. When ``None`` (the default), Modeller picks the
        model that matches the supplied water-model XML.
    solvent_padding_nm : float, default 2.0
        Least distance in nm between the solute and its nearest periodic
        image, as OpenMM's padding is: about 1.0 nm of water between the
        solute and the box's wall by default.
    box_shape : {"cube", "dodecahedron", "octahedron"}, default "cube"
        Periodic box geometry. Not used with a membrane, whose box is
        rectangular and made of whole patches.
    membrane : str, optional
        A lipid OpenMM can build a bilayer from; the bilayer is built in
        the xy plane at z = 0, after the protein is placed for it by
        :func:`~fastmdxplora.setup.membrane.place_for_membrane`.
    membrane_orient : bool, default False
        Rotate the protein onto its fitted membrane normal.
    membrane_orientation_checked : bool, default False
        Keep the protein's orientation as it is.
    membrane_frame : {"opm"}, optional
        The structure's frame is OPM's, with the membrane centre at z = 0.
        Set by the setup pipeline when it finds OPM's membrane markers.
    membrane_center_z_nm : float, optional
        The membrane centre along z in the structure's frame, with
        ``membrane_orientation_checked``.
    ion_positive, ion_negative : str
        Counter-ions. Defaults to NaCl.
    ion_concentration_M : float, default 0.15
        Target ionic concentration in M (physiological for biomolecules).
    neutralize : bool, default True
        Add ions to neutralize the net solute charge before reaching the
        target concentration.
    nonbonded_cutoff_nm : float, optional
        PME real-space cutoff in nm. ``None``, the default, takes the force
        field's own (:func:`~fastmdxplora.setup.forcefields.nonbonded_scheme`).
    use_switching_function : bool, optional
        ``None``, the default, switches as the force field is developed.
    dispersion_correction : bool, optional
        The isotropic long-range dispersion correction. ``None``, the
        default, takes the force field's scheme: off for CHARMM36, whose
        lipids were fitted without it (``charmm36.xml`` says so, and
        ``charmm36_2024.xml`` says nothing, which OpenMM would read as on),
        and otherwise what the files leave it at: OpenMM turns it on where a
        file says nothing, as the AMBER files do. A stated value wins, with a
        warning where it departs from the force field's scheme.
    constraints : {"None", "HBonds", "AllBonds", "HAngles"}, default "HBonds"
        Bond constraints. ``HBonds`` is the standard choice for 2 fs
        timesteps with water.
    rigid_water : bool, default True
        Constrain water bond lengths and angles.
    hydrogen_mass_amu : float, optional
        If set, repartition heavy-atom mass onto hydrogens to enable
        longer timesteps (the standard "HMR" technique, 4 amu allows
        ~4 fs steps with constraints).
    temperature_K : float, default 300.0
        Used to set initial velocities on the State (Maxwell-Boltzmann).

    Returns
    -------
    dict
        Mapping artifact-name -> ``Path``: ``solvated_pdb``,
        ``topology_pdb``, ``system_xml``, ``state_xml``; and ``membrane``,
        how the protein was placed and the bilayer built (``None`` without
        a membrane).
    """
    omm = _import_openmm()
    unit = omm["unit"]

    prepared_path = Path(prepared_pdb)
    if not prepared_path.exists():
        raise MissingResultError(f"Prepared PDB not found: {prepared_path}", code="environment.path.not_found")

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Resolve the force field. Precedence: an explicit raw `force_field`
    # XML list (power-user escape hatch) wins; otherwise resolve the named
    # `forcefield` selector to its XML set and default water model. A named
    # choice and a raw list together is rejected upstream (setup pipeline).
    ff_choice = None
    stated = {"nonbonded_cutoff_nm": nonbonded_cutoff_nm,
              "use_switching_function": use_switching_function}
    if force_field:
        force_field = list(force_field)
        (nonbonded_cutoff_nm, use_switching_function,
         switch_distance_nm, said) = nonbonded_scheme(
            force_field, cutoff_nm=nonbonded_cutoff_nm,
            use_switching_function=use_switching_function,
            switch_distance_nm=switch_distance_nm)
        if said:
            logger.info("%s", said)
    else:
        ff_choice = resolve_forcefield(forcefield)
        force_field = list(ff_choice.xmls)
        if water_model is None:
            water_model = ff_choice.water_model

        # A force field is fitted with a particular treatment of the
        # truncation, so the cutoff scheme belongs to it rather than beside
        # it. One cutoff and one switch for every force field meant the wrong
        # distance for CHARMM36 and a switch AMBER should never have had.
        # An explicit setting wins; this decides what happens when nobody
        # chose. Resolved here because the padding check below needs the
        # cutoff this run will actually use.
        (nonbonded_cutoff_nm, use_switching_function,
         switch_distance_nm, said) = nonbonded_scheme(
            ff_choice.name,
            cutoff_nm=nonbonded_cutoff_nm,
            use_switching_function=use_switching_function,
            switch_distance_nm=switch_distance_nm)
        if said:
            logger.info("%s", said)

    # Normalize the ligand argument to a list; several ligands, cofactors, or
    # copies of one component may be parameterized together.
    ligands = _normalize_ligands(ligand)
    if ligands:
        # A ligand requires a ligand-capable force field. Raw XML lists can't
        # be introspected for ligand support, so require the named selector.
        if ff_choice is None:
            raise StudyError(
                "A ligand was supplied with a raw `force_field` XML list. "
                "Protein-ligand parameterization needs the named "
                "`forcefield` selector (use forcefield='amber-openff'), "
                "which wires the OpenFF small-molecule generator."
            , code="config.option.conflicting")
        if not ff_choice.supports_ligand:
            valid = ", ".join(
                n for n in available_forcefields()
                if resolve_forcefield(n).supports_ligand
            )
            raise StudyError(
                f"Force field {ff_choice.name!r} does not support ligands. "
                f"For protein-ligand systems use a ligand-capable force "
                f"field: {valid}."
            , code="setup.forcefield.incompatible")
    constraints_obj = _resolve_constraints(omm, constraints)

    # ----- 1. Load topology + positions -----
    logger.info("Loading prepared PDB: %s", prepared_path)
    pdb = omm["PDBFile"](str(prepared_path))
    _drop_ion_coordination_bonds(pdb.topology)

    # ----- 2. Build force field (+ ligand) -----
    modeller = omm["Modeller"](pdb.topology, pdb.positions)
    system_generator = None
    lipid_parameters: str | None = None
    if membrane:
        # Lipid parameters, or the run fails at system creation with a
        # message about a residue template for POPC -- which names the
        # symptom rather than the missing file. Found for either branch, and
        # recorded: the file that describes the lipids is part of the
        # methods, and `amber14-all.xml` carries them without saying so.
        from fastmdxplora.setup.membrane import (
            lipid_parameter_file,
            membrane_forcefield_files,
        )

        force_field = membrane_forcefield_files(list(force_field), str(membrane).upper())
        lipid_parameters = lipid_parameter_file(force_field, str(membrane).upper())
    ligand_placements: list[dict[str, Any]] = []
    metal_sites: dict[str, Any] | None = None
    if ligands:
        # Protein-ligand: load the ligand as an OpenFF Molecule, build a
        # SystemGenerator that combines the protein/water force field with
        # the OpenFF small-molecule force field, and add the ligand into the
        # topology so it is solvated together with the protein.
        sm_ff = ligand_forcefield or ff_choice.small_molecule_forcefield
        logger.info(
            "Building protein-ligand ForceField: %s + small-molecule %s",
            force_field, sm_ff,
        )
        names = _resolve_ligand_names(ligands, ligand_name)
        charges = _resolve_ligand_charges(ligands, ligand_net_charge)
        ligand_mols = []
        # Two copies of one component are separate residues, and each
        # supplied file takes the next rather than all at once.
        from collections import Counter as _Counter

        placed = _Counter()
        for path, name, charge in zip(ligands, names, charges):
            molecule = load_ligand(path, name=name, net_charge=charge)
            # What the setup record keeps of each ligand's placement: the
            # file by path and content, and from the structure the mapping of
            # its atoms and the stereochemistry checked, so a study can be
            # checked later against the file it was prepared from.
            placement: dict[str, Any] = {
                "name": name, "copy": placed[name] + 1,
                **_kept_in_the_study(path, output_dir),
                "net_charge": _infer_net_charge(molecule),
                "partial_charges": charges_given(molecule, sm_ff)}
            placement.update(_chemistry_as_sdf(molecule, placement["file"], output_dir))
            # The chemistry comes from the supplied file and the pose from
            # the structure, where the structure has this residue. An ideal
            # SDF carries bond orders and an arbitrary geometry; using its
            # coordinates puts the ligand wherever that geometry lies, which
            # on a real complex was seventeen Angstroms from the site.
            # The structure as it arrived, not the prepared one: PDBFixer
            # has removed the heterogens by the time that is written, so the
            # ligand's crystallographic coordinates are only in the input.
            original = Path(output_dir) / "input.pdb"
            if original.is_file() or ligand_pose == "file":
                # `file` needs no structure to consult, so an absent
                # input.pdb does not turn a deliberate pose into silence.
                molecule, said = pose_by_policy(
                    molecule, original, name, policy=ligand_pose,
                    copy=placed[name], record=placement)
            else:
                molecule, said = molecule, None
                placement.update({"pose": "file", "why": "no structure"})
            ligand_placements.append(placement)
            placed[name] += 1
            if said:
                logger.info("%s", said)
            ligand_mols.append(molecule)
        ff, system_generator = _build_ligand_forcefield(
            force_field, sm_ff, ligand_mols,
        )
        # Each ligand is placed in turn, and each is clash-checked against
        # everything already present: the protein for the first, and the
        # protein plus earlier ligands for the rest, since two ligands can
        # overlap each other as readily as they can overlap the protein.
        for ligand_mol, name in zip(ligand_mols, names):
            n_atoms_before = modeller.topology.getNumAtoms()
            _add_ligand_to_modeller(omm, modeller, ligand_mol, ligand_name=name)
            if check_ligand_clashes:
                _check_ligand_clashes(
                    modeller, n_atoms_before, unit,
                    threshold_nm=ligand_clash_threshold_nm,
                    ligand_name=name,
                )
    else:
        logger.info("Building ForceField: %s", force_field)
        ff = omm["ForceField"](*force_field)

    # ----- 3. Solvate + ionize with Modeller -----
    _refuse_an_implausible_structure(modeller.topology, modeller.positions, unit)

    logger.info(
        "%s, padding=%.2f nm, ions=%s/%s @ %.3f M",
        (f"Embedding in a {str(membrane).upper()} bilayer" if membrane
         else f"Solvating in a {box_shape} box"),
        solvent_padding_nm,
        ion_positive,
        ion_negative,
        ion_concentration_M,
    )

    add_solvent_kwargs: dict[str, Any] = {
        "padding": solvent_padding_nm * unit.nanometer,
        "boxShape": box_shape,
        "positiveIon": ion_positive,
        "negativeIon": ion_negative,
        "ionicStrength": ion_concentration_M * unit.molar,
        "neutralize": neutralize,
    }
    if water_model is not None:
        add_solvent_kwargs["model"] = water_model

    membrane_record: dict[str, Any] | None = None
    padding_used: float | None = None
    if membrane:
        # A bilayer instead of a box of water. OpenMM packs the lipids and
        # solvates around them, so no external packing tool is needed -- but
        # it builds the bilayer in the xy plane at z = 0 and takes the
        # protein's frame as it is, so the protein is oriented and placed
        # first, by the rule the study's settings choose.
        from fastmdxplora.setup.membrane import (
            LIPIDS,
            check_chains_point_the_same_way,
            clear_the_pores,
            fill_the_pores,
            place_for_membrane,
        )

        lipid = str(membrane).upper()
        if lipid not in LIPIDS:
            raise StudyError(
                f"{lipid} is not a lipid OpenMM can build a bilayer from. "
                f"Available: {', '.join(sorted(LIPIDS))}."
            , code="setup.membrane.lipid_unparameterized")

        placement = place_for_membrane(
            modeller.topology, modeller.positions, lipid=lipid,
            orient=membrane_orient, orientation_checked=membrane_orientation_checked,
            frame=membrane_frame, center_z_nm=membrane_center_z_nm)
        modeller.positions = placement.positions
        membrane_record = dict(placement.record)
        if lipid_parameters:
            membrane_record["lipid_parameters"] = lipid_parameters
        logger.info("Placed for the bilayer: %s.", membrane_record["placed_by"])

        if not membrane_orientation_checked and membrane_frame != "opm":
            # Whether the copies agree with each other. One slab holds the
            # whole complex, and two copies related by a symmetry that is
            # not perpendicular to the membrane cannot both span it the same
            # way up; each alone looks right.
            problem = check_chains_point_the_same_way(
                modeller.topology, modeller.positions)
            if problem:
                raise StudyError(problem, code="setup.membrane.orientation_unchecked")

        # Said before, because nothing is said during: OpenMM tiles its
        # patch, removes the lipids the protein overlaps, and then runs
        # twenty steps for every angstrom of the protein's width while the
        # protein grows back from half of it, with no progress of its own to
        # report. About a minute on a two-core CPU with amber14 for a
        # 25,000-atom system; with CHARMM36, whose pair-specific lipid
        # corrections OpenMM evaluates as a custom force, one force
        # evaluation took over a second there, so a thousand steps take
        # twenty minutes.
        slow = any("charmm" in str(name).lower() for name in (force_field or []))
        # A lipid OpenMM leaves inside a pore of the protein can only be
        # enclosed by the protein's wall cutting through it as the protein
        # grows back; 2POR's packings ran away on exactly those lipids. They
        # are removed from the patch before it is packed, and the pores
        # filled with water after. A protein with no lipid in a pore is
        # packed from the lipid's name, as before.
        pores = clear_the_pores(modeller.topology, modeller.positions, lipid,
                                padding_nm=solvent_padding_nm, center_z_nm=0.0)
        def lipids(n: int) -> str:
            return f"{n} {lipid} lipid" + ("" if n == 1 else "s")

        if pores.fallback:
            logger.warning(
                "The protein's pores would start with %s in them, and the "
                "patch without them could not be shown to land where OpenMM's "
                "own tiling puts it (%s), so the bilayer is packed from OpenMM's "
                "patch as it is, with those lipids in.",
                lipids(sum(pores.pore_lipids)), pores.fallback)
        elif pores.patch is not None:
            logger.info(
                "Removed %s from the protein's pores (%d and %d per leaflet), "
                "and %d more, spread far from the protein, from the other "
                "leaflet so the leaflets stay equal: a lipid in a pore could "
                "only be enclosed by the protein cutting through it as OpenMM "
                "grows the protein back. %s",
                lipids(sum(pores.pore_lipids)), *pores.pore_lipids,
                sum(pores.balancing_lipids),
                "The pores they were in are filled with water once the bilayer "
                "is packed, where lined as water's are." if pores.to_fill else
                "The pores they were in are lined as a lipid's site is, and are "
                "left without water.")
        logger.info(
            "Packing the %s bilayer round the protein: OpenMM tiles its patch, "
            "removes the lipids the protein overlaps, and relaxes the rest "
            "with a short simulation, reporting nothing until it is done.%s",
            lipid, (" With CHARMM36 on a CPU this can take tens of minutes."
                    if slow else ""))
        try:
            packed = _pack_the_bilayer(
                modeller,
                ff,
                lipid,
                lipid_type=pores.patch,
                membraneCenterZ=0.0 * unit.nanometer,
                minimumPadding=solvent_padding_nm * unit.nanometer,
                positiveIon=ion_positive,
                negativeIon=ion_negative,
                ionicStrength=ion_concentration_M * unit.molar,
                neutralize=neutralize,
            )
        except StudyError:
            raise
        except ValueError as exc:
            if "HOH" in str(exc) and "extra site" in str(exc):
                # OpenMM's patches carry three-site water, and a four-site
                # model's template does not match it. Refused in words: the
                # raw message suggests a Modeller call nobody can make from
                # a study.
                raise StudyError(
                    "A bilayer is built from OpenMM's pre-equilibrated "
                    "patches, which carry three-site water, and the force "
                    "field given describes a water with an extra site "
                    "(TIP4P-Ew, OPC or similar). The lipid parameters "
                    "available here, AMBER Lipid17 and CHARMM36, were "
                    "developed with TIP3P as well. Use a TIP3P water with a "
                    "membrane: the `amber14` or `charmm36` force field as "
                    "named, or `amber14/tip3p.xml` in place of the water file.",
                    code="config.option.conflicting") from exc
            # The relaxation builds a system of lipids and protein, and
            # reaches a component the force field cannot describe before
            # createSystem does, as solvation does.
            raise _explain_unparameterized(exc, ff, modeller.topology) from exc
        cleared = pores.patch is not None
        waters = fill_the_pores(modeller, ff, pores.to_fill) if cleared else 0
        n_atoms_solvated = modeller.topology.getNumAtoms()
        membrane_record.update(_bilayer_built(modeller, unit))
        membrane_record.update(packed)
        membrane_record["pore_lipids_removed"] = (
            list(pores.pore_lipids) if cleared else [0, 0])
        membrane_record["pore_balancing_lipids_removed"] = (
            list(pores.balancing_lipids) if cleared else [0, 0])
        membrane_record["pore_waters_added"] = waters
        if cleared:
            membrane_record["pore_regions_left_dry"] = pores.left_dry
        if pores.fallback:
            membrane_record["pore_lipids_left_in"] = sum(pores.pore_lipids)
        logger.info(
            "Membrane system: %d atoms, %d %s lipids (%d and %d per leaflet)%s.",
            n_atoms_solvated, membrane_record["lipids"], lipid,
            *membrane_record["lipids_per_leaflet"],
            (f", {waters} water{'' if waters == 1 else 's'} added in the protein's "
             "pores") if cleared else "")
    else:
        try:
            try:
                padding_used = _solvate_with_room_for_the_cutoff(
                    modeller,
                    ff,
                    add_solvent_kwargs,
                    nonbonded_cutoff_nm=nonbonded_cutoff_nm,
                    padding_nm=solvent_padding_nm,
                    nonbonded_method=nonbonded_method,
                    unit=unit,
                )
            except TypeError:
                # Older OpenMM versions (<7.7) don't support boxShape.
                add_solvent_kwargs.pop("boxShape", None)
                modeller.addSolvent(ff, **add_solvent_kwargs)
        except ValueError as exc:
            # Solvation builds templates too, and reaches them before
            # createSystem does. The explanation was wired to createSystem
            # only, so a component the force field cannot parameterize
            # produced OpenMM's raw message here -- which names the residue
            # and not what to do about it.
            raise _explain_unparameterized(exc, ff, modeller.topology) from exc

        n_atoms_solvated = modeller.topology.getNumAtoms()
        logger.info("Solvated system: %d atoms", n_atoms_solvated)

        said = _warn_metals_are_not_held(
            modeller.topology, modeller.positions)
        if said:
            waters = crystal_waters_removed(
                Path(output_dir) / "input.pdb", prepared_path)
            if waters:
                said += " " + waters_removed_said(waters)
            metal_sites = {"said": said, "crystal_waters_removed": waters}
            logger.warning("%s", said)

    # ----- 4. Parameterize: build the OpenMM System -----
    method_map = {
        "nocutoff": "NoCutoff",
        "cutoffnonperiodic": "CutoffNonPeriodic",
        "cutoffperiodic": "CutoffPeriodic",
        "pme": "PME",
        "ewald": "Ewald",
    }
    method_key = method_map.get(str(nonbonded_method).lower())
    if method_key is None:
        raise StudyError(
            f"Unknown nonbonded_method {nonbonded_method!r}. Valid: "
            f"NoCutoff, CutoffNonPeriodic, CutoffPeriodic, PME, Ewald."
        , code="config.option.not_permitted")
    nonbonded_method_obj = omm[method_key]
    is_cutoff_method = method_key in (
        "CutoffNonPeriodic", "CutoffPeriodic", "PME", "Ewald"
    )

    logger.info(
        "Creating OpenMM System (%s, cutoff=%.2f nm)",
        method_key, nonbonded_cutoff_nm,
    )
    create_system_kwargs: dict[str, Any] = {
        "nonbondedMethod": nonbonded_method_obj,
        "constraints": constraints_obj,
        "rigidWater": rigid_water,
        "removeCMMotion": bool(remove_cm_motion),
    }
    # Cutoff/PME/Ewald methods take a cutoff distance + dispersion correction.
    if is_cutoff_method:
        create_system_kwargs["nonbondedCutoff"] = nonbonded_cutoff_nm * unit.nanometer
        # Passed only when stated. Always passing it overrode the file:
        # `charmm36.xml` declares the correction off, OpenMM takes a keyword
        # over the file with a warning nobody saw, and every CHARMM36 run --
        # its bilayers among them -- ran with a tail correction its
        # parameterisation never had (-75 bar in CHARMM water at 1.2 nm).
        if dispersion_correction is not None:
            create_system_kwargs["useDispersionCorrection"] = bool(dispersion_correction)
            from fastmdxplora.setup.forcefields import dispersion_correction_of

            wanted, _why = dispersion_correction_of(
                ff_choice.name if ff_choice is not None else force_field)
            if wanted is not None and wanted != bool(dispersion_correction):
                logger.warning(
                    "Long-range dispersion correction %s as stated; this force "
                    "field is fitted %s it.", "on" if dispersion_correction else "off",
                    "with" if wanted else "without")
        else:
            # The force field's scheme where it has one: `charmm36_2024.xml`
            # says nothing, which OpenMM reads as on, and its lipids are the
            # C36 lipids fitted without it.
            from fastmdxplora.setup.forcefields import dispersion_correction_of

            wanted, why = dispersion_correction_of(
                ff_choice.name if ff_choice is not None else force_field)
            if wanted is not None:
                create_system_kwargs["useDispersionCorrection"] = wanted
                logger.info("%s", why)
    # PME / Ewald take an Ewald error tolerance.
    if method_key in ("PME", "Ewald"):
        create_system_kwargs["ewaldErrorTolerance"] = float(ewald_error_tolerance)
    # Switching function only applies to cutoff-based methods.
    #
    # `resolved_switch_distance_nm` is kept rather than folded into the
    # kwargs, because when it is not given it is worked out from the cutoff
    # and nothing wrote the answer down. A study replayed on a version that
    # derived it differently would switch at a different distance, with the
    # file meant to reproduce the run saying only `null`.
    resolved_switch_distance_nm: float | None = None
    if is_cutoff_method and use_switching_function:
        resolved_switch_distance_nm = float(
            switch_distance_nm if switch_distance_nm is not None
            else 0.9 * nonbonded_cutoff_nm
        )
        create_system_kwargs["switchDistance"] = (
            resolved_switch_distance_nm * unit.nanometer
        )
    if hydrogen_mass_amu is not None:
        create_system_kwargs["hydrogenMass"] = hydrogen_mass_amu * unit.amu

    # Guard: for periodic cutoff methods, OpenMM requires the nonbonded
    # cutoff to be <= half the smallest box dimension, otherwise it raises a
    # cryptic NonbondedForce error at Context construction. Catch it here
    # with an actionable message. (This normally can't happen with the
    # default 2.0 nm padding + 1.0 nm cutoff, but a user with a small
    # padding or large cutoff could trip it.)
    if method_key in ("CutoffPeriodic", "PME", "Ewald"):
        box_vectors = modeller.topology.getPeriodicBoxVectors()
        if box_vectors is not None:
            try:
                # Smallest box edge length (nm). Take the min diagonal
                # component; works for cubic and triclinic boxes.
                edges_nm = [
                    float(box_vectors[i][i].value_in_unit(unit.nanometer))
                    for i in range(3)
                ]
                min_edge_nm = min(edges_nm)
            except (TypeError, ValueError, AttributeError):
                # Box vectors aren't real numeric quantities (e.g. mocked
                # in tests, or an unexpected type) — skip the guard and let
                # OpenMM handle validation.
                min_edge_nm = None
            if min_edge_nm is not None and nonbonded_cutoff_nm > 0.5 * min_edge_nm:
                # The smallest diagonal entry is the box's narrowest width,
                # which for a dodecahedron is not an edge: this said "box
                # edge 1.41 nm" of a box whose edges were 2.0.
                raise StudyError(
                    f"Nonbonded cutoff ({nonbonded_cutoff_nm:.2f} nm) exceeds "
                    f"half the smallest periodic box width "
                    f"({0.5 * min_edge_nm:.2f} nm; the box is "
                    f"{min_edge_nm:.2f} nm at its narrowest). "
                    + _what_would_fit(smallest_nm=min_edge_nm,
                                      padding_nm=float(solvent_padding_nm),
                                      nonbonded_cutoff_nm=nonbonded_cutoff_nm,
                                      box_shape=str(box_shape)),
                    code="config.option.conflicting",
                    options=["setup.solvent_padding_nm", "setup.nonbonded_cutoff_nm"])

    try:
        system = ff.createSystem(modeller.topology, **create_system_kwargs)
    except ValueError as exc:
        raise _explain_unparameterized(exc, ff, modeller.topology) from exc
    _refuse_masses_not_positive(system, modeller.topology, hydrogen_mass_amu, unit)
    # Only under periodic boundaries: OpenMM applies the tail correction
    # there alone, whatever the flag says for a non-periodic cutoff.
    dispersion_used = _dispersion_correction_of(omm["openmm"], system) \
        if method_key in ("CutoffPeriodic", "PME", "Ewald") else None
    if dispersion_correction is None and dispersion_used is not None \
            and "useDispersionCorrection" not in create_system_kwargs:
        logger.info(
            "Long-range dispersion correction %s, as the force field's files "
            "leave it (OpenMM turns it on where a file says nothing).",
            "on" if dispersion_used else "off")

    # ----- 5. Capture initial State -----
    # Use a no-op integrator just to obtain a Context for State serialization.
    # On the Reference platform: nothing is integrated here, only the
    # velocities drawn and the positions wrapped, and the CPU and GPU
    # platforms do not draw the same velocities twice from one seed. On
    # the CPU, one draw in four for a 729-atom peptide box differed in the
    # last bits from the others, and every draw on its default threads; two
    # preparations of a bilayer from one seed matched in every position and
    # in no velocity (up to 8e-8 nm/ps apart). The Reference platform drew
    # the same bytes every time.
    integrator = omm["openmm"].VerletIntegrator(0.001 * unit.picoseconds)
    context = omm["openmm"].Context(
        system, integrator, omm["openmm"].Platform.getPlatformByName("Reference"))
    context.setPositions(modeller.positions)
    # Drawn from Python's stream, which setup seeds (`setup.random_seed`),
    # so the velocities in `state.xml` repeat with the rest of the system.
    # Left to OpenMM they came from a seed of its own, different each time.
    import random

    context.setVelocitiesToTemperature(temperature_K * unit.kelvin,
                                       random.randint(1, 2**31 - 1))
    state = context.getState(
        getPositions=True, getVelocities=True, enforcePeriodicBox=True
    )

    # ----- 6. Serialize to disk -----
    solvated_pdb = out_dir / "solvated.pdb"
    topology_pdb = out_dir / "topology.pdb"  # alias for the analysis phase
    system_xml = out_dir / "system.xml"
    state_xml = out_dir / "state.xml"

    with solvated_pdb.open("w", encoding="utf-8") as fh:
        omm["PDBFile"].writeFile(modeller.topology, modeller.positions, fh, keepIds=True)
    # Symlink-style copy: keep both files (cheap, makes the analysis phase
    # contract simple — it always looks for topology.pdb).
    import shutil as _shutil
    _shutil.copy2(solvated_pdb, topology_pdb)

    with system_xml.open("w", encoding="utf-8") as fh:
        fh.write(omm["openmm"].XmlSerializer.serialize(system))
    with state_xml.open("w", encoding="utf-8") as fh:
        fh.write(omm["openmm"].XmlSerializer.serialize(state))

    logger.info("Wrote: %s, %s, %s, %s", solvated_pdb, topology_pdb, system_xml, state_xml)

    return {
        "solvated_pdb": solvated_pdb,
        "topology_pdb": topology_pdb,
        "system_xml": system_xml,
        "state_xml": state_xml,
        # How big the system ended up. A methods section has to state it, and
        # this was the only place that knew -- it was logged to the terminal
        # and then discarded, so the report had to call it unrecorded.
        "n_atoms_solvated": n_atoms_solvated,
        # And the box, for exactly the same reason. A methods section states
        # the periodic cell, and diagnosing a failed run means asking whether
        # the box was ever big enough for the cutoff -- a question that had to
        # be answered by reading CRYST1 out of solvated.pdb by hand, because
        # nothing recorded it. The perpendicular widths are what the minimum
        # image convention constrains, and for a dodecahedron they are shorter
        # than the edge lengths, so both are kept.
        "box": _box_record(modeller),
        # How the protein was placed for its bilayer, and what was built
        # around it: the lipid, how many, per leaflet, and the fitted
        # thickness the placement found. None for a box of water.
        "membrane": membrane_record,
        # Where each ligand's pose came from and, from the structure, which
        # of its atoms went where: None without ligands.
        "ligand_poses": ligand_placements if ligands else None,
        "metal_sites": metal_sites,
        # Settings this phase decided for itself, under their config names,
        # for `resolved_config.yml` to carry. Named values rather than a
        # filtered copy of the parameters, so nothing private leaks in.
        "resolved": {
            "switch_distance_nm": resolved_switch_distance_nm,
            # The padding the box was built with, where the run grew it to
            # clear the cutoff. The config's figure stays what was asked.
            **({"solvent_padding_nm": float(padding_used)}
               if padding_used is not None
               and abs(float(padding_used) - float(solvent_padding_nm)) > 1e-9 else {}),
            # The cutoff and the switch this run used where nobody stated
            # them. Recorded, because the report said 1.0 nm -- the value the
            # schema handed over -- for a CHARMM36 run cut off at 1.2.
            **{name: value for name, value in (
                ("nonbonded_cutoff_nm", nonbonded_cutoff_nm),
                ("use_switching_function", bool(use_switching_function)))
               if stated[name] is None},
            # What the system holds, read from it: the force field's file
            # decides where nobody stated it.
            **({"dispersion_correction": bool(dispersion_used)}
               if dispersion_correction is None and dispersion_used is not None
               else {}),
        },
    }


#: Packings tried before a bilayer is refused. Each draws its own seed, so
#: one that blew up is not repeated. One packing of 2POR took 716 to 735 s
#: on one CPU thread and its whole setup 832 to 840 s (2026-11-14, the
#: other core busy), so the corpus's 1800 s budget fits a second packing
#: and not a third. With the lipids removed from its pores 2POR packed on
#: the first attempt with every packing seed tried; the retry is the safety
#: net, not the fix.
PACKING_ATTEMPTS = 3

#: How a packing that ran away says so: OpenMM's NaN, or Python's on
#: meeting it. The word is matched whole, so "nanometer" in a template's
#: message is not a runaway.
_RAN_AWAY = re.compile(r"\bNaN\b")


#: What a packing seed of 0 becomes. 0 is not a seed to OpenMM but a
#: request for one, and a bilayer packed under it never repeated.
_PACKING_SEED_FOR_ZERO = 2147483647


def _seeded_packing(seed: int):
    """OpenMM's bilayer packing, with its dynamics on `seed`, while in use.

    `Modeller.addMembrane` relaxes the lipids round the protein with a
    Langevin integrator it makes itself and never seeds, and it takes no
    seed to pass on. Unseeded, four preparations of 2POR with one
    `setup.random_seed` gave four systems, 279,726 to 279,807 atoms, the
    water it keeps following where the lipids ended. The integrator is
    made through the name `modeller.py` imported, so that name gives a
    seeded one for as long as the packing runs, and is put back after.

    Returns a context manager whose value is a list that holds the seed
    once an integrator has been made with it: empty, OpenMM made its
    integrator some other way and the packing was not seeded.
    """
    from contextlib import contextmanager

    @contextmanager
    def seeded():
        from openmm.app import modeller as module

        made: list[int] = []
        original = getattr(module, "LangevinIntegrator", None)
        if original is None:
            yield made
            return

        # OpenMM reads a seed of 0 as "choose one for me", so a study that
        # gave `setup.random_seed: 0` packed its bilayer differently every
        # time while everything else about the preparation repeated. The
        # packing takes a seed of its own, derived from the study's.
        packing_seed = int(seed) or _PACKING_SEED_FOR_ZERO

        def langevin(*args: Any, **kwargs: Any) -> Any:
            integrator = original(*args, **kwargs)
            integrator.setRandomNumberSeed(packing_seed)
            made.append(packing_seed)
            return integrator

        module.LangevinIntegrator = langevin
        try:
            yield made
        finally:
            module.LangevinIntegrator = original

    return seeded()


def _pack_the_bilayer(modeller: Any, ff: Any, lipid: str, *,
                      lipid_type: Any = None, **packing: Any) -> dict[str, Any]:
    """Pack the bilayer, seeded from setup's stream, trying again on a NaN.

    The relaxation grows the protein back from half its width through the
    lipids, and now and then a lipid is caught and the forces run away:
    2POR, a trimer of barrels, packed on the nights before and stopped on
    2026-10-04 with "Particle coordinate is NaN" after 14 minutes. The seeds
    come from Python's stream, which setup seeds (`setup.random_seed`),
    so the packing, and any packing tried again, repeats with the rest of
    the preparation. A failed packing leaves the Modeller as it was: OpenMM
    writes the bilayer to it only once the relaxation is done.

    ``lipid_type`` is the patch to pack from, where the lipids in the
    protein's pores were removed from it
    (:func:`fastmdxplora.setup.membrane.clear_the_pores`); without
    one, OpenMM tiles its own patch of ``lipid``.

    Returns what the record keeps: the seed the bilayer was packed with
    (None where OpenMM's integrator could not be seeded) and how many
    packings it took.
    """
    import random

    tried: list[int] = []
    for _ in range(PACKING_ATTEMPTS):
        seed = random.randint(1, 2**31 - 1)
        tried.append(seed)
        try:
            with _seeded_packing(seed) as made:
                modeller.addMembrane(
                    ff, lipidType=lipid if lipid_type is None else lipid_type,
                    **packing)
        except Exception as exc:  # noqa: BLE001 - OpenMM's own exception type
            # A runaway reaches the caller two ways: OpenMM's own "Particle
            # coordinate is NaN" during the relaxation, or, where the
            # relaxation ended on NaN positions without stopping, Python's
            # "cannot convert float NaN to integer" as OpenMM then sorts
            # those positions into cells to place the water. Both are the
            # packing, and both are packed again; any other failure,
            # a missing template included, is not.
            if not _RAN_AWAY.search(str(exc)):
                raise
            logger.warning(
                "Packing the %s bilayer with seed %d failed (%s); %s", lipid, seed,
                str(exc).strip(),
                "trying again with the next seed." if len(tried) < PACKING_ATTEMPTS
                else "that was the last packing tried.")
            continue
        if not made:
            logger.warning(
                "OpenMM made the bilayer's relaxation without the integrator "
                "this setup seeds, so the packing used random numbers of its "
                "own and will not repeat exactly.")
        return {"packing_seed": made[0] if made else None,
                "packing_attempts": len(tried)}
    raise StudyError(
        f"The {lipid} bilayer could not be packed round this structure: "
        f"OpenMM's relaxation, which grows the protein back through the "
        f"lipids from half its width, ran away to a NaN in each of "
        f"{len(tried)} packings (seeds {', '.join(str(s) for s in tried)}). "
        f"A protein not oriented across the slab runs away this way every "
        f"time; one that packs now and then is packed again from other "
        f"random numbers by another `setup.random_seed`.",
        code="setup.membrane.packing_failed", lipid=lipid, seeds=tried)


def _bilayer_built(modeller: Any, unit: Any) -> dict[str, Any]:
    """What was built: how many lipids, how many in each leaflet, the box.

    A leaflet is told by which side of the centre (z = 0) a lipid's
    phosphorus sits, or its centre where it has none. The area per lipid of
    the box includes the protein's cross-section, so it is recorded as the
    box's, not the bilayer's.
    """
    import numpy as np

    from fastmdxplora.lipids import is_lipid

    positions = np.asarray(modeller.positions.value_in_unit(unit.nanometer))
    upper = lower = 0
    for residue in modeller.topology.residues():
        if not is_lipid(residue.name):
            continue
        atoms = list(residue.atoms())
        phosphorus = [a.index for a in atoms if a.name.upper().startswith("P")
                      and (a.element is None or a.element.symbol == "P")]
        z = float(positions[phosphorus or [a.index for a in atoms], 2].mean())
        if z >= 0:
            upper += 1
        else:
            lower += 1
    vectors = modeller.topology.getPeriodicBoxVectors()
    width = [float(vectors[i][i].value_in_unit(unit.nanometer)) for i in range(3)]
    lipids = upper + lower
    record = {"lipids": lipids, "lipids_per_leaflet": [upper, lower],
              "box_nm": [round(w, 3) for w in width]}
    if lipids:
        record["box_area_per_lipid_nm2"] = round(width[0] * width[1] / (lipids / 2.0), 3)
    return record


def _box_record(modeller: Any) -> dict[str, Any] | None:
    """The periodic cell, in the terms the cutoff is actually judged against.

    ``box_vectors`` are what OpenMM holds. ``perpendicular_widths_nm`` are the
    diagonal components, which is the quantity the minimum image convention
    limits: a cutoff has to be at most half the smallest of them. For a
    rhombic dodecahedron the smallest is the edge divided by root two, so
    reading the edge alone overstates the room available by 40%.
    """
    try:
        vectors = modeller.topology.getPeriodicBoxVectors()
        if vectors is None:
            return None
        # OpenMM is present in any real setup, and asking it for nanometres is
        # the only way to be sure of the units. Where it is absent the vectors
        # are already plain numbers, and reading them is better than recording
        # nothing -- but the conversion is never skipped when it is available,
        # because a box recorded in the wrong units is worse than no box.
        try:
            from openmm import unit  # noqa: PLC0415 -- optional backend

            nanometre = unit.nanometer
        except ImportError:
            nanometre = None

        rows = [
            [float(component.value_in_unit(nanometre))
             if nanometre is not None else float(component)
             for component in vector]
            for vector in vectors
        ]
    except Exception:  # noqa: BLE001 -- a box that cannot be read is not a
        # reason to fail a setup that otherwise succeeded.
        return None

    widths = [rows[i][i] for i in range(3)]
    volume = widths[0] * widths[1] * widths[2]
    return {
        "vectors_nm": rows,
        "perpendicular_widths_nm": widths,
        "smallest_width_nm": min(widths),
        "volume_nm3": volume,
        "largest_usable_cutoff_nm": 0.5 * min(widths),
    }

def _normalize_ligands(
    ligand: str | Path | list[str | Path] | None,
) -> list[str | Path]:
    """Normalize the ligand argument to a list of paths (possibly empty)."""
    if ligand is None:
        return []
    if isinstance(ligand, (str, Path)):
        return [ligand]
    return list(ligand)



def _resolve_ligand_names(ligands, ligand_name) -> list[str]:
    """A residue name for every ligand, distinct from the others.

    One name may be given for one ligand, or a list matching them. Otherwise
    the file stem is used, which for chemistry retrieved from the structure is
    the component code and is exactly what the analyses expect to select on.
    """
    from pathlib import Path as _Path

    if isinstance(ligand_name, (list, tuple)):
        names = [str(n).strip().upper() for n in ligand_name]
        if len(names) != len(ligands):
            raise StudyError(
                f"{len(names)} ligand names given for {len(ligands)} ligands; "
                "give one name per ligand, or none to use the file names."
            , code="config.option.conflicting")
    elif len(ligands) == 1:
        names = [str(ligand_name or "LIG").strip().upper()]
    elif ligand_name:
        # One name cannot serve several ligands: they would be
        # indistinguishable in the topology and in every later selection.
        raise StudyError(
            f"a single ligand name ({ligand_name!r}) was given for "
            f"{len(ligands)} ligands. Leave it out: several ligands take the first "
            "three letters of their files' names (BEN_ideal.sdf is BEN)."
        , code="config.option.conflicting")
    else:
        # A single name across several ligands would make them
        # indistinguishable in the topology and in every later selection.
        names = [_Path(str(p)).stem.strip().upper()[:3] or "LIG" for p in ligands]

    # Distinct chemistries need distinct names; copies of one component do
    # not. Two 7VF molecules in a structure are both called 7VF, and an
    # analysis selecting `resname 7VF` wants both -- requiring uniqueness per
    # copy is what drove the generated names that lost the component code.
    # The file stem carries the component before its chain and number, so
    # copies of one component are recognisable as such.
    from pathlib import Path as _Path

    components: dict[str, set[str]] = {}
    for name, path in zip(names, ligands):
        component = _Path(str(path)).stem.split("_")[0].strip().upper()
        components.setdefault(name, set()).add(component)
    clashes = {name: sorted(found)
               for name, found in components.items() if len(found) > 1}
    if clashes:
        raise StudyError(
            f"different ligands were given the same residue name: {clashes}. "
            "Copies of one component may share a name -- they are told apart "
            "by chain and residue number -- but two different molecules "
            "cannot, in the topology or in any analysis that selects by "
            "residue."
        , code="config.option.conflicting")
    return names


def _resolve_ligand_charges(ligands, ligand_net_charge) -> list:
    """A net charge for every ligand; ``None`` means infer it from the file."""
    if isinstance(ligand_net_charge, (list, tuple)):
        charges = list(ligand_net_charge)
        if len(charges) != len(ligands):
            raise StudyError(
                f"{len(charges)} ligand charges given for {len(ligands)} "
                "ligands; give one per ligand, or none to infer them."
            , code="config.option.conflicting")
        return charges
    return [ligand_net_charge] * len(ligands)


def _is_monatomic_ion(atom) -> bool:
    """Whether an atom is a lone ion rather than part of a molecule.

    The residue name alone is not enough. ``CA`` names both the calcium ion and
    the alpha carbon of every amino acid, and ``CL``, ``NA`` and ``FE`` appear
    as atom names inside organic ligands. Requiring that the residue hold
    exactly one atom settles it: a calcium ion is a residue of one atom, an
    alpha carbon never is.
    """
    from fastmdxplora.setup.heterogens import ION_NAMES

    residue = atom.residue
    if residue.name.strip().upper() not in ION_NAMES:
        return False
    return sum(1 for _ in residue.atoms()) == 1


def _drop_ion_coordination_bonds(topology) -> list[str]:
    """Remove bonds that describe metal coordination as though it were covalent.

    A CONECT record between a metal and the residue holding it states a
    covalent bond. For a monatomic ion that is a misdescription, and the
    classifier in :mod:`fastmdxplora.setup.heterogens` already says so: the
    legacy PDB format writes coordination and covalency with the same record
    type, and only mmCIF separates them.

    The consequence is not cosmetic. OpenMM's ion templates declare no external
    bonds, so one such bond makes the ion unmatchable and ``createSystem``
    reports "No template found for residue" -- naming a residue whose atoms and
    bonds do in fact match, and whose real defect is an external bond the
    template does not allow. The force field could not honour the bond in any
    case: AMBER models these ions as 12-6 Lennard-Jones plus a charge, with no
    bonded term to apply, so coordination is already carried by electrostatics.

    Bonds between two ordinary residues are left alone, disulfides included. A
    genuine covalent adduct keeps its bond and reaches the classifier, which
    refuses it with an explanation rather than silently simulating a bond the
    force field cannot describe.
    """
    bonds = getattr(topology, "_bonds", None)
    if bonds is None:  # pragma: no cover - depends on OpenMM internals
        return []

    kept = []
    dropped: list[str] = []
    for bond in bonds:
        first, second = bond[0], bond[1]
        if _is_monatomic_ion(first) or _is_monatomic_ion(second):
            dropped.append(
                f"{first.residue.name}{first.residue.id}-"
                f"{second.residue.name}{second.residue.id}"
            )
        else:
            kept.append(bond)

    if dropped:
        topology._bonds = kept
        logger.info(
            "Ignoring %d connectivity record(s) that bond a monatomic ion to "
            "its surroundings (%s). The ion is kept and parameterized from the "
            "force field's non-bonded ion model, which is how metal "
            "coordination is represented.",
            len(dropped),
            ", ".join(sorted(set(dropped))),
        )
    return dropped


def _dispersion_correction_of(openmm: Any, system: Any) -> bool | None:
    """Whether the system's Lennard-Jones carries the isotropic tail
    correction: the NonbondedForce's, or a CustomNonbondedForce's long-range
    correction where the force field puts its LJ there (CHARMM's NBFIX).
    ``None`` where the system cannot be read so."""
    try:
        forces = list(system.getForces())
        # Where the force field puts its Lennard-Jones in a custom force, the
        # NonbondedForce's LJ is zeroed and its flag says nothing.
        found = [bool(force.getUseLongRangeCorrection())
                 for force in forces if isinstance(force, openmm.CustomNonbondedForce)]
        if not found:
            found = [bool(force.getUseDispersionCorrection())
                     for force in forces if isinstance(force, openmm.NonbondedForce)]
    except (TypeError, AttributeError):  # a stand-in for OpenMM, as in tests
        return None
    return any(found) if found else None


#: Names a structure gives a residue that force fields hold under others.
_HELD_AS = {"HIS": ("HID", "HIE", "HIP", "HSD", "HSE", "HSP"), "CYS": ("CYX", "CYM")}
#: Residues whose phosphate has its charge from the hydrogens it holds.
_PHOSPHATES = {"SEP", "TPO", "PTR"}


def _described(ff: Any, residue: Any) -> bool:
    """Whether the force field has a residue of this name that this could be.
    A ligand can bear the name of a nucleotide or an ion."""
    known = getattr(ff, "_templates", None) or {}
    name = str(residue.name).strip().upper()
    heavy = Counter(a.element.symbol for a in residue.atoms()
                    if a.element is not None and a.element.symbol != "H")
    for one in (name, *_HELD_AS.get(name, ()), f"{name}5", f"{name}3"):
        if one in known:
            wants = Counter(a.element.symbol for a in known[one].atoms
                            if a.element is not None and a.element.symbol != "H")
            # An end holds an oxygen more; a broken residue fewer atoms.
            over = heavy - wants
            if sum(over.values()) <= over["O"] <= 1 and 2 * sum(heavy.values()) >= sum(wants.values()):
                return True
    return False


def _standard_bonds() -> dict:
    """OpenMM's table of the standard residues' bonds, by atom name; empty
    where it cannot be read, as it is not a public name."""
    from openmm.app import Topology

    try:
        Topology().createStandardBonds()  # reads the table the first time
        return Topology._standardBonds
    except Exception:  # noqa: BLE001 - diagnostics must not mask the error
        return {}


def _in_a_protein(residue: Any) -> dict[str, Any] | None:
    """Its backbone nitrogen and carbon, or None."""
    atoms = {a.name: a for a in residue.atoms()}
    return {"N": atoms["N"], "C": atoms["C"]} if {"N", "CA", "C"} <= set(atoms) else None


def _has_hydrogens(ff: Any, residue: Any) -> bool:
    """Whether the force field's own residue of this name has any."""
    known = getattr(ff, "_templates", None) or {}
    name = str(residue.name).strip().upper()
    return any(getattr(a.element, "symbol", "") == "H" for one in (name, *_HELD_AS.get(name, ()))
               if one in known for a in known[one].atoms)


def _what_it_lacks(residue: Any, before: Any = None, after: Any = None, *,
                   hydrogens: bool = True) -> list[str]:
    """What can be seen to be wrong with a residue in the structure alone,
    given those before and after it in its chain."""
    def element(atom: Any) -> str:
        return getattr(atom.element, "symbol", "")

    atoms = list(residue.atoms())
    names = {a.name for a in atoms}
    inside, out = list(residue.internal_bonds()), list(residue.external_bonds())
    said = []
    backbone = _in_a_protein(residue)
    standard = _standard_bonds().get(str(residue.name).strip().upper(), ())
    if backbone and ("-C", "N") in standard:
        wanted = {n for bond in standard for n in bond if n[0] not in "H-"} - {"OXT"}
        if missing := sorted(wanted - names):
            said.append(f"lacks its atom{'' if len(missing) == 1 else 's'} {', '.join(missing)}")
    if hydrogens and len(atoms) > 1 and not any(element(a) == "H" for a in atoms):
        said.append("holds no hydrogens")
    if len(atoms) > 1 and not inside:
        said.append("has no bonds between its own atoms")
    # As the Chemical Component Dictionary has a phosphoserine, and so as a
    # repair makes it: with two, uncharged, a form no force field here holds.
    acid = {a for bond in inside if any(element(b) == "P" for b in bond) for a in bond}
    if (str(residue.name).strip().upper() in _PHOSPHATES
            and sum(any(element(a) == "H" for a in bond) and any(a in acid for a in bond)
                    for bond in inside) > 1):
        said.append("holds two hydrogens on its phosphate, uncharged so, and CHARMM36 has it "
                    "with one or none")
    if backbone:
        def amine(one: Any) -> bool:
            """Whether the residue's nitrogen is a chain's first, by its hydrogens."""
            return sum(_in_a_protein(one)["N"] in bond and any(element(a) == "H" for a in bond)
                       for bond in one.internal_bonds()) > 1

        carbon, nitrogen = backbone["C"], backbone["N"]
        oxygens = {a for bond in inside if carbon in bond for a in bond if element(a) == "O"}
        if any(carbon in bond for bond in out) or len(oxygens) > 1 or "OXT" in names:
            pass
        elif after is not None and str(after.name).strip().upper() in ("NME", "NH2", "NMA"):
            said.append("is not bonded to the cap that follows it")
        elif after is None or _in_a_protein(after) is None:
            said.append("is the last of its chain and lacks the second oxygen of its end, OXT")
        elif not amine(after):
            said.append("is not bonded to the next residue of its chain")
        if (before is not None and _in_a_protein(before) and not amine(residue)
                and not any(nitrogen in bond for bond in out)
                and "OXT" not in {a.name for a in before.atoms()}):
            said.append("is not bonded to the previous residue of its chain")
    return said


def _not_as_the_force_field_has_it(ff: Any, topology: Any, message: str) -> tuple[list, list]:
    """The residues at fault: those of which the force field has none, and
    those it has, with what each lacks.

    OpenMM's list is made without patches and without a ligand's generator.
    Under CHARMM it holds every sound chain end, disulfide and phosphate of -2,
    and beside a ligand the ligand; and the one it stopped at can be the sound
    partner of the one at fault. So there only what can be seen to be wrong is
    named, and where nothing can, the one it stopped at.
    """
    try:
        unmatched = list(ff.getUnmatchedResidues(topology))
    except Exception:  # pragma: no cover - diagnostics must not mask the error
        return [], []
    at = re.search(r"No template found for residue (\d+) \((.*?)\)", message)
    stopped = [one for one in unmatched if at and getattr(one, "index", None) == int(at[1])
               and str(one.name) == at[2]]
    try:
        beside = _beside(topology)
        held = [(one, _what_it_lacks(one, *beside.get(one.index, (None, None)),
                                     hydrogens=_has_hydrogens(ff, one)))
                for one in unmatched if _described(ff, one)]
    except Exception:  # noqa: BLE001 - diagnostics must not mask the error
        held = []
    has = {id(one) for one, _lacks in held}
    unknown = [one for one in unmatched if id(one) not in has]
    patches = getattr(ff, "_patches", None)
    generators = getattr(ff, "_templateGenerators", None)
    if stopped and generators:
        unknown = [one for one in unknown if one in stopped]
    elif stopped and patches:
        # A patch can add a cap or a phosphate to a residue of the same name.
        unknown = [one for one in unknown if one in stopped
                   or str(one.name).strip().upper() not in ff._templates]
    if stopped and (patches or generators):
        seen = [(one, lacks) for one, lacks in held if lacks]
        # The two of a disulfide are at fault together, as far as is known.
        partners = {id(a.residue) for one in stopped for bond in one.external_bonds()
                    if all(a.name == "SG" for a in bond) for a in bond}
        held = seen or ([] if unknown else [
            (one, lacks) for one, lacks in held if one in stopped or id(one) in partners])
    return unknown, held


def _beside(topology: Any) -> dict[int, tuple[Any, Any]]:
    """The residues before and after each in its chain, by index."""
    found = {}
    for chain in topology.chains():
        row = [None, *chain.residues(), None]
        for before, one, after in zip(row, row[1:], row[2:]):
            if one is not None:
                found[one.index] = (before, after)
    return found


#: Residues named in a refusal; past it, how many more.
_NAMED_AT_MOST = 6


def _held_otherwise(held: list, topology: Any, message: str) -> Exception:
    """The refusal for residues the force field has, in another form."""
    def called(residue: Any) -> str:
        return f"{residue.name} (chain {residue.chain.id}, residue {residue.id})"

    def counted(residue: Any) -> str:
        n = sum(getattr(a.element, "symbol", "") == "H" for a in residue.atoms())
        said = (f"holds {n} hydrogen{'' if n == 1 else 's'}, and its atoms and bonds are not "
                "those of any form the force field has of it")
        name = str(residue.name).strip().upper()
        # What OpenMM says of it, where it compared it with one of its name.
        # Of a phosphate it names one charge's form alone.
        found = re.search(rf"No template found for residue {residue.index} \(.*?\)\.\s+(The .*? "
                          r"match(?:es)? (\S+?),.*?)\.(?:\s|$)", message)
        if found and name not in _PHOSPHATES and name in found[2]:
            said += f" (OpenMM: {found[1][:1].lower()}{found[1][1:]})"
        return said

    said = [f"{called(one)} {' and '.join(lacks) or counted(one)}"
            for one, lacks in held[:_NAMED_AT_MOST]]
    if len(held) > _NAMED_AT_MOST:
        said.append(f"and {len(held) - _NAMED_AT_MOST} more")
    standard, beside = _standard_bonds(), _beside(topology)
    around = {str(r.name).strip().upper() for one, _lacks in held
              for r in (one, *beside.get(one.index, ())) if r is not None and _in_a_protein(r)}
    modified = sorted(name for name in around if name not in standard
                      and name not in {n for names in _HELD_AS.values() for n in names})
    step = ("Give the structure with every atom and hydrogen of its residues as "
            "`setup.fixed_pdb`, which is used as it stands"
            + (f", with CONECT records for the bonds of {' and '.join(modified)} and for those "
               "to its neighbours" if modified else "") + ".")
    if phosphates := sorted(_PHOSPHATES & {str(one.name).strip().upper() for one, _ in held}):
        step += (f" The hydrogens on the phosphate of {' and '.join(phosphates)} decide its "
                 "charge: with none it is -2, as it mostly is at pH 7.4, and with one -1.")
    return StudyError(
        "The force field has these residues, but the prepared structure does not hold them "
        "as it describes them: "
        + "; ".join(said) + f".\n\n{step}",
        code="setup.structure.residue_incomplete",
        residues=[called(one) for one, _lacks in held], step=step)


def _explain_unparameterized(exc: ValueError, ff, topology) -> Exception:
    """Turn OpenMM's template failure into a message that names the component.

    ``createSystem`` reports the residue by topology index -- a number that
    counts solvent, so it points at nothing a user can find in their input. The
    residue is resolved back to a name, chain and composition here.

    The check runs after ``createSystem`` rather than before it. A pre-flight
    ``getUnmatchedResidues`` looked like the tidier design, but it consults only
    the registered XML templates: the small-molecule template generators are
    invoked inside ``createSystem`` and nowhere else, so every OpenFF-handled
    ligand would be reported as unparameterizable. Letting the call fail and
    explaining the failure keeps anything the force field *can* parameterize
    working, which is the point of the automatic policy.
    """
    message = str(exc)
    if "No template found for residue" not in message:
        return exc

    unknown, held = _not_as_the_force_field_has_it(ff, topology, message)
    if held and not unknown:
        return _held_otherwise(held, topology, message)

    # Solvent and ions added during solvation are not what the user supplied;
    # naming a water would send them looking in the wrong place.
    named = []
    for residue in unknown:
        elements = sorted(
            {a.element.symbol for a in residue.atoms() if a.element is not None}
        )
        atom_count = len(list(residue.atoms()))
        named.append(
            f"{residue.name} (chain {residue.chain.id}, residue "
            f"{residue.id}, {atom_count} atom(s): {', '.join(elements)})"
        )

    if not named:
        return exc
    if held:
        message += "\n" + str(_held_otherwise(held, topology, message)).split("\n\n")[0]

    return ValueError(
        "The force field has no parameters for "
        + "; ".join(named)
        + ". A component reaches this point only when it was kept for "
        "simulation but no template matched it. Either supply parameters for "
        "it explicitly, exclude it from the system, or -- if it is the ligand "
        "you meant to simulate -- pass it through the small-molecule path with "
        "--setup-ligand so it is parameterized rather than assumed. "
        f"OpenMM reported: {message}"
    )


def _build_ligand_forcefield(force_field, small_molecule_ff, ligand_mols):
    """Build an OpenMM ForceField wired for one or more small-molecule ligands.

    Uses ``openmmforcefields``' ``SystemGenerator`` to combine the protein/
    water force field XMLs with the OpenFF small-molecule force field and the
    ligand molecule. Returns ``(forcefield, system_generator)`` — the
    ``forcefield`` is a standard OpenMM ``ForceField`` (with the ligand
    template generator registered) usable for ``addSolvent`` and
    ``createSystem``.
    """
    try:
        from openmmforcefields.generators import SystemGenerator
    except ImportError as exc:
        from fastmdxplora.setup.ligand import LigandError

        raise LigandError(
            "Ligand parameterization needs openmmforcefields, which is not "
            "installed. Install the ligand extra (pip install "
            "'fastmdxplora[ligand]') or via conda-forge "
            "(conda install -c conda-forge openmmforcefields)."
        , code="environment.backend.missing") from exc

    system_generator = SystemGenerator(
        forcefields=list(force_field),
        small_molecule_forcefield=small_molecule_ff,
        molecules=list(ligand_mols),
    )
    return system_generator.forcefield, system_generator


def _chemistry_as_sdf(molecule: Any, kept: str, setup_dir: str | Path) -> dict[str, Any]:
    """The molecule read from a file other than an SDF, saved beside it as one.

    A MOL2 states atom types, not formal charges, so whoever reads it decides
    them again. The analyses read SDF, and guessed a MOL2 ligand's charge from
    its coordinates (-1 for +1). This is the molecule that is parameterised.
    Nothing, where it cannot be written: the analyses then say so.
    """
    if Path(kept).suffix.lower() == ".sdf":
        return {}
    folder = Path(setup_dir) / "ligands"
    written: Path | None = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, suffix=".sdf", delete=False) as handle:
            written = Path(handle.name)
        molecule.to_file(str(written), file_format="sdf")
        written.chmod(0o644)
        digest = _sha256_of(written)
        target, number = folder / f"{Path(kept).stem}-read-by-setup.sdf", 1
        # The same molecule saved by an earlier setup of this folder is it.
        while target.exists() and _sha256_of(target) != digest:
            number += 1
            target = folder / f"{Path(kept).stem}-read-by-setup-{number}.sdf"
        written.replace(target)
    except Exception as exc:  # noqa: BLE001 - the record is not worth the setup
        if written is not None:
            written.unlink(missing_ok=True)
        logger.warning("The chemistry read from %s could not be saved as an SDF for the "
                       "analyses (%s).", Path(kept).name, exc)
        return {}
    return {"chemistry_file": target.relative_to(Path(setup_dir)).as_posix(),
            "chemistry_sha256": digest}


def _kept_in_the_study(path: str | Path, setup_dir: str | Path) -> dict[str, Any]:
    """The ligand file as the study keeps it: copied into ``ligands/`` of
    the setup folder (once, where setup did not write it there itself), so
    the study holds the chemistry it was prepared from wherever the file
    it was given goes. Recorded by its place in the setup folder and its
    SHA-256, with where it came from."""
    import shutil

    source = Path(path).expanduser()
    folder = Path(setup_dir) / "ligands"
    digest = _sha256_of(source)
    try:
        if source.resolve().parent == folder.resolve():
            kept = source
        else:
            folder.mkdir(parents=True, exist_ok=True)
            kept = folder / source.name
            number = 1
            # A file of that name already kept, and not this one: another.
            while kept.exists() and _sha256_of(kept) != digest:
                number += 1
                kept = folder / f"{source.stem}-{number}{source.suffix}"
            if not kept.exists():
                shutil.copyfile(source, kept)
    except OSError:
        return {"file": str(source), "source": str(source), "sha256": digest}
    here, home = kept.resolve(), Path(setup_dir).resolve()
    return {"file": here.relative_to(home).as_posix() if here.is_relative_to(home)
            else str(kept),
            "source": str(source), "sha256": _sha256_of(kept)}


def _sha256_of(path: str | Path) -> str | None:
    """A file's SHA-256, or None where it cannot be read."""
    import hashlib

    try:
        return hashlib.sha256(Path(path).expanduser().read_bytes()).hexdigest()
    except OSError:
        return None


def _add_ligand_to_modeller(omm, modeller, ligand_mol, ligand_name="LIG") -> None:
    """Add an OpenFF ligand molecule into the Modeller topology + positions.

    The ligand residue is renamed to ``ligand_name`` so the written topology
    (topology.pdb) and the recorded manifest agree, and so downstream
    ``resname`` selections (e.g. ligand-aware analyses) can find it. OpenFF's
    ``to_openmm()`` otherwise names the residue ``UNK``.
    """
    from openff.units.openmm import to_openmm as _to_openmm

    off_topology = ligand_mol.to_topology()
    omm_topology = off_topology.to_openmm()
    # OpenFF names the ligand residue 'UNK'; set it to the configured name so
    # topology.pdb and setup_parameters.json are consistent and resname-based
    # selection works.
    for residue in omm_topology.residues():
        residue.name = ligand_name
    # Conformer positions -> OpenMM Quantity. OpenFF guarantees at least the
    # conformer loaded from the SDF/MOL2 file.
    positions = _to_openmm(ligand_mol.conformers[0])

    # Record the residue count before adding so the ligand can be re-asserted
    # residue name on the MERGED topology — modeller.add() does not reliably
    # preserve the input topology's residue names across all OpenMM versions.
    n_residues_before = modeller.topology.getNumResidues()
    modeller.add(omm_topology, positions)
    for i, residue in enumerate(modeller.topology.residues()):
        if i >= n_residues_before:
            residue.name = ligand_name


#: Metals coordinate at 1.9-2.6 A, well inside any van der Waals threshold.
#: A coordinated ion is *supposed* to be that close, so measuring it against a
#: contact threshold asks the wrong question entirely.
_COORDINATING_ELEMENTS = frozenset({
    "Zn", "Mg", "Ca", "Fe", "Mn", "Cu", "Ni", "Co", "Cd", "Hg", "Na", "K",
    "Li", "Sr", "Ba",
})


def _check_ligand_clashes(
    modeller, n_protein_atoms: int, unit, *, threshold_nm: float, ligand_name: str,
) -> None:
    """Fail at setup if the ligand pose severely overlaps the protein.

    FastMDXplora simulates the protein-ligand complex as provided: the ligand
    coordinates in the SDF/MOL2 must already be a feasible bound pose (e.g.
    from a co-crystal structure or docking). If the supplied pose places
    ligand atoms on top of protein atoms, energy minimization cannot relieve
    the overlap and the simulation diverges to NaN several steps later. This
    detect that here and stop with an actionable message, rather than letting
    it surface as an opaque integration failure downstream.

    Parameters
    ----------
    n_protein_atoms : int
        Number of atoms in the topology before the ligand was added; atoms at
        index >= this are the ligand.
    threshold_nm : float
        Minimum allowed ligand-protein interatomic distance. Pairs closer than
        this count as a clash.
    """
    import math

    try:
        positions = modeller.positions
        n_total = modeller.topology.getNumAtoms()
        # Coordinates in nm as plain floats.
        coords = [
            (
                p.x if hasattr(p, "x") else p[0],
                p.y if hasattr(p, "y") else p[1],
                p.z if hasattr(p, "z") else p[2],
            )
            for p in positions.value_in_unit(unit.nanometer)
        ]
    except (AttributeError, TypeError):
        # Positions aren't real numeric quantities (e.g. mocked in tests) —
        # skip the geometric check.
        return

    # Hydrogens are excluded on both sides. Their positions are inferred
    # rather than observed: PDBFixer places the protein's, and the ligand's
    # come from its own geometry with no knowledge of the pocket. An inferred
    # hydrogen sitting close to something is not evidence of a bad pose, and
    # minimization moves it in the first few steps. A heavy-atom overlap is
    # the real thing this check exists to catch.
    try:
        elements = [
            (atom.element.symbol if atom.element is not None else "X")
            for atom in modeller.topology.atoms()
        ]
    except (AttributeError, TypeError):
        elements = []
    if len(elements) != len(coords):
        # Without reliable element information every atom is treated as heavy.
        # Excluding unidentifiable atoms would silently disable the check,
        # which is the opposite of what it is for.
        elements = ["X"] * len(coords)
    protein = [
        c for c, e in zip(coords[:n_protein_atoms], elements[:n_protein_atoms])
        if e != "H"
    ]
    ligand_pairs = [
        (c, e) for c, e in zip(coords[n_protein_atoms:n_total],
                               elements[n_protein_atoms:n_total])
        if e != "H"
    ]

    # A monatomic metal is here because it is coordinated by the protein, so
    # a short contact is the reason it was kept, not a fault.
    if ligand_pairs and all(e in _COORDINATING_ELEMENTS for _c, e in ligand_pairs):
        logger.info(
            "Clash check skipped for %s: a coordinated metal is expected to "
            "sit inside contact distance.", ligand_name,
        )
        return

    ligand = [c for c, _e in ligand_pairs]
    if not ligand or not protein:
        return

    thr_sq = threshold_nm * threshold_nm
    n_clashes = 0
    min_dist_sq = math.inf
    for lx, ly, lz in ligand:
        for px, py, pz in protein:
            d2 = (lx - px) ** 2 + (ly - py) ** 2 + (lz - pz) ** 2
            if d2 < min_dist_sq:
                min_dist_sq = d2
            if d2 < thr_sq:
                n_clashes += 1

    if n_clashes:
        min_dist_nm = math.sqrt(min_dist_sq)
        raise StudyError(
            f"Ligand {ligand_name!r} clashes with the protein: {n_clashes} "
            f"ligand-protein atom pair(s) are closer than "
            f"{threshold_nm:.2f} nm (closest {min_dist_nm:.3f} nm). "
            f"FastMDXplora simulates the complex as provided — the ligand "
            f"coordinates must be a feasible bound pose (from a co-crystal "
            f"structure or docking), not an arbitrary position. Provide a "
            f"properly placed ligand, or if the contact is acceptable, lower "
            f"`ligand_clash_threshold_nm` or set `check_ligand_clashes=False`. "
            f"(Hydrogens are excluded from this check, so these are "
            f"heavy-atom overlaps.)"
        , code="setup.ligand.clash")
    logger.info(
        "Ligand-protein clash check passed (closest contact %.3f nm).",
        math.sqrt(min_dist_sq) if min_dist_sq != math.inf else 0.0,
    )


def _resolve_constraints(omm: dict, constraints: str):
    """Map a string ``constraints`` argument to an OpenMM enum value."""
    if constraints is None or str(constraints).lower() == "none":
        return None
    mapping = {
        "hbonds": omm["HBonds"],
    }
    # Add more constraints if OpenMM exposes them in this install
    try:
        from openmm.app import AllBonds, HAngles

        mapping["allbonds"] = AllBonds
        mapping["hangles"] = HAngles
    except ImportError:
        pass

    key = str(constraints).lower()
    if key not in mapping:
        raise StudyError(
            f"Unknown constraints option {constraints!r}. Valid: "
            f"None, HBonds, AllBonds, HAngles."
        , code="config.option.not_permitted")
    return mapping[key]


def _refuse_masses_not_positive(system: Any, topology: Any,
                                hydrogen_mass_amu: float | None, unit: Any = None) -> None:
    """Refuse a system that gives a real atom a mass at or below zero.

    Repartitioning takes each hydrogen's added mass from the heavy atom it
    is bonded to, so a hydrogen mass of 6 amu left a methyl carbon at
    -2.966 amu: setup said "ok" and the run then failed on a NaN called an
    instability. A virtual site has a mass of zero by design and is not
    counted. ``unit`` is the OpenMM units module the system was built
    with, read here only where it is not given.
    """
    if unit is None:
        from openmm import unit  # noqa: PLC0415 -- optional backend

    virtual = {i for i in range(system.getNumParticles())
               if system.isVirtualSite(i)}
    atoms = list(topology.atoms())
    wrong = []
    for i in range(system.getNumParticles()):
        if i in virtual:
            continue
        mass = system.getParticleMass(i).value_in_unit(unit.dalton)
        if mass <= 0:
            atom = atoms[i] if i < len(atoms) else None
            wrong.append(f"{atom.residue.name}{atom.residue.id}:{atom.name} "
                         f"({mass:.3f} amu)" if atom is not None
                         else f"particle {i} ({mass:.3f} amu)")
    if not wrong:
        return
    shown = ", ".join(wrong[:5]) + (f" and {len(wrong) - 5} more" if len(wrong) > 5 else "")
    raise StudyError(
        f"The system built gives {len(wrong)} atom(s) a mass at or below "
        f"zero: {shown}. "
        + (f"setup.hydrogen_mass_amu {hydrogen_mass_amu} takes more mass from "
           "the heavy atoms than they have; give 4.032 or less."
           if hydrogen_mass_amu is not None else
           "Check the force field's masses."),
        code="setup.system.mass_not_positive",
        atoms=len(wrong), hydrogen_mass_amu=hydrogen_mass_amu)
