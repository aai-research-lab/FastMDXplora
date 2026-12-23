"""Alchemical free energy: the schedule's rules, the restraint's correction,
two legs combined, the record read, and a water decoupled from water."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

pytest.importorskip("openmmtools")


def test_a_stiff_restraint_confines_to_its_sphere():
    from fastmdxplora.simulation.alchemical import (KB, STANDARD_VOLUME_NM3,
                                                     restraint_free_energy)

    kt = KB * 300.0
    sphere = 4 / 3 * math.pi * 0.5 ** 3
    assert restraint_free_energy(0.5, 1e8, 300.0) == pytest.approx(
        -kt * math.log(sphere / STANDARD_VOLUME_NM3), abs=0.01)
    # A softer wall lets the ligand further out: a larger volume, a lower cost.
    assert restraint_free_energy(0.5, 100.0, 300.0) < restraint_free_energy(0.5, 1e8, 300.0)
    # 1 M is one molecule in 1.66 nm^3.
    assert STANDARD_VOLUME_NM3 == pytest.approx(1.6605, abs=1e-4)


@pytest.mark.parametrize("block, said", [
    ({"lambda_electrostatics": [1, 0], "lambda_sterics": [1, 0.5, 0]}, "as long as each other"),
    ({"lambda_electrostatics": [1, 0.5, 0], "lambda_sterics": [1, 0.5, 0]}, "turn the charges off first"),
    ({"lambda_electrostatics": [0.5, 0], "lambda_sterics": [1, 0]}, "both lambdas 1"),
    ({"restraint": {"radius_nm": 0.5}}, "with `receptor`"),
    ({"windows": 12}, "has no setting windows"),
])
def test_schedules_that_cannot_be_run_are_refused(block, said):
    from fastmdxplora.config.loader import ConfigError
    from fastmdxplora.simulation.alchemical import plan_from_block

    with pytest.raises(ConfigError, match=said):
        plan_from_block(block, "LIG")


def test_the_group_is_the_ligand_unless_named():
    from fastmdxplora.simulation.alchemical import plan_from_block

    plan = plan_from_block({}, "LIG")
    assert plan.group == "resname LIG" and len(plan.sterics) == 16
    assert plan_from_block({"group": "resid 3"}, "LIG").group == "resid 3"


def test_alchemical_beside_replica_exchange_is_refused():
    from fastmdxplora.config.loader import ConfigError, _check_alchemical

    with pytest.raises(ConfigError, match="cannot be run with replica_exchange"):
        _check_alchemical({"alchemical": {}, "replica_exchange": {}})


def test_two_legs_make_a_binding_free_energy():
    from fastmdxplora.refusals import StudyError
    from fastmdxplora.simulation.alchemical import binding_free_energy

    complex_leg = {"dG_decouple_kj_per_mol": 60.0, "uncertainty_kj_per_mol": 0.3,
                   "restraint": {"dG_restraint_kj_per_mol": 7.0}}
    solvent_leg = {"dG_decouple_kj_per_mol": 25.0, "uncertainty_kj_per_mol": 0.4}
    found = binding_free_energy(complex_leg, solvent_leg)
    assert found["dG_bind_kj_per_mol"] == pytest.approx(25.0 - 60.0 - 7.0)
    assert found["uncertainty_kj_per_mol"] == pytest.approx(0.5)
    with pytest.raises(StudyError, match="without a restraint"):
        binding_free_energy({"dG_decouple_kj_per_mol": 60.0, "uncertainty_kj_per_mol": 0.3},
                            solvent_leg)


def test_an_alchemical_run_is_not_split():
    from fastmdxplora.simulation.resume import segmentability

    verdict = segmentability({"simulation": {"alchemical": {}}})
    assert verdict.allowed is False and verdict.method == "alchemical"


def test_the_analysis_reads_the_record_and_says_where_overlap_is_thin(tmp_path):
    from fastmdxplora.analysis.alchemical_free_energy import AlchemicalFreeEnergy

    (tmp_path / "simulation").mkdir()
    (tmp_path / "simulation" / "alchemical.json").write_text(json.dumps({
        "group": "resid 0", "dG_decouple_kj_per_mol": 25.1, "uncertainty_kj_per_mol": 0.6,
        "neighbour_overlap": [0.2, 0.01], "thin_overlap": "Neighbouring states 1-2 ..."}))
    analysis = AlchemicalFreeEnergy(output_dir=tmp_path / "analysis")
    result = analysis.run(None)
    assert result.status == "ok", result.message
    assert result.data["overlap"].tolist() == [0.2, 0.01]
    assert analysis.findings["free_energy"]["dG_decouple_kj_per_mol"] == 25.1
    assert "thin_overlap" in analysis.findings


def test_plumed_turned_off_is_not_a_bias():
    from fastmdxplora.config.loader import _check_alchemical

    _check_alchemical({"alchemical": {}, "plumed": {"enabled": False}})


@pytest.mark.parametrize("other", [
    {"metadynamics": {}}, {"integrator": "variable_langevin"}, {"restrain_production": True},
    {"resume_from": "checkpoint.chk"}, {"stop_when": {"observable": "rg"}},
])
def test_settings_the_sampler_cannot_carry_are_refused(other):
    from fastmdxplora.config.loader import ConfigError, _check_alchemical

    with pytest.raises(ConfigError):
        _check_alchemical({"alchemical": {}, **other})


def test_the_cost_counts_every_state_and_its_equilibration():
    from fastmdxplora.cost import total_steps

    settings = {"production_steps": 100, "nvt_steps": 30, "npt_steps": 40,
                "alchemical": {"lambda_electrostatics": [1, 0, 0], "lambda_sterics": [1, 1, 0],
                               "exchange_interval_steps": 20, "equilibration_iterations": 2}}
    assert total_steps(settings) == 70 + 3 * (100 + 40)
    assert total_steps({**settings, "production_steps": 0}) == 70


def test_an_alchemical_run_s_frames_are_not_read_as_motion(tmp_path):
    """The coupled state's frames are swapped between replicas, as replica
    exchange's are, so nothing is measured from one to the next."""
    md = pytest.importorskip("mdtraj")
    from fastmdxplora.analysis import AnalysisOrchestrator

    topology = md.Topology()
    chain = topology.add_chain()
    for i in range(4):
        topology.add_atom("CA", md.element.carbon,
                          topology.add_residue("ALA", chain, resSeq=i + 1))
    xyz = np.random.default_rng(1).normal(size=(40, 4, 3)).astype(np.float32)
    simulation = tmp_path / "simulation"
    simulation.mkdir()
    (simulation / "alchemical.json").write_text("{}")
    md.Trajectory(xyz, topology, time=np.arange(40)).save_hdf5(str(simulation / "production.h5"))
    results = AnalysisOrchestrator(simulation / "production.h5",
                                   output_dir=tmp_path / "analysis").run(include=["rg", "diffusion"])
    assert results["rg"].status == "ok", results["rg"].message
    assert results["diffusion"].status == "skipped"
    assert "continuous trajectory" in results["diffusion"].message


@pytest.mark.slow
@pytest.mark.parametrize("pressure, restraint", [
    (None, None), (1.0, {"receptor": "resid 1", "radius_nm": 1.5})])
def test_a_short_leg_keeps_its_ensemble_and_leaves_a_snapshot_that_loads(
        tmp_path, pressure, restraint):
    """One water decoupled from a small box: too short to believe, long
    enough to show what is written. At constant pressure the box moves,
    though the prepared system has no barostat of its own."""
    openmm = pytest.importorskip("openmm")
    import mdtraj as md
    from openmm import app, unit
    from openmmtools import testsystems

    from fastmdxplora.simulation.alchemical import run_alchemical

    box = testsystems.WaterBox(box_edge=2.1 * unit.nanometer, cutoff=0.9 * unit.nanometer)
    context = openmm.Context(box.system, openmm.VerletIntegrator(0.001))
    context.setPositions(box.positions)
    (tmp_path / "system.xml").write_text(openmm.XmlSerializer.serialize(box.system))
    (tmp_path / "state.xml").write_text(
        openmm.XmlSerializer.serialize(context.getState(getPositions=True)))
    with open(tmp_path / "topology.pdb", "w") as handle:
        app.PDBFile.writeFile(box.topology, box.positions, handle)
    out = tmp_path / "run"
    done = run_alchemical(
        system_xml=tmp_path / "system.xml", state_xml=tmp_path / "state.xml",
        topology_pdb=tmp_path / "topology.pdb", output_dir=out, ligand_resname=None,
        block={"group": "resid 0", "lambda_electrostatics": [1, 0, 0],
               "lambda_sterics": [1, 1, 0], "exchange_interval_steps": 25,
               "equilibration_iterations": 1, "restraint": restraint},
        temperature_K=300.0, timestep_fs=2.0, friction_per_ps=1.0, production_steps=500,
        pressure_bar=pressure, save_selection="all", platform="CPU", random_seed=3)

    record = json.loads((out / "alchemical.json").read_text())
    assert record["ensemble"] == ("nvt" if pressure is None else "npt")
    assert record["platform"] == "CPU" and len(record["neighbour_overlap"]) == 2
    assert np.isfinite(record["dG_decouple_kj_per_mol"])
    assert ("restraint" in record) == (restraint is not None)
    energy = np.loadtxt(out / "energy.csv", delimiter=",", skiprows=1)
    assert len(energy) == 20 and np.all(np.isfinite(energy))
    assert (np.ptp(energy[:, 2]) > 1e-6) == (pressure is not None)
    # The snapshot is the coupled system's last frame, and carries none of the
    # lambdas or the restraint, so the prepared system takes it as it is.
    final = openmm.XmlSerializer.deserialize(done["final_state"].read_text())
    frames = md.load(str(done["trajectory"]), top=str(done["topology"]))
    xyz = final.getPositions(asNumpy=True).value_in_unit(unit.nanometer)
    assert frames.xyz[-1] == pytest.approx(xyz, abs=1e-5)
    assert not [name for name in final.getParameters() if "lambda" in name or name == "k_wall"]
