"""Trajectory loading and topology resolution.

This module provides ``load_trajectory``, the canonical entry point for
turning user-supplied paths into an MDTraj ``Trajectory`` object. It handles:

  - Single or multiple trajectory files (multiple files are concatenated)
  - Explicit topology files when the trajectory format lacks topology
  - Topology auto-resolution (a sibling .pdb when the user omits ``top``)
  - Frame selection (``stride``, ``first``, ``last``)
  - Helpful error messages when files don't exist or are the wrong format

The function is deliberately permissive about input forms (single path, list
of paths, glob pattern) and strict about the resulting object (always a
single concatenated MDTraj trajectory with a topology attached).
"""

from __future__ import annotations

import glob as _glob
from pathlib import Path
from typing import Any, Sequence, Union

import mdtraj as md
import numpy as np

from fastmdxplora.utils.logging import get_logger
from fastmdxplora.refusals import CodedError

logger = get_logger("analysis.loading")


# Trajectory formats that carry their own topology and therefore do not
# require an external topology file.
SELF_TOPOLOGY_FORMATS = frozenset({".pdb", ".pdbx", ".cif", ".h5", ".lh5"})

# Trajectory formats that require an external topology file.
EXTERNAL_TOPOLOGY_FORMATS = frozenset(
    {".dcd", ".xtc", ".trr", ".nc", ".netcdf", ".binpos", ".lammpstrj", ".dtr", ".xyz"}
)

# Formats that come back from MDTraj carrying the simulation clock the run
# actually kept. Everything else -- DCD above all, which is what this package
# writes -- comes back with ``time`` set to the frame index in picoseconds,
# and a frame index in picoseconds is indistinguishable from a real clock
# until someone reads the axis.
#
# Measured, mdtraj 1.11.1, 2,000 frames written 50 ps apart:
#
#   written by                                     span read back
#   mdtraj.reporters.DCDReporter                      1.999 ns
#   openmm.app.DCDFile, dt=2 fs, interval=25000       1.999 ns
#   the same frames as .xtc                          99.950 ns
#   the same frames as .nc                           99.950 ns
#
# So it is not the reporter and not OpenMM: DCD carries a timestep in its
# header and MDTraj's reader discards it. The two writers agree because
# neither is consulted.
FORMATS_THAT_CARRY_A_CLOCK = frozenset(
    {".xtc", ".trr", ".nc", ".netcdf", ".h5", ".lh5", ".dtr"}
)


PathLike = Union[str, Path]
TrajectoryInput = Union[PathLike, Sequence[PathLike]]

# The loaded frame indices where recorded segments start, carried through
# copies that preserve all frames. Spatial selections do not change them.
SEGMENT_JOINS = "_fastmdxplora_segment_joins"
# Whether the loaded frames' times are the file's own.
THE_FILE_S_CLOCK = "_fastmdxplora_the_file_s_clock"
# Set where the frames were fitted onto a reference before they were given,
# and their box, which was not turned with them, was put aside.
FITTED = "_fastmdxplora_fitted"
# Or that this cannot be told, where it matters: what is said of it.
MAYBE_FITTED = "_fastmdxplora_maybe_fitted"
# Or that it matters only to what needs the box: what to say where one is
# computed, with a place for their names.
CENTRE_STILL = "_fastmdxplora_centre_still"
#: On a trajectory whose file's times go back or skip: what is said of it.
UNEVEN_CLOCK = "_fastmdxplora_uneven_clock"
#: And, where they went back, the times as the file has them.
AS_IN_THE_FILE = "_fastmdxplora_times_as_in_the_file"
#: The share of a trajectory that has to be there twice, missing or saved at
#: another interval to be worth a word: under it no number changes that is read.
WORTH_A_WORD = 0.01
#: Of a fitted trajectory: the fit atoms' centre stays where it is to within
#: this, in nm, or to what rounding each place to 0.001 nm leaves of so many
#: atoms, and turning a frame best onto the first moves them by no more than
#: this part of their radius, half a degree. Fitted onto an outside structure
#: or a later frame, or each onto the one before, frames of a flexible
#: molecule are turned to each other by more, and so are those of a run that
#: was centred alone: their centre is still, and that is all that is told.
FITTED_CENTRE_NM = 3e-4
ROUNDED_CENTRE_NM = 2e-3
FITTED_TURN = 9e-3
#: A fit onto part of a molecule leaves the whole of it nearly in place: its
#: centre within this, in nm, and turned by no more than this part of its
#: radius. So does a short run, or one held by restraints.
MAYBE_CENTRE_NM = 0.3
MAYBE_TURN = 0.35
#: And they move about in the fit: atoms that a run froze are not fitted.
FITTED_LEAST_MOTION_NM = 0.005
FITTED_FRAMES_READ = 40


def _loaded_joins(paths: list[Path], top: Path | None, stride: int | None,
                  n_loaded: int) -> tuple[int, ...]:
    from fastmdxplora.analysis.joining import joins_beside

    recorded = [joins_beside(path) for path in paths]
    if not any(recorded):
        return ()
    step = int(stride) if stride else 1
    if len(paths) == 1:
        return tuple(sorted({(j + step - 1) // step for j in recorded[0]
                             if 0 < j and (j + step - 1) // step < n_loaded}))
    joins: set[int] = set()
    offset = 0
    for path, boundaries in zip(paths, recorded):
        length = _frames_in(path, top)
        if length is None:
            logger.warning("Could not map recorded joins in %s to loaded frames.", path.name)
            return ()
        joins.update(offset + (j + step - 1) // step for j in boundaries if 0 < j < length)
        offset += (length + step - 1) // step
    if offset != n_loaded:
        logger.warning("Recorded file lengths do not match loaded frames; joins cannot be mapped.")
        return ()
    return tuple(sorted(j for j in joins if 0 < j < n_loaded))


class TrajectoryLoadError(CodedError, ValueError):
    """Raised when a trajectory cannot be located, opened, or parsed."""

    default_code = "analysis.trajectory.unreadable"


def _resolve_paths(traj: TrajectoryInput) -> list[Path]:
    """Normalize the trajectory argument to a list of concrete file paths.

    Accepts a single path, a list/tuple of paths, or a glob pattern.
    Globs are expanded; the result is sorted lexicographically so that
    multi-shot trajectories with sortable names (run01.dcd, run02.dcd, ...)
    are concatenated in the expected order.
    """
    if isinstance(traj, (str, Path)):
        single = str(traj)
        if any(ch in single for ch in "*?[]"):
            expanded = sorted(_glob.glob(single))
            if not expanded:
                raise TrajectoryLoadError(f"No files match pattern: {single!r}")
            return [Path(p) for p in expanded]
        return [Path(single)]

    if isinstance(traj, Sequence):
        paths = [Path(str(p)) for p in traj]
        if not paths:
            raise TrajectoryLoadError("Trajectory input is an empty sequence.")
        return paths

    raise TrajectoryLoadError(
        f"Unsupported trajectory input type: {type(traj).__name__}."
    )


def _resolve_topology(
    traj_paths: list[Path],
    top: PathLike | None,
) -> Path | None:
    """Decide which topology file to use.

    Logic:
      1. If the user supplied ``top``, validate it exists and return it.
      2. If the first trajectory file is self-topologized (PDB, H5...), no
         external topology is needed.
      3. Otherwise, look for a sibling .pdb file next to the first trajectory.
      4. Otherwise, raise — the user must provide a topology.
    """
    if top is not None:
        top_path = Path(top)
        if not top_path.exists():
            raise TrajectoryLoadError(f"Topology file not found: {top_path}")
        return top_path

    first = traj_paths[0]
    suffix = first.suffix.lower()

    if suffix in SELF_TOPOLOGY_FORMATS:
        return None

    if suffix in EXTERNAL_TOPOLOGY_FORMATS:
        candidate = first.with_suffix(".pdb")
        if candidate.exists():
            logger.debug("Auto-resolved topology: %s", candidate)
            return candidate
        raise TrajectoryLoadError(
            f"Trajectory format {suffix!r} requires a topology file, but none "
            f"was supplied and no {candidate.name} was found alongside "
            f"{first.name}. Pass `top=<path>` explicitly."
        )

    raise TrajectoryLoadError(
        f"Unrecognized trajectory format: {suffix!r} (file: {first})"
    )


def image_whole(trajectory: md.Trajectory, *, inplace: bool) -> md.Trajectory:
    """Molecules made whole across the periodic boundary, anchored as MDTraj
    would choose -- or, where its heuristic finds nothing, on the largest.

    MDTraj anchors on molecules larger than the one a tenth of the way down
    a size ranking. A molecule alone in the box is that molecule, never
    larger than itself, so it found no anchor and raised. Passing the
    anchors it would have guessed is the call it makes without them, so a
    solvated system is imaged exactly as before.
    """
    try:
        anchors = trajectory.topology.guess_anchor_molecules()
    except ValueError:
        molecules = trajectory.topology.find_molecules()
        anchors = [max(molecules, key=len)] if molecules else []
    from fastmdxplora.analysis.imaging import image_trajectory

    result = trajectory if inplace else trajectory[:]
    image_trajectory(result, anchors)
    return result


def _made_whole(trajectory: md.Trajectory) -> md.Trajectory:
    """Molecules put back together across the periodic boundary, once.

    A trajectory written by another engine -- a GROMACS ``.xtc``, an AMBER
    ``.nc``, anything not run through ``-pbc mol`` -- routinely stores a
    molecule split across a box face. Nothing downstream of here images
    anything: RMSD, RMSF, radius of gyration, SASA and clustering all read
    ``traj.xyz`` directly, so a split protein gives a radius of gyration
    several times too large, an RMSF two orders of magnitude too large, and
    every one of them succeeds, writes its file, draws its figure and
    reports ``status="ok"``.

    Anchored on the macromolecules where there are any, so the protein
    stays whole, and every other solute molecule is then moved to the copy
    of it nearest them (:func:`_nearest_copies`). The ligand and ions were
    anchors too, and MDTraj keeps an anchor in whichever copy it was stored
    in: a ligand that had left the pocket was measured in the copy the
    engine wrote, up to a box length away, and a radius of gyration of
    protein and ligand came out that much too large. MDTraj's own placement
    of the others rounds fractional coordinates, which is exact only for a
    rectangular box and misses in the dodecahedron and octahedron setup
    builds by default, hence the exact search. Where there is no
    macromolecule, every solute molecule anchors, as before.

    The imaging is MDTraj's, computed over every frame at once
    (:mod:`fastmdxplora.analysis.imaging`): MDTraj compared every atom of
    one chain with every atom of the other to place a dimer, about a
    quarter of a second a frame for 1AKE, and the same coordinates now take
    a few milliseconds.

    Failure is not fatal: a topology without bonds cannot be made whole, and
    an analysis of what was loaded beats refusing to load it. The reason is
    logged rather than swallowed, so a silently unimaged run can be
    recognised afterwards.
    """
    if trajectory.unitcell_vectors is None:
        return trajectory
    from fastmdxplora.analysis.residues import _is_polymer

    try:
        topology = trajectory.topology
        molecules = topology.find_molecules()
        solute = [m for m in molecules
                  if not all(a.residue.is_water for a in m)]
        # Older MDTraj raises from ``is_nucleic``; _is_polymer answers anyway.
        large = [m for m in solute if any(_is_polymer(a.residue) for a in m)]
        anchors = large or solute
        if not anchors:
            # Solvent alone: MDTraj's guess finds no molecule above three
            # atoms and raises, which left a water box wrapped atom by atom
            # split. Any one molecule anchors it, as in `image_whole`.
            try:
                anchors = topology.guess_anchor_molecules()
            except ValueError:
                anchors = [max(molecules, key=len)] if molecules else []
        from fastmdxplora.analysis.imaging import image_trajectory

        image_trajectory(trajectory, anchors, [m for m in molecules if m not in anchors])
    except Exception as exc:  # MDTraj raises a variety of types
        logger.warning(
            "Could not image molecules across the periodic boundary (%s); "
            "the trajectory is analysed as stored. If it was written without "
            "molecules made whole, contacts and shape descriptors will be wrong "
            "in ways that do not announce themselves.", _named(exc),
        )
        from fastmdxplora.analysis.base import IMAGING_FAILED, _mark

        _mark(trajectory, IMAGING_FAILED)
        return trajectory
    if large:
        anchored = {id(m) for m in large}
        try:
            _nearest_copies(trajectory, large,
                            [m for m in solute if id(m) not in anchored])
        except Exception as exc:  # the molecules are whole; only placement is lost
            logger.warning(
                "Molecules were made whole, but could not be moved to the copy "
                "nearest the macromolecule (%s); a ligand or ion may be analysed "
                "in a periodic copy up to a box length away.", _named(exc),
            )
    return trajectory


def _solute_molecules(topology: md.Topology) -> tuple[list[list[int]], list[list[int]]]:
    """The atoms of each protein or nucleic acid molecule, and of each other
    one that an analysis measures from it: no water, ion or lipid."""
    from fastmdxplora.analysis.frame_coordinate import _molecule_of
    from fastmdxplora.analysis.residues import _is_polymer
    from fastmdxplora.lipids import is_lipid

    # A ligand's bonds are often not in a file: a residue is one molecule.
    of = _molecule_of(topology)
    held: dict[int, list[int]] = {}
    chains, left_out = set(), set()
    for residue in topology.residues:
        water_or_lipid = residue.is_water or is_lipid(residue.name)
        for atom in residue.atoms:
            held.setdefault(int(of[atom.index]), []).append(atom.index)
            if water_or_lipid:
                left_out.add(int(of[atom.index]))
        if residue.n_atoms and _is_polymer(residue):
            chains.add(int(of[next(residue.atoms).index]))
    return ([atoms for m, atoms in held.items() if m in chains],
            [atoms for m, atoms in held.items()
             if m not in chains and m not in left_out and len(atoms) >= 6])


def _without_false_bonds(trajectory: md.Trajectory) -> md.Topology:
    """The topology without the bonds over a gap in the residue numbers that no
    frame holds at a bond's length: over a loop that the structure lacks, or
    from the end of one chain to the start of the next in a file with no mark
    between them."""
    topology = trajectory.topology
    kept = []
    for bond in topology.bonds:
        one, other = bond
        if abs(one.residue.resSeq - other.residue.resSeq) <= 1 or np.linalg.norm(
                trajectory.xyz[:, one.index] - trajectory.xyz[:, other.index],
                axis=1).min() < 0.25:
            kept.append((one.index, other.index))
    if len(kept) == topology.n_bonds:
        return topology
    topology = topology.copy()
    atoms = list(topology.atoms)
    topology._bonds = []
    for one, other in kept:
        topology.add_bond(atoms[one], atoms[other])
    return topology


def is_fitted(trajectory: md.Trajectory) -> bool | None:
    """Whether the frames were fitted onto a reference before they were given;
    None where they may have been (:func:`_in_place`)."""
    return {"fitted": True, None: False}.get(_in_place(trajectory))


def _in_place(trajectory: md.Trajectory) -> str | None:
    """How the structure stays in place: "fitted", its centre "still" and no
    more, or "near" where it was; None where it moves.

    In a run a molecule moves and turns; in a fitted trajectory the atoms it
    was fitted by keep their centre and do not turn, in every frame. Looked
    for with the selections programs fit by (alpha carbons, the backbone, all
    but hydrogen, all), by mass and not, for each molecule and for all of the
    solute. Where their centre is still and they turn, the frames were fitted
    onto another structure, or centred and no more. A fit onto a part (a
    domain, a pocket) leaves the whole of the molecule nearly in place, as a
    short run does. Not asked of every atom with the water: an engine takes
    out the drift of the whole, so its centre is still in a sound run too."""
    if trajectory.unitcell_vectors is None or trajectory.n_frames < 3:
        return None
    molecules, _others = _solute_molecules(trajectory.topology)
    if not molecules:
        return None
    groups = [sorted(i for m in molecules for i in m)]
    solute = set(groups[0])
    # What a person may have fitted by: a molecule, one that the file bonds to
    # the next, or a chain that is one by its number and not by its bonds.
    apart = _without_false_bonds(trajectory)
    for found in (molecules,
                  [] if apart is trajectory.topology else _solute_molecules(apart)[0],
                  [[a.index for a in chain.atoms if a.index in solute]
                   for chain in trajectory.topology.chains]):
        groups += [one for one in map(sorted, sorted(found, key=len, reverse=True)[:8])
                   if one and one not in groups]
    if not any(residue.is_water for residue in trajectory.topology.residues):
        # With its ligand and its ions, as a dry trajectory is fitted by every atom.
        groups.append(list(range(trajectory.n_atoms)))
    frames = np.unique(np.linspace(0, trajectory.n_frames - 1, FITTED_FRAMES_READ).astype(int))
    atoms = list(trajectory.topology.atoms)
    by_name = ({"CA", "P"}, {"N", "CA", "C"}, {"N", "CA", "C", "O"},
               {"P", "O5'", "C5'", "C4'", "C3'", "O3'"})
    still = False
    for group in groups:
        chosen = [[i for i in group if atoms[i].name in names] for names in by_name]
        chosen += [[i for i in group if atoms[i].element is not None
                    and atoms[i].element.symbol != "H"], group]
        for of in chosen:
            if len(of) < 4:
                continue
            xyz = np.asarray(trajectory.xyz[np.ix_(frames, of)], dtype=np.float64)
            masses = np.array([atoms[i].element.mass if atoms[i].element is not None else 0.0
                               for i in of])
            for weights in (np.ones(len(of)), masses):
                if weights.sum() <= 0:
                    continue
                if _stays_put(xyz, weights / weights.sum()):
                    return "fitted"
                still = still or _stays_put(xyz, weights / weights.sum(), turn=np.inf)
    if still:
        return "still"
    largest = max(molecules, key=len)
    xyz = np.asarray(trajectory.xyz[np.ix_(frames, largest)], dtype=np.float64)
    even = np.full(len(largest), 1.0 / len(largest))
    return "near" if _stays_put(xyz, even, MAYBE_CENTRE_NM, MAYBE_TURN) else None


def _stays_put(xyz: np.ndarray, weights: np.ndarray, centre: float | None = None,
               turn: float = FITTED_TURN) -> bool:
    if centre is None:
        centre = max(FITTED_CENTRE_NM, ROUNDED_CENTRE_NM * float(np.sqrt(np.sum(weights ** 2))))
    centres = np.einsum("fai,a->fi", xyz, weights)
    if np.max(np.linalg.norm(centres - centres[0], axis=1)) > centre:
        return False
    about = xyz - centres[:, None, :]
    moved = np.sqrt(np.einsum("fai,a->f", (about - about[0]) ** 2, weights))
    if np.max(moved) < FITTED_LEAST_MOTION_NM:
        return False
    # The turn of each frame that would lay it best on the first.
    left, _held, right = np.linalg.svd(
        np.einsum("fai,a,aj->fij", about, weights, about[0]))
    sign = np.sign(np.linalg.det(left @ right))
    left[:, :, 2] *= sign[:, None]
    # By how far it moves the atoms: about its own axis a rod's turn is noise.
    turned = np.einsum("fai,fij->faj", about, left @ right - np.eye(3))
    far = np.sqrt(np.einsum("fai,a->f", turned ** 2, weights))
    radius = np.sqrt(np.einsum("fai,a->f", about ** 2, weights))
    return bool(np.all(far <= turn * radius))


def _in_contact(xyz: np.ndarray, one: list[int], other: list[int], within: float = 0.6) -> bool:
    from scipy.spatial import cKDTree

    return bool(np.min(cKDTree(xyz[one]).query(xyz[other])[0]) <= within)


def _named_in_its_chain(residue: Any) -> str:
    return f"{residue} (chain {residue.chain.index + 1})"


def _of_a_study(path: Path) -> bool:
    """Whether the file is a study's own production, as its run wrote it."""
    from fastmdxplora.config.recorded import the_study_that_ran

    study = the_study_that_ran(path)
    return study is not None and (study / "simulation" / "simulation_parameters.json").is_file()


def no_box(trajectory: md.Trajectory) -> str:
    """Why there is no box, as the start of a refusal."""
    return ("The box of this trajectory was put aside, as its frames look fitted onto a reference"
            if getattr(trajectory, FITTED, False) else "This trajectory carries no unit cell")


def why_no_box(trajectory: md.Trajectory) -> str:
    """And its end: how that comes, or what to do."""
    return (" Give the trajectory as it was before the fit." if getattr(trajectory, FITTED, False)
            else " A trajectory stripped of its box, or one built in vacuum, does this.")


def _in_other_copies(trajectory: md.Trajectory) -> str | None:
    """Which molecules of the solute lie in another copy of the box than the
    first, or are broken across it, as the frames are given; None for none.

    By lengths alone, which a fit leaves as they were. A molecule further off
    than half the box's longest diagonal is not in its nearest copy; one whose
    distance changes by more than half the box from a frame to the next was
    put in another."""
    from fastmdxplora.analysis.base import _bonds_and_widths, _split_frames, narrowest_width

    topology = _without_false_bonds(trajectory)
    whole = trajectory if topology is trajectory.topology else md.Trajectory(
        trajectory.xyz, topology, trajectory.time, trajectory.unitcell_lengths,
        trajectory.unitcell_angles)
    bonds, widths = _bonds_and_widths(whole)
    molecules, others = _solute_molecules(topology)
    solute = np.zeros(trajectory.n_atoms, dtype=bool)
    solute[[i for m in (*molecules, *others) for i in m]] = True
    if bonds is not None:
        bonds = bonds[solute[bonds[:, 0]]]
        if len(bonds) and (broken := _split_frames(trajectory, bonds, widths)).any():
            return f"a molecule is broken across the box in frame {int(np.argmax(broken))}"
    half = 0.5 * np.asarray(narrowest_width(trajectory), dtype=np.float64)
    box = np.asarray(trajectory.unitcell_vectors, dtype=np.float64)
    signs = np.array([(1, a, b) for a in (-1, 1) for b in (-1, 1)], dtype=np.float64)
    farthest = 0.5 * np.linalg.norm(np.einsum("si,fij->fsj", signs, box), axis=2).max(axis=1)
    first = max(molecules, key=len)
    named = trajectory.topology.atom
    centre = trajectory.xyz[:, first].mean(axis=1, dtype=np.float64)
    for molecule in (*molecules, *others):
        if molecule is first:
            continue
        away = np.linalg.norm(
            trajectory.xyz[:, molecule].mean(axis=1, dtype=np.float64) - centre, axis=1)
        # Two long ones in contact can have their centres that far apart.
        off = [int(f) for f in np.flatnonzero(away > farthest)
               if not _in_contact(trajectory.xyz[f], first, molecule)]
        if off:
            at = off[0]
        elif len(away) > 1 and (jumps := np.abs(np.diff(away)) > half[1:]).any():
            at = int(np.argmax(jumps)) + 1
        else:
            continue
        return (f"{_named_in_its_chain(named(molecule[0]).residue)} and the rest of its molecule "
                "lie in another copy of the box than that of "
                f"{_named_in_its_chain(named(first[0]).residue)} in frame {at}")
    return None


def _without_a_box_that_no_longer_fits(trajectory: md.Trajectory) -> md.Trajectory:
    """A fitted trajectory with its box put aside, or refused where its
    molecules lie in different copies of the box.

    A fit turns the atoms and not the box, so the box no longer says where
    their copies are. Molecules moved by it were torn apart: the radius of
    gyration of a peptide's four chains came out at 0.56 nm for 0.47."""
    in_place = _in_place(trajectory)
    if in_place is None:
        return trajectory
    from fastmdxplora.analysis.base import _mark

    apart = _in_other_copies(trajectory)
    instead = ("Give the trajectory as it was before the fit, as each analysis makes the fit it "
               "needs itself; or make its molecules whole and bring them together first, and fit "
               "it then.")
    if in_place != "fitted":
        if apart is not None:
            said = ("It cannot be told whether the frames of this trajectory were fitted onto a "
                    "reference before they were given: the structure stays in place as a fit "
                    f"leaves it, as centring or a short run does too, and {apart}. Molecules are "
                    "made whole and brought together by the box, which is right for the frames of "
                    "a run. If these were fitted, the box was not turned with them, and radii, "
                    f"contacts and distances between molecules are wrong. {instead}")
            logger.warning(said)
            _mark(trajectory, MAYBE_FITTED, said)
        elif in_place == "still":
            _mark(trajectory, CENTRE_STILL,
                  "It cannot be told whether the frames of this trajectory were fitted onto a "
                  "reference before they were given: the centre of the structure stays where it is, "
                  "as a fit onto another structure leaves it, and centring too. If they were "
                  "fitted, the box was not turned with them, and what needs it is wrong ({}): give "
                  "the trajectory as it was before the fit. If they were only centred, nothing is.")
            logger.info("The centre of the structure stays where it is in this trajectory, as "
                        "centring or a fit leaves it.")
        else:
            logger.info(
                "The structure stays nearly in place in this trajectory, as a fit onto a part of it "
                "leaves it, and as a short run does too. If it was fitted, what needs its box (the "
                "image check, radial distributions, coordination numbers, water sites) is "
                "wrong, as a fit does not turn the box.")
        return trajectory
    if apart is not None:
        raise TrajectoryLoadError(
            "The frames of this trajectory look fitted onto a reference (or centred, of a "
            f"molecule held as it was), and {apart}. A fit does not turn the box, so "
            "they cannot be brought together again, and numbers over both would be wrong. "
            + instead, code="analysis.trajectory.fitted_apart")
    logger.warning(
        "The frames of this trajectory look fitted onto a reference (or centred, of a molecule "
        "held as it was) before they were given. A fit does not turn the box, so the box "
        "is not used: what needs one (the image check, radial distributions, coordination "
        "numbers, water sites, a bilayer's area) is not computed. Give the trajectory as it was "
        "before the fit to have them: each analysis makes the fit it needs itself.")
    trajectory.unitcell_vectors = None
    _mark(trajectory, FITTED)
    return trajectory


def _named(exc: Exception) -> str:
    """An exception as its type and message, so an empty message still says something."""
    return f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__


def _nearest_copies(trajectory: md.Trajectory, anchors: list, others: list) -> None:
    """Move each molecule in ``others`` to its copy nearest the anchors.

    Nearest by centre: the lattice vector that puts the molecule's centroid
    closest to the anchors' centroid, frame by frame. Searched exactly, over
    every lattice vector within two cells of the fractional-rounding guess,
    which covers the reduced boxes OpenMM writes whatever their shape.
    Molecules are moved whole, so they stay made whole.
    """
    if not others:
        return
    xyz = trajectory.xyz
    box = np.asarray(trajectory.unitcell_vectors, dtype=np.float64)   # (F, 3, 3), rows
    inverse = np.linalg.inv(box)
    shifts = np.array(list(np.ndindex(5, 5, 5)), dtype=np.float64) - 2.0   # (125, 3)
    lattice = np.einsum("kj,fji->fki", shifts, box)                      # (F, 125, 3)
    anchor_atoms = np.fromiter((a.index for m in anchors for a in m), dtype=np.int64)
    centre = xyz[:, anchor_atoms, :].astype(np.float64).mean(axis=1)    # (F, 3)
    for molecule in others:
        atoms = np.fromiter((a.index for a in molecule), dtype=np.int64)
        offset = xyz[:, atoms, :].astype(np.float64).mean(axis=1) - centre
        guess = -np.rint(np.einsum("fi,fij->fj", offset, inverse))
        offset = offset + np.einsum("fj,fji->fi", guess, box)
        candidates = offset[:, None, :] + lattice                        # (F, 125, 3)
        best = np.argmin(np.einsum("fki,fki->fk", candidates, candidates), axis=1)
        move = np.einsum("fj,fji->fi", guess, box) + lattice[np.arange(len(best)), best]
        xyz[:, atoms, :] += move[:, None, :].astype(xyz.dtype)


def _clock_breaks(times: np.ndarray, paths: list[Path]) -> str | None:
    """What is said of the times a file holds where its frames are not one run
    saved at one interval, or None. A run written twice into one file, or with
    a part missing, was read as one even series: its axis folded back, and its
    correlation times and errors, counted in frames, went by with no word."""
    if (times.ndim != 1 or times.size < 3 or not np.all(np.isfinite(times))
            or not {path.suffix.lower() for path in paths} <= FORMATS_THAT_CARRY_A_CLOCK):
        return None
    steps = np.diff(times)
    if not np.any(steps):
        return None
    usual = float(np.median(np.abs(steps[steps != 0])))
    if np.spacing(np.float32(np.abs(times).max())) > 0.1 * usual:
        # So far along that a file in single precision cannot hold the interval.
        return None

    def ps(value: float) -> str:
        return f"{value:,.6g} ps"

    whose = f"The times in {paths[0].name}" if len(paths) == 1 else "The files' times"
    counted = ("Correlation times, independent samples and errors are counted in frames, as if "
               "these were evenly spaced")
    back = np.flatnonzero(steps <= 0)
    # Each of several files may have a clock of its own (`_with_one_clock`).
    if back.size > len(paths) - 1:
        at = int(back[0])
        repeated = int(np.count_nonzero(times[1:] <= np.maximum.accumulate(times)[:-1]))
        if repeated < WORTH_A_WORD * times.size:
            logger.info("%s hold %d frames of times already past, as after a restart.", whose,
                        repeated)
            return None
        more = (f", and back again in {back.size - 1} more place{'' if back.size == 2 else 's'}"
                if back.size > 1 else "")
        return (f"{whose} do not go forward: they go from {ps(times[at])} back to "
                f"{ps(times[at + 1])}{more}. Two runs, or a part of a run a second time, are in "
                "one file. The frames are taken in the order they are in; what is there twice "
                "counts twice, and two runs are read as one that went on. Analyze each run alone "
                "(`--first` and `--last`), or write the file again with its frames once.")
    off = np.where(steps > 0, steps - usual, 0.0)
    if len(paths) > 1:
        # Each is strided from its own first frame: a short step where one ends.
        off = np.maximum(off, 0.0)
    uneven = np.flatnonzero(np.abs(off) > 0.25 * usual)
    if not uneven.size or max(float(np.abs(off[uneven]).sum()) / (usual * steps.size),
                              uneven.size / steps.size) < WORTH_A_WORD:
        return None
    at = int(uneven[np.argmax(np.abs(off[uneven]))])
    return (f"{whose} are not evenly spaced: the usual step is {ps(usual)}, and {uneven.size:,} "
            f"of the {steps.size:,} steps between frames "
            + ("is another, " if uneven.size == 1 else "are others, the furthest off ")
            + f"from {ps(times[at])} to {ps(times[at + 1])}. {counted}, so they are off by as much "
            "as frames are missing or were saved at another interval. Give a file with evenly "
            "spaced frames, or analyze each part alone (`--first` and `--last`).")


def _going_forward(times: np.ndarray) -> np.ndarray:
    """Times that went back, for an axis: a run that begins again goes on at
    the usual interval after the one before it; a part that is there a second
    time is set between the frames on either side, which keep their times."""
    usual = float(np.median(np.abs(np.diff(times)[np.diff(times) != 0]))) or 1.0
    laid = np.array(times, dtype=float)
    began, i = 0, 1
    while i < laid.size:
        if laid[i] > laid[i - 1]:
            i += 1
            continue
        later = np.flatnonzero(laid[i:] > laid[i - 1])
        if later.size and (laid[i] == laid[i - 1] or laid[i] > laid[began] + 0.5 * usual):
            on = i + int(later[0])
            laid[i:on] = np.linspace(laid[i - 1], laid[on], on - i + 2)[1:-1]
            i = on
        else:
            laid[i:] += laid[i - 1] - laid[i] + usual
            began = i
        i += 1
    return laid


def _with_one_clock(trajectory: md.Trajectory, n_files: int) -> md.Trajectory:
    """One time axis across files, rather than each shot keeping its own.

    ``md.load([run01.dcd, run02.dcd])`` concatenates the coordinates and
    leaves every file's ``time`` starting where that file started, so a
    two-shot load comes back with `[0..9, 0..9]`. Every time-series figure
    then draws an x axis that runs forward, jumps back, and overplots the
    second half on the first; `water_sites` computes residence from
    `time[-1] - time[0]` and gets the length of one shot. The docstring
    advertises exactly this usage -- "name them run01.dcd, run02.dcd ... for
    multi-shot data".

    Each block is re-offset to continue the one before it, keeping the
    spacing the files carry. Where the time is already monotonic -- one file,
    or files whose clocks were written continuously -- nothing is touched.
    """
    time = getattr(trajectory, "time", None)
    if n_files < 2 or time is None or len(time) < 2:
        return trajectory
    if np.all(np.diff(time) > 0):
        return trajectory

    step = float(np.median(np.diff(time)[np.diff(time) > 0])) if np.any(
        np.diff(time) > 0) else 1.0
    mended = np.array(time, dtype=float)
    for index in range(1, len(mended)):
        if mended[index] <= mended[index - 1]:
            mended[index:] += mended[index - 1] - mended[index] + step
    trajectory.time = mended
    logger.info(
        "The %d trajectory files each carried their own clock, so the time "
        "axis ran backwards where one ended and the next began. They are "
        "joined end to end at the interval the files use (%.4g ps); frame "
        "order is unchanged.", n_files, step,
    )
    return trajectory


def _frames_in(path: Path, top: Path | None) -> int | None:
    """How many frames one trajectory file holds, or None where it cannot say."""
    from fastmdxplora.utils import suppress_native_output

    try:
        with suppress_native_output(), md.open(str(path)) as handle:
            return int(len(handle))
    except Exception:  # noqa: BLE001 - a format without a length; count instead
        pass
    try:
        with suppress_native_output():
            loaded = (md.load(str(path), top=str(top)) if top is not None
                      else md.load(str(path)))
        return int(loaded.n_frames)
    except Exception:  # noqa: BLE001 - the caller falls back and says so
        return None


def written_frames(
    paths: list[Path], top: Path | None, stride: int | None, n_loaded: int
) -> np.ndarray:
    """Which frame of the run, counted across every file, each loaded frame is.

    MDTraj strides each file on its own from that file's first frame, so
    with several files the loaded frames are not every ``stride``-th frame
    of the run: two files of five frames at stride 2 give frames 0, 2, 4 of
    the first and 0, 2, 4 of the second, which are frames 0, 2, 4, 5, 7, 9
    of the run, not 0 to 10. Built from each file's own length; where a
    length cannot be read, the frames are taken as one stream and the log
    says so.
    """
    step = int(stride) if stride and int(stride) > 0 else 1
    one_stream = np.arange(n_loaded, dtype=np.int64) * step
    if step == 1 or len(paths) < 2:
        return one_stream
    frames: list[np.ndarray] = []
    offset = 0
    for path in paths:
        length = _frames_in(path, top)
        if length is None:
            logger.warning(
                "Could not read how many frames %s holds, so the %d files are "
                "taken as one stream strided by %d. With several files that "
                "is only right where every file's length is a multiple of the "
                "stride.", path.name, len(paths), step)
            return one_stream
        frames.append(offset + np.arange(0, length, step, dtype=np.int64))
        offset += length
    joined = np.concatenate(frames)
    if joined.size != n_loaded:
        logger.warning(
            "The %d files hold %d frames at stride %d by their own lengths, "
            "and %d were loaded, so they are taken as one stream.",
            len(paths), joined.size, step, n_loaded)
        return one_stream
    return joined


def _with_a_real_clock(
    trajectory: md.Trajectory,
    paths: list[Path],
    saving_interval_ps: float | None,
    stride: int | None,
    written: np.ndarray | None = None,
) -> md.Trajectory:
    """The run's own clock, or none at all -- never the frame index.

    A DCD read through MDTraj comes back with ``time`` equal to the frame
    index in picoseconds (see ``FORMATS_THAT_CARRY_A_CLOCK``). Every
    time-series figure takes its x axis from ``time`` and labels it
    "Time (ns)", so on a 100 ns run saved every 50 ps the axis reads 0-2 ns
    and says nothing about being wrong. Audited across every run on one
    workstation: 75 of 75 trajectories carried a fabricated clock, understated
    by up to 50x on production runs and *overstated* five-fold on short ones,
    because the interval crosses 1 ps somewhere between the two.

    Worse than the axis, ``analysis/reweight.py`` places each frame in a
    metadynamics deposition history by comparing this clock against PLUMED's,
    which is real. On a 100 ns run every frame is then matched against only
    the hills laid in the first 2 ns, so the reweighting under-corrects a
    fully biased ensemble -- and unlike the failure that module's docstring
    describes, this one leaves the effective sample size looking healthy and
    raises no complaint.

    Three cases, and the third is the point:

    * The format carries a clock and it varies -- trust it, touch nothing.
    * The interval is known -- build the clock from it. Frame ``k`` was
      written at ``(k + 1) * interval`` because a reporter fires after its
      first interval, not at step zero. ``written`` gives ``k`` for each
      loaded frame (:func:`written_frames`); without it, every
      ``stride``-th frame of one stream.
    * Neither -- **fill ``time`` with NaN.** A frame axis is honest and a
      wrong nanosecond axis is not, and NaN is the one marker that survives
      slicing, joining and ``atom_slice`` (checked, not assumed), so it still
      says "no clock" by the time a figure asks. An arbitrary attribute does
      not survive ``traj[a:b]``, which every analysis does.

    Note that the guard already in ``frame_axis`` cannot stand in for this.
    It asks whether the clock *varies*; a frame index varies perfectly, and
    ``np.allclose`` against NaN is False, so a NaN clock would read as usable.
    Both readings are fixed there by requiring the values to be finite.
    """
    n = trajectory.n_frames
    if n == 0:
        return trajectory

    suffixes = {p.suffix.lower() for p in paths}
    time = getattr(trajectory, "time", None)
    carries_its_own = (
        bool(suffixes) and suffixes <= FORMATS_THAT_CARRY_A_CLOCK
        and time is not None and len(time) > 1
        and bool(np.all(np.isfinite(time)))
        and not bool(np.allclose(time, time[0]))
    )
    if carries_its_own:
        return trajectory

    if saving_interval_ps and float(saving_interval_ps) > 0:
        step = int(stride) if stride and int(stride) > 0 else 1
        interval = float(saving_interval_ps)
        if written is None or len(written) != n:
            written = np.arange(n, dtype=np.float64) * step
        trajectory.time = (
            (np.asarray(written, dtype=np.float64) + 1.0) * interval
        ).astype(np.float32)
        logger.info(
            "Time axis: %.4g ps between saved "
            "frames%s, so %d frames span %.4g ns. The file format does not "
            "carry this and MDTraj would otherwise report one picosecond per "
            "frame.",
            interval, "" if step == 1 else f" x stride {step}",
            n, float(trajectory.time[-1]) / 1000.0,
        )
        return trajectory

    trajectory.time = np.full(n, np.nan, dtype=np.float32)
    logger.warning(
        "No saving interval is recorded for this trajectory and %s does not "
        "carry one, so there is no way to know how much simulated time a "
        "frame represents. Time-series figures will be plotted against frame "
        "number rather than against a nanosecond axis that would be invented. "
        "Give --saving-interval-ps (`analysis.saving_interval_ps`), the time "
        "between two frames in ps, to label them in time.",
        ", ".join(sorted(suffixes)) or "the format",
    )
    return trajectory


def load_trajectory(
    traj: TrajectoryInput,
    top: PathLike | None = None,
    *,
    stride: int | None = None,
    first: int | None = None,
    last: int | None = None,
    saving_interval_ps: float | None = None,
    as_simulated: bool = False,
) -> md.Trajectory:
    """Load one or more trajectory files into a single MDTraj trajectory.

    Parameters
    ----------
    traj : path, list of paths, or glob pattern
        Trajectory file(s) to load. When multiple files are provided, they
        are concatenated in lexicographic order (so name them ``run01.dcd``,
        ``run02.dcd``, ... for multi-shot data).
    top : path, optional
        Topology file. If omitted, the function attempts to auto-resolve
        from a sibling .pdb file.
    stride : int, optional
        Read every ``stride``-th frame.
    first, last : int, optional
        Frame slice applied after loading. ``last`` is exclusive (Python
        slice semantics).
    saving_interval_ps : float, optional
        Picoseconds of simulated time between saved frames. Required to put
        a trajectory in a format that does not carry its own clock -- DCD
        above all -- on a real time axis; without it such a trajectory is
        given a NaN clock and every time series is drawn against frame
        number. Ignored for formats that carry the clock themselves.
    as_simulated : bool
        The file is as the run that made it wrote it, so it is not looked at
        for a fit made since.

    Returns
    -------
    mdtraj.Trajectory
        A single trajectory with the requested topology attached. Always
        the concatenation of all input files.

    Raises
    ------
    TrajectoryLoadError
        If files are missing, topology cannot be resolved, or MDTraj fails
        to parse the data.

    Examples
    --------
    Single trajectory with auto-resolved topology::

        traj = load_trajectory("production.dcd")  # needs production.pdb

    Multiple trajectories with explicit topology::

        traj = load_trajectory(
            ["run01.dcd", "run02.dcd", "run03.dcd"],
            top="topology.pdb",
        )

    Glob pattern with stride::

        traj = load_trajectory("run*.dcd", top="topology.pdb", stride=10)
    """
    traj_paths = _resolve_paths(traj)
    for p in traj_paths:
        if not p.exists():
            raise TrajectoryLoadError(f"Trajectory file not found: {p}")

    top_path = _resolve_topology(traj_paths, top)
    # Insertion codes, which MDTraj does not keep: trypsin's 184A and 184
    # otherwise load as two residues numbered 184 in one chain. Read from
    # whichever file gives the topology, the trajectory itself where it is a
    # PDB or an mmCIF file.
    from fastmdxplora.analysis.residues import remember_insertion_codes

    remember_insertion_codes(top_path if top_path is not None else traj_paths[0])

    logger.debug(
        "Loading %d trajectory file(s) with topology=%s, stride=%s",
        len(traj_paths),
        top_path,
        stride,
    )

    # MDTraj's DCD/PDB plugins write raw C-level messages straight to the
    # OS file descriptors ("dcdplugin) detected standard 32-bit DCD
    # file..."), bypassing Python's logging and stream objects. Redirect
    # fds 1 and 2 around the load to suppress them.
    from fastmdxplora.utils import suppress_native_output

    try:
        with suppress_native_output():
            if top_path is not None:
                trajectory = md.load(
                    [str(p) for p in traj_paths],
                    top=str(top_path),
                    stride=stride,
                )
            else:
                trajectory = md.load([str(p) for p in traj_paths], stride=stride)
    except Exception as exc:  # MDTraj raises a variety of types
        raise TrajectoryLoadError(
            f"MDTraj failed to load trajectory: {exc}"
        ) from exc

    # MDTraj returns a list for a single file; coerce to a Trajectory.
    if isinstance(trajectory, list):
        trajectory = md.join(trajectory)

    # The elements that a file without them left to be guessed.
    from fastmdxplora.analysis.elements import elements_are_guessed, name_the_elements

    if elements_are_guessed(top_path if top_path is not None else traj_paths[0]):
        name_the_elements(trajectory.topology)
    # The bonds a residue's own name kept from it, before anything reads them.
    from fastmdxplora.analysis.connectivity import complete_protein_bonds

    if trajectory.n_frames:
        complete_protein_bonds(
            trajectory.topology, trajectory.xyz[0],
            None if trajectory.unitcell_vectors is None else trajectory.unitcell_vectors[0])
    if not as_simulated and not all(_of_a_study(path) for path in traj_paths):
        trajectory = _without_a_box_that_no_longer_fits(trajectory)
    fitted = {name: getattr(trajectory, name) for name in (FITTED, MAYBE_FITTED, CENTRE_STILL)
              if hasattr(trajectory, name)}
    trajectory = _made_whole(trajectory)
    held = np.array(trajectory.time, dtype=float)
    trajectory = _with_one_clock(trajectory, len(traj_paths))
    # Last, so it wins: where the interval is known it supersedes both what
    # the file said and what the seam-mender inferred, and where it is not
    # known the clock is marked absent rather than left as a frame index.
    written = (written_frames(traj_paths, top_path, stride, trajectory.n_frames)
               if saving_interval_ps else None)
    times = np.array(trajectory.time, dtype=float)
    trajectory = _with_a_real_clock(
        trajectory, traj_paths, saving_interval_ps, stride, written)
    its_own = np.array_equal(times, np.asarray(trajectory.time, dtype=float))

    joins = _loaded_joins(traj_paths, top_path, stride, trajectory.n_frames)

    if first is not None or last is not None:
        n = trajectory.n_frames
        f = first if first is not None else 0
        l = last if last is not None else n
        if not (0 <= f <= l <= n):
            raise TrajectoryLoadError(
                f"Invalid frame slice [{f}:{l}] for trajectory with {n} frames."
            , code="analysis.option.out_of_range")
        trajectory, held = trajectory[f:l], held[f:l]
        joins = tuple(j - f for j in joins if f < j < l)

    # Of the frames taken: a sound part of a file that breaks is sound.
    if its_own and not as_simulated and trajectory.n_frames:
        if uneven := _clock_breaks(held, traj_paths):
            logger.warning(uneven)
            setattr(trajectory, UNEVEN_CLOCK, uneven)
        steps = np.diff(held)
        if len(traj_paths) == 1 and np.all(np.isfinite(held)) and np.any(steps) \
                and np.any(steps <= 0):
            trajectory.time = _going_forward(held)
            setattr(trajectory, AS_IN_THE_FILE, held)

    setattr(trajectory, SEGMENT_JOINS, joins)
    setattr(trajectory, THE_FILE_S_CLOCK, its_own)
    for name, value in fitted.items():
        setattr(trajectory, name, value)

    # Measured once here, on what is handed on, so the analyses need not.
    from fastmdxplora.analysis.base import mark_wholeness

    mark_wholeness(trajectory)
    logger.debug(
        "Loaded trajectory: %d frames, %d atoms, %d residues",
        trajectory.n_frames,
        trajectory.n_atoms,
        trajectory.n_residues,
    )
    return trajectory
