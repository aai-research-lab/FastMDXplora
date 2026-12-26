"""A study killed before its first piece wrote its record, then resumed: its
next piece's record says what it ran at. The report's Summary left out the
temperature, and its check of it said that no target was recorded."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

RECORDED = Path(__file__).parent / "data" / "report_traced" / "clean-tri-alanine"


def test_the_summary_and_the_check_take_it_from_the_next_piece(tmp_path) -> None:
    from fastmdxplora.report.document import _simulated_with, _study_in_one_paragraph

    study = tmp_path / "study"
    shutil.copytree(RECORDED, study)
    whole = _simulated_with(study)
    kelvin = whole["parameters"]["temperature_K"]
    assert f" at {kelvin:g} K" in _study_in_one_paragraph(study)
    assert "simulated for" in _study_in_one_paragraph(study)
    piece = study / "segment-001" / "simulation"
    piece.mkdir(parents=True)
    (study / "simulation" / "simulation_parameters.json").rename(
        piece / "simulation_parameters.json")
    said = _simulated_with(study)
    assert said["parameters"]["temperature_K"] == kelvin
    # Its length is that piece's, never said as the study's.
    assert "simulated for" not in (_study_in_one_paragraph(study) or "")
    study.joinpath("segment-001").rename(tmp_path / "elsewhere")
    study.joinpath("segment-001").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    assert _simulated_with(study) == {}
    study.joinpath("segment-001").unlink()
    (tmp_path / "elsewhere").rename(study / "segment-001")
    (piece / "simulation_parameters.json").write_text(json.dumps([]), encoding="utf-8")
    assert _simulated_with(study) == {}
