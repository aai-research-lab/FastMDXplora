"""Analysis-phase entry point used by the project-level orchestrator.

The project-level :class:`fastmdxplora.FastMDXplora` orchestrator imports
``run`` from this module and calls it during the analysis phase. The
function is a thin adapter: it converts the project-level conventions
(orchestrator instance, phase output directory) into the analysis-level
orchestrator's API and returns the list of artifact paths.

Users who want the analysis layer directly should import
:class:`fastmdxplora.AnalysisOrchestrator` instead of using this function.
"""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastmdxplora.analysis.orchestrator import (
    AnalysisOrchestrator,
    available_analyses,
)
from fastmdxplora.utils.logging import get_logger

if TYPE_CHECKING:
    from fastmdxplora.orchestrator import FastMDXplora

logger = get_logger("analysis")


def _row_status(result: Any) -> str:
    """How an analysis's row says it ended. A bias that could not be undone has
    a record that says so, and was printed "ok" beneath "Not reweighted"."""
    undone = isinstance(result.data, dict) and result.data.get("applies") is False
    return "skipped" if undone and result.status == "ok" else str(result.status)


def __getattr__(name: str):
    """Lazy module-level attributes.

    ``AVAILABLE_ANALYSES`` is computed on demand so the registry is fully
    populated (analyses register themselves on import) by the time the
    attribute is read.
    """
    if name == "AVAILABLE_ANALYSES":
        return available_analyses()
    raise AttributeError(name)


def study_trajectory(project_root: Path) -> tuple[Path | None, Path | None]:
    """An extended study's joined trajectory and its topology, where it has
    one; otherwise ``(None, None)``.

    Analysed again in place, an extended study is its pieces, not its first
    one. The join used to say so by writing the joined trajectory's path
    into the study's resolved config, which then carried it to any study run
    from that file: a new study would simulate and analyse the old one's
    trajectory. The study's own folder says it instead.

    Its files' times say nothing: a study simulated again in place has its
    join and its pieces moved aside first (`replaced.outputs_of`), and a
    copy (cp, rsync, scp from a cluster) gives each file the time it was
    copied, so a first piece newer than its join was a copy of a study,
    analysed as its first piece alone (1,000 of 10,000 frames). A topology
    the join names in the study's old folder, where it was moved or copied
    from, is read in the study's own.

    In a read held to the study (`record_access`), a record of the join, the
    first piece's trajectory or the topology the join names that the read
    refuses raises `OutsideWorkspace`: not read is not a study of one run.
    """
    import json

    from fastmdxplora import record_access as _records
    from fastmdxplora.refusals import OutsideWorkspace
    from fastmdxplora.simulation.pipeline import _may_look, _refuse

    root = Path(project_root)
    joined = root / "joined" / "production.dcd"
    record = root / "joined" / "joined.json"
    own = root / "simulation" / "production.dcd"
    try:
        # A record of the join a held read refused (`pipeline._refused`) was
        # not read: the study is not thereby a study of one run. The record
        # first, which says what the join is, so it is the one named.
        _refuse(record, joined)
        if not (_records.is_file(joined) and _records.is_file(record)
                and _records.stat(joined).st_size > 0):
            return None, None
        _refuse(own)
        said = json.loads(_records.read_text(record, encoding="utf-8"))
        named, was = said.get("topology"), said.get("trajectory")
    except OutsideWorkspace:
        raise
    except (OSError, ValueError, AttributeError):
        return None, None
    topology = Path(str(named)) if named else None
    if topology is not None and was:
        # Named in the study's folder as it was when joined (its joined
        # trajectory's): read in the study's own.
        try:
            topology = root / topology.relative_to(Path(str(was)).parent.parent)
        except ValueError:
            pass
    # The topology the join names is looked at only where a held read may
    # look (`pipeline._may_look`).
    if topology is not None:
        _refuse(topology)
    return joined, (topology if topology is not None and _may_look(topology)
                    and _records.is_file(topology) else None)


def own_frames(project_root: Path) -> tuple[Path, Path]:
    """The trajectory a study's analysis reads with none named, and its
    topology: its pieces joined, else its own production, there or not."""
    root = Path(project_root)
    joined, topology = study_trajectory(root)
    if topology is None:
        # The topology that matches the trajectory, where the two differ.
        # `save_selection` defaults to leaving the solvent out, so the file
        # beside the trajectory describes fewer atoms than the prepared system
        # does, and loading a subset against the full topology is not a
        # near-miss: it is an atom-count mismatch that stops the phase, or
        # worse a silent misalignment wherever the counts happen to agree.
        saved = root / "simulation" / "trajectory_topology.pdb"
        topology = saved if saved.is_file() else root / "simulation" / "topology.pdb"
    return joined or root / "simulation" / "production.dcd", topology


def _a_copy_of(trajectory: Path, own: Path) -> bool:
    """Whether the one file is a copy of the other, byte for byte."""
    import filecmp

    try:
        return filecmp.cmp(trajectory, own, shallow=False)
    except OSError:
        return False


def _another_study_s(topology: Path, root: Path) -> bool:
    """Whether ``topology`` is one another study's simulation wrote."""
    from fastmdxplora.config.recorded import the_study_that_ran

    home = the_study_that_ran(Path(topology).with_name("production.dcd"))
    return (home is not None and home.resolve() != root.resolve()
            and Path(topology).name in ("topology.pdb", "trajectory_topology.pdb"))


def frames_from_elsewhere(project_root: Path) -> str | None:
    """The trajectory the analyses of a study that simulated were made from,
    where it is not one the study ran; else None."""
    read, own = _whose_frames(project_root)
    return read if own is False else None


def frames_not_told(project_root: Path) -> str | None:
    """The same, where it cannot be told whether it was the study's own."""
    read, own = _whose_frames(project_root)
    return read if own is None else None


def _whose_frames(project_root: Path) -> tuple[str, bool | None]:
    """The trajectory a study's analyses read, and whether it was its own, by
    the analysis's manifest: that says where it read, and where the study was
    as it did. True for a study with nothing to judge."""
    from fastmdxplora import record_access as _records
    from fastmdxplora.config.recorded import _analysis_said, is_its_own

    root = Path(project_root).absolute()
    if not _records.is_file(root / "simulation" / "simulation_parameters.json"):
        return "", True
    said = _analysis_said(root)
    read = said.get("trajectory_read_at") or said.get("trajectory_input")
    if not isinstance(read, str) or not Path(read).is_absolute():
        return "", True  # As typed, from a folder no record names.
    own = own_frames(root)[0]
    try:
        if own.is_file() and Path(read).is_file() and own.samefile(read):
            return read, True
        found = is_its_own(read, root, phases=("analysis",))
        typed = said.get("trajectory_input")
        if found is None and isinstance(typed, str) and typed != read:
            found = is_its_own(typed, root, phases=("analysis",))
        return read, found
    except (OSError, RuntimeError, ValueError):
        return read, True


def run(
    *,
    orchestrator: "FastMDXplora",
    output_dir: Path,
    trajectory: str | None = None,
    topology: str | None = None,
    ligand_resname: str | None = None,
    include: list[str] | None = None,
    exclude: list[str] | None = None,
    options: dict[str, dict[str, Any]] | None = None,
    selection: str | None = None,
    select_atoms: str | None = None,
    scope: str = "solute",
    figure_colours: str | None = None,
    figure_width: str | None = None,
    stride: int | None = None,
    first: int | None = None,
    last: int | None = None,
    saving_interval_ps: float | None = None,
    **_extra: Any,
) -> list[str]:
    """Adapter from the project-level orchestrator to AnalysisOrchestrator.

    Resolves trajectory/topology paths (defaulting to the simulation phase
    outputs), instantiates an :class:`AnalysisOrchestrator`, runs the
    planned analyses, and returns the list of artifact paths relative to
    ``output_dir``.

    If the resolved trajectory does not exist on disk, the adapter writes
    a "deferred" manifest and returns gracefully. This keeps report-only
    and partial-pipeline workflows runnable while clearly recording the
    missing input.
    """
    import json

    # One word for a selection expression, whichever phase is asking. The
    # collective-variable blocks take `select_atoms`; an analysis taking a
    # different word for the same string would put the general name back
    # where it started, which is a thing to look up.
    if select_atoms is not None and selection is None:
        selection = select_atoms

    # Where the study is, whatever folder the command was given from: its
    # own files are recorded at their paths (`analysis.trajectory` in the
    # resolved config), not relative to where the command ran.
    project_root = Path(orchestrator.output_dir).absolute()
    joined_trajectory, joined_topology = study_trajectory(project_root)
    own_path, own_topology = own_frames(project_root)
    traj_path = Path(trajectory) if trajectory else own_path
    if topology:
        top_path = Path(topology)
    elif trajectory:
        saved = project_root / "simulation" / "trajectory_topology.pdb"
        top_path = (saved if saved.is_file()
                    else project_root / "simulation" / "topology.pdb")
        if traj_path.is_file() and not top_path.is_file():
            top_path = _topology_of_ones_own(traj_path)
    else:
        top_path = own_topology
    a_copy = False
    if trajectory and own_path.is_file() and Path(traj_path).is_file():
        if not Path(traj_path).samefile(own_path) and _a_copy_of(traj_path, own_path):
            # Read by the run's own clock, which a DCD does not hold.
            a_copy = True
            logger.info("%s is a copy of this study's own trajectory, and is read as it.",
                        traj_path)
        elif not Path(traj_path).samefile(own_path):
            within = Path(traj_path).resolve().is_relative_to(project_root.resolve())
            logger.warning(
                "The analyses read %s, which is %s. To go back to its own: "
                "fastmdx analyze --output %s --rerun --trajectory %s",
                traj_path, "not the study's whole trajectory" if within
                else "not this study's own trajectory",
                shlex.quote(str(project_root)), shlex.quote(str(own_path)))
        elif topology and _another_study_s(top_path, project_root):
            # Its own frames named over a record that gave another study's.
            logger.info("Read with this study's own topology, %s, not another study's, %s.",
                        own_topology, top_path)
            top_path = own_topology

    presenter = getattr(orchestrator, "_presenter", None)
    interval, given = _interval_to_read_with(
        project_root, own_path if a_copy else traj_path, own_path, saving_interval_ps)
    _refuse_an_interval_the_file_denies(traj_path, top_path, saving_interval_ps)

    # A study that asked for no production (`duration_ns: 0`) has nothing to
    # analyse, and says so as a skip with its reason rather than as a
    # deferral waiting for a trajectory that will never come.
    if not Path(traj_path).exists() and _production_was_zero(project_root):
        from fastmdxplora.orchestrator import PhaseSkipped

        reason = ("the study equilibrated only, with no production, so there "
                  "is no trajectory to analyse")
        manifest_path = output_dir / "analysis_manifest.json"
        with manifest_path.open("w", encoding="utf-8") as fh:
            json.dump({"phase": "analysis", "status": "skipped", "note": reason},
                      fh, indent=2)
        raise PhaseSkipped(reason, ["analysis_manifest.json"])

    # Graceful degradation when the simulation phase hasn't produced
    # a real trajectory yet.
    if not Path(traj_path).exists():
        deferred = {
            "phase": "analysis",
            "status": "deferred",
            "note": (
                "No trajectory found at the expected path; the simulation "
                "phase has not produced the trajectory needed for analysis. "
                "Run the simulation phase first, or pass explicit "
                "`analysis.trajectory` and `analysis.topology` paths."
            ),
            "expected_trajectory": str(traj_path),
            "expected_topology": str(top_path),
        }
        manifest_path = output_dir / "analysis_manifest.json"
        with manifest_path.open("w", encoding="utf-8") as fh:
            json.dump(deferred, fh, indent=2)
        logger.debug("analysis: trajectory not found, deferring (wrote %s)", manifest_path)
        if presenter:
            presenter.info("(no trajectory available — analysis deferred)")
        return ["analysis_manifest.json"]

    # Detect a ligand from the setup manifest so scope-based selections can
    # include it (solute = protein + ligand) and so ligand-specific analyses
    # know the residue name. Absent or unreadable manifest -> no ligand.
    resolved_ligand_resname = (
        ligand_resname or _detect_ligand_resname(project_root)
    )

    ao = AnalysisOrchestrator(
        trajectory=str(traj_path),
        topology=str(top_path) if top_path is not None else None,
        output_dir=output_dir,
        selection=selection,
        scope=scope,
        ligand_resname=resolved_ligand_resname,
        stride=stride,
        first=first,
        last=last,
        saving_interval_ps=interval,
        # A study's own frames are as its run wrote them.
        as_simulated=not trajectory,
        figure_colours=figure_colours,
        figure_width=figure_width,
    )

    if ligand_resname:
        _refuse_a_ligand_not_there(ao.traj.topology, ligand_resname)
    ao.interval_given = given
    # The run's own gone, a part of it beside it is not taken for the whole.
    ao.the_run_s_file = not trajectory or (
        own_path.is_file() and Path(traj_path).samefile(own_path))
    ao.frames_of_another_run = bool(
        trajectory and own_path.is_file() and not Path(traj_path).samefile(own_path)
        # One in the study's folder is taken for its own, whole or a part.
        and not Path(traj_path).resolve().is_relative_to(project_root.resolve()))

    if presenter:
        presenter.info(
            f"Loading trajectory... {ao.traj.n_frames} frames, "
            f"{ao.traj.n_atoms} atoms, {ao.traj.n_residues} residues"
        )

    results = ao.run(include=include, exclude=exclude, options=options)
    if (not trajectory and joined_trajectory is not None
            and stride is None and first is None and last is None
            and all(r.status != "error" for r in results.values())):
        # The joined trajectory analysed whole, as the study (`fastmdx
        # analyze --rerun`): the analyses a join left owed have run, so a
        # resume does not join and analyse the study again at every call.
        # The join's own analysis names the trajectory, and its marker goes
        # once its report has run too (`resume._join_and_analyse`).
        from fastmdxplora.simulation.resume import ANALYSIS_OWED

        (project_root / "joined" / ANALYSIS_OWED).unlink(missing_ok=True)

    # Per-analysis status rows, aligned to the longest analysis name.
    if presenter and results:
        name_width = max(len(n) for n in results)
        for name, r in results.items():
            # Elapsed time per analysis: best-effort from started/finished_at
            elapsed = 0.0
            if r.started_at and r.finished_at:
                from datetime import datetime as _dt

                try:
                    t0 = _dt.fromisoformat(r.started_at.replace("Z", "+00:00"))
                    t1 = _dt.fromisoformat(r.finished_at.replace("Z", "+00:00"))
                    elapsed = (t1 - t0).total_seconds()
                except ValueError:
                    elapsed = 0.0
            path = (
                r.output_dir.relative_to(orchestrator.output_dir).as_posix()
                if r.output_dir else f"analysis/{name}/"
            )
            status = _row_status(r)
            presenter.analysis_table_row(
                name, status, path + "/", elapsed, name_width=name_width,
                reason=r.message if status != "ok" else None,
            )
        # Why the figures say how many independent samples a mean rests on,
        # and why interactions are typed rather than counted.
        if any(r.status == "ok" for r in results.values()):
            presenter.explanation("convergence")
        if getattr(results.get("pl_interactions"), "status", None) == "ok":
            presenter.explanation("interactions")

    artifacts: list[str] = []
    for r in results.values():
        paths = r.artifacts or [
            p for p in (r.data_path, r.figure_path, r.options_path) if p is not None
        ]
        for p in paths:
            if p is not None:
                try:
                    artifacts.append(p.relative_to(output_dir).as_posix())
                except ValueError:
                    artifacts.append(str(p))
    artifacts.append("analysis_manifest.json")
    return artifacts


def _topology_of_ones_own(trajectory: Path) -> Path | None:
    """The topology of a trajectory given with none: None where the file holds
    its own, or the PDB file named as it is, beside it."""
    from fastmdxplora.analysis.loading import SELF_TOPOLOGY_FORMATS, TrajectoryLoadError

    beside = trajectory.with_suffix(".pdb")
    if trajectory.suffix.lower() in SELF_TOPOLOGY_FORMATS:
        return None
    if beside.is_file():
        return beside
    raise TrajectoryLoadError(
        f"{trajectory.name} holds coordinates and no atom names, and no topology was given with "
        "it. Give --topology (`analysis.topology`): a PDB file of the same atoms in the same "
        "order, such as the first frame saved as PDB.",
        code="analysis.trajectory.no_topology",
        step="Give --topology (`analysis.topology`), a PDB file of the same atoms in the "
             "same order.")


def _interval_to_read_with(project_root: Path, trajectory: Path, own: Path,
                           stated: float | None) -> tuple[float | None, bool]:
    """The time between frames, and whether it is the one stated.

    A run has it in its record, whichever study's its frames are, and a join
    beside it. Any other file, one in the study's folder too, has the one
    stated."""
    from fastmdxplora.config.recorded import the_study_that_ran
    from fastmdxplora.simulation.runner import chose_its_own_step

    is_own = own.is_file() and trajectory.is_file() and trajectory.samefile(own)
    ran = project_root if is_own else the_study_that_ran(trajectory)
    recorded = _saving_interval_ps(ran, trajectory=trajectory)
    if stated is None:
        return recorded, False
    if recorded is None and ran is not None and chose_its_own_step(ran / "simulation"):
        logger.warning(
            "`analysis.saving_interval_ps` is not used: this run's integrator chose its own "
            "step, so its frames are not a fixed time apart.")
        return None, False
    if recorded is None:
        return float(stated), True
    if abs(recorded - float(stated)) > 1e-3 * recorded:
        logger.warning(
            "The run that wrote these frames has one every %g ps in its record, and that is "
            "used, not `analysis.saving_interval_ps` (%g ps), which is for a trajectory of "
            "your own.", recorded, float(stated))
    return recorded, False


def _refuse_an_interval_the_file_denies(trajectory: Path, topology: Path | None,
                                        stated: Any) -> None:
    """A file with a clock of its own is read by it; one stated beside it, and
    another, would be left unused with nothing said. Asked of its first frames,
    before anything is cleared for the analysis."""
    import numpy as np

    from fastmdxplora.analysis.loading import FORMATS_THAT_CARRY_A_CLOCK, TrajectoryLoadError
    from fastmdxplora.utils import suppress_native_output

    if not stated or trajectory.suffix.lower() not in FORMATS_THAT_CARRY_A_CLOCK:
        return
    import mdtraj as md

    try:
        with suppress_native_output():
            times = np.asarray(next(iter(md.iterload(
                str(trajectory), chunk=10,
                **({"top": str(topology)} if topology is not None else {})))).time, dtype=float)
    except Exception:  # noqa: BLE001 - loading it says what is wrong with it
        return
    if len(times) < 2 or not np.all(np.isfinite(times)) or np.allclose(times, times[0]):
        return
    # The middle one of the steps: a gap where two runs were joined is not one.
    found, used = float(np.median(np.diff(times))), float(stated)
    if abs(found - used) > 0.01 * used + 2 * float(np.spacing(np.float32(times[-1]))):
        raise TrajectoryLoadError(
            f"`analysis.saving_interval_ps` is {used:g} ps, and {trajectory.name} itself gives "
            f"{found:g} ps between frames. Leave the setting out to read the file's times.",
            code="analysis.trajectory.has_its_clock",
            step="Leave `analysis.saving_interval_ps` out, to read the file's own times.")


def _saving_interval_ps(project_root: Path | None, *, trajectory: str | Path | None = None) -> float | None:
    """Picoseconds between saved frames, from the run's own record.

    DCD does not carry this through MDTraj, so without it every time series
    is drawn against a frame index labelled "Time (ns)" -- see
    ``loading._with_a_real_clock``. The simulation phase records both halves
    of the answer already and neither had a reader.

    The reporter interval is preferred over the summary fields because it is
    what the reporter was actually configured with, and stays right when a
    run stops early: ``duration_ns_actual`` and ``n_production_frames`` are
    both counted from the steps production ran, so their ratio is also
    correct, but it is a reconstruction where the first is a setting.

    ``None`` where neither is recorded -- a foreign trajectory, or a run from
    before this was written -- which the loader turns into a frame axis
    rather than an invented one. ``None`` too for a run whose integrator
    chose its own step (`variable_langevin`, `variable_verlet`): its frames
    are a fixed number of steps apart, not a fixed time.
    """
    import json

    from fastmdxplora.simulation.runner import chose_its_own_step

    if project_root is not None and chose_its_own_step(project_root / "simulation"):
        return None

    # A joined trajectory says its own spacing, which is the one to use: its
    # first segment may have been killed and never written the run's record.
    if trajectory is not None:
        beside = Path(trajectory)
        for record_path in (beside.with_suffix(beside.suffix + ".join.json"),
                            beside.parent / "joined.json"):
            try:
                joined = json.loads(record_path.read_text(encoding="utf-8"))
                if float(joined.get("saving_interval_ps") or 0) > 0:
                    return float(joined["saving_interval_ps"])
            except (OSError, ValueError, TypeError):
                continue

    if project_root is None:
        return None
    manifest = project_root / "simulation" / "simulation_parameters.json"
    try:
        record = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    params = record.get("parameters") or {}
    # The resolved value first: where no interval was set, the parameter is
    # the null that was asked for and the resolved one is what was written.
    steps = ((record.get("resolved") or {}).get("trajectory_interval_steps")
             or params.get("trajectory_interval_steps"))
    timestep_fs = params.get("timestep_fs")
    try:
        if steps and timestep_fs:
            interval = float(steps) * float(timestep_fs) / 1000.0
            if interval > 0:
                return interval
    except (TypeError, ValueError):
        pass

    frames = record.get("n_production_frames")
    duration_ns = record.get("duration_ns_actual")
    try:
        if frames and duration_ns:
            interval = float(duration_ns) * 1000.0 / float(frames)
            if interval > 0:
                return interval
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    return None


def _refuse_a_ligand_not_there(topology: Any, given: str) -> None:
    """Refuse a ligand named that the trajectory does not hold: the analyses
    that take their atoms from `scope` left it out without a word."""
    from fastmdxplora.ligand_detection import detect_ligands
    from fastmdxplora.refusals import StudyError

    missing = set(str(given).split()) - {str(residue.name) for residue in topology.residues}
    if not missing:
        return
    found = detect_ligands([(str(r.chain.index), str(r.name), str(r.resSeq))
                            for r in topology.residues], include_cofactors=True)["resnames"]
    raise StudyError(
        f"`analysis.ligand_resname` names {' and '.join(sorted(missing))}, which "
        "this trajectory does not hold. "
        + (f"What it holds that could be a ligand: {', '.join(found)}." if found else
           "It holds nothing that could be a ligand."),
        code="analysis.selection.empty", expression=str(given), role="ligand")


def _detect_ligand_resname(project_root: Path) -> str | None:
    """Read the ligand residue name from the setup manifest, if present.

    Returns the ligand name recorded under
    ``resolved_forcefield.ligand.name`` in ``setup/setup_parameters.json``,
    or ``None`` if there is no ligand or the manifest can't be read. For a
    run given `setup_from`, the manifest is the named system's.
    """
    import json

    from fastmdxplora.simulation.pipeline import setup_records_of

    records = setup_records_of(project_root)
    if records is None:
        return None
    manifest = records / "setup_parameters.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ligand = data.get("resolved_forcefield", {}).get("ligand")
    if not ligand:
        return None
    name = ligand.get("name")
    if isinstance(name, list):
        # Several ligands: one selection naming each, `resname AAA L01`.
        name = " ".join(str(n) for n in name if n)
    return str(name) if name else None


def nothing_to_analyse(project_root: Path, options: dict[str, Any]) -> str | None:
    """Why the analysis asked for on its own would find nothing to read, or
    None: asked before anything is moved or cleared for it.

    It wrote that it was deferred and was said complete, its earlier results
    cleared first where it was forced; a mistyped `analysis.trajectory` read
    the same. A study with no production is skipped with its reason. What a
    trajectory of one's own lacks raises its own refusal."""
    for key in ("trajectory", "topology"):
        named = options.get(key)
        if named and not Path(str(named)).is_file():
            return (f"`analysis.{key}` names {named}, which is not a file that is there. A "
                    "relative path is read from where fastmdx was run.")
    root = Path(project_root).absolute()
    if options.get("trajectory"):
        trajectory, topology = Path(str(options["trajectory"])), options.get("topology")
        if topology is None and not any((root / "simulation" / one).is_file() for one in (
                "trajectory_topology.pdb", "topology.pdb")):
            topology = _topology_of_ones_own(trajectory)
        _refuse_an_interval_the_file_denies(
            trajectory, None if topology is None else Path(str(topology)),
            options.get("saving_interval_ps"))
        return None
    path = study_trajectory(root)[0] or root / "simulation" / "production.dcd"
    if (path.is_file() and path.stat().st_size) or _production_was_zero(root):
        return None
    said = "is empty" if path.is_file() else "is not there"
    return (f"{project_root} has no trajectory to analyse: {path} {said}. Simulate the study "
            "first (`fastmdx simulate`, or `fastmdx resume` where it stopped); for a "
            "trajectory of your own, name it and its topology.")


def _production_was_zero(project_root: Path) -> bool:
    """Whether the run's record says it ran no production steps."""
    import json

    record = Path(project_root) / "simulation" / "simulation_parameters.json"
    try:
        resolved = json.loads(record.read_text(encoding="utf-8")).get("resolved") or {}
    except (OSError, ValueError, AttributeError):
        return False
    return isinstance(resolved, dict) and resolved.get("production_steps") == 0
