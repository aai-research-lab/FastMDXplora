"""The Methods say a mutation, which frames were read, and where a
minimization stops.

A mutated protein was described as the deposited one; a study analysed from
`first: 10, stride: 2` gave "65 frames analysed", of how many and from where
unsaid; and the minimization was "energy-minimized" and no more.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from fastmdxplora.report.methods import methods_paragraphs

NOWHERE = Path("/nonexistent")


def _methods(root, *, setup: dict | None = None, sim: dict | None = None,
             record: dict | None = None, **more) -> str:
    return methods_paragraphs(root, {
        "parameters": {"ph": 7.0, **(setup or {})},
        "input": {"system": "1abc.pdb", "form": "pdb_file"}}, {
        "parameters": {"timestep_fs": 2, "integrator": "langevin_middle", "temperature_K": 300,
                       "friction_per_ps": 1, "nvt_steps": 10, "npt_steps": 10,
                       "production_steps": 1000, **(sim or {})},
        "resolved": {"ensemble": "npt"}, **(record or {})}, **more)


def test_a_mutation_made_is_said_with_the_source_of_the_coordinates():
    made = {"heavy_atoms": 0, "in_residues": 0, "residues": 0,
            "mutated": {"chain": "B", "applied": ["SER-2-ALA", "GLY-9-VAL"]}}
    text = _methods(NOWHERE, setup={"_repair_built": made, "mutations": ["S2A", "G9V"]})
    assert ("The protein was then mutated in chain B: SER 2 to ALA and GLY 9 to VAL. The new "
            "side chains were placed geometrically by PDBFixer, not modelled, so their starting "
            "conformations rest on the minimization and equilibration.") in text
    assert text.index("1abc.pdb") < text.index("then mutated")


def test_a_study_from_before_that_record_says_the_mutations_it_asked_for():
    text = _methods(NOWHERE, setup={"mutations": ["S2A"], "mutation_chain": None})
    assert ("mutated in its first chain: SER 2 to ALA. The new side chain was placed "
            "geometrically") in text
    assert "in chain A: SER 2 to ALA" in _methods(
        NOWHERE, setup={"mutations": "S2A", "mutation_chain": "A"})


def test_nothing_is_said_where_nothing_was_mutated():
    assert "mutated" not in _methods(NOWHERE).replace("residues that were mutated", "")
    # A prepared structure is used as given; its Config's mutations are not made.
    assert "then mutated" not in _methods(
        NOWHERE, setup={"mutations": ["S2A"], "fixed_pdb": "mine.pdb"})


def test_the_repair_records_the_mutations_it_made(tmp_path):
    pytest.importorskip("pdbfixer")
    from fastmdxplora.setup.pdbfix import fix_pdb_with_pdbfixer

    lines, serial = [], 0
    for i in range(3):
        for name, element, at in (("N", "N", (0, 0, 0)), ("CA", "C", (1.46, 0, 0)),
                                  ("C", "C", (2.0, 1.42, 0)), ("O", "O", (1.3, 2.4, 0)),
                                  ("CB", "C", (2.0, -0.8, 1.2)), ("OG", "O", (1.5, -2.1, 1.2))):
            serial += 1
            x, y, z = np.array(at) + [3.8 * i, 0, 0]
            lines.append(f"ATOM  {serial:5d}  {name:<3s} SER A{i + 1:4d}    "
                         f"{x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00          {element:>2s}\n")
    given = tmp_path / "ser.pdb"
    given.write_text("".join(lines) + "TER\nEND\n")
    built: dict = {}
    fix_pdb_with_pdbfixer(str(given), str(tmp_path / "out.pdb"), mutations=("S2A",), built=built)
    assert built["mutated"] == {"chain": "A", "applied": ["SER-2-ALA"]}


# ---- frames ----------------------------------------------------------------


def _analysed(root: Path, n_frames: int, files="simulation/production.dcd", **asked) -> Path:
    (root / "analysis").mkdir(parents=True, exist_ok=True)
    (root / "analysis" / "analysis_manifest.json").write_text(json.dumps({
        "trajectory_input": ([str(root / f) for f in files] if isinstance(files, list)
                             else str(root / files)),
        "n_frames": n_frames,
        "load_kwargs": {"stride": None, "first": None, "last": None,
                        "saving_interval_ps": 0.2, **asked}}))
    return root


def test_the_frames_read_are_said_with_those_written_and_the_time(tmp_path):
    root = _analysed(tmp_path, 65, first=10, stride=2)
    assert ("**Analysis.** Of the frames written, every 2nd was taken, and of those the 11th to "
            "the last were analysed: 65 frames of 150, beginning at frame 21 as written "
            "(4.20 ps into production).") in _methods(root, record={"n_production_frames": 150})


@pytest.mark.parametrize("asked, said", [
    ({"stride": 5}, "every 5th was analysed: 30 frames of 150."),
    ({"first": 100}, "the 101st to the last were analysed: 30 frames of 150, beginning at frame "
                     "101 as written (20.20 ps into production)."),
    ({"last": 30}, "the 1st to the 30th were analysed: 30 frames of 150."),
    ({"last": 10_000}, "the 1st to the 30th were analysed: 30 frames of 150."),
    ({"stride": 3, "first": 1, "last": 31},
     "every 3rd was taken, and of those the 2nd to the 31st were analysed: 30 frames of 150, "
     "beginning at frame 4 as written"),
])
def test_each_way_of_choosing_frames(tmp_path, asked, said):
    root = _analysed(tmp_path, 30, **asked)
    assert said in _methods(root, record={"n_production_frames": 150})


def test_what_is_read_whole_or_is_not_the_study_s_own_is_not_given_a_total(tmp_path):
    record = {"n_production_frames": 150}
    assert "Of the frames written" not in _methods(_analysed(tmp_path, 150), record=record)
    assert "Of the frames written" not in _methods(
        _analysed(tmp_path, 150, stride=1, first=0), record=record)
    other = _methods(_analysed(tmp_path, 30, files="elsewhere/run.dcd", stride=5), record=record)
    assert "every 5th was analysed: 30 frames." in other
    several = _methods(_analysed(tmp_path, 30, files=["a.dcd", "b.dcd"], stride=5, first=2),
                       record=record)
    assert ("were analysed, counted in each of the 2 trajectory files: 30 frames.") in several
    extended = _methods(_analysed(tmp_path, 60, stride=5), record=record, extended=(0.06, 2))
    assert "60 frames." in extended and "of 150" not in extended


def test_the_loader_takes_the_frames_the_methods_name(tmp_path):
    """`first` counts among the frames `stride` leaves: frame 21, not 11."""
    md = pytest.importorskip("mdtraj")
    from fastmdxplora.analysis.loading import load_trajectory

    top = md.Topology()
    top.add_atom("CA", md.element.carbon, top.add_residue("ALA", top.add_chain()))
    whole = md.Trajectory(np.arange(150, dtype=np.float32).reshape(150, 1, 1)
                          * np.ones((1, 1, 3), dtype=np.float32), top)
    whole.save_dcd(str(tmp_path / "production.dcd"))
    whole[0].save_pdb(str(tmp_path / "topology.pdb"))
    read = load_trajectory(tmp_path / "production.dcd", tmp_path / "topology.pdb",
                           stride=2, first=10, saving_interval_ps=0.2)
    assert read.n_frames == 65
    assert read.xyz[0, 0, 0] == pytest.approx(20, abs=1e-3)       # the 21st, from 0
    assert read.time[0] == pytest.approx(4.2)


# ---- minimization and restraints -------------------------------------------


def test_the_minimization_says_its_algorithm_and_where_it_stops():
    text = _methods(NOWHERE, sim={"minimize_tolerance_kjmol_per_nm": 10.0,
                               "minimize_max_iterations": 0})
    assert ("energy-minimized before dynamics with OpenMM's L-BFGS minimizer, until the "
            "root mean square of the force components fell to 10 kJ/mol/nm.") in text
    capped = _methods(NOWHERE, sim={"minimize_tolerance_kjmol_per_nm": 10.0,
                                 "minimize_max_iterations": 50})
    assert ("fell to 10 kJ/mol/nm or for 50 iterations, whichever came first (which it was is "
            "not recorded).") in capped
    assert "energy-minimized before dynamics. " in _methods(NOWHERE)


def test_restraints_say_how_long_each_step_was_where_that_is_so():
    """They are applied where the run pauses, every 1,000 steps: 300 and 300
    steps applied two of the four."""
    from fastmdxplora.simulation.restraints import ReleaseSchedule

    steps = [800.0, 200.0, 0.0]
    held = [{"selection": "protein", "force_constant": 800.0, "unit": "kJ/mol/nm^2"}]
    said = "each for one of 3 equal parts of the equilibration"

    def text(nvt, npt, **more):
        return _methods(NOWHERE, sim={"restrain": "protein", "restraint_release": steps,
                                      "restraints_resolved": held, "nvt_steps": nvt,
                                      "npt_steps": npt, **more})

    assert "proportions of 800, 200, 0 kJ/mol/nm², " + said in text(50_000, 50_000)
    assert said not in text(300, 300)
    assert "in an equilibration this short some may have been missed" in text(300, 300)
    assert said in text(6_000, 6_000, telemetry_interval=100)
    # From before that record: the steps then were not in equal parts.
    assert said not in _methods(NOWHERE, sim={
        "restrain": "protein", "restraint_release": steps, "nvt_steps": 50_000,
        "npt_steps": 50_000})
    held = [ReleaseSchedule(tuple(steps)).force_at(f) for f in np.arange(0.005, 1, 0.01)]
    assert [held.count(k) for k in steps] == [33, 34, 33]


def test_a_damaged_record_does_not_cost_the_methods(tmp_path):
    root = _analysed(tmp_path, 30, last="x")
    text = _methods(root, sim={"minimize_tolerance_kjmol_per_nm": "ten"})
    assert "energy-minimized before dynamics." in text and "Of the frames written" not in text
