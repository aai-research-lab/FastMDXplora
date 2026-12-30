"""A surface made by an earlier version is summed again from its run's HILLS
when the study is analysed, so that a report holds one reading of the hills."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from fastmdxplora.simulation import metad_surface as ms


def _run(tmp_path: Path, *, hills: int = 120, summed: int | None = None, old: bool = True,
         dims: int = 1) -> Path:
    """A run whose surface was summed without PLUMED's cutoff, or from the
    first ``summed`` of its hills, as 2.6.1 made it."""
    held = tmp_path / "study" / "simulation"
    held.mkdir(parents=True)
    rng = np.random.default_rng(1)
    at = np.cumsum(rng.normal(0, 0.25, (hills, dims)), axis=0) % 4.0
    names = [f"cv{i}" for i in range(dims)]

    def write(rows: int, kernel: bool) -> None:
        head = ("#! FIELDS time " + " ".join(names) + " "
                + " ".join(f"sigma_{n}" for n in names) + " height biasf\n")
        said = "#! SET multivariate false\n#! SET kerneltype stretched-gaussian\n"
        (held / "HILLS").write_text(head + (said if kernel else "") + "".join(
            f"{t + 1}.0 " + " ".join(f"{v:.5f}" for v in at[t]) + " 0.2" * dims
            + f" {1.3333 * 0.985 ** t:.6f} 10\n" for t in range(rows)))

    (held / "COLVAR").write_text(
        "#! FIELDS time " + " ".join(names) + " m.bias\n" + "".join(
            f"{t + 1}.0 " + " ".join(f"{v:.5f}" for v in at[t]) + " 0.0\n" for t in range(hills)))
    write(summed or hills, kernel=not old)
    record = ms.surface_record(held)
    if old:
        record["evidence"].pop("hill_kernel")
    (held / "metadynamics_surface.json").write_text(json.dumps(record))
    write(hills, kernel=True)
    return held.parent


@pytest.mark.parametrize("dims", [1, 2])
def test_it_is_summed_again_and_the_run_s_own_is_left(tmp_path, dims) -> None:
    study = _run(tmp_path, dims=dims)
    made = (study / "simulation" / "metadynamics_surface.json").read_bytes()
    assert "is of an earlier version" in ms.surface_note(study)
    said = ms.sum_surface_again(study)
    assert "summed again from the run's HILLS" in said and "whole Gaussian" in said
    assert "of its lowest point the surface moved by" in said
    again = ms.run_surface_file(study)
    assert again == study / "analysis" / ms.SUMMED_AGAIN
    record = json.loads(again.read_text())
    assert record["evidence"]["hill_kernel"]["summed_as"] == "stretched-gaussian"
    assert record["free_energy_kjmol"] == ms.surface_record(
        study / "simulation")["free_energy_kjmol"]
    assert (study / "simulation" / "metadynamics_surface.json").read_bytes() == made
    assert ms.surface_note(study) == said


def test_hills_written_after_it_are_summed_too(tmp_path) -> None:
    study = _run(tmp_path, summed=90, old=False)
    said = ms.sum_surface_again(study)
    assert "It was made from 90 of the 120 hills in HILLS." in said
    assert "Its highest point was" in said and "still in `simulation/metadynamics_surface.json`" in said
    assert json.loads(ms.run_surface_file(study).read_text())["evidence"]["hills"] == 120
    assert "sum_hills" not in ms.surface_note(study)


def test_one_that_is_this_version_s_stands(tmp_path) -> None:
    study = _run(tmp_path, old=False)
    assert ms.sum_surface_again(study) is None and ms.surface_note(study) is None
    assert not (study / "analysis" / ms.SUMMED_AGAIN).exists()


def test_without_its_hills_it_stands_as_it_was_made(tmp_path) -> None:
    study = _run(tmp_path)
    (study / "simulation" / "HILLS").unlink()
    assert ms.sum_surface_again(study) is None
    assert ms.run_surface_file(study) == study / "simulation" / "metadynamics_surface.json"


def test_a_run_that_had_made_none_has_one_and_no_nan(tmp_path) -> None:
    study = _run(tmp_path)
    held = study / "simulation" / "metadynamics_surface.json"
    held.write_text(json.dumps({"refused": "HILLS holds no hills", "provisional": True,
                                "evidence": None, "free_energy_kjmol": None, "dimensions": 1}))
    said = ms.sum_surface_again(study)
    assert "The run ended with no surface, as none of its 120 hills had been written yet." in said
    assert "nan" not in said.lower() and "highest" not in said
    text = (study / "analysis" / ms.SUMMED_AGAIN).read_text()
    assert "NaN" not in text


def test_another_record_of_the_run_leaves_the_summed_one_behind(tmp_path) -> None:
    """The one summed again stands for the record it was made of, and no other."""
    study = _run(tmp_path)
    ms.sum_surface_again(study)
    held = study / "simulation" / "metadynamics_surface.json"
    held.write_text(held.read_text() + "\n")
    assert ms.run_surface_file(study) == held


def test_a_colvar_cut_inside_a_number_stops_nothing(tmp_path) -> None:
    study = _run(tmp_path)
    with (study / "simulation" / "COLVAR").open("a") as held:
        held.write("121.0 -")
    assert "summed again" in ms.sum_surface_again(study)


def test_a_failure_to_sum_it_leaves_the_analyses(tmp_path, monkeypatch) -> None:
    from fastmdxplora.analysis.orchestrator import AnalysisOrchestrator

    def fails(*_args, **_kwargs):
        raise PermissionError("read only")

    orchestrator = AnalysisOrchestrator.__new__(AnalysisOrchestrator)
    orchestrator.output_dir = _run(tmp_path) / "analysis"
    monkeypatch.setattr(ms, "surface_record", fails)
    orchestrator._sum_an_older_surface_again()


def test_the_methods_say_an_older_one_is_old_where_it_is_not_analysed(tmp_path) -> None:
    from fastmdxplora.report.biasing import surface_said

    study = _run(tmp_path, summed=90)
    said = surface_said(study / "simulation")
    assert "the 90 hills" in said and "It is of an earlier version." in said
    assert "Averages reweighted by that version take whole Gaussians" in said
    ms.sum_surface_again(study)
    said = surface_said(study / "simulation")
    assert "the 120 hills" in said and "surface was summed again" in said and "kJ/mol" in said


def test_the_analysis_and_the_report_hold_the_same_surface(tmp_path) -> None:
    md = pytest.importorskip("mdtraj")
    from fastmdxplora.analysis.orchestrator import AnalysisOrchestrator
    from fastmdxplora.report.biasing import surface_said

    study = _run(tmp_path)
    top = md.Topology()
    residue = top.add_residue("ALA", top.add_chain())
    for name in ("N", "CA", "C"):
        top.add_atom(name, md.element.carbon, residue)
    held = study / "simulation"
    traj = md.Trajectory(np.random.default_rng(0).normal(0, 0.1, (20, 3, 3)), top)
    traj[0].save_pdb(str(held / "topology.pdb"))
    traj.save_dcd(str(held / "production.dcd"))
    orchestrator = AnalysisOrchestrator(
        trajectory=str(held / "production.dcd"), topology=str(held / "topology.pdb"),
        output_dir=str(study / "analysis"))
    orchestrator.run(include=["rg"])
    # Whatever is analysed: the averages beside it are reweighted.
    assert (study / "analysis" / ms.SUMMED_AGAIN).is_file()
    results = orchestrator.run(include=["metad_surface"])
    assert results["metad_surface"].status == "ok"
    summed = json.loads((study / "analysis" / ms.SUMMED_AGAIN).read_text())
    written = next((study / "analysis" / "metad_surface").glob("*.dat"))
    table = np.loadtxt(written)
    assert np.allclose(table[:, 1], summed["free_energy_kjmol"], atol=1e-3)
    assert "the 120 hills" in surface_said(held)
