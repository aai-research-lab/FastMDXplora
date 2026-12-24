"""What a phase run again in a study's folder replaces, and what it leaves stale.

A phase runs into a folder that already holds its output only when asked to
(`--force-overwrite`, `--rerun`; refused otherwise, `_refuse_to_overwrite`).
Its output is then replaced, and so is the output of every phase after it
that this run does not do again: a report written from the analyses before,
or analyses of the frames a simulation run again no longer has, would sit
beside results they contradict. `--force-overwrite` removes them;
`--rerun` keeps them in the study's `previous/<phase>`, in place of what was
kept there before, so one copy of each is kept and nothing piles up. Either
way, a phase left stale is said, with the command that writes it again, and
its record leaves the study's manifest until it is. An analysis is saved in
`previous/` only where it finished (`analysis_finished`): one stopped
part-way is removed with its report, never put over a finished one.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Callable, Iterable

#: The phases in the order each reads the one before.
ORDER = ("setup", "simulation", "analysis", "report")
#: Where `--rerun` keeps what it replaced, one copy of each phase.
PREVIOUS = "previous"
#: The command that runs each phase alone.
COMMAND = {"setup": "setup", "simulation": "simulate", "analysis": "analyze",
           "report": "report"}


def outputs_of(root: Path, phase: str) -> list[Path]:
    """What ``phase`` has written in a study's folder, where it has: its own
    folder, and for the simulation the pieces of an extended study, their
    join, and the record of a study run until a quantity was determined."""
    root = Path(root)
    found = [root / phase]
    if phase == "simulation":
        found += [root / "joined", root / "stopping.json",
                  *sorted(root.glob("segment-*"))]
    return [path for path in found if _holds_something(path)]


def phases_that_ran(study: Path) -> set[str]:
    """The phases a study's folder holds output of: its own, that of any of
    its runs, or the setup its runs share."""
    from fastmdxplora.config.recorded import run_folders

    study = Path(study)
    roots = run_folders(study)
    ran = {phase for phase in ORDER if any(outputs_of(root, phase) for root in roots)}
    if roots != [study] and outputs_of(study / "shared_setup", "setup"):
        ran.add("setup")
    return ran


def phases_kept(study: Path, plan: Iterable[str]) -> list[str]:
    """The phases of a study that ran and that a run of ``plan`` leaves as
    they are: those before the first it does. What follows that one is done
    again or cleared (`make_way`)."""
    ran = phases_that_ran(study)
    planned = [ORDER.index(phase) for phase in ORDER if phase in set(plan)]
    first = min(planned) if planned else len(ORDER)
    return [phase for phase in ORDER[:first] if phase in ran]


def _holds_something(path: Path) -> bool:
    if path.is_dir():
        return any(path.iterdir())
    return path.is_file()


#: What an analysis writes last, once every analysis of it has run.
ANALYSIS_MANIFEST = "analysis_manifest.json"


def analysis_finished(folder: Path) -> dict[str, Any] | None:
    """The record of the analysis in ``folder`` (a study's `analysis/`, or
    `previous/analysis`) where it finished, else None: its manifest is
    written once, after every analysis of it has run, so an analysis
    stopped part-way has none. The one reading of a finished analysis that
    `--rerun` and `fastmdx resume` take before saving one in `previous/`."""
    from fastmdxplora import record_access

    try:
        record = json.loads(record_access.read_text(Path(folder) / ANALYSIS_MANIFEST,
                                                    encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def remove(path: Path) -> None:
    """Remove what is at ``path``; of a link, the link and not what it names,
    which `shutil.rmtree` refuses."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def make_way(root: Path, plan: Iterable[str], *, keep: bool,
             say: Callable[[str], Any] = print) -> list[str]:
    """Clear what ``plan`` will write and what it leaves stale; the phases
    cleared, in order. ``keep`` moves them to ``previous/<phase>``, an
    analysis only where it finished: one stopped part-way is removed with
    its report, and what `previous/` holds of them is left as it is, so the
    two saved there stay one analysis and its report. A setup or simulation
    is saved whatever its analysis did."""
    root = Path(root)
    planned = [phase for phase in ORDER if phase in set(plan)]
    if not planned:
        return []
    cleared: list[str] = []
    unfinished = (keep and "analysis" in ORDER[ORDER.index(planned[0]):]
                  and bool(outputs_of(root, "analysis"))
                  and analysis_finished(root / "analysis") is None)
    for phase in ORDER[ORDER.index(planned[0]):]:
        found = outputs_of(root, phase)
        if not found:
            continue
        record = _drop_from_the_manifest(root, phase)
        if unfinished and phase in ("analysis", "report"):
            # Only the analysis and its report: a setup or simulation run
            # again is saved whatever its analysis did.
            for path in found:
                remove(path)
            saved = (root / PREVIOUS / phase).exists()
            done = ("removed, as " + ("it" if phase == "analysis" else "the analysis")
                    + " did not finish"
                    + (f"; what {PREVIOUS}/{phase} holds is left as it is" if saved else ""))
        elif keep:
            where = root / PREVIOUS / phase
            # All of it into the phase's own folder, and that moved whole,
            # last: stopped between two moves and begun again, the rest took
            # the place of what was moved, and that was lost.
            own = root / phase
            if own not in found:
                # Found where it holds something, a stray file by its name too.
                own.mkdir(exist_ok=True)
            for path in found:
                if path != own:
                    path.rename(own / path.name)
            remove(where)
            where.parent.mkdir(exist_ok=True)
            named = own.resolve()
            own.rename(where)
            if where.is_symlink() and not where.exists():
                # A link relative to where it was.
                where.unlink()
                where.symlink_to(named)
            if record is not None:
                (where / "phase_record.json").write_text(
                    json.dumps(record, indent=2), encoding="utf-8")
            done = f"saved in {PREVIOUS}/{phase}"
        else:
            for path in found:
                remove(path)
            done = "removed"
        if phase in planned:
            say(f"{phase}: what it wrote before is {done}.")
        else:
            say(f"{phase}: written from the {_before(phase, planned)} before, so {done}; "
                f"`fastmdx {COMMAND[phase]} --output {root}` writes it again.")
        cleared.append(phase)
    return cleared


def _before(phase: str, planned: list[str]) -> str:
    """The last phase run again before ``phase``, as the stale one reads it."""
    earlier = [name for name in planned if ORDER.index(name) < ORDER.index(phase)]
    return {"setup": "preparation", "simulation": "simulation",
            "analysis": "analyses", "report": "report"}[earlier[-1]]


def no_longer_said_done(root: Path, phase: str) -> None:
    """Take ``phase`` out of the study's Manifest as it runs again in place."""
    _drop_from_the_manifest(Path(root), phase)


def _drop_from_the_manifest(root: Path, phase: str) -> dict[str, Any] | None:
    """Take ``phase``'s record out of the study's manifest, and return it:
    until the phase runs again the study does not hold what it recorded."""
    path = root / "manifest.json"
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    phases = manifest.get("phases") if isinstance(manifest, dict) else None
    if not isinstance(phases, list):
        return None
    kept = [entry for entry in phases
            if not (isinstance(entry, dict) and entry.get("name") == phase)]
    if len(kept) == len(phases):
        return None
    dropped = next(entry for entry in phases
                   if isinstance(entry, dict) and entry.get("name") == phase)
    manifest["phases"] = kept
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return dropped
