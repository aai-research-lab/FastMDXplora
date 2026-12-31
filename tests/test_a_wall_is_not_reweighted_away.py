"""The weights undo the hills, and not a wall or a funnel: averages of a run one
held are of the system as it was held, and were headed "equilibrium"."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_reweighted_averages import _write_run  # noqa: E402

from fastmdxplora.analysis.reweighted_averages import walls_that_held, weights_for_run  # noqa: E402
from fastmdxplora.report.reweighted import reweighted_line, reweighted_section  # noqa: E402

TIMES = np.arange(1.0, 201.0)


def _provenance(tmp_path, script: str) -> dict:
    analysis = _write_run(tmp_path)
    (tmp_path / "simulation" / "plumed.dat").write_text(script, encoding="utf-8")
    weights, provenance = weights_for_run(analysis, TIMES)
    assert weights is not None
    return provenance


def _said(root, provenance) -> tuple[str, str]:
    record = {"applies": True, "converged": True, "n_frames": 200, "effective_sample_size": 120.0,
              "provenance": provenance, "quantities": [{
                  "analysis": "rg", "label": "Rg (nm)", "raw_mean": 1.0, "raw_std": 0.1,
                  "reweighted_mean": 1.1, "reweighted_std": 0.1, "shift_percent": 10.0}]}
    return reweighted_section(root, record), reweighted_line(record, "rg", root)


def test_the_frames_past_a_wall_are_counted_and_said(tmp_path) -> None:
    made = _provenance(tmp_path, "cv: DISTANCE ATOMS=1,2\n"
                       "uwall: UPPER_WALLS ARG=cv AT=0.9 KAPPA=1000\n"
                       "lwall: LOWER_WALLS ARG=cv AT=-2 KAPPA=1000\n")
    past = int(np.count_nonzero(np.sin(TIMES / 7.0) > 0.9))
    assert past > 10
    assert made["walls"] == [
        {"side": "upper", "along": "cv", "at": 0.9, "frames_past": past},
        {"side": "lower", "along": "cv", "at": -2.0, "frames_past": 0}]
    section, line = _said(tmp_path, made)
    assert f"**{past} of the 200 frames were above the wall at 0.9 nm on `cv`, and" in section
    assert "Reweighted (as held)" in section and "equilibrium" not in section
    assert "-2" not in section and "unbiased average" not in section
    assert "the average of the system as it was held (see the table)" in line


@pytest.mark.parametrize("script", [
    "cv: DISTANCE ATOMS=1,2\n",
    "cv: DISTANCE ATOMS=1,2\nuwall: UPPER_WALLS ARG=cv AT=5 KAPPA=1000\n"])
def test_a_wall_no_frame_was_past_changes_nothing(tmp_path, script) -> None:
    section, line = _said(tmp_path, _provenance(tmp_path, script))
    assert "Reweighted (equilibrium)" in section and "wall" not in section
    assert ", the equilibrium average, recovered" in line


def test_a_funnel_is_said_with_no_count(tmp_path) -> None:
    made = _provenance(tmp_path, "cv: DISTANCE ATOMS=1,2\n"
                       "funnel: UPPER_WALLS ARG=outside AT=0 KAPPA=1000\n")
    section, _line = _said(tmp_path, made)
    assert "**A funnel held the ligand, and the weights" in section


def test_a_record_that_counted_none_is_read_from_the_script(tmp_path) -> None:
    made = _provenance(tmp_path, "uwall: UPPER_WALLS ARG=cv AT=0.9 KAPPA=1000\n")
    del made["walls"]
    section, _line = _said(tmp_path, made)
    assert "**This run had a wall, and the weights" in section


def test_a_torsion_s_wall_is_measured_the_short_way_round(tmp_path) -> None:
    (tmp_path / "plumed.dat").write_text("uwall: UPPER_WALLS ARG=cv AT=3.0 KAPPA=100\n")
    values = np.array([2.9, 3.1, -3.1, -2.9, 0.0])
    # -3.1 and -2.9 are past 3.0 by 0.18 and 0.38 rad; 0.0 is the other way.
    found = walls_that_held(tmp_path, values, ["cv"], (True,))
    assert found[0]["frames_past"] == 3


@pytest.mark.parametrize("script, at, past", [
    # PLUMED's own forms, each run in its driver by a reviewer.
    ("w: UPPER_WALLS ARG=cv AT=1 OFFSET=0.2 KAPPA=100\n", 0.8, 3),
    ("w: LOWER_WALLS ARG=cv AT=1 OFFSET=0.2 KAPPA=100\n", 1.2, 4),
    ("w: UPPER_WALLS ...\n  ARG=cv\n  AT=1 # nm\n  KAPPA=100\n... UPPER_WALLS\n", 1.0, 2),
    ("UPPER_WALLS ARG={cv} AT={1} KAPPA=100 LABEL=w\n", 1.0, 2),
    ("w: UPPER_WALLS ARG=cv AT=pi/2 KAPPA=100\n", None, None),
    ("w: UPPER_WALLS ARG=cv AT=e KAPPA=100\n", None, None),
    ("w: UPPER_WALLS ARG=d.x AT=1 KAPPA=100\n", None, None),
    ("# w: UPPER_WALLS ARG=cv AT=1 KAPPA=100\n", "none", None)])
def test_a_wall_written_by_hand_is_read_as_plumed_reads_it(tmp_path, script, at, past) -> None:
    (tmp_path / "plumed.dat").write_text(script)
    values = np.array([0.5, 0.75, 0.95, 1.1, 1.3])
    found = walls_that_held(tmp_path, values, ["cv"], (False,))
    if at == "none":
        assert found == []
        return
    assert len(found) == 1
    assert (found[0]["at"], found[0]["frames_past"]) == (at, past)


def test_the_variable_and_its_unit_are_named(tmp_path) -> None:
    record = {"walls": [{"side": "upper", "along": "cv", "at": 1.0, "frames_past": 36,
                         "variable": "ligand_rmsd", "unit": "nm"}]}
    section, _line = _said(tmp_path, record)
    assert "**36 of the 200 frames were above the wall at 1 nm on `ligand_rmsd`, and" in section
