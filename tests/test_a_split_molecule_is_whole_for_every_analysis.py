"""Clustering and the projections read a molecule whole, as RMSD does.

Both replace the base class's `run`, and left out the step that makes whole
a molecule given split across the periodic boundary. On the Python route
(`Cluster().run(md.load(...))`) one rigid state wrapped atom by atom read as
several clusters and its principal components as nanometres of motion, beside
an RMSD on the same object that was right.
"""

from __future__ import annotations

import numpy as np
import pytest

md = pytest.importorskip("mdtraj")
pytest.importorskip("sklearn")

BOX = 5.0


def _chain(frames: int = 120, atoms: int = 20) -> "md.Trajectory":
    """A bonded chain with a little noise, diffusing in a cube."""
    rng = np.random.default_rng(0)
    top = md.Topology()
    chain = top.add_chain()
    previous = None
    for i in range(atoms):
        atom = top.add_atom("CA", md.element.carbon,
                            top.add_residue("ALA", chain, resSeq=i + 1))
        if previous is not None:
            top.add_bond(previous, atom)
        previous = atom
    turn = np.arange(atoms) * 0.6
    shape = np.c_[0.3 * np.cos(turn), 0.3 * np.sin(turn), 0.12 * np.arange(atoms)]
    drift = np.cumsum(rng.normal(0, 0.15, (frames, 1, 3)), axis=0) + BOX / 2
    xyz = shape + drift + rng.normal(0, 0.01, (frames, atoms, 3))
    traj = md.Trajectory(xyz.astype(np.float32), top)
    traj.unitcell_lengths = np.full((frames, 3), BOX, np.float32)
    traj.unitcell_angles = np.full((frames, 3), 90.0, np.float32)
    return traj


def _wrapped(traj):
    out = traj[:]
    out.xyz = out.xyz % BOX
    return out


def test_one_state_is_one_cluster_however_it_was_wrapped(tmp_path):
    from fastmdxplora.analysis.cluster import Cluster

    given = _wrapped(_chain())
    before = given.xyz.copy()
    analysis = Cluster(methods=["dbscan"], eps=0.1, output_dir=tmp_path)
    result = analysis.run(given)
    assert result.status == "ok", result
    assert set(np.asarray(analysis.result["dbscan"])) == {0}
    assert "made whole before this analysis" in analysis.findings["made_whole"]
    assert np.array_equal(given.xyz, before), "the caller's trajectory was changed"
    # Run again on a whole one, it does not carry the note.
    analysis.run(_chain())
    assert "made_whole" not in analysis.findings


def test_the_motions_are_the_molecule_s(tmp_path):
    from fastmdxplora.analysis.dimred import DimRed

    def spread(traj, where):
        analysis = DimRed(methods=["pca"], output_dir=tmp_path / where)
        assert analysis.run(traj).status == "ok"
        return np.asarray(analysis.result["pca"]).std(axis=0), analysis.findings

    whole, said_whole = spread(_chain(), "whole")
    wrapped, said_wrapped = spread(_wrapped(_chain()), "wrapped")
    assert whole.max() < 0.03
    assert np.allclose(wrapped, whole, rtol=0.01)
    assert "made_whole" in said_wrapped and "made_whole" not in said_whole


def test_a_failed_projection_still_says_what_it_was_given(tmp_path, monkeypatch):
    import json

    from fastmdxplora.analysis.dimred import DimRed

    analysis = DimRed(methods=["pca"], output_dir=tmp_path)

    def fails(traj):
        raise ValueError("no")

    monkeypatch.setattr(analysis, "compute", fails)
    assert analysis.run(_wrapped(_chain())).status == "error"
    said = json.loads((analysis.output_dir / "options.json").read_text(encoding="utf-8"))
    assert "made_whole" in said["findings"]


def test_a_projection_begun_later_plots_the_frames_its_file_names(tmp_path, monkeypatch):
    from fastmdxplora.analysis import dimred

    coloured = []
    plotted = dimred._plot_dimred_scatter

    def spy(ax, *args, **kwargs):
        plotted(ax, *args, **kwargs)
        coloured.append(np.asarray(ax.collections[0].get_array()))

    monkeypatch.setattr(dimred, "_plot_dimred_scatter", spy)
    traj = _chain()
    traj.time = np.arange(traj.n_frames) * 1000.0
    analysis = dimred.DimRed(methods=["pca"], start=20.0, output_dir=tmp_path)
    assert analysis.run(traj).status == "ok"
    frames = np.genfromtxt(analysis.output_dir / "dimred_pca.dat", delimiter=",", skip_header=1)[:, 0]
    assert frames[0] == 20 and np.array_equal(coloured[0], frames)


def test_the_projection_s_figure_numbers_the_frames_as_its_file_does():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from fastmdxplora.analysis.dimred import _plot_dimred_scatter

    fig, ax = plt.subplots()
    _plot_dimred_scatter(ax, np.random.default_rng(0).random((100, 2)), "pca", None,
                         first_frame=200)
    coloured = ax.collections[0].get_array()
    assert (coloured.min(), coloured.max()) == (200, 299)
    fig, ax = plt.subplots()
    _plot_dimred_scatter(ax, np.random.default_rng(0).random((100, 1)), "pca", None,
                         first_frame=200)
    assert list(ax.lines[0].get_xdata()[[0, -1]]) == [200, 299]
    plt.close("all")


def test_the_mean_structure_is_summed_in_double_precision(tmp_path):
    """Far from the origin over many frames a single-precision sum drifts,
    most where the atoms hardly move."""
    from fastmdxplora.analysis.dimred import DimRed

    frames, atoms = 100_000, 4
    rng = np.random.default_rng(0)
    top = md.Topology()
    chain = top.add_chain()
    for i in range(atoms):
        top.add_atom("CA", md.element.carbon, top.add_residue("ALA", chain, resSeq=i + 1))
    shape = np.array([[7.0, 7.0, 7.0], [7.4, 7.0, 7.0], [7.0, 7.5, 7.0], [7.0, 7.0, 7.6]])
    traj = md.Trajectory((shape + rng.normal(0, 0.01, (frames, atoms, 3)))
                         .astype(np.float32), top)
    analysis = DimRed(methods=["pca"], output_dir=tmp_path)
    analysis.compute(traj)
    mean = analysis._modes["mean"]
    # The mean is of frames fitted to the first, so its shape is compared.
    def sides(x):
        return np.linalg.norm(x[:, None] - x[None], axis=2)
    assert np.abs(sides(mean) - sides(shape)).max() < 1e-3
