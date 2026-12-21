"""A setting named as another MD program names it is said with its meaning.

`frictionCoeff`, `dt` or `ref_t` in a config were refused with no name
offered, or with the wrong one (`collision_frequency` was offered
`barostat_frequency`, `gen_temp` `agent`), and a step given in ps was not
told it is in fs here. Each is now offered the setting it means, in the
block it lives in, with what to know of it, in the message and its fix.
"""

from __future__ import annotations

import pytest

from fastmdxplora.config.loader import ConfigError, validate_config
from fastmdxplora.remedies import remedy_for

DRAWN_AT = "the temperature the starting velocities are drawn at, in kelvin"


def _refused(block: str, settings: dict) -> ConfigError:
    with pytest.raises(ConfigError) as refused:
        validate_config({"systems": [{"id": "a", "system": "1UBQ"}], block: settings})
    return refused.value


@pytest.mark.parametrize("name, meant, said", [
    ("frictionCoeff", "friction_per_ps", "in 1/ps"),
    ("collision_frequency", "friction_per_ps", "in 1/ps"),
    ("gamma_ln", "friction_per_ps", "in 1/ps"),
    ("T", "temperature_K", "the thermostat's, in kelvin"),
    ("ref_t", "temperature_K", "the thermostat's, in kelvin"),
    ("temp0", "temperature_K", "the thermostat's, in kelvin"),
    ("dt", "timestep_fs", "in fs, where OpenMM, GROMACS and AMBER give ps: 0.002 ps is 2 fs"),
    ("deltaT", "timestep_fs", "0.002 ps is 2 fs"),
    ("stepSize", "timestep_fs", "0.002 ps is 2 fs"),
    ("gen_temp", "setup.temperature_K", DRAWN_AT),
])
def test_the_setting_meant_is_offered_with_what_to_know(name, meant, said):
    refused = _refused("simulation", {name: 1})
    assert refused.refusal.code == "config.option.unknown"
    assert f"Unknown simulation option '{name}' (did you mean '{meant}', " in str(refused)
    assert said in str(refused)
    assert refused.refusal.details["suggestion"] == meant


@pytest.mark.parametrize("name, meant, said", [
    # A thermostat's temperature is the run's; setup's is only the
    # starting velocities'.
    ("ref_t", "simulation.temperature_K", "the thermostat's, in kelvin"),
    ("T", "simulation.temperature_K", "the thermostat's, in kelvin"),
    ("gen_temp", "temperature_K", DRAWN_AT),
    ("tempi", "temperature_K", DRAWN_AT),
    ("dt", "simulation.timestep_fs", "0.002 ps is 2 fs"),
])
def test_under_setup_the_block_it_lives_in_is_named(name, meant, said):
    refused = _refused("setup", {name: 1})
    assert f"Unknown setup option '{name}' (did you mean '{meant}', " in str(refused)
    assert said in str(refused)


def test_the_fix_carries_the_unit():
    """Cut at its first sentence, the reason once lost the unit, and the
    fix said only to rename: `dt: 0.002` renamed is 0.002 fs."""
    remedy = remedy_for(_refused("simulation", {"dt": 0.002}).refusal)
    assert "0.002 ps is 2 fs" in remedy.why
    assert remedy.fix == ("Rename `simulation.dt` to `timestep_fs`: it is in fs, where OpenMM, "
                          "GROMACS and AMBER give ps: 0.002 ps is 2 fs.")
    moved = remedy_for(_refused("setup", {"ref_t": 310}).refusal)
    assert moved.fix == ("Move it to `simulation.temperature_K`: it is the thermostat's, "
                         "in kelvin.")


def test_a_lower_case_t_is_not_taken_for_a_temperature():
    refused = _refused("simulation", {"t": 1})
    assert "temperature_K" not in str(refused).split("Valid options")[0]
    assert refused.refusal.details.get("suggestion") is None


def test_a_name_spelled_near_a_setting_is_still_offered_it():
    refused = _refused("simulation", {"timestep": 2})
    assert "(did you mean 'timestep_fs'?)" in str(refused)


@pytest.mark.parametrize("axis, meant, fix", [
    ("setup.ref_t", "simulation.temperature_K",
     "Move it to `simulation.temperature_K`: it is the thermostat's, in kelvin."),
    ("simulation.gen_temp", "setup.temperature_K",
     "Move it to `setup.temperature_K`: it is the temperature the starting velocities are "
     "drawn at, in kelvin."),
    ("simulation.dt", "simulation.timestep_fs",
     "Rename `simulation.dt` to `simulation.timestep_fs`: it is in fs, where OpenMM, GROMACS "
     "and AMBER give ps: 0.002 ps is 2 fs."),
])
def test_a_sweep_axis_is_offered_the_setting_in_its_own_block(axis, meant, fix):
    """A sweep of `setup.ref_t` offered `setup.temperature_K`, which sets only
    the starting velocities: every run would have kept one thermostat."""
    with pytest.raises(Exception) as refused:
        validate_config({"systems": [{"id": "a", "system": "1UBQ"}],
                         "sweep": {axis: [300, 310]}})
    assert refused.value.refusal.details["suggestion"] == meant
    assert remedy_for(refused.value.refusal).fix == fix


@pytest.mark.parametrize("block, name", [("analysis", "dt"), ("report", "temp")])
def test_outside_a_run_s_settings_no_other_block_is_offered(block, name):
    """In `analysis`, `dt` is more likely the time between frames."""
    refused = _refused(block, {name: 1})
    assert refused.refusal.details.get("suggestion") is None
