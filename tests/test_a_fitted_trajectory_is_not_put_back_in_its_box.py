"""A trajectory fitted onto a reference before it is analysed.

The fit turns the atoms and not the box, and the loader brought molecules back
by the box as it stood: the chains of a peptide were torn apart, with no word.
"""

from __future__ import annotations

import json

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
    _refused(tmp_path, _fitted(split, _ca(split, 0)), "ALA1 (chain 2) and the rest")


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
    # Whole and together, nothing is moved; what needs the box is still wrong.
    np.testing.assert_allclose(md.compute_rg(_loaded(tmp_path, made(whole))),
                               md.compute_rg(whole), atol=1e-3)
    assert "cannot be told" not in caplog.text
    # Said where an analysis that needs the box runs, by its name.
    from fastmdxplora.analysis.orchestrator import AnalysisOrchestrator

    ao = AnalysisOrchestrator(str(tmp_path / "t.dcd"), str(tmp_path / "t.pdb"),
                              saving_interval_ps=10, output_dir=str(tmp_path / "o"))
    ao._say_what_a_fit_would_spoil(["rg", "rmsd"])
    assert "cannot be told" not in caplog.text
    ao.run(include=["image_check"])
    assert "what needs it is wrong (image_check)" in " ".join(caplog.text.split())
    assert "may_be_fitted" in json.loads((tmp_path / "o/analysis_manifest.json").read_text())


def test_a_run_never_wrapped_keeps_its_box(tmp_path) -> None:
    """An engine takes out the drift of the whole system: the centre of every
    atom is still in a sound run, and a box of water does not turn."""
    _split, run = _run()
    top, rng = run.topology.copy(), np.random.default_rng(4)
    waters = top.add_chain()
    for i in range(1500):
        top.add_atom("O", md.element.oxygen, top.add_residue("HOH", waters, resSeq=i + 1))
    walks = rng.uniform(0, SIDE, (1500, 3)) + np.cumsum(rng.normal(0, 0.01, (FRAMES, 1500, 3)), 0)
    xyz = np.concatenate([run.xyz, walks], axis=1)
    masses = np.array([a.element.mass for a in top.atoms])
    xyz = xyz - np.einsum("fai,a->fi", xyz, masses / masses.sum())[:, None]
    loaded = _loaded(tmp_path, md.Trajectory(
        xyz, top, time=run.time, unitcell_lengths=run.unitcell_lengths,
        unitcell_angles=run.unitcell_angles))
    assert loaded.unitcell_vectors is not None and not getattr(loaded, FITTED, False)


def test_a_box_put_aside_is_not_said_to_be_missing(tmp_path) -> None:
    from fastmdxplora.analysis.rdf import RadialDistribution
    from fastmdxplora.refusals import StudyError

    _split, whole = _run()
    with pytest.raises(StudyError, match="was put aside, as its frames look fitted"):
        RadialDistribution(output_dir=str(tmp_path)).compute(_loaded(tmp_path, _fitted(whole, _ca(whole))))


def test_a_loop_that_a_structure_lacks_is_not_a_break(tmp_path) -> None:
    """MDTraj bonds the residues on the two sides of it."""
    _split, whole = _run(chains=1)
    whole.xyz[:, 16:] += 2.2 * (whole.xyz[:, 16:17] - whole.xyz[:, :1])
    for residue in list(whole.topology.residues)[4:]:
        residue.resSeq += 20
    gap = np.linalg.norm(whole.xyz[:, 16] - whole.xyz[:, 15], axis=1)
    assert (gap > 0.5).all()
    assert _loaded(tmp_path, _fitted(whole, _ca(whole))).unitcell_vectors is None


@pytest.mark.parametrize("what", ["a loop missing in each", "a disulfide between them"])
def test_one_fitted_on_a_chain_that_its_bonds_do_not_give_is_seen(tmp_path, what) -> None:
    split, whole = _run(split=True)
    made = []
    for traj in (split, whole):
        if what.startswith("a loop"):
            traj = traj.atom_slice([a.index for a in traj.topology.atoms
                                    if a.residue.resSeq not in (4, 5)])
            ends = [(r.atom("C"), n.atom("N")) for c in traj.topology.chains
                    for r, n in zip(list(c.residues), list(c.residues)[1:])
                    if n.resSeq - r.resSeq > 1]
            assert len(ends) == 2
            for one, other in ends:
                traj.topology.add_bond(one, other)
        else:
            one, other = (list(c.residues)[3].atom("O") for c in traj.topology.chains)
            xyz = traj.xyz.copy()
            xyz[:, other.index] = whole.xyz[:, one.index] + 0.1
            traj = md.Trajectory(xyz, traj.topology, traj.time, traj.unitcell_lengths,
                                 traj.unitcell_angles)
            traj.topology.add_bond(one, other)
        made.append(traj)
    split, whole = made
    assert is_fitted(_fitted(whole, _ca(whole, 0)))
    assert is_fitted(_fitted(split, _ca(split, 0)))
    assert not is_fitted(whole)
    _refused(tmp_path, _fitted(split, _ca(split, 0)), "in frame")


def test_two_chains_that_a_file_gives_as_one_are_looked_for_apart(tmp_path) -> None:
    """A GRO has no mark between two chains: they are read as one, bonded at the seam."""
    split, whole = _run(split=True)

    def as_one(traj):
        top, atoms = md.Topology(), []
        chain = top.add_chain()
        for residue in traj.topology.residues:
            # The second numbered as another part of the same protein would be.
            made = top.add_residue("ALA", chain, resSeq=residue.resSeq + 185 * residue.chain.index)
            for atom in residue.atoms:
                atoms.append(top.add_atom(atom.name, atom.element, made))
                if len(atoms) > 1:
                    top.add_bond(atoms[-2], atoms[-1])
        return md.Trajectory(traj.xyz, top, traj.time, traj.unitcell_lengths, traj.unitcell_angles)

    _refused(tmp_path, _fitted(as_one(split), _ca(whole, 0)), "in another copy of the box than")
    loaded = _loaded(tmp_path, _fitted(as_one(whole), _ca(whole, 0)))
    np.testing.assert_allclose(md.compute_rg(loaded), md.compute_rg(whole), atol=2e-3)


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
    # Known by its place in the study too, from Python.
    (tmp_path / "study" / "simulation").mkdir(parents=True)
    its = tmp_path / "study" / "simulation" / "production.dcd"
    (tmp_path / "t.dcd").rename(its)
    assert load_trajectory(its, tmp_path / "t.pdb").unitcell_vectors is None  # no study's
    (its.parent / "simulation_parameters.json").write_text("{}")
    assert load_trajectory(its, tmp_path / "t.pdb").unitcell_vectors is not None


def test_a_path_like_a_study_s_is_no_study_on_the_command_line(tmp_path) -> None:
    from fastmdxplora.cli.main import main

    _split, whole = _run()
    its = tmp_path / "mine" / "simulation" / "production.dcd"
    its.parent.mkdir(parents=True)
    _fitted(whole, _ca(whole)).save_dcd(str(its))
    whole[0].save_pdb(str(tmp_path / "t.pdb"))
    assert main(["analyze", "--trajectory", str(its), "--topology", str(tmp_path / "t.pdb"),
                 "--saving-interval-ps", "10", "--analyses", "rg", "--output",
                 str(tmp_path / "o")]) == 0
    assert json.loads((tmp_path / "o/analysis/analysis_manifest.json").read_text())["fitted_before"]


def test_a_chain_cut_out_of_a_fitted_one_knows_it(tmp_path) -> None:
    from fastmdxplora.analysis.end_to_end import EndToEndDistance

    _split, whole = _run()
    ends = EndToEndDistance(output_dir=str(tmp_path / "e"), selection="chainid 0")
    ends.compute(_loaded(tmp_path, _fitted(whole, _ca(whole))))
    assert "was put aside" in ends.findings["periodic"]


def test_one_with_its_ligand_and_no_water_fitted_by_every_atom_is_seen(tmp_path) -> None:
    """MDTraj's plain `superpose()`: neither the protein nor its ligand is
    still by itself."""
    _split, run = _run(noise=0.06, chains=1)
    top, rng = run.topology.copy(), np.random.default_rng(8)
    ligand = top.add_residue("LIG", top.add_chain(), resSeq=1)
    for k in range(12):
        top.add_atom(f"C{k + 1}", md.element.carbon, ligand)
    beside = run.xyz[:, :12] + rng.normal(0, 0.15, (FRAMES, 1, 3)) + [0, 0, 0.6]
    ours = md.Trajectory(np.concatenate([run.xyz, beside], axis=1), top, time=run.time,
                         unitcell_lengths=run.unitcell_lengths,
                         unitcell_angles=run.unitcell_angles)
    assert _loaded(tmp_path, ours).unitcell_vectors is not None
    assert _loaded(tmp_path, _fitted(ours, None)).unitcell_vectors is None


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


@pytest.mark.parametrize("fitted, left_out", [(True, {"rdf", "water_sites"}), (False, set())])
def test_what_a_fit_leaves_out_of_the_default_plan_is_recorded(fitted, left_out) -> None:
    """2.6.2 planned them by itself: analyzed again, its study of a fitted
    trajectory exited 1 for analyses nobody had asked for."""
    from fastmdxplora.analysis.orchestrator import AnalysisOrchestrator

    planner = AnalysisOrchestrator.__new__(AnalysisOrchestrator)
    planner.traj, planner.output_dir, planner.ligand_resname = _water_box(), ".", None
    if fitted:
        planner.traj.unitcell_vectors = None
        setattr(planner.traj, FITTED, True)
    planner._build_plan(None, None, said=False)
    assert left_out <= set(planner.default_left_out) and (fitted or not planner.default_left_out)


def _water_box():
    import mdtraj as md
    import numpy as np

    top = md.Topology()
    chain = top.add_chain()
    for _ in range(4):
        water = top.add_residue("HOH", chain)
        for name, element in (("O", "O"), ("H1", "H"), ("H2", "H")):
            top.add_atom(name, md.element.get_by_symbol(element), water)
    return md.Trajectory(np.random.default_rng(0).random((2, top.n_atoms, 3)), top,
                         unitcell_lengths=np.full((2, 3), 3.0),
                         unitcell_angles=np.full((2, 3), 90.0))
