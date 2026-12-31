"""Analysis-level orchestrator.

:class:`AnalysisOrchestrator` is the analysis-phase counterpart to the
project-level :class:`fastmdxplora.FastMDXplora` class. Its responsibility
is to coordinate the individual :class:`~fastmdxplora.analysis.base.Analysis`
modules: discover what's available, validate the user's options, execute
the chosen subset in order, capture results and errors, and write a single
phase-level manifest.

Architecturally the orchestrator follows a seven-phase pipeline
(Aina & Kwan, JCC 2026):

  1. Discovery — what analyses are available?
  2. Validation — does the user's options dict have the right shape?
  3. Planning — apply include/exclude to produce the execution list.
  4. Defaults — merge per-analysis defaults under user overrides.
  5. Filtering — match kwargs to each analysis's constructor signature.
  6. Execution — run each analysis sequentially, catching errors.
  7. Consolidation — write the manifest, return the result dict.

In FastMDXplora the orchestrator is constructed by the project-level
``FastMDXplora.analyze()`` method, but it also supports direct use as a
standalone class (see :class:`fastmdxplora.AnalysisOrchestrator`).
"""

from __future__ import annotations

import inspect
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import mdtraj as md

from fastmdxplora.analysis.base import Analysis, AnalysisResult, carry_wholeness
from fastmdxplora.analysis.plotting import settle_figure_colours, settle_figure_width
from fastmdxplora.config.schema import ANALYSIS
from fastmdxplora.analysis.loading import (
    AS_IN_THE_FILE,
    CENTRE_STILL,
    FITTED,
    MAYBE_FITTED,
    UNEVEN_CLOCK,
    PathLike,
    TrajectoryInput,
    load_trajectory,
)
from fastmdxplora.ligand_detection import resname_selection
from fastmdxplora.utils.logging import get_logger
from fastmdxplora.refusals import StudyError
from fastmdxplora.refusals import CodedKeyError

logger = get_logger("analysis.orchestrator")


# ---------------------------------------------------------------------------
# Analysis scope
# ---------------------------------------------------------------------------
#: Valid analysis scopes. Scope resolves to a default atom selection used by
#: analyses that don't define their own, so analyses never run on the full
#: solvated system (water + ions) by accident.
_SCOPE_DEFAULT = next(
    f.default for f in ANALYSIS.fields if f.name == "scope"
)

VALID_SCOPES = next(
    f.choices for f in ANALYSIS.fields if f.name == "scope"
)


def _resolve_scope(scope: str, ligand_resname: str | None) -> str | None:
    """Resolve a scope name to a concrete MDTraj selection string.

    - ``solute``  : protein + ligand (no water/ions). The default. Falls back
                    to ``protein`` when there is no ligand.
    - ``protein`` : protein residues only.
    - ``ligand``  : the ligand residue(s) only (requires ``ligand_resname``).
    - ``all``     : no selection (operate on every atom) — escape hatch.
    """
    key = (scope or _SCOPE_DEFAULT).strip().lower()
    if key not in VALID_SCOPES:
        raise StudyError(
            f"Unknown analysis scope {scope!r}. Valid: {', '.join(VALID_SCOPES)}."
        , code="analysis.option.not_permitted")
    if key == "all":
        return None
    if key == "protein":
        return "protein"
    if key == "ligand":
        if not ligand_resname:
            raise StudyError(
                "scope='ligand' requires a ligand to be present, but no "
                "ligand residue name is known for this run."
            , code="analysis.option.missing_companion")
        return resname_selection(ligand_resname)
    # solute: protein + ligand if present, else protein.
    if ligand_resname:
        return f"protein or {resname_selection(ligand_resname)}"
    return "protein"


# ---------------------------------------------------------------------------
# Analysis registry
# ---------------------------------------------------------------------------
# The registry is populated by importing fastmdxplora.analysis (which
# imports each analysis module, which registers itself). Keeping it as a
# module-level dict avoids circular-import gymnastics and makes discovery
# explicit. Subclasses of Analysis register themselves on import via
# register_analysis(name, cls).
#: Residue names for water, so an analysis needing solvent is not run on a
#: system that has none.
_WATER_RESIDUES = frozenset({"HOH", "WAT", "TIP", "TIP3", "SOL", "H2O"})

_REGISTRY: dict[str, type[Analysis]] = {}

#: The check of the solute against its own periodic images, registered
#: first (at the foot of this module) and run first, in every plan with a box
#: and a solute, a listed one (``include``) too, unless excluded by name.
_IMAGE_CHECK = "image_check"

#: What is said, in the log, the analysis manifest and the report, where a
#: study excludes the check by name.
IMAGE_CHECK_EXCLUDED = (
    "The image check was excluded by name (`exclude: [image_check]`), so the "
    "solute was not checked against its own periodic images: no mean of these "
    "frames is noted where the solute came within the cutoff of its image, and "
    "none of them says whether it did, except the end-to-end distance, which "
    "checks its own chain against the run's cutoff.")


def register_analysis(name: str, cls: type[Analysis]) -> None:
    """Register an analysis class under a short name.

    Called by each analysis module at import time. Idempotent — re-registering
    the same name with the same class is a no-op; re-registering a different
    class raises ``ValueError``.
    """
    existing = _REGISTRY.get(name)
    if existing is not None and existing is not cls:
        raise StudyError(
            f"Analysis name {name!r} is already registered to "
            f"{existing.__name__}; cannot rebind to {cls.__name__}."
        , code="analysis.option.not_permitted")
    _REGISTRY[name] = cls


def available_analyses() -> tuple[str, ...]:
    """Return the names of all registered analyses, in registration order."""
    return tuple(_REGISTRY.keys())


def get_analysis_class(name: str) -> type[Analysis]:
    """Look up a registered analysis class by name."""
    if name not in _REGISTRY:
        raise CodedKeyError(
            f"Unknown analysis: {name!r}. Available: {list(_REGISTRY)}",
            code="analysis.unknown",
            given=name, permitted=sorted(_REGISTRY),
        )
    return _REGISTRY[name]


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------
class AnalysisOrchestrator:
    """Coordinate the execution of trajectory analysis modules.

    The orchestrator loads the trajectory once at construction (matching the
    standard pattern) and holds it on ``self.traj``. Subsequent calls
    to :meth:`run` operate on that loaded trajectory.

    Parameters
    ----------
    trajectory : path, list of paths, or glob
        Trajectory file(s) to analyze. Passed verbatim to
        :func:`~fastmdxplora.analysis.loading.load_trajectory`.
    topology : path, optional
        Topology file. If omitted, auto-resolution is attempted (see
        :func:`load_trajectory`).
    output_dir : path, optional
        Where to write per-analysis subdirectories. Defaults to
        ``./fastmdx_analysis_<timestamp>``.
    selection : str, optional
        Default MDTraj selection string applied to every analysis that
        does not override it.
    stride, first, last : int, optional
        Frame-selection parameters applied at load time.

    Examples
    --------
    Run all registered analyses with defaults::

        from fastmdxplora.analysis import AnalysisOrchestrator

        ao = AnalysisOrchestrator("traj.dcd", topology="top.pdb")
        results = ao.run()

    Selectively run RMSD and Rg with custom RMSD options::

        results = ao.run(
            include=["rmsd", "rg"],
            options={"rmsd": {"ref": 0, "selection": "name CA"}},
        )

    Exclude expensive analyses on a quick first pass::

        results = ao.run(exclude=["cluster", "dimred"])
    """

    def __init__(
        self,
        trajectory: TrajectoryInput,
        topology: PathLike | None = None,
        *,
        output_dir: PathLike | None = None,
        selection: str | None = None,
        scope: str = "solute",
        ligand_resname: str | None = None,
        stride: int | None = None,
        first: int | None = None,
        last: int | None = None,
        saving_interval_ps: float | None = None,
        as_simulated: bool = False,
        figure_colours: str | None = None,
        figure_width: str | None = None,
    ) -> None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        self.output_dir: Path = (
            Path(output_dir)
            if output_dir is not None
            else Path(f"fastmdx_analysis_{timestamp}")
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.default_selection: str | None = selection
        # Scope resolves to a concrete selection used as the default for
        # analyses that don't define their own (the solvent-blind ones), so
        # they never run on the full solvated system (water/ions). Analyses
        # with a meaningful own default (e.g. "name CA") keep it.
        self.scope: str = scope
        self.ligand_resname: str | None = ligand_resname
        # Settled once here rather than per analysis, so a misspelling is
        # refused before any trajectory is loaded rather than twenty-three
        # times over while figures are being drawn.
        self.figure_colours: str = settle_figure_colours(figure_colours)
        self.figure_width: str = settle_figure_width(figure_width)
        self.scope_selection: str | None = _resolve_scope(scope, ligand_resname)

        # Cache the trajectory and the load-time parameters so the manifest
        # can record exactly what was analyzed.
        self._trajectory_input = trajectory
        self._topology_input = topology
        # The interval belongs in the recorded load parameters, not beside
        # them: it decides whether every time axis in this run is in
        # nanoseconds or in frames, and a manifest that does not say which
        # leaves a reader unable to tell the two apart afterwards.
        self._load_kwargs = {
            "stride": stride, "first": first, "last": last,
            "saving_interval_ps": saving_interval_ps,
        }

        #: Whether the frames are another run's than the study's in whose
        #: folder they are analysed (`analyze.run` says): its bias is not theirs.
        self.frames_of_another_run = False
        #: Whether they are from the run's own trajectory, not another file of
        #: its frames, whose times may be its own.
        self.the_run_s_file = True
        #: Whether whoever gave the trajectory gave its interval too, and not
        #: the record of the run that wrote it (`analyze.run` says).
        self.interval_given = saving_interval_ps is not None

        logger.debug("AnalysisOrchestrator: loading trajectory...")
        self.traj: md.Trajectory = load_trajectory(
            trajectory, topology, stride=stride, first=first, last=last,
            saving_interval_ps=saving_interval_ps, as_simulated=as_simulated,
        )
        from fastmdxplora.analysis.loading import THE_FILE_S_CLOCK

        #: Whether the times are the file's own, so that the interval was not
        #: used: recorded as used, it gave the GUI's axes another clock.
        self._the_file_s_clock = bool(getattr(self.traj, THE_FILE_S_CLOCK, False))
        if self._the_file_s_clock:
            self._load_kwargs["saving_interval_ps"] = None
        # The insertion codes read with this topology, put back when it is
        # run: the table holds the codes of the topology read last, so an
        # orchestrator built after this one and before its run() left this
        # one's 184A and 184 as two residues numbered 184.
        from fastmdxplora.analysis import residues
        self._insertion_codes = dict(residues._INSERTION_CODES)

        # Results from the most recent run() call.
        self.results: dict[str, AnalysisResult] = {}
        #: Said where the plan leaves the image check out by name.
        self.image_check_left_out: str | None = None
        #: Said where it leaves hydrogen bonds out, for want of hydrogens.
        self.hydrogens_left_out: str | None = None

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------
    def run(
        self,
        *,
        include: list[str] | None = None,
        exclude: list[str] | None = None,
        options: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, AnalysisResult]:
        """Execute the planned analyses against ``self.traj``.

        Parameters
        ----------
        include : list of str, optional
            Subset of analysis names to run. Mutually exclusive with
            ``exclude``.
        exclude : list of str, optional
            Subset of analysis names to skip.
        options : dict, optional
            Per-analysis keyword arguments. Keys are analysis names
            (e.g. ``"rmsd"``); values are dicts forwarded to the analysis
            constructor. Unrecognized kwargs are silently dropped so the
            orchestrator can be safely called with a superset of options.

        Returns
        -------
        dict[str, AnalysisResult]
            Mapping from analysis name to result, in execution order.
            Also stored on ``self.results``.
        """
        from fastmdxplora.analysis import residues
        # An orchestrator made without its constructor read no topology of
        # its own, so it has no codes to put back and leaves the table be.
        codes = getattr(self, "_insertion_codes", None)
        if codes is not None:
            residues._INSERTION_CODES.clear()
            residues._INSERTION_CODES.update(codes)

        self.hydrogens_left_out = None
        plan = self._build_plan(include, exclude, options)
        self.default_plan = self._build_plan(None, None, said=False)
        self._say_what_a_fit_would_spoil(plan)
        # The image check first, so its finding is there for every analysis
        # of the same frames after it.
        plan.sort(key=lambda name: name != _IMAGE_CHECK)
        merged_options = self._merge_options(plan, options)

        logger.debug("Plan: %s", ", ".join(plan))

        self._sum_an_older_surface_again()

        self.results = {}
        solute_image: dict[str, Any] | None = None
        image_series: Any = None
        for name in plan:
            cls = get_analysis_class(name)
            raw_opts = dict(merged_options[name])
            # Supply the detected ligand residue name to ligand-aware analyses
            # (unless the user already set it). _filter_kwargs drops it for
            # analyses whose constructor doesn't accept it.
            if self.ligand_resname and "ligand_resname" not in raw_opts:
                raw_opts["ligand_resname"] = self.ligand_resname
            # Every analysis draws in the same mode unless one was told
            # otherwise, the same way the ligand name is supplied above.
            raw_opts.setdefault("figure_colours", self.figure_colours)
            raw_opts.setdefault("figure_width", self.figure_width)
            opts = self._filter_kwargs(cls, raw_opts)
            # Selection precedence: an explicit per-analysis selection wins;
            # then an orchestrator-wide `selection`; otherwise, if the
            # analysis has no meaningful default of its own (default_selection
            # is None — the solvent-blind analyses), fall back to the scope
            # selection so it never runs on the full solvated system. Analyses
            # that define their own default (e.g. "name CA") keep it.
            # An analysis that works out its own atoms -- a protein-ligand
            # measure derives both sides from the ligand's residue name, and
            # dihedrals from the backbone -- has nothing to apply a general
            # selection to. Passing one anyway was harmless only because they
            # ignored it, which is the reason it went unnoticed that the
            # setting did nothing.
            if "selection" not in opts and getattr(cls, "honours_selection", True):
                if self.default_selection is not None:
                    opts["selection"] = self.default_selection
                elif getattr(cls, "default_selection", None) is None:
                    opts["selection"] = self.scope_selection
            opts["output_dir"] = self.output_dir

            try:
                analysis = cls(**opts)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Failed to instantiate analysis '%s'", name)
                self.results[name] = AnalysisResult(
                    name=name,
                    status="error",
                    # An error with no words of its own said by its kind.
                    message=f"instantiation failed: {str(exc) or type(exc).__name__}",
                )
                continue

            if name == _IMAGE_CHECK:
                # Against the run's own cutoff, from the study's setup record
                # beside this analysis folder, unless one was set for it.
                analysis.use_the_run_s_cutoff(self.output_dir.parent)

            logger.debug("--> running analysis '%s'", name)
            # The one finding of how close the solute came to its own images,
            # read by every analysis of these frames.
            analysis.solute_image = solute_image
            analysis.solute_image_series = image_series
            # The study this analysis folder is in, whose setup record an
            # analysis may read (the run's cutoff, through `record_access`).
            analysis.study_dir = self.output_dir.parent
            # Its own trajectory, not the shared one. Superposition in
            # mdtraj rotates coordinates in place, so an analysis that
            # aligns leaves every later analysis reading rotated
            # coordinates -- and the result of one measure came to depend
            # on which others had run before it, which nothing in the
            # record could show. On a 20 ns trypsin-benzamidine run,
            # `pl_interactions` reported 252 hydrophobic contacts after
            # rmsf and ligand_rmsd had aligned the frames, and 10 when run
            # by itself. The 10 was right.
            self.results[name] = analysis.run(carry_wholeness(self.traj, self.traj[:]))
            if name == _IMAGE_CHECK and self.results[name].status == "ok":
                solute_image = analysis.findings.get("solute_image")
                image_series = analysis.result
            elif solute_image and self.results[name].status == "ok" \
                    and not getattr(analysis, "_qualified_by_the_image", False):
                # An analysis whose `run` is its own (clustering, the
                # projections) is noted after it, and its record written
                # again with it.
                analysis._qualify_by_the_solute_image(self.traj)
                try:
                    analysis._write_options_manifest()
                except OSError:
                    logger.debug("Could not rewrite %s's options", name, exc_info=True)

        self._reweight(solute_image, image_series)
        self._write_manifest()
        return dict(self.results)

    def _reweight(self, solute_image: dict[str, Any] | None = None,
                  image_series: Any = None) -> None:
        """Correct the averages of a biased run, where a correction exists.

        Runs after the analyses rather than as one of them because it reads
        what they produced, and an analysis that depends on its siblings
        having already run would depend on the order they were registered in.

        A failure here must not lose the analyses: they are computed, on
        disk, and correct as biased-ensemble averages, which is what the
        methods text already calls them.
        """
        # The bias acted at the times the file gives, whatever axis the figures
        # were given (`loading._going_forward`).
        held = getattr(self.traj, AS_IN_THE_FILE, None)
        if held is not None:
            forward, self.traj.time = self.traj.time, held
            try:
                self._reweight_at_its_times(solute_image, image_series)
            finally:
                self.traj.time = forward
            return
        self._reweight_at_its_times(solute_image, image_series)

    def _reweight_at_its_times(self, solute_image: Any, image_series: Any) -> None:
        if self.frames_of_another_run:
            from fastmdxplora.analysis.frame_coordinate import same_frames
            from fastmdxplora.analysis.reweighted_averages import biasing_method

            simulation = Path(self.output_dir).parent / "simulation"
            if not biasing_method(self.output_dir) and not (simulation / "HILLS").is_file():
                return  # Nothing to undo.
            theirs = same_frames(self.traj, simulation)
            if theirs is not True:
                # A copy of the run's own, thinned or without its water, is
                # told by its frames; what is not is left as it is.
                logger.warning(
                    "Not reweighted: the frames analysed are from outside this study, and %s. "
                    "If they are this run's, give a file with the run's own times (an XTC, TRR "
                    "or NetCDF holds them; for a DCD, `analysis.saving_interval_ps`), or "
                    "analyse the study's own trajectory: leave `analysis.trajectory` out.",
                    "they are not this run's at the times they are read with"
                    if theirs is False else
                    "whether the bias recorded here acted on them cannot be told")
                return
        from fastmdxplora.analysis.reweighted_averages import reweight_results

        try:
            record = reweight_results(
                self.results,
                _REGISTRY,
                n_frames=int(self.traj.n_frames),
                frame_times_ps=getattr(self.traj, "time", []),
                output_dir=self.output_dir,
                solute_image=solute_image,
                solute_image_series=image_series,
                trajectory=self.traj,
                the_run_s_file=self.the_run_s_file,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Reweighting failed")
            self.results["reweighted"] = AnalysisResult(
                name="reweighted",
                status="error",
                message=(
                    f"The bias could not be undone: {exc}. The averages above "
                    "stand as averages over the biased ensemble."),
            )
            return

        if record is None:
            return

        directory = self.output_dir / "reweighted"
        if not record.get("applies", True):
            # A biased run with no correction available. There is a record
            # because the averages need labelling, but no table and no figure.
            self.results["reweighted"] = AnalysisResult(
                name="reweighted",
                status="ok",
                data=record,
                output_dir=directory,
                artifacts=[directory / "reweighted_averages.json"],
                message=(
                    f"The bias from {record['biasing_method']} cannot be "
                    "undone, so the averages above are of the biased "
                    "ensemble and are labelled as such."),
            )
            return

        self.results["reweighted"] = AnalysisResult(
            name="reweighted",
            status="ok",
            data=record,
            output_dir=directory,
            data_path=directory / "reweighted_averages.dat",
            figure_path=directory / "reweighted_averages.png",
            artifacts=[directory / "reweighted_averages.json"],
            message=(
                f"{len(record['quantities'])} averages reweighted against the "
                f"deposited bias, on "
                f"{record['effective_sample_size']:.0f} effective frames of "
                f"{record['n_frames']}."),
        )

    # Convenience aliases for the standard names
    def analyze(
        self,
        *,
        include: list[str] | None = None,
        exclude: list[str] | None = None,
        options: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, AnalysisResult]:
        """Alias for :meth:`run`."""
        return self.run(include=include, exclude=exclude, options=options)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _sum_an_older_surface_again(self) -> None:
        """Before anything is analysed, whatever the plan: the averages of any
        analysis are reweighted beside the surface."""
        from fastmdxplora.analysis.reweighted_averages import run_temperature
        from fastmdxplora.simulation.metad_surface import sum_surface_again

        try:
            said = sum_surface_again(Path(self.output_dir).parent, self.output_dir,
                                     temperature_K=run_temperature(Path(self.output_dir)))
        except Exception as exc:  # noqa: BLE001 - the analyses do not depend on it
            logger.warning("The surface made with the run was not summed again: %s", exc)
            return
        if said:
            logger.info("%s", said)

    def _build_plan(
        self,
        include: list[str] | None,
        exclude: list[str] | None,
        options: dict[str, dict[str, Any]] | None = None,
        *,
        said: bool = True,
    ) -> list[str]:
        """The analyses to run, in order. ``said=False`` for a plan that is only
        recorded beside the one that runs: what it leaves out is not said."""
        all_names = list(_REGISTRY.keys())
        without_hydrogens: dict[str, str] = {}
        fitted: list[str] = []
        has_ligand = bool(self.ligand_resname)

        has_water = any(
            residue.name.upper() in _WATER_RESIDUES
            for residue in self.traj.topology.residues
        ) if getattr(self, "traj", None) is not None else True

        def _ligand_ok(name: str) -> bool:
            """Ligand-only analyses run by default only when a ligand exists."""
            cls = _REGISTRY[name]
            return has_ligand or not getattr(cls, "requires_ligand", False)

        def _umbrella_ok(name: str) -> bool:
            """An umbrella result exists only where an umbrella study ran.

            The free energy along the coordinate is what such a study is for,
            and it belongs with the analyses rather than as a JSON file
            nothing reads. But there is nothing to draw for an ordinary run,
            and an analysis that fails on every unbiased trajectory would
            turn a missing study into a failed phase.

            The study writes `pmf.json` at its own root, beside the runs
            rather than inside any one of them, because it is the answer
            from all the windows together. How far that is from here
            depends on the layout: a single run is flat, so it is one
            level up from `<run>/analysis`; a study with windows puts each
            under `runs/<id>/`, which is two levels further, three in all.

            The ladder stopped at two, and an umbrella study always has
            windows -- so the gate held for the one layout an umbrella
            study never uses and failed for the one it always does. Every
            `requires_umbrella` analysis was dropped from the default plan
            of every umbrella study, and `False` is also what an ordinary
            run returns, so nothing said so.
            """
            cls = _REGISTRY[name]
            if not getattr(cls, "requires_umbrella", False):
                return True
            here = Path(self.output_dir)
            # Erring long rather than short: a false positive runs the
            # analysis, which refuses with a message naming what it wanted.
            # A false negative drops it from the plan in silence, which is
            # the failure above.
            study = next((parent for parent in (
                here, here.parent, here.parent.parent, here.parent.parent.parent)
                if (parent / "pmf.json").is_file()), None)
            if study is None:
                return False
            # One an earlier version made of other runs than it says is
            # withheld by whatever reads it, and is not every window's error.
            from fastmdxplora.simulation.umbrella import free_energy_as_read

            try:
                record = json.loads((study / "pmf.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return True
            return not (isinstance(record, dict)
                        and free_energy_as_read(study, record).get("withheld"))

        def _metadynamics_ok(name: str) -> bool:
            """A surface exists only where a metadynamics run produced one.

            Read from the record beside the run rather than from the config,
            so a study that asked for metadynamics and refused a surface is
            told apart from one that never ran it.
            """
            cls = _REGISTRY[name]
            if not getattr(cls, "requires_metadynamics", False):
                return True
            here = Path(self.output_dir)
            return any(
                (parent / "metadynamics_surface.json").is_file()
                or (parent / "simulation" / "metadynamics_surface.json").is_file()
                for parent in (here, here.parent))

        def _fold_ok(name: str) -> bool:
            """A fold analysis needs a chain long enough to have one.

            Q reports the fraction of native tertiary contacts retained, and
            a tripeptide has no residue pair far enough apart in sequence to
            make one. Reported as an error, that read as an analysis that
            broke rather than one that did not apply.
            """
            cls = _REGISTRY[name]
            if not getattr(cls, "requires_tertiary_structure", False):
                return True
            traj = getattr(self, "traj", None)
            if traj is None:
                return True
            # The separation the analysis will run with -- the one asked for,
            # else its own default. The plan was built before the options
            # were read, so the gate took a class attribute no analysis
            # declares and fell back to 4: a separation of 10 on six residues
            # was planned and then failed, and a separation of 2 on four was
            # left out though it would have run.
            separation = _separation_for(cls, (options or {}).get(name) or {})

            # The solute's residues, not the box's. A solvated tripeptide has
            # 529 residues counting water, so counting them all let the gate
            # through and the analysis then sliced to the solute and found
            # three -- the exact number the gate was meant to catch. The
            # analysis's own comment says as much: it slices first because a
            # solvated system has thousands of water residues.
            try:
                protein = traj.topology.select("protein")
                residues = (traj.atom_slice(protein).n_residues
                            if len(protein) else traj.n_residues)
            except Exception:  # noqa: BLE001 - a selection this cannot make
                residues = traj.n_residues
            return residues > separation

        def _alignable(name: str) -> bool:
            """A superposition needs three atoms to be defined.

            Alanine dipeptide has one CA, which is what RMSD and RMSF align
            on by default. MDTraj printed "UNCONVERGED ROTATION MATRIX.
            RETURNING IDENTITY" once per frame from its C extension -- so a
            window's log filled with thousands of lines of it -- and returned
            distances measured against no alignment at all, which look like
            results and are not.

            Reported as inapplicable rather than attempted, in the same way a
            chain too short to have a fold is: the analysis did not break, it
            does not apply to a molecule this small.
            """
            cls = _REGISTRY[name]
            needed = int(getattr(cls, "min_atoms_to_align", 0) or 0)
            if needed <= 0:
                return True
            traj = getattr(self, "traj", None)
            if traj is None:
                return True
            selection = getattr(cls, "default_selection", None)
            if not selection:
                return True
            try:
                matched = len(traj.topology.select(selection))
            except Exception:  # noqa: BLE001 - a selection this cannot make
                return True
            return matched >= needed

        def _steered_ok(name: str) -> bool:
            """A pull's record exists only where a steered run produced one."""
            cls = _REGISTRY[name]
            if not getattr(cls, "requires_steered", False):
                return True
            here = Path(self.output_dir)
            return any(
                (parent / "steered_work.json").is_file()
                or (parent / "simulation" / "steered_work.json").is_file()
                for parent in (here, here.parent))

        def _amide_ok(name: str) -> bool:
            """An N--H order parameter needs the H.

            A structure prepared without hydrogens has no amide vector to
            measure, and neither does a united-atom model. Refusing at
            compute time turned "this system has no hydrogens" into a
            failed analysis rather than one the system does not pose a
            question for, which is the same category error the water gate
            above exists to avoid.
            """
            cls = _REGISTRY[name]
            if not getattr(cls, "requires_amide_hydrogens", False):
                return True
            traj = getattr(self, "traj", None)
            if traj is None:
                return True
            from fastmdxplora.analysis.order_parameters import amide_pairs
            try:
                return bool(amide_pairs(traj.topology))
            except Exception:
                return False

        def _polar_ok(name: str) -> bool:
            """A hydrogen bond is counted by its hydrogen: without one, 0 was
            given as a result."""
            traj = getattr(self, "traj", None)
            if traj is None or not getattr(_REGISTRY[name], "requires_polar_hydrogens", False):
                return True
            from fastmdxplora.analysis.connectivity import has_polar_hydrogens

            # Where no bond is known yet, the analysis makes them.
            if traj.topology.n_bonds == 0:
                return True
            protein = traj.topology.select("protein")
            if has_polar_hydrogens(traj.topology, protein if len(protein) else None):
                return True
            without_hydrogens[name] = "protein" if len(protein) else "molecules"
            return False

        def _planned(names: list[str]) -> list[str]:
            if not said:
                self.default_left_out = list(without_hydrogens) + fitted
            if without_hydrogens and said:
                left, of = list(without_hydrogens), next(iter(without_hydrogens.values()))
                self.hydrogens_left_out = (
                    f"{' and '.join(left)} {'is' if len(left) == 1 else 'are'} left out: no "
                    f"nitrogen or oxygen of the {of} has a hydrogen in this trajectory, so no "
                    "hydrogen bond can be seen. A trajectory written without its hydrogens does "
                    "this: give the one that has them.")
                logger.warning("%s", self.hydrogens_left_out)
            return names

        def _solute_ok(name: str) -> bool:
            """A check of the solute against its own images needs a solute:
            the macromolecules, with what of the scope's solute is not water,
            an ion or a lipid (``image_check.solute_atoms``)."""
            cls = _REGISTRY[name]
            if not getattr(cls, "requires_solute", False):
                return True
            traj = getattr(self, "traj", None)
            if traj is None:
                return True
            from fastmdxplora.analysis.image_check import solute_atoms

            # Read as the other gates read what they need: a plan is also
            # built on an orchestrator made without its constructor.
            selection = (getattr(self, "default_selection", None)
                         or getattr(self, "scope_selection", None))
            return len(solute_atoms(traj.topology, selection)[0]) > 0

        def _box_ok(name: str) -> bool:
            """A g(r) divides by the bulk density, which needs a volume.

            A trajectory with no unit cell has none, and the curve that
            comes from assuming one is a histogram wearing the units of a
            distribution function. Left out rather than run and refused.
            """
            cls = _REGISTRY[name]
            traj = getattr(self, "traj", None)
            if name == "water_sites" and getattr(traj, FITTED, False):
                fitted.append(name)
                return False  # its waters lie in the copies of another box
            if not getattr(cls, "requires_periodic_box", False):
                return True
            if traj is None:
                return True
            if getattr(traj, "unitcell_lengths", None) is not None:
                return True
            if getattr(traj, FITTED, False):
                fitted.append(name)
            return False

        def _state_ok(name: str) -> bool:
            """Thermodynamics needs the state record, which only a FastMDXplora
            simulation phase writes. A trajectory imported from elsewhere
            brings coordinates and not the ensemble they came from, and
            that is a question it does not pose rather than one this fails
            to answer."""
            cls = _REGISTRY[name]
            if not getattr(cls, "requires_state_record", False):
                return True
            here = Path(getattr(self, "output_dir", ".") or ".")
            for parent in (here, here.parent, here.parent.parent):
                for candidate in (
                    parent / "simulation" / "energy.csv",
                    parent / "simulation" / "state_data.csv",
                    parent / "state_data.csv",
                    parent / "simulation" / "production_state.csv",
                ):
                    if candidate.is_file():
                        return True
            return False

        def _bfactor_ok(name: str) -> bool:
            """A comparison against B-factors needs a file that has them.

            A study started from a generated or minimised coordinate file
            writes zeros in that column, and a correlation against zeros is
            not a comparison. Same category as the water and amide gates:
            the system poses no question rather than failing to answer one.
            """
            cls = _REGISTRY[name]
            if not getattr(cls, "requires_crystallographic_bfactors", False):
                return True
            from fastmdxplora.analysis.bfactor_comparison import (
                has_crystallographic_bfactors)
            here = Path(getattr(self, "output_dir", ".") or ".")
            for parent in (here, here.parent, here.parent.parent):
                for candidate in (
                    parent / "setup" / "input.pdb",
                    parent / "setup" / "structure.pdb",
                    parent / "input.pdb",
                ):
                    if candidate.is_file() and has_crystallographic_bfactors(
                            candidate):
                        return True
            return False

        def _water_ok(name: str) -> bool:
            """Likewise for water. An analysis of where water sits has nothing
            to say about a system with none -- an implicit-solvent run, or a
            trajectory stripped of solvent to save space -- and refusing by
            default turned "there is no water here" into a failed phase."""
            cls = _REGISTRY[name]
            return has_water or not getattr(cls, "requires_water", False)

        def _bilayer_ok(name: str) -> bool:
            """A bilayer's area, thickness and chain order need a bilayer.

            Every protein simulation that is not in a membrane would
            otherwise refuse three analyses, and a refusal in every study
            reads as a fault. Counted, not named: a pyrophosphate ligand is
            `POP`, like OpenMM's POPC.
            """
            cls = _REGISTRY[name]
            if not getattr(cls, "requires_bilayer", False):
                return True
            traj = getattr(self, "traj", None)
            if traj is None:
                return True
            from fastmdxplora.lipids import is_bilayer

            return (getattr(traj, "unitcell_lengths", None) is not None
                    and is_bilayer(r.name for r in traj.topology.residues))

        def _named_ok(name: str) -> bool:
            """Some analyses have no subject until somebody names one.

            Every other analysis takes its subject from the trajectory --
            the protein, the ligand, the solvent -- so a default plan can
            run it and get an answer worth having. A distance between two
            groups, or a count within a shell drawn round a chosen pair,
            has no such subject: the question is which two things, and the
            trajectory does not contain it.

            Running them anyway would mean picking a pair, which is
            answering the question rather than measuring it. They are left
            out of the automatic plan and honoured wherever a study names
            them in `include`.
            """
            return not getattr(_REGISTRY[name], "requires_naming", False)

        if include is not None and exclude is not None:
            raise StudyError("Specify either `include` or `exclude`, not both.", code="analysis.option.inapplicable")

        if include is not None:
            unknown = [n for n in include if n not in _REGISTRY]
            if unknown:
                raise StudyError(
                    f"Unknown analyses in include: {unknown}. "
                    f"Available: {all_names}"
                , code="analysis.unknown")
            # Explicit include is honored as-is (even ligand analyses — they
            # will raise a clear error if no ligand is actually present).
            planned = [n for n in all_names if n in include]
            # With the check of the solute against its own images, wherever
            # there is a box and a solute: every analysis of these frames is
            # read against what it found, and a study listing its analyses
            # (as the GUI writes them) was otherwise never checked.
            if (_IMAGE_CHECK not in planned and _IMAGE_CHECK in _REGISTRY
                    and _box_ok(_IMAGE_CHECK) and _solute_ok(_IMAGE_CHECK)):
                planned.insert(0, _IMAGE_CHECK)
            return planned

        if exclude is not None:
            unknown = [n for n in exclude if n not in _REGISTRY]
            if unknown:
                raise StudyError(
                    f"Unknown analyses in exclude: {unknown}. "
                    f"Available: {all_names}"
                , code="analysis.unknown")
            if (_IMAGE_CHECK in exclude and _IMAGE_CHECK in _REGISTRY
                    and _box_ok(_IMAGE_CHECK) and _solute_ok(_IMAGE_CHECK)):
                self.image_check_left_out = IMAGE_CHECK_EXCLUDED
                logger.info("%s", IMAGE_CHECK_EXCLUDED)
            return _planned([
                n for n in all_names
                if n not in exclude and _ligand_ok(n) and _water_ok(n)
                and _amide_ok(n) and _polar_ok(n) and _bfactor_ok(n) and _state_ok(n)
                and _box_ok(n) and _named_ok(n) and _bilayer_ok(n)
                and _umbrella_ok(n) and _metadynamics_ok(n)
                and _steered_ok(n) and _fold_ok(n)
                and _alignable(n) and _solute_ok(n)
            ])

        # Default plan: everything except ligand-only analyses when there is
        # no ligand. With a ligand, the ligand analyses run automatically.
        return _planned([
            n for n in all_names
            if _ligand_ok(n) and _water_ok(n) and _amide_ok(n) and _polar_ok(n)
            and _bfactor_ok(n) and _state_ok(n) and _box_ok(n)
            and _named_ok(n) and _bilayer_ok(n) and _umbrella_ok(n)
            and _metadynamics_ok(n) and _steered_ok(n)
            and _fold_ok(n) and _alignable(n) and _solute_ok(n)])

    def _merge_options(
        self,
        plan: list[str],
        override: dict[str, dict[str, Any]] | None,
    ) -> dict[str, dict[str, Any]]:
        """Per-analysis options dict, defaults under user overrides."""
        merged: dict[str, dict[str, Any]] = {name: {} for name in plan}
        if override:
            for name, opts in override.items():
                if name not in merged:
                    continue  # ignore options targeting excluded analyses
                if not isinstance(opts, dict):
                    raise StudyError(
                        f"options[{name!r}] must be a dict, got {type(opts).__name__}"
                    , code="analysis.option.wrong_type")
                self._reject_unknown_options(name, opts)
                merged[name].update(
                    {key: value for key, value in opts.items()
                     if not str(key).startswith("_")})
        return merged

    @staticmethod
    def _accepted_options(cls: type[Analysis]) -> set[str]:
        """Every option an analysis names, its own and the base class's."""
        accepted: set[str] = set()
        for klass in cls.__mro__:
            init = klass.__dict__.get("__init__")
            if init is None:
                continue
            for param in inspect.signature(init).parameters.values():
                if param.name == "self":
                    continue
                if param.kind in (
                    inspect.Parameter.KEYWORD_ONLY,
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                ):
                    accepted.add(param.name)
        return accepted

    @classmethod
    def _reject_unknown_options(cls, name: str, opts: dict[str, Any]) -> None:
        """Refuse a setting the analysis has no name for.

        Every analysis ends its signature with ``**kwargs``, which the base
        class stores and nothing reads. A misspelled option was therefore
        accepted, ignored, and the run reported success: asking for
        ``n_clusteres`` clustered at the default and said nothing. A setting
        the user wrote and the software did not apply is worse than a stopped
        run, because it looks like an answer to the question they asked.
        """
        from fastmdxplora.config.loader import AS_RECORDED_IN_A_BLOCK

        analysis_cls = get_analysis_class(name)
        accepted = cls._accepted_options(analysis_cls)
        # What a reading of a record kept of a run is the pipeline's own,
        # as every other name beginning with an underscore is.
        unknown = sorted(set(opts) - accepted - {AS_RECORDED_IN_A_BLOCK})
        if not unknown:
            return
        raise StudyError(
            f"options[{name!r}] has no setting called "
            f"{', '.join(repr(u) for u in unknown)}. "
            f"{name} accepts: {', '.join(sorted(accepted))}."
        , code="analysis.option.inapplicable")

    @staticmethod
    def _filter_kwargs(
        cls: type[Analysis], kwargs: dict[str, Any]
    ) -> dict[str, Any]:
        """Drop kwargs that the analysis constructor doesn't accept.

        Each Analysis subclass declares its own constructor signature.
        Unrecognized kwargs are dropped rather than passed through, because
        the **options sink only collects analysis-specific options — kwargs
        for one analysis (e.g. ``ref`` for RMSD) are not valid for another
        (e.g. RMSF). The base class accepts ``selection``, ``output_dir``,
        and **options, so anything documented in the subclass docstring
        survives the filter.
        """
        sig = inspect.signature(cls.__init__)
        accepted = set(sig.parameters.keys()) - {"self"}
        # If the subclass accepts **kwargs, pass everything through.
        if any(
            p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        ):
            return dict(kwargs)
        return {k: v for k, v in kwargs.items() if k in accepted}

    @staticmethod
    def _as_setting(value: Any) -> Any:
        """A path input as a config would spell it.

        A list of trajectories stays a list; one stays a scalar. The field
        accepts both, and turning one into the other would change what the
        config says about how many pieces the run read.
        """
        if value is None:
            return None
        if isinstance(value, (list, tuple)):
            return [str(item) for item in value]
        return str(value)

    def _frame_times_where_strided_across_files(self) -> dict[str, Any]:
        """Each analysed frame's time, where it is not every stride-th frame.

        MDTraj strides each file on its own, so the frames of several files
        loaded at a stride are not evenly spaced (two files of five frames
        at stride 2 are frames 0, 2, 4, 5, 7, 9 of the run); the loader
        gives each its true time (`loading.written_frames`), and this keeps
        those times for what reads the analyses' series afterwards, the
        GUI's axes among them, which otherwise assumed even spacing.
        """
        import numpy as np

        inputs = self._trajectory_input
        stride = self._load_kwargs.get("stride")
        if not isinstance(inputs, (list, tuple)) or len(inputs) < 2 \
                or not stride or int(stride) <= 1:
            return {}
        try:
            times = np.asarray(self.traj.time, dtype=float)
        except (AttributeError, TypeError, ValueError):
            return {}
        if times.size != self.traj.n_frames or not np.all(np.isfinite(times)):
            return {}
        return {"frame_times_ps": [round(float(t), 9) for t in times]}

    def _clock(self) -> dict[str, Any]:
        """Where the frames' times are from (`file`, `given` with the
        trajectory, or the run's `record`; None with none), the first's, and
        for a file's own the usual time between two frames written."""
        import numpy as np

        first = float(self.traj.time[0]) if self.traj.n_frames else float("nan")
        if not np.isfinite(first):
            return {"from": None}
        if not self._the_file_s_clock:
            return {"from": "given" if self.interval_given else "record",
                    "first_frame_ps": round(first, 6)}
        apart = (float(np.median(np.diff(np.asarray(self.traj.time, dtype=float))))
                 / (self._load_kwargs.get("stride") or 1) if self.traj.n_frames > 1 else None)
        return {"from": "file", "first_frame_ps": round(first, 6),
                "interval_ps": None if apart is None else float(f"{apart:.4g}")}

    def _say_what_a_fit_would_spoil(self, plan: list[str]) -> None:
        """Where the frames may have been fitted, or only centred, and an
        analysis of ``plan`` needs the box."""
        said = getattr(self.traj, CENTRE_STILL, None)
        of_the_box = [name for name in plan if name == "water_sites"
                      or getattr(_REGISTRY[name], "requires_periodic_box", False)]
        if said and of_the_box:
            said = said.format(", ".join(of_the_box))
            logger.warning(said)
            setattr(self.traj, MAYBE_FITTED, said)

    def _write_manifest(self) -> None:
        """Write the phase-level analysis manifest.

        ``resolved`` holds the settings this phase decided, under their
        config names, for the run's resolved config to carry. The keys
        above it answer the same questions in this file's own shape and
        stay as they are; anything reading them already knows them.
        """
        manifest = {
            "phase": "analysis",
            "trajectory_input": (
                str(self._trajectory_input)
                if not isinstance(self._trajectory_input, (list, tuple))
                else [str(p) for p in self._trajectory_input]
            ),
            # Where that was: as typed, a relative name is another file's
            # wherever else it is read.
            "trajectory_read_at": (
                os.path.abspath(str(self._trajectory_input))
                if isinstance(self._trajectory_input, (str, Path)) else None
            ),
            # And where the study was: its own frames are known by it from
            # another's, in a copy too.
            "analysed_in": os.path.abspath(self.output_dir),
            "topology_input": (
                str(self._topology_input) if self._topology_input else None
            ),
            "load_kwargs": self._load_kwargs,
            "clock": self._clock(),
            **({"fitted_before": True} if getattr(self.traj, FITTED, False) else {}),
            **({"may_be_fitted": said} if (said := getattr(self.traj, MAYBE_FITTED, None)) else {}),
            **({"uneven_clock": said} if (said := getattr(self.traj, UNEVEN_CLOCK, None)) else {}),
            **self._frame_times_where_strided_across_files(),
            "figure_colours": self.figure_colours,
            "figure_width": self.figure_width,
            "default_selection": self.default_selection,
            "n_frames": int(self.traj.n_frames),
            "n_atoms": int(self.traj.n_atoms),
            "n_residues": int(self.traj.n_residues),
            # Protein residues apart, so the report can say "20 protein
            # residues and 7 ions" rather than "27 residues" for Trp-cage.
            "n_protein_residues": int(sum(
                1 for r in self.traj.topology.residues if r.is_protein)),
            "plan": list(self.results.keys()),
            # What a run whose config names none is given: the study's record
            # lists its plan, and this tells whether anybody asked for it.
            **({"default_plan": self.default_plan}
               if getattr(self, "default_plan", None) else {}),
            # Of the default set for a trajectory with its hydrogens, not fitted.
            **({"default_left_out": self.default_left_out}
               if getattr(self, "default_left_out", None) else {}),
            **({"image_check_left_out": self.image_check_left_out}
               if getattr(self, "image_check_left_out", None) else {}),
            **({"hydrogens_left_out": self.hydrogens_left_out}
               if getattr(self, "hydrogens_left_out", None) else {}),
            # The same facts under the names a config uses, so the run's
            # resolved config can carry them. `include` is the one that
            # matters: left unset it means "the default set of measures",
            # and which measures those are is a property of the version
            # that ran, not of the study. A release that adds one changes
            # what the unset value meant.
            "resolved": {
                "trajectory": self._as_setting(self._trajectory_input),
                "topology": self._as_setting(self._topology_input),
                # The analyses alone: the reweighting of a biased run is a
                # pass over them, not one, and a record listing it was
                # refused by `report` and `analyze --rerun`.
                "include": [name for name in self.results if name in _REGISTRY],
                "stride": self._load_kwargs.get("stride"),
                "first": self._load_kwargs.get("first"),
                "last": self._load_kwargs.get("last"),
                **({"saving_interval_ps": self._load_kwargs["saving_interval_ps"]}
                   if self.interval_given and self._load_kwargs["saving_interval_ps"] else {}),
                "selection": self.default_selection,
                "figure_colours": self.figure_colours,
                "figure_width": self.figure_width,
            },
            "results": {name: r.to_dict() for name, r in self.results.items()},
        }
        path = self.output_dir / "analysis_manifest.json"
        with path.open("w", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=2)
        logger.debug("Wrote analysis manifest: %s", path)


def _separation_for(cls: type, asked: dict[str, Any]) -> int:
    """The minimum sequence separation an analysis will use: the one asked
    for, else the default its constructor declares -- one source for that
    default rather than a copy of it here."""
    if asked.get("min_seq_separation") is not None:
        return int(asked["min_seq_separation"])
    import inspect

    try:
        declared = inspect.signature(cls.__init__).parameters["min_seq_separation"].default
    except (KeyError, TypeError, ValueError):
        return 4
    return 4 if declared is inspect.Parameter.empty else int(declared)


# The check of the solute against its own periodic images registers here,
# before any other analysis, so it is first in every plan and its finding is
# there for each analysis of the same frames.
from fastmdxplora.analysis import image_check as _image_check  # noqa: E402, F401
