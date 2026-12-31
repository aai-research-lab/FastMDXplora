"""Putting the pieces back together, and refusing where they do not fit.

A segmented run leaves one directory per segment, which is right:
appending into a single file would leave a crashed segment's half-written
frames in the middle of the run's own output with no way to tell which
were good. So joining is a separate, explicit step, and the joined
trajectory is a derived artefact that looks like one.

What makes this worth a module rather than a call to ``mdconvert`` is
everything it refuses.

**A gap.** Segment three missing between two and four does not produce a
shorter trajectory. It produces a trajectory with a discontinuity in the
middle that every analysis downstream will read straight through:
equilibration detection will find a transient that is really a jump, and
a correlation time computed across it is meaningless. A gap is not a
smaller run, it is a different and silently wrong one.

**A segment that did not finish.** Its checkpoint's sidecar says so. The
seal cannot: every checkpoint is sealed as it is written, so a seal says
the file is whole, not that the run reached its end. A run whose fourth segment was
killed has four directories and three usable ones.

**Segments from different studies.** Two runs of the same length under
different settings leave directories that look alike and concatenate
without complaint. The resolved config of each says which study it was,
and they must agree.

The refusals are the point. Concatenation itself is four lines.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastmdxplora import record_access as _records
from fastmdxplora.refusals import MissingResultError, StudyError
from fastmdxplora.utils.logging import get_logger

logger = get_logger("analysis.joining")

__all__ = ["SegmentPiece", "survey_segments", "join_segments",
           "joins_beside"]


@dataclass(frozen=True)
class SegmentPiece:
    """One segment's output, as found on disk."""

    index: int
    directory: Path
    trajectory: Path | None
    finished: bool
    config_digest: str

    @property
    def usable(self) -> bool:
        return self.finished and self.trajectory is not None


def _study_it_reused(directory: Path) -> Path | None:
    """The study whose prepared system a segment simulated, found as the
    run's own record finds it: relative to the segment and by content. The
    path its config names is relative to wherever the command ran, so for a
    moved study it named nothing and the identity fell back to settings."""
    from fastmdxplora.simulation.pipeline import (
        _may_look,
        _prepared_system_recorded,
        _the_system_recorded,
        the_system_a_study_simulated,
    )

    reference = _prepared_system_recorded(directory)
    try:
        if reference is not None:
            setup = _the_system_recorded(directory, reference)
        elif _may_look(Path(directory.resolve().anchor)):
            # Killed before its record: found from the study by its name and
            # its checkpoint's system, not only from where this is run. Not in
            # a read held to the study: the name leads out of it.
            setup = the_system_a_study_simulated(directory)
        else:
            return None
    except Exception:  # noqa: BLE001 - a join reports its own reasons
        return None
    if setup is None:
        return None
    # The folder holding the study's resolved config: `<study>/setup`, or
    # `<study>/shared_setup/setup` for umbrella windows.
    for folder in (setup, *list(setup.parents)[:2]):
        config = folder / "resolved_config.yml"
        if _may_look(config) and _records.is_file(config):
            return folder
    return None


def _system_simulated(directory: Path) -> str | None:
    from fastmdxplora.simulation.pipeline import (
        _prepared_system_recorded,
        _system_in_the_checkpoint,
    )

    recorded = _prepared_system_recorded(directory)
    return (str(recorded["system_xml_sha256"]) if recorded is not None
            else _system_in_the_checkpoint(directory))


def _study_it_is_in(directory: Path) -> Path | None:
    """The study a segment is a piece of, by its place: the folder it is in,
    where both simulated the same system, by content. A path can say another
    place, and a segment killed before its record names its study by the
    folder it was in then: once the study was renamed, its pieces were said
    to be of two studies."""
    from fastmdxplora.simulation.pipeline import _may_look, system_digest

    study = directory.parent
    if re.fullmatch(r"segment-\d+", directory.name) is None or not _may_look(study):
        return None
    ran = _system_simulated(directory)
    if ran is None or not (ran == _system_simulated(study)
                           or ran == system_digest(study / "setup")):
        return None
    return study


def _apart_from(directory: Path, study: Path) -> str:
    """What a run ran at that ``study``, whose system it simulated, did not,
    as each run's own checkpoint says it: a run of the same system at another
    temperature is no piece of it, and `system.xml` holds none of this. Not
    from their configs, which can say another value than ran; but for the
    pressure of a run killed, which nothing else says. Empty where they
    agree, or where one does not say."""
    from fastmdxplora.simulation.runner import chose_its_own_step, read_checkpoint_sidecar

    here, there = (read_checkpoint_sidecar(where / "simulation" / "checkpoint.chk") or {}
                   for where in (directory, study))
    said = []
    for key in ("temperature_K", "timestep_fs"):
        try:
            one, other = float(here[key]), float(there[key])
        except (KeyError, TypeError, ValueError):
            continue
        if key == "timestep_fs" and any(chose_its_own_step(where / "simulation")
                                        for where in (directory, study)):
            continue
        if abs(one - other) > 1e-6:
            said.append(f"{key} {one:g}")
    # The study's own only from its record: its config is written again by
    # whatever is run over it, a killed piece's never is.
    held, theirs = _pressure_held(directory), _pressure_held(study, recorded=True)
    if held is not None and theirs is not None and abs(held - theirs) > 1e-3 * abs(theirs) + 1e-6:
        said.append(f"pressure_bar {held:g}")
    return ", ".join(said)


def _pressure_held(run: Path, *, recorded: bool = False) -> float | None:
    """The pressure a run's production held, in bar: as its record says, or,
    of one killed before it (not where ``recorded``), as its config asks;
    None with no barostat, or not known."""
    import yaml

    from fastmdxplora.simulation.extending import pressure_bar
    from fastmdxplora.simulation.runner import read_checkpoint_sidecar

    side = read_checkpoint_sidecar(run / "simulation" / "checkpoint.chk") or {}
    if side.get("ensemble") != "npt":
        # A constant-volume run's record gives one too, which nothing held.
        return None
    try:
        record = json.loads(_records.read_text(
            run / "simulation" / "simulation_parameters.json", encoding="utf-8"))
        if isinstance(record, dict) and "pressure_bar_used" in record:
            used = record["pressure_bar_used"]
            return None if used is None else float(used)
    except (OSError, ValueError, TypeError):
        pass
    if recorded:
        return None
    try:
        config = yaml.safe_load(_records.read_text(run / "resolved_config.yml", encoding="utf-8"))
        return float(pressure_bar(config["simulation"]))
    except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError):
        return None


def _config_digest(directory: Path, *, _depth: int = 0) -> str:
    """What study this segment was, from its own resolved config.

    Reads the settings that define the study rather than hashing the file:
    the resolved config differs between segments by design -- production
    steps, minimize, resume_from -- so hashing it whole would say every
    segment came from a different study, which is exactly backwards.

    ``directory`` is the segment directory. A run writes its resolved
    config at the root of its output directory, which for a segment is
    ``segment-NNN/resolved_config.yml``; the simulation subdirectory is
    looked in as well because that is where a hand-assembled campaign
    tends to put it.
    """
    import hashlib

    from fastmdxplora.simulation.pipeline import _may_look

    for candidate in (directory / "resolved_config.yml",
                      directory / "simulation" / "resolved_config.yml"):
        if _records.is_file(candidate):
            resolved = candidate
            break
    else:
        return ""
    try:
        import yaml

        data = yaml.load(_records.read_text(resolved, encoding="utf-8"),
                         Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
    except Exception:  # noqa: BLE001 - an unreadable config is not a study
        return ""

    simulation = dict(data.get("simulation") or {})
    # A segment that reuses another study's prepared system IS that study:
    # the same solvated box, the same water placement, the same atoms, on
    # disk. Its identity is the parent's, which is a stronger statement
    # than any comparison of settings -- and true where a comparison is
    # not, since resolving a config materialises defaults unevenly and a
    # ligand name can appear for a study that has no ligand.
    reuses = simulation.get("prepared_from") or simulation.get("setup_from")
    if reuses and _depth < 4:
        # By its place first, and only then by what its record names, which
        # says so where that is not there now.
        for find in (_study_it_is_in, _study_it_reused, lambda _piece: Path(str(reuses))):
            parent = find(directory)
            if (parent is not None and _may_look(parent) and _records.is_dir(parent)
                    and parent.resolve() != directory.resolve()):
                inherited = _config_digest(parent, _depth=_depth + 1)
                if inherited:
                    apart = _apart_from(directory, parent)
                    return f"{inherited} at {apart}" if apart else inherited
    for varies_by_design in ("production_steps", "duration_ns", "minimize",
                             "nvt_steps", "npt_steps", "resume_from",
                             "nvt_duration_ns", "npt_duration_ns",
                             # A continuation states the ensemble the parent
                             # left implicit, and names the parent it reuses
                             # the prepared system from. Both say the two are
                             # the same study rather than different ones.
                             "ensemble", "setup_from", "prepared_from",
                             # How a piece was asked for, and how it ran:
                             # the frames' spacing is compared by itself.
                             "extra_ns", "stop_when", "resume_unsealed",
                             "device_index", "checkpoint_interval_steps",
                             "trajectory_interval_steps"):
        simulation.pop(varies_by_design, None)
    # A run writes its pressure into its record as it ends, so one killed
    # left the default unsaid.
    from fastmdxplora.simulation.extending import pressure_bar

    simulation["pressure_bar"] = pressure_bar(simulation)
    simulation.pop("pressure_atm", None)

    def decided(block: Any) -> dict[str, Any]:
        """What was decided. A setting absent and a setting explicitly
        null are the same decision; resolving a config materialises some
        defaults and not others, and a digest that called those two
        studies different would refuse to join a run to its own
        continuation."""
        return {k: v for k, v in dict(block or {}).items() if v is not None}

    # A run given `setup_from` ran no setup, so its settings for one say
    # nothing of its system, which its record or its checkpoint names.
    identity = {"setup": (_system_simulated(directory) if reuses else None)
                or decided(data.get("setup")),
                "systems": data.get("systems"),
                "simulation": decided(simulation)}
    return hashlib.sha256(
        json.dumps(identity, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]


def _finished(simulation_dir: Path, *, piece: bool = False) -> bool:
    """Whether the run in `simulation_dir` reached its end.

    Read from the checkpoint's sidecar, which says so. This used to be the
    seal's presence, back when only a clean finish sealed; since every
    checkpoint is sealed as it is written, a killed run looked finished,
    the frames it wrote past its last checkpoint were kept, and the resume
    ran them again, so the joined trajectory held that stretch twice. A
    sidecar from before the sidecar said it is read by the final state,
    which only a clean finish writes. A ``piece`` (an extension) stopped at
    its last step is finished (`_at_its_last_step`).
    """
    from fastmdxplora.simulation.runner import read_checkpoint_sidecar

    side = read_checkpoint_sidecar(simulation_dir / "checkpoint.chk") or {}
    if isinstance(side.get("finished"), bool):
        return side["finished"] or (piece and _at_its_last_step(simulation_dir, side))
    return (_records.is_file(simulation_dir / "state_final.xml")
            or (not side and opened_from_a_share(simulation_dir.parent)
                and _says_how_long_it_ran(simulation_dir)))


def opened_from_a_share(run: Path) -> bool:
    """Whether ``run``, a study, a run or a piece of one, lies in a study
    opened from a share, which holds no checkpoint."""
    run = Path(run).resolve()
    studies = [run]
    if run.name.startswith("segment-"):
        studies.append(run.parent)
    studies += [study.parent.parent for study in studies if study.parent.name == "runs"]
    return any(_records.is_file(study / "shared_from.json") for study in studies)


def _says_how_long_it_ran(simulation_dir: Path) -> bool:
    """Whether the run's record says how long its production was, which only
    a run that ended writes: all a share made before checkpoints' records
    went in has to say a piece finished."""
    try:
        record = json.loads(_records.read_text(
            simulation_dir / "simulation_parameters.json", encoding="utf-8"))
        return record.get("duration_ns_actual") is not None
    except (OSError, ValueError, AttributeError):
        return False


def piece_finished(simulation_dir: Path) -> bool:
    """The one reading of whether a piece of a study (an extension,
    ``segment-NNN/simulation``) ran to its end, for the join and for every
    reader of a piece's or a run's state (`telemetry.read_study_status`,
    `lengths.last_piece_stopped`, the frames it keeps): its sidecar says it
    finished, or, written before the runner said so of a stop landing at
    its end, its checkpoint is at its last production step
    (`_at_its_last_step`)."""
    return _finished(simulation_dir, piece=True)


def planned_production_steps(simulation_dir: Path) -> int | None:
    """The production steps a run planned, as the runner planned them
    (`lengths.steps_in`, by `lengths.stage_lengths` over the run's own
    `simulation_parameters.json`), else from its `resolved_config.yml` by
    the same function. A variable-step integrator is run by this count too,
    each step of the size it chooses, so its clock is not its plan: a piece
    stopped at step 1,000 of 1,000 read 1.64 ps of a nominal 2 ps. None
    where neither is read."""
    import yaml

    from fastmdxplora.simulation.lengths import stage_lengths, steps_in

    try:
        record = json.loads(_records.read_text(simulation_dir / "simulation_parameters.json",
                                               encoding="utf-8"))
        steps = stage_lengths(record)["production"]["steps"]
        if isinstance(steps, int) and steps > 0:
            return steps
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    try:
        config = yaml.safe_load(_records.read_text(simulation_dir.parent / "resolved_config.yml",
                                                   encoding="utf-8")) or {}
        simulation = config.get("simulation") or {}
        if simulation.get("production_steps") is not None:
            return int(simulation["production_steps"])
        return steps_in(float(simulation["duration_ns"]),
                        float(simulation.get("timestep_fs") or 2.0))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, yaml.YAMLError):
        return None


def _at_its_last_step(simulation_dir: Path, side: dict[str, Any]) -> bool:
    """Whether a piece's checkpoint, written as it was stopped, is at the
    last step of its production (`planned_production_steps`): a stop landing
    in its last frame interval left a checkpoint at its full length, said
    not finished, and every join refused the piece as one that would be run
    again. By steps for a variable step too, since its plan is in steps."""
    step = side.get("step")
    if side.get("stage") != "production" or not isinstance(step, int) or isinstance(step, bool):
        return False
    planned = planned_production_steps(simulation_dir)
    return planned is not None and 0 < planned <= step


def survey_segments(root: Path | str, *,
                    trajectory_name: str = "production.dcd") -> list[SegmentPiece]:
    """What is on disk, without judging whether it joins.

    Separated from :func:`join_segments` so a caller can see the state of
    a campaign without committing to producing a file from it -- which is
    what somebody coming back to a run that stopped overnight actually
    wants first.
    """
    base = Path(root)
    pieces: list[SegmentPiece] = []
    # A study that ran in one piece and was then extended keeps its first
    # trajectory where it wrote it. Its own simulation/ is segment zero --
    # the index a campaign's first segment has -- and the extensions are
    # segment-001 onward, so nothing a run wrote is moved to make the
    # numbering tidy. A campaign that has its own segment-000 is untouched.
    own = base / "simulation"
    if _records.is_dir(own) and not _records.is_dir(base / "segment-000"):
        own_trajectory = own / trajectory_name
        if _records.is_file(own_trajectory):
            pieces.append(SegmentPiece(
                index=0, directory=base, trajectory=own_trajectory,
                finished=_finished(own), config_digest=_config_digest(base)))
    for directory in sorted(_records.glob(base, "segment-*")):
        if not _records.is_dir(directory):
            continue
        try:
            index = int(directory.name.split("-", 1)[1])
        except (IndexError, ValueError):
            continue
        simulation_dir = directory / "simulation"
        trajectory = simulation_dir / trajectory_name
        pieces.append(SegmentPiece(
            index=index,
            directory=directory,
            trajectory=trajectory if _records.is_file(trajectory) else None,
            finished=_finished(simulation_dir, piece=True),
            config_digest=_config_digest(directory),
        ))
    # By number, which is the order the pieces were run in. Names sort the
    # same only while every index has three digits: segment-1000 lists
    # before segment-101.
    pieces.sort(key=lambda piece: piece.index)
    # `segment-1` and `segment-001` are both segment one. Kept, the join
    # held whichever listed later twice over or in the wrong place, and the
    # continuation resumed from whichever `max` met first.
    seen: dict[int, list[Path]] = {}
    for piece in pieces:
        seen.setdefault(piece.index, []).append(piece.directory)
    twice = {index: folders for index, folders in seen.items() if len(folders) > 1}
    if twice:
        index, folders = sorted(twice.items())[0]
        names = " and ".join(("the study's own run" if f == base else f.name)
                             for f in folders)
        raise StudyError(
            f"{names} in {base} are both segment {index}, so which one is "
            "that part of the trajectory would be decided by the order the "
            "folders happen to list in. Rename or move the one that is not.",
            code="simulation.resume.segment_named_twice", path=str(base),
            index=index, folders=[str(f) for f in folders])
    return pieces


def refuse_pieces_of_two_studies(base: Path, pieces: list[SegmentPiece]) -> None:
    """Refuse pieces that ran under different settings: at the join, and
    before another is simulated, which could not be joined either."""
    told = [p for p in pieces if p.config_digest]
    digests = {p.config_digest for p in told}
    if len(digests) > 1:
        odd = []
        for piece in told:
            if piece.config_digest != told[0].config_digest:
                ran_at = piece.config_digest.partition(" at ")[2].replace("_K ", " (K) ").replace(
                    "_fs ", " (fs) ").replace("_bar ", " (bar) ")
                odd.append(piece.directory.name + (f", which ran at {ran_at}" if ran_at else ""))
        raise StudyError(
            f"The segments under {base} are not all from the same study: "
            f"{len(digests)} different sets of settings. Not as the first: {'; '.join(odd)}. "
            "Two runs of the "
            "same length under different settings leave directories that "
            "look alike and concatenate without complaint. Take a segment of another "
            "study out, its folder and its `.yml`, with any that was run after it.",
            code="analysis.data.absent",
            needs="segments from one study")


def segments_not_there(pieces: list[SegmentPiece]) -> list[int]:
    """The segments missing before the last one there."""
    there = {piece.index for piece in pieces}
    return sorted(set(range(max(there) + 1)) - there) if there else []


def join_segments(
    root: Path | str,
    destination: Path | str,
    *,
    topology: Path | str | None = None,
    trajectory_name: str = "production.dcd",
    keep_frames: dict[int, int] | None = None,
) -> dict[str, Any]:
    """Concatenate a segmented run into one trajectory, or refuse.

    Returns a record of what was joined, which belongs beside the output:
    a joined trajectory is derived, and a reader should be able to see how
    many pieces it came from and which segments they were without opening
    it.

    Raises
    ------
    StudyError, MissingResultError
        On a gap, an unfinished segment, or segments that are not from the
        same study. Each is a case where concatenating would succeed and
        produce something wrong.
    """
    base = Path(root)
    pieces = survey_segments(base, trajectory_name=trajectory_name)
    if not pieces:
        raise MissingResultError(
            f"No segment directories under {base}. A segmented run writes "
            "one per segment; if this study ran in a single piece its "
            "trajectory is already whole and does not need joining.",
            code="analysis.data.absent", path=str(base))

    # Gaps first, because a gap is the failure that most looks like
    # success: the pieces either side concatenate perfectly.
    gap = segments_not_there(pieces)
    if gap:
        raise StudyError(
            f"Segments {gap} are missing from {base}, so joining what is "
            "here would produce a trajectory with a jump in the middle "
            "rather than a shorter one. Every analysis downstream reads "
            "straight through that: equilibration detection would find a "
            "transient that is really a discontinuity, and a correlation "
            "time computed across it means nothing.",
            code="analysis.data.absent",
            needs=f"segments {gap}")

    limits = dict(keep_frames or {})
    # A segment that was killed holds frames written after its last
    # checkpoint -- the frames a resume runs again. Given a frame limit
    # for it, those frames are left out and the pieces meet exactly at
    # the checkpoint; without one, the overlap has nowhere to go and the
    # join refuses as before.
    unfinished = [p.index for p in pieces if not p.finished and p.index not in limits]
    if unfinished:
        raise MissingResultError(
            f"Segments {unfinished} did not finish: their checkpoints were "
            "written along the way, not at the end. Rerun them before "
            "joining; a run that stopped "
            "partway has a trajectory that ends wherever the process died, "
            "and nothing in the file says so.",
            code="simulation.resume.unsealed",
            path=str(base))

    # Before anything is written: a trajectory shorter than its run's record
    # (a full disk, a power failure, a copy cut short) is a gap too, and the
    # pieces either side of it join as perfectly as over a missing segment.
    short = _shorter_than_recorded(pieces, limits)
    refused = _in_the_way(short, pieces[-1].index)
    if refused:
        raise MissingResultError(_frames_missing_said(refused, more=False),
                                 code=FRAMES_MISSING, path=str(base))
    if short:
        whole = _joined_while_whole(
            Path(destination), sorted(piece.index for piece in pieces), limits)
        if whole is not None:
            logger.warning(
                "%s holds %s frames where its run recorded %s. The study was joined "
                "while it was whole, and that trajectory is kept.",
                short[0].trajectory.as_posix(), f"{short[0].held:,}",
                f"{short[0].recorded:,}")
            return whole
        logger.warning(
            "%s holds %s frames where its run recorded %s: the joined "
            "trajectory ends where the file does.", short[0].trajectory.as_posix(),
            f"{short[0].held:,}", f"{short[0].recorded:,}")

    without_trajectory = [p.index for p in pieces if p.trajectory is None]
    if without_trajectory:
        raise MissingResultError(
            f"Segments {without_trajectory} have no {trajectory_name}. "
            "A segment that finished without writing frames was configured "
            "not to, and joining would silently skip its time.",
            code="analysis.data.absent", path=str(base))

    refuse_pieces_of_two_studies(base, pieces)

    # One spacing throughout. A continuation left to choose its own chose
    # from its own length, so the remainder of a run wrote frames at half
    # the spacing and the joined trajectory changed its clock at the join;
    # every analysis that reads time assumes it does not.
    from fastmdxplora.simulation.resume import trajectory_interval_of
    from fastmdxplora.simulation.runner import read_checkpoint_sidecar

    intervals = {p.index: trajectory_interval_of(p.directory) for p in pieces}
    known = {index: value for index, value in intervals.items() if value is not None}
    if len(set(known.values())) > 1:
        spacing = ", ".join(f"segment {i}: every {v:,} steps" for i, v in sorted(known.items()))
        raise StudyError(
            f"The segments under {base} were written at different frame "
            f"spacings ({spacing}), so joining them would change the time a "
            "frame represents partway through the trajectory. Continue each "
            "segment at its parent's trajectory_interval_steps.",
            code="simulation.resume.interval_differs", path=str(base),
            intervals={str(i): v for i, v in sorted(known.items())})
    interval = next(iter(known.values()), None) if len(known) == len(pieces) else None
    timestep_fs = (read_checkpoint_sidecar(
        pieces[0].directory / "simulation" / "checkpoint.chk") or {}).get("timestep_fs")
    from fastmdxplora.simulation.runner import chose_its_own_step

    if chose_its_own_step(pieces[0].directory / "simulation"):
        # Its timestep is where the integrator started, not the step it
        # took: frames a fixed number of steps apart are no fixed time.
        timestep_fs = None

    import mdtraj

    # The atoms the trajectory holds, where a run says them: by default it
    # leaves out the water, and `topology.pdb` is the whole system.
    topology_path = Path(topology) if topology else next(
        (path for path in (pieces[0].directory / "simulation" / "trajectory_topology.pdb",)
         if path.is_file()), pieces[0].directory / "simulation" / "topology.pdb")
    if not topology_path.is_file():
        raise MissingResultError(
            f"No topology at {topology_path}, and a trajectory cannot be "
            "read without one.",
            code="analysis.data.absent", path=str(topology_path))

    out = Path(destination)
    out.parent.mkdir(parents=True, exist_ok=True)
    frames = 0
    # Where each segment starts, in frames of the joined file. Without this
    # the join record is a list of segment numbers that no analysis can
    # locate, and `summarise_segments` has nothing to split on. It is the
    # only thing the joined file cannot be asked for afterwards.
    joins: list[int] = []
    with mdtraj.formats.DCDTrajectoryFile(str(out), "w") as writer:
        for piece in pieces:
            if piece.index != pieces[0].index:
                joins.append(frames)
            allowed = limits.get(piece.index)
            written_here = 0
            for chunk in mdtraj.iterload(str(piece.trajectory),
                                         top=str(topology_path), chunk=500):
                if allowed is not None:
                    if written_here >= allowed:
                        break
                    if written_here + len(chunk) > allowed:
                        chunk = chunk[: allowed - written_here]
                written_here += len(chunk)
                writer.write(chunk.xyz * 10.0,
                             cell_lengths=(chunk.unitcell_lengths * 10.0
                                           if chunk.unitcell_lengths is not None
                                           else None),
                             cell_angles=chunk.unitcell_angles)
                frames += chunk.n_frames

    record = {
        "trajectory": str(out),
        "segments": [p.index for p in pieces],
        "frames": frames,
        # What was left out, and from where. A joined trajectory is
        # derived; a reader should be able to see that a killed segment
        # was cut back to its checkpoint without opening the file.
        "trimmed": {str(index): count for index, count in sorted(limits.items())},
        "joins": joins,
        # Frames its run recorded that the last segment's file no longer
        # holds, 0 for a whole one.
        "missing_at_the_end": sum(p.recorded - p.held for p in short),
        # The spacing every segment was written at, and the time a frame
        # represents, so what is analysed from this file is labelled in
        # time. None where a segment's spacing is not recorded.
        "trajectory_interval_steps": interval,
        "saving_interval_ps": (interval * float(timestep_fs) / 1000.0
                               if interval and isinstance(timestep_fs, (int, float)) else None),
        "topology": str(topology_path),
        # Stated so a reader knows this file is derived without having to
        # infer it from the directory it sits in.
        "joined_from_segments": True,
        "ran_through": False,
    }
    (out.with_suffix(out.suffix + ".join.json")).write_text(
        json.dumps(record, indent=2), encoding="utf-8")
    return record


def _joined_while_whole(joined: Path, segments: list[int],
                        limits: dict[int, int]) -> dict[str, Any] | None:
    """The record of the join already at ``joined``, where it is of these
    segments, cut as these are, with every frame it was given still in it:
    joined again after a piece lost frames, the only whole copy of them was
    written over."""
    from fastmdxplora.analysis.loading import _frames_in

    try:
        record = json.loads(_records.read_text(
            joined.with_suffix(joined.suffix + ".join.json"), encoding="utf-8"))
        same = (record["segments"] == segments and not record.get("missing_at_the_end")
                and record.get("trimmed", {}) == {
                    str(index): count for index, count in limits.items()})
        return record if same and _frames_in(joined, None) == record["frames"] else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


#: The refusal of a study a piece of which lost frames after it ran.
FRAMES_MISSING = "simulation.resume.frames_missing"


@dataclass(frozen=True)
class ShortPiece:
    """A piece whose trajectory holds fewer frames than its run recorded."""

    index: int
    trajectory: Path
    held: int
    recorded: int


def _frames_missing_said(short: list[ShortPiece], *, pieces: int = 2,
                         more: bool = True) -> str:
    """What is missing and from which file, and what to do of it: where
    ``more`` production is to follow, or the study's ``pieces`` are to be
    joined or analysed as they are."""
    import shlex

    from fastmdxplora.batch.explorer import campaign_of

    def frames(count: int) -> str:
        return f"{count:,} frame{'' if count == 1 else 's'}"

    def one(piece: ShortPiece) -> str:
        name = piece.trajectory.as_posix()
        if not _records.is_file(piece.trajectory):
            return f"{name} is not there; its run recorded {frames(piece.recorded)}"
        if not piece.held:
            return (f"{name} holds no frame that can be read; its run recorded "
                    f"{piece.recorded:,}")
        return f"{name} holds {frames(piece.held)}; its run recorded {piece.recorded:,}"

    def command(*words: str) -> str:
        return f"`{shlex.join(['fastmdx', *words])}`"

    first = min(short, key=lambda piece: piece.index)
    folder = first.trajectory.parent.parent
    study = folder if first.index == 0 else folder.parent
    several = campaign_of(study) if first.index == 0 else None
    if several is not None:
        otherwise = (f"move {folder.name} out of the study's `runs` folder and run "
                     f"{command('resume', several.as_posix())}, which runs it again")
    elif first.index == 0:
        otherwise = "run the study again in a new folder"
    else:
        otherwise = (
            f"move {folder.name} and any segment after it out of {study.as_posix()} and "
            f"run {command('resume', study.as_posix())}; if that says it finished, extend "
            "it again (`simulation.resume_from` naming it, `duration_ns` the total it had)")
    joined = study / "joined" / "production.dcd"
    analyse = command("analyze", "--rerun", "--output", study.as_posix())
    kept = ""
    if _records.is_file(joined) and _records.is_file(joined.with_name("joined.json")):
        kept = (f" What was joined before is still in {joined.as_posix()}, and "
                f"{analyse} analyses it.")
    elif pieces == 1 and first.held:
        kept = f" The frames still there can be analysed as they are, with {analyse}."
    return ("; ".join(one(piece) for piece in short) + ". "
            + ("More production cannot be joined after a gap. " if more else
               "The pieces cannot be joined over a gap. " if pieces > 1 else "")
            + ("Put the whole file back, or, where there is none, " if len(short) == 1 else
               "Put the whole files back, or, where there are none, ")
            + f"{otherwise}.{kept}")


def _in_the_way(short: list[ShortPiece], last: int) -> list[ShortPiece]:
    """Those of ``short`` a join of the study's pieces is refused for: every
    one but the ``last``, after which nothing follows, and that one too
    where it holds nothing to join."""
    return [piece for piece in short if piece.index != last or not piece.held]


def missing_at_the_end(root: Path | str) -> int:
    """Frames its last piece ran and the study's joined trajectory does not
    hold, as the join recorded; 0 for a study not joined."""
    try:
        record = json.loads(_records.read_text(
            Path(root) / "joined" / "joined.json", encoding="utf-8"))
        missing = record.get("missing_at_the_end")
    except (OSError, ValueError, AttributeError):
        return 0
    return missing if isinstance(missing, int) and not isinstance(missing, bool) else 0


def frames_missing(root: Path | str, keep_frames: dict[int, int] | None = None, *,
                   but_the_last: bool = False) -> str | None:
    """Why no piece can be joined after those of the study under ``root``:
    one of them holds fewer frames than it recorded. None where none does.

    Asked before an extension runs or anything of the study is moved, which
    the join would refuse after. ``but_the_last`` for a join of what is
    there, with nothing run after its last piece (:func:`_in_the_way`)."""
    base = Path(root)
    pieces = survey_segments(base)
    if not any(piece.index == 0 for piece in pieces):
        # Its own trajectory gone, the study's first run is no piece.
        own = base / "simulation"
        if _records.is_file(own / "checkpoint.chk"):
            pieces.insert(0, SegmentPiece(index=0, directory=base, trajectory=None,
                                          finished=_finished(own), config_digest=""))
    short = _shorter_than_recorded(pieces, keep_frames or {})
    if but_the_last and pieces:
        short = _in_the_way(short, pieces[-1].index)
    return _frames_missing_said(short, pieces=len(pieces),
                                more=not but_the_last) if short else None


def frames_held(root: Path | str) -> int:
    """Frames the study's own first piece holds now."""
    from fastmdxplora.analysis.loading import _frames_in

    return _frames_in(Path(root) / "simulation" / "production.dcd", None) or 0


def frames_cut(root: Path | str) -> int:
    """Frames a study of one piece ran and its trajectory does not hold."""
    pieces = survey_segments(Path(root))
    if len(pieces) != 1:
        return 0
    return sum(piece.recorded - piece.held for piece in _shorter_than_recorded(pieces, {}))


def _frames_of_an_older_record(folder: Path) -> int:
    """Its frames up to its checkpoint, where the checkpoint's record is from
    before it named its interval: its step may then count the equilibration
    too, which `continuation_of` takes off."""
    from fastmdxplora.simulation.resume import (
        _read_config,
        continuation_of,
        trajectory_interval_of,
    )

    config, _why = _read_config(folder / "resolved_config.yml")
    simulation = (config or {}).get("simulation") or {}
    step_ns = float(simulation.get("timestep_fs") or 2.0) * 1e-6
    interval = trajectory_interval_of(folder)
    if not interval:
        return 0
    return int(round(continuation_of(folder).production_done_ns / step_ns)) // int(interval)


def _frames_it_ended_with(folder: Path) -> int | None:
    """The frames a run said it wrote as it ended, where its checkpoint left
    no record of itself to count from."""
    try:
        record = json.loads(_records.read_text(
            folder / "simulation" / "simulation_parameters.json", encoding="utf-8"))
        frames = record.get("n_production_frames")
    except (OSError, ValueError, AttributeError):
        return None
    return frames if isinstance(frames, int) and not isinstance(frames, bool) else None


#: The formats whose frames are counted from the file alone.
_COUNTED = (".dcd", ".xtc", ".trr", ".nc")


def _shorter_than_recorded(pieces: list[SegmentPiece],
                           limits: dict[int, int]) -> list[ShortPiece]:
    """Each piece whose trajectory holds fewer frames than its run recorded:
    those ``limits`` keeps of it, else those up to its last checkpoint. A
    frame is on disk before the checkpoint of its step is written, so a run
    that was killed is never short; a file that is gone, or that holds no
    whole frame, holds 0. A piece whose step or interval is not recorded has
    nothing to compare."""
    from fastmdxplora.analysis.loading import _frames_in
    from fastmdxplora.simulation.resume import frames_before_checkpoint
    from fastmdxplora.simulation.runner import read_checkpoint_sidecar

    short = []
    for piece in pieces:
        if (piece.trajectory is None and opened_from_a_share(piece.directory)
                and not _records.is_file(piece.directory / "simulation" / "checkpoint.chk")):
            # Left out of the share, not lost: what an extension of it lacks
            # is the checkpoint, and that is what is said.
            continue
        due = limits.get(piece.index)
        if due is None:
            side = read_checkpoint_sidecar(
                piece.directory / "simulation" / "checkpoint.chk") or {}
            due = frames_before_checkpoint(piece.directory)
            if due is None and piece.finished:
                due = _frames_it_ended_with(piece.directory)
            elif due and "trajectory_interval_steps" not in side:
                due = min(due, _frames_of_an_older_record(piece.directory))
        if not due:
            continue
        where = piece.trajectory or piece.directory / "simulation" / "production.dcd"
        if Path(where).suffix.lower() not in _COUNTED:
            continue
        held = (_frames_in(Path(where), None) if piece.trajectory is not None else 0) or 0
        if held < due:
            short.append(ShortPiece(piece.index, Path(where), held, due))
    return short


def joins_beside(trajectory: Path | str) -> list[int]:
    """Where the segments of this trajectory begin, or an empty list.

    :func:`join_segments` leaves a record beside its output. This reads it,
    so a caller holding a trajectory path can find out whether it was
    joined without having to have been told.

    Empty for a trajectory that went through in one piece, which means a
    caller can pass the result straight to
    :func:`fastmdxplora.statistics.summarise_segments` without branching on
    whether a run was segmented.
    """
    path = Path(trajectory)
    record = path.with_suffix(path.suffix + ".join.json")
    from fastmdxplora.refusals import OutsideWorkspace
    from fastmdxplora.simulation.pipeline import _refuse

    _refuse(record)
    if not _records.is_file(record):
        return []
    try:
        return [int(frame)
                for frame in json.loads(_records.read_text(record, encoding="utf-8")
                                        ).get("joins", [])]
    except OutsideWorkspace:
        raise
    except (OSError, ValueError, TypeError, AttributeError):
        # An unreadable record is treated as absent rather than repaired.
        # Guessing at where the joins were would put an invented number
        # into the decision about how to read the run.
        return []
