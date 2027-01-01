"""What can be refused about a study before anything is built.

The validator judges each setting against the schema; it does not open a
file or parse a selection. Five things a person writes can be found wrong
without building anything, and were found only when setup or an analysis
reached them, after the time it took to get there: a system setup cannot
read (a structure file that is not there, a name that is neither a file nor
a PDB ID, a sequence this software cannot build), a ligand's file that is
not there, a ligand setup refuses as it starts, an analysis named that the
simulation would leave nothing for, and a selection MDTraj cannot parse.

One check, said the same way by every door a study comes through:
`fastmdx explore` (a dry run and a run alike, before anything is written),
the GUI's Check it and Run as it stands, and the check an AI app or the
Agent makes (`check_study`).
"""

from __future__ import annotations

import contextlib
import functools
import inspect
import json
import logging
import os
import threading
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastmdxplora.config.loader import ConfigError

if TYPE_CHECKING:
    from collections.abc import Iterator

_LOG = logging.getLogger(__name__)

PHASES = ("setup", "simulation", "analysis", "report")
_STRUCTURE_SUFFIXES = {".pdb", ".cif", ".pdbx"}


def _entries(config: dict[str, Any]) -> list[Any]:
    """The systems listed. Anything else is the validator's to refuse."""
    systems = config.get("systems")
    return list(systems) if isinstance(systems, (list, tuple)) else []


def phases_planned(config: dict[str, Any]) -> list[str]:
    """The phases a config runs, as the orchestrator reads its lists: its
    `include_phase` (or `include`), else all but its `exclude_phase` (or
    `exclude`), else all four."""
    from fastmdxplora.config.loader import _split_on_commas

    # A list written as one string, `setup,report`, as the validator takes
    # it: read letter by letter, it named no phase.
    # What cannot be listed (a number) is the validator's to refuse; here it
    # names no phase. A tuple or a set, from Python, is read as a list is.
    include = _split_on_commas(config.get("include_phase") or config.get("include"))
    if include and isinstance(include, Iterable):
        named = {str(p) for p in include}
        return [p for p in PHASES if p in named]
    given = _split_on_commas(config.get("exclude_phase") or config.get("exclude"))
    exclude = {str(p) for p in given} if isinstance(given, Iterable) else set()
    return [p for p in PHASES if p not in exclude]


def _simulation(*holders: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for holder in holders:
        block = holder.get("simulation") if isinstance(holder, dict) else None
        if isinstance(block, dict):
            merged.update(block)
    return merged


def setup_reads_the_system(config: dict[str, Any], entry: dict[str, Any]) -> bool:
    """Whether setup will read this system entry's structure.

    Not where setup is out of the plan, nor where the run simulates a system
    prepared before (`setup_from`, `prepared_from`; the orchestrator then
    prepares nothing) or carries on from one (`resume_from`).
    """
    if "setup" not in phases_planned(config):
        return False
    simulation = _simulation(config, entry)
    return not any(simulation.get(key) for key in
                   ("setup_from", "prepared_from", "resume_from"))


def refuse_a_file_outside(config: dict[str, Any], base: Path | None,
                          may_open: Callable[[str], Any]) -> None:
    """Refuse a study that names a file or folder ``may_open`` answers None
    for: a hosted GUI's run reads only what is in its workspace.

    Read from the values rather than from a list of the settings that take a
    path (analysis options, a PLUMED script, a value a sweep gives), so a
    setting added later is held too. A value is taken for a path where it
    names something there, is absolute, starts from a home folder or climbs
    out with ``..``. ``output`` is held where the folder is made: a study
    carried on names the folder it was begun in. ``decisions`` is what was
    said of the settings, which names your defaults' file, and a title, an
    author or a system's id is words.
    """
    def walk(value: Any, where: str) -> None:
        if isinstance(value, dict):
            for key, one in value.items():
                if key != "id" and (where, key) not in (("report", "title"),
                                                        ("report", "author")):
                    walk(one, f"{where}.{key}" if where else str(key))
            return
        if isinstance(value, (list, tuple)):
            for index, one in enumerate(value):
                walk(one, f"{where}[{index}]")
            return
        if not isinstance(value, str):
            return
        given = value.strip()
        if not given or "\n" in given:
            return  # Text, a script written out among it.
        try:
            path = Path(os.path.expanduser(given))
            there = path if path.is_absolute() or base is None else Path(base) / path
            named = (path.is_absolute() or given.startswith("~") or ".." in path.parts
                     or os.path.lexists(there))
        except (OSError, ValueError):
            return  # No file can have the name.
        if not named or may_open(str(there)) is not None:
            return
        if given.startswith("~"):
            words = (f"A run does not read ~ as your workspace, and {where} names {given}. "
                     "Give the path from your workspace without it, for example "
                     "structures/protein.pdb.")
        else:
            words = (f"A hosted GUI opens only files in your workspace, and {where} names one "
                     f"outside it: {given}. Put the file in your workspace and give its path "
                     "from there, for example structures/protein.pdb.")
        raise ConfigError(words, code="environment.workspace.outside", given=given,
                          option=where)

    walk({key: value for key, value in config.items()
          if key not in ("output", "decisions")}, "")


def _system_refused(system: str, base: Path | None) -> ConfigError | None:
    """Why setup could not read ``system``, or None. A relative structure
    file is read from ``base``, the folder the run starts in; with no base,
    one that is not there is left for setup to say."""
    from fastmdxplora.refusals import CodedError
    from fastmdxplora.setup.pipeline import _classify_input

    path = Path(os.path.expanduser(str(system)))
    if path.suffix.lower() in _STRUCTURE_SUFFIXES:
        if path.is_absolute():
            there = path
        elif base is not None:
            there = Path(base) / path
        else:
            return None
        if there.exists():
            return None
        read_from = (f"read from {base}, the folder the run starts in"
                     if not path.is_absolute() else "an absolute path")
        return ConfigError(
            f"No structure at {system!r} ({read_from}). Give the path from that "
            "folder, or an absolute one, or a 4-character PDB ID.",
            code="environment.path.not_found", given=system)
    try:
        form = _classify_input(system)
    except CodedError as exc:
        return ConfigError(str(exc), code=exc.code or "setup.input.unrecognised",
                           given=system)
    if form == "sequence":
        return ConfigError(
            f"System {system!r} reads as an amino-acid sequence, and a structure "
            "cannot be built from a sequence here: that needs a structure "
            "predictor, which this software does not carry. Predict the "
            "structure first and give its file, or give a 4-character PDB ID "
            "for a deposited structure.",
            code="environment.backend.missing", given=system)
    return None


def refuse_a_ligand_file_not_there(config: dict[str, Any], base: Path | None) -> None:
    """Refuse a study whose setup is given a ligand's file (`setup.ligand`:
    the study's, a system's own, or a value a sweep gives) that is not there.
    Read as setup reads it: a relative one from ``base``, the folder the run
    starts in, and with no base left for setup to say. The check passed it,
    and the run was refused in setup, its folder begun."""
    from fastmdxplora.config.loader import over

    def block(holder: Any) -> dict[str, Any]:
        found = holder.get("setup") if isinstance(holder, dict) else None
        return found if isinstance(found, dict) else {}

    sweep = config.get("sweep")
    swept = sweep.get("setup.ligand") if isinstance(sweep, dict) else None
    for entry in _entries(config):
        holder = entry if isinstance(entry, dict) else {"system": entry}
        if not setup_reads_the_system(config, holder):
            continue
        given = [over("setup", block(config), block(holder)).get("ligand")]
        setting = ("setup.ligand" if not block(holder).get("ligand")
                   else f"systems[{holder.get('id') or holder.get('system')}].setup.ligand")
        if swept is not None:
            given = list(swept) if isinstance(swept, (list, tuple)) else [swept]
            setting = "sweep.setup.ligand"
        for value in given:
            for file in value if isinstance(value, (list, tuple)) else [value]:
                if file:
                    _refuse_a_ligand_not_there(str(file), setting, base)


def _refuse_a_ligand_not_there(file: str, setting: str, base: Path | None) -> None:
    from fastmdxplora.setup.ligand import LigandError, detect_ligand_format

    if file.strip().isalnum() and len(file.strip()) <= 3:
        name = file.strip().upper()
        raise ConfigError(
            f"No ligand file at {file!r} ({setting}): {name!r} looks like a residue's name. "
            "`ligand` takes an SDF or MOL2 file, for chemistry the structure does not carry. "
            "To simulate a component the structure holds, set `heterogens: auto` and leave "
            f"`ligand` out; or fetch https://files.rcsb.org/ligands/download/{name}_ideal.sdf, "
            f"give its path here and `ligand_name: {name}`.",
            code="environment.path.not_found", given=file, option=setting)
    several = " Several files are a list." if "," in file else ""
    try:
        # Its name first: whether a file of another kind is there is not said.
        detect_ligand_format(file)
    except LigandError as exc:
        raise ConfigError(f"{setting}: {exc}{several}", code="setup.ligand.format_unsupported",
                          given=file, option=setting) from exc
    path = Path(file)
    try:
        path = path.expanduser()
    except RuntimeError:  # no such person here (`~someone/a.sdf`)
        there = False
    else:
        if not path.is_absolute() and base is None:
            return
        there = (path if base is None else Path(base) / path).is_file()
    if not there:
        read_from = ("an absolute path" if path.is_absolute()
                     else f"read from {base}, the folder the run starts in")
        raise ConfigError(
            f"No ligand file at {file!r} ({setting}; {read_from}). Give the path of its SDF "
            f"or MOL2 file from that folder, or an absolute one.{several}",
            code="environment.path.not_found", given=file, option=setting)


def _refuse_ligands_setup_refuses(config: dict[str, Any], base: Path | None,
                                  may_open: Callable[[str], Any] | None = None) -> None:
    """Refuse a structure's file whose ligand setup refuses as it starts: one
    with no chemistry given for it, and a supplied one named for no residue
    there; or whose chains hold a residue that the repair refuses (a
    phosphoserine that no setting decides on). New study said "Checks pass" of both, and the run failed within a
    second.

    Asked of setup's own steps, on a copy, so that chains, an assembly or a
    model chosen count as they do there. A structure given by its identifier
    is not fetched for it, nor is a study judged whose sweep varies its setup.
    """
    from fastmdxplora.config.loader import over

    sweep = config.get("sweep")
    if base is None or (isinstance(sweep, dict)
                        and any(str(axis).startswith("setup.") for axis in sweep)):
        return
    for entry in _entries(config):
        holder = entry if isinstance(entry, dict) else {"system": entry}
        system = Path(os.path.expanduser(str(holder.get("system") or "")))
        if (system.suffix.lower() not in _STRUCTURE_SUFFIXES
                or not setup_reads_the_system(config, holder)):
            continue
        settings = over("setup", *(one.get("setup") if isinstance(one.get("setup"), dict) else {}
                                   for one in (config, holder)))
        # One left empty is not stated: its default runs.
        settings = {key: value for key, value in settings.items() if value is not None}
        given = settings.get("ligand")
        files = [str(Path(base) / Path(str(file)).expanduser())
                 for file in (given if isinstance(given, (list, tuple)) else [given]) if file]
        if may_open and any(may_open(file) is None
                            for file in (str(Path(base) / system), *files)):
            continue
        refused = _as_setup_starts(
            str(Path(base) / system), tuple(files), _seen([Path(base) / system, *files]),
            json.dumps({key: settings[key] for key in sorted(_LIGANDS_REST_ON & set(settings))},
                       default=str))
        if refused is not None:
            raise ConfigError(refused[0], code=refused[1], **refused[2])


#: The setup settings that decide whether a structure's ligand is refused.
_LIGANDS_REST_ON = {
    "heterogens", "keep_heterogens", "keep_water", "chains", "model", "fixed_pdb", "ph",
    "ligand_name", "ligand_resname", "ligand_pose",
    # And those that decide whether a residue of its chains is.
    "replace_nonstandard_residues", "mutations"}


def _seen(files: "list[Any]") -> "tuple[Any, ...]":
    """What tells a file from itself changed."""
    found = []
    for file in files:
        try:
            at = Path(file).stat()
            found.append((at.st_mtime_ns, at.st_size))
        except OSError:
            found.append(None)
    return tuple(found)


@functools.lru_cache(maxsize=64)
def _as_setup_starts(system: str, ligands: "tuple[str, ...]", _files: "tuple[Any, ...]",
                     given: str) -> "tuple[str, str, dict[str, Any]] | None":
    """The refusal of setup's first steps over ``system``, as its words, code
    and details; None where they refuse nothing, or cannot be taken here."""
    import tempfile
    from types import SimpleNamespace

    from fastmdxplora.refusals import CodedError
    from fastmdxplora.setup import assembly, heterogens, pipeline  # noqa: F401 - their words
    from fastmdxplora.setup.ligand import expand_ligand_files
    from fastmdxplora.setup.pdbfix import refuse_before_the_repair
    from fastmdxplora.setup.prepare import _resolve_ligand_names

    params = {**pipeline.DEFAULTS, **json.loads(given)}
    params["_replace_nonstandard_stated"] = "replace_nonstandard_residues" in json.loads(given)
    if params.get("ligand_resname") and "ligand_name" not in json.loads(given):
        params["ligand_name"] = params["ligand_resname"]
    policy = ("keep" if params.get("keep_heterogens")
              else str(params.get("heterogens") or "auto").strip().lower())
    if params.get("fixed_pdb") or (policy == "keep" and ligands):
        return None
    study = SimpleNamespace(system=system)
    try:
        with tempfile.TemporaryDirectory(prefix="fastmdx-check-") as folder, _unsaid():
            at = Path(folder)
            structure = pipeline._resolve_input(system, "pdb_file", at)
            pipeline._take_out_opm_markers(structure)
            pipeline._the_model(structure, params, [])
            if not params.get("chains") and _built_large(structure, pipeline._select_chains):
                return None  # Minutes, and setup's to do: no check waits for it.
            structure = pipeline._the_chains_to_simulate(study, structure, "pdb_file", params)
            if not ligands:
                if policy == "auto":
                    pipeline._auto_ligands(params, structure, at, None)
                refuse_before_the_repair(**pipeline._repair_arguments(params, structure))
                return None
            files = list(ligands)
            if len(files) > 1 or expand_ligand_files(files, at / "ligands") is not files:
                return None  # Named by their files or titles: setup's to say.
            pipeline._refuse_a_ligand_with_no_place(
                _resolve_ligand_names(files, params.get("ligand_name")), files, structure,
                params.get("ligand_pose"), shown=Path(system).name)
            params["ligand"] = files
            params["_reinstated_heterogens"] = pipeline._explicit_ligand_resnames(params)
            if policy == "auto":
                pipeline._ions_beside_a_supplied_ligand(params, structure, at)
            refuse_before_the_repair(**pipeline._repair_arguments(params, structure))
    except CodedError as exc:
        code = str(exc.code or "")
        if code.startswith("setup."):
            return str(exc), code, dict(exc.refusal.details)
    except Exception:  # noqa: BLE001 - setup says what is wrong with it
        _LOG.debug("The structure's ligands could not be checked", exc_info=True)
    return None


#: The atoms an assembly may be built to for a check: about a second.
_BUILT_AT_MOST = 10_000


def _built_large(structure: Path, select: Any) -> bool:
    """Whether the assembly setup simulates is made of copies, and of more
    atoms than a check builds: each copy is compared with every one before."""
    from fastmdxplora.setup.assembly import choose_assembly

    choice = choose_assembly(structure, select=select)
    if choice is None or not choice.chosen.generated:
        return False
    atoms = sum(line.startswith(("ATOM", "HETATM"))
                for line in structure.read_text(errors="replace").splitlines())
    return atoms * choice.chosen.copies > _BUILT_AT_MOST


@contextlib.contextmanager
def _unsaid() -> "Iterator[None]":
    """Setup's steps say what they do as they do it: a check does nothing,
    and says none of it. This thread's words alone, as a GUI may prepare a
    study in another."""
    asking = threading.get_ident()

    def others(record: logging.LogRecord) -> bool:
        return record.thread != asking

    said_by = [logging.getLogger(name) for name in list(logging.root.manager.loggerDict)
               if name.startswith(("fastmdx",))]
    for one in said_by:
        one.addFilter(others)
    try:
        yield
    finally:
        for one in said_by:
            one.removeFilter(others)


def _option_default(name: str, key: str) -> Any:
    """The default an analysis gives one of its options, or a marker for
    none (an analysis or an option this version does not know)."""
    try:
        from fastmdxplora.analysis.orchestrator import get_analysis_class

        cls = get_analysis_class(name)
    except Exception:  # noqa: BLE001 - the validator says an unknown name
        return inspect.Parameter.empty
    for klass in cls.__mro__:
        init = klass.__dict__.get("__init__")
        if init is None:
            continue
        param = inspect.signature(init).parameters.get(key)
        if param is not None:
            return param.default
    return inspect.Parameter.empty


def _is_selection_key(key: str) -> bool:
    return key in ("select_atoms", "selection") or key.endswith("_selection") \
        or key.startswith(("selection_", "select_atoms_"))


def selections_in(config: dict[str, Any]) -> list[tuple[str, str]]:
    """Every MDTraj selection a config writes, with the setting it is in:
    the analyses' own, each analysis's selection options in
    `analysis.options`, the atoms the trajectory saves, the atoms each
    restraint holds (`simulation.restrain`, short form or blocks), the same
    in each system entry's blocks, and each value a `sweep` axis gives one
    of these.

    An analysis option is read as a selection by its name (`selection`,
    `..._selection`, `selection_...`), and not where its value is that
    analysis's own default: `water_sites`'s `site_selection: auto` asks the
    analysis to find the sites, and is not a selection.
    """
    found: list[tuple[str, str]] = []

    def blocks(where: str, holder: dict[str, Any]) -> None:
        analysis = holder.get("analysis")
        if isinstance(analysis, dict):
            given = {key: analysis[key] for key in ("select_atoms", "selection")
                     if isinstance(analysis.get(key), str)}
            if len(given) == 2 and len(set(given.values())) == 1:
                # One setting with two names, and reading the config writes
                # it under both (`loader._mirror`): judged once, by the name
                # the schema and the form have.
                del given["selection"]
            for key, value in given.items():
                found.append((f"{where}analysis.{key}", value))
            options = analysis.get("options")
            if isinstance(options, dict):
                for name, given in options.items():
                    if not isinstance(given, dict):
                        continue
                    for key, value in given.items():
                        if not (isinstance(value, str) and _is_selection_key(str(key))):
                            continue
                        if value == _option_default(str(name), str(key)):
                            continue
                        found.append((f"{where}analysis.options.{name}.{key}", value))
        simulation = holder.get("simulation")
        if (isinstance(simulation, dict) and isinstance(simulation.get("save_selection"), str)
                # Every atom, as the runner reads it: MDTraj has no `ALL` nor `*`.
                and simulation["save_selection"].strip().lower() not in ("all", "*")):
            found.append((f"{where}simulation.save_selection", simulation["save_selection"]))
        if isinstance(simulation, dict) and simulation.get("restrain") not in (None, ""):
            from fastmdxplora.simulation.restraints import restraint_selections

            for within, selection in restraint_selections(simulation["restrain"]):
                found.append((f"{where}simulation.restrain{within}", selection))

    blocks("", config)
    for entry in _entries(config):
        if isinstance(entry, dict):
            blocks(f"systems[{entry.get('id') or entry.get('system')}].", entry)
    sweep = config.get("sweep")
    if isinstance(sweep, dict):
        # Each value an axis takes, read as the block it sets in a run, and
        # named by the axis and its place there: `sweep.simulation.restrain[2]`.
        for axis, values in sweep.items():
            phase, _, option = str(axis).partition(".")
            if not option:
                continue
            for number, value in enumerate(
                    values if isinstance(values, (list, tuple)) else [values], start=1):
                holder: dict[str, Any] = {}
                inner = holder.setdefault(phase, {})
                *outer, last = option.split(".")
                for key in outer:
                    inner = inner.setdefault(key, {})
                inner[last] = value
                start = len(found)
                blocks("", holder)
                found[start:] = [(f"sweep.{axis}[{number}]{setting[len(str(axis)):]}", given)
                                 for setting, given in found[start:]]
    return found


def _refuse_analyses_with_nothing_to_read(config: dict[str, Any]) -> None:
    """Refuse an analysis named (`analysis.include`) that the study's own
    simulation would leave nothing for: any of them after a production of 0,
    which ran and ended well with none of them done; and `water_sites` where
    the frames are saved without water, the default, which failed once the
    whole simulation had run.

    Judged only where the run itself writes the trajectory it analyses, and
    not where a sweep varies what decides it. Of other water analyses nothing is said:
    whether an `rdf` reads water is in its selections."""
    from fastmdxplora.config.loader import _split_on_commas, over
    from fastmdxplora.simulation.lengths import DEFAULT_TIMESTEP_FS
    from fastmdxplora.simulation.runner import plan_stages

    if not {"simulation", "analysis"} <= set(phases_planned(config)):
        return
    sweep = config.get("sweep")
    swept = {str(axis) for axis in sweep} if isinstance(sweep, dict) else set()
    if swept & {"analysis.include", "analysis.trajectory", "simulation.resume_from"}:
        return

    def block(holder: Any, phase: str) -> dict[str, Any]:
        found = holder.get(phase) if isinstance(holder, dict) else None
        return found if isinstance(found, dict) else {}

    for entry in _entries(config):
        analysis = over("analysis", block(config, "analysis"), block(entry, "analysis"))
        simulation = over("simulation", block(config, "simulation"), block(entry, "simulation"))
        named = _split_on_commas(analysis.get("include")) or []
        if not isinstance(named, (list, tuple, set)) or not named or analysis.get("trajectory") or simulation.get("resume_from"):
            continue
        try:
            steps = plan_stages(
                duration_ns=simulation.get("duration_ns"),
                timestep_fs=float(simulation.get("timestep_fs") or DEFAULT_TIMESTEP_FS),
                nvt_steps=None, npt_steps=None,
                production_steps=simulation.get("production_steps"))["production_steps"]
        except (TypeError, ValueError, ZeroDivisionError):
            continue  # A length that is no number: the validator names it.
        except OverflowError:
            given = "production_steps" if simulation.get("production_steps") else "duration_ns"
            raise ConfigError(
                f"simulation option '{given}' is too large to count in steps "
                f"({simulation.get(given)!r}).",
                code="config.option.not_permitted", option=given,
                context="simulation") from None
        if steps == 0 and not swept & {"simulation.production_steps",
                                       "simulation.duration_ns"}:
            raise ConfigError(
                f"This study names analyses ({', '.join(map(str, named))}) and runs no "
                "production, so there would be no frame to analyse. Give it a "
                "production length, or leave `analysis.include` out to equilibrate only.",
                code="config.option.conflicting",
                options=["analysis.include", "simulation.production_steps"])
        # Given as null, every atom is saved.
        if ("water_sites" in named and "simulation.save_selection" not in swept
                and simulation.get("save_selection", "not water") == "not water"):
            raise ConfigError(
                "`water_sites` reads the water in the frames, and the frames are saved "
                "without it (`simulation.save_selection: not water`, the default), so it "
                "would fail once the simulation had run. Set `simulation.save_selection: "
                "all`, or leave `water_sites` out.",
                code="config.option.conflicting",
                options=["analysis.include", "simulation.save_selection"])


def refuse_another_s_trajectory(config: dict[str, Any], *,
                                phases: list[str] | None = None) -> None:
    """Refuse a study that simulates and names another trajectory to analyse.

    It simulated, then said of its own run what it had measured in the
    other's frames. Not judged where a sweep varies the trajectory, nor of a
    study that only equilibrates, which has no frames of its own."""
    from fastmdxplora.config.loader import over
    from fastmdxplora.config.recorded import _is_now, the_study_that_ran

    planned = phases_planned(config) if phases is None else phases
    if not {"simulation", "analysis"} <= set(planned):
        return
    sweep = config.get("sweep")
    if isinstance(sweep, dict) and "analysis.trajectory" in sweep:
        return

    def settings(entry: Any, phase: str) -> dict[str, Any]:
        found = [holder.get(phase) if isinstance(holder, dict) else None
                 for holder in (config, entry)]
        return over(phase, *(one if isinstance(one, dict) else {} for one in found))

    entries = config.get("systems")
    for entry in entries if isinstance(entries, list) and entries else [{}]:
        analysis = settings(entry, "analysis")
        named = analysis.get("trajectory")
        simulation = settings(entry, "simulation")
        lengths = [simulation.get(key) for key in ("production_steps", "duration_ns")]
        if 0 in lengths and not any(lengths):
            continue
        if analysis.get("saving_interval_ps") is not None and not named:
            raise ConfigError(
                "`analysis.saving_interval_ps` is the time between the frames of a "
                "trajectory of your own, given with `analysis.trajectory`, and this study "
                "analyses what it simulates. How often it saves a frame is "
                "`simulation.trajectory_interval_steps`, in steps.",
                code="config.option.conflicting",
                options=["analysis.saving_interval_ps", "simulation.trajectory_interval_steps"])
        home = the_study_that_ran(named)
        if home is not None and _is_now(home, config.get("output")):
            continue  # What it will simulate, by its name.
        if named:
            raise ConfigError(
                f"This study simulates, and `analysis.trajectory` names another trajectory "
                f"to analyse, {named}. Take `analysis.trajectory` and `analysis.topology` "
                "out to analyse what the study simulates, or leave the simulation out "
                "(`include_phase: [analysis, report]`) to analyse that file.",
                code="config.option.conflicting",
                options=["analysis.trajectory", "include_phase"])


def refuse_a_pull_for_nothing(config: dict[str, Any], *, output: Any = None,
                              phases: list[str] | None = None,
                              again: bool = False,
                              may_open: Callable[[str], Any] | None = None) -> None:
    """Refuse an umbrella whose pull could not give its windows their starts,
    where it would be pulled: not of a study that simulates nothing now, nor
    of one whose windows have their starts (in ``output``, else the folder
    the Config names), unless they are all made ``again``. ``may_open``: as
    :func:`refuse_what_can_be_seen` has it."""
    from fastmdxplora.config.loader import _rewrapped
    from fastmdxplora.simulation.umbrella import refuse_a_pull_that_cannot_seed

    if "simulation" not in (phases_planned(config) if phases is None else phases):
        return
    where = output or config.get("output")
    try:
        if where and not again and (may_open is None or may_open(str(where)) is not None) and (
                Path(str(where)).expanduser() / "seeds" / "seeds.json").is_file():
            return
    except (OSError, ValueError, RuntimeError):
        pass  # A folder that cannot be is refused as the study's folder is.
    try:
        refuse_a_pull_that_cannot_seed(config)
    except ConfigError:
        raise
    except ValueError as exc:
        raise ConfigError(str(exc), **_rewrapped(exc)) from exc


def _structure_beside_its_record(source: Path | None, entry: dict[str, Any],
                                 position: int = 1) -> str:
    """Where the Config is a study's own record (``source``) and its study
    holds the structure ``entry``, its ``position``th system, names, a
    sentence that says where: a record
    names it as it was typed, from a folder that did not come along with a
    study moved or shared."""
    from fastmdxplora.batch.sweep import _slug
    from fastmdxplora.config.recorded import _is_a_record

    if source is None or not _is_a_record(source):
        return ""
    study = source.resolve().parent
    # As its runs are named (`batch.sweep`).
    named = _slug(entry.get("id") or f"s{position}")
    runs = study / "runs"
    of_it = [run for run in sorted(runs.iterdir()) if (
        run.name == named or run.name.startswith(f"{named}__"))] if runs.is_dir() else []
    for folder in (study, study / "shared_setup", *of_it):
        held = folder / "setup" / "input.pdb"
        if held.is_file():
            return (f" This Config is the record of the study in {study}, which holds the "
                    f"structure it ran: write `system: {held}` in a copy of it, and an `output:` of "
                    "its own.")
    return ""


def refuse_what_can_be_seen(config: dict[str, Any], *, base: Path | None = None,
                            source: Path | None = None,
                            may_open: Callable[[str], Any] | None = None) -> None:
    """Raise, as a Config error, what can be found wrong before anything is
    built: a system setup will read and cannot, a ligand's file that is not
    there, a ligand setup would refuse as it starts, a pull that could not
    start an umbrella's windows, an analysis named that would have nothing to
    read, and a selection MDTraj cannot parse.

    ``base`` is the folder a run starts in, which a relative structure path
    is read from; with none, only what needs no folder is checked. ``source``
    is the file the Config was read from. ``may_open``, where given, says of
    a file whether it may be opened, None for no: a hosted GUI opens nothing
    outside its workspace, and a study that names such a file is refused
    (:func:`refuse_a_file_outside`).
    """
    if may_open is not None:
        refuse_a_file_outside(config, base, may_open)
        output = config.get("output")
        if isinstance(output, str) and output.strip() and may_open(output.strip()) is None:
            raise ConfigError(
                f"The output folder must be inside your workspace, and output names {output}. Give "
                "a name, for a folder there, for example my-study.",
                code="environment.workspace.outside", given=output, option="output")

    for position, entry in enumerate(_entries(config), 1):
        holder = entry if isinstance(entry, dict) else {"system": entry}
        system = holder.get("system")
        if system is None or not setup_reads_the_system(config, holder):
            continue
        refusal = _system_refused(str(system), base)
        if refusal is not None:
            beside = (_structure_beside_its_record(source, holder, position)
                      if refusal.code == "environment.path.not_found" else "")
            if beside:
                raise ConfigError(f"{refusal}{beside}", code=refusal.code,
                                  **refusal.refusal.details)
            raise refusal

    refuse_a_ligand_file_not_there(config, base)
    _refuse_ligands_setup_refuses(config, base, may_open)
    refuse_another_s_trajectory(config)
    refuse_a_pull_for_nothing(config, may_open=may_open)
    _refuse_analyses_with_nothing_to_read(config)
    _refuse_names_read_as_numbers(config)

    found = selections_in(config)
    if not found:
        return
    import mdtraj as md

    empty = md.Topology()
    for setting, selection in found:
        try:
            empty.select(selection)
        except Exception as exc:  # noqa: BLE001 - MDTraj's parser says why
            # The file may have it under its other name.
            other = (" (`selection` is the same setting)"
                     if setting.endswith("analysis.select_atoms") else "")
            raise ConfigError(
                f"{setting}{other}: {selection!r} is not an MDTraj selection ({exc}). "
                "Write it in MDTraj's selection language, for example "
                "'protein and name CA'; `fastmdx select` shows what one matches.",
                code="config.option.not_permitted", option=setting,
                given=selection) from exc


def _refuse_names_read_as_numbers(config: dict[str, Any]) -> None:
    """Refuse `resname 1N1` in any selection of the study, those that say what
    is biased among them: with another selection beside it (`name CA or
    resname 1N1`) the run biased, held or analysed that one alone. Nothing is
    said of a study whose report alone is written: it selects nothing."""
    from fastmdxplora.ligand_detection import misread_said

    if phases_planned(config) == ["report"]:
        return

    def walk(value: Any, where: str, selection: bool) -> None:
        if isinstance(value, dict):
            for key, one in value.items():
                if str(key).rpartition(".")[2] == "restrain":
                    continue  # Below, each by the name the check has for it.
                walk(one, f"{where}.{key}" if where else str(key),
                     _is_selection_key(str(key).rpartition(".")[2]))
        elif isinstance(value, (list, tuple)):
            for index, one in enumerate(value):
                walk(one, f"{where}[{index}]", selection)
        elif isinstance(value, str) and selection:
            misread = misread_said(value)
            if misread:
                raise ConfigError(f"{where}: in {value!r}, {misread}",
                                  code="config.option.not_permitted", option=where,
                                  given=value)

    walk({key: value for key, value in config.items() if key != "decisions"}, "", False)
    # A restraint's too: its short form is a selection under no such name.
    for setting, given in selections_in(config):
        walk(given, setting, True)


def refused_before_a_run(config: dict[str, Any], filled: dict[str, Any], defaults: Any,
                         *, base: Path | None = None,
                         may_open: Callable[[str], Any] | None = None) -> ConfigError | None:
    """What :func:`refuse_what_can_be_seen` refuses in ``filled``, the
    study with your defaults (``defaults``) filled in, naming the file where
    the study as written (``config``) is not refused: a selection your file
    gives was said as the Config's own, which the person could not find."""
    try:
        refuse_what_can_be_seen(filled, base=base, may_open=may_open)
    except ConfigError as exc:
        if defaults is None or getattr(defaults, "path", None) is None:
            return exc
        try:
            refuse_what_can_be_seen(config, base=base, may_open=may_open)
        except ConfigError as own:
            return own
        from fastmdxplora.config.defaults_file import DEFAULTS_FILE

        return ConfigError(
            f"With your defaults ({defaults.path}) filled in, the study is refused: "
            f"{exc} Set that setting in the study's config, or change {DEFAULTS_FILE}.",
            code=exc.code, **exc.refusal.details)
    return None
