"""Config file loading, validation, and merging.

Loads a YAML configuration, validates it strictly against the schema
registry (:mod:`fastmdxplora.config.schema`), and produces a normalized
structure ready to drive :class:`fastmdxplora.FastMDXplora`.

Validation is strict by design: unknown keys raise
:class:`ConfigError` with a did-you-mean suggestion, and values whose
type doesn't match the schema raise with a clear message. A typo'd
config that silently runs with defaults is the worst failure mode in
science (you think you set ``ph: 7.4``, you actually ran the default,
and your results are subtly wrong with no indication why) — so nothing is ever
silently ignore.

Override precedence (highest wins):

  1. Explicit flags / kwargs supplied at call time
  2. Values in the config file
  3. Built-in phase defaults

This module implements (1) beating (2). The phase ``run()`` functions
implement (2) beating (3) via their own ``DEFAULTS`` tables.
"""

from __future__ import annotations

import contextlib
import difflib
import math
import re
from pathlib import Path
from typing import Any

from fastmdxplora.config.schema import (
    PHASE_KEYS,
    PHASE_SCHEMAS,
    TOP_LEVEL,
    TOP_LEVEL_KEYS,
    PhaseSchema,
)
from fastmdxplora.refusals import CodedError

VALID_PHASES = set(PHASE_KEYS)


class ConfigError(CodedError, ValueError):
    """Raised for any problem loading or validating a config file."""


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
#: The first line of the config a study writes of itself
#: (`generate.write_resolved_config`).
RECORD_HEADER = "# FastMDXplora resolved configuration"


def load_config_file(path: str | Path) -> dict[str, Any]:
    """Read and parse a YAML config file. Returns the raw dict.

    Raises
    ------
    ConfigError
        If the file is missing, unreadable, not valid YAML, or doesn't
        parse to a mapping at the top level.
    """
    import yaml

    from fastmdxplora import record_access

    p = Path(path)
    # Through `record_access`: held to a study where the read is, as pathlib
    # elsewhere.
    if not record_access.exists(p):
        raise ConfigError(f"Config file not found: {p}",
                          code="config.file.missing", path=str(p))
    try:
        with record_access.open_text(p, encoding="utf-8") as fh:
            text = fh.read()
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"Failed to parse YAML in {p}: {exc}",
                          code="config.file.unparseable", path=str(p)) from exc

    if data is None:
        # Empty file — treat as empty config (valid; everything defaults)
        return {}
    if not isinstance(data, dict):
        raise ConfigError(
            f"Config file {p} must contain a YAML mapping at the top level, "
            f"got {type(data).__name__}.",
            code="config.file.not_a_mapping",
            path=str(p), found_type=type(data).__name__,
        )

    canonical_phase_keys(data)
    if text.lstrip().startswith(RECORD_HEADER):
        one_pressure_as_it_ran(data, said=True)
    # Settled here as well as in `validate_config`, so a caller that loads a
    # file and reads it without validating still sees the expanded windows,
    # as it always did. `normalise_config` is idempotent -- `expand_umbrella`
    # lifts the block out of `simulation` as it expands, so a second pass is
    # a no-op -- which is what makes calling it twice safe rather than
    # merely convenient.
    return normalise_config(data)


def refuse_what_has_no_shape(config: dict[str, Any]) -> None:
    """Refuse a list or a block given as something else, as
    :func:`validate_config` does, for a caller that reads them first."""
    for field in ("include_phase", "exclude_phase"):
        value = config.get(field)
        if value is not None and not isinstance(value, (str, list)):
            raise ConfigError(
                f"top-level option '{field}' should be list, "
                f"got {type(value).__name__} ({value!r}).",
                code="config.option.wrong_type", option=field, context="top-level",
                expected_type="list", found_type=type(value).__name__)
    for block in (*PHASE_KEYS, "execution", "sweep", "systems"):
        value = config.get(block)
        expected = list if block == "systems" else dict
        if value is None or isinstance(value, expected):
            continue
        what = ("a list of mappings" if block == "systems"
                else "a mapping of options" if block in PHASE_KEYS else "a mapping")
        raise ConfigError(
            f"The '{block}' block must be {what}, got {type(value).__name__}.",
            code="config.option.wrong_type", option=block, context="top-level",
            expected_type="list" if block == "systems" else "mapping",
            found_type=type(value).__name__)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
#: Names other MD programs or common habit give a setting (OpenMM, GROMACS,
#: AMBER, NAMD), with the setting they mean here, as `block.name`, and what
#: to know of it. Looked up before spelling, which matched some to the wrong
#: setting (`collision_frequency` to `barostat_frequency`, `gen_temp` to
#: `agent`, `nsteps` and `numsteps` to `nvt_steps`) and others to none
#: (`deltaT`, `dt`, `gamma`, `ref_t`). A thermostat's temperature is the
#: run's, in `simulation`; `setup.temperature_K` only gives the starting
#: velocities.
_DRAWN_AT = "the temperature the starting velocities are drawn at, in kelvin"
_THERMOSTAT = ("the thermostat's, in kelvin; setup.temperature_K only sets the "
               "starting velocities")
#: GROMACS `nsteps`, AMBER `nstlim` and NAMD `numsteps` count a run's
#: steps; here the equilibration has its own (`nvt_steps`, `npt_steps`),
#: which spelling alone offered for `nsteps`, `numsteps`, `total_steps` and
#: `steps`. Only a name that is plainly a run's step count
#: (`_a_run_s_step_count`) is offered `production_steps`.
_RUN_STEPS = ("the production run's length in steps of timestep_fs, not the "
              "equilibration's nvt_steps or npt_steps, nor a minimization's "
              "minimize_max_iterations")
_RUN_STEP_COUNT = ("simulation.production_steps", _RUN_STEPS)
_RUN_STEP_NAME = re.compile(
    r"((n|num|number|total|run|md|sim|simulation|prod|production)(of)?n?(steps?|timesteps?)"
    r"|n?(steps|timesteps)|nstlim)(total|prod|production|run|md)?")
#: A stage's length given as a time (`production_ns`, `nvt_time`, `npt_ps`,
#: `production_length`) is its `*_duration_ns`; spelling offered the
#: stage's step count, which reads 100 ns as 100 steps. A bare `time` or
#: `run_time` (perhaps wall time) is left unanswered.
_STAGE_LENGTH = {"nvt": "nvt_duration_ns", "npt": "npt_duration_ns"}
_RUN_WORDS = {"prod", "production", "md", "sim", "simulation", "total"}
_TIME_WORDS = {"time", "duration", "length", "ns", "ps"}
#: Words of a key that say what it measures, as whole words or their start.
_INTERVAL_WORDS = ("interval", "freq", "every", "stride")
_UNITS = {"ns", "ps", "fs", "us", "ms", "as", "a", "nm", "angstrom", "angstroms", "k", "kelvin",
          "c", "celsius", "atm", "bar", "kpa", "pa", "m", "mm", "kcal", "kcalmol", "kjmol",
          "amu", "da", "min", "minutes", "hours", "frames", "fahrenheit", "psi",
          "mbar", "ang"}
#: What a setting's unit ending says, offered with a name spelled near it
#: that gives no unit (`solvent_padding` is offered `solvent_padding_nm`,
#: in nm, where an AMBER habit is angstroms).
_UNIT_SAID = {"ns": "in ns", "ps": "in ps", "fs": "in fs", "nm": "in nm",
              "a": "in angstroms", "k": "in kelvin", "m": "in mol/L", "amu": "in amu",
              "bar": "in bar", "atm": "in atm"}
#: A setting's endings that say what it measures.
_SETTING_MEASURES = (("_interval_steps", "interval"), ("_interval", "interval"),
                     ("_frequency", "interval"), ("_per_ps", "rate"), ("_steps", "count"),
                     ("_ns", "time"), ("_ps", "time"), ("_fs", "time"),
                     ("_k", "temperature"), ("_nm", "length"), ("_a", "length"))
#: Words of a temperature that is the starting velocities', not the
#: thermostat's.
_DRAWN_WORDS = {"init", "initial", "start", "starting", "gen", "vel", "velocity",
                "velocities"}
#: Words a name of the run's temperature may hold beside the temperature's.
_TEMPERATURE_WORDS = {"temp", "temperature", "kelvin", "target", "ref", "reference", "bath",
                      "thermostat", "set", "setpoint"}


def _tokens(key: str) -> list[str]:
    return [t for t in re.split(r"[\s_-]+", key.lower()) if t]


def _a_temperature(key: str) -> bool:
    return any(t in ("temp", "temperature")
               or (t.startswith("temp") and not t.startswith("templ"))
               for t in _tokens(key))


def _temperature_meant(key: str, here: str) -> tuple[str, str] | None:
    """The temperature a name of a temperature means: the starting
    velocities' where it says so (`initial_temperature`), setup's own where
    it is a misspelt `temperature_K` under setup, saying both, and otherwise
    the thermostat's. Under setup every temperature is answered here, so
    spelling never offers setup's own with no word (`run_temperature` was);
    under simulation a name with other words is left to spelling."""
    tokens = set(_tokens(key))
    celsius = tokens & {"c", "celsius"}
    note = "in kelvin, not Celsius: 37 C is 310.15 K" if celsius else ""
    if tokens & _DRAWN_WORDS:
        return "setup.temperature_K", note or _DRAWN_AT
    if here == "setup" and not celsius and _alike(key.lower(), "temperature_k", 0.85):
        return "setup.temperature_K", f"{_DRAWN_AT}; the thermostat's is simulation.temperature_K"
    if here == "simulation" and not celsius and (
            tokens - _TEMPERATURE_WORDS - {"k", "kelvin"}):
        return None
    return "simulation.temperature_K", note or (
        _THERMOSTAT if here == "setup" else "the thermostat's, in kelvin")


def _a_run_s_step_count(key: str) -> bool:
    """Whether ``key`` is plainly a run's step count (`nsteps`, `nstlim`,
    `num_steps`, `total_steps`, `timesteps`, `n_timestep`), not an
    interval, the timestep (`time_steps`) or a stage's."""
    tokens = _tokens(key)
    if "time" in tokens or tokens[:1] == ["timestep"]:
        return False
    return _RUN_STEP_NAME.fullmatch("".join(tokens)) is not None


def _a_stage_s_length(key: str) -> tuple[str, str] | None:
    """``key``'s setting where it gives a stage's length as a time: words
    of a stage and of time only, at least one of each (`duration` is
    both)."""
    tokens = set(_tokens(key))
    stages = tokens & set(_STAGE_LENGTH)
    if (not tokens & _TIME_WORDS or tokens - _TIME_WORDS - _RUN_WORDS - set(_STAGE_LENGTH)
            or len(stages) > 1 or not tokens & (_RUN_WORDS | stages | {"duration"})):
        return None
    name = _STAGE_LENGTH[stages.pop()] if stages else "duration_ns"
    said = "in ns, not ps: 100 ps is 0.1 ns" if "ps" in tokens else "in ns"
    if name == "duration_ns":
        said += "; the equilibration's are nvt_duration_ns and npt_duration_ns"
    return f"simulation.{name}", said


def _key_measures(key: str) -> str | None:
    """What a name given measures, from its words."""
    tokens = _tokens(key)
    if any(t.startswith(_INTERVAL_WORDS) for t in tokens):
        return "interval"
    if _a_temperature(key):
        return "temperature"
    if "per" in tokens:
        return "rate"
    if (tokens and tokens[-1] in ("fs", "ps")) or "dt" in tokens or "stepsize" in tokens \
            or re.fullmatch(r"time_?step", "_".join(t for t in tokens if t not in _UNITS)):
        return "time"
    if any("step" in t for t in tokens):
        return "count"
    if set(tokens) & _TIME_WORDS:
        return "time"
    return None


def _setting_measures(setting: str) -> str | None:
    for ending, measure in _SETTING_MEASURES:
        if setting.lower().endswith(ending):
            return measure
    return None


def _alike(a: str, b: str, at_least: float) -> bool:
    return difflib.SequenceMatcher(None, a, b).ratio() >= at_least


def _offered_by_spelling(setting: str, key: str) -> bool:
    """Whether spelling alone may offer ``setting``, the nearest name, for a
    setup or simulation ``key``: nearly the same name, or one that measures
    the same thing in the same unit and is about the same thing (its first
    word close to one of ``key``'s). `restartfreq` was offered
    `barostat_frequency`, `log_interval` `telemetry_interval`, `seed`
    `steered`, `timestep_ps` and `duration_ps` the setting in another
    unit."""
    unit = _tokens(key)[-1]
    if unit in _UNITS and unit != _tokens(setting)[-1]:
        return False
    if _alike(key.lower(), setting.lower(), 0.85):
        return True
    given, offered = _key_measures(key), _setting_measures(setting)
    if given != offered and (given or offered):
        return False
    first = _tokens(setting)[0]
    return any(_alike(word, first, 0.75) for word in _tokens(key))


#: Names answered only where they are given in another block: under setup
#: a `tolerance` is likelier Ewald's (`ewald_error_tolerance`) than the
#: minimizer's.
_ONLY_FROM = {"tolerance": ("setup",)}
#: Output intervals other programs name (GROMACS `nst*`, AMBER `ntw*`,
#: `ntpr`, NAMD `*freq`), each in steps.
_FRAMES_EVERY = "the steps between trajectory frames"
_ENERGIES_EVERY = "the steps between lines of the energy and state log"
_CHECKPOINT_EVERY = "the steps between checkpoints"
_CUTOFF_A = "in nm, where AMBER's cut and NAMD's cutoff are in angstroms: 9 angstroms is 0.9 nm"
_CUTOFF_NM = "in nm, as GROMACS and OpenMM give it"
_CONC = "in mol/L: 150 mM is 0.15"
_MINIMIZE_STEPS = "the most minimization steps; 0 runs until it converges"
_MEANT_ELSEWHERE: dict[str, tuple[str, str]] = {
    "frictioncoeff": ("simulation.friction_per_ps", "in 1/ps"),
    "friction": ("simulation.friction_per_ps", "in 1/ps"),
    "collision_frequency": ("simulation.friction_per_ps", "in 1/ps"),
    "collision_per_ps": ("simulation.friction_per_ps", "in 1/ps"),
    "gamma": ("simulation.friction_per_ps", "in 1/ps"),
    "gamma_ln": ("simulation.friction_per_ps", "in 1/ps"),
    "temp": ("simulation.temperature_K", "the thermostat's, in kelvin"),
    "temp0": ("simulation.temperature_K", "the thermostat's, in kelvin"),
    "ref_t": ("simulation.temperature_K", "the thermostat's, in kelvin"),
    "gen_temp": ("setup.temperature_K", _DRAWN_AT),
    "tempi": ("setup.temperature_K", _DRAWN_AT),
    "deltat": ("simulation.timestep_fs", "in fs, not ps: 0.002 ps is 2 fs"),
    "dt": ("simulation.timestep_fs",
           "in fs, where OpenMM, GROMACS and AMBER give ps: 0.002 ps is 2 fs"),
    "stepsize": ("simulation.timestep_fs", "in fs, where OpenMM gives ps: 0.002 ps is 2 fs"),
    "timestep": ("simulation.timestep_fs", "in fs"),
    "time_step": ("simulation.timestep_fs", "in fs"),
    "dt_ps": ("simulation.timestep_fs", "in fs, not ps: 0.002 ps is 2 fs"),
    "dt_fs": ("simulation.timestep_fs", "in fs"),
    "step_fs": ("simulation.timestep_fs", "in fs"),
    "step_ps": ("simulation.timestep_fs", "in fs, not ps: 0.002 ps is 2 fs"),
    "constraints": ("setup.constraints", "one of None, HBonds, AllBonds, HAngles"),
    "constraint": ("setup.constraints", "one of None, HBonds, AllBonds, HAngles"),
    "nstxout": ("simulation.trajectory_interval_steps", _FRAMES_EVERY),
    "nstxout_compressed": ("simulation.trajectory_interval_steps", _FRAMES_EVERY),
    "nstxtcout": ("simulation.trajectory_interval_steps", _FRAMES_EVERY),
    "ntwx": ("simulation.trajectory_interval_steps", _FRAMES_EVERY),
    "dcdfreq": ("simulation.trajectory_interval_steps", _FRAMES_EVERY),
    "dcd_interval": ("simulation.trajectory_interval_steps", _FRAMES_EVERY),
    "nstenergy": ("simulation.state_interval_steps", _ENERGIES_EVERY),
    "nstlog": ("simulation.state_interval_steps", _ENERGIES_EVERY),
    "ntpr": ("simulation.state_interval_steps", _ENERGIES_EVERY),
    "outputenergies": ("simulation.state_interval_steps", _ENERGIES_EVERY),
    "log_interval": ("simulation.state_interval_steps", _ENERGIES_EVERY),
    "energy_interval": ("simulation.state_interval_steps", _ENERGIES_EVERY),
    "restartfreq": ("simulation.checkpoint_interval_steps", _CHECKPOINT_EVERY),
    "ntwr": ("simulation.checkpoint_interval_steps", _CHECKPOINT_EVERY),
    "ref_p": ("simulation.pressure_bar", "in bar"),
    "pres0": ("simulation.pressure_bar", "in bar"),
    "pressure": ("simulation.pressure_bar", "in bar, or pressure_atm in atm"),
    "cutoff": ("setup.nonbonded_cutoff_nm", _CUTOFF_A),
    "cut": ("setup.nonbonded_cutoff_nm", _CUTOFF_A),
    "rcoulomb": ("setup.nonbonded_cutoff_nm", _CUTOFF_NM),
    "rvdw": ("setup.nonbonded_cutoff_nm", _CUTOFF_NM),
    "nonbondedcutoff": ("setup.nonbonded_cutoff_nm", _CUTOFF_NM),
    "switchdist": ("setup.switch_distance_nm",
                   "in nm, where NAMD's switchdist is in angstroms: 10 angstroms is 1.0 nm"),
    "timestep_ps": ("simulation.timestep_fs", "in fs, not ps: 0.002 ps is 2 fs"),
    "temperature": ("simulation.temperature_K",
                    "the thermostat's, in kelvin; NAMD's temperature is "
                    "setup.temperature_K, the starting velocities' temperature"),
    "langevintemp": ("simulation.temperature_K", "the thermostat's, in kelvin"),
    "langevindamping": ("simulation.friction_per_ps", "in 1/ps"),
    "tolerance": ("simulation.minimize_tolerance_kjmol_per_nm",
                  "the minimizer's, in kJ/mol/nm"),
    "emtol": ("simulation.minimize_tolerance_kjmol_per_nm", "the minimizer's, in kJ/mol/nm"),
    "maxcyc": ("simulation.minimize_max_iterations", _MINIMIZE_STEPS),
    "nsteps_em": ("simulation.minimize_max_iterations", _MINIMIZE_STEPS),
    "reportinterval": ("simulation.state_interval_steps", _ENERGIES_EVERY),
    "salt": ("setup.ion_concentration_M", _CONC),
    "ionic_strength": ("setup.ion_concentration_M", _CONC),
    "ion_conc": ("setup.ion_concentration_M", _CONC),
    "hydrogenmass": ("setup.hydrogen_mass_amu", "in amu, at most 4.032"),
    "water": ("setup.water_model", "the water model, as tip3p; keep_water keeps a "
                                   "crystal structure's waters"),
}
#: Names matched only as written: a lower-case `t` is a time, not a
#: temperature.
_MEANT_AS_WRITTEN: dict[str, tuple[str, str]] = {
    "T": ("simulation.temperature_K", "the thermostat's, in kelvin"),
}


def meant_elsewhere(key: str, valid: set[str], context: str = "") -> tuple[str, str] | None:
    """The setting ``key`` means, as it is named where ``key`` was given
    (bare in its own block, `block.name` from another), and what to know of
    it: another program's name for it, a run's step count, a stage's length
    as a time, a temperature, or a setting of the other block; None where
    none is meant or the setting is not offered there."""
    here = context.split()[-1] if context else ""
    meant = (_MEANT_AS_WRITTEN.get(key) or _MEANT_ELSEWHERE.get(key.lower().replace("-", "_"))
             or (_RUN_STEP_COUNT if _a_run_s_step_count(key) else None)
             or _a_stage_s_length(key))
    if meant and here in _ONLY_FROM.get(key.lower(), ()):
        meant = None
    if not meant and here in ("setup", "simulation") and _a_temperature(key):
        meant = _temperature_meant(key, here)
    if not meant and here in ("setup", "simulation"):
        # A setting of the other block, written in this one.
        other = "simulation" if here == "setup" else "setup"
        theirs = {n.lower(): n for n in PHASE_SCHEMAS[other].field_names()}
        if key.lower() in theirs and key.lower() not in {v.lower() for v in valid}:
            meant = (f"{other}.{theirs[key.lower()]}", f"a {other} setting")
    if not meant:
        return None
    block, name = meant[0].split(".", 1)
    if here == block and name in valid:
        return name, meant[1]
    # Only between the two blocks a run's settings are split across: in
    # `analysis`, `dt` is more likely the time between frames.
    if here in ("setup", "simulation") and here != block:
        return meant[0], meant[1]
    if not here and name in valid:
        return name, meant[1]
    return None


def _suggest(key: str, valid: set[str], context: str = "") -> str:
    """Return a ' (did you mean X?)' suffix if a close match exists.

    A name another MD program gives the setting is said with what it means
    here, and its unit where that differs (`_MEANT_ELSEWHERE`). Then
    case-insensitive: a pure case mismatch (``pH`` vs ``ph``) is one of
    the most common config typos and short keys fall below difflib's
    default ratio when case differs, so case-folded matches are checked
    first, then fall back to fuzzy matching. For a setup or simulation
    option, the nearest name is offered only where `_offered_by_spelling`
    allows it, and nothing otherwise: a guard that dropped it and offered
    the next nearest would offer a worse one.
    """
    meant = meant_elsewhere(key, valid, context)
    if meant:
        return f" (did you mean '{meant[0]}', {meant[1]}?)"
    # Exact case-insensitive match first (handles pH -> ph, PH -> ph, etc.)
    lower_map = {v.lower(): v for v in valid}
    if key.lower() in lower_map and lower_map[key.lower()] != key:
        return f" (did you mean '{lower_map[key.lower()]}'?)"
    # Fuzzy match on the case-folded forms
    here = context.split()[-1] if context else ""
    run_s = here in ("setup", "simulation")
    if run_s:
        # NTP is NPT's other name; spelling offered it NVT.
        if "ntp" in _tokens(key):
            key = "_".join("npt" if t == "ntp" else t for t in _tokens(key))
    matches = difflib.get_close_matches(
        key.lower(), list(lower_map.keys()), n=1, cutoff=0.6
    )
    if not matches:
        return ""
    offered = lower_map[matches[0]]
    if not run_s:
        return f" (did you mean '{offered}'?)"
    if not _offered_by_spelling(offered, key):
        return ""
    unit = unit_to_say(offered, key)
    return f" (did you mean '{offered}'{', ' + unit if unit else ''}?)"


def unit_to_say(setting: str, key: str) -> str:
    """What ``setting``'s name says of its unit, where ``key``, spelled near
    it, gives none (`solvent_padding` for `solvent_padding_nm`: "in nm");
    otherwise nothing."""
    if _tokens(key)[-1:] and _tokens(key)[-1] in _UNITS:
        return ""
    if setting.lower().endswith("_per_ps"):
        return "in 1/ps"
    return _UNIT_SAID.get(_tokens(setting)[-1], "")


def _did_you_mean(name: str | None) -> str:
    return f" (did you mean '{name}'?)" if name else ""


#: Settings whose values are names of things, not words: another name a
#: letter away is another thing (`POPG`, `POPE`; `charmm36m`, `charmm36`),
#: so only the same name in another case or punctuation, or one listed in
#: `_VALUE_ALSO`, is offered.
_VALUES_ARE_NAMES = {"ensemble", "membrane", "forcefield"}
#: Other names of a value, by setting, letters and digits only; None where
#: none is what was meant (`bonds` may be those to hydrogen, or all).
_VALUE_ALSO: dict[str, dict[str, str | None]] = {
    "ensemble": {"ntp": "npt"},
    "forcefield": {"charm36": "charmm36", "charmm36xml": "charmm36",
                   "amber14sb": "amber14", "ff14sb": "amber14", "amberff14sb": "amber14",
                   "amber14all": "amber14", "amber14allxml": "amber14"},
    "constraints": {"bond": None, "bonds": None, "angle": None, "angles": None},
    "box_shape": {"cubic": "cube", "truncatedoctahedron": "octahedron",
                  "rhombicdodecahedron": "dodecahedron", "decahedron": None,
                  "icosidodecahedron": None, "cuboctahedron": None,
                  "octadecahedron": None},
    "nonbonded_method": {"spme": "PME", "cutoffaperiodic": "CutoffNonPeriodic",
                         "cutoffnperiodic": None},
    "integrator": {"varlangevin": "variable_langevin", "mtslangevin": None},
    "heterogens": {"kept": "keep", "dropped": "drop"},
    "mode": {"serial": "sequential"},
    "figure_width": {"single": "single_column", "double": "double_column"},
    "figure_colours": {"grey": "greyscale", "gray": "greyscale"},
}


def value_meant(setting: str, given: str, offered: Any) -> str | None:
    """The accepted value ``given`` misspells or is another name of, or
    None.

    A value a letter or two away can be another thing altogether, and is
    accepted once put in: `nve` was offered `nvt`, `cutoff` `NoCutoff`,
    `gpu` `CPU`, `POPG` `POPE`. So a name (`_VALUES_ARE_NAMES`) is never
    matched by spelling; a value in capitals (`PME`, `CPU`) only by the same
    letters in another order; and a word where it is nearly the same and
    not the other's opposite."""
    def bare(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", text.lower())

    name = bare(given)
    values = {bare(str(value)): str(value) for value in offered}
    if setting == "integrator" and name not in values:
        # OpenMM's class names (`LangevinMiddleIntegrator`).
        name = name.removesuffix("integrator")
    also = _VALUE_ALSO.get(setting, {})
    if name in also:
        return also[name]
    if name in values:
        return values[name]
    if setting in _VALUES_ARE_NAMES:
        return None
    same = [v for v in values if sorted(v) == sorted(name)]
    if same:
        return values[same[0]] if len(same) == 1 else None
    near = difflib.get_close_matches(
        name, [v for v, said in values.items() if not said.isupper()], n=1, cutoff=0.8)
    if not near or _opposite(name, near[0]):
        return None
    if near[0] == "cutoffperiodic" and not re.fullmatch(r"[cutof]*p(?!.*pme).*", name):
        # `CutoffAperidic`, `CutoffPeriodicPME`: another boundary or method.
        return None
    return values[near[0]]


def _opposite(one: str, other: str) -> bool:
    """Whether the two differ by a "no", "non" or "un", wherever it is
    (`cutoff`, `nocutoff`; `validated`, `unvalidated`)."""
    return any(part in ("no", "non", "un")
               for tag, a, b, c, d in difflib.SequenceMatcher(None, one, other).get_opcodes()
               if tag != "equal" for part in (one[a:b], other[c:d]))


def why_not_offered(setting: str, given: str) -> str:
    """What to know where none of a setting's values is what was meant."""
    name = re.sub(r"[^a-z0-9]", "", given.lower())
    if setting == "forcefield" and re.match(r"(charm+|c)36m", name):
        return (" `charmm36` here is a release without the CHARMM36m protein parameters; "
                "other force-field files are given with `force_field`.")
    if setting == "ensemble" and name in ("nve", "nph", "microcanonical"):
        return " Every stage holds a temperature."
    if setting == "membrane":
        return (" Each of these is zwitterionic, with no net charge, and a membrane is made of "
                "one lipid.")
    return ""


def _rewrapped(exc: Exception) -> dict[str, Any]:
    """Keyword arguments that carry an inner refusal's identity outward.

    Four places here catch a more specific error -- from the umbrella
    expansion, the alias settling -- and re-raise it as a ``ConfigError``
    so a caller has one thing to catch. The message survives that;
    without this the code would not, and the outer refusal would say only
    that something in the config was wrong.

    Where the inner exception carries no code, the result is empty and the
    outer refusal falls to its own default, which is what it did before.
    """
    from fastmdxplora.refusals import Refusal

    inner = getattr(exc, "refusal", None)
    if not isinstance(inner, Refusal) or inner.code == "unclassified":
        return {}
    return {"code": inner.code, **inner.details}


def _suggestion_only(key: str, valid: set[str], context: str = "") -> str | None:
    """The nearest valid name, without the sentence `_suggest` wraps it in.

    `_suggest` returns " (did you mean 'ph'?)" because that is what belongs
    in the middle of a message. A caller reading the refusal's details wants
    the name alone: it is going to put it in a config file, not in a
    sentence. Both read the same matcher, so they cannot disagree about
    what the nearest name is.
    """
    suffix = _suggest(key, valid, context)
    if not suffix:
        return None
    return suffix.split("'")[1]


def _type_name(t: type | tuple[type, ...]) -> str:
    if isinstance(t, tuple):
        return " or ".join(_friendly_type(x) for x in t)
    return _friendly_type(t)


def _friendly_type(t: type) -> str:
    return {
        str: "string",
        int: "integer",
        float: "number",
        bool: "true/false",
        list: "list",
        dict: "mapping",
    }.get(t, t.__name__)


def _check_type(value: Any, expected: type | tuple[type, ...]) -> bool:
    """Type check with YAML-friendly coercions.

    YAML parses ``1`` as int and ``1.0`` as float. A field declared
    ``float`` should accept an int (``temperature_K: 300`` is fine), so
    int is accepted wherever float is allowed. bool is rejected where
    int/float is expected (YAML ``true`` is a Python bool, which is an
    int subclass — without this guard ``ph: true`` would pass an int
    check).
    """
    # bool is a subclass of int — handle it explicitly so numeric fields
    # don't silently accept booleans.
    allowed = expected if isinstance(expected, tuple) else (expected,)
    if isinstance(value, bool):
        return bool in allowed
    # int acceptable wherever float is expected
    if isinstance(value, int) and (float in allowed or int in allowed):
        return True
    if isinstance(value, float) and float in allowed:
        return True
    return isinstance(value, allowed)


#: Fields whose values a later, more specific check refuses better than a
#: generic one can. Kept as a list rather than a flag on the field, because
#: it is a fact about this module's ordering and not about the schema.
_CHECKED_MORE_FULLY_LATER = frozenset({
    ("analysis", "include"),
    ("analysis", "exclude"),
})



def _check_bounds(value: Any, fld: Any, *, key: str, context: str) -> None:
    """Refuse a number the world does not have.

    `choices` refuses a name the software does not know. This refuses a
    value outside what the quantity can be: a pH of 25, a negative
    duration, a concentration below zero. Those are not strict readings of
    a setting, they are readings of nothing.

    Only where the bound is a fact. A 10 fs timestep is unstable for almost
    every system and is not impossible, so it has no upper bound -- a
    guessed one would refuse somebody's legitimate coarse-grained run, and
    the runner already refuses an integration that blows up, which is the
    honest place for that judgement.

    The message says what the bound is and why, because "out of range" with
    no range is a refusal a caller cannot act on.
    """
    low = getattr(fld, "minimum", None)
    high = getattr(fld, "maximum", None)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return
    if not math.isfinite(value):
        # `.nan` and `.inf` are numbers to YAML and to every comparison
        # below, which a NaN passes whatever the bound: `ph: .nan` was
        # prepared at a pH of NaN. No setting is any of them.
        raise ConfigError(
            f"{context} option '{key}' is {value}, which is not a value it "
            "can have: give a finite number.",
            code="config.option.out_of_range",
            option=key, context=context, given=str(value), minimum=low,
            maximum=high,
        )
    if low is None and high is None:
        return

    if low is not None and getattr(fld, "exclusive_minimum", False) and value <= low:
        raise ConfigError(
            f"{context} option '{key}' is {value}; it must be above {low}.",
            code="config.option.out_of_range",
            option=key, context=context, given=value, minimum=low, maximum=high,
        )
    if low is not None and value < low:
        raise ConfigError(
            f"{context} option '{key}' is {value}, below the smallest value "
            f"it can have ({low}).",
            code="config.option.out_of_range",
            option=key, context=context, given=value, minimum=low, maximum=high,
        )
    if high is not None and value > high:
        raise ConfigError(
            f"{context} option '{key}' is {value}, above the largest value "
            f"it can have ({high}).",
            code="config.option.out_of_range",
            option=key, context=context, given=value, minimum=low, maximum=high,
        )


def _check_choices(value: Any, fld: Any, *, key: str, context: str) -> None:
    """Refuse a value the schema does not list, the way the parser does.

    The schema names the accepted values for nine settings and argparse
    rejects anything else on all nine. This checked the field's *name* and
    its *type* and stopped, so `box_shape: dodecahedran` validated here,
    survived PDBFixer and force-field construction, and died inside OpenMM's
    `addSolvent` several minutes later with a message about neither the
    setting nor the typo.

    Which is the failure this module's own docstring names: "a typo'd config
    that silently runs with defaults is the worst failure mode in science...
    so nothing is silently ignored". It was true of unknown keys and not of
    known keys carrying unknown values.

    A list field is checked element by element -- `analysis.include` names
    the twenty-three analyses, and one misspelling in a list of six should
    say which.
    """
    if not getattr(fld, "choices", None):
        return
    if (context, key) in _CHECKED_MORE_FULLY_LATER:
        # `analysis.include` and `analysis.exclude` have a refusal further
        # down that names the analysis, offers the three nearest, and says
        # what the list is for. A generic "does not accept" firing first
        # would replace a better message with a worse one.
        return
    # A value withdrawn from the choices is still one the software knows: an
    # older study's record may hold it, and a new study naming it is refused
    # by that value's own check, with its reason.
    known = set(fld.choices) | set(getattr(fld, "withdrawn", ()))
    given = value if fld.type is list and isinstance(value, list) else [value]
    for item in given:
        if item in known:
            continue
        where = f"{context} option '{key}'"
        meant = value_meant(key, str(item), fld.choices)
        raise ConfigError(
            f"{where} does not accept {item!r}"
            f"{_did_you_mean(meant)}. "
            f"Accepted values: {', '.join(str(c) for c in fld.choices)}."
            f"{'' if meant else why_not_offered(key, str(item))}",
            code="config.option.not_permitted",
            option=key, context=context, given=item,
            permitted=list(fld.choices),
            suggestion=meant,
        )


def _validate_block(
    block: dict[str, Any],
    schema: PhaseSchema,
    *,
    context: str,
) -> None:
    """Validate one phase block (or the top-level scalars) against a schema."""
    valid = schema.field_names()
    for key, value in block.items():
        if key not in valid:
            raise ConfigError(
                f"Unknown {context} option '{key}'{_suggest(key, valid, context)}. "
                f"Valid options: {', '.join(sorted(valid))}.",
                code="config.option.unknown",
                option=key, context=context, permitted=sorted(valid),
                suggestion=_suggestion_only(key, valid, context),
            )
        fld = schema.get(key)
        assert fld is not None  # guaranteed by the membership check
        if value is None:
            # Explicit null is allowed — means "use the default".
            continue
        if not _check_type(value, fld.type):
            raise ConfigError(
                f"{context} option '{key}' should be {_type_name(fld.type)}, "
                f"got {type(value).__name__} ({value!r}).",
                code="config.option.wrong_type",
                option=key, context=context,
                expected_type=_type_name(fld.type),
                found_type=type(value).__name__,
            )
        _check_choices(value, fld, key=key, context=context)
        _check_bounds(value, fld, key=key, context=context)


def _validate_phase_list(value: Any, *, field_name: str) -> None:
    """Validate top-level include/exclude phase names after type checking."""
    if value is None:
        return
    unknown = [phase for phase in value if not isinstance(phase, str) or phase not in VALID_PHASES]
    if unknown:
        valid = ", ".join(PHASE_KEYS)
        raise ConfigError(
            f"Top-level '{field_name}' contains unknown phase(s): "
            f"{', '.join(repr(p) for p in unknown)}. Valid phases: {valid}.",
            code="config.phase.unknown",
            option=field_name, given=list(unknown), permitted=list(PHASE_KEYS),
        )


def _split_on_commas(value: Any) -> Any:
    """A comma-separated list written where a list was expected.

    `--include setup,simulation` and `--analyses rmsd,rmsf` are how most
    command-line tools take a list, and argparse takes these as one string.
    No phase or analysis name contains a comma, so there is nothing ambiguous
    to resolve: the alternative is refusing a spelling whose meaning is plain,
    which is a puzzle rather than a safeguard.
    """
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, list):
        return value
    if not any(isinstance(item, str) and "," in item for item in items):
        return value

    out: list[Any] = []
    for item in items:
        if isinstance(item, str) and "," in item:
            out.extend(part.strip() for part in item.split(",") if part.strip())
        else:
            out.append(item)
    return out



#: Every group of spellings that name one thing, in one place. A second
#: list of them would be a second place to forget one, which is the defect
#: this whole mechanism exists to end.
#:
#: `tests/test_the_config_asks_for_less.py` reads this and checks the
#: invariant a sweep of the source found broken exactly once: any filter
#: that names one member of a group must name all of them. A reader that
#: knows one spelling finds nothing; a *filter* that knows one spelling
#: leaves the other behind, which is the same defect wearing a mirror.
#:
#: `select_atoms` is absent because the name it settles to depends on which
#: variable is being biased; that pairing is resolved below through
#: `with_general_selection_names`, which owns the mapping.
ALIAS_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"prepared_from", "setup_from"}),
    frozenset({"ligand_name", "ligand_resname"}),
    frozenset({"centres", "centers"}),
    frozenset({"selection_a", "select_atoms_a"}),
    frozenset({"selection_b", "select_atoms_b"}),
)


#: Spellings that name one thing. Each entry is (established, general): the
#: first is what the code inside this package has always called it, the
#: second is the word a user is likely to arrive knowing. Given both and
#: they differ, the established name wins -- which is what
#: `docs/selections.md` already promises for the role-specific selection
#: names, applied here to every pair rather than to one of them.
_ONE_THING_TWO_WORDS: dict[str, tuple[tuple[str, str], ...]] = {
    "simulation": (("prepared_from", "setup_from"),),
    "setup": (("ligand_name", "ligand_resname"),),
    "analysis": (("selection", "select_atoms"),),
}

#: Pairs settled inside a biasing block, whichever block it is.
_ONE_THING_TWO_WORDS_IN_A_BIASING_BLOCK: tuple[tuple[str, str], ...] = (
    ("ligand_resname", "ligand_name"),
    # British and American, and both were already accepted -- by every
    # reader except one filter in the runner, which stripped `centres`
    # from the spec it forwards and left `centers` behind to be carried
    # into a collective-variable plan that has no such key.
    ("centres", "centers"),
    ("selection_a", "select_atoms_a"),
    ("selection_b", "select_atoms_b"),
)

#: The biasing blocks, which additionally carry a selection whose role name
#: depends on which variable is being biased.
_BIASING_BLOCKS = ("umbrella", "steered", "metadynamics")


def _mirror(block: dict[str, Any], established: str, general: str) -> None:
    """Leave both spellings present and equal, or leave both absent.

    Resolving to one name would only move the problem: every reader would
    then have to know which one won. Writing both means a reader cannot
    pick the absent one, because there is no absent one.
    """
    if established in block and block[established] is not None:
        block.setdefault(general, block[established])
        block[general] = block[established]
    elif general in block and block[general] is not None:
        block[established] = block[general]


def _settle_the_words_that_mean_one_thing(data: dict[str, Any]) -> None:
    """Make every alias pair agree, once, before anything reads them.

    Three defects in one week came from a block with two spellings and two
    readers that each knew one. The reader accepted a spelling the validator
    did not; a rename left two readers behind; and the seeding hand-off read
    `site_selection` off a block that said `select_atoms`, handed MDTraj an
    empty string, and lost a two-and-a-half-hour steered pull to a parser
    error naming column one.

    Each was fixed where it was found, which is how the same defect happened
    three times. The translation existed -- `with_general_selection_names` --
    but it ran inside the PLUMED builder, so whichever readers happened to go
    through that path were correct and the rest were not.

    Settled here instead, for the reason the umbrella expansion below is
    settled here: every route into the software gets it, rather than each
    reader remembering to ask.
    """
    # `_THE_ONE_SELECTION` is imported rather than restated. Duplicating the
    # variable-to-role mapping would create a second place for it to be
    # wrong, which is the defect this function exists to stop.
    from fastmdxplora.simulation.metadynamics import (
        _THE_ONE_SELECTION,
        with_general_selection_names,
    )

    for phase, pairs in _ONE_THING_TWO_WORDS.items():
        block = data.get(phase)
        if isinstance(block, dict):
            for established, general in pairs:
                _mirror(block, established, general)

    simulation = data.get("simulation")
    if not isinstance(simulation, dict):
        return
    for name in _BIASING_BLOCKS:
        block = simulation.get(name)
        if block not in (None, False) and not isinstance(block, dict):
            # Named, rather than read on as if it were a mapping -- which
            # listed a string's characters as unknown settings.
            raise ConfigError(
                f"`simulation.{name}` is a block of settings and was given "
                f"{type(block).__name__} {str(block)[:60]!r}. Write it as a "
                "mapping: in a config, its settings indented under it; on the "
                f"command line, --simulate-{name} "
                "'{collective_variable: distance, from: 0.3, to: 1.5}'.",
                code="config.option.wrong_type")
        if not isinstance(block, dict):
            continue
        for established, general in _ONE_THING_TWO_WORDS_IN_A_BIASING_BLOCK:
            _mirror(block, established, general)
        variable = str(block.get("collective_variable", "")).lower()
        if not variable or "select_atoms" not in block:
            continue
        try:
            resolved = with_general_selection_names(dict(block), variable)
        except ValueError as exc:
            # A two-group variable given a bare `select_atoms`, or a
            # variable that takes no selection at all. Both are real
            # mistakes, and refusing them while reading the file is far
            # better than refusing them after a preparation has run.
            raise ConfigError(str(exc), **_rewrapped(exc)) from exc
        block.update(resolved)
        # And back the other way, so the general word carries the value that
        # won rather than the one it lost with. Given both spellings the
        # role name wins, which `docs/selections.md` promises; leaving
        # `select_atoms` holding the loser would keep a reader of the
        # general word reading something the study did not mean.
        role = _THE_ONE_SELECTION.get(variable)
        if role and block.get(role) is not None:
            block["select_atoms"] = block[role]


def normalise_config(data: dict[str, Any]) -> dict[str, Any]:
    """Settle spellings that have one meaning, before anything is checked.

    Three kinds. Alias pairs are made to agree, so no reader can pick the
    spelling that happens to be absent. Empty phase blocks and comma-joined
    lists are given the shape the validator expects. An umbrella block is
    expanded into its windows. Each was found by writing a config by hand and
    having it refused, or -- in the seeding case -- accepted and then failed
    on hours later. None is a judgement about what the author meant; each is
    a single unambiguous reading.
    """
    # A phase block present but empty. `analysis:` with nothing under it means
    # "run the analysis phase with its defaults" -- which is exactly what
    # leaving the key out entirely does, so refusing one and accepting the
    # other made two spellings of the same intent behave differently. An
    # option set to null is already read as "use the default"; a block is the
    # same statement one level up. A block of the wrong *type* -- a number, a
    # list -- is still a real mistake and still refused.
    for phase in PHASE_KEYS:
        if phase in data and data[phase] is None:
            data[phase] = {}

    for field in ("include_phase", "exclude_phase", "include", "exclude"):
        if field in data:
            data[field] = _split_on_commas(data[field])

    analysis = data.get("analysis")
    if isinstance(analysis, dict):
        for field in ("include", "exclude"):
            if field in analysis:
                analysis[field] = _split_on_commas(analysis[field])

    # One written in its one system's own block is the study's, before its
    # words are settled: they are settled in the study's blocks.
    from fastmdxplora.simulation.umbrella import _the_one_system_s_umbrella, expand_umbrella

    try:
        lifted = _the_one_system_s_umbrella(data)
    except ValueError as exc:
        raise ConfigError(str(exc), **_rewrapped(exc)) from exc
    if lifted is not data:
        data.clear()
        data.update(lifted)
    _settle_the_words_that_mean_one_thing(data)

    # An umbrella block describes a set of windows; everything downstream runs
    # one system at a time, so the block becomes one `systems` entry per
    # window. This lived in `load_config_file`, under a comment saying the
    # point was that "every route into the software -- command line, Python,
    # the GUI -- gets the same expansion rather than each remembering to ask
    # for it". It was in the one route that reads a file. `config_data=` is
    # the CLI's own path and the documented Python-API shape, and there a
    # five-window study became one run with the block unexpanded, and
    # `continue_on_error` silently flipped from False to True.
    #
    # Here instead, because `validate_config` calls this and both routes call
    # that -- and in place, because a caller holding the dict keeps the dict
    # it passed in.
    try:
        expanded = expand_umbrella(data)
    except ValueError as exc:
        raise ConfigError(str(exc), **_rewrapped(exc)) from exc
    if expanded is not data:
        data.clear()
        data.update(expanded)

    return data


def read_as_the_analyses_that_ran(data: dict[str, Any], study: str | Path | None) -> None:
    """A study's record written with both ``analysis.include`` and
    ``analysis.exclude``: the analyses left out by name and, beside them,
    the plan they resolved to. That plan is what ran, so it is read as the
    record's (``exclude`` dropped) and the study is not refused; said in the
    log of the study at ``study``, the folder it is in now, since a run it
    starts runs the plan, which the image check joins, its exclusion not
    kept. The record is read before the study's log is attached, so the
    line is held for it (:func:`fastmdxplora.utils.logging.log_in_the_study_s_log`);
    on the console alone where the study is not known. The folder the
    record names (``output``) is where the study was, not where it is: a
    copied study's line was held for its old folder and said nowhere."""
    analysis = data.get("analysis")
    if not (isinstance(analysis, dict) and analysis.get("include") and analysis.get("exclude")):
        return
    left = analysis.pop("exclude")
    named = [str(name) for name in left] if isinstance(left, list) else [str(left)]
    from fastmdxplora.utils.logging import log_in_the_study_s_log

    what = (f"lists the analyses that ran and those left out ({', '.join(named)}); "
            "it is read as the analyses that ran"
            + (", which the image check joins, its exclusion not kept"
               if "image_check" in named else "") + ".")
    log_in_the_study_s_log(
        "config", "The study's record " + what, study,
        in_a_run=f"The record of the study this run is one of ({study}) " + what)


def validate_config(data: dict[str, Any], *, require_systems: bool = False,
                    as_record: bool = False, study: str | Path | None = None,
                    carried_on: bool = False, phases: list[str] | None = None,
                    being_built: bool = False) -> None:
    """Strictly validate a parsed config dict against the schema.

    Parameters
    ----------
    data : dict
        The parsed config.
    require_systems : bool, default False
        If True, the config must define a non-empty ``systems`` list.
        The full pipeline (CLI / BatchExplorer) sets this; unit tests that
        validate fragments leave it False.
    being_built : bool, default False
        A config opened to be edited rather than run: the Config Builder
        holds a block a field at a time, so a setting that a study must
        have before it starts (a metadynamics `sigma`) is not asked for
        yet. Everything else is checked as always, a misspelt setting
        included.
    as_record : bool, default False
        The config is a study's record, read to report or analyse what ran
        rather than to run it: a choice refused since (an integrator with no
        thermostat) describes the study and is not refused again.
    study : path, optional
        The folder the study whose record this is is in now, where known:
        a line about its record is said in its log
        (:func:`read_as_the_analyses_that_ran`).
    carried_on : bool, default False
        The study was begun before and is resumed: its stopping rule is held
        only to what a study was held to then.
    phases : list of str, optional
        The phases this call runs, where it names them in place of the
        config's own. Only a stopping rule is judged by them.

    Raises
    ------
    ConfigError
        On unknown top-level keys, unknown per-phase keys, type
        mismatches, mutually-exclusive include/exclude, a missing
        ``systems`` list (when required), or a malformed execution block.
    """
    canonical_phase_keys(data)
    # Spellings with one meaning are settled first, so the checks below judge
    # what the author meant rather than how they typed it.
    normalise_config(data)

    # Top-level keys: scalar fields + phase block names
    for key in data:
        if key not in TOP_LEVEL_KEYS:
            raise ConfigError(
                f"Unknown top-level key '{key}'{_suggest(key, TOP_LEVEL_KEYS)}. "
                f"Valid: {', '.join(sorted(TOP_LEVEL_KEYS))}.",
                code="config.option.unknown",
                option=key, context="top-level",
                permitted=sorted(TOP_LEVEL_KEYS),
                suggestion=_suggestion_only(key, set(TOP_LEVEL_KEYS)),
            )

    # Validate the top-level scalar fields (output, verbose, include,
    # exclude). Phase blocks and batch keys (systems/sweep/execution)
    # have their own structure and are validated separately below.
    from fastmdxplora.config.schema import BATCH_KEYS, EXECUTION

    top_scalars = {
        k: v for k, v in data.items()
        if k not in PHASE_KEYS and k not in BATCH_KEYS
    }
    _validate_block(top_scalars, TOP_LEVEL, context="top-level")

    if data.get("decisions") is not None:
        _check_decisions(data["decisions"])

    # include / exclude mutual exclusion
    if data.get("include_phase") and data.get("exclude_phase"):
        raise ConfigError(
            "Config sets both 'include_phase' and 'exclude_phase' (written "
            "earlier as 'include' and 'exclude') at the top level; they are "
            "mutually exclusive: give the phases to run, or the phases to "
            "leave out.",
            code="config.option.conflicting",
            options=["include_phase", "exclude_phase"], context="top-level",
        )
    _validate_phase_list(data.get("include_phase"), field_name="include_phase")
    _validate_phase_list(data.get("exclude_phase"), field_name="exclude_phase")

    # `systems` is the canonical (and required) way to specify input.
    if require_systems and not data.get("systems"):
        raise ConfigError(
            "Config must define a `systems:` list (the canonical way to "
            "specify input). Each entry needs a `system` that is a PDB "
            "identifier to fetch or a path to a structure file that "
            "exists -- taken from the request, not invented. An `id` is "
            "optional and is numbered if absent:\n"
            "  systems:\n"
            "    - {system: <PDB id or path>}\n"
            "If the request names no structure, there is nothing to put "
            "here and the study cannot be written.",
            code="config.option.missing_companion",
            option="systems", requires=["systems"],
        )

    # A study read, reported or carried on is not held to what its analyses
    # recorded: a swept value names its runs' folders, and a reading keeps
    # beside its settings what this release refuses. Each run is held to it.
    from fastmdxplora.simulation.stopping import phases_of

    analysed = not (as_record or carried_on or set(
        phases_of(data) if phases is None else phases) <= {"report"})

    # Validate batch keys (systems / sweep) via the batch layer.
    if data.get("systems") is not None or data.get("sweep") is not None:
        from fastmdxplora.batch.sweep import (
            SweepError,
            normalize_summary_for_validation,
        )
        try:
            normalize_summary_for_validation(data)
        except SweepError as exc:
            raise ConfigError(str(exc), **_rewrapped(exc)) from exc
        # The structure is right; now what each entry and each swept value
        # says, held to the same schema as the top-level blocks. Neither was
        # read by anything but the run: `simulation: {temprature_K: 350}` in
        # an entry ran at 300 K, and a swept pH of 25 was prepared at 25.
        if isinstance(data.get("systems"), list):
            _check_system_entries(
                data["systems"],
                study_analysis=data.get("analysis")
                if isinstance(data.get("analysis"), dict) else None,
                being_built=being_built, as_record=as_record, analysed=analysed)
        if isinstance(data.get("sweep"), dict):
            _check_sweep_values(data["sweep"], data.get("systems"), data,
                                analysed=analysed)

    # Validate the execution block (parallelism settings)
    if data.get("execution") is not None:
        execution = data["execution"]
        if not isinstance(execution, dict):
            raise ConfigError(
                f"The 'execution' block must be a mapping, "
                f"got {type(execution).__name__}.",
                code="config.option.wrong_type",
                option="execution", context="top-level",
                expected_type="mapping", found_type=type(execution).__name__,
            )
        # `mode` used to be checked against a hand-written pair here, beside
        # a schema that named the same pair in prose and declared no
        # `choices`. It has the tuple now, so `_check_choices` refuses it on
        # the same terms as every other setting -- and argparse offers the
        # same two, from the same tuple.
        _validate_block(execution, EXECUTION, context="execution")

    # Validate each per-phase block
    for phase in PHASE_KEYS:
        if phase not in data:
            continue
        block = data[phase]
        if not isinstance(block, dict):
            raise ConfigError(
                f"The '{phase}' block must be a mapping of options, "
                f"got {type(block).__name__}.",
                code="config.option.wrong_type",
                option=phase, context="top-level",
                expected_type="mapping", found_type=type(block).__name__,
            )
        _validate_block(block, PHASE_SCHEMAS[phase], context=f"{phase}")
        _check_phase_values(phase, block, context=phase)

    # The umbrella block is a mapping inside the simulation block, so the
    # phase schema sees one key and looks no further. Everything inside it
    # went unchecked: `minimum_ovelap: 0.15` was accepted, ignored, and the
    # study stitched at the default while its author believed otherwise.
    simulation = data.get("simulation")
    # An integrator that cannot hold the temperature every stage asks for,
    # or Brownian dynamics too weakly damped for its step, refused with the
    # config rather than at the first step of a run: for each run the study
    # expands to, and only where the simulation phase runs, so a record of
    # an older study can still be read and reported.
    if not as_record:
        _check_integrators(data)
    if isinstance(simulation, dict):
        _check_restraints(simulation, where="")
    if isinstance(simulation, dict) and isinstance(simulation.get("umbrella"), dict):
        from fastmdxplora.simulation.umbrella import check_umbrella_keys

        check_umbrella_keys(simulation["umbrella"])
    if not as_record:
        from fastmdxplora.simulation.stopping import phases_of

        begins = {"setup", "simulation"} & set(phases_of(data) if phases is None else phases)
        _check_biasing_blocks_everywhere(data, for_a_run=not being_built,
                                         swept=bool(begins) and not carried_on)

    # analysis include/exclude mutual exclusion (nested)
    if as_record:
        read_as_the_analyses_that_ran(data, study)
    analysis = data.get("analysis", {})
    if isinstance(analysis, dict) and analysis.get("include") and analysis.get("exclude"):
        raise ConfigError(
            "The 'analysis' block sets both 'include' and 'exclude'; "
            "they are mutually exclusive.",
            code="config.option.conflicting",
            options=["include", "exclude"], context="analysis",
        )
    if isinstance(analysis, dict):
        if as_record:
            # A study's own record, saved listing the reweighting pass:
            # read as the analyses it names. A Config written by hand that
            # names it is refused below, as before.
            without_the_reweighting_pass(analysis)
        _check_analysis_names(analysis)
        _check_analysis_options(
            analysis, context="analysis",
            as_record=as_record or being_built, analysed=analysed,
            # An entry's `options` replaces the study's for that analysis,
            # so a study block every entry replaces is read by no run and
            # is not held to what a complete block needs.
            replaced=_analyses_every_entry_gives(data))

    # A stopping rule the study cannot keep is refused with the rest of the
    # config, so `fastmdx check-config`, the GUI and the Agent's repair loop
    # see it; the batch layer checks it again with the phases a call asks for.
    own_rule = isinstance(simulation, dict) and simulation.get("stop_when") is not None
    from fastmdxplora.simulation.stopping import rule_in_part

    if own_rule or (require_systems and rule_in_part(data)):
        from fastmdxplora.refusals import StudyError
        from fastmdxplora.simulation.stopping import check_study, targets_of

        try:
            if require_systems:
                check_study(data, carried_on=carried_on or as_record, phases=phases)
            elif isinstance(simulation["stop_when"], dict):
                targets_of(simulation["stop_when"])
        except ConfigError:
            raise
        except StudyError as exc:
            raise ConfigError(str(exc), **_rewrapped(exc)) from exc

    # Last: what holds between settings, for each run as it will be made,
    # its system's block and its sweep values over the top-level blocks.
    begins = {"setup", "simulation"} & set(phases_of(data) if phases is None else phases)
    _check_each_run(data, as_record=as_record, begins=bool(begins) and not (
        # Opened to be edited: refused where it would run.
        carried_on or being_built))


#: The keys a `systems` entry may hold: its structure, its name, and a
#: block for each phase that overrides the top-level one for it alone.
SYSTEM_ENTRY_KEYS = ("system", "id", *PHASE_KEYS)

#: Settings that answer one question between them, by their dotted names.
#: Given both, the runner reads one and drops the other without a word, so a
#: study, a system entry or your defaults that gives one has given the
#: setting, whichever spelling it used.
SAME_SETTING: tuple[frozenset[str], ...] = (
    frozenset({"simulation.pressure_bar", "simulation.pressure_atm"}),
    frozenset({"simulation.nvt_steps", "simulation.nvt_duration_ns"}),
    frozenset({"simulation.npt_steps", "simulation.npt_duration_ns"}),
    frozenset({"simulation.production_steps", "simulation.duration_ns"}),
    frozenset({"setup.forcefield", "setup.force_field"}),
    frozenset({"setup.heterogens", "setup.keep_heterogens"}),
)


#: The pairs of `SAME_SETTING` whose losing spelling a record writes as
#: `null` when it was not given, so the other given beside it is a second
#: value the run never reads. (`forcefield: auto` is written beside a
#: `force_field` list, and `heterogens` beside `keep_heterogens`, by every
#: record, so those two pairs are judged where they are read.)
ONE_SPELLING_READ: tuple[frozenset[str], ...] = SAME_SETTING[:4]

#: Of each pair the runner reads, the spelling it reads when both are given.
SPELLING_READ = {
    "simulation.pressure_bar": "simulation.pressure_atm",
    "simulation.nvt_steps": "simulation.nvt_duration_ns",
    "simulation.npt_steps": "simulation.npt_duration_ns",
    "simulation.production_steps": "simulation.duration_ns",
}


def same_setting(name: str) -> frozenset[str]:
    """Every dotted name that sets what ``name`` sets, ``name`` among them."""
    for group in SAME_SETTING:
        if name in group:
            return group
    return frozenset({name})


def every_word_for(phase: str, key: str) -> frozenset[str]:
    """Every name, in ``phase``'s block, of what ``key`` sets: the pairs of
    which one is read (:data:`SAME_SETTING`) and those kept equal
    (`_mirror`) alike."""
    names = {name.partition(".")[2] for name in same_setting(f"{phase}.{key}")}
    for pair in _ONE_THING_TWO_WORDS.get(phase, ()):
        if key in pair:
            names.update(pair)
    return frozenset(names)


def over(phase: str, block: dict[str, Any] | None,
         given: dict[str, Any] | None) -> dict[str, Any]:
    """A phase's settings with those ``given`` nearer the run laid over them:
    a system's over the study's, a sweep's over a system's, a flag's over a
    file's.

    A setting given nearer under one name replaces it under every name. Laid
    over by name alone, a system's `pressure_atm: 2` left the study's
    `pressure_bar: 1.5` beside it, the runner read bar, and the system ran at
    a pressure nobody gave it.
    """
    out = dict(block or {})
    given = given or {}
    for established, general in _ONE_THING_TWO_WORDS.get(phase, ()):
        # Two words the readers want both of (`_mirror`): the one given is
        # said under the other too.
        for one, other in ((established, general), (general, established)):
            if given.get(one) is not None and given.get(other) is None and other in out:
                out[other] = given[one]
    for key, value in given.items():
        if value is None or value == [] or (
                key == "forcefield" and str(value).strip().lower() == "auto") or (
                key == "keep_heterogens" and value is False):
            # Their defaults, which every record writes, name nothing.
            continue
        for other in same_setting(f"{phase}.{key}") - {f"{phase}.{key}"}:
            out.pop(other.partition(".")[2], None)
        if phase == "analysis" and key in ("include", "exclude"):
            # Which analyses run is one choice: a system's `include` beside
            # the study's `exclude` reached the run as both, and was refused
            # there once the simulation had run.
            out.pop("exclude" if key == "include" else "include", None)
    out.update(given)
    return out


def one_pressure_as_it_ran(config: dict[str, Any], *, said: bool = False) -> None:
    """A record's pressure where one block of it states two that differ, the
    study's or a system's own: the one it ran at, bar. A system's own
    `pressure_atm` was recorded beside the study's `pressure_bar`, which was
    run; read as a Config, the pair is refused, and the study could be
    neither carried on nor analysed. ``said`` logs which was taken."""
    entries = config.get("systems")
    for holder in (config, *(entries if isinstance(entries, list) else ())):
        block = holder.get("simulation") if isinstance(holder, dict) else None
        if not isinstance(block, dict):
            continue
        try:
            _check_pressures_agree(block, where="")
        except ConfigError:
            if said:
                from fastmdxplora.utils.logging import get_logger

                whose = "" if holder is config else (
                    f" for {holder.get('id') or holder.get('system')}")
                get_logger("config").warning(
                    "The record states two pressures%s, %g bar and %g atm: %g bar is "
                    "used, as a run of both did, and `pressure_atm` is not.", whose,
                    block["pressure_bar"], block["pressure_atm"], block["pressure_bar"])
            block["pressure_atm"] = None
        except TypeError:
            pass


#: The bond constraints setup builds, as it spells them. Setup reads them in
#: any letter case, so the check does too.
CONSTRAINTS = ("None", "HBonds", "AllBonds", "HAngles")


def _check_phase_values(phase: str, block: dict[str, Any], *, context: str) -> None:
    """What a phase block's schema cannot say about a value on its own."""
    if phase == "setup":
        value = block.get("constraints")
        if value is not None and str(value).lower() not in {
                c.lower() for c in CONSTRAINTS}:
            meant = value_meant("constraints", str(value), CONSTRAINTS)
            raise ConfigError(
                f"{context} option 'constraints' does not accept {value!r}"
                f"{_did_you_mean(meant)}. Accepted values: "
                f"{', '.join(CONSTRAINTS)}.",
                code="config.option.not_permitted", option="constraints",
                context=context, given=value, permitted=list(CONSTRAINTS),
                suggestion=meant)
    if phase == "simulation" and isinstance(block.get("umbrella"), dict):
        from fastmdxplora.simulation.umbrella import check_umbrella_keys

        check_umbrella_keys(block["umbrella"])


def _check_biasing_blocks_everywhere(data: dict[str, Any], *,
                                     for_a_run: bool = True, swept: bool = True) -> None:
    """Every simulation block the study holds: its own, each system's, and
    each swept value's, so no entrance accepts what another refuses. Each is
    named where it is, so a study of several systems says which one. Not the
    ``swept`` values of a study that has run, analysed, reported or carried
    on: its runs' folders are named for them as they were given."""
    blocks: list[tuple[str, Any]] = [("", data.get("simulation"))]
    for index, entry in enumerate(data.get("systems") or []):
        if isinstance(entry, dict):
            named = entry.get("id") or index
            blocks.append((f"systems[{named}].", entry.get("simulation")))
    sweep = data.get("sweep") if swept else None
    if isinstance(sweep, dict):
        # An axis is `phase.option`, so a swept biasing block arrives as the
        # option's value rather than inside a simulation block.
        for axis, given in sweep.items():
            phase, _, option = str(axis).partition(".")
            if phase != "simulation" or option not in (
                    "metadynamics", "steered", "plumed"):
                continue
            for position, one in enumerate(
                    given if isinstance(given, list) else [given]):
                if isinstance(one, dict):
                    # The axis already names the block (`simulation.
                    # metadynamics`), so the path does not name it twice.
                    blocks.append((f"sweep[{axis}][{position}]", {option: one}))
    for where, block in blocks:
        if isinstance(block, dict):
            _check_biasing_blocks(block, for_a_run=for_a_run, where=where,
                                  begins=swept and for_a_run)


def _check_biasing_blocks(simulation: dict[str, Any], *,
                          for_a_run: bool = True, where: str = "",
                          begins: bool = False) -> None:
    """Hold `metadynamics` and `steered` to their own settings, and ask for
    the hill width while the file is being read.

    Both are checked wherever the umbrella block is: the study's own
    simulation block and each system's, through every entrance, so a dry run
    refuses what a run would.
    """
    from fastmdxplora.config.recorded import AS_RECORDED
    from fastmdxplora.simulation.metadynamics import check_biasing_keys

    for name in ("metadynamics", "steered", "plumed"):
        block = simulation.get(name)
        if not isinstance(block, dict):
            continue
        if begins and set(block) == {AS_RECORDED}:
            raise ConfigError(
                f"The {name} block holds only `{AS_RECORDED}`, what a reading "
                "of an older study kept, so the run would be unbiased and "
                "recorded as biased. Write its settings, or leave it out.",
                code="config.option.missing_companion", option=f"simulation.{name}")
        check_biasing_keys(
            block, name,
            where=f"{where}." if where.endswith("]") else f"{where}{name}.")
        if for_a_run:
            # A block being built up in the Config Builder has no hill width
            # yet, and a config opened for editing is not a study about to
            # run: the width is asked for where the study would start.
            _check_what_it_needs_to_start(block, name)


def _check_what_it_needs_to_start(block: dict[str, Any], name: str) -> None:
    """The one setting of each method that has no default: the width of the
    hills, and where a pull ends. Without it a study was refused only once
    its setup had run."""
    if not [key for key in block if not str(key).startswith("_")]:
        # Nothing left but what a reading of a record kept.
        return
    if name == "metadynamics":
        _check_the_hills_have_a_width(block)
    elif name == "steered" and "to" not in block:
        raise ConfigError(
            "Steered MD needs a `to`: the value of the collective variable to "
            "pull towards. Without it there is no destination and nothing to "
            "steer.",
            code="config.option.missing_companion", option="simulation.steered.to")


def _check_the_hills_have_a_width(block: dict[str, Any]) -> None:
    """A metadynamics block with no `sigma` stopped only after setup had run,
    where the umbrella's own mistakes are found before anything does."""
    entries = block.get("variables")
    where = (entries if isinstance(entries, list) and entries
             else [] if "variables" in block else [block])
    for entry in where:
        if isinstance(entry, dict) and entry.get("sigma") is None:
            named = str(entry.get("collective_variable") or "").strip()
            raise ConfigError(
                "Metadynamics needs a `sigma`: the width of the hills, in the "
                "units of the variable being biased"
                + (f" ({named})" if named else "")
                + ". It should be roughly the size of the fluctuations in "
                "that variable within a single state: around 0.05 nm for a "
                "distance or an RMSD, 0.35 rad for a torsion, 0.1 rad for an "
                "angle, 0.02 nm for a radius of gyration, a few hundredths "
                "for Q, which runs from 0 to 1, and a fraction of a contact "
                "for a coordination number, which counts them. There is no "
                "default that is right for an arbitrary coordinate, and a "
                "wrong one either smears the surface flat or takes forever "
                "to fill.",
                code="simulation.cv.missing_companion")


def _check_system_entries(entries: list[Any], *,
                          study_analysis: dict[str, Any] | None = None,
                          being_built: bool = False,
                          as_record: bool = False, analysed: bool = True) -> None:
    """Each `systems` entry held to what a top-level block is held to.

    ``study_analysis`` is the study's own analysis block, whose `include`
    or `exclude` an entry keeps where it gives none of its own: which
    analyses a run does is the two blocks laid over each other, and reading
    only the entry's refused a study for settings of an analysis it never
    runs.
    """
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue  # refused by the batch layer before this
        where = f"systems[{i}]"
        if entry.get("id") is not None:
            where = f"systems[{i}] ({entry['id']})"
        for key in entry:
            if key not in SYSTEM_ENTRY_KEYS:
                raise ConfigError(
                    f"Unknown key '{key}' in {where}"
                    f"{_suggest(str(key), set(SYSTEM_ENTRY_KEYS))}. An entry holds "
                    "`system`, an optional `id`, and a block for any phase "
                    f"({', '.join(PHASE_KEYS)}) that overrides the top-level "
                    "one for this system.",
                    code="config.option.unknown", option=str(key), context=where,
                    permitted=list(SYSTEM_ENTRY_KEYS),
                    suggestion=_suggestion_only(str(key), set(SYSTEM_ENTRY_KEYS)))
        for phase in PHASE_KEYS:
            if phase not in entry or entry[phase] is None:
                continue
            block = entry[phase]
            if not isinstance(block, dict):
                raise ConfigError(
                    f"The '{phase}' block of {where} must be a mapping of "
                    f"options, got {type(block).__name__}.",
                    code="config.option.wrong_type", option=phase, context=where,
                    expected_type="mapping", found_type=type(block).__name__)
            context = f"{where} {phase}"
            _validate_block(block, PHASE_SCHEMAS[phase], context=context)
            _check_phase_values(phase, block, context=context)
            if phase == "analysis":
                for field in ("include", "exclude"):
                    if field in block:
                        block[field] = _split_on_commas(block[field])
                if block.get("include") and block.get("exclude"):
                    raise ConfigError(
                        f"The 'analysis' block of {where} sets both 'include' "
                        "and 'exclude'; they are mutually exclusive.",
                        code="config.option.conflicting",
                        options=["include", "exclude"], context=where)
                _check_analysis_names(block)
                _check_analysis_options(
                    {**(study_analysis or {}), **block}, context=context,
                    as_record=as_record or being_built, analysed=analysed)


def _same_value(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    return a == b


def _check_sweep_values(sweep: dict[str, Any], systems: Any,
                        data: dict[str, Any] | None = None, *,
                        analysed: bool = True) -> None:
    """Each value an axis takes held to its setting's type, choices and
    bounds; no value given twice; no axis a system entry also sets; no axis
    whose other spelling the study also gives, which one of the two would
    leave unread."""
    for axis in sweep:
        others = next((group - {str(axis)} for group in ONE_SPELLING_READ
                       if str(axis) in group), frozenset())
        for other in sorted(others):
            block_name, _, key = other.partition(".")
            block = (data or {}).get(block_name)
            given_there = isinstance(block, dict) and block.get(key) is not None
            if not given_there and other not in sweep:
                continue
            read = other if SPELLING_READ.get(other) == str(axis) else str(axis)
            where = f"sweep.{other}" if other in sweep else other
            raise ConfigError(
                f"The study sweeps {axis} and also gives {where}; they set one "
                + (f"thing, and given both a run reads only {read}, so one axis would "
                   "never be used" if other in sweep else
                   f"thing, and the sweep's value replaces the study's, so {where} would "
                   "never be used")
                + ". Sweep one of them and leave the other out.",
                code="config.option.conflicting",
                options=[f"sweep.{axis}", where], context="sweep")
    for axis, given in sweep.items():
        phase, _, option = str(axis).partition(".")
        fld = PHASE_SCHEMAS[phase].get(option)
        values = list(given) if isinstance(given, (list, tuple)) else [given]
        context = f"swept {phase}"
        for value in values:
            if value is None:
                continue
            with _named_as(f"sweep.{axis}"):
                _validate_block({option: value}, PHASE_SCHEMAS[phase], context=context)
                _check_phase_values(phase, {option: value}, context=context)
                if phase == "analysis" and option in ("include", "exclude"):
                    _check_analysis_names({option: _split_on_commas(value)})
                if phase == "analysis" and option == "options":
                    # The study's own `include` or `exclude` decides which
                    # of a swept block's settings are read by anything.
                    study = (data or {}).get("analysis")
                    _check_analysis_options(
                        {**(study if isinstance(study, dict) else {}),
                         "options": value}, context=context,
                        as_record=not analysed)
        for i, value in enumerate(values):
            if any(_same_value(value, earlier) for earlier in values[:i]):
                raise ConfigError(
                    f"Sweep axis '{axis}' gives {value!r} more than once, so "
                    "two runs would be the same run under two names. Give each "
                    "value once; for repeated runs of one setting, sweep "
                    "`simulation.random_seed` over different seeds.",
                    code="batch.sweep.invalid", option=str(axis),
                    reason="repeated value")
        if fld is None or not isinstance(systems, list):
            continue
        names = same_setting(str(axis))
        for i, entry in enumerate(systems):
            if not isinstance(entry, dict) or _is_an_umbrella_window(entry):
                continue
            for name in names:
                block_name, _, key = name.partition(".")
                block = entry.get(block_name)
                if isinstance(block, dict) and block.get(key) is not None:
                    label = entry.get("id") or f"systems[{i}]"
                    raise ConfigError(
                        f"System '{label}' sets {name} to {block[key]!r} and the "
                        f"study sweeps {axis}; the sweep's values replace the "
                        "system's for every run of it, so its own is never used. "
                        "Leave it to the sweep, or move that system to a study "
                        "of its own.",
                        code="config.option.conflicting",
                        options=[f"systems[{i}].{name}", f"sweep.{axis}"],
                        context="sweep")


@contextlib.contextmanager
def _named_as(path: str):
    """A refusal of a swept value named by the place it was given, so its
    fix says `sweep.setup.ph` rather than `ph`, which the study does not set."""
    try:
        yield
    except ConfigError as exc:
        refusal = getattr(exc, "refusal", None)
        details = dict(refusal.details) if refusal is not None else {}
        details.pop("options", None)
        details.update(option=path, context="sweep")
        raise ConfigError(str(exc), code=refusal.code if refusal is not None
                          else "config.option.out_of_range", **details) from exc


def _is_an_umbrella_window(entry: dict[str, Any]) -> bool:
    """An entry the umbrella expansion made, which carries every top-level
    simulation setting as its own: a sweep over one of them is the study's,
    not a system's value set aside."""
    simulation = entry.get("simulation")
    umbrella = simulation.get("umbrella") if isinstance(simulation, dict) else None
    return isinstance(umbrella, dict) and "index" in umbrella and "centre" in umbrella


def _analyses_every_entry_gives(data: dict[str, Any]) -> frozenset[str]:
    """Analyses whose settings every `systems` entry gives for itself."""
    entries = [entry for entry in data.get("systems") or []
               if isinstance(entry, dict)]
    if not entries:
        return frozenset()
    named: set[str] | None = None
    for entry in entries:
        block = entry.get("analysis")
        options = block.get("options") if isinstance(block, dict) else None
        mine = set(options) if isinstance(options, dict) else set()
        named = mine if named is None else (named & mine)
    return frozenset(named or ())


def _check_analysis_options(analysis: dict[str, Any], *, context: str,
                            as_record: bool = False, analysed: bool = True,
                            replaced: "frozenset[str]" = frozenset()) -> None:
    """Refuse options for an analysis that does not exist, and an option an
    analysis has no name for. What a reading of a record kept is read with
    the rest where the study is ``analysed``: left out, the analysis would
    run without it. Checked when the analysis phase starts as
    well; here, so a misspelling is said before the simulation it would
    otherwise wait for."""
    options = analysis.get("options")
    if not isinstance(options, dict):
        return
    try:
        import fastmdxplora.analysis.analyze  # noqa: F401,PLC0415
        from fastmdxplora.analysis.orchestrator import (  # noqa: PLC0415
            _REGISTRY,
            AnalysisOrchestrator,
            get_analysis_class,
        )
    except ImportError:  # pragma: no cover - a trimmed install
        return
    known = set(_REGISTRY)
    for name, given in options.items():
        if str(name) not in known:
            raise ConfigError(
                f"{context} option 'options' names {str(name)!r}, which is no "
                f"analysis{_suggest(str(name), known)}, so its settings would "
                f"be read by nothing. The analyses are: {', '.join(sorted(known))}.",
                code="analysis.unknown", option=f"{context}.options",
                given=name, permitted=sorted(known),
                suggestion=_suggestion_only(str(name), known))
        if not isinstance(given, dict):
            raise ConfigError(
                f"{context} options[{name!r}] must be a mapping of settings, "
                f"got {type(given).__name__}.",
                code="analysis.option.wrong_type", analysis=str(name),
                option=str(name), expected_type="mapping",
                found_type=type(given).__name__)
        accepted = AnalysisOrchestrator._accepted_options(
            get_analysis_class(str(name)))
        for key in given:
            if key == AS_RECORDED_IN_A_BLOCK:
                # What a reading of a record kept of a run, as the pipeline
                # keeps its own: not a setting a person gave.
                continue
            if key in accepted:
                _refuse_non_finite(given[key], where=f"{context} options[{name!r}]",
                                   key=str(key))
                continue
            raise ConfigError(
                f"{context} options[{name!r}] has no setting called {key!r}"
                f"{_suggest(str(key), accepted)}. {name} accepts: "
                f"{', '.join(sorted(accepted))}.",
                code="analysis.option.inapplicable", analysis=str(name),
                option=str(key), applies_to=sorted(accepted))
        if (not as_record and str(name) not in replaced
                and _it_would_run(str(name), analysis)):
            # Only the analyses this study would run: a block of settings
            # for one it leaves out is carried along and read by nothing,
            # and refusing the study for it would stop a study that is
            # right.
            kept = given.get(AS_RECORDED_IN_A_BLOCK) if analysed else None
            _read_as_the_analysis_reads_them(
                str(name), {**(kept if isinstance(kept, dict) else {}), **given},
                context=context, named=bool(analysis.get("include")))


#: Where a reading of a record keeps what it took out, inside the block it
#: took it from. `config.recorded` writes it; nothing reads it as a setting.
AS_RECORDED_IN_A_BLOCK = "_as_recorded"


#: Analyses a study runs whatever it asks for: the plan adds them because
#: everything else depends on them being right.
_RUN_WHATEVER_IS_ASKED = frozenset({"image_check"})


def _it_would_run(name: str, analysis: dict[str, Any]) -> bool:
    """Whether this study would run the analysis its settings are for."""
    if name in _RUN_WHATEVER_IS_ASKED:
        return True
    def listed(value: Any) -> list[str]:
        said = _split_on_commas(value)
        return [str(said)] if isinstance(said, str) else [
            str(one) for one in said]

    chosen = analysis.get("include")
    left_out = analysis.get("exclude")
    named = listed(chosen) if chosen else None
    without = set(listed(left_out) if left_out else [])
    if named is not None and name not in set(named):
        return False
    return name not in without


def _read_as_the_analysis_reads_them(name: str, given: dict[str, Any], *,
                                     context: str, named: bool = True) -> None:
    """The analysis's own reading of its settings, while the config is read.

    Each analysis checks what it is given as it is built -- a mode it does
    not have, a length that cannot be one -- and until now it did so when
    the analysis phase started, which is after the simulation. A study with
    `cluster.n_clusters: abc` ran for however long it ran and then stopped
    on a value that was wrong before it began. Nothing here runs an
    analysis; the settings are read, and what the reading refuses is said
    now.

    A setting the run supplies for itself is not asked for here: a ligand
    analysis is given the ligand's name by setup, so a block that names
    none is not refused for that. Nor is one a study runs only where its
    `include` names it (a pair distance), where it is not ``named``: a config
    written in full holds a block for every analysis.
    """
    from fastmdxplora.refusals import StudyError

    try:
        from fastmdxplora.analysis.orchestrator import get_analysis_class
    except ImportError:  # pragma: no cover - a trimmed install
        return
    try:
        cls = get_analysis_class(name)
    except Exception:  # noqa: BLE001 - named already by the check above
        return
    try:
        cls(**{key: value for key, value in given.items()
               if key != AS_RECORDED_IN_A_BLOCK})
    except StudyError as refusal:
        if (refusal.refusal.code == "analysis.option.missing_companion"
                and (_THE_RUN_SUPPLIES in str(refusal)
                     or not named and getattr(cls, "requires_naming", False))):
            # The ligand's residue name comes from setup, so a block that
            # names none is not refused while the config is read. A
            # companion nothing supplies -- a pair distance's two
            # selections, a coordination number's cutoff -- is refused
            # here, which is where it costs nothing.
            return
        raise ConfigError(
            f"{context} options[{name!r}]: {refusal}",
            code=refusal.refusal.code, **refusal.refusal.details) from refusal
    except (TypeError, ValueError) as exc:
        raise ConfigError(
            f"{context} options[{name!r}] holds a value {name} cannot read: "
            f"{exc}",
            code="analysis.option.wrong_type", analysis=name,
            context=context) from exc
    except Exception:  # noqa: BLE001 - a reading, never the outcome
        return


#: What an analysis asks for that the run supplies for itself: setup finds
#: the ligand and the analyses are given its residue name. Everything else
#: a study must say, and is told so while its config is read.
_THE_RUN_SUPPLIES = "ligand_resname"


def _refuse_non_finite(value: Any, *, where: str, key: str) -> None:
    """NaN and infinity are numbers to YAML, inside a list or a mapping too,
    and no analysis setting is any of them."""
    if isinstance(value, bool):
        return
    if isinstance(value, float) and not math.isfinite(value):
        raise ConfigError(
            f"{where} sets {key!r} to {value}, which is not a value it can "
            "have: give a finite number.",
            code="config.option.out_of_range", option=key, context=where,
            given=str(value))
    if isinstance(value, (list, tuple)):
        for item in value:
            _refuse_non_finite(item, where=where, key=key)
    elif isinstance(value, dict):
        for name, item in value.items():
            _refuse_non_finite(item, where=where, key=f"{key}.{name}")


def _check_each_run(data: dict[str, Any], *, as_record: bool = False,
                    begins: bool = True) -> None:
    """What holds between settings, for each run the study makes.

    A setting can come from the top-level block, a system's block or a sweep
    value, so a pair is judged where the run has them both. ``begins``: the
    study starts here, neither carried on nor only analysed or reported; one
    begun before with several sets of umbrella windows keeps its runs, and
    its free energy is refused where it is recombined.
    """
    from fastmdxplora.batch.sweep import (
        SweepError,
        expand_runs,
        normalize_sweep,
        normalize_systems,
    )

    base = phase_options(data)
    try:
        systems = (normalize_systems(data["systems"])
                   if data.get("systems") else None)
        sweep = normalize_sweep(data.get("sweep")) if data.get("sweep") else None
        runs = expand_runs(systems=systems, sweep=sweep, base_options=base,
                           base_system="")
    except SweepError:  # pragma: no cover - refused above
        return
    if begins and not as_record:
        from fastmdxplora.refusals import StudyError
        from fastmdxplora.simulation.umbrella import check_one_set_of_windows

        try:
            check_one_set_of_windows(runs)
        except StudyError as exc:
            raise ConfigError(str(exc), **_rewrapped(exc)) from exc
    several = len(runs) > 1
    for run in runs:
        where = f" for run '{run.run_id}'" if several else ""
        _check_one_run(run.options, where=where)
        if not as_record:
            # A record that states two is still read, by the one it ran at.
            _check_pressures_agree(run.options.get("simulation") or {}, where=where)


def _check_one_run(options: dict[str, dict[str, Any]], *, where: str) -> None:
    setup = options.get("setup") or {}
    named = setup.get("forcefield")
    if named is not None and str(named).strip().lower() == "auto":
        # The default, written beside the list by every record of a study
        # that gave one: it names no force field.
        named = None
    if named is not None and setup.get("force_field"):
        from fastmdxplora.setup.pipeline import _the_list_is_the_name, _the_list_was_the_name

        # The list a name resolved to in an earlier release is the record of
        # a study prepared then, carried on with the files it was prepared with.
        if not (_the_list_is_the_name(setup["forcefield"], setup["force_field"])
                or _the_list_was_the_name(setup["forcefield"], setup["force_field"])):
            raise ConfigError(
                f"The setup gives both `forcefield` ({setup['forcefield']!r}, a "
                "named force field) and `force_field` (a list of OpenMM XML "
                f"files){where}; give one. The named one is recommended: it also "
                "decides the cutoff and how a ligand is parameterized.",
                code="config.option.conflicting",
                options=["setup.forcefield", "setup.force_field"])

    simulation = options.get("simulation") or {}
    _check_lengths_agree(simulation, where=where)
    # A system's or a sweep's restraints, read as the study's are above.
    _check_restraints(simulation, where=where)
    interval = simulation.get("trajectory_interval_steps")
    if (isinstance(interval, int) and not isinstance(interval, bool)
            and not simulation.get("resume_from")):
        from fastmdxplora.simulation.lengths import DEFAULT_TIMESTEP_FS
        from fastmdxplora.simulation.runner import plan_stages

        timestep = simulation.get("timestep_fs") or DEFAULT_TIMESTEP_FS
        try:
            production = plan_stages(
                duration_ns=simulation.get("duration_ns"), timestep_fs=timestep,
                nvt_steps=simulation.get("nvt_steps"),
                npt_steps=simulation.get("npt_steps"),
                production_steps=simulation.get("production_steps"),
            )["production_steps"]
        except (TypeError, ValueError, ZeroDivisionError):  # pragma: no cover
            production = None
        if production and interval > production:
            raise ConfigError(
                f"simulation option 'trajectory_interval_steps' is {interval:,} "
                f"steps{where}, longer than the {production:,} steps of "
                "production, so not one frame would be written and nothing "
                "could be analysed. Give an interval of at most the production "
                "length (a tenth of it or less gives ten frames or more), or "
                "leave it out for about 2,000 frames.",
                code="config.option.conflicting",
                options=["simulation.trajectory_interval_steps",
                         "simulation.production_steps"])

    analysis = options.get("analysis") or {}
    first, last = analysis.get("first"), analysis.get("last")
    if first is None:
        first = 0  # the first frame, as the analysis reads an unset `first`
    if (isinstance(first, int) and isinstance(last, int)
            and not isinstance(first, bool) and not isinstance(last, bool)
            and last <= first):
        raise ConfigError(
            f"analysis options 'first' ({first}) and 'last' ({last}){where} "
            "leave no frame to analyse: `last` is the frame after the last one "
            "read, so it must be above `first`.",
            code="config.option.conflicting",
            options=["analysis.first", "analysis.last"])


def _check_restraints(simulation: dict[str, Any], *, where: str) -> None:
    """The long form of `restrain` read as the run will read it, and its
    release ladder, so a block with an unknown kind or no force constant is
    refused with the config rather than after setup has run."""
    if simulation.get("restrain") in (None, ""):
        return
    from fastmdxplora.refusals import StudyError
    from fastmdxplora.simulation.restraints import ReleaseSchedule, parse_restraints

    def said(exc: Exception) -> str:
        return f"The restraints{where}: {exc}" if where else str(exc)

    try:
        parse_restraints(simulation["restrain"])
    except StudyError as exc:
        raise ConfigError(said(exc), **_rewrapped(exc)) from exc
    except (TypeError, ValueError, AttributeError) as exc:
        raise ConfigError(
            f"simulation option 'restrain'{where} could not be read: {exc}",
            code="config.option.wrong_type", option="restrain",
            context="simulation") from exc
    if simulation.get("restraint_release"):
        try:
            steps = tuple(float(x) for x in simulation["restraint_release"])
        except (TypeError, ValueError) as exc:
            raise ConfigError(
                f"simulation option 'restraint_release'{where} could not be read "
                f"as force constants: {exc}",
                code="config.option.wrong_type", option="restraint_release",
                context="simulation") from exc
        # The default ladder, written out, asks for nothing the kept
        # restraints would not do; any other is a ladder that would be
        # ignored.
        if simulation.get("restrain_production") and steps != ReleaseSchedule().steps:
            raise ConfigError(
                f"`restraint_release` and `restrain_production` were both given{where}. "
                "Restraints kept through production are held at "
                "their full force constants from the first step, so the "
                "ladder would not be used. To hold production at a weaker "
                "restraint, give that restraint the force constant wanted "
                "and leave out `restraint_release`.",
                code="config.option.conflicting",
                options=["simulation.restraint_release",
                         "simulation.restrain_production"])
        try:
            ReleaseSchedule(steps=steps).check()
        except StudyError as exc:
            raise ConfigError(said(exc), **_rewrapped(exc)) from exc


def _check_lengths_agree(simulation: dict[str, Any], *, where: str) -> None:
    """Refuse a stage given as steps and as a duration that disagree.

    Given both, the steps are run and the duration is read by nothing, so a
    study that says `duration_ns: 10` beside `production_steps: 300` runs
    300 steps. The two are accepted together where they say the same length,
    as a record that states both does.
    """
    from fastmdxplora.simulation.lengths import DEFAULT_TIMESTEP_FS, steps_in

    timestep = simulation.get("timestep_fs") or DEFAULT_TIMESTEP_FS
    for steps_key, ns_key in (("production_steps", "duration_ns"),
                              ("nvt_steps", "nvt_duration_ns"),
                              ("npt_steps", "npt_duration_ns")):
        steps, ns = simulation.get(steps_key), simulation.get(ns_key)
        if steps is None or ns is None:
            continue
        try:
            says = steps_in(ns, timestep)
        except (TypeError, ValueError, ZeroDivisionError):  # refused above
            continue
        if int(steps) == says:
            continue
        raise ConfigError(
            f"simulation gives '{steps_key}' ({int(steps):,} steps) and "
            f"'{ns_key}' ({ns} ns, {says:,} steps at {timestep} fs){where}; "
            f"given both, the run takes the steps and reads nothing of the "
            f"duration. Give one of them.",
            code="config.option.conflicting",
            options=[f"simulation.{steps_key}", f"simulation.{ns_key}"])


def _check_pressures_agree(simulation: dict[str, Any], *, where: str) -> None:
    """Refuse a pressure given in bar and in atmospheres that are two
    pressures: bar was run and the other read by nothing. Accepted where they
    are one, as a record that states both has them, and as 1 atm is written
    1.013 bar."""
    from fastmdxplora.simulation.runner import ATM_TO_BAR

    bar, atm = simulation.get("pressure_bar"), simulation.get("pressure_atm")
    if bar is None or atm is None or abs(bar - atm * ATM_TO_BAR) <= 5e-3 * abs(bar):
        return
    raise ConfigError(
        # The first sentence is all the Config Builder's badge shows.
        f"two pressures given{where}. simulation gives 'pressure_bar' ({bar:g} bar) and "
        f"'pressure_atm' ({atm:g} atm, {atm * ATM_TO_BAR:g} bar), and one run would take "
        "only the first. Give one of them.",
        code="config.option.conflicting",
        options=["simulation.pressure_bar", "simulation.pressure_atm"])


def _check_integrators(data: dict[str, Any]) -> None:
    """`check_integrator` on every run's simulation settings, defaults filled."""
    from fastmdxplora.config.schema import SIMULATION
    from fastmdxplora.refusals import StudyError
    from fastmdxplora.simulation.runner import check_integrator
    from fastmdxplora.simulation.stopping import phases_of

    if "simulation" not in phases_of(data):
        return
    top = data.get("simulation") if isinstance(data.get("simulation"), dict) else {}
    blocks: list[tuple[str | None, dict[str, Any]]] = []
    if data.get("systems"):
        from fastmdxplora.batch.sweep import expand_runs, normalize_sweep, normalize_systems

        try:
            specs = expand_runs(
                systems=normalize_systems(data["systems"]),
                sweep=normalize_sweep(data["sweep"]) if data.get("sweep") else None,
                base_options=phase_options(data))
        except Exception:  # noqa: BLE001 - the batch check above says what is wrong
            specs = []
        blocks = [(spec.run_id, dict(spec.options.get("simulation") or {}))
                  for spec in specs]
    if not blocks:
        blocks = [(None, dict(top))]
    defaults = SIMULATION.defaults()
    for run_id, block in blocks:
        if block.get("integrator") is None and block.get("friction_per_ps") is None:
            continue
        given = {name: defaults.get(name) if block.get(name) is None else block[name]
                 for name in ("integrator", "temperature_K", "friction_per_ps",
                              "timestep_fs")}
        try:
            check_integrator(str(given["integrator"]),
                             temperature_K=float(given["temperature_K"]),
                             friction_per_ps=float(given["friction_per_ps"]),
                             timestep_fs=float(given["timestep_fs"]))
        except (TypeError, ValueError) as exc:
            if not isinstance(exc, StudyError):
                continue  # a value of the wrong type is refused by its own check
            # The run is named where the settings the refusal rests on are
            # its own rather than the top-level ones: the integrator alone for
            # one with no thermostat, the friction too where that is 0, all
            # four for Brownian dynamics.
            if exc.refusal.code == "config.option.not_permitted":
                rests_on = ("integrator",)
            elif exc.refusal.code == "config.option.out_of_range":
                rests_on = ("integrator", "friction_per_ps")
            else:
                rests_on = ("integrator", "friction_per_ps", "timestep_fs",
                            "temperature_K")
            own = run_id is not None and any(block.get(k) != top.get(k) for k in rests_on)
            where = (f"Run {run_id} (its own settings, from `systems` or "
                     f"`sweep`): ") if own else ""
            raise ConfigError(where + str(exc), **_rewrapped(exc)) from exc


#: What a decision may say about the setting it is recorded for.
DECISION_KEYS = ("why", "source", "alternatives")


def settings_named() -> set[str]:
    """Every setting a decision may be about, by its dotted name: each
    phase's as `phase.name`, the scheduling block's as `execution.name`,
    and the top level's by its own name, `systems` and `sweep` among them:
    which structure a study simulates, and how many replicas, are the
    choices a reader most wants the reason for."""
    from fastmdxplora.config.schema import EXECUTION

    names = {f"{phase}.{field.name}" for phase, schema in PHASE_SCHEMAS.items()
             for field in schema.fields}
    names |= {f"execution.{field.name}" for field in EXECUTION.fields}
    names |= {field.name for field in TOP_LEVEL.fields if field.name != "decisions"}
    names |= {"systems", "sweep"}
    return names


def _check_decisions(decisions: Any) -> None:
    """Refuse a decision about a setting that does not exist, or one that
    does not say why: the record is read in place of the reasoning, so a
    misspelled name would attach a reason to nothing."""
    if not isinstance(decisions, dict):
        raise ConfigError(
            "`decisions` is a mapping from a setting's dotted name to why it "
            "has its value, for example `decisions: {setup.ph: {why: ...}}`.",
            code="config.option.wrong_type", option="decisions",
            context="top-level", expected_type="mapping",
            found_type=type(decisions).__name__)
    known = settings_named()
    for name, said in decisions.items():
        if str(name) not in known:
            raise ConfigError(
                f"`decisions` names '{name}', which is not a setting"
                f"{_suggest(str(name), known)}. A decision is recorded for a "
                "setting by its dotted name, such as `setup.ph`.",
                code="config.option.unknown", option=str(name),
                context="decisions", permitted=sorted(known),
                suggestion=_suggestion_only(str(name), known))
        if not isinstance(said, dict):
            raise ConfigError(
                f"The decision for `{name}` is a mapping with `why`, and "
                "optionally `source` and `alternatives`.",
                code="config.option.wrong_type", option=str(name),
                context="decisions", expected_type="mapping",
                found_type=type(said).__name__)
        for key in said:
            if key not in DECISION_KEYS:
                raise ConfigError(
                    f"The decision for `{name}` has '{key}'"
                    f"{_suggest(str(key), set(DECISION_KEYS))}. A decision says "
                    "`why`, and optionally `source` and `alternatives`.",
                    code="config.option.unknown", option=str(key),
                    context=f"decisions.{name}", permitted=list(DECISION_KEYS),
                    suggestion=_suggestion_only(str(key), set(DECISION_KEYS)))
        why = said.get("why")
        if not isinstance(why, str) or not why.strip():
            raise ConfigError(
                f"The decision for `{name}` says no `why`: a decision is its "
                "reason, in a sentence.",
                code="config.option.missing_companion", option=str(name),
                context="decisions", requires=["why"])
        if said.get("source") is not None and not isinstance(said["source"], str):
            raise ConfigError(
                f"The decision for `{name}` gives its `source` as "
                f"{type(said['source']).__name__}; it is text: `person`, "
                "`agent`, or a reference.",
                code="config.option.wrong_type", option="source",
                context=f"decisions.{name}", expected_type="str",
                found_type=type(said["source"]).__name__)
        alternatives = said.get("alternatives")
        if alternatives is not None and not isinstance(alternatives, list):
            raise ConfigError(
                f"The decision for `{name}` gives its `alternatives` as "
                f"{type(alternatives).__name__}; it is a list of the values "
                "set aside.",
                code="config.option.wrong_type", option="alternatives",
                context=f"decisions.{name}", expected_type="list",
                found_type=type(alternatives).__name__)


#: The name the reweighting of a biased run is recorded under among the
#: analyses' results. It is a pass over the analyses, run wherever a bias
#: applies, and not an analysis that can be named.
REWEIGHTING_PASS = "reweighted"


def without_the_reweighting_pass(analysis: dict[str, Any]) -> None:
    """``analysis.include`` and ``exclude`` without the reweighting pass's
    name, which a study's record listed among its analyses once a biased
    run was analysed (``resolved_config.yml``): `fastmdx report` and
    `analyze --rerun` then refused the study's own record. It runs where a
    bias applies, whatever the list says, so the name is read as nothing:
    in a record alone (``validate_config(as_record=True)``); a Config that
    names it is refused by name (:func:`_check_analysis_names`)."""
    for key in ("include", "exclude"):
        names = analysis.get(key)
        if isinstance(names, list) and REWEIGHTING_PASS in names:
            analysis[key] = [name for name in names if name != REWEIGHTING_PASS]
            if not analysis[key]:
                del analysis[key]


def _check_analysis_names(analysis: dict[str, Any]) -> None:
    """Refuse a name no analysis has.

    A misspelling was accepted and then quietly dropped: `contacts` for
    `pl_contacts` validated, ran nothing, and produced a report missing the
    measurement the config asked for. A config that cannot do what it says is
    a config to refuse, and the nearest name is usually the intended one.
    """
    try:
        import fastmdxplora.analysis.analyze  # noqa: F401,PLC0415
        from fastmdxplora.analysis.orchestrator import _REGISTRY  # noqa: PLC0415
    except ImportError:  # pragma: no cover - a trimmed install
        return

    known = set(_REGISTRY)
    for key in ("include", "exclude"):
        names = analysis.get(key)
        if not isinstance(names, (list, tuple)):
            continue
        for name in names:
            if str(name) in known:
                continue
            import difflib  # noqa: PLC0415

            near = difflib.get_close_matches(str(name), sorted(known), n=3,
                                             cutoff=0.5)
            suggestion = (f" Did you mean {', '.join(near)}?" if near else "")
            if str(name) == REWEIGHTING_PASS:
                suggestion = (" The reweighting of a biased run is not named in "
                              f"analysis.{key}: it runs wherever a bias applies.")
            raise ConfigError(
                f"No analysis is called {str(name)!r}, so "
                f"analysis.{key} asks for something that cannot run."
                f"{suggestion} The full list is: {', '.join(sorted(known))}.",
                code="analysis.unknown",
                option=f"analysis.{key}", given=name,
                permitted=sorted(known),
                suggestion=_suggestion_only(str(name), set(known)),
            )


# ---------------------------------------------------------------------------
# Phase-option extraction
# ---------------------------------------------------------------------------
def phase_options(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Extract the per-phase option blocks from a validated config.

    Returns ``{phase: {option: value, ...}}`` with ``None`` values
    dropped so phase ``DEFAULTS`` apply. Used by :class:`BatchExplorer`
    to assemble the base options shared by every run.
    """
    options: dict[str, dict[str, Any]] = {}
    for phase in PHASE_KEYS:
        if phase in data and isinstance(data[phase], dict):
            block = {k: v for k, v in data[phase].items() if v is not None}
            if block:
                options[phase] = block
    return options


#: Top-level settings that describe the study rather than a phase, and so
#: have to travel beside :func:`phase_options` rather than inside it.
#:
#: Both are provenance. `agent` at the top level is the study's answer to
#: "who wrote this", and each phase may differ from it -- which is the
#: whole point of having two levels, and is why the study value cannot be
#: folded into the phase blocks: `resolve_agent_modes` compares the two to
#: find the departures, and a phase that agreed with a study value it could
#: not see was reported as departing from it.
STUDY_LEVEL_KEYS = ("agent", "agent_model", "budget_hours", "decisions")


def study_options(data: dict[str, Any]) -> dict[str, Any]:
    """Extract the study-level settings from a validated config.

    The companion to :func:`phase_options`, which keeps only the four phase
    blocks and therefore drops these. They reach a run through
    :class:`~fastmdxplora.batch.sweep.RunSpec` and are recorded in the
    manifest and the resolved config.
    """
    return {
        key: data[key]
        for key in STUDY_LEVEL_KEYS
        if data.get(key) is not None
    }


def canonical_phase_keys(data: dict[str, Any]) -> dict[str, Any]:
    """Settle the top-level phase lists on their current names, in place.

    They were `include` and `exclude`, which is also what the analysis
    block calls the list of analyses to run: a config reading
    ``exclude: [setup]`` above ``analysis.exclude: [dimred]`` invites the
    reader to think the two are the same kind of thing.

    The earlier spellings are converted rather than refused. Every config
    written before this uses them, and a rename that breaks all of them on
    the day it lands is one nobody can adopt; the same courtesy
    `prepared_from` gets for `setup_from`. They go in the release that
    breaks compatibility deliberately.

    In place, and returning the same dict: `validate_config` settles
    umbrella windows and other normalisation by mutating what it is given,
    so handing back a copy would throw all of that away.
    """
    for earlier, current in (("include", "include_phase"),
                             ("exclude", "exclude_phase")):
        if earlier in data:
            if (current in data and data[current] is not None
                    and data[earlier] is not None
                    and _split_on_commas(data[current]) != _split_on_commas(data[earlier])):
                # Both spellings, saying different things: one would be
                # dropped without a word, so neither is chosen for the author.
                raise ConfigError(
                    f"Config sets both '{earlier}' ({data[earlier]!r}) and "
                    f"'{current}' ({data[current]!r}). They are one setting, "
                    f"'{earlier}' its earlier name; give it once, as "
                    f"'{current}'.",
                    code="config.option.conflicting",
                    options=[earlier, current], context="top-level")
            value = data.pop(earlier)
            # Both spellings present and agreeing: the current one stays, and
            # the earlier is dropped rather than left for something that
            # still reads it.
            data.setdefault(current, value)
    return data
