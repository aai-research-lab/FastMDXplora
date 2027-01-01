"""A frame's weight is taken at the coordinate it holds.

PLUMED writes the biased variable every so many steps, and a frame saved
between two of its rows was placed on the straight line between them: on a
torsion of a real run up to 0.6 rad from where it was, with weights up to 4
off where they average 1, and through zero where it crossed ±pi.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

md = pytest.importorskip("mdtraj")

from fastmdxplora.analysis.frame_coordinate import (  # noqa: E402
    between_rows,
    coordinate_of_frames,
    rows_of_frames,
)
from fastmdxplora.analysis.reweighted_averages import weights_for_run  # noqa: E402

FRAMES = 60


def _study(root: Path, *, every: int = 2, wrong: float = 0.0, water: bool = True):
    """A run on a torsion, a frame each ps and a row of COLVAR each ``every``;
    the trajectory without the water that comes first in the system. Returns
    it and the torsion in each frame."""
    rng = np.random.default_rng(4)
    angle = np.pi - 0.4 + np.cumsum(rng.normal(0, 0.5, FRAMES))
    xyz = np.zeros((FRAMES, 4, 3))
    xyz[:, 0], xyz[:, 1], xyz[:, 2] = (0.1, 0.1, 0), (0, 0, 0), (0, 0, 0.15)
    xyz[:, 3] = np.stack([0.1 * np.cos(np.pi / 4 + angle), 0.1 * np.sin(np.pi / 4 + angle),
                          np.full(FRAMES, 0.15)], axis=1)
    top = md.Topology()
    residue = top.add_residue("ALA", top.add_chain(), resSeq=1)
    for name in "NABC":
        top.add_atom(name, md.element.carbon, residue)
    traj = md.Trajectory(xyz, top, time=np.arange(1, FRAMES + 1))
    torsion = md.compute_dihedrals(traj, [[0, 1, 2, 3]])[:, 0].astype(float)

    simulation = root / "simulation"
    simulation.mkdir(parents=True)
    solute = [f"ATOM  {i + 1:5d}  {n:<3s} ALA A   1      0.000   0.000   0.000  1.00  0.00\n"
              for i, n in enumerate("NABC")]
    before = [f"HETATM{i:5d}  O   HOH B{i:4d}      0.000   0.000   0.000  1.00  0.00\n"
              for i in range(1, 4)] if water else []
    (simulation / "topology.pdb").write_text("".join(before + solute))
    (simulation / "trajectory_topology.pdb").write_text("".join(solute))
    first = len(before) + 1
    (simulation / "plumed.dat").write_text(
        f"cv: TORSION ATOMS={first},{first + 1},{first + 2},{first + 3}\n"
        "metad: METAD ARG=cv SIGMA=0.35 HEIGHT=1.2 PACE=1000 BIASFACTOR=10 TEMP=300\n")
    rows = range(every - 1, FRAMES, every)
    (simulation / "COLVAR").write_text("#! FIELDS time cv metad.bias\n" + "".join(
        f"{i + 1} {torsion[i] + wrong:.6f} 0.0\n" for i in rows))
    (simulation / "HILLS").write_text(
        "#! FIELDS time cv sigma_cv height biasf\n#! SET multivariate false\n"
        "#! SET kerneltype gaussian\n#! SET min_cv -pi\n#! SET max_cv pi\n"
        + "".join(f"{i + 1} {torsion[i]:.6f} 0.35 1.333 10\n" for i in rows))
    (simulation / "simulation_parameters.json").write_text(json.dumps({
        "parameters": {"temperature_K": 300.0, "timestep_fs": 2.0,
                       "trajectory_interval_steps": 500,
                       "metadynamics": {"collective_variable": "torsion"}}}))
    traj.save_dcd(str(simulation / "production.dcd"))
    (root / "analysis").mkdir()
    return traj, torsion


def _apart(a, b):
    return np.abs((a - b + np.pi) % (2 * np.pi) - np.pi)


def test_frames_between_rows_are_weighted_as_if_every_one_had_a_row(tmp_path):
    traj, _torsion = _study(tmp_path / "every", every=1)
    _study(tmp_path / "second", every=2)
    # The same hills in both: those of the second.
    (tmp_path / "every" / "simulation" / "HILLS").write_text(
        (tmp_path / "second" / "simulation" / "HILLS").read_text())
    full, whole = weights_for_run(tmp_path / "every" / "analysis", traj.time, traj)
    own, said = weights_for_run(tmp_path / "second" / "analysis", traj.time, traj)
    line, guessed = weights_for_run(tmp_path / "second" / "analysis", traj.time)
    assert np.allclose(own.values, full.values, atol=1e-3)
    assert np.abs(line.values - full.values).max() > 0.05
    assert whole["frame_coordinate"]["frames_between_rows"] == 0
    assert said["frame_coordinate"] == {
        "source": "computed from the frame, where PLUMED wrote no row at it",
        "frames_between_rows": FRAMES // 2, "frames": FRAMES, "interpolated": False}
    assert guessed["frame_coordinate"]["interpolated"] is True


def test_the_atoms_are_found_in_a_trajectory_saved_without_the_water(tmp_path):
    for water in (True, False):
        root = tmp_path / str(water)
        traj, torsion = _study(root, water=water)
        times = np.arange(2, FRAMES + 1, 2)
        own, why = coordinate_of_frames(
            traj, root / "simulation", ["cv"], torsion[1::2, None], times,
            rows_of_frames(traj.time, times), np.array([0.35]), (True,))
        assert why == "" and _apart(own[:, 0], torsion[::2]).max() < 1e-5


@pytest.mark.parametrize("stride", [2, 5, 10])
def test_a_stride_that_passes_over_every_row_is_computed_all_the_same(tmp_path, stride):
    """A row at every tenth frame: the 10th, 20th and so on. Every second
    frame from the first meets none of them, and the check has to be made on
    the run's own frames."""
    traj, torsion = _study(tmp_path, every=10)
    few = traj[::stride]
    _weights, said = weights_for_run(tmp_path / "analysis", few.time, few)
    assert said["frame_coordinate"]["frames_between_rows"] == few.n_frames
    assert said["frame_coordinate"]["interpolated"] is False
    (tmp_path / "simulation" / "production.dcd").unlink()
    _weights, said = weights_for_run(tmp_path / "analysis", few.time, few)
    assert said["frame_coordinate"]["interpolated"] is True


def test_a_trajectory_of_another_s_is_not_checked_by_the_run_s_frames(tmp_path):
    """With no frame on a row, the run's own frames say nothing of it."""
    traj, _torsion = _study(tmp_path, every=10)
    few = traj[::2]
    # As many atoms, two of them the other way round, and named so.
    other = md.Topology()
    residue = other.add_residue("ALA", other.add_chain(), resSeq=1)
    for name in "ANBC":
        other.add_atom(name, md.element.carbon, residue)
    swapped = md.Trajectory(few.xyz[:, [1, 0, 2, 3]], other, time=few.time)
    _weights, said = weights_for_run(tmp_path / "analysis", few.time, swapped)
    assert "atoms are not those" in said["frame_coordinate"]["why"]
    # The same names, at other places; and the run's, at other times.
    moved = md.Trajectory(few.xyz[::-1].copy(), few.topology, time=few.time)
    _weights, said = weights_for_run(tmp_path / "analysis", moved.time, moved)
    assert "not the run's own" in said["frame_coordinate"]["why"]
    late = md.Trajectory(few.xyz, few.topology, time=few.time + 0.25)
    _weights, said = weights_for_run(tmp_path / "analysis", late.time, late)
    assert "not the run's own" in said["frame_coordinate"]["why"]
    (tmp_path / "simulation" / "production.dcd").write_bytes(b"")
    _weights, said = weights_for_run(tmp_path / "analysis", few.time, few)
    assert "could not be read" in said["frame_coordinate"]["why"]


def test_the_masses_are_the_system_s(tmp_path):
    """Repartitioned hydrogens move a centre of mass by thousandths of a nm."""
    from fastmdxplora.analysis.frame_coordinate import _Frames, _masses_of
    from fastmdxplora.report.biasing import bias_of

    top = md.Topology()
    residue = top.add_residue("ALA", top.add_chain())
    for name, element in (("C", "carbon"), ("H", "hydrogen"), ("X", "carbon")):
        top.add_atom(name, getattr(md.element, element), residue)
    traj = md.Trajectory([[[0, 0, 0], [0.1, 0, 0], [1, 0, 0]]], top)
    simulation = tmp_path / "simulation"
    simulation.mkdir()
    (simulation / "plumed.dat").write_text("a: COM ATOMS=1,2\ncv: DISTANCE ATOMS=a,3\n")
    (tmp_path / "setup").mkdir()
    (tmp_path / "setup" / "setup_parameters.json").write_text("{}")
    (tmp_path / "setup" / "system.xml").write_text(
        '<Particle mass="8.0"/>\n<Particle mass="4.0"/>\n<Particle mass="12.0"/>\n')
    masses = _masses_of(simulation)
    assert masses == {1: 8.0, 2: 4.0, 3: 12.0}
    at, bias = {1: 0, 2: 1, 3: 2}, bias_of(simulation)
    assert _Frames(traj, at, bias, masses).value("cv")[0] == pytest.approx(1 - 0.4 / 12)
    assert _Frames(traj, at, bias).value("cv")[0] == pytest.approx(1 - 0.1008 / 13.019, abs=1e-4)


def test_any_input_that_cannot_be_read_costs_the_refinement_alone(tmp_path):
    traj, _torsion = _study(tmp_path)
    script = tmp_path / "simulation" / "plumed.dat"
    whole = script.read_text()
    for cv, why in (("cv: COORDINATION GROUPA=4,5 GROUPB=6,7 R_0=0.3 NN=6 MM=12", "agree"),
                    ("cv: COORDINATION GROUPA=no GROUPB=6,7 R_0=0.3 NN=6 MM=12", "definition"),
                    ("no: GROUP ATOMS=\ncv: GYRATION ATOMS=no", "definition"),
                    ("cv: TORSION ATOMS=4,5,6,99", "does not hold every atom")):
        script.write_text(cv + "\n" + whole.split("\n", 1)[1])
        weights, said = weights_for_run(tmp_path / "analysis", traj.time, traj)
        assert weights is not None and why in said["frame_coordinate"]["why"], cv


def test_too_much_work_is_left_to_the_line(tmp_path, monkeypatch):
    from fastmdxplora.analysis import frame_coordinate

    traj, _torsion = _study(tmp_path)
    script = tmp_path / "simulation" / "plumed.dat"
    script.write_text("cv: GYRATION ATOMS=4,5,6,7\n" + script.read_text().split("\n", 1)[1])
    monkeypatch.setattr(frame_coordinate, "MOST_WORK", 10)
    _weights, said = weights_for_run(tmp_path / "analysis", traj.time, traj)
    assert "too long" in said["frame_coordinate"]["why"]


def test_a_long_trajectory_is_taken_in_blocks(tmp_path, monkeypatch):
    from fastmdxplora.analysis import frame_coordinate

    traj, _torsion = _study(tmp_path)
    whole, _said = weights_for_run(tmp_path / "analysis", traj.time, traj)
    monkeypatch.setattr(frame_coordinate, "FRAMES_AT_A_TIME", 7)
    blocks, said = weights_for_run(tmp_path / "analysis", traj.time, traj)
    assert np.array_equal(whole.values, blocks.values)
    assert said["frame_coordinate"]["interpolated"] is False


def test_the_chain_tells_two_alike_apart(tmp_path):
    from fastmdxplora.analysis.frame_coordinate import _serials_in

    rows = [f"ATOM  {i:5d}  C   ALA {chain}   1      0.000   0.000   0.000  1.00  0.00\n"
            for i, chain in enumerate("AB", start=1)]
    (tmp_path / "topology.pdb").write_text("".join(rows))
    (tmp_path / "trajectory_topology.pdb").write_text(rows[1])
    top = md.Topology()
    top.add_atom("C", md.element.carbon, top.add_residue("ALA", top.add_chain(), resSeq=1))
    assert _serials_in(md.Trajectory(np.zeros((1, 1, 3)), top), tmp_path) == {2: 0}


def test_a_value_that_disagrees_with_plumed_is_not_used(tmp_path):
    traj, _torsion = _study(tmp_path, wrong=0.1)
    _weights, said = weights_for_run(tmp_path / "analysis", traj.time, traj)
    assert said["frame_coordinate"]["interpolated"] is True


def test_where_it_cannot_be_computed_the_averages_say_so(tmp_path):
    from types import SimpleNamespace

    from fastmdxplora.analysis.reweighted_averages import reweight_results

    traj, _torsion = _study(tmp_path)
    script = tmp_path / "simulation" / "plumed.dat"
    script.write_text(script.read_text().replace("cv: TORSION", "cv: ALPHABETA"))
    results = {"rmsd": SimpleNamespace(status="ok", data=np.linspace(0, 1, FRAMES), options={},
                                       findings={}, output_dir=None)}
    from fastmdxplora.analysis.orchestrator import _REGISTRY

    record = reweight_results(results, _REGISTRY, n_frames=FRAMES, frame_times_ps=traj.time,
                              output_dir=tmp_path / "analysis", trajectory=traj)
    assert any("at 30 of the 60 frames" in said and "straight line" in said
               and "multiples of `pace_steps`" in said
               for said in record["warnings"])


def test_between_rows_a_circle_is_crossed_the_short_way():
    rows, values = np.array([0.0, 2.0]), np.array([3.0, -3.0])
    assert abs(abs(between_rows(np.array([1.0]), rows, values, True)[0]) - np.pi) < 1e-9
    assert between_rows(np.array([1.0]), rows, values, False)[0] == 0


def test_a_frame_s_row_is_found_by_a_clock_in_single_precision():
    rows = np.arange(1, 200_001) * 0.5                       # 100 ns, each 0.5 ps
    frames = (np.arange(1, 1001) * 100.0 + 0.0).astype(np.float32)
    found = rows_of_frames(frames, rows)
    assert np.array_equal(rows[found], np.arange(1, 1001) * 100.0)
    assert np.all(rows_of_frames(frames + 0.25, rows) == -1)
    assert list(rows_of_frames(np.array([1.0]), np.array([]))) == [-1]


# ---- on PLUMED itself, where it is installed ------------------------------


@pytest.mark.parametrize("name, spec", [
    ("distance", {"selection_a": "resid 0 to 2", "selection_b": "resid 9 to 12"}),
    ("ligand_distance", {"site_selection": "resid 4 to 6"}),
    ("ligand_rmsd", {}),
    ("torsion", {"selection": "index 1 6 11 16"}),
    ("angle", {"selection": "index 1 30 55"}),
    ("radius_of_gyration", {"selection": "protein"}),
    ("coordination", {"selection_a": "resname LIG", "selection_b": "protein"}),
    ("membrane_depth", {"selection": "resname LIG", "bilayer_selection": "resid 0 to 9"}),
    ("q", {"selection": "protein"}),
])
def test_each_named_variable_is_plumed_s_own(tmp_path, name, spec):
    openmm = pytest.importorskip("openmm")
    plumed = pytest.importorskip("openmmplumed")
    app = pytest.importorskip("openmm.app")
    from fastmdxplora.analysis.frame_coordinate import _Frames
    from fastmdxplora.report.biasing import bias_of
    from fastmdxplora.simulation.metadynamics import cv_lines, plan_from_config, references_for

    rng, box = np.random.default_rng(1), 4.0
    top, element = app.Topology(), app.Element.getBySymbol
    chain = top.addChain()
    for _ in range(14):
        residue = top.addResidue("ALA", chain)
        for atom, symbol in (("N", "N"), ("CA", "C"), ("C", "C"), ("O", "O"), ("CB", "C")):
            top.addAtom(atom, element(symbol), residue)
    ligand = top.addResidue("LIG", top.addChain())
    for i, symbol in enumerate("CONCCO"):
        top.addAtom(f"{symbol}{i}", element(symbol), ligand)
    steps = rng.normal(size=(70, 3))
    walk = np.cumsum(0.15 * steps / np.linalg.norm(steps, axis=1)[:, None], axis=0) + 2
    start = np.vstack([walk, walk[35] + [0.4, 0.1, 0] + 0.1 * rng.normal(size=(6, 3))])
    structure = tmp_path / "topology.pdb"
    with structure.open("w") as out:
        app.PDBFile.writeFile(top, start * 10, out)
    simulation = tmp_path / "simulation"
    simulation.mkdir()
    plan = plan_from_config({"collective_variable": name, "sigma": 0.05, "unbounded": True,
                             **spec}, top)
    lines = cv_lines(plan, references_for([plan], structure, simulation))
    (simulation / "plumed.dat").write_text("\n".join(lines))

    frames = np.stack([start + 0.02 * rng.normal(size=start.shape) for _ in range(3)])
    frames[1, 70:] += [box, 0, -box]                         # the ligand in another copy
    traj = md.Trajectory(frames, md.Topology.from_openmm(top))
    traj.unitcell_vectors = np.repeat(np.eye(3)[None] * box, 3, axis=0)

    system = openmm.System()
    system.setDefaultPeriodicBoxVectors([box, 0, 0], [0, box, 0], [0, 0, box])
    cell = openmm.NonbondedForce()
    cell.setNonbondedMethod(cell.CutoffPeriodic)
    for atom in top.atoms():
        system.addParticle(atom.element.mass)
        cell.addParticle(0, 1, 0)
    system.addForce(cell)
    system.addForce(plumed.PlumedForce("\n".join([*lines, "BIASVALUE ARG=cv"]) + "\n"))
    context = openmm.Context(system, openmm.VerletIntegrator(0.001),
                             openmm.Platform.getPlatformByName("Reference"))
    expected = []
    for xyz in traj.xyz.astype(float):
        context.setPositions(xyz)
        expected.append(context.getState(getEnergy=True).getPotentialEnergy()._value)
    at = {i + 1: i for i in range(traj.n_atoms)}
    assert _Frames(traj, at, bias_of(simulation)).value("cv") == pytest.approx(
        expected, abs=1e-6)


def test_the_shortest_copy_is_found_as_the_whole_search_finds_it():
    from fastmdxplora.analysis.frame_coordinate import _Frames
    from fastmdxplora.simulation.seeding import shortest_vector

    rng, frames = np.random.default_rng(2), 400
    top = md.Topology()
    top.add_atom("C", md.element.carbon, top.add_residue("ALA", top.add_chain()))
    traj = md.Trajectory(np.zeros((frames, 1, 3)), top)
    # A rhombic dodecahedron, and a cell more skewed than any setup makes.
    for cell in ([[4, 0, 0], [0, 4, 0], [2, 2, 2.83]], [[3, 0, 0], [1.5, 2.7, 0], [1.5, 1.35, 0.9]]):
        traj.unitcell_vectors = np.repeat(np.array(cell, dtype=float)[None], frames, axis=0)
        held = _Frames(traj, {1: 0}, None)
        delta = rng.uniform(-6, 6, (frames, 3))
        length = np.linalg.norm(shortest_vector(delta, traj.unitcell_vectors), axis=-1)
        assert np.linalg.norm(held.shortest(delta), axis=-1) == pytest.approx(length, abs=1e-6)
        near = 0.9 * float(held.half.min())
        some = np.linalg.norm(held.shortest(delta, within=near), axis=-1)
        assert np.array_equal(some < near, length < near) and (length < near).any()
        assert some[length < near] == pytest.approx(length[length < near], abs=1e-6)


@pytest.mark.parametrize("every", [1, 2, 10])
def test_a_part_of_a_run_is_not_weighted_with_another_part_s_hills(tmp_path, every) -> None:
    """The second half of a run, cut to a file of its own, is timed from its
    first frame, and was weighted with the hills of the first half."""
    from fastmdxplora.analysis.reweighted_averages import TIMES_NOT_THE_RUN_S

    traj, _torsion = _study(tmp_path, every=every)
    half = FRAMES // 2
    late = md.Trajectory(traj.xyz[half:], traj.topology, time=traj.time[:half])
    analysis = tmp_path / "analysis"
    weights, said = weights_for_run(analysis, late.time, late, the_run_s_file=False)
    assert weights is None and said["reason"] == TIMES_NOT_THE_RUN_S
    # At its true times it is weighted as the whole run's half is.
    late.time = traj.time[half:]
    weights, said = weights_for_run(analysis, late.time, late, the_run_s_file=False)
    whole, _said = weights_for_run(analysis, traj.time, traj)
    np.testing.assert_allclose(weights.values / weights.values.sum(),
                               whole.values[half:] / whole.values[half:].sum(), rtol=1e-6)


def test_a_part_whose_times_are_not_the_run_s_is_said(tmp_path) -> None:
    from fastmdxplora.analysis.reweighted_averages import TIMES_NOT_THE_RUN_S, reweight_results
    from fastmdxplora.report.reweighted import reweighted_section

    traj, _torsion = _study(tmp_path)
    half = FRAMES // 2
    late = md.Trajectory(traj.xyz[half:], traj.topology, time=traj.time[:half])
    record = reweight_results({}, {}, n_frames=half, frame_times_ps=late.time,
                              output_dir=tmp_path / "analysis", trajectory=late,
                              the_run_s_file=False)
    assert record["applies"] is False and record["reason"] == TIMES_NOT_THE_RUN_S
    assert "`analysis.first`" in reweighted_section(tmp_path)


@pytest.mark.parametrize("every", [1, 2, 10])
def test_a_part_with_atoms_left_out_is_checked_by_those_it_holds(tmp_path, every) -> None:
    """Its atoms not being the system's, the torsion could not be computed,
    nothing was checked, and the wrong hills weighted it."""
    from fastmdxplora.analysis.frame_coordinate import same_frames
    from fastmdxplora.analysis.reweighted_averages import TIMES_NOT_THE_RUN_S

    traj, _torsion = _study(tmp_path, every=every)
    fewer = traj.atom_slice([0, 1, 3])
    half = FRAMES // 2
    late = md.Trajectory(fewer.xyz[half:], fewer.topology, time=traj.time[:half])
    weights, said = weights_for_run(tmp_path / "analysis", late.time, late, the_run_s_file=False)
    assert weights is None and said["reason"] == TIMES_NOT_THE_RUN_S
    late.time = traj.time[half:]
    weights, _said = weights_for_run(tmp_path / "analysis", late.time, late, the_run_s_file=False)
    assert weights is not None
    # Turned onto a reference, every distance is what it was.
    turned = late.xyz @ np.array([[0.0, 1, 0], [-1, 0, 0], [0, 0, 1]]) + 3.0
    assert same_frames(md.Trajectory(turned, late.topology, time=late.time),
                       tmp_path / "simulation") is True


def test_what_cannot_be_checked_is_not_weighted(tmp_path) -> None:
    from fastmdxplora.analysis.reweighted_averages import TIMES_NOT_CHECKED, TIMES_NOT_THE_RUN_S

    traj, _torsion = _study(tmp_path)
    analysis, own = tmp_path / "analysis", tmp_path / "simulation" / "production.dcd"
    # Three atoms whose distances are the same in every frame.
    rigid = traj.atom_slice([0, 1, 2])
    weights, said = weights_for_run(analysis, rigid.time, rigid, the_run_s_file=False)
    assert weights is None and said["reason"] == TIMES_NOT_CHECKED
    # The run's own gone, PLUMED's rows tell of the whole system's frames alone.
    own.unlink()
    weights, _said = weights_for_run(analysis, traj.time, traj, the_run_s_file=False)
    assert weights is not None
    fewer = traj.atom_slice([0, 1, 3])
    weights, said = weights_for_run(analysis, fewer.time, fewer, the_run_s_file=False)
    assert weights is None and said["reason"] == TIMES_NOT_CHECKED
    half = FRAMES // 2
    late = md.Trajectory(traj.xyz[half:], traj.topology, time=traj.time[:half])
    weights, said = weights_for_run(analysis, late.time, late, the_run_s_file=False)
    assert weights is None and said["reason"] == TIMES_NOT_THE_RUN_S


@pytest.mark.parametrize("own_there", [True, False])
@pytest.mark.parametrize("atoms", ["all", "fewer"])
def test_analyze_does_not_weight_a_later_part(tmp_path, own_there, atoms, capfd) -> None:
    """Through the command, the run's own trajectory there and gone."""
    from fastmdxplora.cli.main import main

    traj, _torsion = _study(tmp_path)
    late = traj[FRAMES // 2:]
    if atoms == "fewer":
        late = late.atom_slice([0, 1, 3])
    late.save_dcd(str(tmp_path / "late.dcd"))
    late[0].save_pdb(str(tmp_path / "late.pdb"))
    if not own_there:
        (tmp_path / "simulation" / "production.dcd").unlink()
    assert main(["analyze", "--output", str(tmp_path), "--rerun", "--analyses", "rg",
                 "--trajectory", str(tmp_path / "late.dcd"),
                 "--topology", str(tmp_path / "late.pdb"), "--saving-interval-ps", "1"]) == 0
    record = json.loads((tmp_path / "analysis/reweighted/reweighted_averages.json").read_text())
    assert record["applies"] is False and "which hills each frame felt" in record["reason"]
    [row] = [line for line in capfd.readouterr().out.splitlines() if "analysis/reweighted/" in line]
    assert "skipped" in row and " ok " not in row


def _with_ions(root: Path):
    """The run of :func:`_study` with three ions of one chain after it, each
    going its own way through a box, as a run saves them."""
    traj, torsion = _study(root, water=False)
    rng = np.random.default_rng(8)
    top = traj.topology.copy()
    ions = top.add_chain()
    for i in range(3):
        top.add_atom("NA", md.element.sodium, top.add_residue("NA", ions, resSeq=i + 1))
    out = np.cumsum(rng.normal(0, 0.2, (FRAMES, 3, 3)), axis=0)
    whole = md.Trajectory(np.concatenate([traj.xyz, out], axis=1), top, time=traj.time)
    whole.unitcell_lengths = np.full((FRAMES, 3), 1.5)
    whole.unitcell_angles = np.full((FRAMES, 3), 90.0)
    simulation = root / "simulation"
    whole.save_dcd(str(simulation / "production.dcd"))
    whole[0].save_pdb(str(simulation / "topology.pdb"))
    (simulation / "trajectory_topology.pdb").unlink()
    return whole, torsion


def test_a_copy_with_its_ions_elsewhere_in_the_box_is_the_run_s(tmp_path) -> None:
    """The analysis puts each molecule back in the box; two ions of one chain
    then lie another distance apart, and the run's own copy was refused."""
    from fastmdxplora.analysis.frame_coordinate import same_frames

    whole, _torsion = _with_ions(tmp_path)
    moved = whole.xyz.copy()
    moved[:, 4:] %= 1.5
    assert np.abs(np.diff(moved[:, 4:], axis=1) - np.diff(whole.xyz[:, 4:], axis=1)).max() > 1
    copy = md.Trajectory(moved, whole.topology, time=whole.time)
    assert same_frames(copy, tmp_path / "simulation") is True
    copy.time = np.roll(copy.time, 7)
    assert same_frames(copy, tmp_path / "simulation") is False


@pytest.mark.parametrize("kind", ["whole", "first half", "every second"])
@pytest.mark.parametrize("own_there", [True, False])
def test_a_copy_of_the_run_s_frames_is_weighted_through_the_command(
        tmp_path, kind, own_there) -> None:
    from fastmdxplora.cli.main import main
    from fastmdxplora.report.document import _made_from_elsewhere
    from fastmdxplora.report.reweighted import biased_by, load_reweighted

    root = tmp_path / "study"
    whole, _torsion = _with_ions(root)
    chosen, apart = {"whole": (whole, 1), "first half": (whole[:FRAMES // 2], 1),
                     "every second": (whole[1::2], 2)}[kind]
    # In the study; or outside it, the run's own no longer there to compare.
    folder = root if own_there else tmp_path
    chosen.save_dcd(str(folder / "copy.dcd"))
    if not own_there:
        (root / "simulation" / "production.dcd").unlink()
    assert main(["analyze", "--output", str(root), "--rerun", "--analyses", "rg",
                 "--trajectory", str(folder / "copy.dcd"),
                 "--topology", str(root / "simulation" / "topology.pdb"),
                 "--saving-interval-ps", str(apart)]) == 0
    record = json.loads((root / "analysis/reweighted/reweighted_averages.json").read_text())
    assert record.get("applies", True), record.get("reason")
    assert record["quantities"]
    # The words beside the table say what was done.
    assert biased_by(root) == "metadynamics"
    assert "not known" not in _made_from_elsewhere(root)
    if not own_there:
        assert "agree with what this study's run recorded" in _made_from_elsewhere(root)
    # 2.6.1 weighted whatever it was given, and wrote no word of a check.
    del record["provenance"]["frames_checked"]
    (root / "analysis/reweighted/reweighted_averages.json").write_text(json.dumps(record))
    manifest = root / "analysis" / "analysis_manifest.json"
    said = json.loads(manifest.read_text())
    assert "not to be used" in _made_from_elsewhere(root)
    # As it was typed: the usual way, and all that 2.6.1 wrote, with its
    # analyses' folders as seen from the same place.
    said.pop("trajectory_read_at", None)
    said.pop("analysed_in", None)
    for wrote, typed, own in (
            ("study", "copy.dcd", False), ("study", "study/copy.dcd", False),
            ("study", "study/simulation/production.dcd", True),
            ("study", "other/simulation/production.dcd", False),
            ("o/study", "../dis/simulation/production.dcd", False),
            ("..", "production.dcd", False), ("..", "../simulation/production.dcd", True),
            (str(root), str(root / "simulation" / "production.dcd"), True)):
        manifest.write_text(json.dumps({
            **said, "trajectory_input": typed,
            "results": {"rg": {"output_dir": f"{wrote}/analysis/rg"}}}))
        assert ("not to be used" in _made_from_elsewhere(root)) is not own, (wrote, typed)
        # On every page, all of which read it by this.
        assert bool(load_reweighted(root)["quantities"]) is own, (wrote, typed)
    # Moved, and another run's at its old place: not told, and not called another's.
    was = tmp_path / "was" / "study"
    (was / "simulation").mkdir(parents=True)
    (was / "simulation" / "production.dcd").write_bytes(b"another run")
    (was / "simulation" / "simulation_parameters.json").write_text("{}")
    manifest.write_text(json.dumps({
        **said, "trajectory_input": str(was / "simulation" / "production.dcd"),
        "results": {"rg": {"output_dir": "was/study/analysis/rg"}}}))
    (root / "manifest.json").write_text(json.dumps({"phases": [
        {"name": "analysis", "status": "ok", "output_dir": "was/study/analysis"}]}))
    assert "not to be used" not in _made_from_elsewhere(root)


@pytest.mark.parametrize("kind", ["copied", "every second", "without a clock", "another's"])
def test_a_file_outside_the_study_is_told_by_its_frames(tmp_path, kind, capfd) -> None:
    """2.6.1 weighted any file with this study's hills; then none from outside its
    folder was, though the frames say whose they are."""
    import shutil

    from fastmdxplora.cli.main import main
    from fastmdxplora.report.document import _made_from_elsewhere

    root, file = tmp_path / "study", tmp_path / "elsewhere.dcd"
    whole, _torsion = _with_ions(root)
    given = []
    if kind == "copied":
        # A DCD holds no clock: a copy byte for byte is read by the run's.
        shutil.copy(root / "simulation" / "production.dcd", file)
    elif kind == "every second":
        whole[1::2].save_dcd(str(file))
        given = ["--saving-interval-ps", "2"]
    elif kind == "without a clock":
        whole[1::2].save_dcd(str(file))
    else:
        whole[::-1].save_dcd(str(file))
        given = ["--saving-interval-ps", "1"]
    assert main(["analyze", "--output", str(root), "--rerun", "--analyses", "rg", "--trajectory",
                 str(file), "--topology", str(root / "simulation" / "topology.pdb"), *given]) == 0
    record = root / "analysis/reweighted/reweighted_averages.json"
    if kind in ("copied", "every second"):
        assert json.loads(record.read_text())["quantities"]
        assert "agree with what this study's run recorded" in _made_from_elsewhere(root)
    else:
        assert not record.exists()
        captured = capfd.readouterr()
        said = " ".join((captured.out + captured.err).split())
        assert "Not reweighted: the frames analysed are from outside" in said
        assert "leave `analysis.trajectory` out" in said


def test_a_study_with_no_bias_is_not_told_that_nothing_was_reweighted(tmp_path, capfd) -> None:
    from fastmdxplora.cli.main import main

    root = tmp_path / "study"
    whole, _torsion = _with_ions(root)
    for file in (*(root / "simulation").glob("*HILLS*"), *(root / "simulation").glob("*COLVAR*"),
                 *(root / "simulation").glob("plumed*"), *root.rglob("metadynamics*.json")):
        file.unlink()
    whole[::-1].save_dcd(str(tmp_path / "theirs.dcd"))
    assert main(["analyze", "--output", str(root), "--rerun", "--analyses", "rg", "--trajectory",
                 str(tmp_path / "theirs.dcd"), "--topology",
                 str(root / "simulation" / "topology.pdb"), "--saving-interval-ps", "1"]) == 0
    captured = capfd.readouterr()
    assert "Not reweighted" not in captured.out + captured.err


def test_an_earlier_reweighting_does_not_stay_beside_another_run_s_frames(tmp_path) -> None:
    from fastmdxplora.cli.main import main

    root = tmp_path / "study"
    whole, _torsion = _with_ions(root)
    ask = ["analyze", "--output", str(root), "--rerun", "--analyses", "rg"]
    assert main(ask) == 0
    record = root / "analysis/reweighted/reweighted_averages.json"
    assert json.loads(record.read_text())["quantities"]
    # Another run's: the same system, its frames in another order.
    whole[::-1].save_dcd(str(tmp_path / "theirs.dcd"))
    assert main([*ask, "--trajectory", str(tmp_path / "theirs.dcd"), "--topology",
                 str(root / "simulation" / "topology.pdb"), "--saving-interval-ps", "1"]) == 0
    assert not record.exists()


def test_atoms_numbered_otherwise_are_not_called_another_s(tmp_path) -> None:
    from fastmdxplora.analysis.frame_coordinate import same_frames

    whole, _torsion = _with_ions(tmp_path)
    other = whole.topology.copy()
    for residue in other.residues:
        residue.resSeq += 1
    assert same_frames(md.Trajectory(whole.xyz, other, time=whole.time),
                       tmp_path / "simulation") is None
    # Rounded to 0.01 nm: too coarse to tell by, and not another's.
    moved = whole.xyz.copy()
    moved[:, 3] += (0.005, 0.005, 0.005)
    rounded = md.Trajectory(moved, whole.topology, time=whole.time)
    assert same_frames(rounded, tmp_path / "simulation") is None
    _weights, said = weights_for_run(tmp_path / "analysis", rounded.time, rounded,
                                     the_run_s_file=False)
    assert "not those the run saved" not in said.get("reason", "")


def test_a_share_unpacked_by_hand_is_the_study_it_was(tmp_path) -> None:
    """Its record names its folder by a word that the software puts back when
    it opens the zip. Unpacked by hand, its own frames were called another's."""
    import zipfile

    from fastmdxplora.cli.main import main
    from fastmdxplora.report.document import _made_from_elsewhere
    from fastmdxplora.report.reweighted import biased_by, load_reweighted
    from fastmdxplora.sharing import STUDY

    root = tmp_path / "study"
    whole, _torsion = _with_ions(root)
    ask = ["analyze", "--output", str(root), "--rerun", "--analyses", "rg"]
    copy = root / "copy.dcd"
    whole.save_dcd(str(copy))
    for more, own in (([], True), (["--trajectory", str(copy), "--saving-interval-ps", "1",
                                    "--topology", str(root / "simulation/topology.pdb")], False)):
        assert main([*ask, *more]) == 0
        manifest = root / "analysis" / "analysis_manifest.json"
        shared = tmp_path / f"shared{own}.zip"
        with zipfile.ZipFile(shared, "w") as archive:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    data = path.read_bytes()
                    if path == manifest:
                        data = data.replace(str(root).encode(), STUDY.encode())
                    archive.writestr(str(path.relative_to(root)), data)
        there = tmp_path / f"unpacked{own}"
        zipfile.ZipFile(shared).extractall(there)
        assert STUDY in (there / "analysis" / "analysis_manifest.json").read_text()
        assert load_reweighted(there)["quantities"] and biased_by(there) == "metadynamics"
        assert (_made_from_elsewhere(there) == "") is own
        assert "not to be used" not in _made_from_elsewhere(there)
        # As 2.6.1 left it, with no word of a check: its own is shown still.
        record = there / "analysis/reweighted/reweighted_averages.json"
        was = json.loads(record.read_text())
        was["provenance"].pop("frames_checked", None)
        record.write_text(json.dumps(was))
        assert bool(load_reweighted(there)["quantities"]) is own


def test_a_run_of_a_share_unpacked_by_hand_is_its_own(tmp_path) -> None:
    """The word is the study's folder, two above a run's own."""
    from fastmdxplora.cli.main import main
    from fastmdxplora.report.reweighted import load_reweighted
    from fastmdxplora.sharing import STUDY

    study = tmp_path / "study"
    run = study / "runs" / "s1__a"
    _with_ions(run)
    assert main(["analyze", "--output", str(run), "--rerun", "--analyses", "rg"]) == 0
    manifest = run / "analysis" / "analysis_manifest.json"
    said = json.loads(manifest.read_text().replace(str(study), STUDY))
    # As 2.6.1 wrote it.
    said["trajectory_input"] = said.pop("trajectory_read_at")
    said.pop("analysed_in")
    manifest.write_text(json.dumps(said))
    record = run / "analysis/reweighted/reweighted_averages.json"
    was = json.loads(record.read_text())
    was["provenance"].pop("frames_checked", None)
    record.write_text(json.dumps(was))
    assert load_reweighted(run)["quantities"]
