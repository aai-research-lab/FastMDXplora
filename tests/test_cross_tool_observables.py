"""The cross-tool RMSD and Rg measure what the run measures.

Trypsin's 2.6.1 benchmark missed its 1e-3 nm threshold on both: the
reference RMSD selected `name CA`, which also took the calcium ion (resname
CA) wrapped on its own across the box (0.698 nm off in 9,972 of 10,000
frames), and the reference Rg read raw coordinates, where the bound
benzamidine sat in another periodic copy in 2,059 of 10,000 frames (0.145
nm off). The reference now places molecules as the analyses image them and
is checked here against the run's own `RMSD` and `Rg` on imaged frames:
an ion and a wrapped ligand, a dodecahedron, a ligand of two residues and a
protein of two chains stored in different copies.
"""

from __future__ import annotations

import numpy as np
import pytest

md = pytest.importorskip("mdtraj")

from fastmdxplora.validation.cross_tool import (  # noqa: E402
    REFERENCE_RMSD_SELECTION,
    _zero_identical_frames,
    nearest_copy_shift,
    nearest_copy_shifts,
    recorded_rg_selection,
    recorded_rmsd,
    run_molecules,
)

#: A rhombic dodecahedron (xy-square), as OpenMM writes it reduced, d = 5 nm.
DODECAHEDRON = 5.0 * np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
                               [0.5, 0.5, np.sqrt(2.0) / 2.0]])

TURNS = ((1.0, 1.5, 1.5), (1.38, 1.8, 1.3), (1.62, 1.4, 1.9), (1.95, 1.7, 1.6))


def _add_chain(top, xyz, origin, first=1):
    chain = top.add_chain()
    for i, at in enumerate(TURNS):
        residue = top.add_residue("ALA", chain, resSeq=first + i)
        for name, element, offset in (("N", "N", (0.0, 0.0, 0.0)),
                                      ("CA", "C", (0.15, 0.0, 0.0)),
                                      ("C", "C", (0.25, 0.1, 0.0)),
                                      ("O", "O", (0.25, 0.22, 0.0))):
            top.add_atom(name, md.element.get_by_symbol(element), residue)
            xyz.append(np.array(offset) + np.array(at) + np.asarray(origin))


def _add_ligand(top, xyz, at, residues=1):
    chain = top.add_chain()
    atoms = []
    for r in range(residues):
        residue = top.add_residue("BEN" if r == 0 else "BEX", chain, resSeq=500 + r)
        for name, offset in (("C1", (0.0, 0.0, 0.0)), ("C2", (0.14, 0.0, 0.0)),
                             ("N1", (0.07, 0.12, 0.0))):
            atoms.append(top.add_atom(name, md.element.get_by_symbol(name[0]), residue))
            xyz.append(np.array(offset) + np.array(at) + np.array([0.0, 0.0, 0.15 * r]))
    for i in range(1, len(atoms)):
        top.add_bond(atoms[i - 1], atoms[i])


def _trajectory(top, base, vectors, frames, move):
    """``base`` repeated over ``frames``, the protein jiggled a little so its
    RMSD is a number to agree on, then ``move(frame, xyz)`` applied."""
    out = np.repeat(np.asarray(base)[None], frames, axis=0)
    protein = top.select("protein")
    jiggle = np.random.default_rng(0).normal(0.0, 0.02, (frames, len(protein), 3))
    jiggle[0] = 0.0
    out[:, protein] += jiggle
    for f in range(frames):
        move(f, out[f])
    traj = md.Trajectory(out.astype(np.float32), top)
    traj.unitcell_vectors = np.repeat(np.asarray(vectors)[None], frames, axis=0).astype(np.float32)
    return traj


def _ion_and_ligand(box=3.0, frames=6):
    """One chain, a calcium ion named CA wrapping across the cell, and a
    ligand bound beside the protein written one box vector away in every
    other frame."""
    top, xyz = md.Topology(), []
    _add_chain(top, xyz, (0.0, 0.0, 0.0))
    ion = top.add_residue("CA", top.add_chain(), resSeq=480)
    top.add_atom("CA", md.element.calcium, ion)
    xyz.append(np.array([2.9, 1.5, 1.5]))
    _add_ligand(top, xyz, (1.4, 1.9, 1.5))
    top.create_standard_bonds()

    def move(f, x):
        x[-4, 0] = (2.9 + 0.08 * f) % box
        if f % 2:
            x[-3:, 0] += box
    return _trajectory(top, xyz, np.eye(3) * box, frames, move)


def test_the_reference_rmsd_leaves_out_an_ion_named_ca():
    traj = _ion_and_ligand()
    chosen = traj.topology.select(REFERENCE_RMSD_SELECTION)
    names = {traj.topology.atom(i).residue.name for i in chosen}
    assert names == {"ALA"} and len(chosen) == 4
    # "name CA" alone took the ion too.
    assert len(traj.topology.select("name CA")) == 5


def _nearest_by_brute_force(delta, vectors, reach=4):
    cells = np.array(list(np.ndindex(*(2 * reach + 1,) * 3)), float) - reach
    candidates = delta + cells @ vectors
    return candidates[np.argmin((candidates ** 2).sum(axis=1))] - delta


@pytest.mark.parametrize("vectors", [
    np.eye(3) * 3.0,
    np.array([[3.0, 0.0, 0.0], [1.0, 2.8, 0.0], [0.5, 0.7, 2.6]]),
    DODECAHEDRON,
])
def test_a_group_one_box_vector_away_is_brought_back(vectors):
    anchor = np.array([1.2, 1.3, 1.1])
    for row in vectors:
        shift = nearest_copy_shift(anchor + row + 0.05, anchor, vectors)
        assert np.allclose(shift, -row)
    assert np.allclose(nearest_copy_shift(anchor + 0.1, anchor, vectors), 0.0)
    assert np.allclose(nearest_copy_shift(anchor, anchor, np.zeros((3, 3))), 0.0)


def test_the_nearest_copy_is_found_in_a_dodecahedron_where_rounding_misses():
    d = 5.0
    delta = np.array([0.45 * d, 0.0, -0.2 * d])
    rounded = -np.rint(np.linalg.solve(DODECAHEDRON.T, delta)) @ DODECAHEDRON
    exact = _nearest_by_brute_force(delta, DODECAHEDRON)
    assert np.linalg.norm(delta + rounded) > np.linalg.norm(delta + exact) + 0.1
    assert np.allclose(nearest_copy_shift(delta, 0.0, DODECAHEDRON), exact)
    offsets = np.random.default_rng(1).uniform(-0.9 * d, 0.9 * d, (500, 3))
    shifts = nearest_copy_shifts(offsets, np.zeros(3), DODECAHEDRON)
    for delta, shift in zip(offsets, shifts):
        assert np.isclose(np.linalg.norm(delta + shift),
                          np.linalg.norm(delta + _nearest_by_brute_force(delta, DODECAHEDRON)))


class _Frames:
    """Enough of an MDAnalysis universe for `_zero_identical_frames`."""

    def __init__(self, frames):
        self.frames, self.current = frames, 0
        outer = self

        class _Trajectory:
            def __getitem__(self, i):
                outer.current = i

        class _Group:
            @property
            def positions(self):
                return outer.frames[outer.current]

        self.trajectory, self._group = _Trajectory(), _Group()

    def select_atoms(self, _):
        return self._group


def test_only_a_nan_in_a_frame_identical_to_the_reference_reads_zero():
    reference = np.ones((4, 3), dtype=np.float32)
    frames = [reference.copy(), reference + 0.1, reference.copy(),
              np.full((4, 3), np.nan, np.float32)]
    rmsd = np.array([np.nan, np.nan, 0.02, np.nan])
    out = _zero_identical_frames(rmsd, _Frames(frames), "sel", reference)
    assert out[0] == 0.0 and out[2] == 0.02
    assert np.isnan(out[1]) and np.isnan(out[3])


def _dodecahedron_ligand(frames=6):
    """One chain and a ligand about 0.4 of the box from the protein's centre,
    written in a far copy in odd frames: rounding picks the wrong copy."""
    top, xyz = md.Topology(), []
    _add_chain(top, xyz, (2.0, 2.0, 1.0))
    centre = np.mean(xyz, axis=0)
    _add_ligand(top, xyz, centre + np.array([2.25, 0.0, -1.0]))
    top.create_standard_bonds()

    def move(f, x):
        if f % 2:
            x[-3:] += DODECAHEDRON[2] - DODECAHEDRON[0]
    return _trajectory(top, xyz, DODECAHEDRON, frames, move)


def _two_residue_ligand(box=3.0, frames=6):
    """A ligand of two bonded residues straddling the half-box surface, each
    residue's centroid nearer a different copy: moved whole, as the run
    moves the molecule."""
    top, xyz = md.Topology(), []
    _add_chain(top, xyz, (0.0, 0.0, 0.0))
    centre = np.mean(xyz, axis=0)
    _add_ligand(top, xyz, centre + np.array([0.0, 0.0, 1.365]), residues=2)
    top.create_standard_bonds()

    def move(f, x):
        if f % 2:
            x[-6:, 2] -= box
    return _trajectory(top, xyz, np.eye(3) * box, frames, move)


def _two_chains(box=4.0, frames=6):
    """Two chains in contact, the second written one box vector away in odd
    frames, as OpenMM wraps each molecule by itself."""
    top, xyz = md.Topology(), []
    _add_chain(top, xyz, (0.0, 0.0, 0.0))
    _add_chain(top, xyz, (0.0, 0.6, 0.0), first=5)
    top.create_standard_bonds()

    def move(f, x):
        if f % 2:
            x[16:32, 1] += box
    return _trajectory(top, xyz, np.eye(3) * box, frames, move)


def _waters(box=3.0, frames=6):
    """One chain and a ligand (whose CONECT records give MDAnalysis bonds),
    with a water straddling the half-box surface: an atom with no bonds goes
    with its residue, so the water moves whole rather than atom by atom."""
    top, xyz = md.Topology(), []
    _add_chain(top, xyz, (0.0, 0.0, 0.0))
    centre = np.mean(xyz, axis=0)
    _add_ligand(top, xyz, centre + np.array([0.0, 0.4, 0.0]))
    water = top.add_residue("HOH", top.add_chain(), resSeq=700)
    for name, offset in (("O", (0.0, 0.0, 1.38)), ("H1", (0.06, 0.0, 1.54)),
                         ("H2", (-0.06, 0.0, 1.54))):
        top.add_atom(name, md.element.get_by_symbol(name[0]), water)
        xyz.append(centre + np.array(offset))
    top.create_standard_bonds()

    def move(f, x):
        if f % 2:
            x[-3:, 2] -= box
    return _trajectory(top, xyz, np.eye(3) * box, frames, move)


def _covalent_ligand(box=2.2, frames=6):
    """A ligand bonded to the chain whose centroid lies more than half the
    box from the protein's along z: part of the protein's molecule, so
    never moved. A guard on the topology's molecules; without them
    MDAnalysis's own CONECT bonds keep it with the protein too."""
    top, xyz = md.Topology(), []
    _add_chain(top, xyz, (0.0, 0.0, 0.0))
    centre = np.mean(xyz, axis=0)
    anchor = top.atom(top.select("resSeq 4 and name O")[0])
    residue = top.add_residue("LIG", top.add_chain(), resSeq=600)
    previous = anchor
    start = xyz[anchor.index]
    for k in range(14):
        atom = top.add_atom(f"C{k + 1}", md.element.carbon, residue)
        top.add_bond(previous, atom)
        xyz.append(start + np.array([0.0, 0.0, 0.15 * (k + 1)]))
        previous = atom
    assert abs(np.mean(xyz[-14:], axis=0) - centre)[2] > box / 2
    top.create_standard_bonds()
    return _trajectory(top, xyz, np.eye(3) * box, frames, lambda f, x: None)


def _at_the_far_end(name, box=5.0, frames=6):
    """A long L-shaped chain and a three-atom residue ``name`` beside its far
    end, more than half the box from the protein's centre. A free residue
    the run counts as protein (SAH, in MDTraj's list and not MDAnalysis's)
    is anchored and placed by its contact, so it stays; placed by its
    centroid it would go a box length away."""
    top, xyz = md.Topology(), []
    chain = top.add_chain()
    spots = ([(0.0, 0.35 * i, 0.0) for i in range(6)]
             + [(0.0, 0.0, 0.35 * i) for i in range(1, 6)]
             + [(0.38 * i, 0.0, 0.0) for i in range(1, 9)])
    for i, at in enumerate(spots):
        residue = top.add_residue("ALA", chain, resSeq=i + 1)
        for atom, element, offset in (("N", "N", (0.0, 0.0, 0.0)),
                                      ("CA", "C", (0.15, 0.0, 0.0)),
                                      ("C", "C", (0.25, 0.1, 0.0)),
                                      ("O", "O", (0.25, 0.22, 0.0))):
            top.add_atom(atom, md.element.get_by_symbol(element), residue)
            xyz.append(np.array(offset) + np.array(at))
    centre = np.mean(xyz, axis=0)
    end = max(x[0] for x in xyz)
    residue = top.add_residue(name, top.add_chain(), resSeq=600)
    previous = None
    for k, offset in enumerate(((0.0, 0.0, 0.0), (0.14, 0.0, 0.0), (0.07, 0.12, 0.0))):
        atom = top.add_atom(f"C{k + 1}", md.element.carbon, residue)
        if previous is not None:
            top.add_bond(previous, atom)
        previous = atom
        xyz.append(np.array([end + 0.35, 0.0, 0.0]) + np.array(offset))
    assert np.mean(xyz[-3:], axis=0)[0] - centre[0] > box / 2
    top.create_standard_bonds()
    return _trajectory(top, xyz, np.eye(3) * box, frames, lambda f, x: None)


def _sah():
    return _at_the_far_end("SAH")


def _shared_chain_id(box=4.0, frames=6):
    """`_two_chains` written with both chains as chain A: two molecules with
    no bond between them, one chain identifier."""
    return _two_chains(box, frames)


def _molecules(pdb):
    """The topology's molecules and the run's anchors, as `cmd_observables`
    finds them."""
    return run_molecules(md.load_topology(str(pdb)))


def test_the_run_s_recorded_options_are_read_where_the_analyses_write_them(tmp_path):
    from fastmdxplora.analysis.rg import Rg
    from fastmdxplora.analysis.rmsd import RMSD

    traj = _ion_and_ligand()
    RMSD(ref=-1, align=False, output_dir=tmp_path).run(traj)
    Rg(output_dir=tmp_path).run(traj)
    import json

    def read(name):
        return json.loads((tmp_path / name / "options.json").read_text())

    assert recorded_rmsd(read("rmsd")) == (REFERENCE_RMSD_SELECTION, -1, False)
    assert recorded_rg_selection(read("rg")) == "all"
    assert recorded_rmsd({}) == (REFERENCE_RMSD_SELECTION, 0, True)
    assert recorded_rg_selection({}) == "protein"


@pytest.mark.parametrize("from_topology", [True, False])
@pytest.mark.parametrize("build, rg_selection, moved", [
    (_ion_and_ligand, "protein or resname BEN", 3),
    (_dodecahedron_ligand, "protein or resname BEN", 3),
    (_two_residue_ligand, "protein or resname BEN BEX", 3),
    (_two_chains, "protein", None),
    (_waters, "protein or resname BEN HOH", 3),
    (_covalent_ligand, "protein or resname LIG", None),
    (_shared_chain_id, "protein", None),
    (_sah, "protein or resname SAH", None),
])
def test_the_reference_agrees_with_the_run(tmp_path, request, build, rg_selection, moved,
                                           from_topology):
    mda = pytest.importorskip("MDAnalysis")
    from fastmdxplora.analysis.loading import _made_whole
    from fastmdxplora.analysis.rg import Rg
    from fastmdxplora.analysis.rmsd import RMSD
    from fastmdxplora.validation.cross_tool import reference_observables

    if build in (_shared_chain_id, _sah) and not from_topology:
        # Known limits of the fallback: one chain identifier for two
        # molecules; a free residue MDTraj calls protein and MDAnalysis not.
        request.applymarker(pytest.mark.xfail(strict=True, reason="needs the run's molecules"))
    traj = build()
    traj[0].save_pdb(str(tmp_path / "top.pdb"))
    if build is _shared_chain_id:
        text = (tmp_path / "top.pdb").read_text().splitlines()
        text = [line[:21] + "A" + line[22:] if line.startswith(("ATOM", "HETATM", "TER"))
                else line for line in text]
        (tmp_path / "top.pdb").write_text("\n".join(text) + "\n")
    traj.save_dcd(str(tmp_path / "traj.dcd"))
    # The run's own analyses, on the frames as it images them.
    imaged = _made_whole(md.load(str(tmp_path / "traj.dcd"), top=str(tmp_path / "top.pdb")))
    run_rmsd = RMSD().compute(imaged)
    run_rg = np.asarray(Rg(selection=rg_selection).compute(imaged)).reshape(-1)

    u = mda.Universe(str(tmp_path / "top.pdb"), str(tmp_path / "traj.dcd"))
    ref = mda.Universe(str(tmp_path / "top.pdb"), str(tmp_path / "traj.dcd"))
    molecules, anchored = _molecules(tmp_path / "top.pdb") if from_topology else (None, None)
    rmsd, rg, got = reference_observables(u, ref, rg_selection, molecules=molecules,
                                          anchored=anchored)
    # Frame 0 against itself, where the RMSD is 0: MDAnalysis can leave a
    # rounding residue (up to 1.2e-7 nm), and MDTraj's float32 superposition
    # the square root of a rounding error, up to about 2e-4 nm.
    assert rmsd[0] < 1e-5 and run_rmsd[0] < 5e-4
    assert np.abs(rmsd[1:] - run_rmsd[1:]).max() < 1e-5, (rmsd, run_rmsd)
    assert np.abs(rg - run_rg).max() < 1e-5, (rg, run_rg)
    # Without the topology's molecules a ligand bonded to the chain is in
    # the Rg selection apart from MDAnalysis's protein, and moved in no frame.
    assert got == (0 if moved is None and build is _covalent_ligand
                   and not from_topology else moved)
