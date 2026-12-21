"""The plan, the run's banner and the refusals say what will run.

Found by Design & Review's pre-review of New study (area 2): the plan said
"300 K, 1 bar (default)" of a study swept over temperature, and "(default)"
of a timestep set on purpose; the banner said "amber-openff (auto)" of a
study given CHARMM36's files; a selection that does not parse was told to
"use one of the values the refusal lists", which listed none; the refusal
of a Config with no system showed its example on one line with raw
backticks.
"""

from __future__ import annotations

import contextlib
import io
import sys

import pytest

from fastmdxplora.config.loader import ConfigError
from fastmdxplora.gui.config_builder import check_config
from fastmdxplora.gui.plan import plan_of
from fastmdxplora.remedies import remedy_for


def _line(plan, label):
    return next(line for line in plan if line["label"] == label)


def test_a_temperature_sweep_is_said_in_the_conditions():
    plan = plan_of({"systems": [{"id": "a", "system": "1L2Y"}],
                    "sweep": {"simulation.temperature_K": [300, 330]}})
    conditions = _line(plan, "Conditions")
    assert conditions["value"].startswith("temperature swept"), conditions
    assert "300 K" not in conditions["value"]
    assert not conditions.get("default"), conditions


def test_a_pressure_sweep_is_said_in_the_conditions():
    plan = plan_of({"systems": [{"id": "a", "system": "1L2Y"}],
                    "sweep": {"simulation.pressure_bar": [1, 100]}})
    conditions = _line(plan, "Conditions")
    assert conditions["value"] == "300 K, pressure swept", conditions
    assert not conditions.get("default"), conditions


def test_conditions_left_unset_are_still_the_defaults():
    plan = plan_of({"systems": [{"id": "a", "system": "1L2Y"}]})
    conditions = _line(plan, "Conditions")
    assert conditions["value"] == "300 K, 1 bar" and conditions.get("default"), conditions


def test_no_line_a_sweep_varies_says_one_value_or_default():
    """Each line a sweep varies says so, never the one value runs are not
    all given, nor "(default)"."""
    cases = (("simulation.timestep_fs", [2, 4], "Production", "timestep swept"),
             ("simulation.duration_ns", [1, 5], "Production", "length swept"),
             ("setup.forcefield", ["amber14", "charmm36"], "Force field", "force field swept"),
             ("setup.water_model", ["tip3p", "opc"], "Force field", "water swept"),
             ("setup.solvent_padding_nm", [1.0, 2.0], "Solvent", "padding swept"),
             ("simulation.nvt_steps", [1000, 2000], "Equilibration", "NVT swept, then NPT"),
             ("analysis.include", [["rmsd"], ["rmsd", "rmsf"]], "Analyses", "swept (see Varied)"))
    for axis, values, label, said in cases:
        plan = plan_of({"systems": [{"id": "a", "system": "1L2Y"}], "sweep": {axis: values}})
        line = _line(plan, label)
        assert said in line["value"] and not line.get("default"), (axis, line)


@pytest.mark.parametrize("given", [310, [310]], ids=["scalar", "one in a list"])
def test_a_sweep_of_one_value_says_that_value(given):
    """Every run is given a one-value sweep's value: said as given, not as
    the study's own or the default."""
    plan = plan_of({"systems": [{"id": "a", "system": "1L2Y"}],
                    "simulation": {"temperature_K": 300},
                    "sweep": {"simulation.temperature_K": given}})
    conditions = _line(plan, "Conditions")
    assert conditions["value"] == "310 K, 1 bar" and not conditions.get("default"), conditions


def test_one_value_sweeps_of_one_phase_are_all_said():
    plan = plan_of({"systems": [{"id": "a", "system": "1L2Y"}],
                    "sweep": {"simulation.temperature_K": [310], "simulation.pressure_bar": 2,
                              "simulation.timestep_fs": [1]}})
    assert _line(plan, "Conditions")["value"] == "310 K, 2 bar"
    assert "1 fs steps" in _line(plan, "Production")["value"]


def test_a_timestep_swept_under_steps_sweeps_the_lengths():
    """Given in steps, each run's lengths follow its timestep."""
    plan = plan_of({"systems": [{"id": "a", "system": "1L2Y"}],
                    "simulation": {"production_steps": 1000000, "nvt_steps": 50000},
                    "sweep": {"simulation.timestep_fs": [2, 4]}})
    assert _line(plan, "Production")["value"].startswith("length swept, timestep swept")
    assert _line(plan, "Equilibration")["value"] == "NVT swept, then NPT 1 ns"


def test_a_timestep_chosen_is_not_said_default():
    plan = plan_of({"systems": [{"id": "a", "system": "1L2Y"}],
                    "simulation": {"timestep_fs": 4}})
    production = _line(plan, "Production")
    assert "4 fs" in production["value"] and not production.get("default"), production


def test_a_field_with_nothing_listed_is_said_as_a_field_to_change():
    """A borrowed code that lists values, given none (a selection that does
    not parse), says what to change, not "the values the refusal lists"."""
    # As `config.before_run` raises it for a selection MDTraj cannot read.
    refused = ConfigError("analysis.rmsd.selection: 'resname (' is not an MDTraj selection.",
                          code="config.option.not_permitted",
                          option="analysis.rmsd.selection", given="resname (")
    fix = remedy_for(refused.refusal).as_text()
    assert "values the refusal lists" not in fix, fix
    assert "analysis.rmsd.selection" in fix, fix


def test_a_config_with_no_system_says_its_example_on_one_line():
    said = check_config({"simulation": {"duration_ns": 1}}, to_run=True)
    assert said["ok"] is False
    assert "systems: [{system: 1L2Y}]" in said["error"], said["error"]
    assert "`" not in said["error"] and "\n" not in said["error"], said["error"]


def test_the_banner_names_the_force_field_files_given(tmp_path):
    from fastmdxplora.utils.presenter import SessionPresenter

    config = tmp_path / "study.yml"
    config.write_text("systems: [{system: 1L2Y}]\n"
                      "setup:\n  force_field: [charmm36.xml, charmm36/water.xml]\n",
                      encoding="utf-8")
    original = sys.argv
    sys.argv = ["fastmdx", "explore", "--config", str(config)]
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            SessionPresenter().banner(System="1L2Y", Output="/tmp/x", Version="0.0.0")
    finally:
        sys.argv = original
    printed = buffer.getvalue()
    assert "charmm36.xml, charmm36/water.xml" in printed, printed
    assert "(auto)" not in printed, printed


def test_the_plan_names_the_force_field_files_given():
    plan = plan_of({"systems": [{"id": "a", "system": "1L2Y"}],
                    "setup": {"force_field": ["charmm36.xml", "charmm36/water.xml"]}})
    assert "charmm36.xml, charmm36/water.xml" in _line(plan, "Force field")["value"]


def test_a_one_value_sweep_given_as_a_mapping_is_said():
    """A mapping is one value (`normalize_sweep`): every run is given it."""
    umbrella = {"collective_variable": {"kind": "distance", "between": ["a", "b"]},
                "from": 0.3, "to": 1.0, "n_windows": 4}
    plan = plan_of({"systems": [{"id": "a", "system": "1L2Y"}],
                    "sweep": {"simulation.umbrella": umbrella}})
    assert "per window" in _line(plan, "Production")["value"], plan
    assert not [line for line in plan if line["label"] == "Varied"], plan
