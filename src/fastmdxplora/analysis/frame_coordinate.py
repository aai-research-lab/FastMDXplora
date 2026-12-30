"""A biased coordinate's own value in each frame of the trajectory.

Undoing a bias needs the coordinate where each frame was. PLUMED writes it
every so many steps and the trajectory is saved every so many others, so a
frame can fall between two of PLUMED's rows. Read off the straight line
between them, a torsion that jumped was placed where it never was, and one
that crossed ±pi went through zero. The frame holds the coordinate itself:
here it is computed from the frame's atoms, as ``plumed.dat`` defines it.

A definition not of a form known here, or one whose value does not agree with
PLUMED's own where a frame of the run and a row fall together, is not used:
the caller reads between the rows and says so, and why.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from fastmdxplora.analysis.connectivity import complete_protein_bonds
from fastmdxplora.utils.logging import get_logger

logger = get_logger("analysis.frame_coordinate")

__all__ = ["between_rows", "coordinate_of_frames", "rows_of_frames", "same_frames"]

#: How far a value computed here may lie from PLUMED's, where both exist, in
#: hill widths: the hills summed at it then differ by well under a hundredth
#: of a hill.
AGREES_WITHIN_WIDTHS = 0.05
#: How many frames must fall on a row for the agreement to say anything.
FRAMES_TO_CHECK_ON = 3
#: The frames of the run read for that where too few analysed ones do.
FRAMES_READ_TO_CHECK = 20
#: Frames taken at a time, and atoms times frames, so that a long trajectory
#: is not copied whole.
FRAMES_AT_A_TIME = 2_000
ATOMS_AT_A_TIME = 3_000_000
#: What a pair whose nearest copy has to be searched for costs, in pairs
#: whose copy has not.
SEARCHED = 20
#: The most atoms, or pairs of them, times frames this is done for: some
#: minutes. Past it the line between the rows is read.
MOST_WORK = 1_000_000_000

#: Of a definition written in a way that is not read here.
DISAGREES = "what the frames give does not agree with PLUMED's own values"
NOT_ITS_FRAMES = "the trajectory is not the run's own, and has no frame to check it by"
NOT_KNOWN = "its definition is not one that can be computed here"


class NotComputed(Exception):
    """Why a coordinate could not be computed from the frames."""


def rows_of_frames(times: np.ndarray, row_times: np.ndarray) -> np.ndarray:
    """The row written at each frame's own time, -1 where there is none."""
    times, row_times = np.asarray(times, float), np.asarray(row_times, float)
    if not row_times.size:
        return np.full(times.shape, -1)
    order = np.argsort(row_times, kind="stable")
    sorted_times = row_times[order]
    after = np.clip(np.searchsorted(sorted_times, times), 0, len(order) - 1)
    before = np.clip(after - 1, 0, None)
    nearest = np.where(np.abs(sorted_times[before] - times)
                       <= np.abs(sorted_times[after] - times), before, after)
    # A trajectory's clock is in single precision, and rounds by half a spacing.
    # More than that would take in, late in a long run, what lies steps away.
    rounds = 0.6 * np.spacing(np.abs(times).astype(np.float32)).astype(float)
    close = np.abs(sorted_times[nearest] - times) <= np.maximum(1e-4, rounds)
    return np.where(close, order[nearest], -1)


def between_rows(times: np.ndarray, row_times: np.ndarray, values: np.ndarray,
                 periodic: bool) -> np.ndarray:
    """The straight line between PLUMED's rows, the short way round a circle."""
    if not periodic:
        return np.interp(times, row_times, values)
    line = np.interp(times, row_times, np.unwrap(values))
    return (line + np.pi) % (2 * np.pi) - np.pi


def _names_the_same(traj: Any, simulation: Path) -> bool:
    """Whether the trajectory's atoms are the run's own, in their order: a
    trajectory of a person's own can hold as many in another."""
    import mdtraj as md

    def named(topology: Any) -> list[tuple[str, str, int]]:
        return [(a.name, a.residue.name, a.residue.resSeq) for a in topology.atoms]

    name = "trajectory_topology.pdb"
    if not (simulation / name).is_file():
        name = "topology.pdb"
    written = md.load_topology(str(simulation / name))
    # Named as the trajectory's were when it was loaded.
    complete_protein_bonds(written)
    return named(written) == named(traj.topology)


def _serials_in(traj: Any, simulation: Path) -> dict[int, int] | None:
    """Where each atom of the simulated system, by PLUMED's count, is in the
    trajectory, which can hold fewer (the water left out)."""
    def atoms(name: str) -> list[tuple[str, ...]]:
        with open(simulation / name, encoding="utf-8") as held:
            return [(line[12:16].strip(), line[17:20].strip(), line[21:27].strip())
                    for line in held if line.startswith(("ATOM  ", "HETATM"))]

    try:
        whole = atoms("topology.pdb")
        saved = (atoms("trajectory_topology.pdb")
                 if (simulation / "trajectory_topology.pdb").is_file() else whole)
    except (OSError, ValueError):
        return None
    if len(saved) != traj.n_atoms or not _names_the_same(traj, simulation):
        return None
    found: dict[int, int] = {}
    serial = 0
    for index, atom in enumerate(saved):
        while serial < len(whole) and whole[serial] != atom:
            serial += 1
        if serial == len(whole):
            return None
        serial += 1
        found[serial] = index
    return found


class _Frames:
    """The points a definition is made of, frame by frame."""

    def __init__(self, traj: Any, at: dict[int, int], bias: Any,
                 masses: "dict[int, float] | None" = None) -> None:
        self.xyz, self.cell = traj.xyz, traj.unitcell_vectors
        self.at, self.bias = at, bias
        # The system's own, which repartitioned hydrogens change.
        self.masses = [getattr(a.element, "mass", None) or 0.0 for a in traj.topology.atoms]
        for serial, mass in (masses or {}).items():
            if serial in at:
                self.masses[at[serial]] = mass
        self.half = None
        if self.cell is not None:
            # Under half the narrowest width a difference is its shortest copy.
            volume = np.abs(np.linalg.det(self.cell))
            faces = np.stack([np.linalg.norm(np.cross(self.cell[:, i], self.cell[:, j]), axis=-1)
                              for i, j in ((1, 2), (2, 0), (0, 1))])
            self.half = 0.5 * (volume / faces).min(0)

    def index(self, serial: int) -> int:
        if serial not in self.at:
            raise NotComputed("the trajectory does not hold every atom it is defined by")
        return self.at[serial]

    def of(self, index: "int | list[int]") -> np.ndarray:
        return np.asarray(self.xyz[:, index], dtype=float)

    def shortest(self, delta: np.ndarray, within: float | None = None) -> np.ndarray:
        """Differences, frames first, as their shortest periodic copies.

        A copy shorter than half the narrowest width is the one rounding to
        the nearest cell gives, so the search among the neighbours is left to
        what rounding leaves longer; and to none, where only copies
        ``within`` a distance shorter than that are asked about."""
        if self.cell is None:
            return delta
        from fastmdxplora.simulation.seeding import shortest_vector

        half = self.half.reshape((-1,) + (1,) * (delta.ndim - 2))
        far = np.nonzero(np.linalg.norm(delta, axis=-1) >= half)
        if far[0].size:
            delta = delta.copy()
            cells = self.cell[far[0]].astype(float)
            shifts = np.round(np.linalg.solve(cells.transpose(0, 2, 1),
                                              delta[far][..., None])[..., 0])
            delta[far] -= np.einsum("ni,nij->nj", shifts, cells)
            if within is None or within >= float(self.half.min()):
                still = np.linalg.norm(delta[far], axis=-1) >= self.half[far[0]]
                left = tuple(axis[still] for axis in far)
                if left[0].size:
                    delta[left] = shortest_vector(delta[left], self.cell[left[0]])
        return delta

    def work(self, times: int) -> None:
        if times * self.frames_asked > MOST_WORK:
            raise NotComputed("it would take too long for so many atoms and frames")

    #: How many frames are asked for in all; a block holds fewer.
    frames_asked = 0

    def group(self, serials: list[int]) -> tuple[np.ndarray, np.ndarray]:
        """A group's atoms, each beside the one before, as PLUMED makes a
        group whole; and their masses."""
        index = [self.index(serial) for serial in serials]
        if not index:
            raise NotComputed(NOT_KNOWN)
        self.work(len(index))
        points = self.of(index)
        steps = self.shortest(np.diff(points, axis=1))
        points[:, 1:] = points[:, :1] + np.cumsum(steps, axis=1)
        return points, np.array([self.masses[i] for i in index])

    def point(self, word: str) -> np.ndarray:
        """An atom, or a group's centre of mass."""
        from fastmdxplora.report.biasing import _serials

        if word.isdigit():
            return self.of(self.index(int(word)))
        action = self.bias.by_label(word)
        if action is None or action.name != "COM":
            raise NotComputed(NOT_KNOWN)
        points, masses = self.group(_serials(action.words["ATOMS"]))
        return np.einsum("fij,i->fj", points, masses / masses.sum())

    def value(self, label: str) -> np.ndarray:
        from fastmdxplora.report.biasing import _serials

        action = self.bias.by_label(label)
        if action is None:
            raise NotComputed(NOT_KNOWN)
        if action.name == "RMSD":
            return self.fitted(action)
        if action.name == "CONTACTMAP":
            return self.contacts(action)
        if action.name == "COORDINATION":
            return self.coordination(action)
        if action.name == "CUSTOM":
            return self.height(action)
        if "NOPBC" in action.words:
            raise NotComputed(NOT_KNOWN)
        words = action.words.get("ATOMS", "").split(",")
        if action.name == "GYRATION" and not set(action.words) - {"ATOMS"}:
            points, _masses = self.group(_serials(action.words["ATOMS"]))
            return np.sqrt(((points - points.mean(1, keepdims=True)) ** 2).sum(-1).mean(-1))
        arms = {"DISTANCE": 2, "ANGLE": 3, "TORSION": 4}.get(action.name)
        if arms != len(words) or set(action.words) - {"ATOMS"}:
            raise NotComputed(NOT_KNOWN)
        points = [self.point(word) for word in words]
        steps = [self.shortest(b - a) for a, b in zip(points, points[1:])]
        if action.name == "DISTANCE":
            return np.linalg.norm(steps[0], axis=-1)
        if action.name == "ANGLE":
            back, on = -steps[0], steps[1]
            return np.arctan2(np.linalg.norm(np.cross(back, on), axis=-1), (back * on).sum(-1))
        first, second = np.cross(steps[0], steps[1]), np.cross(steps[1], steps[2])
        axis = np.linalg.norm(steps[1], axis=-1)
        return np.arctan2(axis * (steps[0] * second).sum(-1), (first * second).sum(-1))


    def fitted(self, action: Any) -> np.ndarray:
        """`ligand_rmsd`: the reference's fitted atoms laid on the frame's,
        and the distance of the measured ones, each group beside the atom
        PLUMED was told to put it beside."""
        from fastmdxplora.report.biasing import _serials

        name = Path(action.words["REFERENCE"]).name
        serials, places, fit, measured = [], [], [], []
        with open(self.bias.folder / name, encoding="utf-8") as held:
            for line in held:
                if line.startswith(("ATOM  ", "HETATM")):
                    serials.append(_serial(line[6:11]))
                    places.append([float(line[a:a + 8]) / 10 for a in (30, 38, 46)])
                    fit.append(float(line[54:60]))
                    measured.append(float(line[60:66]))
        placed: dict[int, np.ndarray] = {}
        for whole in self.bias.named("WHOLEMOLECULES"):
            for n in range(len(whole.words)):
                before = None
                for serial in _serials(whole.words[f"ENTITY{n}"]):
                    here = placed[serial] if serial in placed else self.of(self.index(serial))
                    if before is not None:
                        here = before + self.shortest(here - before)
                    placed[serial] = before = here
        there = np.array(places)
        here = np.stack([placed[serial] for serial in serials], axis=1)
        fit, measured = np.array(fit) / sum(fit), np.array(measured) / sum(measured)
        centre = np.einsum("fij,i->fj", here, fit)
        a, b = here - centre[:, None], there - fit @ there
        u, _s, vt = np.linalg.svd(np.einsum("fij,i,ik->fjk", a, fit, b))
        flip = np.ones((len(here), 3))
        flip[:, 2] = np.sign(np.linalg.det(u @ vt))
        moved = np.einsum("fij,fjk->fik", a, (u * flip[:, None, :]) @ vt)
        return np.sqrt((((moved - b) ** 2).sum(-1) * measured).sum(-1))

    def contacts(self, action: Any) -> np.ndarray:
        """`q`: the weighted sum of its switched contacts."""
        import re

        total = np.zeros(len(self.xyz))
        self.work(sum(1 for key in action.words if key.startswith("ATOMS")))
        n = 1
        while f"ATOMS{n}" in action.words:
            i, k = (self.index(int(w)) for w in action.words[f"ATOMS{n}"].split(","))
            shape = dict(re.findall(r"(\w+)=(\S+)", action.words[f"SWITCH{n}"]))
            if not action.words[f"SWITCH{n}"].startswith("Q "):
                raise NotComputed(NOT_KNOWN)
            apart = np.linalg.norm(self.shortest(self.of(i) - self.of(k)), axis=-1)
            total += float(action.words[f"WEIGHT{n}"]) / (1 + np.exp(
                float(shape["BETA"]) * (apart - float(shape["LAMBDA"]) * float(shape["REF"]))))
            n += 1
        if n == 1 or "SUM" not in action.words:
            raise NotComputed(NOT_KNOWN)
        return total


    def coordination(self, action: Any) -> np.ndarray:
        """`coordination`, its switching function ended as PLUMED ends one by
        default: where it falls to 1e-5, scaled to reach zero there."""
        from fastmdxplora.report.biasing import _serials

        words = action.words
        if set(words) - {"GROUPA", "GROUPB", "R_0", "NN", "MM"} \
                or (words.get("NN"), words.get("MM")) != ("6", "12"):
            raise NotComputed(NOT_KNOWN)
        groups = []
        for key in ("GROUPA", "GROUPB"):
            held = self.bias.by_label(words[key])
            groups.append([self.index(serial) for serial in _serials(
                words[key] if held is None else held.words["ATOMS"])])
        first, second = groups
        if not first or not second:
            raise NotComputed(NOT_KNOWN)
        near = self.cell is None or 1e-5 ** (1 / (6 - 12)) * float(words["R_0"]) \
            < float(self.half.min())
        self.work(len(first) * len(second) * (1 if near else SEARCHED))
        ends = 1e-5 ** (1 / (6 - 12))
        least = 1 / (1 + ends ** 6)
        total = np.zeros(len(self.xyz))
        others = self.of(second)
        for i in first:
            r = np.linalg.norm(self.shortest(
                others - self.of(i)[:, None], within=ends * float(words["R_0"])),
                axis=-1) / float(words["R_0"])
            if i in second:
                r[:, second.index(i)] = ends
            total += np.where(r < ends, (1 / (1 + r ** 6) - least) / (1 - least), 0.0).sum(-1)
        return total

    def height(self, action: Any) -> np.ndarray:
        """`membrane_depth`: the z of one centre above another."""
        label, dot, part = action.words.get("ARG", "").partition(".")
        between = self.bias.by_label(label)
        if part != "z" or action.words.get("FUNC") != "z" or between is None \
                or between.name != "DISTANCE" or "COMPONENTS" not in between.words:
            raise NotComputed(NOT_KNOWN)
        below, above = (self.point(word) for word in between.words["ATOMS"].split(","))
        return self.shortest(above - below)[:, 2]


def _serial(text: str) -> int:
    """An atom's number, in hybrid-36 past 99,999."""
    text = text.strip()
    if text.isdigit():
        return int(text)
    return int(text, 36) - 10 * 36 ** 4 + 100_000


def _masses_of(simulation: Path) -> dict[int, float]:
    """The masses the engine moved, by PLUMED's count; empty where the system
    is not there, and the elements' are used."""
    import re

    from fastmdxplora.simulation.pipeline import setup_records_of

    try:
        prepared = setup_records_of(simulation.parent)
        text = (Path(prepared) / "system.xml").read_text(encoding="utf-8")
    except (OSError, TypeError, ValueError):
        return {}
    return {serial: float(mass) for serial, mass in enumerate(
        re.findall(r'<Particle mass="([^"]+)"', text), start=1)}


class _TheRun:
    """The run's own frames, a few at a time, by the step they were saved at."""

    def __init__(self, traj: Any, simulation: Path) -> None:
        import json

        record = json.loads((simulation / "simulation_parameters.json").read_text(
            encoding="utf-8"))
        settings = {**(record.get("parameters") or {}),
                    **{k: v for k, v in (record.get("resolved") or {}).items() if v is not None}}
        self.apart = (float(settings["trajectory_interval_steps"])
                      * float(settings["timestep_fs"]) / 1000)
        self.path, self.like = simulation / "production.dcd", traj
        self.topology = traj.topology

    def times(self) -> np.ndarray:
        import mdtraj as md

        with md.open(str(self.path)) as held:
            return (np.arange(len(held)) + 1.0) * self.apart

    def frames(self, chosen: np.ndarray) -> Any:
        import mdtraj as md

        xyz, lengths, angles = [], [], []
        with md.open(str(self.path)) as held:
            for frame in chosen:
                held.seek(int(frame))
                at, length, angle = held.read(1)
                xyz.append(at[0] / 10)
                if length is not None:
                    lengths.append(length[0] / 10)
                    angles.append(angle[0])
        found = md.Trajectory(np.array(xyz), self.topology)
        if self.like.unitcell_vectors is not None and len(lengths) == len(chosen):
            found.unitcell_lengths, found.unitcell_angles = np.array(lengths), np.array(angles)
        return found


#: How far, in nm, a distance within one molecule may differ between two copies
#: of a frame: a compressed file rounds each place to 0.001 nm.
SAME_WITHIN_NM = 0.005
#: Up to here it tells nothing: a file rounded to 0.01 nm, or a frame just after.
NOT_THE_SAME_NM = 0.02
#: Atoms compared, spread over those both files hold.
ATOMS_COMPARED = 80


def _molecule_of(topology: Any) -> np.ndarray:
    """A number for each atom, one for all of a molecule: what bonds join, and
    a residue whose bonds the file does not give."""
    of = np.arange(topology.n_atoms)

    def root(i: int) -> int:
        while of[i] != i:
            of[i] = of[of[i]]
            i = of[i]
        return i

    for residue in topology.residues:
        first = None
        for atom in residue.atoms:
            first = atom.index if first is None else first
            of[root(atom.index)] = root(first)
    for one, other in topology.bonds:
        of[root(one.index)] = root(other.index)
    return np.array([root(i) for i in range(topology.n_atoms)])


def same_frames(traj: Any, simulation: Path | str) -> bool | None:
    """Whether the frames of a file are the run's own at the times the file
    gives them; None where that cannot be told.

    Judged by distances within each molecule, between the atoms both files
    hold: a copy with atoms left out, turned onto a reference or with its
    molecules put in another copy of the box keeps them, and another part of
    the run does not. Between two molecules of one chain (its ions, its
    lipids) a distance changes with the copy of the box.
    """
    import mdtraj as md

    simulation = Path(simulation)

    def named(topology: Any, by_chain: bool) -> dict[tuple, int]:
        found: dict[tuple, int] = {}
        twice = set()
        for atom in topology.atoms:
            if atom.residue.is_water:
                continue
            residue = atom.residue
            key = (getattr(residue.chain, "chain_id", None) if by_chain else None,
                   residue.resSeq, residue.name, atom.name)
            if key in found:
                twice.add(key)
            found[key] = atom.index
        return {key: at for key, at in found.items() if key not in twice}

    try:
        saved = simulation / "trajectory_topology.pdb"
        topology = md.load_topology(str(saved if saved.is_file()
                                        else simulation / "topology.pdb"))
        complete_protein_bonds(topology)
        # By chain, unless the file's chains are not named as the run's are;
        # then what is in two chains is left out.
        for by_name in (True, False):
            ours, theirs = named(traj.topology, by_name), named(topology, by_name)
            both = [key for key in ours if key in theirs]
            if len(both) > 1:
                break
        # Residues numbered otherwise match some atoms by chance, and wrongly.
        if len(both) < len(ours):
            return None
        molecule = _molecule_of(topology)
        together: dict[int, list[tuple]] = {}
        for key in both:
            together.setdefault(int(molecule[theirs[key]]), []).append(key)
        pairs = []
        # The largest first, so that many small ones do not take its place.
        for keys in sorted(together.values(), key=len, reverse=True)[:ATOMS_COMPARED]:
            of = _some(np.arange(len(keys)), max(4, ATOMS_COMPARED * len(keys) // len(both)))
            pairs += [(keys[a], keys[b]) for i, a in enumerate(of) for b in of[i + 1:]]
        here = _some(np.arange(traj.n_frames), FRAMES_READ_TO_CHECK)
        if not pairs or not here.size:
            return None
        run = _TheRun(traj, simulation)
        run.topology = topology
        saved_at = run.times()
        same = rows_of_frames(np.asarray(traj.time, float)[here], saved_at)
        if np.any(same < 0):
            return False

        def apart(held: Any, chosen: np.ndarray, index: dict[tuple, int]) -> np.ndarray:
            first = np.array([index[a] for a, _b in pairs])
            second = np.array([index[b] for _a, b in pairs])
            return np.array([np.linalg.norm(held.xyz[f][first] - held.xyz[f][second], axis=1)
                             for f in chosen])

        every = np.arange(len(here))
        own = apart(run.frames(same), every, theirs)
        most = float(np.max(np.abs(apart(traj, here, ours) - own)))
        if most > SAME_WITHIN_NM:
            return False if most > NOT_THE_SAME_NM else None
        # A rigid piece has the same distances in every frame, and tells nothing.
        other = apart(run.frames((same + len(saved_at) // 2) % len(saved_at)), every, theirs)
        moved = np.any(np.abs(other - own) > SAME_WITHIN_NM, axis=1)
        return True if moved.any() else None
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        logger.debug("The file's frames were not compared with the run's: %r", exc)
        return None


def _some(of: np.ndarray, most: int) -> np.ndarray:
    """At most ``most`` of them, spread from the first to the last."""
    return of[np.unique(np.linspace(0, len(of) - 1, most).astype(int))] if of.size else of


def coordinate_of_frames(traj: Any, simulation: Path | str, labels: list[str],
                         plumed: np.ndarray, row_times: np.ndarray, rows: np.ndarray,
                         widths: np.ndarray, periodic: "tuple[bool, ...]"
                         ) -> tuple[np.ndarray | None, str]:
    """The biased variables in the frames that have no row, frames by
    variables; or None, and why.

    ``plumed`` holds PLUMED's rows, written at ``row_times``, ``rows`` the one
    at each frame's time (:func:`rows_of_frames`) and ``widths`` the hills'
    widths, by which the agreement with PLUMED is judged.
    """
    from fastmdxplora.report.biasing import bias_of

    simulation = Path(simulation)
    try:
        bias = bias_of(simulation)
        if bias is None:
            raise NotComputed("the PLUMED input is not in the study")
        if traj.n_frames != len(rows):
            raise NotComputed("the frames are not those whose times were given")
        at = _serials_in(traj, simulation)
        if at is None:
            raise NotComputed("the trajectory's atoms are not those of the study's system")
        masses = _masses_of(simulation)
        missed, on_a_row = np.flatnonzero(rows < 0), np.flatnonzero(rows >= 0)

        def values(held: Any, chosen: np.ndarray) -> np.ndarray:
            found = []
            step = max(1, min(FRAMES_AT_A_TIME, ATOMS_AT_A_TIME // max(held.n_atoms, 1)))
            for start in range(0, len(chosen), step):
                block = _Frames(held[chosen[start:start + step]], at, bias, masses)
                block.frames_asked = len(chosen)
                found.append(np.column_stack([block.value(label) for label in labels]))
            return np.vstack(found)

        def agrees(ours: np.ndarray, theirs: np.ndarray) -> bool:
            apart = ours - theirs
            for i, wraps in enumerate(periodic):
                if wraps:
                    apart[:, i] = (apart[:, i] + np.pi) % (2 * np.pi) - np.pi
            return bool(np.all(np.abs(apart) <= AGREES_WITHIN_WIDTHS * np.asarray(widths, float)))

        if len(on_a_row) >= FRAMES_TO_CHECK_ON:
            some = _some(on_a_row, FRAMES_READ_TO_CHECK)
            checked, theirs = values(traj, some), plumed[rows[some]]
        else:
            # A stride can pass every row over. The run's own frames that fall
            # on one check the definition, and some analysed frames, against
            # the run's at their times, that they are the run's.
            try:
                run = _TheRun(traj, simulation)
                saved = run.times()
                found = rows_of_frames(saved, row_times)
                on = _some(np.flatnonzero(found >= 0), FRAMES_READ_TO_CHECK)
                here = _some(np.arange(traj.n_frames), FRAMES_READ_TO_CHECK)
                same = rows_of_frames(np.asarray(traj.time, float)[here], saved)
                if np.any(same < 0):
                    raise NotComputed(NOT_ITS_FRAMES)
                if on.size >= FRAMES_TO_CHECK_ON:
                    few, twins = run.frames(on), run.frames(same)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise NotComputed("the run's own frames could not be read to check it by") from exc
            if on.size < FRAMES_TO_CHECK_ON:
                raise NotComputed("no frames of the run fall where PLUMED wrote a value, "
                                  "to check it by")
            every = np.arange(len(here))
            if not agrees(values(traj, here), values(twins, every)):
                raise NotComputed(NOT_ITS_FRAMES)
            checked, theirs = values(few, np.arange(few.n_frames)), plumed[found[on]]
        if not agrees(checked, theirs):
            raise NotComputed(DISAGREES)
        return (values(traj, missed) if missed.size else np.empty((0, len(labels)))), ""
    except NotComputed as why:
        return None, str(why)
    except Exception as exc:  # noqa: BLE001 - a refinement: the averages stand without it
        logger.debug("The biased coordinate was not computed from the frames: %r", exc)
        return None, NOT_KNOWN
