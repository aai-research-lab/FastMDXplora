"""A misspelt value is offered the accepted one it means, or none.

A value a letter away can be another thing altogether, and is accepted once
put in: `ensemble: ntp` and `nve` were offered `nvt`, `nonbonded_method:
cutoff` `NoCutoff`, `platform: gpu` `CPU`, and `membrane: POPG`, a charged
lipid, `POPE`, which has no net charge.
"""

from __future__ import annotations

import pytest

from fastmdxplora.config.loader import ConfigError, validate_config
from fastmdxplora.remedies import remedy_for


def _suggested(block: str, option: str, value: object, *, swept: bool = False) -> str | None:
    config: dict = {"systems": [{"id": "a", "system": "1UBQ"}]}
    config.update({"sweep": {f"{block}.{option}": [value]}} if swept
                  else {block: {option: value}})
    with pytest.raises(ConfigError) as refused:
        validate_config(config)
    refusal = refused.value.refusal
    assert refusal.code == "config.option.not_permitted"
    said = refusal.details.get("suggestion")
    assert (f"(did you mean '{said}'?)" in str(refused.value)) == (said is not None)
    assert "Accepted values: " in str(refused.value)
    return said


@pytest.mark.parametrize("swept", [False, True])
@pytest.mark.parametrize("block, option, value", [
    ("simulation", "ensemble", "nve"), ("simulation", "ensemble", "nph"),
    ("simulation", "ensemble", "nt"),
    ("setup", "membrane", "POPG"), ("setup", "membrane", "POPS"),
    ("setup", "membrane", "DSPC"), ("setup", "membrane", "DOPE"),
    ("setup", "nonbonded_method", "cutoff"), ("setup", "nonbonded_method", "LJPME"),
    ("setup", "constraints", "all-angles"), ("setup", "constraints", "bonds"),
    ("setup", "forcefield", "charmm27"), ("setup", "forcefield", "charmm36m"),
    ("setup", "forcefield", "amber99sb"), ("setup", "forcefield", "charm36m"),
    ("setup", "forcefield", "charmm36idp"), ("setup", "forcefield", "amber14ipq"),
    ("setup", "forcefield", "amber15"), ("setup", "membrane", "PDPC"),
    ("setup", "nonbonded_method", "CutoffUnperiodic"),
    ("setup", "nonbonded_method", "CutoffNPeriodic"),
    ("setup", "nonbonded_method", "CutoffAperidic"),
    ("setup", "nonbonded_method", "CutoffPeriodicPME"),
    ("simulation", "integrator", "MTSLangevinIntegrator"),
    ("setup", "constraints", "angles"), ("setup", "agent", "validated"),
    ("simulation", "agent", "unassisted"), ("setup", "box_shape", "decahedron"),
    ("simulation", "platform", "gpu"),
])
def test_a_value_that_is_another_thing_is_offered_none(block, option, value, swept):
    assert _suggested(block, option, value, swept=swept) is None


@pytest.mark.parametrize("block, option, value, meant", [
    ("simulation", "ensemble", "ntp", "npt"), ("simulation", "ensemble", "NTP", "npt"),
    ("simulation", "ensemble", "NPT", "npt"),
    ("setup", "membrane", "popc", "POPC"),
    ("setup", "nonbonded_method", "SPME", "PME"),
    ("setup", "nonbonded_method", "no-cutoff", "NoCutoff"),
    ("setup", "nonbonded_method", "CutoffPeriodc", "CutoffPeriodic"),
    ("setup", "constraints", "h-bonds", "HBonds"),
    ("setup", "constraints", "all_bonds", "AllBonds"),
    ("setup", "box_shape", "dodecahedran", "dodecahedron"),
    ("setup", "box_shape", "cubic", "cube"),
    ("setup", "forcefield", "charm36", "charmm36"),
    ("simulation", "integrator", "LangevinMiddleIntegrator", "langevin_middle"),
    ("simulation", "integrator", "VariableLangevinIntegrator", "variable_langevin"),
    ("simulation", "integrator", "var_langevin", "variable_langevin"),
    ("simulation", "integrator", "brownain", "brownian"),
    ("setup", "nonbonded_method", "CutoffAperiodic", "CutoffNonPeriodic"),
    ("setup", "forcefield", "amber14sb", "amber14"), ("setup", "agent", "assistd", "assisted"),
    ("simulation", "platform", "CUAD", "CUDA"),
    ("simulation", "platform", "cuda", "CUDA"),
    ("simulation", "precision", "doubel", "double"),
])
def test_a_misspelt_value_or_its_other_name_is_offered_the_one_meant(block, option, value,
                                                                     meant):
    assert _suggested(block, option, value) == meant


@pytest.mark.parametrize("block, option, value, said", [
    ("setup", "forcefield", "charmm36m", "without the CHARMM36m protein parameters"),
    ("setup", "forcefield", "C36m", "without the CHARMM36m protein parameters"),
    ("simulation", "ensemble", "nve", "Every stage holds a temperature."),
    ("setup", "membrane", "POPG", "zwitterionic, with no net charge"),
])
def test_where_none_is_offered_the_refusal_says_what_to_know(block, option, value, said):
    with pytest.raises(ConfigError, match=said):
        validate_config({"systems": [{"id": "a", "system": "1UBQ"}], block: {option: value}})


def test_the_fix_says_the_unit_in_a_system_s_own_block():
    with pytest.raises(ConfigError) as refused:
        validate_config({"systems": [{"id": "a", "system": "1UBQ",
                                      "setup": {"solvent_padding": 1}}]})
    assert remedy_for(refused.value.refusal).fix.endswith("`solvent_padding_nm`: it is in nm.")


@pytest.mark.parametrize("block, name, fix", [
    ("setup", "solvent_padding",
     "Rename `setup.solvent_padding` to `solvent_padding_nm`: it is in nm."),
    ("simulation", "extra_time", "Rename `simulation.extra_time` to `extra_ns`: it is in ns."),
    ("simulation", "friction_per_picosecond",
     "Rename `simulation.friction_per_picosecond` to `friction_per_ps`: it is in 1/ps."),
    ("simulation", "temperture_K", "Rename `simulation.temperture_K` to `temperature_K`."),
])
def test_the_fix_says_the_unit_the_message_does(block, name, fix):
    """The message said `solvent_padding_nm` is in nm; the fix, which the GUI
    and an AI app show, only said to rename it."""
    with pytest.raises(ConfigError) as refused:
        validate_config({"systems": [{"id": "a", "system": "1UBQ"}], block: {name: 10}})
    assert remedy_for(refused.value.refusal).fix == fix
