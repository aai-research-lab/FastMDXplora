"""The Methods state the settings that change what a run's dynamics were.

A 4 fs study's Methods gave its timestep and its constraints and not that
hydrogen masses were repartitioned; a solute left charged read as any other
box with ions; and Langevin dynamics at a friction of 0, which holds no
temperature, read "at 300 K with a friction coefficient of 0".
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fastmdxplora.report.methods import methods_paragraphs


def _methods(setup: dict, **sim) -> str:
    simulation = {"parameters": {"timestep_fs": 4, "integrator": "langevin_middle",
                                 "temperature_K": 300, "friction_per_ps": 1,
                                 "nvt_steps": 10, "npt_steps": 10,
                                 "production_steps": 100, **sim},
                  "resolved": {"ensemble": "npt", "npt_steps": 10,
                               "production_steps": 100}} if sim else {}
    return methods_paragraphs(Path("/nonexistent"), {
        "parameters": {"solvent_padding_nm": 1.0, "box_shape": "cubic",
                       "ion_concentration_M": 0.15, "constraints": "HBonds",
                       "rigid_water": True, **setup},
        "input": {"system": "x.pdb", "form": "pdb_file"}}, simulation)


def test_repartitioned_hydrogen_masses_are_stated():
    text = _methods({"hydrogen_mass_amu": 4.0})
    assert ("Hydrogen masses were repartitioned to 4 amu, the mass added to each "
            "taken from the heavy atom it is bonded to, except in rigid water.") in text
    flexible = _methods({"hydrogen_mass_amu": 3.024, "rigid_water": False})
    assert "repartitioned to 3.024 amu" in flexible and "rigid water" not in flexible
    assert "repartitioned" not in _methods({})
    assert "repartitioned" not in _methods({"hydrogen_mass_amu": None})


def test_a_solute_left_charged_is_stated():
    assert ("No ions were added to neutralize the solute's net charge"
            in _methods({"neutralize": False}))
    assert "neutralize" not in _methods({"neutralize": True})
    assert "neutralize" not in _methods({})
    # Nothing was solvated, so no ions were in question.
    assert "neutralize" not in _methods({"neutralize": False, "solvent_padding_nm": None})


def test_a_friction_of_zero_is_said_to_hold_no_temperature():
    text = _methods({}, friction_per_ps=0)
    assert "at a friction coefficient of 0 ps\u207b\u00b9 and so with no thermostat" in text
    assert "no stage was held at a temperature" in text
    assert "at 300 K" not in text
    held = _methods({}, friction_per_ps=1)
    assert "at 300 K with a friction coefficient of 1" in held
    assert "no thermostat" not in held


def test_a_verlet_record_is_not_said_to_have_had_a_friction():
    text = _methods({}, integrator="verlet", friction_per_ps=0)
    assert "with no thermostat" in text and "friction coefficient" not in text


@pytest.mark.parametrize("settings", [{"friction_per_ps": 0}, {"integrator": "verlet"}])
def test_the_summary_and_slides_agree_with_the_methods(tmp_path, settings):
    """They opened "simulated for 4 ps at 300 K" over Methods saying no stage
    was held at a temperature."""
    from fastmdxplora.report.document import _study_in_one_paragraph
    from fastmdxplora.report.slides import _simulation_bullets

    def written(**given):
        (tmp_path / "simulation").mkdir(exist_ok=True)
        record = {"parameters": {"integrator": "langevin_middle", "friction_per_ps": 1,
                                 "temperature_K": 300.0, "pressure_bar": 1.0,
                                 "timestep_fs": 2, **given},
                  "duration_ns_actual": 0.004, "resolved": {"ensemble": "npt"}}
        (tmp_path / "simulation" / "simulation_parameters.json").write_text(
            json.dumps(record), encoding="utf-8")
        return (_study_in_one_paragraph(tmp_path) or "",
                " | ".join(_simulation_bullets(tmp_path)))

    summary, slides = written(**settings)
    assert "with no thermostat" in summary and "300 K" not in summary
    assert "No thermostat" in slides and "300 K" not in slides and "NPT" not in slides
    summary, slides = written()
    assert "at 300 K" in summary and "300 K, 1 bar (NPT)" in slides
