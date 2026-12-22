"""The settings a study recorded, read to run its phases again in its folder.

Every study writes the config it ran as ``resolved_config.yml``, each
setting filled in, a setting left unset recorded with its default then.
`fastmdx explore --output STUDY` with no system or config given, and so
each of `fastmdx setup`, `simulate`, `analyze` and `report` on a study,
starts from that record, so a phase run again runs as the study asked; the
settings given for this run are laid over it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

RECORDED = "resolved_config.yml"


def phase_settings(source: Path, phase: str, *, study: Path | None = None) -> dict[str, Any]:
    """The settings of ``phase`` in the config at ``source``, checked.

    ``study`` is the study the config is the record of, where it is one:
    the trajectory and topology it names inside itself are then left out
    (:func:`leave_the_study_s_own_files`). Raises the validator's
    :class:`~fastmdxplora.config.ConfigError` for a config it refuses.
    """
    from fastmdxplora.config.loader import load_config_file, phase_options, validate_config

    data = load_config_file(source)
    # A line about the record is said in the log of the study it is the
    # record of, where it is now: ``study``, or the folder the record is in.
    validate_config(data, as_record=True, study=study if study is not None else (
        Path(source).parent if Path(source).name == RECORDED else None))
    settings = dict(phase_options(data).get(phase, {}))
    if study is not None:
        leave_the_study_s_own_files(settings, data.get("output"), study)
    return settings


def leave_the_study_s_own_files(settings: dict[str, Any], recorded_at: Any, study: Path) -> None:
    """Drop a recorded trajectory or topology that was the study's own.

    The record names the study's own files by the path the study had then,
    so a study moved or copied would analyse the frames at its old place,
    another study's if one is there now; and a study extended since would
    analyse its first piece, not its joined trajectory. Left out, the
    analysis finds the study's own frames where they are now. A trajectory
    from outside the study, which an analysis of an existing trajectory
    names, is kept.
    """
    study = Path(study)
    homes = [study.resolve()]
    if recorded_at:
        homes.append(Path(str(recorded_at)).expanduser().resolve())
    for key in ("trajectory", "topology"):
        named = settings.get(key)
        if not named:
            continue
        path = Path(str(named)).expanduser()
        if not path.is_absolute():
            path = study / path
        if any(path.resolve().is_relative_to(home) for home in homes):
            settings.pop(key)


def study_config(study: Path, phases: list[str] | None = None) -> dict[str, Any] | None:
    """The config a study recorded, to run ``phases`` of it again where it
    is; None where it recorded none.

    Its own trajectory and topology are found where the study is now
    (:func:`leave_the_study_s_own_files`), and its structure from where the
    study is. Left out: the budget, which priced the study as first run; and
    where the simulation is not run again, a continuation it was started
    as (`simulation.resume_from`, `extra_ns`), which would otherwise carry
    the study on rather than analyse it.
    """
    import yaml

    from fastmdxplora.simulation.resume import _as_its_runs_were_begun, _found_from

    study = Path(study)
    try:
        config = yaml.safe_load((study / RECORDED).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(config, dict):
        return None
    from fastmdxplora.config.loader import one_pressure_as_it_ran

    # Read as it ran, so what is run again of it is the same study.
    one_pressure_as_it_ran(config, said=True)
    _as_its_runs_were_begun(study, config)
    config = as_the_phases_ran(config, study)
    recorded_at = config.pop("output", None)
    config.pop("budget_hours", None)
    config["systems"] = [
        {**entry, "system": _found_from(study, entry.get("system"))}
        if isinstance(entry, dict) else entry
        for entry in config.get("systems") or []]
    analysis = config.get("analysis")
    if isinstance(analysis, dict):
        analysis = dict(analysis)
        leave_the_study_s_own_files(analysis, recorded_at, study)
        config["analysis"] = analysis
        # Both lists, read as the analyses that ran, said in this study's
        # log: the record's ``output`` was dropped above, so the check of
        # the config returned saw no study to say it in.
        from fastmdxplora.config.loader import read_as_the_analyses_that_ran

        read_as_the_analyses_that_ran(config, study)
    simulation = config.get("simulation")
    if phases is not None and "simulation" not in phases and isinstance(simulation, dict):
        config["simulation"] = {key: value for key, value in simulation.items()
                                if key not in ("resume_from", "extra_ns")}
    return config


def keep_the_study_s_phases(study: Path, include: Any, exclude: Any) -> None:
    """Put back the phases a study's record says it runs, after some of
    them were run again: the record then still runs the study whole.

    Each run of a study of several, and the study itself, were written by
    the run as the phases it was asked for.
    """
    import yaml

    from fastmdxplora.orchestrator import _put_in_place

    study = Path(study)
    records = [study / RECORDED]
    runs = study / "runs"
    if (study / "batch_manifest.json").is_file() and runs.is_dir():
        records += [run / RECORDED for run in sorted(runs.iterdir())]
    for record in records:
        try:
            text = record.read_text(encoding="utf-8")
            config = yaml.safe_load(text)
        except (OSError, yaml.YAMLError):
            continue
        if not isinstance(config, dict):
            continue
        header = "".join(line for line in text.splitlines(keepends=True)
                         if line.startswith("#"))
        config["include_phase"] = include
        config["exclude_phase"] = exclude
        # Whole or not at all: a stop as it was written left it cut short.
        _put_in_place(record, header + yaml.safe_dump(config, sort_keys=False))


#: Where a phase writes the settings it was given, every one of them.
_GIVEN_TO = {"setup": "setup/setup_parameters.json",
             "simulation": "simulation/simulation_parameters.json"}
#: What one run of a study carries on from another. Not said again of a study
#: whose analysis alone is run (`study_config`).
_CARRIES_ON = ("resume_from", "extra_ns", "resume_unsealed")
_LENGTHS = ("duration_ns", "production_steps")
#: What setup writes over with the ligands it found or read out of a file:
#: its own files and their names, not what was asked. Left to the record.
_WRITTEN_OVER = ("ligand", "ligand_name", "ligand_resname", "ligand_net_charge")


def _phase_file(run: Path, phase: str) -> dict[str, Any]:
    """What ``phase`` wrote of itself in the run at ``run``, or nothing."""
    import json

    from fastmdxplora import record_access

    written = Path(run) / _GIVEN_TO[phase]
    try:
        if not record_access.can_read(written):
            return {}
        record = json.loads(record_access.read_text(written, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def _given_to(run: Path, phase: str) -> dict[str, Any]:
    """The settings ``phase`` was given in the run at ``run``, as the phase
    itself wrote them; empty where it wrote none."""
    from fastmdxplora.config.schema import PHASE_SCHEMAS

    given = _phase_file(run, phase).get("parameters")
    if not isinstance(given, dict):
        return {}
    settings = {key: value for key, value in given.items()
                if PHASE_SCHEMAS[phase].get(key) is not None
                and key not in (*_CARRIES_ON, *_WRITTEN_OVER)}
    if phase == "simulation" and ((Path(run) / "joined").is_dir()
                                  or any(Path(run).glob("segment-*"))):
        # The first piece's length; the study's is in its record.
        for key in _LENGTHS:
            settings.pop(key, None)
    if phase == "simulation":
        _at_its_pressure(settings, _phase_file(run, phase).get("resolved"))
    return settings


def _at_its_pressure(settings: dict[str, Any], resolved: Any) -> None:
    """Say in bar, in a simulation's own settings, the pressure it ran at,
    whichever unit or none it was given; atmospheres that say another were
    not read (`loader.one_pressure_as_it_ran`)."""
    from fastmdxplora.config.loader import one_pressure_as_it_ran
    from fastmdxplora.simulation.extending import pressure_bar

    if settings.get("pressure_bar") is None:
        used = resolved.get("pressure_bar") if isinstance(resolved, dict) else None
        if used is None and settings.get("pressure_atm") is not None:
            used = pressure_bar(settings)
        if used is not None:
            settings["pressure_bar"] = round(used, 9)
    one_pressure_as_it_ran({"simulation": settings})


def _at_one_pressure(block: dict[str, Any], bar: Any) -> bool:
    """Whether a simulation block asks for the pressure ``bar``, in either
    unit, or by saying none."""
    import math

    from fastmdxplora.simulation.extending import pressure_bar

    try:
        return math.isclose(pressure_bar(block), bar, rel_tol=5e-3)
    except TypeError:
        return pressure_bar(block) == bar


def _decided_by(run: Path, phase: str) -> dict[str, Any]:
    """What ``phase`` made of settings it was given a value for: a padding
    grown to clear the cutoff, a checkpoint interval moved onto a frame. A
    study's record holds these."""
    decided = _phase_file(run, phase).get("resolved")
    given = _given_to(run, phase)
    return {key: value for key, value in decided.items()
            if value is not None and given.get(key) is not None} if isinstance(
                decided, dict) else {}


def _setup_given_to(study: Path, run: Path) -> dict[str, Any]:
    """The settings the system ``run`` simulated was prepared with: its own
    setup's, else those of the one its study's runs share."""
    own = _given_to(run, "setup")
    if own:
        return own
    parameters = _phase_file(run, "simulation").get("parameters")
    named = parameters.get("setup_from") if isinstance(parameters, dict) else None
    if named and "shared_setup" not in Path(str(named)).parts:
        return {}  # Prepared elsewhere.
    return _given_to(study / "shared_setup", "setup")


def _blocks_by_id(systems: Any) -> dict[str, dict[str, Any]]:
    from fastmdxplora.naming import default_system_id

    return {str(entry.get("id") or default_system_id(i)): entry
            for i, entry in enumerate(systems if isinstance(systems, list) else [])
            if isinstance(entry, dict)}


def _block(entry: Any, phase: str) -> dict[str, Any]:
    held = entry.get(phase) if isinstance(entry, dict) else None
    return dict(held) if isinstance(held, dict) else {}


def run_folders(study: str | Path, recorded: dict[str, Any] | None = None) -> list[Path]:
    """The folder of each run of a study: its own where its record is of one
    run, whatever an earlier study of several left under `runs/` in the same
    folder; else those its Manifest names, or all of them."""
    import json

    import yaml

    study = Path(study)
    if recorded is None:
        try:
            recorded = yaml.safe_load((study / RECORDED).read_text(encoding="utf-8"))
        except (OSError, ValueError, yaml.YAMLError):
            recorded = None
    runs = study / "runs"
    if not runs.is_dir():
        return [study]
    if isinstance(recorded, dict) and recorded:
        if not (len(_blocks_by_id(recorded.get("systems"))) > 1 or recorded.get("sweep")
                or _block(recorded, "simulation").get("umbrella")):
            return [study]
    folders = [run for run in sorted(runs.iterdir()) if run.is_dir()]
    try:
        manifest = json.loads((study / "batch_manifest.json").read_text(encoding="utf-8"))
        named = {str(run["run_id"]) for run in manifest["runs"]}
    except (OSError, ValueError, KeyError, TypeError):
        named = set()
    return [run for run in folders if run.name in named] or folders


def what_ran(study: str | Path, recorded: dict[str, Any] | None = None, *,
             stated_only: bool = False) -> dict[str, Any]:
    """A study's record, its setup and simulation as they themselves say
    they were asked to run, where the record says another value.

    The record is a config, and was written again from the config of every
    later run: a study run at 310 K whose report was then written from a
    config that left the temperature unset, or gave another, had its record
    say so. Each phase's own file is written by the phase alone.

    ``recorded`` is that record where it is read already. With
    ``stated_only`` a setting the phase was given no value for is left as
    the record says it was worked out.
    """
    import copy

    import yaml

    from fastmdxplora.batch.sweep import _slug
    from fastmdxplora.config.loader import one_pressure_as_it_ran, over, same_setting

    study = Path(study)
    if recorded is None:
        try:
            recorded = yaml.safe_load((study / RECORDED).read_text(encoding="utf-8"))
        except (OSError, ValueError, yaml.YAMLError):
            recorded = None
    recorded = copy.deepcopy(recorded) if isinstance(recorded, dict) else {}
    folders = run_folders(study, recorded)
    entries = _blocks_by_id(recorded.get("systems"))
    swept = {str(name) for name in recorded.get("sweep") or {}}

    def given_to(run: Path, phase: str) -> dict[str, Any]:
        return _setup_given_to(study, run) if phase == "setup" else _given_to(run, phase)

    for phase in _GIVEN_TO:
        if folders == [study]:
            given = _given_to(study, phase)
            if stated_only:
                given = {key: value for key, value in given.items() if value is not None}
            if given:
                recorded[phase] = {**_block(recorded, phase), **given}
            continue
        if len(entries) > 1 and not swept:
            top = _block(recorded, phase)
            ran = {system_id: given_to(study / "runs" / _slug(system_id), phase)
                   for system_id in entries}
            told = [given for given in ran.values() if given]
            for key in sorted({key for given in told for key in given}):
                values = [given.get(key) for given in told]
                # Of every system: one that has not run was not asked it.
                if (len(told) == len(entries) and key not in _ONE_RUN_S
                        and values[0] is not None
                        and all(value == values[0] for value in values)
                        and not any(key in _block(entry, phase) for entry in entries.values())):
                    # The same for all, and no system's own: the study's.
                    top[key] = values[0]
            if top:
                recorded[phase] = top
            for system_id, entry in entries.items():
                own = _block(entry, phase)
                has = over(phase, top, own)
                for key, value in ran[system_id].items():
                    if value is not None and has.get(key) != value:
                        own[key] = value
                if own:
                    entry[phase] = own
            continue
        # Runs of one system (a sweep, an umbrella's windows): what every one
        # of them was given. Windows are one calculation, so those that ran
        # answer for one that did not finish.
        each = [given for given in (given_to(run, phase) for run in folders) if given]
        if len(each) < len(folders) and not _block(recorded, "simulation").get("umbrella"):
            continue
        block = _block(recorded, phase)
        for key, value in (each[0] if each else {}).items():
            if (key in _ONE_RUN_S or same_setting(f"{phase}.{key}") & swept or value is None
                    or any(given.get(key) != value for given in each)):
                continue
            if block.get(key) != value:
                block[key] = value
        if block:
            recorded[phase] = block
    one_pressure_as_it_ran(recorded)
    return recorded


#: Settings a run of several is given its own of, or its own reading of.
_ONE_RUN_S = ("umbrella", "steered", "metadynamics", "plumed", "setup_from", "prepared_from",
              "random_seed", "platform", "device_index", *_LENGTHS)


def as_the_phases_ran(config: dict[str, Any], study: str | Path) -> dict[str, Any]:
    """The record of ``study``, read to carry it on or run it again, with the
    settings its setup and simulation themselves say they ran with, and a
    warning naming those the record says otherwise.

    Only settings that are the study's own: not a length, which a study's
    pieces add up to, nor the machine's.
    """
    from fastmdxplora.config.loader import over

    ran = what_ran(study, config, stated_only=True)
    out = dict(config)
    differ: list[str] = []
    one = run_folders(study, config) == [Path(study)]
    decided = {phase: _decided_by(Path(study), phase) if one else {} for phase in _GIVEN_TO}

    def put(held: dict[str, Any], told: dict[str, Any], phase: str, whose: str) -> dict[str, Any]:
        for key, value in told.items():
            if (key in _ONE_RUN_S or key in _STAGES or held.get(key) == value or value is None):
                continue
            if key == "pressure_atm":
                continue  # Said in bar, below.
            if key == "pressure_bar":
                # One setting, under two names.
                if _at_one_pressure(held, value):
                    continue
                if held.get("pressure_atm") is not None and held.get(key) is None:
                    differ.append(f"simulation.pressure_atm {held['pressure_atm']}{whose} "
                                  f"where it ran with {value:g} bar")
                held["pressure_atm"] = None
            if (phase, key) == ("setup", "temperature_K") and held.get(key) is None:
                continue  # Taken from the simulation's, which may be given anew.
            made = decided[phase].get(key)
            if made is not None:
                if held.get(key) == made:
                    continue  # What the phase made of it, as records hold.
                value = made
            if held.get(key) is not None:
                differ.append(f"{phase}.{key} {held[key]}{whose} where it ran with {value}")
            held[key] = value
        return held

    systems = [dict(entry) if isinstance(entry, dict) else entry
               for entry in config.get("systems") or []]
    then = _blocks_by_id(ran.get("systems"))
    for phase in _GIVEN_TO:
        top = put(_block(config, phase), _block(ran, phase), phase, "")
        if top:
            out[phase] = top
        for system_id, entry in _blocks_by_id(systems).items():
            # Its own first, else what the study gives.
            own = _block(entry, phase)
            has = over(phase, top, own)
            told = {key: value for key, value in _block(then.get(system_id), phase).items()
                    if has.get(key) != value}
            for key in told:
                if has.get(key) is not None:
                    own.setdefault(key, has[key])
            own = put(own, told, phase, f" for {system_id}")
            if own:
                entry[phase] = own
    if systems:
        out["systems"] = systems
    told_now = (str(Path(study).absolute()), tuple(differ))
    if differ and told_now not in _TOLD:
        # Once: a page asks again and again whether a study can be carried on.
        _TOLD.add(told_now)
        from fastmdxplora.utils.logging import get_logger

        get_logger("config").warning(
            "The record %s says %s. It is carried on as it ran.",
            Path(study) / RECORDED, "; ".join(differ))
    return out


_TOLD: set[tuple[str, tuple[str, ...]]] = set()
#: The lengths of the stages before production, as steps or time.
_STAGES = ("nvt_steps", "npt_steps", "nvt_duration_ns", "npt_duration_ns")


def as_it_ran(config: dict[str, Any], study: str | Path, phases: list[str], *,
              unset_only: bool = False, defaults: Any = None) -> tuple[dict[str, Any], list[str]]:
    """``config`` with the settings of ``phases``, which are not run again in
    ``study``, as they ran, and those of them for which the config (or your
    ``defaults``) now gives another value, as said.

    What reads those settings without running the phase (an umbrella's
    windows combined at their temperature) then reads what ran. With
    ``unset_only`` a value the config gives stands: windows run again are
    given what the config says, and otherwise what the ones kept ran with.
    """
    from fastmdxplora.config.defaults_file import _answers
    from fastmdxplora.config.loader import same_setting
    from fastmdxplora.config.schema import PHASE_SCHEMAS

    ran = what_ran(study)
    out = dict(config)
    said: list[str] = []
    usual = dict(defaults.settings()) if defaults is not None else {}
    swept = {str(name) for name in config.get("sweep") or {}}
    systems = [dict(entry) if isinstance(entry, dict) else entry
               for entry in config.get("systems") or []]
    now, then = _blocks_by_id(systems), _blocks_by_id(ran.get("systems"))
    several = len(now) > 1
    reasons_then = ran.get("decisions") if isinstance(ran.get("decisions"), dict) else {}
    reasons = dict(config.get("decisions") or {}) if isinstance(
        config.get("decisions"), dict) else {}

    def laid(phase: str, block: dict[str, Any], held: dict[str, Any], above: dict[str, Any],
             whose: str) -> dict[str, Any]:
        """``block`` with what ``held`` ran with; ``above`` is what applies
        where the block gives nothing."""
        given = {f"{phase}.{key}" for key in block}
        for key, value in held.items():
            name = f"{phase}.{key}"
            if key in _LENGTHS and block.get(key) not in (None, value) and not unset_only:
                said.append(f"{name} {value}{whose} (the config now gives {block[key]})")
            if (value is None or key in _ONE_RUN_S or key in _CARRIES_ON
                    or PHASE_SCHEMAS[phase].get(key) is None or same_setting(name) & swept):
                continue
            if key == "pressure_bar":
                # Said, or left unsaid, in either unit.
                if _at_one_pressure(block if given & same_setting(name) else {**above, **block},
                                    value) and name not in usual:
                    continue
                if block.get("pressure_atm") is not None and block.get(key) is None \
                        and not unset_only:
                    said.append(f"{name} {value:g}{whose} (the config now gives "
                                f"`pressure_atm: {block['pressure_atm']}`)")
                    block["pressure_atm"], block[key] = None, value
                    continue
            if key in block:
                if unset_only or block[key] is None or block[key] == value:
                    continue
                said.append(f"{name} {value}{whose} (the config now gives {block[key]})")
            elif _answers(name, given):
                continue
            else:
                if name in usual and usual[name] != value:
                    said.append(f"{name} {value}{whose} (your defaults now give {usual[name]})")
                if value == above.get(key, PHASE_SCHEMAS[phase].defaults().get(key)):
                    continue
                if unset_only and name not in usual:
                    said.append(f"{name} {value}{whose}")
            block[key] = value
            if name in reasons_then:
                reasons[name] = reasons_then[name]
            else:
                reasons.pop(name, None)
        return block

    for phase in phases:
        top_then = _block(ran, phase)
        for system_id, entry in now.items():
            own = _block(entry, phase)
            effective = _block(then.get(system_id), phase)
            if several or own:
                # What this system ran with, its own first.
                held = {**{other.partition(".")[2]: top_then.get(other.partition(".")[2])
                           for key in own for other in sorted(same_setting(f"{phase}.{key}"))},
                        **effective}
                own = laid(phase, own, held, {**top_then, **_block(out, phase)},
                           f" for {system_id}" if several else "")
                if own:
                    entry[phase] = own
        own_everywhere = {key for key in top_then if now and all(
            key in _block(entry, phase) for entry in now.values())}
        block = laid(phase, _block(out, phase),
                     {key: value for key, value in top_then.items() if key not in own_everywhere},
                     {}, "")
        if block:
            out[phase] = block
    if systems:
        out["systems"] = systems
    if reasons or "decisions" in config:
        out["decisions"] = reasons
    return out, said


def laid_over(recorded: dict[str, Any], given: dict[str, Any],
              phase: str = "") -> dict[str, Any]:
    """The settings given over the recorded ones, those of ``phase``: one
    given under either of its names replaces it under both.

    An analysis's ``options`` are merged one analysis at a time rather than
    replaced whole. Analyses named to run replace a recorded list of those
    to leave out, and the other way round, since a phase takes one or the
    other: the two together were refused.
    """
    from fastmdxplora.config.loader import over

    kept = over(phase, recorded, given)
    out = {key: recorded[key] for key in recorded if key in kept}
    for key, value in given.items():
        if key == "options" and isinstance(value, dict) and isinstance(out.get("options"), dict):
            merged = {name: dict(found) for name, found in out["options"].items()}
            for name, found in value.items():
                merged.setdefault(name, {}).update(found)
            out["options"] = merged
        else:
            out[key] = value
    if given.get("include") is not None:
        out.pop("exclude", None)
    elif given.get("exclude") is not None:
        out.pop("include", None)
    return out


def as_a_record(config: Any) -> Any:
    """A study's saved config (``resolved_config.yml``), loaded as data,
    read as its record: the reweighting pass's name dropped from each
    ``analysis`` block's ``include`` and ``exclude``
    (:func:`fastmdxplora.config.loader.without_the_reweighting_pass`), as
    :func:`phase_settings` reads it. `resume` loaded the record itself and
    gave it to the study as a Config, which refused the name a study saved
    by an earlier version lists. ``config`` is returned, changed in place."""
    from fastmdxplora.config.loader import (
        one_pressure_as_it_ran,
        without_the_reweighting_pass,
    )

    if not isinstance(config, dict):
        return config
    one_pressure_as_it_ran(config)
    blocks = [config.get("analysis")]
    for key in ("systems", "runs"):
        entries = config.get(key)
        if isinstance(entries, list):
            blocks += [entry.get("analysis") for entry in entries if isinstance(entry, dict)]
    for block in blocks:
        if isinstance(block, dict):
            without_the_reweighting_pass(block)
    return config
