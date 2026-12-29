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


@pytest.mark.parametrize("name, meant", [("teperature_K", "temperature_K"),
                                         ("inegrator", "integrator"), ("enemble", "ensemble"),
                                         ("poduction_steps", "production_steps"),
                                         ("ntv_steps", "nvt_steps"), ("imestep_fs", "timestep_fs"),
                                         ("frcition_per_ps", "friction_per_ps"),
                                         ("nv_duration_ns", "nvt_duration_ns"),
                                         ("checkpoint_inerval_steps", "checkpoint_interval_steps"),
                                         ("ressure_bar", "pressure_bar"),
                                         ("ensamble", "ensemble"), ("platfrom", "platform"),
                                         ("barostat_frequncy", "barostat_frequency"),
                                         ("minimize_max_iteration", "minimize_max_iterations")])
def test_a_name_spelled_near_a_setting_is_still_offered_it(name, meant):
    refused = _refused("simulation", {name: 2})
    assert f"(did you mean '{meant}'?)" in str(refused)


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


RUN_STEPS = ("the production run's length in steps of timestep_fs, not the "
             "equilibration's nvt_steps or npt_steps, nor a minimization's "
             "minimize_max_iterations")


@pytest.mark.parametrize("name", ["nsteps", "nstlim", "numsteps", "NSTEPS", "num_steps",
                                  "n_steps", "total_steps", "steps", "n-steps", "nsteps_prod",
                                  "simulation_steps", "md_nsteps"])
def test_a_run_s_step_count_is_offered_production_not_equilibration(name):
    """GROMACS's `nsteps` and NAMD's `numsteps` were offered `nvt_steps` by
    spelling: a run's length would have gone to its first equilibration."""
    refused = _refused("simulation", {name: 500000})
    assert refused.refusal.details["suggestion"] == "production_steps"
    assert f"(did you mean 'production_steps', {RUN_STEPS}?)" in str(refused)
    assert remedy_for(refused.refusal).fix == (
        f"Rename `simulation.{name}` to `production_steps`: it is {RUN_STEPS}.")


def test_under_setup_a_run_s_step_count_is_moved_to_simulation():
    fix = remedy_for(_refused("setup", {"nsteps": 500000}).refusal).fix
    assert fix == f"Move it to `simulation.production_steps`: it is {RUN_STEPS}."


def test_a_sweep_of_a_run_s_step_count_is_offered_production():
    with pytest.raises(Exception) as refused:
        validate_config({"systems": [{"id": "a", "system": "1UBQ"}],
                         "sweep": {"simulation.nsteps": [250000, 500000]}})
    assert refused.value.refusal.details["suggestion"] == "simulation.production_steps"


@pytest.mark.parametrize("name", ["max_steps", "outputsteps", "log_steps", "print_steps",
                                  "dcd_steps", "eq_steps", "relax_steps", "stepspercycle",
                                  "steps_per_ns", "anneal_steps"])
def test_a_name_not_plainly_a_run_s_step_count_is_not_offered_one(name):
    """`log_steps: 500` renamed `production_steps` would be a 1 ps run, and
    `steps` was offered `nvt_steps`, each accepted with no word once
    renamed: only a plain step count is offered a run's length, and no
    step-like name an equilibration's steps or the timestep by spelling."""
    suggestion = _refused("simulation", {name: 500}).refusal.details.get("suggestion")
    assert suggestion not in ("production_steps", "nvt_steps", "npt_steps", "timestep_fs",
                              "state_interval_steps", "checkpoint_interval_steps",
                              "trajectory_interval_steps")


@pytest.mark.parametrize("name, meant", [("nvt_step", "nvt_steps"), ("npt_step", "npt_steps"),
                                         ("time_step", "timestep_fs"),
                                         ("step_fs", "timestep_fs")])
def test_a_name_holding_its_word_is_still_offered_it(name, meant):
    refused = _refused("simulation", {name: 1000})
    assert refused.refusal.details["suggestion"] == meant


@pytest.mark.parametrize("name, meant", [
    ("equilibration_steps", None), ("equilibration_nsteps", None), ("equilibration_step", None),
    ("restartfreq", "checkpoint_interval_steps"), ("output_interval", None),
    ("seed", None), ("step", None), ("barostat_interval", None),
])
def test_spelling_alone_offers_no_setting_that_measures_something_else(name, meant):
    """`equilibration_steps` was offered `production_steps` (and, in a draft
    of this guard, `duration_ns`: 50000 renamed is a 50 us run),
    `restartfreq` `barostat_frequency`, `output_interval` the dashboard's
    `telemetry_interval`, `seed` `steered`."""
    assert _refused("simulation", {name: 50000}).refusal.details.get("suggestion") == meant


@pytest.mark.parametrize("name, meant, said", [
    ("production_ns", "duration_ns", "in ns; the equilibration's are nvt_duration_ns"),
    ("production_time", "duration_ns", "in ns"),
    ("nvt_time", "nvt_duration_ns", "in ns"),
    ("npt_ps", "npt_duration_ns", "in ns, not ps: 100 ps is 0.1 ns"),
])
def test_a_stage_s_length_as_a_time_is_offered_its_duration_not_its_steps(name, meant, said):
    """`production_ns: 100` was offered `production_steps`: 100 steps."""
    refused = _refused("simulation", {name: 100})
    assert refused.refusal.details["suggestion"] == meant
    assert f"(did you mean '{meant}', {said}" in str(refused)


@pytest.mark.parametrize("name", ["timesteps", "n_timesteps", "num_timesteps", "ntimesteps",
                                  "number_of_timesteps"])
def test_a_count_of_timesteps_is_a_run_s_steps_not_the_timestep(name):
    """`timesteps: 500000` was offered `timestep_fs`, a 500000 fs step."""
    assert _refused("simulation", {name: 500000}).refusal.details["suggestion"] == (
        "production_steps")


@pytest.mark.parametrize("name, meant", [
    ("nstxout", "trajectory_interval_steps"), ("nstxout-compressed", "trajectory_interval_steps"),
    ("dcdfreq", "trajectory_interval_steps"), ("ntwx", "trajectory_interval_steps"),
    ("dcd_interval", "trajectory_interval_steps"), ("nstenergy", "state_interval_steps"),
    ("log_interval", "state_interval_steps"), ("restartfreq", "checkpoint_interval_steps"),
    ("ref_p", "pressure_bar"), ("pres0", "pressure_bar"), ("step_fs", "timestep_fs"),
])
def test_another_program_s_output_and_pressure_names_are_offered_theirs(name, meant):
    assert _refused("simulation", {name: 1000}).refusal.details["suggestion"] == meant


@pytest.mark.parametrize("block, name, meant, said", [
    ("setup", "temp_k", "simulation.temperature_K",
     "setup.temperature_K only sets the starting velocities"),
    ("setup", "target_temperature", "simulation.temperature_K",
     "setup.temperature_K only sets the starting velocities"),
    ("setup", "temperature", "simulation.temperature_K",
     "NAMD's temperature is setup.temperature_K, the starting velocities'"),
    ("setup", "temperatur_K", "temperature_K",
     "drawn at, in kelvin; the thermostat's is simulation.temperature_K"),
    ("setup", "temperature_k", "temperature_K",
     "drawn at, in kelvin; the thermostat's is simulation.temperature_K"),
    ("setup", "initial_temperature", "temperature_K", "starting velocities are drawn at"),
    ("simulation", "initial_temperature", "setup.temperature_K",
     "starting velocities are drawn at"),
    ("simulation", "gen_temperature", "setup.temperature_K", "starting velocities are drawn at"),
    ("simulation", "temp_k", "temperature_K", "the thermostat's, in kelvin"),
])
def test_a_temperature_is_offered_the_thermostat_s_or_the_velocities_as_it_says(
        block, name, meant, said):
    """Under setup, `target_temperature` was offered setup's own
    `temperature_K`, which sets only the starting velocities: the run stayed
    at the default temperature. An initial temperature is the velocities'."""
    refused = _refused(block, {name: 310})
    assert refused.refusal.details["suggestion"] == meant
    assert said in str(refused)


@pytest.mark.parametrize("block", ["setup", "simulation"])
@pytest.mark.parametrize("name", ["attempts", "template", "t", "barostat", "restart_interval",
                                  "time", "run_time"])
def test_a_name_that_is_not_a_setting_s_is_offered_none(block, name):
    """`attempts: 3` was offered a temperature, `barostat: 2` (AMBER's
    barostat kind) a Monte Carlo move every 2 steps."""
    assert _refused(block, {name: 3}).refusal.details.get("suggestion") is None


@pytest.mark.parametrize("name, meant, said", [
    ("timestep_ps", "timestep_fs", "in fs, not ps: 0.002 ps is 2 fs"),
    ("production_length", "duration_ns", "in ns"),
    ("tolerance", "minimize_tolerance_kjmol_per_nm", "the minimizer's, in kJ/mol/nm"),
    ("emtol", "minimize_tolerance_kjmol_per_nm", "the minimizer's, in kJ/mol/nm"),
    ("maxcyc", "minimize_max_iterations", "0 runs until it converges"),
    ("langevinTemp", "temperature_K", "the thermostat's"),
    ("langevinDamping", "friction_per_ps", "in 1/ps"),
    ("switchdist", "setup.switch_distance_nm", "NAMD's switchdist is in angstroms"),
    ("cutoff", "setup.nonbonded_cutoff_nm", "AMBER's cut and NAMD's cutoff are in angstroms"),
    ("rvdw", "setup.nonbonded_cutoff_nm", "in nm, as GROMACS and OpenMM give it"),
    ("salt", "setup.ion_concentration_M", "in mol/L: 150 mM is 0.15"),
    ("nstxout_compressed", "trajectory_interval_steps", "between trajectory frames"),
])
def test_a_name_is_offered_its_setting_in_the_setting_s_unit(name, meant, said):
    """`timestep_ps: 0.002` was offered `timestep_fs` with no word: a step
    1000 times too short."""
    refused = _refused("simulation", {name: 1})
    assert refused.refusal.details["suggestion"] == meant
    assert said in str(refused)


@pytest.mark.parametrize("given, meant", [
    ({"sytems": []}, "systems"), ({"smiulation": {}}, "simulation"),
])
def test_spelling_outside_a_run_s_settings_is_as_it_was(given, meant):
    """The guard is for setup and simulation settings: a misspelt top-level
    key is still offered its name."""
    with pytest.raises(ConfigError) as refused:
        validate_config({"systems": [{"id": "a", "system": "1UBQ"}], **given})
    assert refused.value.refusal.details["suggestion"] == meant


@pytest.mark.parametrize("block, name, meant", [
    ("simulation", "constraints", "setup.constraints"),
    ("simulation", "nonbonded_cutoff_nm", "setup.nonbonded_cutoff_nm"),
    ("simulation", "water_model", "setup.water_model"),
    ("simulation", "cutoff", "setup.nonbonded_cutoff_nm"),
    ("setup", "timestep_fs", "simulation.timestep_fs"),
    ("setup", "timestep", "simulation.timestep_fs"),
    ("setup", "dt_ps", "simulation.timestep_fs"),
    ("setup", "duration", "simulation.duration_ns"),
    ("setup", "pressure", "simulation.pressure_bar"),
])
def test_a_setting_of_the_other_block_is_offered_there(block, name, meant):
    """`constraints` under `simulation` was offered `restrain`; `restrain:
    hbonds` is accepted."""
    refused = _refused(block, {name: 1})
    assert refused.refusal.details["suggestion"] == meant
    assert remedy_for(refused.refusal).fix.startswith(f"Move it to `{meant}`: it is ")


@pytest.mark.parametrize("block", ["setup", "simulation"])
@pytest.mark.parametrize("name", ["duration_us", "trajectory_interval_ps", "pressure_kpa",
                                  "pressure_Pa", "solvent_padding_A", "nonbonded_cutoff_A",
                                  "timestep_ns", "friction_per_fs", "barostat_frequency_ps",
                                  "minimize_tolerance_kcalmol_per_A"])
def test_a_name_in_another_unit_is_not_offered_the_setting_by_spelling(block, name):
    """`solvent_padding_A: 10` was offered `solvent_padding_nm`: 10 nm of
    water. A name that gives another unit is offered nothing by spelling."""
    assert _refused(block, {name: 10}).refusal.details.get("suggestion") is None


@pytest.mark.parametrize("block, name, meant, said", [
    ("simulation", "duration_ps", "duration_ns", "in ns, not ps: 100 ps is 0.1 ns"),
    ("simulation", "temperature_C", "temperature_K", "in kelvin, not Celsius: 37 C is 310.15 K"),
    ("setup", "temperature_celsius", "simulation.temperature_K", "not Celsius"),
    ("setup", "temperature_kelvin", "simulation.temperature_K",
     "setup.temperature_K only sets the starting velocities"),
    ("setup", "run_temperature", "simulation.temperature_K",
     "setup.temperature_K only sets the starting velocities"),
    ("setup", "final_temperature", "simulation.temperature_K",
     "setup.temperature_K only sets the starting velocities"),
    ("setup", "solvent_padding", "solvent_padding_nm", "in nm"),
    ("simulation", "ntp_steps", "npt_steps", "npt_steps"),
    ("simulation", "ntp_duration_ns", "npt_duration_ns", "npt_duration_ns"),
])
def test_what_a_name_is_offered_says_its_unit_stage_and_whose_temperature(
        block, name, meant, said):
    """`ntp_steps` (NTP is NPT) was offered `nvt_steps`; under setup,
    `run_temperature` was offered setup's own `temperature_K` with no word."""
    refused = _refused(block, {name: 10})
    assert refused.refusal.details["suggestion"] == meant
    assert said in str(refused)


def test_a_sweep_of_a_run_temperature_from_setup_is_the_thermostat_s():
    with pytest.raises(Exception) as refused:
        validate_config({"systems": [{"id": "a", "system": "1UBQ"}],
                         "sweep": {"setup.run_temperature": [300, 310]}})
    assert refused.value.refusal.details["suggestion"] == "simulation.temperature_K"


def test_under_setup_a_tolerance_is_not_taken_for_the_minimizer_s():
    """Setup's tolerance is Ewald's; 0.0005 renamed the minimizer's asks it
    for a near-impossible convergence."""
    assert _refused("setup", {"tolerance": 0.0005}).refusal.details.get("suggestion") is None


def test_the_config_guide_s_table_says_what_a_refusal_says() -> None:
    # A person coming from another program finds there what each name is answered with.
    import re
    from pathlib import Path

    from fastmdxplora.config.loader import meant_elsewhere
    from fastmdxplora.config.schema import PHASE_SCHEMAS

    guide = (Path(__file__).parents[1] / "docs" / "config.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| (`[^|]+) \| `((?:setup|simulation)\.\w+)` \|", guide, re.M)
    assert len(rows) >= 6
    for names, setting in rows:
        block, name = setting.split(".")
        for given in re.findall(r"`(\w+)`", names):
            said = meant_elsewhere(given, set(PHASE_SCHEMAS[block].field_names()), block)
            assert said and said[0] == name, (given, setting, said)
