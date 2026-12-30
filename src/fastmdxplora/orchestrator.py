"""The FastMDXplora project-level orchestrator.

This module implements the central orchestrator class. Following the
phase-based orchestration pattern (Aina & Kwan, JCC 2026),
the orchestrator:

  1. Holds shared project state (system input, output directory, options)
  2. Knows its registered phases (setup, simulate, analyze, report)
  3. Applies intelligent defaults and validates per-phase options
  4. Executes phases in coordinated sequence
  5. Consolidates outputs into a single project directory

Unlike a generic workflow engine (Snakemake, Nextflow, Galaxy), the workflow
is built-in and the user expresses intent through include/exclude and option
overrides, not by describing a DAG (directed acyclic graph: the
task-and-dependency model those engines use).
"""

from __future__ import annotations

import json
import logging
import os
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, ParamSpec, TypeVar

if TYPE_CHECKING:
    # For editors and type checkers only: what each phase method accepts,
    # generated from the schema. Nothing here is imported when running.
    import sys

    from fastmdxplora.config.phase_settings_types import (
        AnalyzeSettings,
        ReportSettings,
        SetupSettings,
        SimulateSettings,
    )

    if sys.version_info >= (3, 11):
        from typing import Unpack
    else:
        from typing_extensions import Unpack

from fastmdxplora.utils.logging import get_logger
from fastmdxplora.refusals import refusal_of
from fastmdxplora.refusals import MissingResultError, OutputExistsError
from fastmdxplora.refusals import RunStopped, StudyError, StudyFailed

logger = get_logger("project")


# ---------------------------------------------------------------------------
# The canonical phase list. This is the only place phase order is defined.
# ---------------------------------------------------------------------------
PHASES: tuple[str, ...] = ("setup", "simulation", "analysis", "report")


class PhaseSkipped(Exception):
    """Raised by a phase that has nothing to do, and says why.

    Recorded as ``skipped`` with the reason, not as ``ok``: an analysis of a
    study that ran no production wrote "Phase 'analysis' completed." over a
    manifest saying it had deferred, and a reader of the record could not
    tell it from one that measured something.
    """

    def __init__(self, reason: str, artifacts: list[str] | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.artifacts = list(artifacts or [])


def _was_deferred(result: "PhaseResult") -> bool:
    """Whether an analysis wrote that it found no trajectory, and not that
    each analysis asked for failed on the one it read."""
    try:
        said = json.loads((Path(result.output_dir) / "analysis_manifest.json").read_text(
            encoding="utf-8"))
    except (OSError, TypeError, ValueError):
        return False
    return isinstance(said, dict) and said.get("status") == "deferred"


def _how_it_ended(result: "PhaseResult") -> dict[str, Any]:
    """The line a finished phase is shown with.

    A setup that could not prepare a system (no OpenMM or PDBFixer, a
    sequence given as the system) is recorded as done, since not installing
    an optional backend is a choice, and was shown as "setup complete" over
    a folder with no ``system.xml``. It is shown as finishing with a warning,
    the reason having been said above it.
    """
    if result.status == "skipped":
        return {"status": "skipped", "message": f"{result.name} skipped: {result.message}"}
    if (result.name == "setup" and result.status == "ok"
            and not result.taken_from and "system.xml" not in result.artifacts):
        return {"status": "warning",
                "message": "setup finished without preparing a system (see above)"}
    if (result.name == "analysis" and result.status == "ok"
            and result.artifacts == ["analysis_manifest.json"] and _was_deferred(result)):
        # Deferred (`analysis.analyze.run`): nothing was measured.
        return {"status": "warning",
                "message": "analysis found no trajectory to read, and measured nothing"}
    return {"status": result.status}


@dataclass
class PhaseResult:
    """Lightweight record of a single phase invocation."""

    name: str
    status: str  # "ok" | "skipped" | "error"
    output_dir: Path | None = None
    started_at: str = ""
    finished_at: str = ""
    message: str = ""
    artifacts: list[str] = field(default_factory=list)
    refusal: dict[str, Any] = field(default_factory=dict)
    """What this phase refused, as a record rather than as a sentence.

    Present on an errored phase, empty otherwise. ``message`` holds the
    prose and always did; this holds the same fact in the form a program
    can branch on -- the stable code, its kind, whether it is worth
    retrying, and the particulars the sentence interpolated.

    Written into the manifest, so a reader opening the run afterwards
    sees what an in-process caller saw. A refusal is a result, and a
    study that stopped should record why it stopped in the same place it
    would have recorded what it found.
    """
    produced_by: dict[str, Any] = field(default_factory=dict)
    """Version, host and package environment that produced *this* phase.

    The manifest's top-level `version`, `environment` and `source` describe
    whichever session wrote the file last. Once a manifest can carry phases
    from more than one session -- a run simulated on the cluster and then
    analysed on a workstation, or re-analysed after an upgrade -- those
    top-level fields stop describing the phases beneath them. This says who
    produced each one.

    Empty for a phase recorded before this field existed. That is the
    honest value: we do not know what produced it, and guessing the current
    session would be worse than saying nothing.
    """
    taken_from: str = ""
    """Where a phase that did not run here took its output from.

    Set on the setup phase of a run whose `setup_from` names a prepared
    system: nothing was prepared, and this says which system was simulated
    instead, so the run's own record points at the one that describes it.
    """

    def to_dict(self) -> dict[str, Any]:
        record = {
            "name": self.name,
            "status": self.status,
            "output_dir": str(self.output_dir) if self.output_dir else None,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "message": self.message,
            "artifacts": self.artifacts,
        }
        if self.refusal:
            record["refusal"] = self.refusal
        if self.produced_by:
            record["produced_by"] = self.produced_by
        if self.taken_from:
            record["taken_from"] = self.taken_from
        return record


@dataclass
class RunResult:
    """Result of one run within an exploration.

    ``explore()`` always returns a list of these — a single study is a
    list of one, a sweep is a list of many. Each carries the run's
    identity and the per-phase results inside ``phases``.
    """

    run_id: str
    system: str
    status: str  # "ok" | "error" | "skipped"
    output_dir: Path | None = None
    sweep_values: dict[str, Any] = field(default_factory=dict)
    phases: list[PhaseResult] = field(default_factory=list)
    message: str = ""
    error_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "system": self.system,
            "status": self.status,
            "output_dir": str(self.output_dir) if self.output_dir else None,
            "sweep_values": self.sweep_values,
            "phases": [p.to_dict() for p in self.phases],
            "message": self.message,
            "error_type": self.error_type,
        }

    def raise_for_status(self) -> None:
        """Raise :class:`~fastmdxplora.refusals.StudyFailed` if this run failed.

        Its refusal is the failed phase's, so ``exc.code`` is what that phase
        recorded. A run that finished, or did not start, returns quietly.
        """
        failure = StudyFailed.from_results([self])
        if failure is not None:
            raise failure

    # Convenience: treat a RunResult a bit like its phase list, so common
    # patterns (iterating phases, checking a phase status) stay ergonomic.
    def phase(self, name: str) -> PhaseResult | None:
        """Return the PhaseResult for ``name``, or None if it didn't run."""
        for p in self.phases:
            if p.name == name:
                return p
        return None



def _phases_recorded_in(root: Path) -> list[PhaseResult]:
    """The phases a study's Manifest records, as results."""
    try:
        manifest = json.loads((Path(root) / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    known = set(PhaseResult.__dataclass_fields__)
    out = []
    for record in manifest.get("phases") or []:
        if isinstance(record, dict) and record.get("name") and record.get("status"):
            fields = {k: v for k, v in record.items() if k in known}
            if fields.get("output_dir"):
                fields["output_dir"] = Path(fields["output_dir"])
            out.append(PhaseResult(**fields))
    return out


def _done_and_not_said(root: Path, named: "set[str]") -> list[PhaseResult]:
    """The setup and the simulation that are done in a study whose Manifest
    names neither them nor why: their run was killed before it wrote one, or
    each was run alone from Python. Resumed, the study's Manifest listed the
    analysis and the report only, and its report's page said that nothing was
    prepared or simulated. When they ran is not recorded, so it is not said.

    A phase that failed or was stopped writes its record too, and is not done:
    said so, `fastmdx resume` found nothing left to carry on."""
    from fastmdxplora import record_access as _records
    from fastmdxplora.refusals import OutsideWorkspace

    def ended_well(path: Path) -> dict[str, Any] | None:
        folder = path.parent
        while folder != root:
            if folder.is_symlink():
                return None
            folder = folder.parent
        try:
            record = json.loads(_records.read_own_text(path, encoding="utf-8"))
        except (OSError, ValueError, OutsideWorkspace):
            return None
        if not isinstance(record, dict) or any(
                str(note).startswith(("preparation failed", "Simulation failed"))
                for note in record.get("notes") or ()):
            return None
        return record

    out = []
    if ("setup" not in named and (root / "setup" / "system.xml").is_file()
            and ended_well(root / "setup" / "setup_parameters.json") is not None):
        out.append(PhaseResult(
            name="setup", status="ok", output_dir=root / "setup",
            message="Recorded in setup/setup_parameters.json; when it ran is not recorded."))
    if "simulation" not in named and (root / "simulation").is_dir():
        # The first piece killed before its record and carried on: whole once
        # the last piece is.
        pieces = sorted(one for one in root.glob("segment-*") if one.is_dir())
        last = (pieces[-1] / "simulation" if pieces else root / "simulation")
        record = ended_well(last / "simulation_parameters.json") or {}
        if isinstance(record.get("duration_ns_actual"), (int, float)):
            out.append(PhaseResult(
                name="simulation", status="ok", output_dir=root / "simulation",
                message=(f"Recorded in {last.relative_to(root).as_posix()}/"
                         "simulation_parameters.json; when it ran is not recorded.")))
    return out


def _refuse_beside_a_config(given: dict[str, Any] | None, name: str) -> None:
    """Refuse settings given beside a Config, which is the whole of its study:
    they were left out without a word, and `options={"simulation":
    {"temperature_K": 310}}` ran at the file's 300 K."""
    nothing: tuple[Any, ...] = (None, {}, [], "")
    if given is None or not isinstance(given, dict):
        named = [] if given in nothing else [repr(given)]
    else:
        named = [f"{block}.{key}" if isinstance(value, dict) else str(block)
                 for block, value in given.items() if value not in nothing
                 for key in (value if isinstance(value, dict) else [None])
                 if not isinstance(value, dict) or value[key] is not None]
    if not named:
        return
    where = ("in the config's own blocks" if name == "options" else "at the config's top level")
    raise StudyError(
        f"`{name}` gives {', '.join(named[:6])}{' and more' if len(named) > 6 else ''}, and "
        "this study is given as a config, which holds all of its settings: nothing would have "
        f"used it. Take `{name}` out and write it {where} (`load_config_file` in "
        "fastmdxplora.config reads a file as a dict to change and give as `config_data=`), "
        f"or give the study as `system=` with its `{name}`.",
        code="config.option.conflicting", options=[name, "config"])


def _reads_from(root: Path, phase: str, given: list[Any]) -> bool:
    """Whether ``phase`` is given a file of what it would set aside."""
    aside = [(root / name).resolve() for name in PHASES[PHASES.index(phase):]]
    if phase == "simulation":
        aside.append(root.resolve())  # the study itself, to carry on
    files = [one for value in given if value
             for one in (value if isinstance(value, (list, tuple)) else [value])]
    return any(at == folder or folder in at.parents
               for at in (Path(str(one)).resolve() for one in files) for folder in aside)


def _an_attempt_that_made_nothing(root: Path, phase: str) -> bool:
    """Whether a setup there made no system, or a simulation no frame, with
    nothing written from it and one saved before it in ``previous/``."""
    from fastmdxplora.replaced import PREVIOUS, outputs_of

    made = root / phase / ("system.xml" if phase == "setup" else "production.dcd")
    if (made.is_file() and made.stat().st_size) or any(root.glob("segment-*")):
        return False
    return (root / PREVIOUS / phase).exists() and not any(
        outputs_of(root, later) for later in PHASES[PHASES.index(phase) + 1:])


_P = ParamSpec("_P")
_R = TypeVar("_R")


def _logging_to_its_folder(method: Callable[_P, _R]) -> Callable[_P, _R]:
    """Log to the study's own file for the length of one call, and no longer.

    The file log was attached when the object was made and never taken off,
    so whatever the process logged after a study ended went into that
    study's folder, and moving the folder broke logging for the rest of the
    process. Nested calls share the outer call's attachment. Typed so the
    method keeps its signature for a type checker.
    """
    import functools

    @functools.wraps(method)
    def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        study = args[0]
        study._attach_its_log()  # type: ignore[attr-defined]
        try:
            return method(*args, **kwargs)
        finally:
            study._detach_its_log()  # type: ignore[attr-defined]
    return wrapper


def _its_process_recorded_while_it_runs(method: Callable[_P, _R]) -> Callable[_P, _R]:
    """The study's process record (`_record_run_process`) for the length
    of one run, and no longer: a hold on the folder (`_hold_run_process`)
    given back when the run ends, however it ends.

    It went only when the process exited, so a run made in a process that
    went on (a notebook, a test, the GUI of `fastmdx explore --dashboard`)
    left a record naming that process, and a GUI opened in it on the study
    took itself for the study's run, and refused to start another. Written
    again if a run before removed it. The record goes with the last hold on
    its folder: nested calls, and a study going on with the folder after
    this run of it (`BatchExplorer.run`), keep it.
    """
    import functools

    @functools.wraps(method)
    def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        where = getattr(args[0], "output_dir", None)
        if where is None:
            return method(*args, **kwargs)
        _hold_run_process(Path(where))
        try:
            return method(*args, **kwargs)
        finally:
            _release_run_process(Path(where))
    return wrapper


class FastMDXplora:
    """Project-level orchestrator for end-to-end MD studies.

    Parameters
    ----------
    system : str | os.PathLike
        Input for a single study. Accepted forms (auto-detected):

        - Path to a PDB / CIF file (e.g. ``"protein.pdb"``)
        - 4-character PDB ID (e.g. ``"1L2Y"``), fetched from RCSB
        A one-letter amino-acid sequence is recognised and refused: it
        needs a structure predictor, which this software does not carry.

        Mutually exclusive with ``config``.
    config : str | os.PathLike | None
        Path to a YAML config file. Drives one system or many (with an
        optional parameter sweep and parallel execution); the interface
        is the same either way. Mutually exclusive with ``system``.
    output_dir : str | os.PathLike | None
        Where to write project outputs. Defaults to
        ``./fastmdxplora_<system>_study_<timestamp>``.
    options : dict[str, dict] | None
        Per-phase keyword arguments, e.g.
        ``{"simulation": {"duration_ns": 100}}``. For a study given as
        ``system``: a config holds its own.
    verbose : bool
        If True, log progress to stdout in addition to the project log file.
    include, exclude : list[str] | None
        Default phase selection (``explore()`` arguments still override).

    Examples
    --------
    >>> fmdx = FastMDXplora(system="protein.pdb")
    >>> fmdx.explore()                          # doctest: +SKIP

    >>> fmdx = FastMDXplora(system="1L2Y")     # PDB ID, fetched from RCSB
    >>> fmdx.explore(                            # doctest: +SKIP
    ...     include=["setup", "simulation"],
    ...     options={"simulation": {"duration_ns": 50}},
    ... )

    >>> # A config file: one system or many, same interface:
    >>> fmdx = FastMDXplora(config="study.yml")
    >>> fmdx.explore()                          # doctest: +SKIP
    """

    def __init__(
        self,
        system: str | os.PathLike | None = None,
        *,
        config: str | os.PathLike | None = None,
        config_data: dict[str, Any] | None = None,
        output_dir: str | os.PathLike | None = None,
        options: dict[str, dict[str, Any]] | None = None,
        study_options: dict[str, Any] | None = None,
        verbose: bool = False,
        include_phase: list[str] | None = None,
        exclude_phase: list[str] | None = None,
        include: list[str] | None = None,
        exclude: list[str] | None = None,
        _expanded_from_a_validated_study: bool = False,
        _system_id: str | None = None,
    ) -> None:
        include, exclude = _phase_selection(
            include_phase, exclude_phase, include, exclude)
        # FastMDXplora is the single user-facing entry point. Ways to
        # construct it:
        #   - config=...      : a YAML config path (one system or many, with
        #                       optional sweep / parallel execution).
        #   - config_data=... : the same, as an already-parsed dict (used by
        #                       the CLI, which assembles a config from flags).
        #   - system=...      : a single concrete study, run directly. This is
        #                       also the path the internal batch worker uses
        #                       for each run, so it must not recurse.
        # config/config_data execution is deferred to explore().
        n_config = sum(x is not None for x in (config, config_data))
        if n_config and system is not None:
            raise StudyError(
                "Pass either `system=` (a single study) or a config "
                "(`config=` / `config_data=`), not both."
            , code="config.option.conflicting")

        if n_config:
            _refuse_beside_a_config(options, "options")
            _refuse_beside_a_config(study_options, "study_options")

        self._config_path: str | None = (
            str(config) if config is not None else None
        )
        self._expanded_from_a_validated_study = bool(_expanded_from_a_validated_study)
        # The `id` the study gave this system, which the batch layer knows
        # and its resolved config is written with. Without it every run's
        # resolved_config.yml said `id: s1`, whatever the study called it.
        self._system_id = str(_system_id) if _system_id else None
        self._config_data: dict[str, Any] | None = config_data
        self._deferred_output_dir = output_dir
        self._deferred_verbose = verbose

        if n_config:
            # Config-driven: defer everything to explore(). Nothing creates
            # an output directory or banner here because the batch machinery
            # owns the layout (flat for one run, runs/<id>/ for many).
            self.system = None  # resolved per-run by the batch layer
            self.options = options or {}
            self.study_options: dict[str, Any] = dict(study_options or {})
            self.verbose = bool(verbose)
            self._config_include = include
            self._config_exclude = exclude
            self.results = []
            # Declared, not omitted. This branch used to return without
            # setting it at all, so the same class had two shapes depending
            # on which argument it was given -- and any code asking "where
            # is the output" had to know which, or discover it through an
            # AttributeError.
            #
            # That is not a hypothetical. An attempt to fix a logging leak
            # landed on the other branch and did nothing, because every
            # caller affected was on this one, and the difference was
            # invisible until traced. None says the same thing the absence
            # did -- the location is not settled yet -- in a way that can be
            # read rather than caught. explore() fills it in from the batch
            # layer, as it already did.
            self.output_dir = None
            return

        # ---- Direct single-study path -----------------------------------
        if system is None:
            raise StudyError(
                "FastMDXplora requires either a `system` input (a PDB/CIF "
                "file path or a 4-character PDB ID) or a `config` file."
            , code="config.option.missing_companion")

        self.system: str = str(system)

        # The same validation every other route passes, except for the runs
        # the batch layer makes from a study it has validated already: their
        # settings are that study expanded -- an umbrella window's `centre`
        # in place of `from`, `to` and `n_windows` -- which is not what a
        # person writes, and every umbrella window was refused as though it
        # were. A system given here
        # with its options reached the phases unchecked, so a misspelled
        # `duraton_ns` ran the default million production steps without a
        # word, and a temperature of -50 K was planned as given. Before
        # anything is created, so a refused study leaves nothing behind.
        if (not _expanded_from_a_validated_study
                and ((options or {}).get("simulation") or {}).get("stop_when") is not None):
            # Applied by a study around its runs, which one system given
            # without a config does not have: ignored, it would run the
            # first piece and stop as if that were the answer.
            raise StudyError(
                "simulation.stop_when runs a study until it is determined, and is applied to a "
                "study given as a config: FastMDXplora(config_data={'systems': [...], "
                "'simulation': {'stop_when': ...}}), a config file, the command line or "
                "the GUI.", code="config.option.inapplicable",
                option="simulation.stop_when", context="a run given without a config")
        if (options or study_options) and not _expanded_from_a_validated_study:
            from fastmdxplora.config.loader import validate_config

            validate_config({"systems": [{"system": self.system}],
                             **dict(study_options or {}), **dict(options or {})},
                            require_systems=True)

        # Phase selection (the batch layer passes the config's include/exclude)
        self._config_include: list[str] | None = include
        # This object's one `explore()` is the whole of a run of a study
        # (`batch.explorer._execute_run`): nothing of the run follows it.
        self._is_a_run_whole = False
        self._config_exclude: list[str] | None = exclude

        from fastmdxplora.naming import default_output_name, system_of

        self.output_dir: Path | None = (
            Path(output_dir) if output_dir
            else Path(default_output_name(system_of(
                {"systems": [{"id": self._system_id, "system": self.system}]})))
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)
        # Which process this study is, so a GUI opened on the folder can adopt
        # the run: show it as running and stop it if asked. Written as the run
        # begins and removed as it ends (`_its_process_recorded_while_it_runs`),
        # not as the study is made: a study made and not run, a record
        # standing, was taken by a GUI in this process for a run going, and
        # its Stop signalled this process. A crash leaves it, and an adopter
        # checks the process is alive and is this run before believing it.

        self.options: dict[str, dict[str, Any]] = options or {}
        # Study-level settings (`agent`, `agent_model`), which describe the
        # config as a whole rather than a phase. The batch layer passes them
        # down from the config; a direct `system=` study has none.
        self.study_options: dict[str, Any] = dict(study_options or {})
        # Called as the last phase's work is done, before anything says so.
        self._once_done: Callable[[], None] | None = None
        self.verbose: bool = bool(verbose)

        # Per-phase output subdirectories (created lazily by each phase)
        self._phase_dirs: dict[str, Path] = {
            phase: self.output_dir / phase for phase in PHASES
        }

        # Record of phase executions in this session
        self.results: list[PhaseResult] = []

        self._configure_logging()
        self._presenter = self._configure_presenter()
        self._banner_said: dict[str, dict[str, Any]] | None = None

        # The banner already shows system/output to the user; this log
        # is for the file/audit trail and verbose console only.
        logger.debug(
            "FastMDXplora initialized: system=%s output=%s", self.system, self.output_dir
        )

    # ------------------------------------------------------------------
    # Orchestration entry point
    # ------------------------------------------------------------------
    @_logging_to_its_folder
    @_its_process_recorded_while_it_runs
    def explore(
        self,
        *,
        include_phase: list[str] | None = None,
        exclude_phase: list[str] | None = None,
        options: dict[str, dict[str, Any]] | None = None,
        report: bool = True,
        dry_run: bool = False,
        force: bool = False,
        include: list[str] | None = None,
        exclude: list[str] | None = None,
        rerun_windows: list[int] | None = None,
        check: bool = False,
        keep_previous: bool = False,
    ) -> list[RunResult]:
        """Run the full pipeline, end to end.

        Parameters
        ----------
        include : list of str, optional
            Phases to run (subset of {"setup", "simulation", "analysis", "report"}).
            If omitted, all phases run.
        exclude : list of str, optional
            Phases to skip. Mutually exclusive with ``include``.
        options : dict, optional
            Per-phase option overrides applied on top of the orchestrator's
            ``options`` attribute, for a study given as ``system``.
        report : bool, default True
            Convenience flag. If False, skip the report phase even when
            ``include``/``exclude`` would otherwise enable it.
        dry_run : bool, default False
            If True, print the plan — every run, its system, swept values,
            output directory, and the phases that would execute — and
            return without running anything.
        rerun_windows : list of int, optional
            For an umbrella study that has run: the windows to run again, in
            place, with whatever the config now gives them (a stiffer
            spring, a longer run). Every other window is kept, and the free
            energy is recombined from the whole set. The earlier runs of the
            windows named are moved to ``superseded/``.
        force : bool, default False
            Run phases whose output the folder already holds: that output,
            and the output of any phase after it this run does not do again
            (it was written from what is being replaced), is removed first.
            Without it such a run is refused.
        keep_previous : bool, default False
            As ``force``, keeping what is replaced in the study's
            ``previous/<phase>`` (one copy of each, in place of the one kept
            before) rather than removing it: ``--rerun``.
        check : bool, default False
            Raise :class:`~fastmdxplora.refusals.StudyFailed` if any run
            failed, rather than returning the failure in the results. The
            study still runs to where it would have stopped, and its records
            are written; the exception carries the results as ``results``.

        Returns
        -------
        list[RunResult]
            One :class:`RunResult` per run, always. A single study is a
            list of one; a sweep is a list of many. Each ``RunResult``
            carries its per-phase :class:`PhaseResult` list in ``.phases``.

        Notes
        -----
        When ``include`` / ``exclude`` are omitted here but were set in a
        config file passed to the constructor, the config-file values are
        used. Explicit arguments to this method always win.
        """
        if check:
            # The same call, then the same results looked at: every path
            # below returns, and this is the one place they all come back to.
            results = self.explore(
                include_phase=include_phase, exclude_phase=exclude_phase,
                options=options, report=report, dry_run=dry_run, force=force,
                include=include, exclude=exclude, rerun_windows=rerun_windows,
                keep_previous=keep_previous)
            failure = StudyFailed.from_results(results)
            if failure is not None:
                raise failure
            return results
        include, exclude = _phase_selection(
            include_phase, exclude_phase, include, exclude)
        force = bool(force or keep_previous)
        # This call's results, and only this call's. `self.results` was set
        # in __init__ and appended to here, so a second explore() on the same
        # object inherited the first one's phase records -- and since the
        # returned status is "error if any result is an error", a retry after
        # a failed setup came back as an error with everything succeeding.
        # The manifest survived it (the writer de-duplicates by phase name),
        # so the wrong answer reached only the Python API's return value,
        # which is the API's only signal. Retrying on the same object is the
        # obvious idiom for an interface the README advertises as
        # `FastMDXplora(config="study.yml").explore()`.
        self.results = []

        # Config-driven runs (one system or many) go through the batch
        # machinery internally. The user always sees the same FastMDXplora
        # interface; the batch layer is an implementation detail.
        if self._config_path is not None or self._config_data is not None:
            _refuse_beside_a_config(self.options, "options")
            _refuse_beside_a_config(self.study_options, "study_options")
            _refuse_beside_a_config(options, "options")
            if include is None and exclude is None:
                # Those the study was made with, as documented, over the file's.
                include, exclude = self._config_include, self._config_exclude
            unknown = sorted({str(one) for one in (*(include or ()), *(exclude or ()))}
                             - set(PHASES))
            if unknown:
                # As the file's are: planned as no phase at all, it ran none.
                raise StudyError(f"Unknown phase(s): {unknown}. Valid: {PHASES}",
                                 code="config.phase.unknown")
            return self._explore_config(
                include=include, exclude=exclude, report=report, dry_run=dry_run,
                force=force, rerun_windows=rerun_windows, keep_previous=keep_previous,
            )
        if rerun_windows:
            raise StudyError(
                "`rerun_windows` names umbrella windows, and a study of one "
                "system given without a config has none.",
                code="config.option.inapplicable")

        # Config-file phase selection is the fallback when this call omits it.
        if include is None and exclude is None:
            include = self._config_include
            exclude = self._config_exclude

        plan = self._build_plan(include=include, exclude=exclude, want_report=report)
        # Checked before anything reads them, and before the dry run, which is
        # how a study is checked without running it.
        self._say_the_banner(self._merge_options(options), plan)
        prepared = self._prepared_system_named(options)
        if prepared is not None and "setup" in plan:
            # The simulation reads the named system whatever setup does, so
            # preparing here solvates a box nothing simulates -- and its
            # record, the one beside this run, describes a different set of
            # atoms from the ones simulated. Every run of a replica sweep did
            # this, each with its own unused box.
            plan.remove("setup")
            logger.info(
                "Preparing nothing: `setup_from` names %s, and this run "
                "simulates that system. A second preparation would solvate "
                "a box that is never simulated.", prepared)

        if not self._expanded_from_a_validated_study:
            self._refuse_a_ligand_not_there(self._merge_options(options), plan)
        # Dry run: report the plan and return without executing.
        if dry_run:
            self._print_dry_run_single(plan)
            return [RunResult(
                run_id="s1", system=self.system, status="planned",
                output_dir=self.output_dir, phases=[],
            )]

        if not dry_run:
            from fastmdxplora.batch.explorer import refuse_while_part_cleared

            refuse_while_part_cleared(Path(self.output_dir), plan)
            self._refuse_with_nothing_to_analyse(plan, options)
            if not self._expanded_from_a_validated_study:
                from fastmdxplora.config.before_run import refuse_another_s_trajectory

                refuse_another_s_trajectory(
                    {**self._merge_options(options), "output": str(self.output_dir)}, phases=plan)
            self._refuse_to_overwrite(plan, force=force)
            if force:
                from fastmdxplora.simulation.resume import _still_running

                # Not while a run of the study is going: its phase would be
                # moved from under it, or the stale ones written again after.
                if _still_running(Path(self.output_dir)):
                    raise StudyError(
                        f"{self.output_dir} is still running. Run its phases "
                        "again once it has stopped.",
                        code="environment.workspace.run_going")

        self._run_the_plan(plan, self._merge_options(options), prepared=prepared, include=include,
                           exclude=exclude, force=force, keep_previous=keep_previous)

        # Wrap the phase results into a single RunResult (a study of one).
        status = "error" if any(r.status == "error" for r in self.results) else "ok"
        return [RunResult(
            run_id="s1",
            system=self.system,
            status=status,
            output_dir=self.output_dir,
            phases=list(self.results),
        )]

    def _run_the_plan(self, plan: list[str], merged_options: dict[str, dict[str, Any]], *,
                      prepared: Path | None, include: list[str] | None,
                      exclude: list[str] | None, force: bool = False,
                      keep_previous: bool = False) -> None:
        """Run ``plan``, with the records of a study around it: its Config and
        Manifest, its live record, and its page as it ended. ``explore()``'s,
        and one phase's run alone."""
        self._derived = (_fill_setup_temperature(merged_options)
                         if "setup" in plan else {})

        # Remember the resolved phase selection + merged options so the
        # resolved_config.yml dump reflects what *actually* ran (including
        # any per-call overrides), not just the construction-time config.
        self._resolved_include = include
        self._resolved_exclude = exclude
        # Some of a study's phases, over others it holds: the study is still
        # the whole it recorded, and its record says every phase of it
        # (written as `[analysis, report]`, it read as a trajectory analysed,
        # and reproduced only the analysis).
        self._recorded_phases = self._recorded_phase_selection(plan)
        self._resolved_options = {
            p: opts for p, opts in merged_options.items() if opts
        }
        # Written now, before the first phase, and again at the end. A run
        # in progress or one that was stopped had no resolved_config.yml,
        # because it was written only after the loop: the one record of
        # what a study was became available only once it was over, and a
        # question about a running study's settings had nothing to read.
        # What was decided is known here; writing it here is the record.
        # A setup that `setup_from` stands in for is not this study's to keep.
        self._planned = [*(["setup"] if prepared is not None and "simulation" in plan else []),
                         *plan]
        from fastmdxplora.batch.explorer import CLEARING

        marker = Path(self.output_dir) / CLEARING
        if force:
            # What the plan writes, and what it leaves stale after it,
            # cleared before the first phase: a phase written over in
            # place kept the files a run before made and this one did
            # not (an analysis left out stayed beside the new ones), and
            # a report from the analyses before stayed beside new ones.
            self._make_way_as_asked(marker, plan, keep=keep_previous)
        dashboard_writer = self._dashboard_writer(merged_options, plan)
        if dashboard_writer is not None and not dashboard_writer.phases_only:
            self._initialize_dashboard_timeline(dashboard_writer, plan)
        if self._write_resolved_config():
            # Cleared, and its record says what it now runs.
            marker.unlink(missing_ok=True)

        # Plan goes to file/audit; the presenter shows headers visually.
        logger.debug("Plan: %s", " -> ".join(plan))

        if prepared is not None and "simulation" in plan and not _same_directory(
                prepared, self.output_dir / "setup"):
            # Recorded as this run's setup, so the manifest names the system
            # that was simulated and readers of the setup record can find it.
            # Only where this run simulates it: a report or an analysis
            # written again was recorded as a setup skipped, at its time.
            now = datetime.now(timezone.utc).isoformat()
            self.results.append(PhaseResult(
                name="setup", status="skipped", output_dir=prepared,
                started_at=now, finished_at=now,
                message=(f"Not run here: the system simulated was prepared "
                         f"in {prepared}, which `setup_from` names."),
                taken_from=str(prepared),
            ))

        # Before the expensive part, not after. The setup phase says these
        # things too, and by then the person who would have changed
        # something has walked away -- on a cluster, gone home. Said here
        # they are still choices; a study analysed or reported again has none
        # left, and was told at every command.
        if {"setup", "simulation"} & set(plan):
            self._say_what_is_worth_knowing(merged_options)
        from contextlib import ExitStack

        from fastmdxplora.simulation.runner import writing_how_it_ended

        with ExitStack() as ending:
            def over() -> None:
                """A stop from here is of nothing left to run: once how it
                ended is written. From the last phase's own end, or the one
                that failed: heard between "report complete" and the
                Manifest, a stop left the finished run with none."""
                nonlocal its_end
                if not its_end:
                    ending.enter_context(
                        writing_how_it_ended(its_run_is_over=self._is_a_run_whole))
                    its_end = True

            its_end = False
            for phase in plan:
                self._mark_dashboard_phase_start(
                    dashboard_writer, phase, merged_options.get(phase, {})
                )
                self._presenter.phase_start(phase)
                last = phase == plan[-1]
                self._once_done = over if last else None
                try:
                    result = self._run_phase(phase, merged_options.get(phase, {}))
                finally:
                    self._once_done = None
                if last or result.status == "error":
                    over()
                self.results.append(result)
                self._presenter.phase_end(phase, **_how_it_ended(result))
                self._mark_dashboard_phase_end(dashboard_writer, phase, result,
                                               merged_options.get(phase, {}))
                if result.status == "error":
                    logger.error("Phase '%s' failed: %s", phase, result.message)
                    break
            over()
            if dashboard_writer is not None:
                failed = next((item for item in self.results if item.status == "error"), None)
                # A stop is not a failure: the page says where it stopped and
                # offers to carry it on, as the study's records do.
                ended = ("stopped" if _was_a_stop(failed) else "failed") if failed else "completed"
                dashboard_writer.write_status(
                    status=ended,
                    latest_error=failed.message if failed else None,
                )
                dashboard_writer.event(
                    {"stopped": "FastMDXplora exploration stopped",
                     "failed": "FastMDXplora exploration failed"}.get(
                        ended, "FastMDXplora exploration completed"),
                    level="error" if ended == "failed" else "info",
                )

            self._write_how_it_ended()
        self._presenter.done()

    def _write_how_it_ended(self) -> None:
        self._write_manifest()
        self._write_resolved_config()
        # Only now can the bundle hold them. It is built during the report
        # phase, and these two are written once every phase has finished, so
        # the archive went out with the outputs and without the record of what
        # produced them or the file that reproduces it -- a recipient got 13 MB
        # of results and no way to trace them. The bundle is refreshed rather
        # than rebuilt: everything else in it is already correct.
        # With them the dashboard, which said the run was going: it is
        # written in the report phase, and how the run ended is known only now.
        from fastmdxplora.gui.dashboard_ended import say_how_it_ended

        if not say_how_it_ended(self.output_dir):
            self._add_run_record_to_bundle()

    def _print_dry_run_single(self, plan: list[str]) -> None:
        """Print the plan for a single study without running it."""
        print("\nFastMDXplora dry run (no execution)")
        print("=" * 40)
        print(f"  system:  {self.system}")
        print(f"  output:  {self.output_dir}")
        print(f"  phases:  {' → '.join(plan) if plan else '(none)'}")

    def _explore_config(
        self,
        *,
        include: list[str] | None,
        exclude: list[str] | None,
        report: bool,
        dry_run: bool = False,
        force: bool = False,
        rerun_windows: list[int] | None = None,
        keep_previous: bool = False,
    ) -> list[RunResult]:
        """Run a config-driven study through the internal batch machinery.

        Handles one system or many identically. Exposed to the user only as
        ``FastMDXplora(config=...).explore()``; the batch layer underneath
        is private.
        """
        from fastmdxplora.batch import BatchExplorer
        from fastmdxplora.simulation.resume import study_to_continue

        if self._config_data is not None:
            config = self._config_data
        else:
            from fastmdxplora.config import load_config_file

            config = load_config_file(self._config_path)
            from fastmdxplora.config.before_run import phases_planned
            from fastmdxplora.config.recorded import RECORDED, drop_what_no_run_used

            # A study's own record, given back as a Config: run again, as the
            # command line runs it.
            planned = phases_planned(
                {"include_phase": include} if include is not None else
                {"exclude_phase": exclude} if exclude is not None else config)
            if Path(self._config_path).name == RECORDED and drop_what_no_run_used(
                    config, Path(self._config_path).parent,
                    carrying_on="simulation" in planned,
                    analysing="analysis" in planned):
                self._config_data = config
        continued = study_to_continue(config)
        if continued is not None:
            # Phases chosen here are said unused, as those in the file are.
            chosen = {name: phases for name, phases in (
                ("include_phase", include), ("exclude_phase", exclude)) if phases is not None}
            if chosen:
                config = {k: v for k, v in config.items()
                          if k not in ("include_phase", "exclude_phase")}
            return self._continue_study(continued, {**config, **chosen}, dry_run=dry_run)

        # The record of a study, fed back, names that study's trajectory: this
        # one analyses its own. Any other beside a simulation is refused.
        from fastmdxplora.config.before_run import (
            phases_planned,
            refuse_a_ligand_file_not_there,
            refuse_a_pull_for_nothing,
            refuse_another_s_trajectory,
        )
        from fastmdxplora.config.recorded import (
            leave_what_it_will_simulate,
            read_the_study_it_records,
        )

        planned = phases_planned(
            {"include_phase": include} if include is not None else
            {"exclude_phase": exclude} if exclude is not None else config)
        config = dict(config)
        before = config.get("analysis")
        dropped = leave_what_it_will_simulate(config, source=self._config_path, phases=planned)
        read_the_study_it_records(config, source=self._config_path, phases=planned)
        if dropped or config.get("analysis") is not before:
            self._config_data = config
        refuse_another_s_trajectory(config, phases=planned)
        refuse_a_pull_for_nothing(config, output=self._deferred_output_dir, phases=planned,
                                  again=force and not rerun_windows)
        refuse_a_ligand_file_not_there(
            {**config, "include_phase": planned, "exclude_phase": None}, Path.cwd())

        batch = BatchExplorer(
            config=self._config_path,
            config_data=self._config_data,
            output_dir=self._deferred_output_dir,
            verbose=self._deferred_verbose,
            force=force,
            **({"rerun_windows": rerun_windows} if rerun_windows else {}),
            **({"keep_previous": True} if keep_previous else {}),
            # The phases this call asks for, where it names them: a stopping
            # rule is judged by these, not by the file's.
            **({"include_phase": include, "exclude_phase": exclude}
               if include is not None or exclude is not None else {}),
        )
        # explore()-level phase overrides win over the config file.
        if include is not None:
            batch._raw["include_phase"] = include
            batch._raw["exclude_phase"] = None
        elif exclude is not None:
            batch._raw["exclude_phase"] = exclude
            batch._raw["include_phase"] = None
        if not report:
            existing = batch._raw.get("exclude_phase") or []
            if "report" not in existing and not batch._raw.get("include_phase"):
                batch._raw["exclude_phase"] = [*existing, "report"]

        if dry_run:
            run_results = batch.dry_run()
            self.output_dir = batch.output_dir
            self.results = run_results
            return run_results

        run_results = batch.run()
        # Surface the resolved output location for callers that read it.
        self.output_dir = batch.output_dir
        self.results = run_results
        return run_results

    def _continue_study(self, study: Path, config: dict[str, Any], *,
                        dry_run: bool = False) -> list[RunResult]:
        """Extend a study in place: its next segment, the join, and the
        analyses and report over the whole, as ``fastmdx explore`` does.

        `simulation.resume_from` naming a study was continued only by the
        command line. From Python the same config reached the batch layer,
        which read the study directory as a checkpoint to start a new,
        separate run from, or refused it for naming no system. The lengths
        mean what they mean there: `duration_ns` the total production the
        study should end with, `extra_ns` an amount more.
        """
        from fastmdxplora.simulation.extending import (
            extend_as_configured,
            extension_as_configured_said,
        )

        root = study.resolve()
        self.output_dir = root
        manifest = {}
        try:
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        system = str(manifest.get("system") or root.name)
        if dry_run:
            possible, said = extension_as_configured_said(study, config)
            result = RunResult(
                run_id="s1", system=system, output_dir=root,
                status="planned" if possible else "error", message=said)
            self.results = [result]
            return self.results
        answer = extend_as_configured(study, config)
        if not answer.get("ok"):
            result = RunResult(run_id="s1", system=system, status="error",
                               output_dir=root, message=str(answer.get("error")),
                               error_type=str(answer.get("stage") or "") or None)
        else:
            joined = answer.get("joined") or {}
            said = (f"Ran {Path(answer['segment']).name} and joined segments "
                    f"{joined.get('segments') or '?'}.")
            if answer.get("analysed"):
                said += f" Analyses and report rerun over {answer['trajectory']}."
            if answer.get("free_energy_owed"):
                said += " " + answer["free_energy_owed"]
            result = RunResult(run_id="s1", system=system, status="ok",
                               output_dir=root, message=said,
                               phases=_phases_recorded_in(root))
        self.results = [result]
        return self.results

    # Convenience: per-phase entry points (also called by the CLI)
    @_logging_to_its_folder
    @_its_process_recorded_while_it_runs
    def setup(self, **kwargs: Unpack[SetupSettings]) -> PhaseResult:
        """Run only the setup phase."""
        return self._run_alone("setup", kwargs)

    @_logging_to_its_folder
    @_its_process_recorded_while_it_runs
    def simulate(self, **kwargs: Unpack[SimulateSettings]) -> PhaseResult:
        """Run only the simulation phase."""
        return self._run_alone("simulation", kwargs)

    @_logging_to_its_folder
    @_its_process_recorded_while_it_runs
    def analyze(self, **kwargs: Unpack[AnalyzeSettings]) -> PhaseResult:
        """Run only the analysis phase."""
        return self._run_alone("analysis", kwargs)

    @_logging_to_its_folder
    @_its_process_recorded_while_it_runs
    def report(self, **kwargs: Unpack[ReportSettings]) -> PhaseResult:
        """Run only the report phase."""
        return self._run_alone("report", kwargs)

    def _run_alone(self, phase: str, given: dict[str, Any]) -> PhaseResult:
        """One phase, as the study it makes with those run before it. It wrote
        no Manifest, no Config and no end in the live record: the study read
        "Running" for good, had nothing to run it again from, and one stopped
        in `simulate()` and then analysed could not be resumed."""
        from fastmdxplora.batch.explorer import refuse_while_part_cleared
        from fastmdxplora.config.before_run import refuse_another_s_trajectory
        from fastmdxplora.replaced import make_way, no_longer_said_done
        from fastmdxplora.simulation.resume import _still_running as _still_running_here

        merged = self._validated(phase, given)
        refuse_while_part_cleared(Path(self.output_dir), [phase])
        # As explore() refuses them, before anything there is moved.
        self._refuse_with_nothing_to_analyse([phase], {phase: dict(given)})
        if phase == "simulation":
            refuse_another_s_trajectory({**merged, "output": str(self.output_dir)},
                                        phases=["simulation", "analysis"])
        prepared = (self._prepared_system_named({phase: dict(given)})
                    if phase == "simulation" else None)
        out = Path(self.output_dir)
        # Prepared or simulated again, the study's later phases are of what is
        # replaced, and stood as its own: saved with it in previous/, as
        # `--rerun` does. An analysis is added to in place; its report is not
        # of it any more.
        # What it is given to read from there (its own checkpoint, its own
        # structure) is not moved from under it.
        again = phase in ("setup", "simulation") and not _reads_from(
            out, phase, [self.system, merged["setup"].get("ligand")] if phase == "setup"
            else [merged["simulation"].get("resume_from")])
        if again and _still_running_here(out):
            raise StudyError(f"{out} is still running. Run its phases again once it has "
                             "stopped.", code="environment.workspace.run_going")
        if not again:
            for stale in PHASES[PHASES.index(phase):]:
                if stale == phase or phase != "analysis":
                    no_longer_said_done(out, stale)
            if phase == "analysis":
                make_way(out, ["report"], keep=True, say=self._presenter.info)
        # An attempt that made nothing does not take the place of what the one
        # before it saved: tried twice, the good trajectory was gone.
        keep = again and not _an_attempt_that_made_nothing(out, phase)
        self.results = []
        self._run_the_plan([phase], merged, prepared=prepared, include=[phase], exclude=None,
                           force=again, keep_previous=keep)
        return next(one for one in self.results if one.name == phase)

    def _validated(self, phase: str, settings: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """The settings one phase run alone takes, with the study's for the
        others: the call's over those the study was given, as ``explore()``
        merges them, through the validator.

        Running one phase -- ``simulate(temperature_K=...)`` here, ``fastmdx
        simulate`` on the command line -- passed its settings straight to
        the phase. A misspelled ``duraton_ns`` and a temperature of -50 K
        were both taken, where a configuration holding them is refused. And
        the study's own ``options`` were left out without a word:
        ``FastMDXplora(system, options={"simulation": {"temperature_K":
        310}}).simulate()`` ran the default million steps at 300 K.
        """
        if self.system is None:
            raise StudyError(
                "One phase at a time is for a study given as `system=`. Run one of a Config's "
                f"with explore(include_phase=[{phase!r}]).",
                code="config.option.inapplicable")
        merged = self._merge_options({phase: dict(settings)})
        if phase == "setup":
            self._refuse_a_ligand_not_there({"setup": merged["setup"]}, ["setup"])
        # Of this phase, with what it runs with: nothing else runs in it.
        self._say_the_banner({phase: merged[phase]}, [phase])
        return merged

    def _refuse_a_ligand_not_there(self, settings: dict[str, Any], plan: list[str]) -> None:
        """Refuse a ligand's file that is not there, as the command line does
        before it writes anything."""
        from fastmdxplora.config.before_run import refuse_a_ligand_file_not_there

        refuse_a_ligand_file_not_there(
            {**settings, "systems": [{"system": str(self.system)}], "include_phase": list(plan)},
            Path.cwd())

    def compare(self, *, output_dir: str | os.PathLike | None = None) -> Path | None:
        """(Re)build the cross-run comparison report for a multi-run study.

        A multi-run ``explore()`` builds this automatically; call this to
        regenerate it — for example after re-running some of the runs, or
        to produce it for a batch that finished earlier.

        Parameters
        ----------
        output_dir : str | os.PathLike, optional
            The batch output directory to read (the one containing
            ``batch_manifest.json``). Defaults to this object's
            ``output_dir`` — i.e. the study it just ran.

        Returns
        -------
        Path or None
            The ``comparison/`` directory, or None if there was nothing to
            compare (fewer than two successful runs, or no analysis
            outputs were found).
        """
        from fastmdxplora.batch.compare import build_comparison_report

        target = Path(output_dir) if output_dir is not None else getattr(
            self, "output_dir", None
        )
        if target is None:
            raise StudyError(
                "compare() needs an output directory — pass output_dir=, or "
                "call it after explore() so the run's output is known."
            , code="config.option.missing_companion")
        return build_comparison_report(target)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _dashboard_writer(
        self,
        merged_options: dict[str, dict[str, Any]] | None = None,
        plan: list[str] | None = None,
    ):
        """Return the project-level telemetry writer when a dashboard is active."""

        simulation_options = (
            merged_options or self.options
        ).get("simulation", {})

        dashboard_active = (
            os.getenv("FASTMDX_DASHBOARD_ACTIVE") == "1"
        )
        dashboard_output = os.getenv("FASTMDX_DASHBOARD_OUTPUT")

        dashboard_matches_run = False

        if dashboard_active and dashboard_output:
            try:
                dashboard_matches_run = (
                    Path(dashboard_output).expanduser().resolve()
                    == self.output_dir.expanduser().resolve()
                )
            except (OSError, RuntimeError):
                dashboard_matches_run = False

        # Resolved the way the simulation runner resolves it, through the
        # schema, rather than by reading the config dict directly. Merged
        # options carry only what a config states, so a run leaving
        # `live_telemetry` at its default got telemetry from the runner and no
        # project-level writer here -- and this writer is the only thing that
        # marks the setup phase, marks analysis and report, and records that
        # the run finished. Without it a completed run described itself as
        # running with stale telemetry, and Setup never lit on the timeline.
        from fastmdxplora.config.schema import PHASE_SCHEMAS

        field = PHASE_SCHEMAS.get("simulation", {}).get("live_telemetry")
        default = bool(getattr(field, "default", False))
        # Telemetry lives under `simulation/`, so a run that does not
        # simulate should not create that folder or claim to have recorded
        # anything. An analysis-only run watched from the browser still gets a
        # writer, because then somebody is reading it.
        simulates = plan is None or "simulation" in plan
        active = bool(
            (simulation_options.get("live_telemetry", default) and simulates)
            or dashboard_matches_run
        )

        if not active:
            return None
        # Analysed or reported again: the record is the simulation's, and
        # writing this run's phases into it called every stage before them
        # skipped, its time the hours since the run began and its date
        # today's. Only the phases run now are marked in it.
        phases_only = not simulates and _a_simulation_recorded(self.output_dir)

        try:
            from fastmdxplora.gui.telemetry import TelemetryWriter

            return TelemetryWriter(
                self.output_dir / "simulation",
                enabled=True,
                phases_only=phases_only,
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug(
                "Could not initialize dashboard phase telemetry: %s",
                exc,
            )
            return None

    @staticmethod
    def _initialize_dashboard_timeline(
        writer: Any,
        plan: list[str],
    ) -> None:
        states = {
            "setup": "waiting" if "setup" in plan else "skipped",
            "minimization": (
                "waiting" if "simulation" in plan else "skipped"
            ),
            "nvt": "waiting" if "simulation" in plan else "skipped",
            "npt": "waiting" if "simulation" in plan else "skipped",
            "production": (
                "waiting" if "simulation" in plan else "skipped"
            ),
            "analysis": "waiting" if "analysis" in plan else "skipped",
            "report": "waiting" if "report" in plan else "skipped",
        }

        writer.write_status(
            stage=plan[0] if plan else "completed",
            status="running" if plan else "completed",
            stage_states=states,
        )
        writer.event("Workflow timeline initialized")

    @staticmethod
    def _mark_dashboard_phase_start(
        writer: Any,
        phase: str,
        options: dict[str, Any],
    ) -> None:
        if writer is None:
            return

        if phase == "simulation":
            # The first stage the run takes: a piece carried on from a
            # checkpoint neither minimises nor equilibrates, and was marked
            # in NVT, where its record then ended.
            first_stage = "production"
            if options.get("minimize", True):
                first_stage = "minimization"
            elif options.get("nvt_steps") != 0:
                first_stage = "nvt"
            elif options.get("npt_steps") != 0:
                first_stage = "npt"
            writer.mark_stage(
                first_stage,
                "current",
                status="running",
            )
        else:
            writer.mark_stage(
                phase,
                "current",
                status="running",
            )

        writer.event(f"{phase.title()} phase started")

    @staticmethod
    def _mark_dashboard_phase_end(
        writer: Any,
        phase: str,
        result: PhaseResult,
        options: dict[str, Any] | None = None,
    ) -> None:
        if writer is None:
            return

        if result.status == "ok":
            state = "completed"
        elif result.status == "skipped":
            state = "skipped"
        else:
            state = "failed"

        if _was_a_stop(result):
            # Where it stopped stays the stage it was in, so the page shows
            # how far it got; nothing after it failed.
            writer.write_status(status="stopped", latest_error=result.message)
            writer.event(f"{phase.title()} phase stopped", level="warning")
            return

        if phase == "simulation":
            from fastmdxplora.gui.telemetry import read_status

            status = read_status(writer.root.parent)
            stages = (
                status.get("stage_states")
                if isinstance(status, dict)
                else {}
            )
            stages = stages if isinstance(stages, dict) else {}
            stepped = ("minimization", "nvt", "npt", "production")
            said = {name: str(stages.get(name, "waiting")).lower() for name in stepped}
            going = [name for name in stepped if said[name] == "current"]
            if state == "failed" and not going and "failed" not in said.values():
                # Failed before any stage began: where it failed is the
                # first stage it was to take.
                going = [name for name in stepped if said[name] == "waiting"][:1]
            # Only the stage it was in ends as the phase did, and the record
            # stays on it. A stage it was not to take was not completed (a
            # piece carried on from a checkpoint read "NVT" when it ended),
            # and one it never reached did not fail (a run that blew up in
            # NVT read "Production failed").
            options = options if isinstance(options, dict) else {}
            # How long each equilibration stage runs; zero steps is a stage
            # not taken (unset is its default length). Nothing here asks
            # which ensemble production runs in.
            stage_steps = {"nvt": options.get("nvt_steps"), "npt": options.get("npt_steps")}
            not_taken = {name for name, steps in stage_steps.items() if steps == 0}
            if options.get("minimize", True) is False:
                not_taken.add("minimization")
            for name in going:
                writer.mark_stage(
                    name,
                    state,
                    status="failed" if state == "failed" else "running",
                    **({"latest_error": result.message}
                       if state == "failed" and not status.get("latest_error") else {}),
                )
            if state == "completed":
                never = [name for name in stepped if said[name] == "waiting"
                         and name not in going]
                if never:
                    # A run without live telemetry marks no stage of its
                    # own: what it was to take, it took.
                    now = read_status(writer.root.parent).get("stage_states")
                    merged = dict(now) if isinstance(now, dict) else dict(stages)
                    merged.update({name: "skipped" if name in not_taken else "completed"
                                   for name in never})
                    writer.write_status(stage_states=merged)
        else:
            writer.mark_stage(
                phase,
                state,
                status=(
                    "failed"
                    if state == "failed"
                    else "running"
                ),
                latest_error=(
                    result.message
                    if state == "failed"
                    else None
                ),
            )

        writer.event(
            f"{phase.title()} phase {state}",
            level="error" if state == "failed" else "info",
        )
        
    def _build_plan(
        self,
        *,
        include: list[str] | None,
        exclude: list[str] | None,
        want_report: bool,
    ) -> list[str]:
        if include is not None and exclude is not None:
            raise StudyError("Specify either `include` or `exclude`, not both.", code="config.option.conflicting")

        if include is not None:
            unknown = set(include) - set(PHASES)
            if unknown:
                raise StudyError(f"Unknown phase(s): {sorted(unknown)}. Valid: {PHASES}", code="config.phase.unknown")
            plan = [p for p in PHASES if p in include]
        elif exclude is not None:
            unknown = set(exclude) - set(PHASES)
            if unknown:
                raise StudyError(f"Unknown phase(s): {sorted(unknown)}. Valid: {PHASES}", code="config.phase.unknown")
            plan = [p for p in PHASES if p not in exclude]
        else:
            plan = list(PHASES)

        if not want_report and "report" in plan:
            plan.remove("report")

        return plan

    def _prepared_system_named(
        self, override: dict[str, dict[str, Any]] | None
    ) -> Path | None:
        """The prepared system `setup_from` names for this run, if one is there.

        Resolved as the simulation phase resolves it, so the system found
        here is the one that will be simulated. None where the setting is
        unset or names no prepared system: then setup runs as asked, and the
        simulation phase refuses a name that points at nothing, as before.
        """
        from fastmdxplora.config.loader import over

        simulation = over("simulation", self.options.get("simulation"),
                          (override or {}).get("simulation"))
        named = simulation.get("setup_from") or simulation.get("prepared_from")
        if not named:
            return None
        from fastmdxplora.simulation.pipeline import (
            _a_prepared_system_sits_in,
            _where_the_system_was_prepared,
        )

        where, _ = _where_the_system_was_prepared(self, named)
        return where if _a_prepared_system_sits_in(where) else None

    def _refuse_to_overwrite(self, plan: list[str], *, force: bool) -> None:
        """Stop a second run from writing over the first one's output.

        Nothing prevented it. A run started into a directory that already held
        one overwrote the science files as it produced them, appended to the
        metrics CSV and the event log, and merged its status forward from the
        previous run's -- so the page showed one run's platform and step count
        against another's charts, with the two traces drawn as one.

        Only the phases this run will produce are checked, so the phase-by-
        phase workflow still works: `analyze` into a directory holding a
        finished `simulation` is exactly the intended use.
        """
        if force:
            return
        # One construction path defers the output directory; nothing has been
        # written yet in that case, so there is nothing to refuse over.
        if getattr(self, "output_dir", None) is None:
            return
        occupied = [
            phase
            for phase in plan
            if (self.output_dir / phase).is_dir()
            and any((self.output_dir / phase).iterdir())
        ]
        if not occupied:
            return
        raise OutputExistsError(
            f"{self.output_dir} already holds output from "
            f"{', '.join(occupied)}. Choose another --output directory, "
            f"delete this one, or pass --force-overwrite to overwrite it "
            f"(--rerun keeps what it replaces in previous/)."
        , code="environment.path.exists")

    def _say_the_banner(self, options: dict[str, dict[str, Any]], phases: list[str]) -> None:
        """The opening banner, as a run of ``phases`` begins, once for the same: with
        the settings that run will use, those given to the call included. Said
        as the object was made, a call's own (`explore(options=...)`) came
        after it, and it named pH 7.4 and 300 K of a run at pH 3.5 and 290 K."""
        said = {phase: dict(options.get(phase) or {}) for phase in phases}
        if self._banner_said == said:
            return
        self._banner_said = said
        from fastmdxplora import __version__

        # The settings this run will use, not the ones a command line
        # mentioned. The banner reconstructed them from sys.argv, so a run
        # driven by a config file showed the defaults for everything -- the
        # step counts, the timestep, the temperature -- while using the
        # config's values. A banner that reports different settings from the
        # ones in force is worse than no banner.
        simulation = dict(options.get("simulation") or {})
        # And setup's, which it read only from a config named on the command
        # line: a study given from Python announced pH 7.4 and the automatic
        # force field while it prepared at pH 7.0 with CHARMM36.
        setup = dict(options.get("setup") or {})
        self._presenter.banner(
            System=self.system,
            Output=str(self.output_dir),
            Version=__version__,
            **{key: str(value) for key, value in simulation.items()
               if isinstance(value, (int, float, str, bool))},
            **{f"setup_{key}": str(setup[key])
               for key in ("ph", "ion_concentration_M", "forcefield")
               if setup.get(key) is not None},
            # A list of files is what is simulated, whichever gave it: the
            # study, the system's own block or a flag.
            **({"setup_force_field": ", ".join(
                [files] if isinstance(files, str) else [str(one) for one in files])}
               if (files := setup.get("force_field")) else {}),
            # Its options whole: what they leave out is not looked for in
            # the config file, whose value a flag or a system may have replaced.
            of_the_run="yes",
            phases=",".join(phases),
        )

    def _merge_options(
        self, override: dict[str, dict[str, Any]] | None
    ) -> dict[str, dict[str, Any]]:
        from fastmdxplora.config.loader import over

        merged: dict[str, dict[str, Any]] = {p: dict(self.options.get(p) or {}) for p in PHASES}
        if override:
            for phase, opts in override.items():
                if phase not in PHASES:
                    raise StudyError(
                        f"Unknown phase '{phase}' in options. Valid: {PHASES}"
                    , code="config.phase.unknown")
                merged[phase] = over(phase, merged[phase], opts)
            # Settings given to explore() pass the validator, as those given
            # anywhere else do. They were merged over the constructor's
            # unchecked, so explore(options={"simulation": {"duraton_ns": 50}})
            # ran the default duration without a word.
            from fastmdxplora.config.loader import validate_config

            validate_config({"systems": [{"system": str(self.system)}],
                             **{phase: opts for phase, opts in merged.items() if opts}},
                            require_systems=True)
        return merged

    def _say_what_is_worth_knowing(self, options: dict[str, Any]) -> None:
        """Warn about what this run will do, while it can still be changed.

        Not a refusal, and nothing here stops a run: every case describes
        something that runs perfectly well and produces a result worth
        doubting. A validator answers "will this run", which is a different
        question and already answered elsewhere.

        The structure is read as text -- a couple of milliseconds, no OpenMM
        -- so this costs nothing beside a run of any length.
        """
        try:
            from fastmdxplora.advisories import advise
            from fastmdxplora.structure_info import count_structure
        except ImportError:  # pragma: no cover - a trimmed install
            return

        settings: dict[str, Any] = {}
        for phase in ("setup", "simulation"):
            block = options.get(phase)
            if isinstance(block, dict):
                settings.update(block)

        structure: dict[str, Any] = {}
        source = getattr(self, "system", None)
        if source:
            candidate = Path(str(source))
            if candidate.is_file():
                try:
                    structure = dict(count_structure(candidate))
                except Exception:  # noqa: BLE001 - a structure that will not read
                    structure = {}

        try:
            found = advise(structure, settings)
        except Exception:  # noqa: BLE001 - advice must never stop a run
            return

        for said in found:
            logger.warning("%s %s %s", said.summary, said.detail, said.remedy)

    @staticmethod
    def _phase_provenance() -> dict[str, Any]:
        """What produced a phase: version, host, and package environment."""
        import socket

        from fastmdxplora import __version__
        from fastmdxplora.provenance import environment_record

        try:
            host = socket.gethostname()
        except OSError:  # pragma: no cover - hostname is never load-bearing
            host = ""
        return {
            "version": __version__,
            "host": host,
            "environment": environment_record(),
        }

    @contextmanager
    def _marking(self, phase: str):
        """Stamp this phase's figures if nothing checked its method.

        One place rather than four, because the mark is a property of the
        phase and not of any figure inside it. The alternative -- a `mark`
        argument carried from here through `analyze.run`, the analysis
        orchestrator, each `Analysis`, and on to every `save_figure` call
        -- is five layers and ten call sites, and the parameter it would
        arrive at has been there all along with nothing passing it.

        Wrapped so a phase that cannot draw at all still runs. Matplotlib
        is an analysis dependency, and the setup phase must not start
        failing on an import it never needed.
        """
        mark = ""
        try:
            from fastmdxplora.marking import mark_for

            mark = mark_for(
                {**self.options, **getattr(self, "study_options", {})}, phase
            )
        except Exception:  # noqa: BLE001 -- a run is worth more than a stamp
            logger.debug("Could not work out the mark for phase %s.", phase)
        if not mark:
            yield
            return
        try:
            from fastmdxplora.analysis.plotting import marked_as
        except Exception:  # noqa: BLE001 -- no matplotlib, no figures
            yield
            return
        with marked_as(mark):
            yield

    def _run_phase(self, phase: str, kwargs: dict[str, Any]) -> PhaseResult:
        phase_dir = self._phase_dirs[phase]
        phase_dir.mkdir(parents=True, exist_ok=True)

        started = datetime.now(timezone.utc).isoformat()
        logger.debug("--> Phase '%s' starting (output=%s)", phase, phase_dir)
        if phase != "setup":
            from fastmdxplora.setup.left_out import warn_of_what_was_left_out

            warn_of_what_was_left_out(self.output_dir)

        try:
            run_fn = self._resolve_phase_runner(phase)
            with self._marking(phase):
                artifacts = run_fn(
                    orchestrator=self,
                    output_dir=phase_dir,
                    **kwargs,
                )
            if self._once_done is not None:
                self._once_done()
            finished = datetime.now(timezone.utc).isoformat()
            return PhaseResult(
                name=phase,
                status="ok",
                output_dir=phase_dir,
                started_at=started,
                finished_at=finished,
                message=f"Phase '{phase}' completed.",
                artifacts=list(artifacts or []),
                produced_by=self._phase_provenance(),
            )
        except (RunStopped, KeyboardInterrupt) as stopped:
            # Past every handler that would have made it something else. A
            # second Ctrl+C (or one outside production) arrives as a
            # KeyboardInterrupt and went past this too: the study wrote no
            # end, its record of its process was taken away as it exited,
            # and it read Running until a day of silence. It is the same
            # stop, recorded as one, so `fastmdx resume` carries it on.
            error = (stopped.as_error() if isinstance(stopped, RunStopped)
                     else _stopped_by_ctrl_c(
                         phase, stopped, kwargs if phase == "simulation" else None))
            return PhaseResult(
                name=phase,
                status="error",
                output_dir=phase_dir,
                started_at=started,
                finished_at=datetime.now(timezone.utc).isoformat(),
                message=str(error),
                refusal=refusal_of(error).as_dict(),
                produced_by=self._phase_provenance(),
            )
        except PhaseSkipped as skipped:
            return PhaseResult(
                name=phase,
                status="skipped",
                output_dir=phase_dir,
                started_at=started,
                finished_at=datetime.now(timezone.utc).isoformat(),
                message=skipped.reason,
                artifacts=skipped.artifacts,
                produced_by=self._phase_provenance(),
            )
        except Exception as exc:  # noqa: BLE001 -- we log and record
            finished = datetime.now(timezone.utc).isoformat()
            # The reason is reported once, by whoever is driving: the explore
            # loop below, or the per-phase command. Logging it here as well
            # produced two lines, the first of which said nothing useful.
            # The traceback stays available under --verbose.
            logger.debug("Phase '%s' raised an exception", phase, exc_info=True)
            return PhaseResult(
                name=phase,
                status="error",
                output_dir=phase_dir,
                started_at=started,
                finished_at=finished,
                message=str(exc),
                # Total by construction: an exception from a raise site that
                # has not been coded yet, or from a dependency, comes back
                # as `unclassified` carrying its own message. So the field
                # is always there and its resolution improves as the
                # migration proceeds, rather than appearing and disappearing.
                refusal=refusal_of(exc).as_dict(),
                produced_by=self._phase_provenance(),
            )

    @staticmethod
    def _resolve_phase_runner(phase: str):
        """Look up the run() entry point for a given phase.

        Each phase package exposes a ``run(orchestrator, output_dir, **kwargs)``
        callable; the orchestrator imports it lazily so that an optional
        backend (e.g. OpenMM) is only required when its phase is invoked.
        """
        if phase == "setup":
            from fastmdxplora.setup.pipeline import run

            return run
        if phase == "simulation":
            from fastmdxplora.simulation.pipeline import run

            return run
        if phase == "analysis":
            from fastmdxplora.analysis.analyze import run

            return run
        if phase == "report":
            from fastmdxplora.report import run

            return run
        raise StudyError(f"Unknown phase: {phase}", code="config.phase.unknown")

    def _add_run_record_to_bundle(self) -> None:
        """Put the manifest and the resolved config into the bundle.

        Quietly: a bundle that could not be updated is not a reason to fail a
        study that has otherwise finished, and the files themselves are on
        disk beside it either way.
        """
        import zipfile

        if not (self.output_dir / "report" / "project_bundle.zip").is_file():
            return
        from fastmdxplora.report.bundle import refresh_bundle

        try:
            refresh_bundle(self.output_dir)
        except (OSError, zipfile.BadZipFile) as exc:  # pragma: no cover
            logger.warning("Could not add the run record to the bundle: %s", exc)

    def _write_manifest(self) -> None:
        """Write a single JSON manifest summarizing this session."""
        from fastmdxplora import __citation__, __doi__, __version__

        from fastmdxplora.provenance import (
            environment_record,
            source_provenance,
        )

        manifest_path = self.output_dir / "manifest.json"
        previous: dict[str, Any] = {}
        if manifest_path.is_file():
            try:
                with manifest_path.open(encoding="utf-8") as fh:
                    loaded = json.load(fh)
                if isinstance(loaded, dict):
                    previous = loaded
            except (OSError, json.JSONDecodeError):
                # A malformed or unreadable previous manifest must not stop
                # the phase from recording its own result.
                previous = {}

        phase_records: dict[str, dict[str, Any]] = {}
        phase_order: list[str] = []
        previous_phases = previous.get("phases", [])
        if not isinstance(previous_phases, list):
            previous_phases = []
        named = {str(record.get("name")) for record in previous_phases
                 if isinstance(record, dict)} | {result.name for result in self.results}
        unsaid = _done_and_not_said(Path(self.output_dir), named)
        previous_phases = [*(one.to_dict() for one in unsaid), *previous_phases]
        for record in previous_phases:
            if not isinstance(record, dict) or not record.get("name"):
                continue
            name = str(record["name"])
            phase_records[name] = record
            if name not in phase_order:
                phase_order.append(name)
        # A phase carried over from a manifest written before phases recorded
        # `produced_by` names no version, and the top-level `version` that
        # did is about to be replaced by this session's. Re-analysing a 2.5.4
        # run under 2.5.7 then left a manifest saying 2.5.7 with nothing
        # anywhere saying the trajectory came from 2.5.4. The version that
        # wrote the manifest the phase was in is written onto it instead,
        # marked inferred: the phase was produced by that version or an
        # earlier one, which is less than a record and more than nothing.
        previous_version = previous.get("version")
        if previous_version:
            for record in phase_records.values():
                if not isinstance(record.get("produced_by"), dict) and record.get("started_at") != "":
                    record["produced_by"] = {"version": str(previous_version),
                                             "inferred": True}
        current_phases = [result.to_dict() for result in self.results]
        for record in current_phases:
            name = str(record["name"])
            if name not in phase_records:
                phase_order.append(name)
            phase_records[name] = record
        if unsaid:
            phase_order.sort(key=lambda name: PHASES.index(name) if name in PHASES else len(PHASES))

        previous_options = previous.get("options", {})
        options = dict(previous_options) if isinstance(previous_options, dict) else {}
        options.update(self.options)

        # The top-level `version`, `environment` and `source` below describe
        # the session writing this file. Once phases from earlier sessions
        # are preserved -- which is the whole point of the merge above --
        # those fields no longer describe every phase beneath them. Each
        # phase now carries its own `produced_by`, and where more than one
        # version appears the manifest says so here, so that a reader who
        # checks only the top of the file is not told a single version
        # produced the lot.
        # What earlier sessions already recorded, then the phases, then this
        # one, so a version is not lost when the phase it produced is re-run.
        versions_seen: list[str] = []
        earlier = previous.get("versions_seen")
        for version in [*(earlier if isinstance(earlier, list) else []),
                        previous_version]:
            if version and str(version) not in versions_seen:
                versions_seen.append(str(version))
        for name in phase_order:
            produced = phase_records[name].get("produced_by")
            version = (produced or {}).get("version") if isinstance(produced, dict) else None
            if version and version not in versions_seen:
                versions_seen.append(str(version))
        if __version__ not in versions_seen:
            versions_seen.append(__version__)

        manifest = {
            "tool": "FastMDXplora",
            "version": __version__,
            # Where the package was imported from a checkout, which commit.
            # The version string is written at install time, so an editable
            # install carries whatever it was when pip was last run: a real
            # study came back stamped 2.3.0 for a run using a feature 2.3.0
            # did not have. Absent for an installed copy, where the version
            # is the whole answer because the distribution was built from a
            # tag.
            "source": source_provenance(),
            # The stack that produced the numbers, not merely the one that
            # could have. Without it a result that changes between machines
            # can be demonstrated and not explained.
            "environment": environment_record(),
            "doi": __doi__,
            "citation": __citation__,
            "system": self.system,
            "output_dir": str(self.output_dir),
            "phases": [phase_records[name] for name in phase_order],
            "options": options,
        }
        # How each phase was written. Per phase rather than one summary,
        # because "partly unvalidated" tells a reader to distrust the whole
        # study, and the point of the per-phase setting is that they need
        # only distrust some of it. Omitted entirely for a study a person
        # wrote, which is most of them and every one before this existed.
        try:
            from fastmdxplora.config.agent_modes import resolve_agent_modes

            # `options` is per-phase; the study-level value sits beside it.
            # Passing only the phase blocks left `study` permanently None,
            # so a config saying `agent: assisted` at the top and nothing
            # per phase recorded no `agent` block at all -- and one that
            # also said `setup: {agent: assisted}` recorded that phase as
            # *departing* from a study value the resolver could not see.
            modes = resolve_agent_modes({**options, **self.study_options})
            # Which AI model, too: `agent_model` was kept in the resolved
            # config and not here, so the manifest said an AI model was
            # involved and not which one.
            model = self.study_options.get("agent_model")
            if modes.study is not None or modes.departures or model:
                record = (modes.as_record()
                          if modes.study is not None or modes.departures else {})
                if model:
                    record["model"] = str(model)
                manifest["agent"] = record
        except Exception:  # noqa: BLE001 - a manifest is worth writing anyway
            logger.debug("Could not record how this study was written.")
        if len(versions_seen) > 1:
            manifest["versions_seen"] = versions_seen
            manifest["version_note"] = (
                "This manifest holds phases produced by more than one "
                "version. `version` above is the session that wrote the "
                "file; each phase records its own under `produced_by`."
            )
        with manifest_path.open("w", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=2)
        logger.debug("Wrote manifest: %s", manifest_path)

    def _recorded_phase_selection(self, plan: "list[str] | None" = None
                                  ) -> "tuple[Any, Any] | None":
        from fastmdxplora.config.recorded import phases_of_the_study

        return phases_of_the_study(self.output_dir, plan)

    def _refuse_with_nothing_to_analyse(self, plan: list[str],
                                        options: dict[str, Any] | None) -> None:
        """Refuse a plan that analyses alone where there is nothing to read,
        with nothing moved and no record written: a run of a study of several
        is then an error of its own, and the others are analysed. A plan that
        prepares or simulates is one whose trajectory is not expected yet."""
        if "analysis" not in plan or {"setup", "simulation"} & set(plan):
            return
        from fastmdxplora.analysis.analyze import nothing_to_analyse

        why = nothing_to_analyse(Path(self.output_dir),
                                 self._merge_options(options).get("analysis") or {})
        if why is not None:
            raise MissingResultError(why, code="analysis.data.absent")

    def _make_way_as_asked(self, marker: Path, plan: list[str], *, keep: bool) -> None:
        """Clear what is run again, with the record the study will have saved
        beside it first (`batch.explorer.CLEARING`): stopped part-way, it held
        what it had not cleared under the record of before, and a resume took
        it as done, or ran it, at those settings."""
        from fastmdxplora.config.generate import resolved_config_text
        from fastmdxplora.replaced import ORDER, make_way, outputs_of

        out = Path(self.output_dir)
        stale = [phase for phase in ORDER[min(map(ORDER.index, plan)):]] if plan else []
        if any(outputs_of(out, phase) for phase in stale):
            text = resolved_config_text(self._as_recorded(), out, to_run_again=stale)
            _put_in_place(marker, json.dumps({"keep": keep, "plan": plan, "record": text}))
        make_way(out, plan, keep=keep, say=self._presenter.info)

    def _as_recorded(self) -> dict[str, Any]:
        """The run as `write_resolved_config` is given it."""
        from fastmdxplora.utils.presenter import get_presenter

        recorded = getattr(self, "_recorded_phases", None)
        include = getattr(self, "_resolved_include", None) or self._config_include
        exclude = getattr(self, "_resolved_exclude", None) or self._config_exclude
        if recorded is not None:
            include, exclude = recorded
        return {
            "system": self.system,
            "system_id": getattr(self, "_system_id", None),
            # Run again over a recorded simulation, the study is where it
            # is, not where the command was given from (`--output cp1/Xc`).
            "output": str(self.output_dir if recorded is None
                          else Path(self.output_dir).absolute()),
            "verbose": self.verbose,
            "explain": bool(getattr(get_presenter(), "explain", True)),
            "include_phase": include,
            "exclude_phase": exclude,
            "options": getattr(self, "_resolved_options", None) or self.options,
            "derived": getattr(self, "_derived", None) or {},
            "plan": getattr(self, "_planned", None) or [],
            # How the study was written travels with it. The config that
            # comes back out has to say the same thing the one that went in
            # did, or re-running an agent-written study produces a record
            # claiming a person wrote it.
            **dict(getattr(self, "study_options", {}) or {}),
        }

    def _write_resolved_config(self) -> bool:
        """Write the fully-merged configuration for reproducibility.

        Produces ``resolved_config.yml`` capturing the system, output,
        phase selection, and per-phase options actually used. The file is
        a valid FastMDXplora config: feeding it back to ``--config``
        reproduces the run.
        """
        from fastmdxplora.config import write_resolved_config

        try:
            path = write_resolved_config(self._as_recorded(), self.output_dir)
            logger.debug("Wrote resolved config: %s", path)
            return True
        except Exception as exc:  # noqa: BLE001 -- never fail a run over this
            logger.debug("Could not write resolved config: %s", exc)
            return False

    def _configure_logging(self) -> None:
        """Wire up console and file logging for this project session.

        The root ``fastmdx`` logger is set to DEBUG so all records flow to
        the handlers; each handler then applies its own level filter. The
        file handler always captures at DEBUG (full audit trail). The
        console handler defaults to INFO, raised to DEBUG when
        ``verbose=True`` or ``FASTMDX_LOGLEVEL=DEBUG`` is set.
        """
        from fastmdxplora.utils.logging import attach_file_logger, set_level, setup_console

        console_level = logging.DEBUG if self.verbose else logging.INFO
        setup_console(level=console_level)
        attach_file_logger(self.output_dir / "fastmdxplora.log", level=logging.DEBUG)
        # Root logger must be at the lowest handler level so records flow.
        set_level(logging.DEBUG)
        # ...but the console handler still applies its own filter.
        # set_level above promoted ALL handlers to DEBUG; re-apply the
        # console-level filter so quiet mode stays quiet.
        from fastmdxplora.utils.logging import _console_handler

        if _console_handler is not None:
            _console_handler.setLevel(console_level)

    def _its_log(self) -> Path | None:
        return (self.output_dir / "fastmdxplora.log"
                if getattr(self, "output_dir", None) is not None else None)

    def _attach_its_log(self) -> None:
        """Attached for the outermost call, unless still attached from
        construction or an enclosing call."""
        from fastmdxplora.utils.logging import attach_file_logger, file_logger_path

        self._log_depth = getattr(self, "_log_depth", 0) + 1
        path = self._its_log()
        if self._log_depth > 1 or path is None:
            return
        attached = file_logger_path()
        if attached is None or attached.resolve() != path.resolve():
            attach_file_logger(path, level=logging.DEBUG)

    def _detach_its_log(self) -> None:
        from fastmdxplora.utils.logging import detach_file_logger

        self._log_depth = getattr(self, "_log_depth", 1) - 1
        path = self._its_log()
        if self._log_depth == 0 and path is not None:
            detach_file_logger(path)

    def _configure_presenter(self):
        """Create the session presenter for structural output.

        The presenter is silent when ``FASTMDX_LOG_STYLE=plain`` (handled
        internally by :class:`SessionPresenter`) or when stdout is not a
        TTY (handled by color auto-detection). Users wanting different
        behaviour can replace ``self._presenter`` after construction.

        This returns the process-wide presenter rather than a new instance.
        The startup banner is shown once per presenter, so constructing a
        second one made it print twice: once from the CLI and again when the
        orchestrator started a study.
        """
        from fastmdxplora.utils.presenter import get_presenter

        return get_presenter()


def _same_directory(first: Path, second: Path) -> bool:
    try:
        return Path(first).resolve() == Path(second).resolve()
    except OSError:
        return False


def _a_simulation_recorded(output_dir: Path) -> bool:
    """Whether the study's live record is of a simulation it ran: a stage
    of one was taken, or the record counts its steps."""
    import json

    try:
        record = json.loads((Path(output_dir) / "simulation" / "live_status.json")
                            .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(record, dict):
        return False
    states = record.get("stage_states") if isinstance(record.get("stage_states"), dict) else {}
    taken = any(str(states.get(name) or "").lower() not in ("", "waiting", "skipped")
                for name in ("minimization", "nvt", "npt", "production"))
    return taken or bool(record.get("total_planned_steps"))


RUN_PROCESS_FILE = ".fastmdxplora_run.json"


def this_machine() -> dict[str, str]:
    """What a run record says about where it was written: the host's name
    and, on Linux, which boot and which process namespace. A process number
    means something only on the machine, in the boot and in the namespace
    (a container's own) that gave it out."""
    import os
    import socket

    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()
    except OSError:
        boot = ""
    try:
        space = os.readlink("/proc/self/ns/pid")
    except (OSError, AttributeError):
        space = ""
    return {"host": socket.gethostname(), "boot": boot, "pidns": space}


def process_start_ticks(pid: int) -> int | None:
    """When the process ``pid`` began, in clock ticks since this machine
    booted (field 22 of ``/proc/<pid>/stat``), where the system says
    (Linux); None elsewhere. With the boot it is counted from, it names one
    process exactly: a number given to another process since comes with
    another start, and, unlike a time of day, it does not move when the
    clock is stepped or the machine is paused."""
    try:
        stat = Path(f"/proc/{int(pid)}/stat").read_text(encoding="utf-8")
        return int(stat.rsplit(")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def record_is_from_elsewhere(record: dict) -> bool:
    """Whether a run record was written on another machine, or before this
    one last booted, so the process it names is not one here.

    A container, a cloud GPU's sandbox and a cluster node each have a name
    of their own, and each starts numbering processes again from one: a
    study carried on in a new one would find its old record naming a
    process number that, there, belongs to someone else. Records written
    before hosts were recorded say nothing either way.
    """
    here = this_machine()
    for key in ("host", "boot"):
        there = record.get(key)
        if isinstance(there, str) and there and here.get(key) and there != here[key]:
            return True
    return False


def _stopped_by_ctrl_c(phase: str, stopped: BaseException | None = None,
                       simulation: Any = None) -> StudyError:
    """A phase ended by Ctrl+C, or by the signals of a stop now
    (`runner.StopNow`: a second SIGTERM was recorded as Ctrl+C, and a Ctrl-C
    then a SIGTERM by the last alone), as the retryable stop it is. A
    ``simulation`` that may not be run in pieces is not said carried on."""
    import signal

    from fastmdxplora.simulation.runner import STOPPED_CODE, StopNow

    name = (stopped.signal_name if isinstance(stopped, StopNow) else
            signal.Signals.SIGINT.name)
    if not isinstance(stopped, StopNow) or stopped.said() == "Ctrl+C twice":
        said = "Ctrl+C"
    elif stopped.first == stopped.number:
        said = f"a second {stopped.signal_name}"
    else:
        said = f"{stopped.said()},"
    from fastmdxplora.simulation.runner import (run_again_argv, run_again_before_its_price,
                                                run_again_cwd)

    # A budget's setup stage: a resume ran setup alone and read it finished.
    again = run_again_before_its_price()
    from fastmdxplora.simulation.resume import segmentability

    goes_on = ("; `fastmdx resume` carries it on" if segmentability(
        {"simulation": simulation if isinstance(simulation, dict) else {}}).allowed else "")
    return StudyError(
        f"The run was stopped by {said} in its {phase} phase, before it finished"
        f"{f'; {again}' if again else goes_on}.",
        code=STOPPED_CODE, signal=name, checkpoint_on_frame=False,
        **({"run_again": again, "run_again_argv": run_again_argv(),
            "run_again_cwd": run_again_cwd()} if again else {}))


def _was_a_stop(result: Any) -> bool:
    """Whether a phase ended because it was asked to stop."""
    from fastmdxplora.simulation.runner import STOPPED_CODE

    refusal = getattr(result, "refusal", None)
    return (getattr(result, "status", None) == "error" and isinstance(refusal, dict)
            and refusal.get("code") == STOPPED_CODE)


#: The process records this process has written, by path, each with the
#: file's identity once written (its inode and modification time), so that
#: one this process left empty or cut short can be told for its own; each is
#: removed at exit where its run has not removed it already.
_RECORDS_WRITTEN_HERE: dict[Path, tuple[int, int] | None] = {}

#: How many runs of this process hold each folder's record: the record goes
#: when the last of them ends (`_release_run_process`). Counted in one place
#: for the process, not on each object: a study of one is held by its run's
#: own `explore()` and by the study around it (`BatchExplorer.run`), which
#: goes on with the folder after that run ends (its rounds, its report
#: again, its campaign's comparison).
_HOLDS: dict[Path, int] = {}
_HOLDS_OF: list[int] = [os.getpid()]

_HOLDS_LOCK = threading.RLock()


def _key(output_dir: Path) -> Path:
    """The folder itself, links followed: one study is named one way by the
    batch layer (as given), another by a resume or the GUI (resolved), and a
    hold taken under one spelling was given back under the other, so a
    study reached through a link lost its record at its first round."""
    return Path(os.path.realpath(output_dir))


def _holds() -> dict[Path, int]:
    """This process's holds; a child forked from it holds nothing of them."""
    if _HOLDS_OF[0] != os.getpid():
        _HOLDS.clear()
        _HOLDS_OF[0] = os.getpid()
    return _HOLDS


#: How often a running process stamps its own process records
#: (``alive_at``), in every phase, from a thread of its own (`_heartbeat`):
#: the study's readers on another machine count an hour of quiet from it
#: (`resume.ANOTHER_HOST_QUIET_SECONDS`, twelve of these), never from the
#: phase's own writes, which a long setup, analysis or join does not make.
HEARTBEAT_SECONDS = 300.0
#: Set for a test's study only, to stamp more often than every 5 minutes.
HEARTBEAT_ENV = "FASTMDX_HEARTBEAT_SECONDS"
_HEARTBEAT: list[threading.Thread] = []


def _heartbeat_every() -> float:
    try:
        return max(0.05, float(os.environ.get(HEARTBEAT_ENV) or HEARTBEAT_SECONDS))
    except ValueError:
        return HEARTBEAT_SECONDS


def _put_in_place(path: Path, text: str) -> None:
    """``text`` written whole to ``path``: to a file beside it first, made
    new with a name no other writer has (`tempfile.mkstemp`, never through
    a link), then put in its place in one step (`os.replace`), so a reader
    never finds it empty or cut short, and a write cut (a kill, a full
    disk) leaves the record as it was. A temporary such a cut left beside
    it, of a process no longer alive, is removed. Raises OSError where it
    could not be written."""
    import tempfile

    from fastmdxplora.record_access import _umask

    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.{os.getpid()}.",
                                        suffix=".tmp")
    try:
        # Readable as a file written in place is (the umask's mode, not the
        # owner-only one `mkstemp` gives): a lab's shared study is read by
        # the group, its record from another machine among it.
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o666 & ~_umask())
            stream.write(text)
        os.replace(name, path)
    except BaseException:
        # A stop now (a KeyboardInterrupt) too: its temporary, of this
        # process, was left beside the record (`_clear_cut_temporaries`
        # passes over a live process's own).
        try:
            os.unlink(name)
        except OSError:
            pass
        raise
    _clear_cut_temporaries(path)


def _clear_cut_temporaries(path: Path) -> None:
    """Temporaries beside ``path`` (``<record>.<pid>.<...>.tmp``) of a
    process on this machine no longer alive: a stamp cut by a kill."""
    from fastmdxplora.gui.exploration import _process_alive

    try:
        beside = list(path.parent.glob(f"{path.name}.*.tmp"))
    except OSError:
        return
    for left in beside:
        try:
            pid = int(left.name[len(path.name) + 1:].split(".", 1)[0])
        except ValueError:
            continue
        try:
            if pid != os.getpid() and not left.is_symlink() and not _process_alive(pid):
                left.unlink()
        except Exception:  # noqa: BLE001 - left as it is
            pass


def _mark_written_here(path: Path) -> None:
    """The record at ``path`` noted as the one this process wrote last."""
    try:
        stat = path.stat()
        _RECORDS_WRITTEN_HERE[_key(path)] = (stat.st_ino, stat.st_mtime_ns)
    except OSError:
        pass


def stamp_alive(path: Path) -> None:
    """``alive_at`` written into a process record of this process, every
    other field as it stands (put in place whole, `_put_in_place`);
    nothing where the record names another process (its number, and its
    start where this machine says). A record this process wrote last that
    no longer parses (cut short before records were put in place whole) is
    written again."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return
    try:
        record = json.loads(text)
    except ValueError:
        record = None
        try:
            stat = path.stat()
            ours = _RECORDS_WRITTEN_HERE.get(_key(path)) == (stat.st_ino, stat.st_mtime_ns)
        except OSError:
            ours = False
        if ours:
            # A record of this process cut in place (before records were put
            # in place whole): written again; a full disk leaves it so.
            try:
                _write_run_process(path)
            except OSError:
                return
            _mark_written_here(path)
        return
    if not isinstance(record, dict) or record.get("pid") != os.getpid():
        return
    ticks = process_start_ticks(os.getpid())
    if "start_ticks" in record and ticks is not None and record["start_ticks"] != ticks:
        return
    record["alive_at"] = datetime.now(timezone.utc).isoformat()
    try:
        _put_in_place(path, json.dumps(record))
    except OSError:
        return
    _mark_written_here(path)


def _heartbeat() -> None:
    """Stamp every process record this process holds, for as long as it
    lives: a daemon thread, so it ends with the process."""
    import time

    while True:
        time.sleep(_heartbeat_every())
        _beat_once()


def _beat_once() -> None:
    """One heartbeat: each record held here stamped; a stamp that fails
    (a full disk) is no end of the heartbeat."""
    with _HOLDS_LOCK:
        held = [key for key, count in _holds().items() if count > 0]
        for folder in held:
            try:
                stamp_alive(Path(folder) / RUN_PROCESS_FILE)
            except Exception:  # noqa: BLE001 - the heartbeat lives on
                pass


def _start_heartbeat() -> None:
    """The heartbeat thread, started once in each process that writes a
    process record (a study's, a resume's, a worker's)."""
    if _HEARTBEAT and _HEARTBEAT[0].is_alive() and _HEARTBEAT[0].ident is not None:
        return
    _HEARTBEAT.clear()
    thread = threading.Thread(target=_heartbeat, name="fastmdx-heartbeat", daemon=True)
    _HEARTBEAT.append(thread)
    thread.start()


def _write_run_process(path: Path) -> None:
    """This process's record written at ``path``, put in place whole. Its
    start in ticks since boot, beside the boot (`this_machine`): the
    process is the run only while its number and start both match."""
    import sys

    ticks = process_start_ticks(os.getpid())
    now = datetime.now(timezone.utc).isoformat()
    _put_in_place(path, json.dumps({
        "pid": os.getpid(),
        "argv": list(sys.argv),
        "started_at": now,
        "alive_at": now,
        **this_machine(),
        **({"start_ticks": ticks} if ticks is not None else {}),
    }))


def _remove_at_exit(folder: Path) -> None:
    """`_remove_if_written_here` at the process's exit, under the holds'
    lock, so no heartbeat in flight writes the record back after it."""
    with _HOLDS_LOCK:
        _remove_if_written_here(folder)


def _record_run_process(output_dir: Path) -> None:
    import atexit

    path = Path(output_dir) / RUN_PROCESS_FILE
    try:
        _write_run_process(path)
        written = True
    except OSError:
        # Not written (a full disk): the record there, if any, as it was.
        written = False
    key = _key(path)
    identity: tuple[int, int] | None = None
    if written:
        # Only the record this process put in place is noted as its own: a
        # write that failed left the one there (another process's, perhaps).
        try:
            stat = key.stat()
            identity = (stat.st_ino, stat.st_mtime_ns)
        except OSError:
            identity = None
    first = key not in _RECORDS_WRITTEN_HERE
    _RECORDS_WRITTEN_HERE[key] = identity
    if first and (written or identity is not None):
        # For a run that raised past its end, and an orchestrator made and
        # never run: removed at exit, where it is still this process's.
        atexit.register(_remove_at_exit, key.parent)
    _start_heartbeat()


def _written_by_this_process(record: Any) -> bool:
    """Whether a process record names this process: its number, and its
    start where this machine says (`process_start_ticks`), on this machine.
    A child that inherited the parent's state has a number of its own, so it
    never takes the parent's record for its own."""
    if not isinstance(record, dict) or record_is_from_elsewhere(record):
        return False
    pid = record.get("pid")
    if isinstance(pid, bool) or pid != os.getpid():
        return False
    return record.get("start_ticks") == process_start_ticks(os.getpid())


def _hold_run_process(output_dir: Path, *, rewrite: bool = False) -> None:
    """A run of this process takes a hold on the folder's record: written
    now where there is none (or, with ``rewrite``, whatever is there), and
    kept until the last hold is given back."""
    # Counted and written as one step, so a last hold given back meanwhile
    # in another thread does not remove the record this one keeps.
    with _HOLDS_LOCK:
        holds = _holds()
        key = _key(output_dir)
        holds[key] = holds.get(key, 0) + 1
        path = Path(output_dir) / RUN_PROCESS_FILE
        if rewrite or not path.exists() or _names_an_ended_process(path):
            _record_run_process(Path(output_dir))


def _names_an_ended_process(path: Path) -> bool:
    """Whether the record at ``path`` names a process of this machine, its
    boot and its process namespace that has ended (its number gone, or
    given to a process begun since): one a killed process left (a worker
    killed, a study run again with `--force-overwrite`). A run taking its
    hold writes it over, so the folder names the process now running it; a
    record of another machine or container, a live process's, or one that
    cannot be read is left as it is."""
    from fastmdxplora.gui.exploration import _process_alive

    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(record, dict) or record_is_from_elsewhere(record):
        return False
    space, here = record.get("pidns"), this_machine().get("pidns")
    if isinstance(space, str) and space and here and space != here:
        return False
    pid = record.get("pid")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    if not _process_alive(pid):
        return True
    ticks, now = record.get("start_ticks"), process_start_ticks(pid)
    return isinstance(ticks, int) and now is not None and ticks != now


def _release_run_process(output_dir: Path) -> None:
    """A hold given back: at the last, the record removed where this process
    wrote it (`_forget_run_process`)."""
    with _HOLDS_LOCK:
        holds = _holds()
        key = _key(output_dir)
        left = holds.get(key, 0) - 1
        if left > 0:
            holds[key] = left
            return
        holds.pop(key, None)
        _remove_if_written_here(Path(output_dir))


def run_process_held_here(output_dir: Path) -> bool:
    """Whether a run of this process holds the folder's record now."""
    with _HOLDS_LOCK:
        return _holds().get(_key(output_dir), 0) > 0


def _forget_run_process(output_dir: Path) -> None:
    """The process record in ``output_dir`` removed, where this process wrote
    it and no run of this process holds it: the run that wrote it has ended,
    finished, refused, failed or stopped. A record of another process (a run
    started there since, a worker's) is left alone."""
    with _HOLDS_LOCK:
        if run_process_held_here(output_dir):
            return
        _remove_if_written_here(Path(output_dir))


def _remove_if_written_here(output_dir: Path) -> None:
    """The record removed where it names this process; or, where it cannot
    be read (left empty or cut short), where it is the very file this
    process wrote last."""
    path = Path(output_dir) / RUN_PROCESS_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return
    try:
        ours = _written_by_this_process(json.loads(text))
    except ValueError:
        identity = _RECORDS_WRITTEN_HERE.get(_key(path))
        try:
            stat = path.stat()
            ours = identity is not None and identity == (stat.st_ino, stat.st_mtime_ns)
        except OSError:
            ours = False
    if ours:
        try:
            path.unlink()
        except OSError:
            pass


def _phase_selection(
    include_phase: list[str] | None,
    exclude_phase: list[str] | None,
    include: list[str] | None,
    exclude: list[str] | None,
) -> tuple[list[str] | None, list[str] | None]:
    """Which phases to run, from either spelling of the argument.

    `include_phase` and `exclude_phase` are the names the config, the
    command line and the GUI use, so they are the Python API's names too:
    somebody who learns one door has learnt all four. `include` and
    `exclude` still work, the way they do in a config and on the command
    line, and go in the release that removes every earlier spelling at
    once.

    Given both spellings with different values, this refuses -- with the
    same named refusal the config gives for two conflicting settings --
    rather than picking one. A call that says two things does not say which it meant,
    and a guess here decides whether a simulation runs.
    """
    # One phase given by its name alone is that phase, not its letters.
    include_phase, exclude_phase, include, exclude = (
        [one] if isinstance(one, str) else one
        for one in (include_phase, exclude_phase, include, exclude))
    for current, earlier, name in ((include_phase, include, "include_phase"),
                                   (exclude_phase, exclude, "exclude_phase")):
        if (current is not None and earlier is not None
                and list(current) != list(earlier)):
            from fastmdxplora.config.loader import ConfigError

            # A named refusal, like every other in the package, so a caller
            # can tell this one from the rest without reading the sentence.
            raise ConfigError(
                f"`{name}` and its earlier spelling `{name[:-6]}` were both "
                f"given, with different values ({list(current)} and "
                f"{list(earlier)}). Give one; `{name}` is the current name.",
                code="config.option.conflicting",
                options=[name, name[:-6]], context="explore")
    return (include_phase if include_phase is not None else include,
            exclude_phase if exclude_phase is not None else exclude)


def _document_the_phase_methods() -> None:
    """Each phase method's docstring, from the schema: every setting it takes,
    with its type, bounds, default and help, as ``fastmdx <phase> --help``
    shows them. It named none, so help() said nothing an editor could use."""
    from fastmdxplora.config.phase_settings import PHASES, docstring

    for method in PHASES:
        getattr(FastMDXplora, method).__doc__ = docstring(method)


_document_the_phase_methods()


def _fill_setup_temperature(
    merged: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Draw the starting velocities at the run's own temperature.

    `setup.temperature_K` left unset is this run's
    `simulation.temperature_K`, so a study at 310 K, from its own block, a
    folder's defaults, a system entry or a sweep value, is not started from
    velocities drawn at 300 K. A value the study sets is kept. Returns what
    was filled and from where, for the resolved config.
    """
    from fastmdxplora.config.schema import SIMULATION

    setup = merged.setdefault("setup", {})
    if setup.get("temperature_K") is not None:
        return {}
    simulation = merged.get("simulation") or {}
    if simulation.get("temperature_K") is not None:
        value, source = float(simulation["temperature_K"]), "simulation.temperature_K"
    else:
        value = float(SIMULATION.get("temperature_K").default)
        source = "the default of simulation.temperature_K"
    setup["temperature_K"] = value
    return {"setup.temperature_K": {"value": value, "from": source}}
