"""The Methods say what biased a run, from the PLUMED input that ran.

They said that production was biased, and not along what, how strongly, or
how a free energy was made of it. The inputs here are written by the same
code that writes a run's, and read back from its folder.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

app = pytest.importorskip("openmm.app")

from fastmdxplora.report.biasing import bias_of, windows_method_said  # noqa: E402
from fastmdxplora.report.methods import methods_paragraphs  # noqa: E402
from fastmdxplora.simulation.metadynamics import (  # noqa: E402
    build_plumed_script,
    build_plumed_script_pair,
    cv_lines,
    plan_from_config,
    plan_pair_from_config,
    references_for,
)
from fastmdxplora.simulation.plumed import adjust_plumed_output_paths  # noqa: E402
from fastmdxplora.simulation.steered import build_steered_script, plan_steered  # noqa: E402
from fastmdxplora.simulation.umbrella import Window, cone_from_config  # noqa: E402

VERSION = {"PLUMED": "2.9.2"}


def _study(folder: Path, chains: int = 1):
    """A folder with the topology of a peptide of eight alanines (and a second
    one), a ligand and some water; and that topology."""
    element, top = app.Element.getBySymbol, app.Topology()
    places = []
    for c in range(chains):
        chain = top.addChain()
        for i in range(8):
            residue = top.addResidue("ALA", chain)
            for k, (name, symbol) in enumerate((("N", "N"), ("CA", "C"), ("C", "C"))):
                top.addAtom(name, element(symbol), residue)
                places.append((0.2 * i + 0.05 * k, 0.1 * (i % 2) + c, 0))
    ligand = top.addResidue("LIG", top.addChain())
    for k in range(5):
        top.addAtom(f"C{k}", element("C"), ligand)
        places.append((0.5 + 0.1 * k, 0.4, 0.1 * (k % 2)))
    water = top.addChain()
    for k in range(3):
        top.addAtom("O", element("O"), top.addResidue("HOH", water))
        places.append((k, 2, 2))
    simulation = folder / "simulation"
    simulation.mkdir(parents=True)
    with (simulation / "topology.pdb").open("w") as out:
        app.PDBFile.writeFile(top, np.array(places) * 10, out)
    return top, simulation


def _ran(simulation: Path, script: str) -> None:
    """The input as PLUMED is given it, its outputs in the run's folder."""
    (simulation / "plumed.dat").write_text(
        adjust_plumed_output_paths(script, simulation), encoding="utf-8")


def _methods(root: Path, block: dict, *, production=50_000, ran_ns=None, **more) -> str:
    return methods_paragraphs(root, {}, {
        "parameters": {"timestep_fs": 2, "integrator": "langevin_middle", "temperature_K": 310,
                       "friction_per_ps": 1, "nvt_steps": 10, "npt_steps": 10,
                       "production_steps": production, **block, **more},
        "resolved": {"ensemble": "npt"},
        "duration_ns_actual": production * 2e-6 if ran_ns is None else ran_ns}, versions=VERSION)


def _metadynamics(root: Path, block: dict, *, chains: int = 1) -> str:
    top, simulation = _study(root, chains)
    if block.get("variables"):
        pair = plan_pair_from_config(block, top, temperature_K=310)
        script = build_plumed_script_pair(pair, references_for(
            pair.plans, simulation / "topology.pdb", simulation))
    else:
        plan = plan_from_config(block, top, temperature_K=310)
        script = build_plumed_script(plan, references_for(
            [plan], simulation / "topology.pdb", simulation))
    _ran(simulation, script)
    return _methods(root, {"metadynamics": block})


def test_metadynamics_is_described_from_what_plumed_was_given(tmp_path):
    text = _metadynamics(tmp_path / "s", {
        "collective_variable": "torsion", "sigma": 0.35, "height_kjmol": 1.5,
        "pace_steps": 500, "bias_factor": 12,
        "selection": "resid 2 and name N CA C or resid 3 and name N"})
    assert ("well-tempered metadynamics (Barducci et al., Phys. Rev. Lett. 2008, 100, 020603), "
            "applied with PLUMED 2.9.2 (Tribello et al., Comput. Phys. Commun. 2014, 185, 604) "
            "to production only, along s, the torsion angle through atoms N, CA and C of ALA 3 "
            "and N of ALA 4.") in text
    assert ("A Gaussian hill initially 1.5 kJ/mol high and 0.35 rad wide (σ) was added every "
            "500 steps (1 ps), with a bias factor of 12 at 310 K.") in text


def test_a_setting_that_never_ran_is_not_described(tmp_path):
    """An earlier version ran `height: 2.0` at its default, 1.2, unsaid."""
    root = tmp_path / "s"
    top, simulation = _study(root)
    block = {"collective_variable": "distance", "sigma": 0.05,
             "selection_a": "resid 0 and name CA", "selection_b": "resid 7 and name CA"}
    _ran(simulation, build_plumed_script(plan_from_config(block, top)))
    text = _methods(root, {"metadynamics": {**block, "height": 2.0, "pace": 100}})
    assert "initially 1.2 kJ/mol high" in text and "every 500 steps" in text
    assert "initially 2 kJ/mol" not in text and "every 100 steps" not in text


def test_two_variables_their_widths_and_walls(tmp_path):
    text = _metadynamics(tmp_path / "s", {"pace_steps": 250, "variables": [
        {"collective_variable": "radius_of_gyration", "sigma": 0.02,
         "selection": "protein and name CA"},
        {"collective_variable": "distance", "sigma": 0.05, "selection_a": "resid 0 and name CA",
         "selection_b": "resid 7 and name CA", "walls": {"upper": 1.8, "kappa": 750}}]})
    assert ("along two variables at once: s₁, the radius of gyration of the 8 CA atoms of "
            "8 residues between ALA 1 and ALA 8, each atom counted alike; and s₂, the distance "
            "between atom CA of ALA 1 and atom CA of ALA 8.") in text
    assert "0.02 nm and 0.05 nm wide (σ)" in text
    assert "A wall acted above 1.8 nm, as E = κ(s₂ − 1.8 nm)² with κ = 750 kJ/mol/nm²." in text


@pytest.mark.parametrize("block, said", [
    ({"collective_variable": "ligand_rmsd", "walls": {"upper": 1.0}},
     "the RMSD of the 5 heavy atoms of LIG from the structure the run started from, after "
     "fitting the protein's 16 alpha carbons onto it"),
    ({"collective_variable": "ligand_distance", "site_selection": "resid 2 to 3 and name CA",
      "unbounded": True},
     "the distance between the centre of mass of 5 atoms of LIG 1 of chain C and the centre of "
     "mass of the CA atoms of ALA 3 and ALA 4 of chain A"),
    ({"collective_variable": "distance", "selection_a": "resid 0 and name CA or resid 8 and name CA",
      "selection_b": "resid 5 and name N CA"},
     "the distance between the centre of mass of the CA atoms of ALA 1 of chain A and ALA 1 of "
     "chain B and the centre of mass of atoms N and CA of ALA 6 of chain A"),
    ({"collective_variable": "angle", "selection": "resid 0 3 7 and name CA"},
     "the angle at atom CA of ALA 4 of chain A, between atom CA of ALA 1 of chain A and atom CA "
     "of ALA 8 of chain A"),
    ({"collective_variable": "coordination", "selection_a": "resname LIG",
      "selection_b": "resid 2 and name CA"},
     "the coordination number between 5 atoms of LIG 1 of chain C and atom CA of ALA 3 of chain "
     "A, each pair a distance r apart counted as (1 − (r/r₀)^6)/(1 − (r/r₀)^12) with r₀ = 0.3 nm"),
    ({"collective_variable": "q", "selection": "protein", "q_min_seq_separation": 2},
     "native contacts of the structure the run started from (heavy atoms within 0.45 nm there, "
     "of residues at least 2 apart in the structure's order, between chains too; Best et al., Proc. Natl. Acad. "
     "Sci. USA 2013, 110, 17874; β = 50 nm⁻¹, λ = 1.8)"),
    ({"collective_variable": "membrane_depth", "selection": "resname LIG",
      "bilayer_selection": "resname HOH"},
     "the height (z) of the centre of mass of 5 atoms of LIG 1 of chain C above the centre of "
     "mass of the O atoms of"),
])
def test_every_named_variable_is_said_in_words(tmp_path, block, said):
    assert said in _metadynamics(tmp_path / "s", {"sigma": 0.05, **block}, chains=2)


def test_no_named_variable_is_left_without_words(tmp_path):
    from fastmdxplora.simulation.metadynamics import COLLECTIVE_VARIABLES

    # Every one above, and the torsion and radius of gyration before it.
    assert set(COLLECTIVE_VARIABLES) == {
        "ligand_rmsd", "ligand_distance", "distance", "angle", "coordination", "q",
        "membrane_depth", "torsion", "radius_of_gyration"}


def test_a_funnel_and_the_surface_and_the_weights(tmp_path):
    root = tmp_path / "s"
    text = _metadynamics(root, {
        "collective_variable": "ligand_distance", "sigma": 0.05,
        "site_selection": "resid 3 and name CA", "funnel": {
            "axis_selection": "resid 0 and name CA", "alpha_rad": 0.5,
            "switch_distance_nm": 1.2, "cylinder_radius_nm": 0.15, "kappa": 9000}})
    assert ("through atom CA of ALA 1: with p the distance along that axis, its distance from the "
            "axis was free up to 0.15 nm + (1.2 nm − p) tan(0.5 rad), and never less than "
            "0.15 nm, and a distance d beyond that cost E = κd², with κ = 9000 kJ/mol/nm².") in text
    assert "free energy surface is minus" not in text       # none was made here
    (root / "simulation" / "metadynamics_surface.json").write_text(json.dumps(
        {"free_energy_kjmol": [0, 1], "evidence": {"hills": 1200, "bias_factor": 10}}))
    (root / "analysis" / "reweighted").mkdir(parents=True)
    (root / "analysis" / "reweighted" / "reweighted_averages.json").write_text(json.dumps(
        {"quantities": {"rg": {"reweighted_mean": 1.0}},
         "provenance": {"applies": True, "estimator": "Tiwary-Parrinello c(t)"}}))
    text = _methods(root, {"metadynamics": {"collective_variable": "ligand_distance"}})
    assert "provisional" not in text
    assert "The bias of a wall is not undone: these are averages of the system within it." in text
    assert ("minus the sum of the 1,200 hills in PLUMED's `HILLS`, whose heights PLUMED writes "
            "already multiplied by γ/(γ − 1) for the bias factor γ = 10") in text
    assert "J. Phys. Chem. B 2015, 119, 736" in text
    from fastmdxplora.report.biasing import reweighting_said

    def placed(**where):
        return reweighting_said({"quantities": [1], "provenance": {
            "estimator": "Tiwary-Parrinello c(t)", "frame_coordinate": where}})

    assert ("In 50 of the 1,000 frames, at which PLUMED wrote no value of s, it was computed "
            "from the frame.") in placed(frames_between_rows=50, frames=1000, interpolated=False)
    assert "read on the line between" in placed(
        frames_between_rows=50, frames=1000, interpolated=True)
    assert "wrote no value" not in placed(frames_between_rows=0, frames=1000)


def test_a_surface_the_run_does_not_support_is_given_as_provisional(tmp_path):
    root = tmp_path / "s"
    block = {"collective_variable": "torsion", "sigma": 0.35,
             "selection": "resid 2 and name N CA C or resid 3 and name N"}
    _metadynamics(root, block)
    (root / "simulation" / "metadynamics_surface.json").write_text(json.dumps(
        {"free_energy_kjmol": [0, 1], "evidence": {"hills": 50}, "provisional": True,
         "refused": "This run does not support a free energy surface: the hills are still "
                    "arriving at 0.44 kJ/mol against 1.30 at the start.\n\nSample longer."}))
    assert ("It is provisional: the bias had not converged (the reasons in full are in "
            "`simulation/metadynamics_surface.json`). Do not quote a barrier height") in _methods(root, {"metadynamics": block})


def test_a_pull_says_its_path_and_whether_it_was_finished(tmp_path):
    root = tmp_path / "s"
    top, simulation = _study(root)
    block = {"collective_variable": "distance", "selection_a": "resid 0 and name CA",
             "selection_b": "resid 7 and name CA", "from": 1.4, "to": 2.4,
             "force_constant": 1500, "steps": 50_000}
    _ran(simulation, build_steered_script(plan_steered(block, top), first_step=20))
    text = _methods(root, {"steered": block})
    assert ("E = ½k(s − s₀)² with k = 1500 kJ/mol/nm², its centre s₀ set to move at a constant "
            "rate from 1.4 nm to 2.4 nm over 50,000 steps (100 ps).") in text
    assert "to a centre of" not in text and "rest of production" not in text
    # By what ran, not by what was planned.
    for short in ({"production": 20_000}, {"ran_ns": 0.04}):
        assert ("Production ran 20,000 steps (40 ps), to a centre of about 1.8 nm.") in _methods(
            root, {"steered": block}, **short)
    assert "held at the end of it for the rest of production" in _methods(
        root, {"steered": block}, production=60_000)


def test_the_binding_sentence_gives_the_number_the_software_gives():
    from fastmdxplora.simulation.binding import binding_free_energy

    kt = 0.008314462618 * 300
    r = np.linspace(0.2, 3.0, 561)
    curve = -25 * np.exp(-((r - 0.5) / 0.08) ** 2) - 2 * kt * np.log(r)
    curve -= curve.min()
    made = binding_free_energy(r.tolist(), curve.tolist(), temperature_K=300,
                               covered_nm=(0.2, 3.0))
    cutoff, bulk = made["bound_cutoff_nm"], made["bulk_from_nm"]
    # As the Methods write it.
    free = np.mean((curve + 2 * kt * np.log(r))[r >= bulk - 1e-9])
    inside = r <= cutoff + 1e-9
    bound = 4 * np.pi * np.trapezoid(np.exp(-(curve[inside] - free) / kt), r[inside])
    assert -kt * np.log(bound / made["standard_volume_nm3"]) == pytest.approx(
        made["delta_g_kjmol"], abs=0.05)


def test_steps_are_not_made_a_time_where_the_integrator_chose_its_own(tmp_path):
    root = tmp_path / "s"
    block = {"collective_variable": "torsion", "sigma": 0.35,
             "selection": "resid 2 and name N CA C or resid 3 and name N"}
    _metadynamics(root, block)
    assert "every 500 steps, with a bias factor" in _methods(
        root, {"metadynamics": block}, integrator="variable_langevin")
    # And a record too damaged to describe the bias from costs that sentence alone.
    (root / "simulation" / "plumed.dat").write_text(
        (root / "simulation" / "plumed.dat").read_text().replace("PACE=500", "PACE=inf"))
    text = _methods(root, {"metadynamics": block})
    assert "What biased production is in `simulation/plumed.dat`" in text


def test_a_pull_that_began_part_way_says_so(tmp_path):
    """Up to 2.5.4 equilibration's steps were counted into the path."""
    root = tmp_path / "s"
    top, simulation = _study(root)
    block = {"collective_variable": "distance", "selection_a": "resid 0 and name CA",
             "selection_b": "resid 7 and name CA", "from": 1.0, "to": 2.0, "steps": 100_000}
    _ran(simulation, build_steered_script(plan_steered(block, top)))
    (simulation / "COLVAR").write_text("#! FIELDS time cv\n 50.2 1.0\n 50.4 1.0\n")
    text = _methods(root, {"steered": block})                   # 100 ps ran
    assert ("counted into that path, so production began with the centre already at about "
            "1.25 nm. Production ran 50,000 steps (100 ps), to a centre of about 1.75 nm.") in text
    (simulation / "COLVAR").write_text("#! FIELDS time cv\n 0.2 1.0\n 0.4 1.0\n")
    text = _methods(root, {"steered": block})
    assert "counted into" not in text and "to a centre of about 1.5 nm" in text


def _window(root: Path, centre: float, force: float, *, cone=None):
    top, simulation = _study(root)
    plan = plan_from_config({"collective_variable": "ligand_distance", "sigma": 0.05,
                             "site_selection": "resid 3 and name CA", "unbounded": True}, top)
    lines = cv_lines(plan)
    if cone is not None:
        lines += cone.plumed_lines([1], site="site", ligand="lig")
    script = Window(index=0, centre=centre, force_constant=force).plumed_lines(lines, cone=cone)
    (simulation / "umbrella.plumed").write_text(script)
    _ran(simulation, script)
    (simulation / "plumed_equilibration.dat").write_text(script)
    (simulation / "simulation_parameters.json").write_text(json.dumps(
        {"parameters": {}, "duration_ns_actual": 5.0}))
    return simulation


def test_a_window_says_where_it_was_held_and_how_firmly(tmp_path):
    root = tmp_path / "s"
    cone = cone_from_config({"half_angle_deg": 30, "axis_selection": "resid 0",
                             "force_constant": 200})
    _window(root, 0.85, 1200, cone=cone)
    text = _methods(root, {"umbrella": {"centre": 9.9, "force_constant": 1}})
    assert ("held s, the distance between the centre of mass of 5 atoms of LIG 1 and atom CA of "
            "ALA 4, at 0.85 nm, as E = ½k(s − 0.85 nm)² with k = 1200 kJ/mol/nm², from "
            "minimization on.") in text
    assert "9.9" not in text
    assert ("within 30° of the line from atom CA of ALA 1 through atom CA of ALA 4: where the "
            "angle θ at the second of these fell below 2.618 rad, E = κ(θ − 2.618 rad)² acted, "
            "with κ = 200 kJ/mol/rad².") in text


def test_an_umbrella_study_s_report_has_its_method(tmp_path):
    windows = []
    for i, (centre, force) in enumerate([(0.5, 1000), (0.6, 1000), (0.7, 2000)]):
        _window(tmp_path / f"window-0{i}", centre, force)
        windows.append((f"window-0{i}", tmp_path / f"window-0{i}"))
    record = {
        "drifted": [{"window": 1, "centre": 0.6, "sampled_at": 0.5342}], "unsampled_bins": 1,
        "binding": {"delta_g_kjmol": -20.0, "bound_cutoff_nm": 0.9, "bulk_from_nm": 1.8,
                    "standard_volume_nm3": 1.660539, "cone_correction_kjmol": 6.01},
        "temperature_K": 300.0, "converged": True, "wham_tolerance_kjmol": 1e-6,
        "wham_subdivisions": 8, "values_per_window": {"0": 4000, "1": 4000, "2": 3999},
        "overlaps": [{"overlap": 0.21}, {"overlap": 0.08}],
        "plan": {"equilibration_fraction": 0.2, "minimum_overlap": 0.03,
                 "bootstrap_resamples": 200},
        "summary": {"barrier_error_kjmol": 0.4,
                    "barrier_judged_by": "3 times its rise's error, from the rise's spread over "
                                         "200 resamples: the 95th percentile"},
        "pmf": {"coordinate": [0.505, 0.515, 0.525], "uncertainty": {
            "resamples": 200, "block_length": 35, "spread_factor": 1.02,
            "correlation_resolved": True}}}
    text = "\n".join(windows_method_said(windows, record, plumed="2.9.2"))
    assert ("3 windows were run with PLUMED 2.9.2 (Tribello et al., Comput. Phys. Commun. 2014, "
            "185, 604), each restrained about its own centre s₀ by E = ½k(s − s₀)², with k between "
            "1000 kJ/mol/nm² and 2000 kJ/mol/nm², as in the table.") in text
    assert "| window-02 | 0.7 | 2000 | 5 ns | 3,999 |" in text
    assert "The first 20% of each window's recorded values was discarded" in text
    assert ("weighted histogram analysis method (Kumar et al., J. Comput. Chem. 1992, 13, 1011) "
            "at 300 K, in 3 bins from 0.5 to 0.53 nm (1 of which hold no sample and have no value), "
            "each solved in 8 parts, iterated until no "
            "window's free energy changed by 1e-06 kJ/mol.") in text
    assert "at least 3% of their area; the least any two shared was 8%" in text
    assert "the spread of 200 curves" in text and "the longest 35 values" in text
    assert "window 1, restrained about 0.6 nm, sampled around 0.534 nm." in text
    assert ("−kT ln(K/V₀), with K = 4π∫exp(−(A(r) − c)/kT) dr up to 0.9 nm, A(r) the free "
            "energy along the distance r, c the mean of A(r) + 2kT ln(r) beyond 1.8 nm, where "
            "the ligand is taken as free (r in nm), and V₀ = 1.661 nm³ (1 M); +6.01 kJ/mol was "
            "added for the room") in text
    record["pmf"]["uncertainty"]["resamples_left_out"] = 150
    assert ("the spread of 50 curves") in "\n".join(windows_method_said(windows, record))
    assert ("150 more of the 200 made had no value where the curve is zero, and are not in "
            "it.") in "\n".join(windows_method_said(windows, record))
    assert ("The barrier's error is that of the rise from the lowest point beside it, over the "
            "same resamples.") in text
    # Refused: what was run is said, and nothing of a curve that was not made.
    refused = "\n".join(windows_method_said(windows, {
        "pmf": None, "refused": "no overlap", "plan": {"equilibration_fraction": 0.2}}))
    assert "| window-00 | 0.5 | 1000 | 5 ns |" in refused and "histogram" not in refused


def test_windows_that_did_not_run_or_are_out_of_order(tmp_path):
    _window(tmp_path / "a", 0.7, 1000)
    windows = [("window-02__temperature-K-300", tmp_path / "a"), ("window-00", tmp_path / "gone")]
    text = "\n".join(windows_method_said(windows, {"values_per_window": {"0": 11, "2": 22}}))
    assert "Of 2 windows, 1 have the PLUMED input they ran and were run with" in text
    assert "| window-02__temperature-K-300 | 0.7 | 1000 | 5 ns | 22 |" in text
    assert "| window-00 | not recorded | not recorded | not recorded | 11 |" in text


def test_the_comparison_report_carries_it(tmp_path):
    from fastmdxplora.batch.compare import _umbrella_methods

    _window(tmp_path / "runs" / "window-00", 0.5, 1000)
    runs = [{"run_id": "window-00", "output_dir_relative": "runs/window-00", "phases": [
        {"name": "simulation", "produced_by": {"environment": {"plumed": "2.9.2"}}}]}]
    text = "\n".join(_umbrella_methods(tmp_path, runs, {}))
    assert text.startswith("### Methods\n") and "PLUMED 2.9.2" in text
    runs[0]["phases"] = None
    assert "PLUMED (Tribello" in "\n".join(_umbrella_methods(tmp_path, runs, {}))


def test_input_of_the_study_s_own_is_named_and_not_interpreted(tmp_path):
    root = tmp_path / "s"
    _top, simulation = _study(root)
    _ran(simulation, "UNITS LENGTH=A\nd: DISTANCE ATOMS=1,20\n"
                     "m: METAD ...\n  ARG=d SIGMA=0.5 # wide\n  HEIGHT=1 PACE=100\n... METAD\n"
                     "w: UPPER_WALLS ARG=d AT=12 KAPPA=10\nPRINT ARG=d FILE=COLVAR\n")
    text = _methods(root, {"plumed": {"enabled": True, "script": "x"}})
    assert ("by input the study supplied: `METAD` on `d` and `UPPER_WALLS` on `d`. The "
            "trajectory is not a Boltzmann ensemble. The whole input is "
            "`simulation/plumed.dat`.") in text
    assert "hill" not in text
    _ran(simulation, "d: DISTANCE ATOMS=1,20\nPRINT ARG=d FILE=COLVAR\n")
    text = _methods(root, {"plumed": {"enabled": True, "script": "x"}})
    assert "no line that applies a bias was recognised" in text and "Boltzmann" not in text
    # Text of ours, copied and edited, is the study's own all the same.
    _ran(simulation, "# Generated by FastMDXplora from a named collective variable.\n"
                     "cv: DISTANCE ATOMS=1,20\nmetad: METAD ARG=cv SIGMA=1 HEIGHT=1 PACE=1\n")
    assert "by input the study supplied: `METAD` on `cv`" in _methods(
        root, {"plumed": {"enabled": True, "script": "x"}})
    assert "PLUMED" not in _methods(root, {"plumed": {"enabled": False}}).split("**Tools")[0]


def test_an_input_that_is_not_there_is_said_not_replaced_by_the_settings(tmp_path):
    text = _methods(tmp_path, {"metadynamics": {"collective_variable": "torsion", "sigma": 0.4}})
    assert "The PLUMED input that ran (`simulation/plumed.dat`) is not in the study" in text
    assert "0.4" not in text
    # Nothing was biased where no production ran.
    text = _methods(tmp_path, {"metadynamics": {"collective_variable": "torsion"}}, production=0)
    assert "biased" not in text and "PLUMED input" not in text


def test_the_input_s_lines_are_read_as_plumed_reads_them(tmp_path):
    (tmp_path / "plumed.dat").write_text(
        "RESTART\nRMSD LABEL=r REFERENCE={/a b/x.pdb} TYPE=OPTIMAL NOPBC\n"
        "g: COM ATOMS=1-3,7 # these\nc: CONTACTMAP ...\n  ATOMS1=1,2 SWITCH1={Q R_0=0.01 BETA=50}\n"
        "  SUM\n...\nt: METAD ARG=r GRID_MIN=-pi GRID_MAX=pi\n")
    bias = bias_of(tmp_path)
    assert [(a.label, a.name) for a in bias.actions] == [
        ("", "RESTART"), ("r", "RMSD"), ("g", "COM"), ("c", "CONTACTMAP"), ("t", "METAD")]
    assert bias.by_label("r").words["REFERENCE"] == "/a b/x.pdb"
    assert bias.by_label("c").words["SWITCH1"] == "Q R_0=0.01 BETA=50" and not bias.ours
    assert bias.by_label("t").number("GRID_MIN") == pytest.approx(-np.pi)
