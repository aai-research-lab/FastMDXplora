"""A record says what ran, and so does a comparison of runs.

A study started from a checkpoint lost it from its `resolved_config.yml` when
its report was written again, so a rerun of that config started another run.
And a study two of whose four runs failed was said to compare "2 successful
runs over `platform` (2 values)", with neither failure named.
"""

from __future__ import annotations

import json

import pytest
import yaml

from fastmdxplora.batch.compare import _completed, _not_compared, _values_said
from fastmdxplora.config.generate import _as_they_ran


def _study(root, simulation, system=None):
    (root / "simulation").mkdir()
    (root / "simulation" / "simulation_parameters.json").write_text(json.dumps(
        {"parameters": {"temperature_K": 310.0, **simulation}}), encoding="utf-8")
    (root / "resolved_config.yml").write_text(yaml.safe_dump({
        "systems": [{"id": "a", "system": "a.pdb",
                     **({"simulation": system} if system else {})}],
        "simulation": {"temperature_K": 310.0, **simulation}}), encoding="utf-8")


def _written_again(root):
    return _as_they_ran({"plan": ["report"], "options": {"report": {}},
                         "systems": [{"id": "a", "system": "a.pdb"}]}, root)


@pytest.mark.parametrize("name", ["simulation/checkpoint.chk", "restart.cpt", "saved.CHK"])
def test_a_checkpoint_stays_in_the_record(tmp_path, name):
    began = {"resume_from": f"/elsewhere/first/{name}",
             "resume_unsealed": True}
    _study(tmp_path, began)
    simulation = _written_again(tmp_path)["options"]["simulation"]
    assert {key: simulation.get(key) for key in began} == began
    assert simulation["temperature_K"] == 310.0


def test_so_does_one_system_s_own(tmp_path):
    _study(tmp_path, {}, system={"resume_from": "/elsewhere/first/simulation/checkpoint.chk"})
    system = _written_again(tmp_path)["systems"][0]
    assert system["simulation"]["resume_from"].endswith("checkpoint.chk")


def test_a_checkpoint_without_an_extension_does_too(tmp_path):
    (tmp_path / "restart").write_bytes(b"")
    _study(tmp_path, {"resume_from": str(tmp_path / "restart")})
    assert _written_again(tmp_path)["options"]["simulation"]["resume_from"].endswith("restart")


@pytest.mark.parametrize("carried_on", [
    {"resume_from": "../old"}, {"resume_from": "../old/checkpoint.chk", "extra_ns": 5}])
def test_a_study_carried_on_in_place_is_not_carried_on_again(tmp_path, carried_on):
    _study(tmp_path, carried_on)
    simulation = _written_again(tmp_path)["options"]["simulation"]
    assert not simulation.get("resume_from") and not simulation.get("extra_ns")


def _run(run_id, platform, status="ok"):
    return {"run_id": run_id, "status": status, "sweep_values": {"simulation.platform": platform}}


def test_the_values_compared_are_the_runs_own():
    runs = [_run("a", "CPU"), _run("b", "CPU")]
    assert _values_said("simulation.platform", ["CPU", "CUDA"], runs) == "1 of the 2 values swept"
    assert _values_said("simulation.platform", ["CPU"], runs) == "1 value"


def test_the_runs_that_failed_are_named():
    manifest = {"runs": [_run("a", "CPU"), _run("b", "CUDA", "error"), _run("c", "CUDA", "error")]}
    assert _not_compared(manifest, manifest["runs"][:1]) == [
        "", "**2 runs did not complete and are not compared:** `b`, `c`."]
    assert _not_compared(manifest, manifest["runs"][:2]) == [
        "", "**1 run did not complete and is not compared:** `c`."]
    assert _not_compared(manifest, manifest["runs"]) == []


_ENDED = {"duration_ns_actual": 0.1, "notes": []}
_FAILED = {"duration_ns_actual": None, "notes": ["Simulation failed: no CUDA"]}


@pytest.mark.parametrize("record, phases, analyzed, completed", [
    (_ENDED, {"simulation": "ok", "report": "error"}, True, True),
    (None, {"analysis": "ok"}, True, True),  # Trajectories it was given.
    (_FAILED, {}, True, False),
    (None, {"setup": "error"}, False, False),
    (None, {"simulation": "error", "report": "ok"}, False, False),  # In equilibration.
    (_FAILED, {"simulation": "error"}, True, False),  # Resumed, and stopped again.
    (None, {"report": "ok"}, False, False),  # Killed, or never begun.
    (_ENDED, {"report": "ok"}, False, False)])  # Stopped before its analysis.
def test_a_report_written_again_makes_no_run_complete(
        tmp_path, record, phases, analyzed, completed):
    """It leaves "ok" in the study's record for a run that did not end: the
    report was written."""
    folder = tmp_path / "runs" / "a"
    (folder / "simulation").mkdir(parents=True)
    if analyzed:
        (folder / "analysis" / "rmsd").mkdir(parents=True)
    if record is not None:
        (folder / "simulation" / "simulation_parameters.json").write_text(
            json.dumps({"parameters": {}, **record}), encoding="utf-8")
    (folder / "manifest.json").write_text(json.dumps({"phases": [
        {"name": name, "status": status} for name, status in phases.items()]}), encoding="utf-8")
    run = {**_run("a", "CPU"), "output_dir": "runs/a"}
    assert _completed(tmp_path, run) is completed


@pytest.mark.parametrize("slope, noise, passed", [
    (0.0, 1.0, True), (3000.0, 1.0, False), (0.0, 4000.0, None)])
def test_a_slope_over_the_limit_is_never_passed(slope, noise, passed):
    """Per atom, of 100: 0 and 30 kJ/mol per ns, then noise that fits a
    slope over the limit of 1 and well within its error."""
    import numpy as np

    from fastmdxplora.report.convergence import assess_run

    times = np.linspace(0.0, 0.1, 40)
    energies = -1e5 + slope * times + noise * np.random.default_rng(3).normal(size=40)
    check = next(c for c in assess_run({"potential_energy": energies.tolist()},
                                       duration_ns=0.1, n_atoms=100)["checks"]
                 if c["check"] == "energy")
    assert check["passed"] is passed, check["detail"]
    assert ("too short to say" in check["detail"]) is (passed is None)
