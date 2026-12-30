"""A config that names a study to extend, held to what an extension can do.

`simulation.resume_from` naming a study runs its next segment inside it, the
same study: its system, its physics, its frames' spacing. Only the length,
how often the piece writes its checkpoint and the device it runs on are the
extension's own. Every other setting the config stated was dropped without a
word: a study at 300 K extended "at 350 K" ran at 300 K, and its report said
so to whoever read it that far.

A stated setting that is the study's own is taken as said again, so a whole
config with `resume_from` added still extends its study. One that differs is
refused before anything is written.
"""

from __future__ import annotations

import copy
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger("fastmdx.simulation.extending")

#: What an extension reads from its config: which study, how much more, how
#: often the piece writes its checkpoint, and the device it runs on. An
#: unsealed checkpoint of the study's own is accepted without being asked.
READ = frozenset({"resume_from", "duration_ns", "extra_ns",
                  "checkpoint_interval_steps", "device_index", "resume_unsealed"})

#: How a run is watched and which Agent mode a phase is in: not what is run.
NOT_THE_RUN = frozenset({
    "agent", "live_telemetry", "telemetry_interval", "dashboard_ligand_resname",
    "dashboard_binding_pocket_cutoff_A", "dashboard_max_playback_frames"})

#: An extension neither minimises nor equilibrates, so saying so is saying
#: what it does, whatever the study's first run did.
AS_AN_EXTENSION_RUNS: dict[str, Any] = {
    "minimize": False, "nvt_steps": 0, "npt_steps": 0,
    "nvt_duration_ns": 0, "npt_duration_ns": 0}


def _block(config: dict[str, Any], phase: str) -> dict[str, Any]:
    block = config.get(phase)
    return dict(block) if isinstance(block, dict) else {}


def _said_alike(config: dict[str, Any]) -> dict[str, Any]:
    """The config with each setting under every name it has, as the loader
    reads it, so one spelling is compared with the other."""
    from fastmdxplora.config.loader import ConfigError, _settle_the_words_that_mean_one_thing

    settled = copy.deepcopy(config)
    try:
        _settle_the_words_that_mean_one_thing(settled)
    except (ConfigError, TypeError, ValueError):
        # A record edited since: compared as written.
        return copy.deepcopy(config)
    return settled


def _each_system_s(config: dict[str, Any], phase: str) -> list[dict[str, Any]]:
    """The phase's settings for each system the config names, those stated
    for it over the study-wide ones, as a run of it takes them."""
    from fastmdxplora.config.loader import over

    entries = config.get("systems")
    entries = [entry for entry in entries if isinstance(entry, dict)] if isinstance(
        entries, list) else []
    return [over(phase, _block(config, phase), _block(entry, phase)) for entry in entries or [{}]]


def pressure_bar(block: dict[str, Any]) -> Any:
    """The pressure a simulation block asks for, in bar."""
    from fastmdxplora.simulation.runner import ATM_TO_BAR

    # As the runner reads them: bar where stated, then atmospheres, then 1 bar.
    bar, atm = block.get("pressure_bar"), block.get("pressure_atm")
    if bar is not None:
        return bar
    if isinstance(atm, (int, float)):
        return atm * ATM_TO_BAR
    return 1.0 if atm is None else atm


def _the_study_s(study: Path, phase: str, name: str, recorded: dict[str, Any]) -> Any:
    """What the study has for a setting: its record, else what its run worked
    out, else the default."""
    from fastmdxplora.config.schema import PHASE_SCHEMAS
    from fastmdxplora.simulation import resume
    from fastmdxplora.simulation.ensembles import resolve_ensemble

    value = recorded.get(name)
    if phase == "simulation":
        if name == "trajectory_interval_steps":
            return resume.trajectory_interval_of(study) or value
        if name == "ensemble":
            return value or resolve_ensemble(recorded)
        if name in ("pressure_bar", "pressure_atm"):
            return pressure_bar(recorded)
        if name in ("nvt_steps", "npt_steps", "nvt_duration_ns", "npt_duration_ns",
                    "production_steps") and value is None:
            return _length(recorded, name)
    if value is not None:
        return value
    return next((field.default for field in PHASE_SCHEMAS[phase].fields
                 if field.name == name), None)


def _length(recorded: dict[str, Any], name: str) -> Any:
    """A stage's length in the unit asked, from the study's own plan."""
    from fastmdxplora.simulation.lengths import DEFAULT_TIMESTEP_FS
    from fastmdxplora.simulation.runner import plan_stages

    timestep = float(recorded.get("timestep_fs") or DEFAULT_TIMESTEP_FS)
    plan = plan_stages(timestep_fs=timestep, **{
        key: recorded.get(key) for key in (
            "duration_ns", "nvt_steps", "npt_steps", "production_steps",
            "nvt_duration_ns", "npt_duration_ns")})
    if name.endswith("_steps"):
        return plan[name]
    return round(plan[name.replace("_duration_ns", "_steps")] * timestep * 1e-6, 9)


def _where_it_was(study: Path, own: Any) -> str:
    from fastmdxplora.simulation.pipeline import (
        _prepared_system_recorded,
        the_system_a_study_simulated,
    )

    place = (_prepared_system_recorded(study) or {}).get(
        "resolved") or the_system_a_study_simulated(study)
    return f"{own}, another system, at {place}" if place else str(own)


def _is_its_system(study: Path, stated: Any, recorded: dict[str, Any]) -> bool:
    """Whether a stated `setup_from` is the system the study simulated, by
    content: one folder has many spellings, and one name may be another
    system where this is run from."""
    from fastmdxplora.refusals import MissingResultError
    from fastmdxplora.simulation.pipeline import (
        _as_named,
        _prepared_system_recorded,
        _where_the_system_was_prepared,
        system_digest,
        the_system_a_study_simulated,
    )

    try:
        reference = _prepared_system_recorded(study)
        if reference is not None:
            simulated = reference["system_xml_sha256"]
        else:
            found = the_system_a_study_simulated(study)
            simulated = system_digest(found) if found is not None else None
        named = system_digest(_where_the_system_was_prepared(None, stated)[0])
    except MissingResultError:
        # Refused when it is extended, with what was found.
        return True
    if named is not None and simulated is not None:
        return named == simulated
    # One of them is not there to be read: the name is all there is.
    own = recorded.get("setup_from") or recorded.get("prepared_from")
    return (str(stated) == str(own)
            or _as_named(stated).resolve() in (study, study / "setup"))


def _is_the_study_s(study: Path, phase: str, name: str, stated: Any,
                    recorded: dict[str, Any]) -> tuple[bool, Any]:
    """Whether a stated setting is the study's own, and what the study has."""
    from fastmdxplora.config.diff import _same

    if phase == "simulation":
        if name in AS_AN_EXTENSION_RUNS and stated == AS_AN_EXTENSION_RUNS[name]:
            return True, None
        if name in ("setup_from", "prepared_from"):
            own = recorded.get("setup_from") or recorded.get("prepared_from") or str(study)
            same = _is_its_system(study, stated, recorded)
            # One name can be two places, so where the study's was is said.
            return same, own if same else _where_it_was(study, own)
    has = _the_study_s(study, phase, name, recorded)
    if phase == "analysis" and name == "include" and isinstance(has, list) \
            and isinstance(stated, list):
        # The record holds the plan, with the image check every plan has.
        return {*stated, "image_check"} == {*has, "image_check"}, has
    if phase == "analysis" and name == "exclude" and isinstance(stated, list) \
            and isinstance(recorded.get("include"), list):
        # The record names those it runs: left out are the others.
        return not {*stated} & {*recorded["include"]}, has
    if isinstance(stated, str) and isinstance(has, str) \
            and stated.lower() == has.lower() and _a_word_of_its_own(phase, name):
        return True, has
    if name == "production_steps" and stated in _first_steps(study):
        # Its first run's own count: an extended study's record holds the
        # length of every piece in its place.
        return True, has
    if phase == "simulation" and name in ("pressure_bar", "pressure_atm"):
        return _same(pressure_bar({name: stated}), has), f"{has} bar"
    if phase == "setup" and not _same(stated, has):
        # The config a study was made with, given again: its record holds
        # what setup made of it (the padding grown to clear the cutoff, the
        # force field `auto` chose), and either is the study's.
        return any(_same(stated, other) for other in _asked_of_setup(study, name)), has
    if name == "platform":
        # `auto` recorded, and the platform it found named: the same one.
        return (_same(stated, has) or str(stated).lower() in
                {str(has).lower(), str(_run_record(study).get("platform_used")).lower()}), has
    return _same(stated, has), has


def _a_word_of_its_own(phase: str, name: str) -> bool:
    """Whether a setting is one of a few words, read in any letter case: not
    a file, a selection or an ion."""
    from fastmdxplora.config.schema import PHASE_SCHEMAS

    field = PHASE_SCHEMAS[phase].get(name)
    # Setup reads the bond constraints so, naming them itself.
    return name == "constraints" or bool(field is not None and field.choices)


def _asked_of_setup(study: Path, name: str) -> list[Any]:
    """What the study's setup was asked for a setting, and what it chose."""
    import json

    from fastmdxplora.refusals import MissingResultError
    from fastmdxplora.simulation.pipeline import setup_records_of

    try:
        folder = setup_records_of(study)
        record = json.loads((folder / "setup_parameters.json").read_text(
            encoding="utf-8")) if folder is not None else {}
    except (OSError, ValueError, MissingResultError):
        return []
    found = [block.get(name) for block in (record.get("parameters"), record.get("resolved"))
             if isinstance(block, dict)]
    if name == "forcefield":
        chosen = record.get("resolved_forcefield")
        found.append(chosen.get("name") if isinstance(chosen, dict) else chosen)
    return [value for value in found if value is not None]


def _run_record(study: Path) -> dict[str, Any]:
    """What the study's first run recorded of itself, where it finished."""
    from fastmdxplora.config.recorded import _phase_file

    return _phase_file(study, "simulation")


def _recorded_as_it_ran(study: Path) -> dict[str, Any] | None:
    """The study's config with what its phases say they ran with, which the
    next piece runs with (`resume.continuation_of`): held to a record written
    over since, the study's own temperature was refused as another. None
    where it cannot be read."""
    from fastmdxplora.config.recorded import as_the_phases_ran
    from fastmdxplora.simulation.resume import _read_config

    recorded, _why = _read_config(study / "resolved_config.yml")
    return as_the_phases_ran(recorded, study) if recorded is not None else None


def _first_steps(study: Path) -> tuple[int, ...]:
    """The production steps the study's first run was asked for: as it
    recorded them at its end, and as its live record has them where it was
    stopped before that."""
    import json

    from fastmdxplora.simulation.lengths import stage_lengths

    found = []
    record = _run_record(study)
    if record:
        found.append(stage_lengths(record)["production"]["steps"])
    try:
        # What the runner logs of a run as it starts (its telemetry), kept
        # whatever the study's config is written as after it is extended.
        live = json.loads((study / "simulation" / "live_status.json").read_text(encoding="utf-8"))
        found.append(live.get("production_steps_planned"))
    except (OSError, ValueError, AttributeError):
        pass
    return tuple(steps for steps in found if isinstance(steps, int) and steps > 0)


def _system_named(value: Any) -> str:
    return str(value.get("system") if isinstance(value, dict) else value)


def _another_system(study: Path, stated: Any, recorded: Any) -> tuple[str, str] | None:
    """The system the config names and the study's, where they are not one.
    The same name is the same system. Under another path, the files are
    compared where both can be read, else their names."""
    if not isinstance(stated, list) or not isinstance(recorded, list) or len(recorded) != 1:
        return None
    from fastmdxplora.simulation.resume import _found_from

    theirs = _system_named(recorded[0])
    for entry in stated:
        named = _system_named(entry)
        if named == theirs:
            continue
        try:
            same = Path(named).expanduser().read_bytes() == Path(
                _found_from(study, theirs)).expanduser().read_bytes()
        except OSError:
            same = Path(named).name.lower() == Path(theirs).name.lower()
        if not same:
            return named, theirs
    return None


def settings_not_kept(study: str | Path, config: dict[str, Any]
                      ) -> tuple[list[tuple[str, Any, Any]], list[str]]:
    """What a config that extends ``study`` states and the extension would
    not do: the settings that differ from the study's, each with what was
    stated and what the study has; and those of its analysis and report that
    differ, which the extension runs as the study has them."""
    root = Path(study).expanduser().resolve()
    recorded = _recorded_as_it_ran(root)
    if recorded is None:
        # Said by the plan, with why.
        return [], []
    recorded, stated = _said_alike(recorded), _said_alike(config)
    differ: list[tuple[str, Any, Any]] = []
    another = _another_system(root, stated.get("systems"), recorded.get("systems"))
    if another is not None:
        differ.append(("systems", *another))
    if stated.get("sweep"):
        differ.append(("sweep", stated["sweep"], None))
    for phase in ("setup", "simulation"):
        theirs = _each_system_s(recorded, phase)[0]
        for block in _each_system_s(stated, phase):
            for name, value in block.items():
                if value is None or name in NOT_THE_RUN or (
                        phase == "simulation" and name in READ) or (
                        # The earlier name of the setting beside it.
                        name == "prepared_from" and block.get("setup_from") == value):
                    continue
                same, has = _is_the_study_s(root, phase, name, value, theirs)
                if not same and (f"{phase}.{name}", value, has) not in differ:
                    differ.append((f"{phase}.{name}", value, has))
    unused = []
    for phase in ("analysis", "report"):
        theirs = _each_system_s(recorded, phase)[0]
        for block in _each_system_s(stated, phase):
            for name, value in block.items():
                if (value is not None and name not in NOT_THE_RUN
                        and f"{phase}.{name}" not in unused
                        and not _is_the_study_s(root, phase, name, value, theirs)[0]):
                    unused.append(f"{phase}.{name}")
    unused += [name for name in ("include_phase", "exclude_phase", "execution", "budget_hours")
               if stated.get(name) and stated[name] != recorded.get(name)]
    output = stated.get("output")
    if output and str(output) != str(recorded.get("output")) and (
            Path(str(output)).expanduser().resolve() != root):
        unused.append("output")
    return differ, unused


def _answer(message: str, *, code: str, **details: Any) -> dict[str, Any]:
    from fastmdxplora.refusals import StudyError, refusal_of

    return {"ok": False, "stage": "planning", "error": message,
            "refusal": refusal_of(StudyError(message, code=code, **details)).as_dict()}


def _refused(study: Path, differ: list[tuple[str, Any, Any]]) -> dict[str, Any]:
    said = "; ".join(
        f"`{name}: {value}`" + (f" (the study has {has})" if has is not None else
                                " (the study has none)")
        for name, value, has in differ)
    one = len(differ) == 1
    message = (
        f"An extension carries {study.name} on as it was, and this config states "
        f"{'a setting' if one else 'settings'} the study does not have: {said}. "
        "Nothing was run. Leave "
        f"{'it' if one else 'them'} out to extend the study, or start a new study with "
        f"{'it' if one else 'them'}.")
    if any(name == "simulation.production_steps" for name, _, _ in differ):
        message += (" An extension's length is `duration_ns`, the production the study "
                    "should end with, or `extra_ns`, how much more.")
    return _answer(message, code="simulation.resume.setting_differs", path=str(study),
                   settings=[name for name, _, _ in differ])


def _of_several_runs(study: Path) -> dict[str, Any] | None:
    """A folder of several runs is no run to extend: each of them is."""
    if (study / "simulation").is_dir() or not (study / "runs").is_dir():
        return None
    names = sorted(run.name for run in (study / "runs").iterdir() if run.is_dir())
    if not names:
        return None
    shown = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
    return _answer(
        f"{study.name} is a study of several runs ({shown}), and one run is extended at a "
        f"time. Name its folder in `simulation.resume_from`: {study / 'runs' / names[0]}, "
        "with the settings of that run or none. `fastmdx resume` finishes the whole "
        "study where it stopped"
        + (", and recombines an umbrella study's windows with what was added to them."
           if (study / "pmf.json").is_file() else "."),
        code="config.option.inapplicable", option="simulation.resume_from")


@dataclass(frozen=True)
class Asked:
    """What a config asks of the study it extends."""

    #: The production in all, or how much more (`resume.extend_study`).
    total_ns: float | None = None
    more_ns: float | None = None
    #: Why the study is not extended, as `extend_study` answers.
    refused: dict[str, Any] | None = None
    #: The settings stated that an extension does not use.
    unused: tuple[str, ...] = ()
    #: That it would end between two frames, "" where it ends on one.
    uneven: str = ""

    def said_in_the_log(self) -> None:
        if self.uneven:
            logger.warning("%s", self.uneven)
        if self.unused:
            logger.warning(
                "Not used: %s. An extended study keeps its folder, and is analysed and "
                "reported again with its own settings. To analyse it with others, run "
                "`fastmdx analyze` on it once it is extended.",
                ", ".join(f"`{name}`" for name in self.unused))


def _lengths(study: Path, simulation: dict[str, Any]) -> Asked:
    """The total or the extra production asked for, or an answer refusing
    them. A study's own `duration_ns` said again beside `extra_ns` is the
    study's, not a total asked for."""
    from fastmdxplora.config.diff import _same
    from fastmdxplora.simulation.lengths import DEFAULT_TIMESTEP_FS, steps_in
    from fastmdxplora.simulation.resume import (
        adds_no_frame,
        production_done_ns,
        trajectory_interval_of,
    )

    total, more = simulation.get("duration_ns"), simulation.get("extra_ns")
    recorded = _block(_recorded_as_it_ran(study) or {}, "simulation")
    timestep = float(recorded.get("timestep_fs") or DEFAULT_TIMESTEP_FS)
    if more is not None and more <= 0:
        return Asked(refused=_answer(
            f"`extra_ns` is how much more production to run, above 0; got {more:g}.",
            code="config.option.out_of_range", option="simulation.extra_ns", given=more,
            minimum=0))
    if total is not None and more is not None:
        own = [recorded.get("duration_ns"), _length(recorded, "production_steps") * timestep / 1e6,
               *(steps * timestep / 1e6 for steps in _first_steps(study))]
        if not any(_same(total, length) or (length is not None and abs(total - length) < 1e-9)
                   for length in own):
            return Asked(refused=_answer(
                f"This config states both `duration_ns: {total:g}`, the production the study "
                f"should end with, and `extra_ns: {more:g}`, how much more to run. State one.",
                code="config.option.conflicting",
                options=["simulation.duration_ns", "simulation.extra_ns"]))
        total = None
    interval = trajectory_interval_of(study)
    wanted = more if more is not None else (
        total - production_done_ns(study) if total is not None else None)
    if wanted is not None and wanted > 0:
        name, given = ("extra_ns", more) if more is not None else ("duration_ns", total)
        short = adds_no_frame(
            f"`{name}: {given:g}` " + ("is" if more is not None else "in all leaves"),
            wanted, interval, timestep)
        if short:
            return Asked(refused=_answer(
                short, code="config.option.out_of_range", option=f"simulation.{name}",
                given=given, minimum=given - wanted + (interval or 1) * timestep * 1e-6))
    uneven = ""
    if wanted is not None and wanted > 0 and interval:
        steps = steps_in(round(wanted, 6), timestep)
        if steps % interval:
            uneven = (
                f"This extension is {steps:,} steps, not a multiple of the {interval:,} between "
                "frames, so it ends between two frames and could not be extended again. "
                f"An extension of {-(-steps // interval) * interval * timestep * 1e-6:g} ns "
                "would end on one.")
    return Asked(total_ns=total, more_ns=more, uneven=uneven)


def _as_a_new_run_s(config: dict[str, Any]) -> dict[str, Any]:
    """The config as the validator is to read it. A new run's length is given
    once; here `duration_ns` is the total and the study's own
    `production_steps` may stay beside it."""
    config = copy.deepcopy(config)
    simulation = config.get("simulation")
    if isinstance(simulation, dict) and simulation.get("duration_ns") is not None:
        simulation.pop("production_steps", None)
    return config


def asked_of(study: str | Path, config: dict[str, Any]) -> Asked:
    """What an extension of ``study`` as this config asks would take, or why
    it is not extended: one reading for the run, its dry run and a plan."""
    from dataclasses import replace

    from fastmdxplora.config.loader import ConfigError, validate_config
    from fastmdxplora.refusals import refusal_of

    root = Path(study).expanduser().resolve()
    from fastmdxplora.simulation.resume import a_piece_of

    piece = a_piece_of(study)
    if piece:
        return Asked(refused={"ok": False, "stage": "planning", "error": piece})
    several = _of_several_runs(root)
    if several is not None:
        return Asked(refused=several)
    try:
        # From Python a config comes unread: a misspelled name is said so,
        # not said to be a setting the study lacks.
        validate_config(_as_a_new_run_s(config))
    except ConfigError as exc:
        return Asked(refused={"ok": False, "stage": "planning", "error": str(exc),
                              "refusal": refusal_of(exc).as_dict()})
    differ, unused = settings_not_kept(root, config)
    if differ:
        return Asked(refused=_refused(root, differ))
    return replace(_lengths(root, _each_system_s(config, "simulation")[0]),
                   unused=tuple(unused))


def extension_as_configured_said(study: str | Path, config: dict[str, Any]
                                 ) -> tuple[bool, str]:
    """What `extend_as_configured` would do, or why it would not, with
    nothing moved or run: the dry run."""
    from fastmdxplora.simulation.resume import extension_said

    asked = asked_of(study, config)
    if asked.refused is not None:
        return False, str(asked.refused["error"])
    possible, said = extension_said(study, total_ns=asked.total_ns, more_ns=asked.more_ns)
    if possible:
        said += f" {asked.uneven}" if asked.uneven else ""
        said += (f" Given and not used, since a study is carried on as it was made: "
                 f"{', '.join(asked.unused)}." if asked.unused else "")
    return possible, said


def extend_as_configured(study: str | Path, config: dict[str, Any]) -> dict[str, Any]:
    """Extend ``study`` as a config whose `simulation.resume_from` names it
    asks: one reading for the command line and Python."""
    from fastmdxplora.simulation import resume

    asked = asked_of(study, config)
    if asked.refused is not None:
        return asked.refused
    if asked.total_ns is None and asked.more_ns is None:
        # The rest of its plan, refused as the dry run refuses it: with no
        # frame left in it, it failed once it had run.
        root = Path(study).expanduser().resolve()
        rest = resume.extension_of(root, set_aside=resume._a_segment_never_checkpointed(root))
        short = resume.rest_adds_no_frame(rest) if rest.possible else ""
        if short:
            return {"ok": False, "stage": "planning", "error": short}
    asked.said_in_the_log()
    simulation = _each_system_s(config, "simulation")[0]
    device = simulation.get("device_index")
    return resume.extend_study(
        study, total_ns=asked.total_ns, more_ns=asked.more_ns,
        checkpoint_interval_steps=simulation.get("checkpoint_interval_steps"),
        **({"device_index": device} if device is not None else {}))
