"""What a run stopped before its record held is still said, and truly.

A study stopped with a signal and carried on read "in the NPT ensemble" with
no pressure: the runner records the pressure as a run ends, and the first
piece never did. And a run started from a checkpoint without a seed was said
to draw its velocities, which are the checkpoint's.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fastmdxplora.report.methods import methods_paragraphs
from fastmdxplora.report.slides import _simulation_bullets

_ASKED = {"timestep_fs": 2.0, "integrator": "langevin_middle", "temperature_K": 300.0,
          "nvt_steps": 20, "npt_steps": 40, "production_steps": 1200,
          "barostat_frequency": 25, "random_seed": 1, "minimize": True}


def _stopped(root: Path, *, barostat: str = "isotropic", **asked) -> dict:
    """A study stopped in production and carried on in one more piece."""
    record = {"phase": "simulation", "parameters": {**_ASKED, **asked},
              "pressure_bar_used": None, "resolved": {}, "duration_ns_actual": None,
              "notes": ["Simulation failed: StudyError: Production was stopped"]}
    (root / "simulation").mkdir()
    (root / "simulation" / "simulation_parameters.json").write_text(
        json.dumps(record), encoding="utf-8")
    piece = root / "segment-001" / "simulation"
    piece.mkdir(parents=True)
    (piece / "simulation_parameters.json").write_text(json.dumps(
        {"parameters": {**_ASKED, **asked}, "pressure_bar_used": 1.0,
         "barostat": barostat, "resolved": {"ensemble": "npt"}}), encoding="utf-8")
    return record


def _said(root: Path, record: dict, **more) -> str:
    return " ".join(methods_paragraphs(root, {}, record, **more).split())


@pytest.fixture
def production(monkeypatch):
    """What the study's pieces hold: how much, and in how many."""
    from fastmdxplora.simulation import resume

    def holds(done: float, pieces: int = 1, unread: str | None = None) -> dict:
        extended = (done, pieces) if pieces > 1 else None
        monkeypatch.setattr(resume, "production_done_ns", lambda study: done)
        monkeypatch.setattr(resume, "extended_production", lambda study: extended)
        monkeypatch.setattr(resume, "production_unreadable", lambda study: unread)
        return {"extended": extended}
    return holds


@pytest.mark.parametrize("asked, bar", [
    ({}, "1.0 bar"), ({"pressure_atm": 2.0}, "2.0265 bar")])
def test_the_pressure_is_said(tmp_path, production, asked, bar):
    text = _said(tmp_path, _stopped(tmp_path, **asked), **production(0.0024, 2))
    assert f"Pressure was maintained at {bar}, with the barostat applied every 25 steps." in text
    assert "pressure, for the constant-pressure stages" not in text


def test_a_membrane_s_barostat_is_said_from_a_later_piece(tmp_path, production):
    """Past a piece that was itself killed before writing a record."""
    record = _stopped(tmp_path, barostat="membrane")
    (tmp_path / "segment-001").rename(tmp_path / "segment-002")
    (tmp_path / "segment-001" / "simulation").mkdir(parents=True)
    text = _said(tmp_path, record, **production(0.0024, 3))
    assert "a membrane barostat: x and y coupled, z independent" in text


def test_at_constant_volume_it_is_the_equilibration_s(tmp_path, production):
    text = _said(tmp_path, _stopped(tmp_path, ensemble="nvt"), **production(0.0024, 2))
    assert "Pressure was maintained at 1.0 bar during NPT equilibration" in text


def test_the_slides_say_it_too_and_the_length_of_every_piece(tmp_path, production):
    _stopped(tmp_path)
    production(0.0024, 2)
    bullets = _simulation_bullets(tmp_path)
    assert "300 K, 1 bar (NPT)" in bullets
    assert "Production: 2.4 ps, in 2 pieces" in bullets


def test_a_study_stopped_and_left_is_not_said_to_have_run_its_length(tmp_path, production):
    record = _stopped(tmp_path)
    text = _said(tmp_path, record, **production(0.002))
    assert ("Production dynamics were stopped before their end: 2 ps of the 2.4 ps "
            "planned in the NPT ensemble was run, to the last checkpoint.") in text
    assert "Pressure was maintained at 1.0 bar" in text
    assert "were run for" not in text
    assert "Production: stopped before its end, after 2 ps" in _simulation_bullets(tmp_path)


def test_the_summary_gives_what_it_kept(tmp_path, production):
    from fastmdxplora.report.document import _study_in_one_paragraph

    _stopped(tmp_path, duration_ns=0.0024)
    production(0.002)
    assert "simulated for 2 ps at 300 K before it was stopped" in _study_in_one_paragraph(tmp_path)
    production(0.0)
    said = _study_in_one_paragraph(tmp_path)
    assert "stopped before its end with no production kept" in said and "2.4" not in said


@pytest.mark.parametrize("asked", [
    {}, {"pressure_bar": 3.0}, {"pressure_atm": 2.0}, {"ensemble": "nvt"},
    {"integrator": "variable_langevin"}, {"production_steps": 0}])
def test_a_run_that_kept_no_production_is_given_no_protocol(tmp_path, production, asked):
    """Its pressure, its equilibration and its length read as what was done."""
    text = _said(tmp_path, _stopped(tmp_path, **asked), **production(0.0))
    assert "stopped before its end and kept no production" in text
    assert "pressure, for the constant-pressure stages" not in text
    for said in ("Pressure was maintained", "were run for", "energy-minimized", "Equilibration"):
        assert said not in text
    assert _simulation_bullets(tmp_path) == [
        "The simulation stopped before its end and kept no production"]


@pytest.mark.parametrize("kept, unread, said", [
    (0.0, None, "did not run to its end. It was asked for with"),
    (0.002, None, "did not run to its end. It was asked for with"),
    (0.002, "segment-001's does not read", "The simulation was asked for with")])
def test_the_settings_are_listed_as_asked_for(tmp_path, production, kept, unread, said):
    from fastmdxplora.report.context import PhaseContext
    from fastmdxplora.report.document import _methods_section

    _stopped(tmp_path)
    production(kept, unread=unread)
    text = _methods_section(tmp_path, PhaseContext(simulation_present=True))
    assert f"{said} the following parameters:" in text
    assert "Production MD was performed" not in text


def test_a_variable_step_run_is_given_by_its_own_clock(tmp_path, production, monkeypatch):
    from fastmdxplora.simulation import lengths

    _stopped(tmp_path, integrator="variable_langevin")
    production(0.0061)
    monkeypatch.setattr(lengths, "production_clock", lambda study: {"ps": 5.17})
    bullets = _simulation_bullets(tmp_path)
    assert "Production: stopped before its end, after 5.17 ps" in bullets
    assert "variable_langevin integrator, which chose its own step" in bullets


def test_a_study_whose_config_does_not_read_has_no_length(tmp_path, production):
    record = _stopped(tmp_path)
    text = _said(tmp_path, record, **production(0.002, unread="segment-001's does not read"))
    assert "How long production ran in the NPT ensemble is not known" in text and "were run for" not in text
    assert "stopped before" not in text and "Pressure was maintained" not in text
    assert "Production: its length is not known" in _simulation_bullets(tmp_path)


def test_a_run_stopped_at_its_last_step_keeps_its_pressure(tmp_path, production):
    record = {**_stopped(tmp_path), "duration_ns_actual": 0.0024,
              "notes": ["Stopped when asked at its last step: "]}
    text = _said(tmp_path, record, **production(0.0024))
    assert "were run for 2.4 ps" in text and "Pressure was maintained at 1.0 bar" in text


def test_a_record_from_before_pressures_were_recorded_says_none(tmp_path):
    from fastmdxplora.simulation.ensembles import pressure_held

    assert pressure_held({"parameters": {"npt_steps": 200}}, production_began=True) is None
    assert "Pressure was maintained" not in _said(tmp_path, {"parameters": _ASKED})


@pytest.mark.parametrize("minimize, drawn", [(False, False), (True, True)])
def test_velocities_from_a_checkpoint_are_not_said_drawn(tmp_path, minimize, drawn):
    from fastmdxplora.simulation.ensembles import started_from_its_checkpoint_s_velocities

    record = {"parameters": {**_ASKED, "random_seed": None, "minimize": minimize,
                             "resume_from": "/elsewhere/first/simulation/checkpoint.chk"},
              "pressure_bar_used": 1.0, "resolved": {"ensemble": "npt"}}
    text = _said(tmp_path, record)
    assert ("so velocities differ between runs" in text) is drawn
    assert ("the starting velocities are the checkpoint's" in text) is not drawn
    assert started_from_its_checkpoint_s_velocities(record) is not drawn
