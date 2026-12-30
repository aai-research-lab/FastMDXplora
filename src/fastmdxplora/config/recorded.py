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
    # A setting an older release accepted and no run used, out of the way
    # before the record is read: the study is still the study it was.
    # (The command that reads the study says so, once: this is asked many times.)
    drop_what_no_run_used(data, Path(source).parent, quietly=True)
    # A line about the record is said in the log of the study it is the
    # record of, where it is now: ``study``, or the folder the record is in.
    validate_config(data, as_record=True, study=study if study is not None else (
        Path(source).parent if Path(source).name == RECORDED else None))
    settings = dict(phase_options(data).get(phase, {}))
    if study is not None:
        leave_the_study_s_own_files(settings, data.get("output"), study,
                                    said=phase == "analysis")
    return settings


#: The folders of a study that hold its own frames: those it simulated, and
#: those of all its pieces joined.
_ITS_FRAMES = ("simulation", "joined")
_ITS_TOPOLOGIES = ("topology.pdb", "trajectory_topology.pdb")


def the_study_that_ran(trajectory: Any) -> Path | None:
    """The folder of the study whose own production ``trajectory`` is, by
    its place in it; None for any other file."""
    import os

    if not isinstance(trajectory, (str, Path)) or not str(trajectory):
        return None
    path = Path(os.path.abspath(Path(trajectory).expanduser()))
    if path.name != "production.dcd" or path.parent.name not in _ITS_FRAMES:
        return None
    return path.parent.parent


def may_be(folder: Path, said: Any) -> bool | None:
    """Whether ``said``, a folder as a record gives it, is ``folder``. None
    where it may be: one recorded as it was typed, `runs/a` or `.`, was read
    from a folder the record does not name, so any that ends so may be it."""
    import os

    if not said:
        return False
    try:
        typed = Path(os.path.normpath(Path(str(said)).expanduser()))
        if typed.is_absolute():
            return typed == folder or typed.resolve() == folder.resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    parts = [part for part in typed.parts if part != ".."]
    return None if not parts or list(folder.parts[-len(parts):]) == parts else False


def where_it_ran(study: Path, phases: tuple[str, ...] = ("simulation", "analysis")) -> list[str]:
    """The folders the study was in as it ran ``phases``, by its Manifest,
    which a copy carries whatever its config has said since."""
    import json

    from fastmdxplora import record_access

    path = Path(study) / "manifest.json"
    try:
        if not record_access.can_read(path):
            return []
        ran = json.loads(record_access.read_text(path, encoding="utf-8")).get("phases")
        return [str(Path(str(one["output_dir"])).parent) for one in ran
                if one.get("name") in phases and one.get("output_dir")
                and one.get("status") != "skipped"]
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return []


def _analysis_said(study: Path) -> dict[str, Any]:
    """The study's analysis manifest, or nothing."""
    import json

    from fastmdxplora import record_access
    from fastmdxplora.sharing import STUDY

    try:
        text = record_access.read_text(
            Path(study) / "analysis" / "analysis_manifest.json", encoding="utf-8")
        # A share unpacked by hand still has the word its folder was written
        # as: the study is where it lies, two above one of its runs.
        home = Path(study).absolute()
        if f"{STUDY}/runs/{home.name}/" in text and home.parent.name == "runs":
            home = home.parent.parent
        said = json.loads(text.replace(STUDY, json.dumps(str(home))[1:-1]))
    except (OSError, ValueError):
        return {}
    return said if isinstance(said, dict) else {}


def _another_is_there(trajectory: Path, study: Path) -> bool:
    """Whether a file is at ``trajectory`` that differs from what the study
    ran, where the study holds that."""
    import filecmp

    try:
        own = [one for folder in _ITS_FRAMES
               if (one := study / folder / "production.dcd").is_file()]
        return bool(own) and trajectory.is_file() and not any(
            filecmp.cmp(one, trajectory, shallow=False) for one in own)
    except OSError:
        return False


def _typed_apart(trajectory: Any, study: Path) -> bool:
    """Whether the study's analysis was given its folder and ``trajectory``
    both as typed from one folder, and the second is not in the first."""
    import os

    last = where_it_ran(study, ("analysis",))[-1:]
    path = Path(str(trajectory)).expanduser()
    if not last or path.is_absolute() or Path(last[0]).is_absolute():
        return False
    read = _analysis_said(study).get("trajectory_read_at")
    if isinstance(read, str) and Path(read).is_absolute() and (
            Path(read).parts[-len(path.parts):] == path.parts):
        # From where it was read, the folder both were typed in.
        typed_in = Path(*Path(read).parts[:-len(path.parts)])
        return os.path.normpath(typed_in / last[0]) != str(Path(read).parent.parent)
    return os.path.normpath(path.parent.parent) != os.path.normpath(last[0])


def is_its_own(trajectory: Any, study: Path, recorded_at: Any = None,
               phases: tuple[str, ...] = ("simulation", "analysis")) -> bool | None:
    """Whether ``trajectory`` is the frames ``study`` itself ran: in the
    study, or where the study was as it ran, of which it is a copy or from
    which it was moved. A study that ran none has none of its own.

    None where it cannot be told: a folder of the study's name, as typed to
    an earlier version, holds another trajectory now. It is another study's,
    or the study's first folder, run again since."""
    study = Path(study).absolute()
    home = the_study_that_ran(trajectory)
    if home is None:
        return False
    if home == study or home.resolve() == study.resolve():
        return True
    if not any((study / folder).is_dir() for folder in _ITS_FRAMES):
        return False
    analysed_in = _analysis_said(study).get("analysed_in")
    if analysed_in:
        # Said since 2.6.2, whole: where the study was, and nowhere else.
        return may_be(home, Path(str(analysed_in)).parent) is True
    ran_in = where_it_ran(study, phases)
    maybe = [may_be(home, said) for said in (recorded_at, *ran_in)]
    if not ran_in:
        maybe.append(None)  # Ended before its Manifest said where.
    if True in maybe:
        return True
    if None not in maybe or _typed_apart(trajectory, study):
        return False
    there = home / Path(trajectory).parent.name / "production.dcd"
    return None if _another_is_there(there, study) else True


def leave_the_study_s_own_files(settings: dict[str, Any], recorded_at: Any, study: Path, *,
                                said: bool = True) -> None:
    """Drop a recorded trajectory or topology that was the study's own.

    The record names the study's own files by the path the study had then,
    so a study moved or copied would analyse the frames at its old place,
    another study's if one is there now; and a study extended since would
    analyse its first piece, not its joined trajectory. Left out, the
    analysis finds the study's own frames where they are now. A trajectory
    from outside the study, which an analysis of an existing trajectory
    names, is kept. Where it cannot be told which it was, ``said`` says that
    the study's own is read: not where nothing is analysed.
    """
    study = Path(study)
    homes = [study.resolve()]
    if recorded_at:
        was = Path(str(recorded_at)).expanduser()
        if was.is_absolute() or was.resolve() != Path.cwd().resolve():
            homes.append(was.resolve())
    own = is_its_own(settings.get("trajectory"), study, recorded_at)
    if own is None and said:
        from fastmdxplora.utils.logging import get_logger

        get_logger("config").warning(
            "Reading this study's own trajectory. Its record, from an earlier version, names "
            "%s, which is not what this study simulated. To analyse that one, name it with "
            "--trajectory.", settings["trajectory"])
    if own is not False:
        # Where it was, though the record gives that as it was typed.
        homes.append(the_study_that_ran(settings["trajectory"]).resolve())
    if _found_as_typed(settings, recorded_at, study, homes):
        return
    for key in ("trajectory", "topology"):
        named = settings.get(key)
        if not named:
            continue
        path = Path(str(named)).expanduser()
        if not path.is_absolute():
            path = study / path
        if any(path.resolve().is_relative_to(home) for home in homes):
            settings.pop(key)
    if not settings.get("trajectory"):
        settings.pop("saving_interval_ps", None)


def _found_as_typed(settings: dict[str, Any], recorded_at: Any, study: Path,
                    homes: list[Path]) -> bool:
    """Put where it is now a trajectory from outside the study that was
    typed relative to another folder, which its record gives, with the
    topology beside it; whether one was. Read from the study, it was taken
    for a file of the study, and dropped."""
    from fastmdxplora.simulation.resume import _its_topology_now, _another_trajectory_named

    named = settings.get("trajectory")
    if not isinstance(named, str) or not named or Path(named).expanduser().is_absolute():
        return False
    found = _another_trajectory_named(study)
    if found is None or any(Path(found).resolve().is_relative_to(home) for home in homes):
        return False
    topology = _its_topology_now(study, {"analysis": dict(settings), "output": recorded_at},
                                 found).get("topology")
    settings["trajectory"] = found
    if topology:
        settings["topology"] = topology
    elif settings.get("topology") and not Path(str(settings["topology"])).is_absolute():
        settings.pop("topology")
    return True


def _is_a_record(source: Path) -> bool:
    """Whether the config at ``source`` was written by a study, of itself."""
    try:
        with open(source, encoding="utf-8") as text:
            return text.readline().startswith("# FastMDXplora resolved configuration")
    except (OSError, ValueError):
        return False


def leave_what_it_will_simulate(config: Any, *, source: str | Path | None = None,
                                output: Any = None, phases: list[str] | None = None) -> bool:
    """Drop from a config that simulates the trajectory of the run it is the
    record of, so that the new study analyses its own; whether one was.

    A study's record names its own frames by where they were, and says to be
    fed back to reproduce the study: the new study simulated, and then
    analysed the first one's frames. They are the record's own where they are
    the production of the folder it gives as its ``output``; where it gives
    that as typed, only in a file (``source``) that a study wrote. ``output``
    is what the file gave, where another has been put in its place since, and
    ``phases`` those that will run. Files a person names are not touched."""
    from fastmdxplora.config.before_run import phases_planned

    if not isinstance(config, dict):
        return False
    if not {"simulation", "analysis"} <= set(phases_planned(config) if phases is None else phases):
        return False
    said = output if output is not None else config.get("output")
    file = Path(source).expanduser().absolute() if source is not None else None
    record = file is not None and _is_a_record(file)
    entries = config.get("systems")
    dropped = False
    for holder in (config, *(entries if isinstance(entries, list) else ())):
        block = holder.get("analysis") if isinstance(holder, dict) else None
        if not isinstance(block, dict):
            continue
        topology = block.get("topology")
        beside = (Path(str(topology)).with_name("production.dcd") if topology
                  and Path(str(topology)).name in _ITS_TOPOLOGIES else None)
        # The topology is the record's too where the trajectory was taken out.
        named = block.get("trajectory") or beside
        home = the_study_that_ran(named)
        if home is None:
            continue
        if record and any((file.parent / one).is_dir() for one in _ITS_FRAMES):
            own = is_its_own(named, file.parent, said) is not False
        else:
            maybe = may_be(home, said)
            own = maybe is True or (maybe is None and record) or _is_now(home, said)
        if not own:
            continue
        left = {"trajectory", "saving_interval_ps", *(["topology"] if topology and Path(str(topology)).expanduser()
                                .absolute().is_relative_to(home) else [])}
        holder["analysis"] = {key: value for key, value in block.items() if key not in left}
        dropped = True
    if dropped:
        from fastmdxplora.utils.logging import get_logger

        get_logger("config").info(
            "The config names the trajectory of the run it is the record of. This study "
            "analyses what it simulates itself.")
    return dropped


def _is_now(home: Path, said: Any) -> bool:
    """Whether ``said``, read from the current folder, is ``home``."""
    try:
        return bool(said) and Path(str(said)).expanduser().resolve() == home.resolve()
    except (OSError, RuntimeError, ValueError):
        return False


def read_the_study_it_records(config: Any, *, source: str | Path | None,
                              phases: list[str] | None = None) -> None:
    """Name, in a config that analyses and does not simulate, the frames of
    the study whose record it is, where it names none and its own output has
    none: `analyze --config study/resolved_config.yml --output new`. The
    record does not name them, as they are where it is."""
    from fastmdxplora.analysis.analyze import own_frames
    from fastmdxplora.config.before_run import phases_planned

    if not isinstance(config, dict) or source is None:
        return
    planned = phases_planned(config) if phases is None else phases
    block = config.get("analysis") or {}
    file = Path(source).expanduser().absolute()
    if ("analysis" not in planned or "simulation" in planned or not isinstance(block, dict)
            or block.get("trajectory") or not config.get("output") or not _is_a_record(file)):
        return
    trajectory, topology = own_frames(file.parent)
    output = Path(str(config["output"])).expanduser()
    if not trajectory.is_file() or output.resolve() == file.parent.resolve() \
            or own_frames(output)[0].is_file():
        return
    config["analysis"] = {**block, "trajectory": str(trajectory),
                          **({} if block.get("topology") else {"topology": str(topology)})}
    from fastmdxplora.utils.logging import get_logger

    get_logger("config").info("Analysing the trajectory of the study the config is the "
                              "record of: %s", trajectory)


def study_config(study: Path, phases: list[str] | None = None, *,
                 carrying_on: bool | None = None,
                 asked: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """The config a study recorded, to run ``phases`` of it again where it
    is; None where it recorded none.

    Its own trajectory and topology are found where the study is now
    (:func:`leave_the_study_s_own_files`), and its structure from where the
    study is. Left out: the budget, which priced the study as first run; and
    where the simulation is not run again, a continuation it was started
    as (`simulation.resume_from`, `extra_ns`), which would otherwise carry
    the study on rather than analyse it. ``asked`` as in
    :func:`drop_what_no_run_used`.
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
        leave_the_study_s_own_files(analysis, recorded_at, study,
                                    said=phases is None or "analysis" in phases)
        config["analysis"] = analysis
        # Both lists, read as the analyses that ran, said in this study's
        # log: the record's ``output`` was dropped above, so the check of
        # the config returned saw no study to say it in.
        from fastmdxplora.config.loader import read_as_the_analyses_that_ran

        read_as_the_analyses_that_ran(config, study)
    # Running the simulation again is carrying the study on, so a value this
    # release refuses is refused rather than taken out: a study whose record
    # holds one would otherwise run on with the method's own value in its
    # place. Reading it for a report or an analysis takes it out.
    drop_what_no_run_used(
        config, study,
        carrying_on=(phases is None or "simulation" in phases)
        if carrying_on is None else carrying_on,
        analysing=phases is None or "analysis" in phases, asked=asked)
    simulation = config.get("simulation")
    if phases is not None and "simulation" not in phases and isinstance(simulation, dict):
        config["simulation"] = {key: value for key, value in simulation.items()
                                if key not in ("resume_from", "extra_ns")}
    return config


def with_the_phases_run(include: Any, exclude: Any, plan: "list[str] | None") -> tuple[Any, Any]:
    """A recorded phase selection with the phases run now added."""
    from fastmdxplora.replaced import ORDER

    now = [str(p) for p in plan or []]
    if isinstance(include, list) and include:
        include = [p for p in ORDER if p in {str(x) for x in include} | set(now)]
    if isinstance(exclude, list) and exclude:
        exclude = [p for p in exclude if str(p) not in now] or None
    return include, exclude


def phases_of_the_study(study: Path, plan: "list[str] | None") -> tuple[Any, Any] | None:
    """The phase selection of the study in this folder, one run or several,
    as phases ``plan`` are run of it: those its record says, those of it that
    ran and stay as they are, and these. None where nothing of it stays, or
    it has no record: the study is then what is run now.

    Run one by one (`fastmdx setup`, then `simulate`, `analyze` and
    `report`), each phase was recorded as the whole of the study, or the
    first was, and the Config said to reproduce it ran that phase alone."""
    import yaml

    from fastmdxplora.orchestrator import _a_simulation_recorded
    from fastmdxplora.replaced import phases_kept

    kept = phases_kept(study, plan or [])
    if not kept:
        return None
    try:
        record = yaml.safe_load((Path(study) / RECORDED).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(record, dict):
        return None
    if "simulation" in kept and not any(map(_a_simulation_recorded, run_folders(study))):
        # A trajectory from elsewhere, analysed with its page open: the
        # folder holds that page's record and no simulation.
        kept.remove("simulation")
    return with_the_phases_run(record.get("include_phase"), record.get("exclude_phase"),
                               [*kept, *(plan or [])])


def drop_what_no_run_used(config: dict[str, Any], study: Path, *,
                          carrying_on: bool = False, quietly: bool = False,
                          analysing: bool | None = None,
                          asked: dict[str, Any] | None = None) -> bool:
    """Take out of a record every biasing setting the method does not have.

    A release before 2.6.2 accepted `height` for `height_kjmol`, wrote it
    into the record, and ran with the default; umbrella accepted its own
    before the check that refuses them. The study is still the study it was,
    so reading, reporting, analysing and carrying it on must go on working;
    what cannot go on is the record passing such a setting to a run of its
    own, or being written out again as though it meant something. Each is
    taken out where it sits -- a typo inside `walls` takes the typo, not the
    wall -- with a line in the study's log saying so. True where any was.

    ``carrying_on`` is for a study that will run further rather than be read:
    a value this release refuses is then refused rather than taken out,
    because leaving it out would carry the study on with the method's
    default in its place. An unbiased control with `height_kjmol: 0` would
    come back biased, and its record would no longer say so.

    ``quietly`` says nothing of it in the log: for what counts or judges a
    study, beside the command that says it once.

    ``analysing`` is for a study whose analyses will run again, as
    ``carrying_on`` where it is not said: a setting of theirs that this
    release refuses is then refused. ``asked`` is the `include` or `exclude`
    of analyses the call gives in place of the study's: a setting of one it
    leaves out stops nothing.
    """
    from fastmdxplora.simulation.metadynamics import (
        settings_no_method_has,
        values_no_run_can_use,
        what_the_run_made_of_it,
    )
    from fastmdxplora.simulation.umbrella import settings_umbrella_does_not_have

    dropped: list[str] = []
    settled: list[str] = []
    refused: list[str] = []
    cleared: list[str] = []
    for where, simulation in _every_simulation_block(config):
        for name in ("metadynamics", "steered", "umbrella", "plumed"):
            block = simulation.get(name)
            if not isinstance(block, dict):
                continue
            paths = (settings_umbrella_does_not_have(block)
                     if name == "umbrella"
                     else settings_no_method_has(block, name))
            for path in paths:
                if _taken_out(block, path):
                    dropped.append(where + name + _said_path(path))
            # A value this release refuses, in a study that ran with it: the
            # record is read as the run read it, so the study can still be
            # reported on, analysed and carried on.
            if name == "umbrella":
                continue
            kept = block.get(AS_RECORDED)
            whole = not [key for key in block if key != AS_RECORDED]
            # A record is a file people edit, so what is kept is read as it
            # is found, not as it ought to be.
            for said_before, held_before in (kept or {}).items() \
                    if isinstance(kept, dict) else []:
                if whole:
                    # The block as a whole is what this release does not
                    # read, so no one setting in it is named as the fault.
                    if carrying_on:
                        _refuse_to_carry_it_on(
                            f"{where}{name}", dict(kept), study, kept=True,
                            block_itself=True)
                    break
                # Read once already, and kept: carrying the study on is
                # still carrying it on without the value it used, unless the
                # block now holds a value this release accepts in its place.
                if carrying_on and _still_refused(block, said_before, held_before,
                                                  name):
                    _refuse_to_carry_it_on(f"{where}{name}.{said_before}",
                                           held_before, study, kept=True)
            for path in values_no_run_can_use(block, name):
                held = _held_at(block, path)
                if held is _NOTHING:
                    continue
                ran = what_the_run_made_of_it(path[-1], held)
                said = where + name + _said_path(path)
                if ran is not None:
                    _put_back(block, path, ran)
                    settled.append(f"{said} ({held!r}, which ran as {ran})")
                    continue
                if carrying_on:
                    _refuse_to_carry_it_on(said, held, study)
                if _taken_out(block, path):
                    # Kept where it was recorded, under the pipeline's own
                    # name for what a run wrote about itself: a command that
                    # only reads a study writes the config it read back as
                    # the record, and the value the run used would be gone
                    # from the only copy of it.
                    _kept_in(block, _said_path(path).lstrip("."), held)
                    refused.append(f"{said} ({held!r})")
            # A rule that two settings break together (walls with no room
            # between them, a script nothing turns on), which the check
            # above cannot see one setting at a time.
            cleared.extend(_cleared_of_what_is_refused(
                simulation, name, where, study, carrying_on=carrying_on))
    ran_with = _settings_an_analysis_cannot_read(
        config, study, quietly=quietly,
        analysing=carrying_on if analysing is None else analysing, asked=asked)
    if quietly:
        return bool(settled or refused or cleared or dropped or ran_with)
    if settled:
        from fastmdxplora.utils.logging import get_logger

        get_logger("config").warning(
            "The record %s holds %s, which the run read as a whole number of "
            "steps. It is read the same way here.",
            Path(study) / RECORDED, ", ".join(sorted(settled)))
    if refused:
        from fastmdxplora.utils.logging import get_logger

        many = len(refused) > 1
        get_logger("config").warning(
            "The record %s holds %s, %s this release refuses. %s left out of "
            "what is read here, and no more is simulated without %s. What "
            "this study found does not change.",
            Path(study) / RECORDED, ", ".join(sorted(refused)),
            "values" if many else "a value", "They are" if many else "It is",
            "them" if many else "it")
    if cleared:
        from fastmdxplora.utils.logging import get_logger

        get_logger("config").warning(
            "The record %s holds %s, which this release does not read as a "
            "study to run: %s left out of what is run again. What this study "
            "found does not change.",
            Path(study) / RECORDED, ", ".join(sorted(cleared)),
            "they are" if len(cleared) > 1 else "it is")
    if not dropped:
        return bool(settled or refused or cleared or ran_with)
    from fastmdxplora.utils.logging import get_logger

    many = len(dropped) > 1
    get_logger("config").warning(
        "The record %s holds %s, which no run used. %s left out of what is "
        "run again; what this study found does not change.",
        Path(study) / RECORDED, ", ".join(sorted(dropped)),
        "They are" if many else "It is")
    return True


def _settings_an_analysis_cannot_read(config: dict[str, Any], study: Path, *,
                                      analysing: bool, quietly: bool = False,
                                      asked: dict[str, Any] | None = None) -> bool:
    """An analysis setting this release refuses, in a record of a study that
    ran with it.

    Reading the study is one thing and running its analyses again is
    another: taking a setting out and analysing again would give numbers
    under a setting the study never used, and the record would not say so.
    So it is refused where the analyses would run, and kept where they
    would not. A swept value is left as it is: its runs' folders are named
    for it, and the config's check passes it over where nothing is analysed.
    """
    from fastmdxplora.config.loader import (
        _analyses_every_entry_gives,
        _it_would_run,
    )

    ran_with: list[str] = []
    own = config.get("analysis")
    own = own if isinstance(own, dict) else {}
    asked = {"include": None, "exclude": None, **asked} if asked else {}
    # Which analyses run is the study's block and the system's laid over
    # each other, as the config's check reads them.
    blocks = [("analysis.", own, {**own, **asked}, _analyses_every_entry_gives(config))]
    blocks += [(f"systems[{entry.get('id') or index}].analysis.", entry["analysis"],
                {**own, **entry["analysis"], **asked}, frozenset())
               for index, entry in enumerate(config.get("systems") or [])
               if isinstance(entry, dict) and isinstance(entry.get("analysis"), dict)]
    sweep = config.get("sweep")
    if analysing and isinstance(sweep, dict):
        swept = sweep.get("analysis.options")
        blocks += [("sweep.analysis.", {"options": value}, {**own, **asked}, frozenset())
                   for value in (swept if isinstance(swept, list) else [swept])]
    for where, block, plan, replaced in blocks:
        if not isinstance(block.get("options"), dict):
            continue
        for name, given in list(block["options"].items()):
            if not isinstance(given, dict) or not _it_would_run(str(name), plan):
                # Settings for an analysis this study does not run are read
                # by nothing, here as in a config somebody writes.
                continue
            before = given.get(AS_RECORDED)
            before = before if isinstance(before, dict) else {}
            read, kept, refusal = _as_the_analysis_can_read_it(str(name), {
                **before, **{key: value for key, value in given.items()
                             if key != AS_RECORDED}}, named=bool(plan.get("include")))
            if refusal is not None and analysing and str(name) not in replaced:
                _refuse_to_analyse_it(refusal, study)
            if refusal is None and not before:
                continue
            block["options"][name] = {**read, **(
                {AS_RECORDED: {**kept, **{key: value for key, value in before.items()
                                          if key in kept}}} if kept else {})}
            new = {key: value for key, value in kept.items() if key not in before}
            if new:
                ran_with.append(f"{where}options.{name} ({new!r})")
    if ran_with and not quietly:
        from fastmdxplora.utils.logging import get_logger

        get_logger("config").warning(
            "The record %s holds %s, which this release refuses. The "
            "analyses ran with it, and what they found does not change; no "
            "analysis is run without it.",
            Path(study) / RECORDED, ", ".join(sorted(ran_with)))
    return bool(ran_with)


def _as_the_analysis_can_read_it(
        name: str, given: dict[str, Any], *, named: bool) -> tuple[dict[str, Any], dict[str, Any], Any]:
    """An analysis's settings as this release reads them, those it refuses,
    and the refusal (None where it reads them all). Only the setting a
    refusal names is set apart; one that names none sets them all apart."""
    from fastmdxplora.config.loader import ConfigError, _read_as_the_analysis_reads_them

    read, kept, first = dict(given), {}, None
    while True:
        try:
            _read_as_the_analysis_reads_them(name, read, context="analysis", named=named)
            return read, kept, first
        except ConfigError as refusal:
            first = first or refusal
            option = str(refusal.refusal.details.get("option") or "")
            if option not in read:
                return {}, dict(given), first
            kept[option] = read.pop(option)


def _refuse_to_analyse_it(refusal: Any, study: Path) -> None:
    from fastmdxplora.batch.explorer import campaign_of
    from fastmdxplora.config.loader import ConfigError

    whole = campaign_of(Path(study))
    said = (f"{refusal} The record of this study holds that value, and analysing "
            "without it would give numbers under a setting the study never used. ")
    if _sweeps_its_analyses(whole or Path(study)):
        raise ConfigError(
            f"{said}Its runs are named for the settings it sweeps, so correct "
            f"the value in a copy of {(whole or Path(study)) / RECORDED} and run "
            "that in a new folder.",
            code=refusal.code, **refusal.refusal.details) from refusal
    raise ConfigError(
        f"{said}Put a value this release accepts in {Path(study) / RECORDED}"
        + (f", and in the study's own {whole / RECORDED}," if whole else "")
        + " and run the analyses again: they then run with that value, and "
        "the record says so.",
        code=refusal.code, **refusal.refusal.details) from refusal


def _sweeps_its_analyses(study: Path) -> bool:
    """Whether the study's record sweeps the settings of its analyses."""
    import yaml

    try:
        sweep = yaml.safe_load((study / RECORDED).read_text(encoding="utf-8"))["sweep"]
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        return False
    return isinstance(sweep, dict) and "analysis.options" in sweep


def _said_path(path: tuple[Any, ...]) -> str:
    """`walls.kappaa`, and `variables[1].height_kjmol` for one of two."""
    said = ""
    for step in path:
        said += f"[{step}]" if isinstance(step, int) else f".{step}"
    return said


def _every_simulation_block(config: dict[str, Any]):
    """The study's own simulation block and each system's, with how to name
    where it is. A record of several systems keeps a block per system, and a
    setting left in one of those refuses the config just the same."""
    simulation = config.get("simulation")
    if isinstance(simulation, dict):
        yield "simulation.", simulation
    for index, entry in enumerate(config.get("systems") or []):
        if isinstance(entry, dict) and isinstance(entry.get("simulation"), dict):
            named = entry.get("id") or index
            yield f"systems[{named}].simulation.", entry["simulation"]


#: Where a value this release refuses is kept in a record it has read, so
#: the record still says what the run used. One name, used by the loader's
#: checks (which let it through) and by the readings here (which write it).
from fastmdxplora.config.loader import AS_RECORDED_IN_A_BLOCK as AS_RECORDED


def _still_refused(block: dict[str, Any], said: str, held: Any,
                   name: str) -> bool:
    """Whether a value kept from a reading still stands in the way.

    Where the block now holds a value this release accepts under the same
    name, the kept one is history: the study was corrected, and carrying it
    on runs what the block says.
    """
    from fastmdxplora.config.loader import ConfigError
    from fastmdxplora.simulation.metadynamics import check_biasing_values

    key = said.rsplit(".", 1)[-1]
    here: Any = block
    for step in said.split(".")[:-1]:
        here = here.get(step) if isinstance(here, dict) else None
    now = here.get(key) if isinstance(here, dict) else None
    if now is None:
        return True
    try:
        check_biasing_values({key: now}, name)
    except ConfigError:
        return True
    except Exception:
        return True
    return False


def _refuse_to_carry_it_on(said: str, held: Any, study: Path, *,
                           kept: bool = False,
                           block_itself: bool = False) -> None:
    from fastmdxplora.config.loader import ConfigError

    if block_itself:
        raise ConfigError(
            f"The record of this study holds a {said.rsplit('.', 1)[-1]} "
            f"block this release does not read: {held!r}. Simulated without "
            "it, the study would simulate something else than it records. "
            f"Write a block this release reads in {study / RECORDED} and take "
            f"`{AS_RECORDED}` out of it, or take the block out to run unbiased.",
            code="config.option.not_permitted", option=said, given=held)
    raise ConfigError(
        f"The record of this study holds {said}: {held!r}, which this "
        "release refuses. Simulated without it, the study would simulate "
        "something else than it records: the method's own value would stand "
        f"in its place. Put a value this release accepts in {study / RECORDED}"
        + (f" and take the setting out of `{AS_RECORDED}`, where a reading "
           "of this study kept it" if kept else "")
        + ", or take the block out to run unbiased.",
        code="config.option.not_permitted", option=said, given=held)


def _cleared_of_what_is_refused(simulation: dict[str, Any], name: str,
                                where: str, study: Path, *,
                                carrying_on: bool) -> list[str]:
    """Settings taken out until the block is one this release reads.

    A rule that two settings break together names them in its refusal, and
    the refusal is what says which to take out. Where a block cannot be
    cleared, the block itself goes: a study is read whatever its record
    holds.
    """
    from fastmdxplora.config.loader import ConfigError
    from fastmdxplora.simulation.metadynamics import check_biasing_keys

    block = simulation.get(name)
    if not isinstance(block, dict) or name == "umbrella":
        # An umbrella block is checked inside `expand_umbrella`, while the
        # config file is read and before anything can be taken out of it, so
        # it is not cleared here.
        return []

    from fastmdxplora.config.loader import _check_what_it_needs_to_start

    def read_it() -> None:
        if not [key for key in block if key != AS_RECORDED]:
            return  # nothing left but what a reading kept
        check_biasing_keys(block, name, where="")
        # What a study must have before it starts. A record that holds no
        # hill width is of a study that never laid a hill.
        _check_what_it_needs_to_start(block, name)

    taken: list[str] = []
    for _ in range(8):
        try:
            read_it()
            return taken
        except ConfigError as refusal:
            if carrying_on:
                raise ConfigError(
                    f"{refusal} The record of this study says so: correct it "
                    f"in {study / RECORDED}. Simulated without it, the study "
                    "would simulate something else than it records.",
                    code=refusal.code, **refusal.refusal.details) from refusal
            named = refusal.refusal.details.get("options") or [
                refusal.refusal.details.get("option")]
            gone = False
            for option in named:
                held = _removed_by_its_name(block, str(option or ""))
                if held is not _NOTHING:
                    taken.append(f"{where}{name}.{option} ({held!r})")
                    _kept_in(block, str(option), held)
                    gone = True
                    # A bound block left empty by its own settings going is
                    # no block: it is not listed again on its own.
                    parent, _, _ = str(option).rpartition(".")
                    if parent and isinstance(block.get(parent), dict) \
                            and not block[parent]:
                        del block[parent]
            if not gone:
                break
        except Exception:
            break
    # Nothing named, or naming it did not settle it: the block is not one
    # this release can read, and the study is read without it.
    # The block kept where it stands, with nothing left for a run to use:
    # the record still says what the study was asked to do, and a command
    # that would simulate more of it refuses on what is here.
    held = {key: value for key, value in block.items() if key != AS_RECORDED}
    kept = block.get(AS_RECORDED)
    block.clear()
    block[AS_RECORDED] = {**held, **(kept if isinstance(kept, dict) else {})}
    taken.append(f"{where}{name} ({held!r})")
    return taken


def _removed_by_its_name(block: dict[str, Any], option: str) -> Any:
    """The setting an option names (`walls.lower`, `variables[1].sigma`)
    taken out of the block, or `_NOTHING` where it holds no such setting."""
    import re

    steps: list[Any] = []
    for piece in option.split("."):
        head, *indexes = re.split(r"\[(\d+)\]", piece)
        if head:
            steps.append(head)
        steps.extend(int(index) for index in indexes if index.isdigit())
    if not steps:
        return _NOTHING
    held = _held_at(block, tuple(steps))
    if held is _NOTHING:
        return _NOTHING
    return held if _taken_out(block, tuple(steps)) else _NOTHING


def _kept_in(block: dict[str, Any], said: str, held: Any) -> None:
    """What a reading took out, kept where the record can still say it. An
    entry already there is what an earlier reading kept, and stays: it is
    the value a run used, and this one is a later edit."""
    keeping = block.get(AS_RECORDED)
    if not isinstance(keeping, dict):
        keeping = {}
        block[AS_RECORDED] = keeping
    keeping.setdefault(said, held)


_NOTHING = object()


def _held_at(block: dict[str, Any], path: tuple[Any, ...]) -> Any:
    """What sits at `path`, or `_NOTHING` where nothing does."""
    here: Any = block
    for step in path:
        if isinstance(here, dict) and step in here:
            here = here[step]
        elif isinstance(here, list) and isinstance(step, int) and step < len(here):
            here = here[step]
        else:
            return _NOTHING
    return here


def _put_back(block: dict[str, Any], path: tuple[Any, ...], value: Any) -> None:
    here: Any = block
    for step in path[:-1]:
        here = here[step]
    here[path[-1]] = value


def _taken_out(block: dict[str, Any], path: tuple[Any, ...]) -> bool:
    """One setting removed by its path, or False where the path does not
    lead to one: a record is read as it is, not as it ought to be."""
    here: Any = block
    for step in path[:-1]:
        if isinstance(here, dict) and step in here:
            here = here[step]
        elif isinstance(here, list) and isinstance(step, int) and step < len(here):
            here = here[step]
        else:
            return False
    if isinstance(here, dict) and path[-1] in here:
        del here[path[-1]]
        return True
    return False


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
        for name, phases in (("include_phase", include), ("exclude_phase", exclude)):
            if phases:
                config[name] = phases
            else:
                config.pop(name, None)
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
        # A seed of 0 is not a seed but a request for one, so the seed the
        # run drew is the study's own and goes back into it. Every other
        # seed is one run's, and a study of several keeps each where it is.
        for phase_name, made in decided.items():
            drawn = made.get("random_seed")
            if (drawn is not None and phase_name == phase
                    and held.get("random_seed") == 0):
                held["random_seed"] = drawn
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
