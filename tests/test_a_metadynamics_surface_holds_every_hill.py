"""A metadynamics surface is made of every hill the run deposited.

PLUMED held its last 4 kB of hills until the run let go of it, and the
surface was summed before that, in every run: 105 hills of 133, and "holds
no hills" for a run of four.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fastmdxplora.simulation.metad_surface import hills_deposited, hills_left_out
from fastmdxplora.simulation.pipeline import _write_metadynamics_surface


def _run(folder: Path, written: int, *, steps: int = 20_000, pace: int = 500,
         same: bool = False) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plumed.dat").write_text(
        f"cv: TORSION ATOMS=1,2,3,4\nmetad: METAD ARG=cv SIGMA=0.3 HEIGHT=1 PACE={pace} "
        f"BIASFACTOR=10 TEMP=300 FILE=HILLS\nPRINT ARG=cv STRIDE=100 FILE=COLVAR\n")
    (folder / "HILLS").write_text("#! FIELDS time cv sigma_cv height biasf\n" + "".join(
        f" {i} {0.5 if same else 0.05 * i} 0.3 1.0 10\n" for i in range(1, written + 1)))
    (folder / "checkpoint.chk").write_bytes(b"state")
    (folder / "checkpoint.chk.json").write_text(json.dumps(
        {"stage": "production", "step": steps, "finished": True}))
    return folder


@pytest.mark.parametrize("pair", [False, True])
def test_the_script_writes_each_hill_as_it_is_deposited(pair):
    md_top = pytest.importorskip("mdtraj")
    chain = md_top.Topology()
    strand = chain.add_chain()
    for _ in range(6):
        chain.add_atom("CA", md_top.element.carbon, chain.add_residue("ALA", strand))
    from fastmdxplora.simulation import metadynamics as md

    spec = {"collective_variable": "radius_of_gyration", "selection": "all", "sigma": 0.02,
            "pace_steps": 250}
    plan = md.plan_from_config(spec, chain)
    script = (md.build_plumed_script_pair(md.MetadynamicsPair(plan, plan)) if pair
              else md.build_plumed_script(plan))
    lines = [line for line in script.splitlines() if line.strip()]
    assert lines[-1] == "FLUSH STRIDE=250", "after the hill of its step"
    assert any("PACE=250 " in line for line in lines)


def test_the_record_gives_the_hills_deposited(tmp_path, caplog):
    folder = _run(tmp_path / "simulation", 40)
    assert hills_deposited(folder) == 40
    _write_metadynamics_surface(folder, None)
    record = json.loads((folder / "metadynamics_surface.json").read_text())
    assert record["hills_deposited"] == 40 and "hills_lost" not in record
    assert record["evidence"]["hills"] == 40
    assert hills_left_out(folder / "metadynamics_surface.json") is None


@pytest.mark.parametrize("written", [30, 0])
def test_hills_that_are_missing_are_said(tmp_path, written):
    folder = _run(tmp_path / "simulation", written)
    _write_metadynamics_surface(folder, None)
    where = folder / "metadynamics_surface.json"
    record = json.loads(where.read_text())
    # The one due at the last step itself may never have been deposited.
    assert record["hills_deposited"] == 39 and record["hills_lost"] == 39 - written
    said = hills_left_out(where) or record["refused"]
    assert (f"from {written} of the 39 hills" if written else "any of its 39 hills") in said
    assert ("before PLUMED had written any" in str(record["refused"])) is (written == 0)


@pytest.mark.parametrize("steps, due", [(20_000, 39), (20_001, 40), (499, 0), (500, 0), (0, 0)])
def test_the_hill_of_the_last_step_is_not_asked_for(tmp_path, steps, due):
    """With no energy asked for after the last step, PLUMED deposits none."""
    folder = _run(tmp_path / "simulation", due, steps=steps)
    assert hills_deposited(folder) == due
    _write_metadynamics_surface(folder, None)
    assert "hills_lost" not in json.loads((folder / "metadynamics_surface.json").read_text())


def test_hills_all_at_one_place_are_not_said_missing(tmp_path):
    folder = _run(tmp_path / "simulation", 40, same=True)
    _write_metadynamics_surface(folder, None)
    record = json.loads((folder / "metadynamics_surface.json").read_text())
    assert "explored nothing" in record["refused"] and "hills_lost" not in record


@pytest.mark.parametrize("missing", ["plumed.dat", "checkpoint.chk.json"])
def test_nothing_is_said_where_it_cannot_be_counted(tmp_path, missing):
    folder = _run(tmp_path / "simulation", 30)
    (folder / missing).unlink()
    assert hills_deposited(folder) is None
    _write_metadynamics_surface(folder, None)
    record = json.loads((folder / "metadynamics_surface.json").read_text())
    assert "hills_deposited" not in record and "hills_lost" not in record


@pytest.mark.parametrize("summed", [28, 0])
def test_a_surface_of_an_earlier_version_says_what_it_left_out(tmp_path, summed):
    """Read by its analysis and its report, and not made again."""
    from fastmdxplora.analysis.metad_surface import MetadynamicsSurface

    folder = _run(tmp_path / "simulation", summed)
    (folder / "checkpoint.chk.json").unlink()
    _write_metadynamics_surface(folder, None)
    _run(folder, 40)
    where = folder / "metadynamics_surface.json"
    before = where.read_bytes()
    said = hills_left_out(where)
    assert (f"from {summed} of the 40 hills in HILLS" if summed else
            "any of the 40 hills now in HILLS") in said
    analysis = MetadynamicsSurface(output_dir=tmp_path / "analysis")
    if not summed:
        with pytest.raises(Exception, match="any of the 40 hills now in HILLS"):
            analysis.compute(None)
    else:
        analysis.save_data(analysis.compute(None), tmp_path / "surface.dat")
        assert said in (tmp_path / "surface.dat").read_text()
    assert where.read_bytes() == before


def test_the_report_says_it_where_the_analysis_failed(tmp_path):
    from fastmdxplora.report.document import _results_section

    folder = _run(tmp_path / "simulation", 0)
    (folder / "checkpoint.chk.json").unlink()
    _write_metadynamics_surface(folder, None)
    _run(folder, 40)
    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "analysis_manifest.json").write_text(json.dumps({
        "plan": ["metad_surface"], "results": {
            "metad_surface": {"status": "error", "message": "HILLS holds no hills."}}}))
    said = _results_section(tmp_path)
    assert "any of the 40 hills now in HILLS" in said


def test_a_record_of_anything_else_says_nothing(tmp_path):
    where = tmp_path / "metadynamics_surface.json"
    assert hills_left_out(where) is None
    for text in ("[]", "{}", "not json", '{"evidence": {"hills": "many"}}',
                 '{"evidence": {"hills": Infinity}}'):
        where.write_text(text)
        assert hills_left_out(where) is None
