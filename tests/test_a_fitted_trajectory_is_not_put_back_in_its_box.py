"""A trajectory fitted onto a reference before it is analysed.

The fit turns the atoms and not the box, and the loader brought molecules back
by the box as it stood: the chains of a peptide were torn apart, with no word.
"""

from __future__ import annotations

import numpy as np
import pytest

md = pytest.importorskip("mdtraj")

from fastmdxplora.analysis.loading import FITTED, TrajectoryLoadError, is_fitted, load_trajectory  # noqa: E402

SIDE, FRAMES = 4.0, 60


def _turn(rng, most):
    axis = rng.normal(size=3)
    axis /= np.linalg.norm(axis)
    angle = rng.uniform(0, most)
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + np.sin(angle) * k + (1 - np.cos(angle)) * k @ k


def _run(*, split=False, turns=0.5, moves=0.15, noise=0.02, chains=2):
    """Two chains side by side, tumbling and going about a box together, each
    atom moving a little. ``split`` writes the second in another copy of the
    box in half of the frames, as an engine does. Returns it and it whole."""
    rng = np.random.default_rng(3)
    top, at = md.Topology(), []
    for c in range(chains):
        chain, last = top.add_chain(), None
        for r in range(8):
            residue = top.add_residue("ALA", chain, resSeq=r + 1)
            for k, (name, element) in enumerate((("N", "nitrogen"), ("CA", "carbon"),
                                                 ("C", "carbon"), ("O", "oxygen"))):
                atom = top.add_atom(name, getattr(md.element, element), residue)
                about = 1.745 * r + 0.4 * k
                at.append([0.15 * r + 0.03 * k, 0.25 * np.cos(about) + 0.9 * c,
                           0.25 * np.sin(about)])
                if last is not None:
                    top.add_bond(last, atom)
                last = atom
    at = np.array(at) - np.mean(at, axis=0)
    way, place, frames = np.eye(3), np.full(3, SIDE / 2), []
    for _ in range(FRAMES):
        way, place = _turn(rng, turns) @ way, place + rng.normal(0, moves, 3)
        frames.append((at + rng.normal(0, noise, at.shape)) @ way.T + place)
    whole = np.array(frames, dtype=np.float32)
    xyz = whole.copy()
    if split:
        xyz[::2, top.n_atoms // chains:] += (SIDE, 0, 0)
    made = [md.Trajectory(x, top, time=np.arange(1, FRAMES + 1),
                          unitcell_lengths=np.full((FRAMES, 3), SIDE),
                          unitcell_angles=np.full((FRAMES, 3), 90.0)) for x in (xyz, whole)]
    return made


def _loaded(tmp_path, traj, kind="dcd"):
    getattr(traj, f"save_{kind}")(str(tmp_path / f"t.{kind}"))
    traj[0].save_pdb(str(tmp_path / "t.pdb"))
    return load_trajectory(tmp_path / f"t.{kind}", tmp_path / "t.pdb")


def _ca(traj, chain=None):
    return [a.index for a in traj.topology.atoms if a.name == "CA"
            and (chain is None or a.residue.chain.index == chain)]


@pytest.mark.parametrize("kind", ["dcd", "xtc"])
@pytest.mark.parametrize("by", ["alpha carbons", "one chain", "every atom", "a later frame"])
def test_it_is_seen_and_analysed_as_it_is(tmp_path, kind, by) -> None:
    _split, whole = _run()
    right = md.compute_rg(whole)
    fitted = whole[:]
    if by == "a later frame":
        fitted.superpose(whole, frame=31, atom_indices=_ca(whole))
    else:
        fitted.superpose(whole, atom_indices={
            "alpha carbons": _ca(whole), "one chain": _ca(whole, 1), "every atom": None}[by])
    # The fit leaves the box as it was.
    fitted.unitcell_vectors = whole.unitcell_vectors
    loaded = _loaded(tmp_path, fitted, kind)
    assert getattr(loaded, FITTED, False) and loaded.unitcell_vectors is None
    np.testing.assert_allclose(md.compute_rg(loaded), right, atol=2e-3)


def _fitted(traj, by, onto=None):
    box = traj.unitcell_vectors
    traj = traj[:]
    traj.superpose(onto if onto is not None else traj, atom_indices=by)
    traj.unitcell_vectors = box
    return traj


def _refused(tmp_path, traj, said):
    with pytest.raises(TrajectoryLoadError, match="as it was before the fit") as refused:
        _loaded(tmp_path, traj)
    assert refused.value.code == "analysis.trajectory.fitted_apart"
    assert said in str(refused.value)


@pytest.mark.parametrize("which", ["half of the frames", "every frame"])
def test_one_fitted_while_its_chains_lay_apart_is_refused(tmp_path, which) -> None:
    split, whole = _run(split=True)
    if which == "every frame":
        split.xyz[1::2, 32:] += (SIDE, 0, 0)
    # As it was, it is put together by its box.
    np.testing.assert_allclose(md.compute_rg(_loaded(tmp_path, split)), md.compute_rg(whole),
                               atol=1e-3)
    _refused(tmp_path, _fitted(split, _ca(split, 0)), "in another copy of the box")


def test_a_ligand_left_in_another_copy_is_looked_for(tmp_path) -> None:
    """The protein whole and fitted, and the ligand beside it said to have
    left its site."""
    _split, whole = _run()
    # The first chain, and one residue whose bonds no file gives.
    top = whole.topology.subset(range(32))
    ligand = top.add_residue("LIG", top.add_chain(), resSeq=1)
    for k in range(32):
        top.add_atom(f"C{k + 1}", md.element.carbon, ligand)
    ours = md.Trajectory(whole.xyz.copy(), top, time=whole.time,
                         unitcell_lengths=whole.unitcell_lengths,
                         unitcell_angles=whole.unitcell_angles)
    assert _loaded(tmp_path, _fitted(ours, _ca(ours, 0))).unitcell_vectors is None
    ours.xyz[20:26, 32:] += (0, SIDE, 0)
    _refused(tmp_path, _fitted(ours, _ca(ours, 0)), "LIG1")


def test_a_molecule_broken_before_the_fit_is_refused(tmp_path) -> None:
    _split, whole = _run()
    broken = whole[:]
    broken.xyz = broken.xyz % SIDE
    assert (np.abs(broken.xyz - whole.xyz) > 1).any()
    _refused(tmp_path, _fitted(broken, _ca(broken)), "broken across the box")


def test_two_far_from_each_other_in_the_same_copy_are_not_refused(tmp_path) -> None:
    """Whole, a third of the box apart, tumbling together: fitted onto one, the
    other swings about it by more than half the box."""
    _split, whole = _run(turns=2.5)
    whole.xyz[:, 32:] += 0.5 * (whole.xyz[:, 32:33] - whole.xyz[:, :1])
    fitted = _fitted(whole, _ca(whole, 0))
    assert _loaded(tmp_path, fitted).unitcell_vectors is None


@pytest.mark.parametrize("how", ["outside", "one before", "centred"])
@pytest.mark.parametrize("what", ["apart", "broken"])
def test_a_still_centre_is_warned_of_where_molecules_lie_apart(tmp_path, caplog, how, what) -> None:
    """Fitted onto an outside structure or each onto the one before, or only
    centred: which it was cannot be told, and it matters where the box is
    used to bring molecules together."""
    split, whole = _run(split=True, noise=0.15)
    if what == "broken":
        split = whole[:]
        split.xyz = split.xyz % SIDE

    def made(traj):
        traj = traj[:]
        by = _ca(traj)
        if how == "centred":
            traj.xyz = traj.xyz - traj.xyz[:, by].mean(axis=1, keepdims=True)
        elif how == "outside":
            outside = whole[7]
            outside.xyz = outside.xyz + np.random.default_rng(9).normal(0, 0.15, outside.xyz.shape)
            traj = _fitted(traj, by, outside)
        else:
            for f in range(1, traj.n_frames):
                traj.xyz[f] = traj[f].superpose(traj[f - 1], atom_indices=by).xyz[0]
        return traj

    assert is_fitted(made(split)) is None
    assert _loaded(tmp_path, made(split)).unitcell_vectors is not None
    assert "It cannot be told whether the frames" in caplog.text
    caplog.clear()
    # Whole and together, nothing is moved and nothing need be said.
    np.testing.assert_allclose(md.compute_rg(_loaded(tmp_path, made(whole))),
                               md.compute_rg(whole), atol=1e-3)
    assert "cannot be told" not in caplog.text


def test_a_loop_that_a_structure_lacks_is_not_a_break(tmp_path) -> None:
    """MDTraj bonds the residues on the two sides of it."""
    _split, whole = _run(chains=1)
    whole.xyz[:, 16:] += 2.2 * (whole.xyz[:, 16:17] - whole.xyz[:, :1])
    for residue in list(whole.topology.residues)[4:]:
        residue.resSeq += 20
    gap = np.linalg.norm(whole.xyz[:, 16] - whole.xyz[:, 15], axis=1)
    assert (gap > 0.5).all()
    assert _loaded(tmp_path, _fitted(whole, _ca(whole))).unitcell_vectors is None


def test_one_fitted_onto_a_part_is_warned_of_where_it_matters(tmp_path, caplog) -> None:
    part = [i for i in range(32) if i % 4 == 1][2:7]
    split, whole = _run(split=True)
    _loaded(tmp_path, _fitted(whole, part))
    assert "cannot be told" not in caplog.text
    _loaded(tmp_path, _fitted(split, part))
    assert "It cannot be told whether the frames" in caplog.text


def test_a_study_s_own_frames_are_not_asked(tmp_path) -> None:
    """Whatever its run held in place: they were not fitted by anyone."""
    _split, whole = _run()
    _loaded(tmp_path, _fitted(whole, _ca(whole)))
    own = load_trajectory(tmp_path / "t.dcd", tmp_path / "t.pdb", as_simulated=True)
    assert own.unitcell_vectors is not None


@pytest.mark.parametrize("what", ["free", "centred", "held", "frozen", "one frame"])
def test_a_run_s_own_frames_keep_their_box(tmp_path, what) -> None:
    """Free; centred, which turns nothing; held by restraints; frozen."""
    ask = {"held": {"turns": 0.0, "moves": 0.0, "noise": 0.02},
           "frozen": {"turns": 0.0, "moves": 0.0, "noise": 0.0}}.get(what, {})
    _split, run = _run(**ask)
    if what == "centred":
        run.xyz = run.xyz - run.xyz.mean(axis=1, keepdims=True)
    if what == "one frame":
        run = run[:1]
    assert not is_fitted(run)
    loaded = _loaded(tmp_path, run)
    assert loaded.unitcell_vectors is not None and not getattr(loaded, FITTED, False)


def test_the_report_says_that_the_box_was_not_used(tmp_path) -> None:
    import json

    from fastmdxplora.cli.main import main

    _split, whole = _run()
    whole.superpose(whole, atom_indices=_ca(whole))
    whole.save_dcd(str(tmp_path / "t.dcd"))
    whole[0].save_pdb(str(tmp_path / "t.pdb"))
    out = tmp_path / "o"
    assert main(["analyze", "--trajectory", str(tmp_path / "t.dcd"), "--topology",
                 str(tmp_path / "t.pdb"), "--saving-interval-ps", "10", "--analyses", "rg",
                 "--output", str(out)]) == 0
    assert json.loads((out / "analysis/analysis_manifest.json").read_text())["fitted_before"]
    assert main(["report", "--output", str(out)]) == 0
    assert "so the box was not used" in " ".join((out / "report/report.md").read_text().split())


def test_the_report_says_where_it_cannot_be_told(tmp_path) -> None:
    from fastmdxplora.cli.main import main

    part = [i for i in range(32) if i % 4 == 1][2:7]
    split, _whole = _run(split=True)
    fitted = _fitted(split, part)
    fitted.save_dcd(str(tmp_path / "t.dcd"))
    fitted[0].save_pdb(str(tmp_path / "t.pdb"))
    out = tmp_path / "o"
    assert main(["analyze", "--trajectory", str(tmp_path / "t.dcd"), "--topology",
                 str(tmp_path / "t.pdb"), "--saving-interval-ps", "10", "--analyses", "rg",
                 "--output", str(out)]) == 0
    assert main(["report", "--output", str(out)]) == 0
    said = " ".join((out / "report/report.md").read_text().split())
    assert "**It cannot be told whether the frames" in said and "If these were fitted" in said
