"""Simulation pipeline: minimize, equilibrate, run production MD.

This module's public surface is :func:`run`, called by the FastMDXplora
orchestrator. Starting in v0.2.0 it performs real MD via OpenMM:

  1. Locate ``system.xml``, ``state.xml``, ``topology.pdb`` produced by
     the setup phase. (If they're missing, skip with a clear note.)
  2. Delegate to :func:`fastmdxplora.simulation.runner.run_simulation`
     for the actual minimize → NVT → NPT → production stages.
  3. Write ``simulation_parameters.json`` recording the full execution
     plan and what was produced.

Defaults
--------
Stage step counts and timestep follow standard
``build_auto_config`` so users moving between the two tools see the same
behavior:

  - Minimize: until convergence (10 kJ/mol/nm tolerance)
  - NVT: 500 ps (250,000 steps at 2 fs)
  - NPT: 1 ns (500,000 steps at 2 fs)
  - Production: 2 ns (1,000,000 steps at 2 fs)
  - Timestep: 2 fs; Temperature: 300 K; HBonds constraints (set in setup)

Pass ``duration_ns=`` to set the production length (standard MD
convention — "I ran a 10 ns simulation" means 10 ns of production).
Equilibration is independent: it uses fixed standard defaults
(500 ps NVT + 1 ns NPT) regardless of production length, because
reaching a stable ensemble takes the same simulated time whether the
production is 10 ns or 1000 ns. Each is a time, and the steps follow from
the timestep (``simulation/lengths.py``).

To customize equilibration, pass ``nvt_duration_ns=`` /
``npt_duration_ns=`` (or the lower-level ``nvt_steps=`` /
``npt_steps=`` for exact control).

Graceful degradation
--------------------
When OpenMM isn't installed (the ``[setup]`` extras), or when the setup
phase didn't produce a ``system.xml`` (it was scaffolded only), the
simulation phase writes a manifest noting what was missing and returns
cleanly without raising. This keeps the project-level pipeline runnable
end-to-end for users who only want analysis or report.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastmdxplora import record_access as _records
from fastmdxplora.dependencies import (
    MissingBackendError, dependency_error_message, missing_dependencies)
from fastmdxplora.config.schema import SIMULATION
from fastmdxplora.utils.logging import get_logger
from fastmdxplora.refusals import MissingResultError

if TYPE_CHECKING:
    from fastmdxplora.orchestrator import FastMDXplora

logger = get_logger("simulation")


# Default parameters — see runner.py for the precise step counts.
#: What each option starts as, read from the schema that declares it.
#: This was a second copy of those values, and the two drifted: the pH
#: default was 7.4 in the schema and 7.0 here. There is one declaration
#: now, and a phase reads it rather than restating it.
DEFAULTS: dict[str, Any] = SIMULATION.defaults()

def _resolve_params(options: dict[str, Any]) -> dict[str, Any]:
    """What the run will use: the declared defaults, then what was asked for.

    There was a `gentle` preset here that dropped the temperature to 100 K
    along with shortening the run. That is not a smoke test, it is different
    physics -- water is ice at 100 K, and a run that survives there says
    nothing about whether the system is stable at 300 K, which is the question
    a smoke test is asked. Shortening a run at the conditions it will actually
    use is both simpler and more informative, and is what the documentation
    teaches.
    """
    return {**DEFAULTS, **options}


def _setup_outputs_present(setup_dir: Path) -> tuple[Path | None, Path | None, Path | None]:
    """Return paths to setup outputs that exist on disk, else (None, ...)."""
    system_xml = setup_dir / "system.xml"
    state_xml = setup_dir / "state.xml"
    topology = setup_dir / "topology.pdb"
    if not (system_xml.exists() and state_xml.exists() and topology.exists()):
        return None, None, None
    return system_xml, state_xml, topology


def _may_look(path: Path) -> bool:
    """Whether ``path`` may be looked at here: always, except during a read
    held to a study (`record_access.confined_records`, the GUI's study
    pages), and then only in the folder it is held to.

    A run's records name other places: where its system was prepared, the
    study a segment continues, where a fetched study was sent from. A held
    read does not look there, rather than naming each as a record it
    refused. A record of the study itself that is linked out of it is still
    looked at, and refused and named when it is read.
    """
    import os

    place = Path(os.path.abspath(path))
    return any(_records.can_read(folder) for folder in (place, *place.parents))


def _refused(path: Path) -> bool:
    """Whether a held read refuses ``path``, a record that is there in the
    folder the read is held to (`_may_look`): a link out of it, or to a
    file of it that is not one of its results. Such a record was not read,
    which is not the same as not there, so a reader that falls back where
    a record is missing must not fall back for this one. The refusal is
    named with the read's others. Never, outside a held read.

    Each step to the record is only asked whether it is there, without
    following a link.
    """
    import os

    place = Path(os.path.abspath(path))
    if _records.can_read(place) or not _may_look(place):
        return False
    ancestors = [folder for folder in (*reversed(place.parents), place)]
    first = next(index for index, folder in enumerate(ancestors)
                 if _records.can_read(folder))
    for step in ancestors[first + 1:]:
        try:
            if os.path.islink(step):
                break
            os.lstat(step)
        except OSError:
            return False
    try:
        # Named as the read's other refusals are (`record_access.stat`).
        _records.stat(place)
    except OSError:
        pass
    return True


def _refuse(*paths: Path) -> None:
    """Raise `OutsideWorkspace` for the first of ``paths`` a held read
    refuses (`_refused`); nothing for a record read, or not there."""
    from fastmdxplora.refusals import OutsideWorkspace

    for path in paths:
        if _refused(path):
            refusal = OutsideWorkspace(
                f"{Path(path).name} was not read: it leads out of the study, or to a "
                "file of it that is not one of its results.")
            # Which record, for a page to name it.
            refusal.filename = str(path)
            raise refusal


def _a_prepared_system_sits_in(directory: Path) -> bool:
    """Whether this directory holds a system a run could start from.

    All three files or none: a directory with two of them is a setup that
    did not finish, and starting from it fails later and less clearly than
    saying so here.
    """
    return _may_look(directory) and all(
        _records.is_file(directory / name)
        for name in ("system.xml", "state.xml", "topology.pdb"))


#: The places a study keeps a prepared system, in the order they are tried.
#: A single run keeps it in `setup/`; a set of umbrella windows keeps one in
#: `shared_setup/setup/` for all of them.
PREPARED_SYSTEM_LAYOUTS = ("", "shared_setup/setup", "setup")


def where_a_prepared_system_sits(named: Path) -> Path:
    """The real directory behind a study a user named.

    A study is what a person has and remembers: `runs/reference`. Where the
    prepared system sits inside it is this package's own layout, and it is
    not one thing. Requiring the exact interior path meant knowing which
    shape the earlier study had, and the error for getting it wrong told
    the user to go and look. Looking is something this can do.

    Public, and shared, because it was not. The seeder resolved
    `prepared_from` by taking it literally, so a study that named
    `runs/c1-benzamidine-pmf` -- which the simulation phase reads correctly
    -- reached the seeder as a directory with no `system.xml` in it. Two
    readers of one path, which is the same defect as two readers of one
    spelling: whoever writes the second reader has to know the first one
    exists.

    Returns what was named when nothing is found, so the error names the
    path the user wrote rather than one of the places it was looked for.
    """
    for suffix in PREPARED_SYSTEM_LAYOUTS:
        candidate = named / suffix if suffix else named
        if _a_prepared_system_sits_in(candidate):
            return candidate
    return named


def _write_steered_work(output_dir: Path, params: dict, presenter: Any) -> str | None:
    """Summarise the work done by a pull, beside the run.

    Umbrella sampling goes from a config block to a curve or a refusal, and
    metadynamics to a surface or a refusal. A steered run ended with PLUMED's
    COLVAR on disk and nothing reading it -- and the work is the one number
    this method produces, the number its own documentation says is reported
    "so the claim can be judged". Left in a column of a PLUMED file, it is
    not reported; it is available.

    The work is not a free energy and this says so, because the distinction
    is the whole point: a fast pull does work against the solvent and the
    strain of the molecule as well as against the interactions of interest,
    and none of that dissipated work cancels. The rate is recorded beside the
    number so the two can be read together.
    """
    import json

    import numpy as np

    colvar = output_dir / "COLVAR"
    if not colvar.is_file():
        logger.info(
            "No work recorded for the pull: PLUMED wrote no COLVAR in %s. "
            "The pull may have been configured without a PRINT line.",
            output_dir)
        return None

    try:
        columns = np.loadtxt(colvar, comments="#")
    except (OSError, ValueError) as exc:
        logger.info("No work recorded for the pull: %s could not be read (%s).",
                    colvar.name, exc)
        return None
    # A pull short enough to write one row gives a 1-D array, which is a short
    # pull rather than an absent one.
    columns = np.atleast_2d(columns)
    if columns.shape[1] < 3 or not len(columns):
        logger.info(
            "No work recorded for the pull: %s holds %d column(s), and the "
            "work is the third. PLUMED was asked to print %s.",
            colvar.name, columns.shape[1] if columns.ndim == 2 else 0,
            "cv,pull.work,pull.bias")
        return None

    # PRINT ARG=cv,pull.work,pull.bias, so time, cv, work, bias.
    coordinate = columns[:, 1]
    work = columns[:, 2]

    spec = params.get("steered") or {}
    timestep_fs = float(params.get("timestep_fs") or 2.0)
    rate = None
    try:
        from fastmdxplora.simulation.steered import plan_steered

        topology = output_dir / "topology.pdb"
        if topology.is_file():
            import mdtraj as md

            plan = plan_steered(dict(spec), md.load(str(topology)).topology)
            rate = plan.rate_per_ns(timestep_fs)
    except Exception:  # noqa: BLE001 - the rate is a courtesy, not the result
        rate = None

    record = {
        "work_kjmol": float(work[-1]),
        "work_is_not_a_free_energy": (
            "The work done by a pull depends on how fast the anchor moves. A "
            "fast pull does work against the solvent and against the strain "
            "of the molecule as well as against the interactions being "
            "probed, and that dissipated work does not cancel -- so a "
            "single pull overestimates a barrier. Jarzynski's equality "
            "recovers a free energy from many pulls, and its average is "
            "dominated by rare low-work trajectories, so it needs many more "
            "than feels reasonable. One pull gives a pathway."
        ),
        "pull_rate_per_ns": rate,
        "from": float(coordinate[0]),
        "to": float(coordinate[-1]),
        "requested_to": spec.get("to"),
        "samples": int(len(work)),
        "trajectory": {
            "coordinate": [float(x) for x in coordinate],
            "work_kjmol": [float(x) for x in work],
        },
    }
    written = output_dir / "steered_work.json"
    written.write_text(json.dumps(record, indent=2), encoding="utf-8")

    if presenter:
        rate_text = (f" at {rate:.3g} per ns" if rate else "")
        presenter.step(
            f"Pulled to {coordinate[-1]:.3g}{rate_text}: "
            f"{float(work[-1]):.1f} kJ/mol of work, which is a pathway rather "
            "than a free energy"
        )
    return "steered_work.json"


def _write_metadynamics_surface(
    output_dir: Path, presenter: Any, temperature_K: float = 300.0
) -> str | None:
    """Build the free energy surface beside the run, or record why not.

    Either way a file is written. A refusal that leaves no trace is a run that
    looks as though the question was never asked, and the evidence behind it
    is what lets a borderline run be judged rather than only rejected.
    """
    import json

    from fastmdxplora.simulation.metad_surface import surface_record

    record = surface_record(output_dir, temperature_K=temperature_K)
    if record is None:
        return None
    written = output_dir / "metadynamics_surface.json"
    written.write_text(json.dumps(record, indent=2), encoding="utf-8")

    if presenter:
        if record["refused"]:
            # Whole, not clipped at 160 characters. This is the one message
            # whose only job is to explain why there is no surface, and the
            # cut fell mid-sentence -- "...rather than having flattened it --
            # the surface" -- losing the clause that says the output is still
            # a usable snapshot of the filling. A refusal that runs long is
            # a refusal with something to say.
            presenter.step("No free energy surface: "
                           + record["refused"].split(":", 1)[-1].strip())
        else:
            barrier = record["evidence"]["barrier_kjmol"]
            presenter.step(
                f"Free energy surface: barrier {barrier:.1f} kJ/mol",
                explain="metadynamics")
    return "metadynamics_surface.json"


def _where_the_system_was_prepared(
    orchestrator: "FastMDXplora", prepared_from: Any
) -> tuple[Path, bool]:
    """The directory to read the prepared system from, and whether it was named.

    Ordinarily a run prepares its own system into ``setup/`` beside its
    results. ``prepared_from`` points somewhere else instead: a run that
    already prepared this molecule, so a set of runs can share one prepared
    system rather than each solvating separately.

    Sharing matters beyond the minutes saved. Setup places hydrogens and
    ions at random, so preparing the same molecule n times without a
    `setup.random_seed` gives n systems with different atom counts. Where the
    runs are one measurement -- umbrella windows recombined into a single
    free energy -- that difference is noise in the result rather than physics.
    """
    if not prepared_from:
        return orchestrator.output_dir / "setup", False

    named = _as_named(prepared_from)
    sits = where_a_prepared_system_sits(named)
    if not _a_prepared_system_sits_in(sits):
        # A study made with `setup_from` prepared nothing: the system it
        # simulated is the one it was made from. Every replica that shares
        # its water is one, and none could be extended or resumed.
        sits = the_system_a_study_simulated(named) or sits
    return sits, True


def the_system_a_study_simulated(study: str | Path) -> Path | None:
    """The prepared system a study simulated, found where it is now. None
    where it is not there.

    The one its run recorded by content. A run killed before that record is
    known by its config, written as it started: what its `setup_from` names,
    looked for where its manifest says, then from the study outwards, then
    from here; with none named, its own ``setup/``. Its checkpoint says which
    system it was by content; one from before it did cannot, so two different
    systems found under the one name are refused rather than chosen between.
    """
    study = Path(study)
    reference = _prepared_system_recorded(study)
    if reference is not None:
        return _the_system_recorded(study, reference)
    names = _setup_from_recorded(study)
    if names:
        taken = _setup_taken_from(study)
        # The manifest is the last finished run's: of use only where it is of
        # what the config, written as this run began, names.
        places = [taken] if taken is not None and any(
            _named_so(taken, name) for name in names) else []
        for name in names:
            places += _places_named(study, name)
    else:
        places = [study / "setup"]
    wanted = _system_in_the_checkpoint(study)
    if wanted is not None:
        # The study's own too, whatever stands where the run names it: the
        # checkpoint says which it was.
        places += [place for name in names for place in _moved_with_its_study(study, name)]
    return _the_one_system(study, places, wanted, list(dict.fromkeys(names)) or ["setup"])


def the_system_named_from(study: str | Path, name: Any) -> Path | None:
    """The prepared system a study's config names, looked for as
    :func:`the_system_a_study_simulated` looks: for a run that never began."""
    study = Path(study)
    # A run of the same study that finished recorded it by content.
    runs = sorted((study / "runs").iterdir()) if (study / "runs").is_dir() else []
    recorded = {reference["system_xml_sha256"] for run in runs
                if (reference := _prepared_system_recorded(run)) is not None
                and reference.get("given") == str(name)}
    # One stopped before that is known by its checkpoint.
    recorded |= {digest for run in runs if str(name) in _setup_from_recorded(run)
                 and (digest := _system_in_the_checkpoint(run)) is not None}
    return _the_one_system(study, _places_named(study, name),
                           recorded.pop() if len(recorded) == 1 else None, [str(name)])


def _named_so(place: Path, name: Any) -> bool:
    """Whether a prepared system's place is one `setup_from: name` could
    mean: the folder itself or a study holding it."""
    tail = tuple(part for part in Path(str(name)).expanduser().parts if part not in (".", ".."))
    return bool(tail) and any(folder.parts[-len(tail):] == tail
                              for folder in (place, *list(place.parents)[:2]))


def _places_named(study: Path, name: Any) -> list[Path]:
    given = Path(str(name)).expanduser()
    places = ([given] if given.is_absolute() else
              [base / given for base in (study, *study.resolve().parents, Path.cwd())])
    found = _within_its_study(study, name)
    if found is not None:
        # One the study cannot be shown to be that of is looked at beside the
        # one named: two different systems are refused, not chosen between.
        return [found[0], *places] if found[1] else [*places, found[0]]
    if any(place.exists() for place in places):
        return places
    return places + _moved_with_its_study(study, name)


#: In a run's ``simulation/``: the folder the run was in as it began to
#: simulate from a prepared system it was given, the name that system was given
#: by, and its ``system.xml``'s SHA-256. No report writes it again, as one does
#: the run's ``resolved_config.yml``.
BEGUN_IN = "begun_in.json"


def _say_where_the_run_was_begun(simulation_dir: Path, run: Path, name: Any,
                                 setup: Path) -> None:
    """Written as a run given a prepared system begins to simulate."""
    try:
        simulation_dir.mkdir(parents=True, exist_ok=True)
        (simulation_dir / BEGUN_IN).write_text(json.dumps(
            {"run": str(Path(run).absolute()), "setup_from": str(name),
             "system_digest": system_digest(setup)}) + "\n", encoding="utf-8")
    except OSError as exc:  # a record, never a reason to stop a run
        logger.warning("Could not record where the run was begun: %s", exc)


def _begun_record(run: Path) -> dict[str, Any]:
    try:
        record = json.loads(_records.read_text(
            run / "simulation" / BEGUN_IN, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def _output_recorded(folder: Path) -> str | None:
    import yaml

    try:
        said = yaml.safe_load(_records.read_text(
            folder / "resolved_config.yml", encoding="utf-8"))["output"]
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        return None
    return str(said) if said else None


def _spellings_of(path: Any) -> list[Path]:
    """A path as written, and with its links followed. A relative one is left
    as it is: where this process runs says nothing about what it meant."""
    import os

    plain = os.path.normpath(os.path.expanduser(str(path)))
    if not os.path.isabs(plain):
        return [Path(plain)]
    return [Path(plain), Path(os.path.realpath(plain))]


def _same_folder(one: Any, other: Any) -> bool:
    """Whether two recorded paths name one folder: a relative one is the end
    of the other."""
    for a in _spellings_of(one):
        for b in _spellings_of(other):
            if a.is_absolute() == b.is_absolute():
                if a == b:
                    return True
                continue
            short, long = (b, a) if a.is_absolute() else (a, b)
            if short.parts and long.parts[-len(short.parts):] == short.parts:
                return True
    return False


def say_where_the_study_was_begun(study: Path, *, anew: bool) -> None:
    """``STUDY/begun_in.json``, written before a study of several writes its
    config: where it was begun, which a moved study's config stops saying as
    it is written again. ``anew`` where every run is to be simulated, so the
    record of what was in the folder before goes; otherwise written once, from
    what an older study's config still says."""
    record = Path(study) / BEGUN_IN
    if record.exists() and not anew:
        return
    try:
        Path(study).mkdir(parents=True, exist_ok=True)
        began = None if anew else _output_recorded(Path(study))
        record.write_text(json.dumps(
            {"run": began or str(Path(study).absolute())}) + "\n", encoding="utf-8")
    except OSError as exc:  # a record, never a reason to stop a study
        logger.warning("Could not record where the study was begun: %s", exc)


def _where_the_study_was_begun(study: Path) -> str | None:
    try:
        said = json.loads(_records.read_text(study / BEGUN_IN, encoding="utf-8"))["run"]
    except (OSError, ValueError, KeyError, TypeError):
        return _output_recorded(study)
    return str(said)


def _a_run_of_several(folder: Path) -> bool:
    """A study itself may be saved in a folder called ``runs``."""
    return folder.parent.name == "runs" and not (folder / "runs").is_dir()


def _within_its_study(run: Path, name: Any) -> tuple[Path, bool] | None:
    """Where the study holding ``run`` (or ``run`` itself, a study) has the
    shared system or window's seed that ``name`` was: ``name`` lies in the
    folder the study or the run was begun in. With it, whether it is in this
    study's, as the study's own record says; a run's folder moved into another
    study names one that is not. None for any other name."""
    run = run.resolve()
    of_several = _a_run_of_several(run)
    study = run.parent.parent if of_several else run
    began = _begun_record(run).get("run") or _output_recorded(run)
    folder = None
    if began is not None:
        folder = Path(began).parent.parent if of_several else Path(began)
    # The root of a study of several too: a report of a moved study writes
    # its `output:` as the folder is now.
    recorded = (_where_the_study_was_begun(study)
                if of_several or (study / "runs").is_dir() else folder)
    parts = _spellings_of(name)[0].parts
    at = next((i for i in range(len(parts) - 1, -1, -1)
               if parts[i] in ("shared_setup", "seeds")), None)
    if at is None:
        named_folder, within = str(name), Path("shared_setup")  # the study itself
    else:
        named_folder, within = str(Path(*parts[:at])), Path(*parts[at:])
    ours = recorded is not None and _same_folder(named_folder, recorded)
    if not ours and not (folder is not None and _same_folder(named_folder, folder)):
        return None
    own = study / within
    if not _a_prepared_system_sits_in(where_a_prepared_system_sits(own)):
        return None
    return own, ours


def _the_study_s_own(run: Path, name: Any) -> Path | None:
    """The study's own system that ``name`` was, where the study is the one
    the run was begun in. It goes before whatever stands at the path: a study
    moved and another made under its old name left there a system these runs
    never simulated."""
    found = _within_its_study(run, name)
    return found[0] if found is not None and found[1] else None


def _moved_with_its_study(run: Path, name: Any) -> list[Path]:
    """Where a study's own shared system, or a window's seed, is once the
    study has moved: its runs name it by the path the study had then."""
    run = run.resolve()
    if not _a_run_of_several(run):
        return []
    parts = Path(str(name)).expanduser().parts
    for at in reversed(range(len(parts))):
        if parts[at] in ("shared_setup", "seeds"):
            return [run.parent.parent.joinpath(*parts[at:])]
    return []


def _system_in_the_checkpoint(study: Path) -> str | None:
    from fastmdxplora.simulation.runner import read_checkpoint_sidecar

    side = read_checkpoint_sidecar(study / "simulation" / "checkpoint.chk") or {}
    said = str(side.get("system_digest") or "")
    if not said:
        # Stopped before its first checkpoint: the system it began with.
        record = _begun_record(study)
        if record.get("setup_from") in _setup_from_recorded(study):
            said = str(record.get("system_digest") or "")
    return said or None


def _the_one_system(study: Path, places: list[Path], wanted: str | None,
                    names: list[str]) -> Path | None:
    named = ", ".join(names)
    found: dict[Path, str | None] = {}
    for place in places:
        sits = where_a_prepared_system_sits(place)
        if (not _a_prepared_system_sits_in(sits) and place.resolve() != study.resolve()
                and _setup_from_recorded(place)):
            # Itself a study made with `setup_from`.
            sits = the_system_a_study_simulated(place) or sits
        if _a_prepared_system_sits_in(sits):
            sits = sits.resolve()
            if sits not in found:
                found[sits] = system_digest(sits)
                if wanted is not None and found[sits] == wanted:
                    _say_the_own_one_was_taken(study, sits, places, named)
                    return sits
    if not found:
        return None
    if wanted is None:
        for one in names:
            own = _the_study_s_own(study, one)
            if own is not None:
                sits = where_a_prepared_system_sits(own).resolve()
                _say_the_own_one_was_taken(study, sits, places, named)
                return sits
    if wanted is not None or len(set(found.values())) > 1:
        there = ", ".join(str(path) for path in found)
        raise MissingResultError(
            f"{study.name} was simulated from the prepared system {named}, and "
            + (f"its checkpoint is of another system than what is there now ({there}). "
               "Put the prepared system it used back."
               if wanted is not None else
               f"different systems are found under that name ({there}), with no record of "
               "which it was. Move or rename the ones it did not use."),
            code="analysis.data.not_this_system", recorded=named,
            found=[str(path) for path in found])
    return next(iter(found))


#: What `_say_the_own_one_was_taken` has said in this process.
_SAID_TAKEN: set[tuple[str, str]] = set()


def say_which_systems_a_resume_takes(study: Path) -> None:
    """Said by the study's resume, for its runs: each run says it in its own
    log alone."""
    runs = Path(study) / "runs"
    for run in sorted(runs.iterdir()) if runs.is_dir() else ():
        try:
            _say_what_a_run_takes(Path(study), run)
        except Exception:  # noqa: BLE001 - a message; its resume says what is wrong
            logger.debug("Could not tell what %s takes", run, exc_info=True)


def _say_what_a_run_takes(study: Path, run: Path) -> None:
    for name in _setup_from_recorded(run):
        own = _the_study_s_own(run, name)
        if own is None or not Path(name).expanduser().is_absolute():
            continue
        sits = where_a_prepared_system_sits(own).resolve()
        if _system_in_the_checkpoint(run) in (None, system_digest(sits)):
            _say_the_own_one_was_taken(study, sits, [Path(name).expanduser()], name)


def _say_the_own_one_was_taken(study: Path, sits: Path, places: list[Path],
                               named: str) -> None:
    """Said where the system taken is the study's own and another system
    stands where the run names it."""
    run = study.resolve()
    if (run.parent.parent if _a_run_of_several(run) else run) not in sits.parents:
        return
    other = [where_a_prepared_system_sits(place).resolve() for place in places]
    other = [path for path in other
             if path != sits and _a_prepared_system_sits_in(path)
             and system_digest(path) != system_digest(sits)]
    said = (str(sits), str(other[0])) if other else None
    if said is not None and said not in _SAID_TAKEN:
        # Once: every page and phase that reads the run looks again.
        _SAID_TAKEN.add(said)
        logger.warning("%s names the prepared system %s. Taken: the study's own, %s, "
                       "not %s.", study.name, named, sits, other[0])


def _as_named(prepared_from: Any) -> Path:
    """A path given as `setup_from`, as an absolute path."""
    named = Path(str(prepared_from)).expanduser()
    if not named.is_absolute():
        # Relative to where the run was started, which is where somebody
        # typing the path can see it.
        named = Path.cwd() / named
    return named


def setup_records_of(run_dir: str | Path) -> Path | None:
    """The setup directory of the system a run simulated, or None.

    A run that prepared its own system keeps the record in ``setup/``. A run
    given `setup_from` prepared nothing, and the record of the system it
    simulated -- force field, box, atom count, the ligand's resolved
    chemistry -- is where that setting points. Readers that looked only in
    ``<run>/setup`` found nothing there: the report said setup was not run,
    and the ligand's chemistry, charge included, was perceived from the
    coordinates instead of read.

    Tried in order: where the run's manifest says setup was taken from, the
    run's own ``setup/``, then the `setup_from` its simulation record or
    resolved config names, resolved as the simulation phase resolves it.
    The manifest comes first because it is the latest word: a run that once
    prepared its own system and was then simulated from another one still
    has the first ``setup/`` on disk. Only a directory holding
    ``setup_parameters.json`` counts.
    """
    run = Path(run_dir)
    reference = _prepared_system_recorded(run)
    if reference is not None:
        found = _the_system_recorded(run, reference)
        return _the_records_of(found) if found is not None else None
    candidates: list[Path] = []
    taken = _setup_taken_from(run)
    if taken is not None:
        candidates.append(taken)
    candidates.append(run / "setup")
    for named in _setup_from_recorded(run):
        places = [_as_named(named)]
        if not places[0].exists():
            places += _moved_with_its_study(run, named)
        candidates.extend(where_a_prepared_system_sits(place) for place in places)
    names = _setup_from_recorded(run)
    if names and (_system_in_the_checkpoint(run) is not None or any(
            _within_its_study(run, named) is not None for named in names)):
        # Before the manifest's word, which names the path the study had then.
        try:
            simulated = the_system_a_study_simulated(run)
        except MissingResultError:
            # Which system it was cannot be told, so no record is its own.
            return None
        if simulated is not None:
            candidates.insert(0, simulated)
    for candidate in candidates:
        record = candidate / "setup_parameters.json"
        # A record a held read refuses (`_refused`) is not a candidate
        # without one: the next may be another system's. Its folder is
        # given, so a read of the record is refused and named, not moved past.
        if _refused(record) or (_may_look(record) and _records.is_file(record)):
            return candidate
    return None


def _the_records_of(prepared: Path) -> Path | None:
    """Where a prepared system's setup record is: beside it, or, for an
    umbrella window's seed, with the preparation the seed was taken from,
    found as a run's reference is and checked by content the same way."""
    from fastmdxplora.simulation.seeding import SEEDED_FROM

    if not _may_look(prepared):
        return prepared
    if _records.is_file(prepared / "setup_parameters.json"):
        return prepared
    try:
        reference = json.loads(_records.read_text(prepared / SEEDED_FROM, encoding="utf-8"))
    except (OSError, ValueError):
        return prepared
    if not isinstance(reference, dict) or not reference.get("system_xml_sha256"):
        return prepared
    return _the_system_recorded(prepared, reference, verb="was seeded from")


def system_digest(setup_dir: Path) -> str | None:
    """The SHA-256 of a prepared system's ``system.xml``: which atoms, which
    force field, which box. Two preparations of one molecule differ in it
    unless they share their settings and `setup.random_seed`."""
    import hashlib

    path = Path(setup_dir) / "system.xml"
    if not _may_look(path):
        return None
    digest = hashlib.sha256()
    try:
        # Its bytes, read under the stream `record_access` opens.
        with _records.open_text(path) as stream:
            for chunk in iter(lambda: stream.buffer.read(1 << 20), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def prepared_system_reference(setup_dir: Path, run_dir: Path,
                              given: Any) -> dict[str, Any]:
    """How a run records the prepared system it simulated, when that system
    is not its own: as it was given, as it resolved, relative to the run,
    and by content. The relative form still finds a system moved or copied
    together with the run; the digest says whether what is found is it."""
    import os

    setup_dir, run_dir = Path(setup_dir).resolve(), Path(run_dir).resolve()
    return {
        "given": str(given),
        "resolved": str(setup_dir),
        "relative_to_run": os.path.relpath(setup_dir, run_dir),
        "system_xml_sha256": system_digest(setup_dir),
    }


def _prepared_system_recorded(run: Path) -> dict[str, Any] | None:
    try:
        record = json.loads(_records.read_text(
            run / "simulation" / "simulation_parameters.json", encoding="utf-8"))
    except (OSError, ValueError):
        return None
    reference = record.get("prepared_system") if isinstance(record, dict) else None
    if isinstance(reference, dict) and reference.get("system_xml_sha256"):
        return reference
    return None


def _the_system_recorded(run: Path, reference: dict[str, Any], *,
                         verb: str = "simulated") -> Path | None:
    """The prepared system a run's record names, found by where it sits
    relative to the run, then where it was, then as it was typed, and
    accepted only if its content is the one recorded.

    A path alone named whatever sat there: move a study and nothing was
    found, or put a different prepared system at the old path and it was
    used without a word. Not found is said and returns None; found and
    different is refused.
    """
    wanted = reference["system_xml_sha256"]
    candidates: list[Path] = []
    if reference.get("relative_to_run"):
        candidates.append(run / str(reference["relative_to_run"]))
    candidates.extend(where_a_prepared_system_sits(path)
                      for path in _sent_from(run, reference.get("given")))
    for named in (reference.get("resolved"), _setup_taken_from(run),
                  reference.get("given")):
        if named:
            candidates.append(where_a_prepared_system_sits(_as_named(named)))
    different: list[Path] = []
    looked: list[Path] = []
    for candidate in candidates:
        try:
            candidate = candidate.resolve()
        except OSError:
            continue
        if candidate in looked:
            continue
        looked.append(candidate)
        digest = system_digest(candidate)
        if digest is None:
            continue
        if digest == wanted:
            return candidate
        different.append(candidate)
    if different:
        raise MissingResultError(
            f"{run} {verb} the prepared system recorded as "
            f"{reference.get('resolved')} (system.xml SHA-256 {wanted[:12]}), "
            f"and what is there now is a different system: "
            + ", ".join(f"{path} ({system_digest(path)[:12]})" for path in different)
            + ". Its record, ligand chemistry included, would describe atoms "
            "this run never simulated. Put the prepared system it used back "
            f"at {reference.get('relative_to_run')} relative to {run}, or at "
            "its recorded path.",
            code="analysis.data.not_this_system",
            recorded=reference.get("resolved"), found=[str(p) for p in different])
    if not all(_may_look(path) for path in looked):
        # A read held to the study did not look, so it cannot say it is gone.
        return None
    logger.warning(
        "The prepared system %s %s is not where its record points "
        "(looked in %s). Readers that need it -- the setup record, the "
        "ligand's chemistry -- have nothing to read; move or copy it together "
        "with the run.", run, verb, ", ".join(str(p) for p in looked) or "nowhere")
    return None


#: Written by `fastmdx remote fetch` at the top of a study it brought back:
#: where each input the study was sent with is on this computer.
FETCHED_RECORD = "fetched.json"


def _sent_from(run: Path, given: Any) -> list[Path]:
    """For a study fetched back from another machine, the folder on this
    computer a prepared system named `inputs/<name>` there was sent from:
    named so by the config there, or by its full path in the job's folder,
    as a seed records the preparation it was taken from."""
    given = str(given or "").replace("\\", "/")
    if "inputs/" not in given:
        return []
    try:
        folders = [run.resolve(), *run.resolve().parents][:3]
    except OSError:
        return []
    for folder in folders:
        if not _may_look(folder / FETCHED_RECORD):
            continue
        try:
            record = json.loads(_records.read_text(folder / FETCHED_RECORD, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        inputs = record.get("inputs") if isinstance(record, dict) else None
        remote = str(record.get("remote_dir") or "").rstrip("/")
        found = []
        for name, source in (inputs or {}).items():
            for prefix in (f"inputs/{name}", f"{remote}/inputs/{name}"):
                if given == prefix or given.startswith(prefix + "/"):
                    found.append(Path(str(source)) / given[len(prefix):].lstrip("/"))
        return found
    return []


def _setup_taken_from(run: Path) -> Path | None:
    """Where the run's manifest says its setup was taken from."""
    try:
        manifest = json.loads(_records.read_text(run / "manifest.json", encoding="utf-8"))
        phases = manifest.get("phases") or []
    except (OSError, ValueError, AttributeError):
        return None
    for phase in phases:
        if (isinstance(phase, dict) and phase.get("name") == "setup"
                and phase.get("taken_from")):
            return Path(str(phase["taken_from"]))
    return None


def _setup_from_recorded(run: Path) -> list[str]:
    """The `setup_from` a run's simulation record and resolved config name."""
    import yaml

    blocks: list[Any] = []
    try:
        record = json.loads(_records.read_text(
            run / "simulation" / "simulation_parameters.json", encoding="utf-8"))
        blocks.append(record.get("parameters"))
    except (OSError, ValueError, AttributeError):
        pass
    try:
        config = yaml.safe_load(_records.read_text(run / "resolved_config.yml",
                                                   encoding="utf-8"))
        blocks.append(config.get("simulation"))
    except (OSError, ValueError, yaml.YAMLError, AttributeError):
        pass
    return [str(block.get("setup_from") or block.get("prepared_from"))
            for block in blocks
            if isinstance(block, dict)
            and (block.get("setup_from") or block.get("prepared_from"))]


def run(
    *,
    orchestrator: "FastMDXplora",
    output_dir: Path,
    **options: Any,
) -> list[str]:
    """Run the simulation phase.

    Parameters
    ----------
    orchestrator : FastMDXplora
    output_dir : pathlib.Path
        Destination for simulation artifacts.
    **options
        Overrides of the module-level :data:`DEFAULTS`.

    Returns
    -------
    list of str
        Paths (relative to ``output_dir``) of artifacts produced.
    """
    params: dict[str, Any] = _resolve_params(options)
    presenter = getattr(orchestrator, "_presenter", None)
    artifacts: list[str] = []
    notes: list[str] = []

    # ---- Locate setup outputs ------------------------------------------
    # `setup_from` is the name; `prepared_from` is what it used to be
    # called and still answers to. "Preparation" is what a person does to a
    # structure before any of this runs; `setup` is the phase that wrote
    # the directory being named.
    # Named back to the user under the spelling they used. A message about
    # `setup_from` sends somebody searching a config that says
    # `prepared_from`, and the two are the same key.
    named_by = "setup_from" if params.get("setup_from") else "prepared_from"
    setup_dir, prepared_elsewhere = _where_the_system_was_prepared(
        orchestrator,
        params.get("setup_from") or params.get("prepared_from"),
    )
    system_xml, state_xml, topology = _setup_outputs_present(setup_dir)
    prepared_system = (
        prepared_system_reference(setup_dir, orchestrator.output_dir,
                                  params.get("setup_from") or params.get("prepared_from"))
        if prepared_elsewhere and system_xml is not None else None)
    if system_xml is None and prepared_elsewhere:
        # Named explicitly, so this is a wrong path rather than a phase that
        # has not run yet, and saying "run setup first" would send somebody
        # to fix the wrong thing.
        raise MissingResultError(
            f"{named_by} points at {setup_dir}, and neither it, nor "
            f"{setup_dir / 'setup'}, nor "
            f"{setup_dir / 'shared_setup' / 'setup'} holds a prepared "
            "system (system.xml, state.xml and topology.pdb). Name a study "
            "that finished its setup phase, or the setup directory itself."
        , code="analysis.data.absent")
    if system_xml is not None and prepared_elsewhere:
        _say_where_the_run_was_begun(
            output_dir, orchestrator.output_dir,
            params.get("setup_from") or params.get("prepared_from"), setup_dir)
    if system_xml is None:
        # Without OpenMM, setup could not have prepared a system either, and
        # "run setup first" sends somebody to rerun a phase that will stop
        # in the same place. The missing package is the reason; say that.
        missing = missing_dependencies()
        notes.append(
            dependency_error_message(missing) if missing else
            f"Setup outputs not found in {setup_dir} (system.xml / state.xml / "
            f"topology.pdb). Run the setup phase first, or skip simulation."
        )
        if presenter and not missing:
            presenter.step(
                "No setup outputs found — run setup first to produce "
                "system.xml/state.xml/topology.pdb",
                status="warning",
            )
        _write_manifest(output_dir, params, artifacts, notes, platform_used=None)
        artifacts.append("simulation_parameters.json")
        if missing:
            raise MissingBackendError(missing)
        raise MissingResultError(
            f"Simulation cannot start because setup outputs are missing in {setup_dir}. "
            "Run the setup phase first, or choose an analysis-only workflow."
        , code="analysis.data.absent")

    # ---- Run the simulation --------------------------------------------
    try:
        from fastmdxplora.simulation.runner import run_simulation

        if presenter:
            duration_label = (
                f"{params['duration_ns']} ns"
                if params["duration_ns"] is not None
                else "default stages"
            )
            presenter.step(
                f"Starting MD ({duration_label}, platform={params['platform']})"
            )

        def _progress(msg: str) -> None:
            if presenter:
                presenter.info(msg)

        def _explain(key: str | None) -> None:
            """Print the reason a stage exists, beside the stage.

            `explain.py` says a pipeline that does all this silently
            "teaches nothing". That held for setup, which explains its
            protonation and its solvation, and not here -- the entries for
            minimisation, NVT, NPT and production existed and were never
            reached, because the runner announces through a callback that
            carried a message and nothing else.
            """
            if presenter and key:
                presenter.explanation(key)

        def _bar(label, done, total, rate, seconds_left) -> None:
            """Drive the terminal's progress bar during a stage.

            Molecular dynamics is the part that takes the time, and it
            announced how many steps it was about to take and then said
            nothing until the stage ended.
            """
            if presenter:
                presenter.progress(label, done, total,
                                   rate_ns_per_day=rate,
                                   seconds_left=seconds_left)

        result = run_simulation(
            system_xml=system_xml,
            state_xml=state_xml,
            topology_pdb=topology,
            output_dir=output_dir,
            minimize=bool(params["minimize"]),
            minimize_tolerance_kjmol_per_nm=float(
                params["minimize_tolerance_kjmol_per_nm"]
            ),
            minimize_max_iterations=int(params["minimize_max_iterations"]),
            nvt_steps=params["nvt_steps"],
            npt_steps=params["npt_steps"],
            production_steps=params["production_steps"],
            duration_ns=params["duration_ns"],
            nvt_duration_ns=params["nvt_duration_ns"],
            npt_duration_ns=params["npt_duration_ns"],
            integrator=str(params["integrator"]),
            integrator_error_tolerance=float(params["integrator_error_tolerance"]),
            timestep_fs=float(params["timestep_fs"]),
            temperature_K=float(params["temperature_K"]),
            friction_per_ps=float(params["friction_per_ps"]),
            pressure_bar=params["pressure_bar"],
            pressure_atm=params["pressure_atm"],
            barostat_frequency=int(params["barostat_frequency"]),
            random_seed=params["random_seed"],
            platform=str(params["platform"]),
            precision=str(params["precision"]),
            device_index=params["device_index"],
            trajectory_interval_steps=params["trajectory_interval_steps"],
            save_selection=params.get("save_selection", "not water"),
            state_interval_steps=int(params["state_interval_steps"]),
            checkpoint_interval_steps=int(params["checkpoint_interval_steps"]),
            resume_from=params.get("resume_from"),
            resume_unsealed=bool(params.get("resume_unsealed")),
            ensemble=params.get("ensemble"),
            live_telemetry=bool(params["live_telemetry"]),
            telemetry_interval=int(params["telemetry_interval"]),
            on_progress=_progress,
            on_explain=_explain,
            on_step_progress=_bar,
            plumed=params.get("plumed"),
            metadynamics=params.get("metadynamics"),
            steered=params.get("steered"),
            umbrella=params.get("umbrella"),
            restrain=params.get("restrain"),
            restraint_release=params.get("restraint_release"),
            restrain_production=bool(params.get("restrain_production", False)),
        )

        # Record artifacts relative to output_dir
        for path in (
            result.trajectory,
            result.topology,
            result.final_state,
            result.energy_csv,
            result.log_file,
        ):
            try:
                artifacts.append(path.relative_to(output_dir).as_posix())
            except ValueError:
                artifacts.append(str(path))
        if result.minimized_state is not None:
            try:
                artifacts.append(result.minimized_state.relative_to(output_dir).as_posix())
            except ValueError:
                artifacts.append(str(result.minimized_state))

        if presenter:
            presenter.step(
                f"Production complete: {result.n_production_frames:,} frames, "
                f"{result.duration_ns_actual:.3f} ns on {result.platform_used}"
            )

        artifacts.extend(write_what_the_bias_gave(output_dir, params, presenter))
        if params.get("plumed") and not params.get("steered"):
            # A steered block reaches the runner as a PLUMED script, and if
            # anything downstream reads the script rather than the block the
            # record is never written -- the pull happens and nothing
            # summarises it. Said rather than passed over.
            logger.debug(
                "No steered block in the resolved parameters, so no work "
                "record was written. Keys present: %s",
                sorted(k for k in params if params.get(k) is not None)[:40])

        notes.extend(getattr(result, "notes", None) or [])
        _write_manifest(
            output_dir, params, artifacts, notes,
            platform_used=result.platform_used,
            pressure_bar_used=result.pressure_bar_used,
            barostat=getattr(result, "barostat", None),
            n_frames=result.n_production_frames,
            duration_ns_actual=result.duration_ns_actual,
            resolved=result.resolved,
            prepared_system=prepared_system,
        )
    except Exception as exc:  # noqa: BLE001 -- runtime errors from OpenMM
        # A platform OpenMM does not offer is an ImportError too, with OpenMM
        # installed: said as OpenMM not installed, it ended at "list index
        # out of range", or asked for PDBFixer, which no simulation needs.
        missing = missing_dependencies() if isinstance(exc, ImportError) else []
        if any(one.module.startswith("openmm") for one in missing):
            notes.append(f"OpenMM unavailable: {exc}")
            if presenter:
                presenter.step(
                    "OpenMM not installed — simulation skipped. "
                    "Install via: conda install -c conda-forge openmm",
                    status="warning",
                )
            _write_manifest(output_dir, params, artifacts, notes, platform_used=None)
            raise MissingBackendError(missing) from exc
        # Real runtime failure (numerical instability, bad topology, etc.).
        # Record it in the manifest so the project-level manifest still
        # picks up an actionable trace.
        # Stopped when asked at its last step (the runner's ``finished``):
        # its production is whole, and its record says what it wrote, its
        # frames and its length, as a run that ended says them.
        whole = getattr(exc, "finished", False) is True
        if whole:
            notes.append(f"Stopped when asked at its last step: {exc}")
            artifacts.extend(artifacts_of_a_whole_production(output_dir))
            artifacts.extend(write_what_the_bias_gave(output_dir, params, presenter))
        else:
            notes.append(f"Simulation failed: {type(exc).__name__}: {exc}")
        if presenter:
            presenter.step(f"Simulation error: {exc}", status="error")
        _write_manifest(output_dir, params, artifacts, notes, platform_used=None,
                        prepared_system=prepared_system,
                        **({"n_frames": getattr(exc, "frames", None),
                            "duration_ns_actual": getattr(exc, "duration_ns", None)}
                           if whole else {}))
        # Re-raise so the orchestrator marks the phase as errored.
        raise

    artifacts.append("simulation_parameters.json")

    if presenter:
        presenter.step("Wrote simulation_parameters.json")

    logger.debug("simulation: wrote %d artifact(s) to %s", len(artifacts), output_dir)
    return artifacts


def write_what_the_bias_gave(output_dir: Path, params: dict[str, Any],
                             presenter: Any) -> list[str]:
    """The surface of a metadynamics production and the work of a steered
    one, written beside it, and their files' names.

    A metadynamics run used to end with PLUMED's HILLS and COLVAR on disk
    and nothing reading them, and a steered one with its work, the one
    number the method produces, available rather than reported."""
    written = []
    if params.get("metadynamics"):
        written.append(_write_metadynamics_surface(
            output_dir, presenter, temperature_K=float(params.get("temperature_K") or 300.0)))
    if params.get("steered"):
        written.append(_write_steered_work(output_dir, params, presenter))
    return [name for name in written if name is not None]


#: What a simulation writes, as its record names the files (``artifacts_planned``
#: and the topology its trajectory is read with).
_WRITTEN = ("production.dcd", "trajectory_topology.pdb", "topology.pdb", "state_final.xml",
            "energy.csv", "simulation.log", "state_minimized.xml", "checkpoint.chk")


def artifacts_of_a_whole_production(output_dir: Path) -> list[str]:
    """The files of a simulation stopped when asked at its last step, its
    production whole, as they are in its folder (relative to it)."""
    return [name for name in _WRITTEN if (Path(output_dir) / name).is_file()]


def _write_manifest(
    output_dir: Path,
    params: dict[str, Any],
    artifacts: list[str],
    notes: list[str],
    *,
    platform_used: str | None,
    n_frames: int | None = None,
    duration_ns_actual: float | None = None,
    pressure_bar_used: float | None = None,
    barostat: str | None = None,
    resolved: dict[str, Any] | None = None,
    prepared_system: dict[str, Any] | None = None,
) -> None:
    """Write ``simulation_parameters.json`` with full provenance.

    ``parameters`` is what the phase was handed; ``resolved`` is what it
    decided from that, under the same config names. Two questions, two
    keys -- and ``resolved`` is built from named values rather than by
    copying and filtering ``parameters``, so the private keys the pipeline
    injects cannot reach it.
    """
    canonical = {
        "trajectory": "production.dcd",
        "topology": "topology.pdb",
        "state": "state_final.xml",
        "minimized_state": "state_minimized.xml",
        "energy_log": "energy.csv",
        "stdout_log": "simulation.log",
        "checkpoint": "checkpoint.chk",
    }
    manifest = {
        "phase": "simulation",
        "parameters": params,
        "platform_used": platform_used,
        # What the barostat ran at, rather than what was asked for: pressure
        # can be given in bar or atmospheres and unset means one bar, so the
        # number used was known only inside the runner.
        "pressure_bar_used": pressure_bar_used,
        # Which barostat: a bilayer is coupled in its plane and along its
        # normal separately, and the methods say so.
        **({"barostat": barostat} if barostat else {}),
        # What this run set out to do, so `resolved_config.yml` can say it
        # rather than asking the derivation again on whatever version is
        # replaying. `duration_ns_actual` below is the opposite: what the
        # run managed, which a replay must not inherit.
        "resolved": dict(resolved or {}),
        # What this run continues, if it continues anything: the parent
        # study, the checkpoint, and the step it was taken at. A segment's
        # campaign record said this at the campaign; a hand-written
        # resume_from said it nowhere, and the study folder read as an
        # unrelated run of the same system. The study says it for itself.
        "continues": _continuation_of(params),
        # The prepared system simulated, where it is not this run's own:
        # found by where it sits relative to the run and recognised by its
        # content, so a moved study still finds it and a different system
        # at the old path is not taken for it.
        "prepared_system": prepared_system,
        "n_production_frames": n_frames,
        "duration_ns_actual": duration_ns_actual,
        # Each stage's length in ns and where it came from, the equilibration
        # stages included where the study left them unset: a reader of the
        # record took an unset `nvt_duration_ns` for none, and a table of
        # runs said "0/0/20 ns" of runs that equilibrated for 1.5 ns.
        "stage_lengths": _stage_lengths_record(params, resolved, output_dir,
                                               finished=duration_ns_actual is not None),
        "artifacts_planned": canonical,
        "artifacts_written": list(artifacts),
        "notes": notes,
    }
    with (output_dir / "simulation_parameters.json").open("w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, default=str)


def _stage_lengths_record(params: dict[str, Any] | None,
                          resolved: dict[str, Any] | None,
                          output_dir: Path | None = None, *,
                          finished: bool = False) -> dict[str, Any]:
    """The stage lengths a simulation record carries, under the settings'
    names, each with its source (`lengths.stage_lengths`). A variable-step
    run's production is its own clock, read from the final state it has
    just written; not recorded, with why, where that is not there."""
    from fastmdxplora.simulation.lengths import (
        FROM_CLOCK,
        NOT_RECORDED,
        STAGES,
        _piece_clock,
        _variable_step,
        stage_lengths,
    )

    said = stage_lengths({"parameters": dict(params or {}),
                          "resolved": dict(resolved or {})})
    written = {"timestep_fs": said["timestep_fs"],
               **{ns_key: said[stage]["ns"] for stage, ns_key, _ in STAGES},
               "sources": {ns_key: said[stage]["source"] for stage, ns_key, _ in STAGES}}
    if _variable_step(dict(params or {})):
        try:
            clock, how = (_piece_clock(output_dir) if finished and output_dir is not None
                          else (None, "the run did not finish"))
        except PermissionError:
            clock, how = None, "its records are linked out of the study"
        if clock is not None:
            written["duration_ns"] = round(clock / 1000.0, 9)
            written["sources"]["duration_ns"] = FROM_CLOCK
        else:
            written["sources"]["duration_ns"] = (
                f"{NOT_RECORDED}: the integrator chose its own step, and its clock "
                f"is not there ({how})")
    return written


def _continuation_of(params: dict[str, Any] | None) -> dict[str, Any] | None:
    """The parent of a resumed run, from the checkpoint's sidecar."""
    checkpoint = (params or {}).get("resume_from")
    if not checkpoint:
        return None
    from pathlib import Path

    from fastmdxplora.simulation.runner import read_checkpoint_sidecar

    path = Path(str(checkpoint)).expanduser()
    side = read_checkpoint_sidecar(path) or {}
    parent = side.get("study")
    if not parent:
        # No sidecar: the checkpoint's own folder is the best guess at
        # the parent, and it is recorded as a guess.
        parent = str(path.parent.parent) if path.parent.name == "simulation" else str(path.parent)
    return {
        "study": str(parent),
        "checkpoint": str(path),
        "from_step": side.get("step"),
        "stage": side.get("stage"),
        "known_from_sidecar": bool(side),
    }
