"""Dependency-free localhost dashboard server.

The HTML shell, CSS, and JavaScript live in
:mod:`fastmdxplora.gui.templates` and :mod:`fastmdxplora.gui.static`.
``_dashboard_shell`` reads ``dashboard.html`` from disk on first request
and caches the result.
"""

from __future__ import annotations

import hmac
import io
import csv
import json
import logging
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import zipfile
from dataclasses import dataclass
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

from fastmdxplora.gui.browse import is_study
from fastmdxplora.gui.hosting import ACCOUNT_HEADER, SECRET_HEADER, Hosting
from fastmdxplora.gui.launch_key import KEY_HEADER, REFUSED_HEADER, LaunchKey, without_the_key
from fastmdxplora.gui import launch_key as _launch_key
from fastmdxplora.gui.exploration import (
    _NO_CURRENT_RUN,
    DashboardRuntime,
)
from fastmdxplora.ligand_detection import detect_ligands, normalise_ligand_resname
from fastmdxplora.gui.live_frames import live_frame_exists, read_live_frame_index
from fastmdxplora.gui.viewed_structure import (
    display_structure_bytes as _display_structure_bytes,
)
from fastmdxplora.gui.viewed_structure import structure_file as _structure_file
from fastmdxplora.gui.viewed_structure import viewer_structure as _viewer_structure
from fastmdxplora.gui.protein_preview import (
    find_system,
    protein_preview_payload,
)
from fastmdxplora.structure_info import (
    _MAX_PDB_BYTES_FOR_SYSTEM_SCAN,
    count_structure,
    ligand_atom_counts,
)
from fastmdxplora.gui.telemetry import (
    analyze_health,
    read_events,
    read_metrics,
    read_status,
    read_study_status,
    run_phases,
    run_stages,
    status_as_it_stands,
)
from fastmdxplora.refusals import StudyError
from fastmdxplora.refusals import BackendUnavailable
from fastmdxplora.study_files import artifact_address

logger = logging.getLogger("fastmdxplora.gui.server")


def _asked_of_the_disk(ask: Any) -> Any:
    """What ``ask`` answers; None where the disk does not let it (a path that
    is a file, or not to be read), which the run then says for itself."""
    try:
        return ask()
    except (OSError, ValueError, RuntimeError):
        return None


def _defaults_of_the_form(app_runtime: Any, request: dict[str, Any],
                          hosted: bool) -> tuple[Any, Any]:
    """Your defaults as Run will be given them for the form's study: those
    found from its results folder where it names one, else the workspace's;
    and that folder (None where none is named)."""
    from fastmdxplora.config.loader import ConfigError
    from fastmdxplora.gui.agent_panel import your_defaults
    from fastmdxplora.gui.exploration import _defaults_found_from

    asked_for = None if hosted else _asked_of_the_disk(
        lambda: app_runtime.folder_asked_for(request))
    if asked_for is not None:
        return _defaults_found_from(asked_for), asked_for
    try:
        return your_defaults(app_runtime), None
    except ConfigError:
        return None, None


def _imported_by_the_routes() -> tuple[str, ...]:
    """Every module of the package the routes can reach (route_imports.py),
    imported once by the thread that builds the server, before any request
    is served: two requests importing into the package's circular imports
    at once is refused by Python as a deadlock, and the loser answered 500."""
    from fastmdxplora.gui.route_imports import modules_reached_from

    return modules_reached_from(__name__)


def _import_what_the_routes_import() -> None:
    import importlib

    for name in _imported_by_the_routes():
        try:
            importlib.import_module(name)
        except Exception as exc:  # noqa: BLE001 -- an optional dependency: the route says so
            logger.debug("dashboard: %s not imported ahead: %s", name, exc)


class _DashboardServer(ThreadingHTTPServer):
    """A server that does not shout when a caller hangs up.

    `socketserver` prints a traceback for any exception a handler lets
    escape, and a caller that goes away mid-request -- a browser tab closed,
    a page reloaded, a `curl` interrupted -- makes the handler's next write
    raise `BrokenPipeError`, or `ConnectionResetError`, or on Windows
    `ConnectionAbortedError`. On a network that is weather, not a fault, and
    a traceback for each one buries the faults that are.

    It is the same lesson as the refusal that never arrived: this server is
    reachable from somewhere else now, so the ordinary behaviour of somebody
    else's socket has to be ordinary here too.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        _import_what_the_routes_import()
        super().__init__(*args, **kwargs)

    #: Set when the server is shutting down, so an open event stream ends
    #: rather than holding `server_close` on its thread.
    closing = False

    #: This launch's key (`gui.launch_key`): every request without it is
    #: refused. A server given none answers nothing but the refusal, unless
    #: it is hosted, where the proxy's secret is the trust instead.
    launch_key: Any = None

    def shutdown(self) -> None:
        self.closing = True
        super().shutdown()
        if self.launch_key is not None:
            # Its key file removed, and its key no longer this process's.
            _launch_key.stopped(int(self.server_address[1]), self.launch_key)

    def handle_error(self, request: Any, client_address: Any) -> None:
        raised = sys.exc_info()[0]
        if raised is not None and issubclass(raised, ConnectionError):
            logger.debug("dashboard caller %s hung up mid-request",
                         client_address)
            return
        super().handle_error(request, client_address)


#: The largest request body this server will read, whether to parse it or to
#: discard it before a refusal. One number for both, so a body small enough to
#: be answered is always small enough to be drained first.
MOST_A_BODY_MAY_BE = 1_000_000

#: The POST routes a dashboard bound beyond loopback still answers; every
#: other POST is refused there, a route added later included. There is no
#: login, so the bind address is the whole of the trust model, and a list of
#: what to refuse fails open for whichever route nobody remembered to put on
#: it. The other routes start runs, change which folder is served, read files
#: the caller names, and store or spend an API key. Building a config from
#: the posted form reads no file and changes nothing, so it alone is open.
POSTS_ANSWERED_BEYOND_LOOPBACK = frozenset({"/api/config"})

#: The GET routes a dashboard bound beyond loopback still answers, listed for
#: the same reason as the POSTs: a route added later is refused there until
#: somebody decides otherwise. What is listed is what watching a run needs,
#: the page, its assets, and the run's status, results and files. Walking the
#: disk, opening a folder and reading the agent's conversations are not.
GETS_ANSWERED_BEYOND_LOOPBACK = frozenset({
    "/", "/index", "/results", "/live",
    "/api/app-state", "/api/explore/state", "/api/schema",
    "/api/status", "/api/metrics", "/api/events", "/api/report", "/api/methods",
    "/api/artifacts", "/api/files", "/api/files-page", "/api/results", "/api/analyses",
    "/api/file-text", "/api/protein-preview", "/api/structure-info",
    "/api/ligands", "/api/live-frame-index", "/api/live-coordinates",
    "/api/series", "/api/runs-compared", "/api/selection",
    "/api/analysis-overview", "/api/convergence", "/api/overview", "/api/figure-data",
    "/api/measure-over-frames", "/api/residue-values", "/api/secondary-structure",
    "/api/frames-info", "/api/frames-superposed", "/api/interactions-over-frames",
    "/api/frames-pieces", "/structure/frames-piece.xtc",
    "/api/exact-frame", "/structure/exact-frame.xtc",
    "/api/chain-contacts", "/api/occupancy", "/api/water-sites", "/api/motion",
    "/api/states", "/api/state-difference", "/api/backbone-angles",
    "/api/contact-map", "/api/contact-pair", "/api/pocket-volume", "/structure/pocket.dx",
    "/api/pore-profile", "/structure/pore.dx",
    "/api/views", "/api/viewer-atoms", "/api/viewer-selections", "/api/scenes",
    "/api/stopping", "/api/stream", "/api/problems",
    "/analysis-figures-svg.zip",
    "/structure/topology.pdb", "/structure/live-frame.pdb", "/structure/live-frame.dcd",
    "/structure/frames.dcd", "/structure/frames-topology.pdb", "/structure/occupancy.dx",
})
GET_PREFIXES_ANSWERED_BEYOND_LOOPBACK = ("/static/", "/artifacts/", "/scenes/")

#: What the Viewer reads of the run it plays: for a study of several runs,
#: the first with a trajectory, the others rendered beside it
#: (runs_together.py); for a study of one run, the study.
_READ_FROM_THE_RUN_SHOWN = frozenset({
    "/api/selection", "/api/residue-states", "/api/measure-over-frames",
    "/api/secondary-structure", "/api/structure-info", "/api/ligands",
    "/api/viewer-atoms", "/api/chain-contacts", "/api/interactions-over-frames",
    "/api/frames-superposed", "/structure/topology.pdb", "/structure/frames.dcd",
    "/structure/frames-topology.pdb", "/api/occupancy", "/api/water-sites",
    "/structure/occupancy.dx", "/api/motion", "/api/states", "/api/state-difference",
    "/api/beside", "/structure/beside.pdb", "/structure/beside.dcd",
    "/api/frames-pieces", "/structure/frames-piece.xtc", "/api/exact-frame",
    "/structure/exact-frame.xtc", "/api/backbone-angles",
    "/api/contact-map", "/api/contact-pair", "/api/pocket-volume", "/structure/pocket.dx",
    "/api/pore-profile", "/structure/pore.dx",
    "/api/timeline",
})


#: How a document from a study is served: in a sandbox of its own origin,
#: so a script in it, the report dashboard's or anybody's, runs without the
#: GUI's standing. Its forms, popups and navigation of the page are off.
ARTIFACT_SANDBOX = "sandbox allow-scripts"


#: The address a study's HTML page is read at under a launch key: the ticket
#: for the study's images as a folder of the path, so the images the page
#: names beside it are asked for with it. In its sandbox the page has no site
#: of its own, and the launch's cookie is not sent with what it loads.
_TICKETED = re.compile(r"/artifacts/~([0-9a-f]{32})/")


def _can_run_script(content_type: str) -> bool:
    """HTML, SVG and XML documents can carry script when opened as pages."""
    kind = content_type.split(";")[0].strip().lower()
    return "html" in kind or "xml" in kind


def _page_study_refused(root: Path, payload: Any) -> dict[str, Any] | None:
    """A write to the open study's views, scenes or selections from a page
    for another study (``page_study``, the key its address names: a window
    that has not yet seen another one open a study): refused, as a
    conversation's write is (`agent_panel.page_study_refused`). None when
    the write may go on, and when the page names no study (an AI app, a
    script)."""
    import re

    from fastmdxplora.gui.agent_panel import STUDY_CHANGED
    from fastmdxplora.gui.workspace import study_key

    asked = (payload or {}).get("page_study") if isinstance(payload, dict) else None
    if not isinstance(asked, str) or not re.fullmatch(r"[0-9a-f]{16}", asked):
        return None
    if asked == study_key(root):
        return None
    return {"ok": False, "study_changed": True, "study_key": study_key(root),
            "reason": STUDY_CHANGED, "error": STUDY_CHANGED}


def _with_its_study_key(started: Any) -> Any:
    """A launch's answer with the run's study, by the key the page names it
    by: the change to it is the page's own, and no other is."""
    if isinstance(started, dict) and started.get("ok") and started.get("output"):
        from fastmdxplora.gui.workspace import study_key

        started["study_key"] = study_key(started["output"])
    return started


def _get_answered_beyond_loopback(path: str) -> bool:
    return (path in GETS_ANSWERED_BEYOND_LOOPBACK
            or path.startswith(GET_PREFIXES_ANSWERED_BEYOND_LOOPBACK))


def _private(parts: tuple[str, ...]) -> bool:
    """A path inside a run that is not one of its results.

    Hidden files and folders, and the agent's conversations, which hold what
    somebody typed and the content of files they attached. They are kept in
    the study, so the file list offered them and, beyond loopback,
    `/artifacts/` and `/api/file-text` handed out what the conversation
    routes refuse. Never listed, and never served beyond loopback.
    """
    from fastmdxplora.gui.agent_panel import CONVERSATIONS_SUBDIR

    if any(part.startswith(".") for part in parts):
        return True
    store = CONVERSATIONS_SUBDIR.parts
    return any(parts[i:i + len(store)] == store for i in range(len(parts)))


def _public_records(root: Path) -> Callable[[Path], bool]:
    """Admission for a confined record read (`record_access`): inside the
    resolved study ``root`` and one of its results, not `_private`."""

    def admitted(path: Path) -> bool:
        try:
            return not _private(path.relative_to(root).parts)
        except ValueError:
            return False

    return admitted


#: What a confined read answers where the study's folder itself could not
#: be opened to confine it.
_RECORDS_UNREADABLE = {"ok": False, "reason": "The study's records could not be read."}


def _a_run_in_its_study(inside: Path) -> tuple[Path, Callable[[Path], bool]] | None:
    """For a run of a study of several (``<study>/runs/<run>``, the layout
    such a study writes): the study, and admission for a confined read
    rooted there. A run waiting for its study's next round is known so only
    from the study's own records (`telemetry.between_rounds`): its
    `stopping.json` and process record, and its runs' own records. Its
    `batch_manifest.json` says what the runs were swept over, which a run's
    methods say its replicas by (`methods._campaign_axes`). Each of these is
    admitted only where it is, never through a link. Each run is admitted
    as Problems admits a study (`admitted_for_problems`), and only where it
    is: a record of one run linked to another's, or to the study's, is a
    link out of it and refused. Nothing else of the study is admitted. None
    for a study of its own."""
    from fastmdxplora.batch.explorer import campaign_of

    if inside.parent.name != "runs" or campaign_of(inside) is None:
        return None
    from fastmdxplora.gui.problems_view import admitted_for_problems
    from fastmdxplora.orchestrator import RUN_PROCESS_FILE
    from fastmdxplora.simulation.stopping import RECORD

    study, runs = inside.parent.parent, inside.parent

    def admitted(path: Path) -> bool:
        try:
            parts = path.relative_to(study).parts
            if not parts:
                # The study's folder, only as the way to its records
                # admitted here (its process record, read as a lock is:
                # whether it goes on another machine, `resume.going_elsewhere`).
                return path.resolve() == study.resolve()
            if len(parts) == 1:
                return (parts[0] in (RECORD, RUN_PROCESS_FILE, "batch_manifest.json", runs.name)
                        and path.resolve() == study / parts[0])
            if len(parts) < 2 or parts[0] != runs.name or _private(parts[1:2]):
                return False
            run = runs / parts[1]
            path.resolve().relative_to(run)
        except (OSError, RuntimeError, ValueError):
            return False
        return admitted_for_problems(run)(path)

    return study, admitted


def _with_its_runs_process_records(study: Path,
                                   admitted: Callable[[Path], bool]) -> Callable[[Path], bool]:
    """``admitted``, and for a study of several runs (``<study>/runs/<run>``)
    each run's own process record, in the run or one of its pieces, as
    Problems admits a study's (`admitted_for_problems`): its runs are read
    as they stand (`exploration.runs_of_a_study`), and a run whose record
    says it is going cannot be told from one whose process is gone without
    it. Only by its own name, and only where it is."""
    from fastmdxplora.gui.problems_view import admitted_for_problems
    from fastmdxplora.orchestrator import RUN_PROCESS_FILE

    def admitted_here(path: Path) -> bool:
        if admitted(path):
            return True
        try:
            parts = path.relative_to(study).parts
        except ValueError:
            return False
        if not (3 <= len(parts) <= 4 and parts[0] == "runs" and parts[-1] == RUN_PROCESS_FILE
                and not _private(parts[1:-1])):
            return False
        return admitted_for_problems(study / "runs" / parts[1])(path)

    return admitted_here


#: The names `record_access` gives a refused record that is not in the
#: folder it was held to, which no path is relative to.
_UNNAMED_REFUSALS = ("an unavailable record", "a non-regular record")
#: How a record named outside the study, refused, is said.
_NAMED_OUTSIDE = "a file named outside the study was not read"


def _named_from(inside: Path, held: Path, name: str) -> str:
    """A refused record named relative to the open folder ``inside``, where
    the read was held to ``held``, the study a run of it belongs to."""
    if held == inside or name in _UNNAMED_REFUSALS:
        return name
    place = held / name
    try:
        return place.relative_to(inside).as_posix()
    except ValueError:
        return Path(os.path.relpath(place, inside)).as_posix()


def _confined(root: Path, read: Callable[..., Any], *, keeps: bool = False) -> Any:
    """``read(study)`` with each of its record reads held to the study's own
    results (`record_access`): a record linked out of the study, or to a
    hidden file in it, is refused rather than followed. A refused record is
    named in the answer's ``unavailable``, so a page can say it was not read
    rather than show it as absent. A reader that ``keeps`` its answer for
    its next call is also given the set the refusals are named in, to name
    again those of the read it kept.

    What Problems admits is admitted here too (`admitted_for_problems`):
    the run's own process record, without which a run whose process is gone
    reads as running. A run of a study of several also reads what its study
    records of its rounds (`_a_run_in_its_study`); where the study's folder
    cannot be opened, the run is read alone."""
    from contextlib import ExitStack

    from fastmdxplora.gui.problems_view import admitted_for_problems
    from fastmdxplora.record_access import confined_records

    if not root.is_dir():
        # No study open, or its folder gone: there is nothing to read.
        return read(root, set()) if keeps else read(root)
    inside = root.resolve()
    holds = [(inside, _with_its_runs_process_records(inside, admitted_for_problems(inside)))]
    in_its_study = _a_run_in_its_study(inside)
    if in_its_study is not None:
        holds.insert(0, in_its_study)
    with ExitStack() as stack:
        scope = held = None
        for held, admitted in holds:
            try:
                scope = stack.enter_context(confined_records(held, admitted))
                break
            except OSError:
                continue
        if scope is None:
            return dict(_RECORDS_UNREADABLE)
        try:
            answer = read(inside, scope.denied) if keeps else read(inside)
        except OSError:
            # A record not saved (`record_access.save`), or one refused, is
            # still named: not "the study's records could not be read".
            unsaved = _unsaved_said(inside, held, scope.unsaved)
            if not unsaved and not scope.denied:
                return dict(_RECORDS_UNREADABLE)
            answer = {"ok": False, "available": False,
                      "reason": unsaved or _RECORDS_UNREADABLE["reason"]}
        unsaved = _unsaved_said(inside, held, scope.unsaved)
        if unsaved and isinstance(answer, dict):
            answer = {**answer, "not_saved": unsaved}
    if isinstance(answer, dict):
        named = answer.get("unavailable")
        refused = _folders_said(inside, {_named_from(inside, held, name)
                                         for name in scope.denied}
                                | set(named if isinstance(named, list) else ()))
        if refused:
            # A copy: the answer may be one a reader keeps for its next call.
            # Each named with why it was not read, for the page to say so.
            answer = {**answer, "unavailable": sorted(refused),
                      "unavailable_why": {name: _why_not_read(inside, name, held)
                                          for name in sorted(refused)}}
    return answer


def _folders_said(inside: Path, names: set[str]) -> set[str]:
    """``names`` (refused, in the open folder ``inside``), each in a folder
    of it linked out of it named as that folder instead (``simulation/``),
    once (`series.folder_out`)."""
    from fastmdxplora.gui.series import folder_out

    said = set()
    for name in names:
        folder = None if name in _UNNAMED_REFUSALS else folder_out(inside, inside / name)
        said.add(folder or name)
    return said


def _unsaved_said(inside: Path, held: Path, unsaved: dict[str, str]) -> str:
    """The records a held read did not save (`record_access.not_saved`),
    each named in the open folder ``inside`` with why, in a sentence: ""
    where it saved every one."""
    said = []
    for name, why in sorted(unsaved.items()):
        named = _named_from(inside, held, name) if name != "a record" else name
        said.append(f"{named} was not saved: {why}" if why == "it leads outside the study"
                    else f"{named} could not be saved: {why}")
    return "; ".join(said) + "." if said else ""


def _bytes_confined(root: Path, read: Callable[[Path], tuple[bytes | None, dict[str, Any]]]
                    ) -> tuple[bytes | None, dict[str, Any]]:
    """``read(study)``, which gives bytes and what it says of them, held to
    the study's own records as `_confined` holds a page's reads: no bytes
    where the study's folder could not be opened to hold it."""
    answer = _confined(root, read)
    return answer if isinstance(answer, tuple) else (None, answer)


def _held_bytes(path: Path) -> bytes | None:
    """A file's bytes through `record_access`, held to the study within
    `_bytes_confined`; None where it is not there or is refused."""
    from fastmdxplora import record_access

    try:
        return record_access.read_bytes(path)
    except OSError:
        return None


def _as_opened(value: Any, inside: str, opened: str) -> Any:
    """``value`` with the study's resolved folder ``inside`` said as it was
    opened, ``opened``, in every string."""
    if isinstance(value, str):
        return value.replace(inside, opened)
    if isinstance(value, list):
        return [_as_opened(item, inside, opened) for item in value]
    if isinstance(value, dict):
        return {key: _as_opened(item, inside, opened) for key, item in value.items()}
    return value


def _fixes_held(root: Path) -> dict[str, Any]:
    """What would fix the study ``root`` (`fixes_payload`), read in
    `_confined` held to the study it fixes: a remedy is not priced from a
    record linked out of it (a stopped run's linked-out config priced its
    resume beside a line saying the config was not read). Its paths said as
    the study was opened."""
    from fastmdxplora.gui.fixes_view import fixes_payload, study_of

    study = study_of(root)
    if study is None or not study.is_dir():
        return fixes_payload(root)
    answer = _confined(study, fixes_payload)
    inside, opened = str(study.resolve()), str(study)
    return answer if inside == opened else _as_opened(answer, inside, opened)


def _fixes_offered(root: Path) -> dict[str, Any]:
    """`GET /api/fixes`: the fixes read held to the study (`_fixes_held`),
    the study walked first (`_links_out`). Where the POST would refuse, no
    fix is offered to run: each says why (``not_run_here``) with its own
    command (``terminal``), as the POST would say it."""
    from fastmdxplora.gui.fixes_view import study_of

    study = study_of(root)
    links = (_links_out(_the_study_run(Path(study)))
             if study is not None and Path(study).is_dir() else [])
    answer = _fixes_held(root)
    if not links or not isinstance(answer, dict):
        return answer
    for fix in answer.get("fixes") or []:
        if fix.get("runnable"):
            terminal = _at_the_terminal(fix.get("argv") or [], fix.get("cwd") or "")
            fix["runnable"] = False
            fix["terminal"] = terminal
            fix["not_run_here"] = (_links_said(links) + " To run it anyway, at the terminal: "
                                   + terminal)
    return answer


def _the_fix_shown(root: Path, index: Any, run_in: Path | None = None) -> bool:
    """Whether the fix at ``index`` that `run_a_fix` would run (read
    without a held read, in the study open there, ``run_in``) is the one the
    page showed of the study ``root`` (`_fixes_held`): the same refusal,
    place and command. A fix read through a link may not be."""
    from fastmdxplora.gui.fixes_view import fixes_payload

    try:
        index = int(index)
    except (TypeError, ValueError):
        return True
    shown, run = _fixes_held(root), fixes_payload(root if run_in is None else run_in)
    keys = ("code", "where", "command", "argv", "cwd")
    try:
        return ([shown["fixes"][index].get(key) for key in keys]
                == [run["fixes"][index].get(key) for key in keys])
    except (KeyError, IndexError, TypeError):
        # No such fix in one of them: `run_a_fix` says so, or the page did.
        return len((shown.get("fixes") or [])) == len((run.get("fixes") or []))


def _status_records(root: Path) -> dict[str, Any]:
    """What `/api/status` reads of the study ``root``: its run's record as
    it stands, how it is going, how long it simulated, and its stages and
    phases. Read in `_confined`, so a record linked out of the study is not
    read for it (`simulated_times` would say an outside record's production)."""
    from fastmdxplora.gui.simulated_time import simulated_times

    from fastmdxplora.gui.series import refused_said
    from fastmdxplora.gui.telemetry import live_records_refused, not_read_health

    # The study's name, as its results name it: the status can come first.
    # A manifest the held read refused is read as none, so the study is
    # named by its folder, as its results name it; nothing is read through
    # the link.
    manifest = _load_json(root / "manifest.json")
    title = "" if _no_study(root) else _run_title(root, manifest)
    # A run that ended without saying so is said to have.
    status = status_as_it_stands(root)
    metrics = read_metrics(root)
    # Its live record refused, or a piece's it was carried on in, is not
    # read: not a run that kept none, nor the run its first piece was.
    refused = live_records_refused(root) if not status else []
    health = (not_read_health("; ".join(refused_said(root, live) for live in refused) + ".")
              if refused else analyze_health(status, metrics, root=root))
    return {
        "status": status,
        # Production first, equilibration beside it: the live record's own
        # time has every stage in it.
        "times": simulated_times(root, status),
        "health": health,
        # Which stages this run can actually reach. An analysis-only run has
        # no minimization to wait for, and a stage greyed out forever reads
        # as a run that stalled.
        "stages": run_stages(root),
        "phases": run_phases(root),
        "run_title": title,
    }


def _status_unread() -> dict[str, Any]:
    """`/api/status` where the study's folder could not be opened to hold its
    reads to it: as a folder with no record, saying its records were not read."""
    from fastmdxplora.gui.telemetry import PHASE_STAGES

    return {"status": {}, "times": {}, "health": analyze_health({}, []),
            "stages": [stage for stages in PHASE_STAGES.values() for stage in stages],
            "phases": [], "run_title": "", "reason": _RECORDS_UNREADABLE["reason"]}


def _refusals_said(answer: dict[str, Any]) -> str:
    """The records a `_confined` answer names as not read, each with why,
    in a sentence: "" where every record was read."""
    from fastmdxplora.gui.series import FOLDER_OUT, NOT_READ_BECAUSE

    names = answer.get("unavailable") if isinstance(answer, dict) else None
    if not names:
        return ""
    why = answer.get("unavailable_why") or {}

    def one(name: str) -> str:
        if name == _UNNAMED_REFUSALS[0]:
            # Named by an address outside the study (`record_access` gives
            # it no name of its own): no link, and said as what it is.
            return _NAMED_OUTSIDE
        return f"{name} was not read: " + NOT_READ_BECAUSE.get(
            why.get(name), "it leads outside the study, or to a file of the study that is not "
            "one of its results")

    # A folder linked out is said once, as a folder, not as each of its
    # records a link to a file.
    folders = [name for name in names if name.endswith("/")]
    records = [name for name in names if not name.endswith("/")]
    parts = [FOLDER_OUT.format(name) for name in folders]
    if records:
        parts.append("; ".join(one(name) for name in records)
                     + (", so what it says is not shown" if len(records) == 1
                        else ", so what they say is not shown"))
    return "; ".join(parts) + "."


def stopping_card(root: Path) -> Any:
    """The rule's card of the study open, or of the study a run of several
    belongs to: the study's card, read in the study's own held read
    (`_confined`: its record, config, batch manifest and process records),
    so a run's page says what a resume of the study does, from the ceiling
    its config now sets, as the study's page does."""
    from fastmdxplora.gui.stopping_view import stopping_payload

    in_its_study = _a_run_in_its_study(root.resolve()) if root.is_dir() else None
    if in_its_study is not None:
        from fastmdxplora.gui.telemetry import _study_of

        # Only a run its study names (`telemetry._study_of`): a study of
        # its own saved in a folder named ``runs`` has its own card.
        if _confined(root, lambda inside: _study_of(inside) == inside):
            in_its_study = None
    if in_its_study is None:
        return _said_not_read(_confined(root, stopping_payload))
    study, inside = in_its_study[0], root.resolve()
    answer = _confined(study, stopping_payload)
    if isinstance(answer, dict) and answer.get("unavailable"):
        # Each record it did not read named from the run's page, as a
        # read of that page names it (`_named_from`).
        why = answer.get("unavailable_why") or {}
        named = {name: _named_from(inside, study, name) for name in answer["unavailable"]}
        answer = {**answer, "unavailable": sorted(named.values()),
                  "unavailable_why": {named[name]: said for name, said in why.items()
                                      if name in named}}
    return _said_not_read(answer)


def _said_not_read(answer: Any) -> Any:
    """A `_confined` answer with its refused records said as not read, in
    its ``not_read`` sentence, for a page to show (`_refusals_said`)."""
    said = _refusals_said(answer)
    unsaved = answer.get("not_saved") if isinstance(answer, dict) else None
    if unsaved and unsaved != answer.get("reason"):
        # A record not saved is said where a page says what was not read.
        said = f"{said} {unsaved}".strip()
    if said:
        answer["not_read"] = said
    return answer


def _again_offered(inside: Path) -> dict[str, Any]:
    """What `GET /api/again` offers of the study ``inside``, in the held read
    the caller is in: nothing where its Config is not its own."""
    from fastmdxplora.config.recorded import RECORDED
    from fastmdxplora.gui.again_view import again_payload
    from fastmdxplora.gui.trajectory_frames import _linked_out

    if _linked_out(inside / RECORDED):
        return {"available": False, "why": (
            f"{RECORDED} is not one of this study's own records, so nothing is offered to "
            "run again from it.")}
    return again_payload(inside)


#: The records of a study a run again is planned from: its Config and its
#: analysis manifest, which say what runs.
_AGAIN_FROM = ("resolved_config.yml", "analysis_manifest.json")
#: How many links out of a study are named before the walk stops.
_LINKS_NAMED = 3


def _the_study_run(root: Path) -> Path:
    """The study a run again in ``root`` belongs to: a run of a study of
    several (``<study>/runs/<run>``, by its batch manifest, as
    `again.plan` finds it) has its study's comparison built again after
    it, so the whole study is the run's. A study the person keeps in a
    folder of their own named ``runs`` is itself."""
    from fastmdxplora.batch.explorer import campaign_of

    return campaign_of(Path(root)) or Path(root)


def _links_out(study: Path, most: int = _LINKS_NAMED) -> list[tuple[str, str]]:
    """The first ``most`` entries of the study ``study`` that a run would
    read or write through, each named in it with what it is: a link leading
    out of it ("link"; a folder with its "/"), a file that is a hard link
    ("hard": any regular file another name also leads to, since a run
    rewrites some of its records in place, and no list of those is
    complete), or a folder that cannot be listed ("unlisted"). Found by
    walking it without following a link, skipping nothing (its top, `previous/`, each run of a study of several,
    `setup/`, `simulation/`, `analysis/`, `report/`, and the rest). A link
    that stays in the study is not one. Nothing is opened."""
    import stat as _stat
    from collections import deque

    top = Path(os.path.realpath(study))
    found: list[tuple[str, str]] = []
    folders = deque([Path(study)])

    def named(path: str) -> str:
        return Path(path).relative_to(study).as_posix()

    while folders and len(found) < most:
        folder = folders.popleft()
        try:
            with os.scandir(folder) as listing:
                entries = sorted(listing, key=lambda entry: entry.name)
        except FileNotFoundError:
            # A study not yet written (or gone) has nothing to read or write
            # through: what refuses its run is said where it is started.
            continue
        except OSError:
            found.append((named(str(folder)) + "/" if folder != Path(study) else "./",
                          "unlisted"))
            continue
        for entry in entries:
            if len(found) >= most:
                break
            if entry.is_symlink():
                target = Path(os.path.realpath(entry.path))
                try:
                    target.relative_to(top)
                except ValueError:
                    found.append((named(entry.path) + ("/" if target.is_dir() else ""),
                                  "link"))
            elif entry.is_dir(follow_symlinks=False):
                folders.append(Path(entry.path))
            else:
                try:
                    held = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if _stat.S_ISREG(held.st_mode) and held.st_nlink > 1:
                    found.append((named(entry.path), "hard"))
    return found


def _links_said(found: list[tuple[str, str]]) -> str:
    """Why a run is not started from here, of what `_links_out` found."""
    said = []
    for kind, one, many, why in (
            ("link", " is a link", " are links",
             " out of the study: the run would read or write through {}"),
            ("hard", " is a hard link", " are hard links",
             ": the run could write into another copy of {}"),
            ("unlisted", " cannot be listed", " cannot be listed",
             ": what the run would read or write in {} is not known")):
        names = [name for name, what in found if what == kind]
        if names:
            said.append(", ".join(names) + (many if len(names) > 1 else one)
                        + why.format("them" if len(names) > 1 else "it"))
    return "; ".join(said) + ", so it is not run from here."


def _folders_here(folder: Path) -> list[Path]:
    """The folders in ``folder``, each in it, not a link to one; none where
    ``folder`` is itself a link or cannot be listed."""
    if Path(folder).is_symlink():
        return []
    try:
        with os.scandir(folder) as listing:
            return sorted(Path(entry.path) for entry in listing
                          if entry.is_dir(follow_symlinks=False))
    except OSError:
        return []


def _terminal(study: Path, phases: list[str], analyses: Any = None) -> str:
    """The command the GUI would start to run ``phases`` again in ``study``,
    with the ``analyses`` asked for, as `again.plan` makes it
    (`again.Again.command`: an analysis run again writes the report again
    too where the study, or any run of a study of several, has one),
    quoted, for the person to run at the terminal instead. Made without
    reading a record of the study, which may lead out of it: only which of
    its folders are there is asked."""
    import shlex

    from fastmdxplora import again
    from fastmdxplora.refusals import StudyError

    root = Path(study)
    asked = tuple(phase for phase in again.PHASES if phase in phases)
    if os.path.isfile(root / "batch_manifest.json"):
        runs = [run for run in _folders_here(root / "runs") if is_study(run)]
    else:
        runs = [root]
    if asked == ("analysis",) and any(os.path.isdir(run / "report") for run in runs):
        asked = again.PHASES
    try:
        chosen = again.analyses_named(analyses) if analyses else None
    except StudyError:
        chosen = None
    command = again.Again(study=root, phases=asked, analyses=chosen,
                          runs=tuple(runs)).command()
    return shlex.join(["fastmdx", *command])


def _anyway(root: Path, phases: str | list[str], analyses: Any = None) -> tuple[str, str]:
    """What follows a refusal to run ``phases`` again in ``root``: that the
    command builds the comparison of its study's runs again after it, for
    a run of a study of several, and the command (`_terminal`), with it."""
    from fastmdxplora.batch.explorer import campaign_of

    phases = [phases] if isinstance(phases, str) else list(phases)
    terminal = _terminal(root, phases, analyses)
    campaign = campaign_of(Path(root)) if "analysis" in phases else None
    said = (f" It builds the comparison of {campaign.name}'s runs again after it, as the run "
            "from here would." if campaign is not None else "")
    return terminal, said + " To run it anyway, at the terminal: " + terminal


def _again_answer(root: Path, links: list[tuple[str, str]] | None = None) -> dict[str, Any]:
    """What can be run again on the study ``root`` (`GET /api/again`), read
    held to it (`_confined`). The run's own process follows what is in its
    folder, as a run started at the terminal does, so the GUI starts none in
    a study that holds a link leading out of it, or a file that is a hard
    link (`_links_out`): neither phase can, said
    with what was found and the command the GUI would start, to run at the
    terminal instead (``refused``). Where its Config or analysis manifest
    was not read, neither can either. `POST /api/again` and
    `/api/report/write` decide from this same answer, so nothing is
    offered that would be refused."""
    if links is None:
        links = _links_out(_the_study_run(Path(root)))
    said = _said_not_read(_confined(root, _again_offered))
    refused = said.get("unavailable") or ()
    read = [name for name in refused if name.endswith(_AGAIN_FROM)]
    if not read and not links:
        return said
    whys = []
    if links:
        whys.append(_links_said(links))
    if read:
        whys.append(_refusals_said({"unavailable": read, "unavailable_why": {
            name: (said.get("unavailable_why") or {}).get(name) for name in read}})
            + " Nothing is run again from it.")
    why = " ".join(whys)
    answer = {**said, "recorded": [], "refused": why,
              "links_out": [name for name, _ in links]}
    for phase in ("analysis", "report"):
        terminal, anyway = _anyway(Path(root), phase) if links else (None, "")
        answer[phase] = {"can": False, "terminal": terminal, "why": why + anyway}
    # Nothing is offered ticked, so nothing is said of what would be.
    answer.pop("recorded_said", None)
    return answer


def _at_the_terminal(argv: list[str], cwd: str = "") -> str:
    """A fix's command as typed at the terminal, quoted: from the folder it
    is run from (``cwd``) where it has one, since its paths are as typed."""
    import shlex

    command = shlex.join(["fastmdx", *argv])
    return f"cd {shlex.quote(cwd)} && {command}" if cwd else command


def _fix_refused(study: Path, argv: list[str] | None,
                 cwd: str = "") -> dict[str, Any] | None:
    """Why a fix (`POST /api/fix`: a resume, umbrella windows again) is not
    started in ``study``: as for running a phase again, a link leading out
    of it, or a file of it that is a hard link (`_links_out`), with the fix's own command, quoted, to run at the
    terminal instead, where it is known without reading the study
    (``argv``, run from ``cwd`` where given). None where there is none."""
    links = _links_out(_the_study_run(Path(study)))
    if not links:
        return None
    terminal = _at_the_terminal(argv, cwd) if argv else None
    return {"ok": False, "error": _links_said(links) + (
        " To run it anyway, at the terminal: " + terminal if terminal else ""),
        "terminal": terminal, "links_out": [name for name, _ in links]}


def _fix_walked(app_runtime: Any, asked: dict[str, Any]) -> dict[str, Any] | None:
    """`POST /api/fix` refused before any record of the study is read: the
    study walked first (`_fix_refused`), so neither the fixes shown nor the
    windows asked for are read through a link out of it. The command is
    the fix's as the page was given it, read held to the study
    (`_fixes_held`); for windows, none is read, and the refusal is said
    alone."""
    from fastmdxplora.gui.fixes_view import study_of

    study = study_of(getattr(app_runtime, "active_root", None))
    if study is None or not Path(study).is_dir():
        return None
    argv, cwd = None, ""
    if "windows" not in asked and _links_out(_the_study_run(Path(study))):
        try:
            fix = (_fixes_held(app_runtime.data_root()).get("fixes") or [])[
                int(asked.get("index"))]
        except (TypeError, ValueError, IndexError, AttributeError):
            fix = {}
        if fix.get("refused"):
            # Not run anywhere (its folder gone, its study moved): its
            # refusal alone, never its command to run "anyway" into the old
            # path.
            return {"ok": False, "error": str(fix["refused"]), "terminal": None}
        argv = fix.get("argv") or None
        cwd = str(fix.get("cwd") or "")
    return _fix_refused(study, argv, cwd)


def _again_refused(root: Path | None, phase: str | list[str] = "analysis",
                   analyses: Any = None) -> dict[str, Any] | None:
    """Why `POST /api/again` and `/api/report/write` (``phase`` "report"),
    and the Agent's `DO: analyze again` and `DO: write the report again`,
    start nothing on the study ``root``: what `_again_answer` refuses, said
    as it says it of ``phase``, with the command to run at the terminal
    where there is one. None where it refuses nothing, and the run's own
    checks then decide."""
    if root is None or not Path(root).is_dir():
        return None
    # Walked before any record of it is read, held or not.
    links = _links_out(_the_study_run(Path(root)))
    if links:
        terminal, anyway = _anyway(Path(root), phase, analyses)
        return {"ok": False, "error": _links_said(links) + anyway, "terminal": terminal,
                "not_read": None}
    said = _again_answer(Path(root), links)
    if not said.get("refused"):
        return None
    if not isinstance(phase, str):
        phase = "report" if list(phase) == ["report"] else "analysis"
    offered = said.get(phase) if isinstance(said.get(phase), dict) else {}
    return {"ok": False, "error": offered.get("why") or said["refused"],
            "terminal": offered.get("terminal"), "not_read": said.get("not_read")}


def _the_other_not_read(other: dict[str, Any]) -> str:
    """What the study played beside this one did not read of itself, held
    to itself (`_confined`), each record named by that study's name
    ("other: simulation/frames.dcd"), in `_refusals_said`'s sentence; ""
    where it read every one."""
    names = other.get("unavailable") or []
    if not names:
        return ""
    study = other.get("name") or Path(str(other.get("study") or "")).name or "the other study"
    named = {name: name if name in _UNNAMED_REFUSALS else f"{study}: {name}" for name in names}
    why = other.get("unavailable_why") or {}
    return _refusals_said({"unavailable": [named[name] for name in names],
                           "unavailable_why": {named[name]: why.get(name) for name in names}})


def _withheld_where_not_read(answer: dict[str, Any], key: str) -> dict[str, Any]:
    """A `_confined` answer whose ``key`` is a list read across the study's
    records (its pieces' too): where one was not read, none of it, since
    the rest is part of the study said as the whole; and why."""
    said = _refusals_said(answer)
    if said:
        answer = {**answer, key: [], "not_read": said}
    return answer


def _why_not_read(inside: Path, name: str, held: Path | None = None) -> str:
    """Why the confined read of the open folder ``inside`` refused the
    record it names ``name`` (a key of `series.NOT_READ_BECAUSE`), told
    from the folder the read was held to, ``held`` (the study a run of it
    belongs to): a file of that study that is not a link is never said to
    be one."""
    from fastmdxplora.gui.series import why_not_read

    if name == "a non-regular record":
        return "not a file"
    if name in _UNNAMED_REFUSALS:
        return "outside"
    return why_not_read(held or inside, inside / name)


def _served_beyond_loopback(root: Path, target: Path) -> bool:
    """Whether a public bind may send this file: inside the watched run once
    links are followed, and one of its results."""
    try:
        parts = target.resolve().relative_to(root.resolve()).parts
    except (OSError, ValueError):
        return False
    return not _private(parts)



#: How much of a file is read and sent at a time.
SENT_AT_A_TIME = 1 << 20


def _source_frame_number(query: dict[str, list[str]], key: str = "frame") -> int | None:
    """One unambiguous ASCII frame index, including Python's integer-size guard."""
    values = query.get(key, [])
    if len(values) != 1 or not values[0].isascii() or not values[0].isdecimal():
        return None
    try:
        return int(values[0])
    except ValueError:
        return None


def byte_range(asked: str, size: int) -> tuple[int, int] | tuple[()] | None:
    """The bytes a `Range` header asks for, first and last inclusive; ``()``
    where it asks for none this server answers in part (several ranges, or
    words it does not read), so the whole file is sent; None where it asks
    only for bytes the file does not have (416), as RFC 9110 reads it."""
    unit, _, spans = asked.partition("=")
    if unit.strip().lower() != "bytes" or "," in spans:
        return ()
    first_said, dash, last_said = spans.strip().partition("-")
    # Digits only: int() also reads "+5" and "1_0", which no range is.
    if not dash or not (first_said or last_said) \
            or not all(part.isdigit() and part.isascii() for part in (first_said, last_said) if part):
        return ()
    if not first_said:
        # The last n bytes; the last none is no bytes at all.
        count = int(last_said)
        if count == 0 or size == 0:
            return None
        return max(0, size - count), size - 1
    first = int(first_said)
    last = int(last_said) if last_said else size - 1
    if first >= size:
        return None
    if last < first:
        return ()
    return first, min(last, size - 1)


def _names_the_tag(header: str | None, tag: str) -> bool:
    """Whether `If-None-Match` names this version of the file."""
    if not header:
        return False
    said = [part.strip() for part in header.split(",")]
    return "*" in said or tag in said or f"W/{tag}" in said


def attachment_named(name: str) -> str:
    """`Content-Disposition` for a download of a file called ``name``, the
    name kept as it is (RFC 6266) where it is not plain ASCII."""
    plain = "".join(c if 32 <= ord(c) < 127 and c not in '"\\' else "_" for c in name)
    if plain == name:
        return f'attachment; filename="{plain}"'
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


PLOT_TITLE_ALIASES = {
    "rmsd": "RMSD",
    "rmsf": "RMSF",
    "rg": "Radius of gyration",
    "hbonds": "Hydrogen bonds",
    "hbond": "Hydrogen bonds",
    "sasa": "SASA",
    "ss": "Secondary structure",
    "secondary_structure": "Secondary structure",
    "dimred_pca": "PCA",
    "pca": "PCA",
    "dimred_mds": "MDS",
    "mds": "MDS",
    "dimred_tsne": "t-SNE",
    "tsne": "t-SNE",
    "cluster_kmeans": "KMeans trajectory scatter",
    "kmeans_trajectory": "KMeans trajectory scatter",
    "kmeans_population": "KMeans population",
    "cluster_kmeans_counts": "KMeans population",
    "cluster_hierarchical": "Hierarchical trajectory scatter",
    "hierarchical_trajectory": "Hierarchical trajectory scatter",
    "hierarchical_population": "Hierarchical population",
    "cluster_hierarchical_counts": "Hierarchical population",
    "cluster_hierarchical_dendrogram": "Hierarchical dendrogram",
    "hierarchical_dendrogram": "Hierarchical dendrogram",
    "cluster_dbscan": "DBSCAN trajectory scatter",
    "dbscan_trajectory": "DBSCAN trajectory scatter",
    "dbscan_population": "DBSCAN population",
    "cluster_dbscan_counts": "DBSCAN population",
    "qvalue": "Native contacts",
    "native_contacts": "Native contacts",
    "dihedrals": "Dihedrals",
    "ramachandran": "Ramachandran plot",
}

DASHBOARD_ASSET_TITLES = {
    "rmsd_dashboard": "RMSD",
    "rmsf_dashboard": "RMSF",
    "rg_dashboard": "Radius of gyration",
    "hbonds_dashboard": "Hydrogen bonds",
    "sasa_dashboard": "SASA",
    "pca_dashboard": "PCA",
    "mds_dashboard": "MDS",
    "tsne_dashboard": "t-SNE",
    "kmeans_trajectory_dashboard": "KMeans trajectory scatter",
    "kmeans_population_dashboard": "KMeans population",
    "hierarchical_trajectory_dashboard": "Hierarchical trajectory scatter",
    "hierarchical_population_dashboard": "Hierarchical population",
    "hierarchical_dendrogram_dashboard": "Hierarchical dendrogram",
    "cluster_hierarchical_dendrogram_dashboard": "Hierarchical dendrogram",
    "dbscan_trajectory_dashboard": "DBSCAN trajectory scatter",
    "dbscan_population_dashboard": "DBSCAN population",
    "ss_dashboard": "Secondary structure",
    "qvalue_dashboard": "Native contacts",
    "dihedrals_dashboard": "Dihedrals",
}

PLOT_CATEGORY_BY_TITLE = {
    "RMSD": "Core Metrics",
    "RMSF": "Core Metrics",
    "Radius of gyration": "Core Metrics",
    "Hydrogen bonds": "Core Metrics",
    "KMeans trajectory scatter": "Clustering",
    "KMeans population": "Clustering",
    "Hierarchical trajectory scatter": "Clustering",
    "Hierarchical population": "Clustering",
    "Hierarchical dendrogram": "Clustering",
    "DBSCAN trajectory scatter": "Clustering",
    "DBSCAN population": "Clustering",
    "PCA": "Additional Analysis",
    "MDS": "Additional Analysis",
    "t-SNE": "Additional Analysis",
    "SASA": "Additional Analysis",
    "Secondary structure": "Additional Analysis",
    "Native contacts": "Additional Analysis",
    "Dihedrals": "Additional Analysis",
    "Ramachandran plot": "Additional Analysis",
}

KEY_PLOT_TITLES = {"RMSD", "RMSF", "Radius of gyration", "Hydrogen bonds", "PCA", "SASA"}

DASHBOARD_TEMPLATE_PATH = Path(__file__).with_name("templates") / "dashboard.html"
#: The most rows of the live record the charts are sent: the whole run,
#: thinned evenly (overview_view.thinned_metrics).
MOST_CHART_SAMPLES = 600
#: The AAi Research Lab's logo (its site's, scaled to 128 px), the avatar
#: at the foot of the sidebar; the standalone dashboard inlines it.
LAB_LOGO = "lab-logo.png"
#: FastMDXplora's mark, white on black, as the tab's icon (made by
#: scripts/make_mark.py). Over the folded sidebar it is written inline, in the
#: accent (``sidebar_icons.ICONS["mark"]``); the standalone dashboard
#: inlines the icon as well.
PRODUCT_MARK = "fastmdx-mark.svg"


@dataclass
class DashboardConfig:
    """Per-dashboard-server knobs supplied by the CLI."""

    ligand_resname: str | None = None
    include_cofactors: bool = False
    binding_pocket_cutoff_A: float = 5.0
    #: The most frames of the trajectory the viewer is sent
    #: (`trajectory_frames.MOST_FRAMES`); fewer where they would pass ten
    #: million atoms times frames.
    max_browser_frames: int = 2000
    refresh_seconds: float = 3.0

    @property
    def binding_pocket_cutoff_m(self) -> float:
        return float(self.binding_pocket_cutoff_A)


@dataclass
class DashboardSession:
    """Background local dashboard server session."""

    server: ThreadingHTTPServer
    thread: threading.Thread
    root: Path
    host: str
    port: int
    requested_port: int
    config: DashboardConfig | None = None
    runtime: DashboardRuntime | None = None
    #: This launch's key; None when hosted (the proxy's secret is the trust).
    key: LaunchKey | None = None

    @property
    def url(self) -> str:
        """The bare address: answered only by a browser that holds this
        launch's cookie, or with the key in a header."""
        return f"http://{self.host}:{self.port}"

    @property
    def keyed_url(self) -> str:
        """The address to open: the bare one with the key, which the first
        request trades for this launch's cookie."""
        if self.key is None:
            return self.url
        return self.key.keyed(self.url + "/")

    @property
    def port_was_changed(self) -> bool:
        # Port 0 explicitly asks the operating system for any free port; that
        # is not a fallback caused by a conflict and should not be reported as
        # one to the user.
        return self.requested_port != 0 and self.port != self.requested_port

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        if self.key is not None:
            _launch_key.stopped(self.port, self.key)

    def wait_forever(self) -> None:
        while self.thread.is_alive():
            time.sleep(0.2)



def make_handler(
    project_root: str | Path,
    config: DashboardConfig | None = None,
    template_html: str | None = None,
    runtime: DashboardRuntime | None = None,
    allow_control: bool = True,
    hosting: Hosting | None = None,
) -> type[BaseHTTPRequestHandler]:
    """The request handler. With `hosting`, the GUI is served to someone
    else through a proxy; see :mod:`fastmdxplora.gui.hosting`."""
    if hosting is not None:
        # The proxy's secret and the listed names are the trust; the bind
        # address is not, since the proxy reaches it over a network.
        allow_control = True

    def _memory_kept() -> dict[str, Any]:
        # Where the Agent's memory of the person is kept: their settings
        # folder here, its host's store when hosted (None for no memory).
        from fastmdxplora.gui.agent_panel import OWN_MEMORY

        if hosting is None:
            return {"store": OWN_MEMORY, "hosted": False}
        return {"store": hosting.memory, "hosted": True}

    root = Path(project_root).resolve()
    app_runtime = runtime or DashboardRuntime(
        workspace_root=root,
        exploration_root=root.parent,
        active_root=root,
    )
    cfg = config or DashboardConfig()
    # Your machines (`/api/remote/...`): see `gui/remote_routes.py`.
    from fastmdxplora.gui.remote_routes import RemoteDesk

    remote_desk = RemoteDesk(app_runtime, hosted=hosting is not None)

    def _structure_path_rule() -> Callable[[Any], str | None]:
        # Hosted, only inside the workspace. Here, a relative path is read
        # from the folder new studies go in, as Run reads it (the run starts
        # there), not from wherever this process was started.
        if hosting is not None:
            return hosting.inside

        def read_from_workspace(given: Any) -> str | None:
            path = Path(str(given)).expanduser()
            return str(path if path.is_absolute()
                       else Path(app_runtime.exploration_root) / path)
        return read_from_workspace
    html = template_html if template_html is not None else _load_template()
    from fastmdxplora.gui.sidebar_icons import with_icons

    html = with_icons(html)
    refresh_seconds = min(60.0, max(1.0, float(cfg.refresh_seconds or 3.0)))
    html = html.replace("__FASTMDX_REFRESH_SECONDS__", f"{refresh_seconds:g}")
    # Whether only the routes listed as answered beyond loopback are
    # answered, so the page offers no way that would then be refused.
    html = html.replace("__FASTMDX_BEYOND_LOOPBACK__", "false" if allow_control else "true")
    # Injected rather than written into the template, so the citation cannot
    # drift from the one the report, the slides and `fastmdx info` print. The
    # GUI carried none at all: the interface the documentation sends a new
    # user to first was the one that never said how to cite the software.
    from html import escape as _escape

    from fastmdxplora import (
        __bibtex__,
        __citation__,
        __copyright__,
        __doi__,
        __expansion__,
        __version__,
    )

    html = html.replace("__FASTMDX_CITATION__", _escape(__citation__))
    html = html.replace("__FASTMDX_DOI__", _escape(__doi__))
    html = html.replace("__FASTMDX_VERSION__", _escape(__version__))
    html = html.replace("__FASTMDX_BIBTEX__", _escape(__bibtex__))
    html = html.replace("__FASTMDX_COPYRIGHT__", _escape(__copyright__))
    # The accent the page opens with before a person chooses one: the
    # service's (`fastmdx gui --accent`), or Cyan (theme-first.js).
    from fastmdxplora.gui.accents import default_accent

    html = html.replace("__FASTMDX_ACCENT__", default_accent())
    # Hosted behind a service, the service's name and line are shown where
    # this software's would be; its name without a line of its own has none,
    # not this software's (the citation and the links to it stay). The
    # person is named per request, below.
    product = hosting.product_name if hosting is not None else ""
    tagline = hosting.product_tagline if hosting is not None else ""
    if not tagline and not product:
        tagline = __expansion__
    # The person's placeholders become random marks first, and the names are
    # put in with one pass each, so no text put in (a name holding a
    # placeholder's spelling) is ever read as a placeholder.
    import re as _re
    import secrets as _secrets

    mark = _secrets.token_hex(8)
    person_marks = {f"__FASTMDX_NAME_{mark}__": "name",
                    f"__FASTMDX_INITIALS_{mark}__": "initials"}
    for spot, which in person_marks.items():
        html = html.replace(f"__FASTMDX_ACCOUNT_{which.upper()}__", spot)
    # The sidebar's line under the name is a service's own only: the
    # product's expansion is on the Cite page and the loading screen.
    brand_line = hosting.product_tagline if hosting is not None else ""
    shown = {"__FASTMDX_TITLE__": product or "FastMDXplora GUI",
             "__FASTMDX_PRODUCT__": product or "FastMDXplora",
             "__FASTMDX_TAGLINE__": tagline,
             "__FASTMDX_BRAND_LINE__": brand_line,
             "__FASTMDX_EXPANSION__": __expansion__}
    html = _re.sub("|".join(shown), lambda m: _escape(shown[m.group(0)]), html)
    # The settings menu at the foot of the sidebar opens with the way back
    # to the service's own page for the person; the GUI has no other.
    account_item = ""
    if hosting is not None and hosting.account_url:
        account_item = (
            '<div class="settings-section">Account</div>'
            f'<a href="{_escape(hosting.account_url)}" class="settings-item" '
            'id="settings-account-link">Your account '
            '<span class="mono settings-hint">runs, files, sign out</span></a>'
            '<div class="settings-divider"></div>')
    html = html.replace("<!--__FASTMDX_ACCOUNT_ITEM__-->", account_item)
    # FastMDXplora's mark as the tab's icon and over the folded sidebar, and
    # the lab's logo as the avatar at the foot of the sidebar; a hosted
    # service's own logo (--product-logo) is all three. The avatar is the
    # person's initials where the proxy names somebody, so the logo goes in
    # per request, below.
    from fastmdxplora.gui.sidebar_icons import icon as _icon

    own_logo = hosting.product_logo if hosting is not None else ""
    html = html.replace("<!--__FASTMDX_LAB_ICON__-->", (
        f'<link rel="icon" href="{_escape(own_logo)}">' if own_logo
        else f'<link rel="icon" type="image/svg+xml" href="/static/{PRODUCT_MARK}">'))
    html = html.replace("<!--__FASTMDX_STRIP_MARK__-->", (
        f'<img class="strip-mark" src="{_escape(own_logo)}" alt="">' if own_logo
        else _icon("mark", "strip-mark")))
    html = html.replace("<!--__FASTMDX_PHONE_MARK__-->", (
        f'<img class="brand-mark-tile" src="{_escape(own_logo)}" alt="">' if own_logo
        else f'<img class="brand-mark-tile" src="/static/{PRODUCT_MARK}" alt="">'))
    avatar = own_logo or f"/static/{LAB_LOGO}"
    logo_mark = f'<img class="sidebar-account-logo" src="{_escape(avatar)}" alt="">'
    logo_spot = f"__FASTMDX_LOGO_{_secrets.token_hex(8)}__"
    html = html.replace("<!--__FASTMDX_LAB_MARK__-->", logo_spot)

    # And, when the service runs studies on its own compute, a way to send
    # one there: the service's page opens with the config, for the person to
    # confirm. Never started from here.
    elsewhere = as_it_is_elsewhere = ""
    if hosting is not None and hosting.runs_url:
        runs = _escape(hosting.runs_url)
        elsewhere = (
            f'<button type="button" class="ghost-btn" id="run-elsewhere" data-runs-url="{runs}" '
            'disabled title="Save the config in your workspace, then open the page that runs '
            'it on a GPU">Run on a GPU</button>')
        as_it_is_elsewhere = (
            f'<button type="button" class="ghost-btn" id="run-as-is-elsewhere" '
            f'data-runs-url="{runs}" disabled title="Open the page that runs this config on '
            'a GPU">Run it on a GPU</button>')
    html = html.replace("<!--__FASTMDX_RUN_ELSEWHERE__-->", elsewhere)
    html = html.replace("<!--__FASTMDX_RUN_AS_IS_ELSEWHERE__-->", as_it_is_elsewhere)
    person_spots = _re.compile("|".join(person_marks))

    def page_for(account_header: str | None) -> str:
        """The page with the person named at the foot of the sidebar: the
        name the proxy sent, with its initials, hosted; the product's name
        (this software's on a person's own machine) and no initials
        otherwise."""
        from fastmdxplora.gui.hosting import Hosting as _Hosting
        from fastmdxplora.gui.hosting import initials

        name = _Hosting.account_name(account_header) if hosting is not None else ""
        said = {"name": name or product or "FastMDXplora", "initials": initials(name)}
        page = person_spots.sub(lambda m: _escape(said[person_marks[m.group(0)]]), html)
        return page.replace(logo_spot, "" if said["initials"] else logo_mark)

    class LiveDashboardHandler(BaseHTTPRequestHandler):
        server_version = "FastMDXLive/1.0"

        def do_GET(self) -> None:  # noqa: N802 - stdlib API
            try:
                self._dispatch()
            except ConnectionError:
                # The caller hung up: a tab closed, a page reloaded. Not a
                # fault, and nobody is left to answer -- writing a 500 to the
                # closed socket only fails a second time. Same policy as the
                # server's own handle_error, which never saw these because
                # the route caught them first.
                logger.debug("dashboard caller %s hung up mid-request", self.client_address)
            except Exception as exc:  # noqa: BLE001 — dashboard must never crash the sim
                logger.warning("dashboard route %s failed: %s", without_the_key(self.path), exc)
                logger.debug("dashboard route %s failed", without_the_key(self.path),
                             exc_info=True)
                self.send_error(500, "Dashboard internal error")

        def do_HEAD(self) -> None:  # noqa: N802 - stdlib API
            """A study's file's size and type without the file, which a
            download manager asks before it fetches in pieces. Only
            `/artifacts/`: every other route's answer is made as it is
            asked for, and making it to send none of it is waste."""
            if self._refused_without_the_key():
                return
            if not urlparse(self.path).path.startswith("/artifacts/"):
                self.send_error(405, "Only a study's files answer HEAD")
                return
            self.do_GET()

        def do_POST(self) -> None:  # noqa: N802 - stdlib API
            try:
                self._dispatch_post()
            except ConnectionError:
                logger.debug("dashboard caller %s hung up mid-request", self.client_address)
            except Exception as exc:  # noqa: BLE001 - exploration errors stay local
                logger.warning("dashboard POST route %s failed: %s",
                               without_the_key(self.path), exc)
                logger.debug("dashboard route %s failed", without_the_key(self.path),
                             exc_info=True)
                # Whatever went wrong, the body may not have been read -- and
                # an unread body costs the caller this message.
                self._drain_request_body()
                self._send_json(
                    {"ok": False, "error": "Dashboard request failed."},
                    status=500,
                )

        def _take_the_ticket(self) -> None:
            """A page's ticket for its study's images (`_TICKETED`) taken out
            of the path, and kept where it is this launch's for the study
            open now. One of an earlier launch or study opens nothing itself."""
            self._ticket_held = self._by_ticket_alone = self._ticket_stale = False
            found = _TICKETED.match(self.path)
            if found is None:
                return
            self.path = "/artifacts/" + self.path[found.end():]
            key = getattr(self.server, "launch_key", None)
            if key is not None:
                self._ticket_held = hmac.compare_digest(
                    found.group(1), key.images_ticket(app_runtime.data_root()))
                self._ticket_stale = not self._ticket_held

        def _dispatch(self) -> None:
            self._take_the_ticket()
            parsed = urlparse(self.path)
            path = parsed.path
            if self._refused_as_not_through_the_proxy():
                return
            if self._refused_without_the_key(ticketed=self._ticket_held):
                return
            if self._refused_as_from_elsewhere(api=path.startswith("/api/")):
                return
            root = app_runtime.data_root()
            if not allow_control:
                if not _get_answered_beyond_loopback(path):
                    # Refused unless listed as open; see the list for why.
                    self._refuse_beyond_loopback()
                    return
                if not is_study(root):
                    # `--output` can name any folder, a home folder
                    # included. Beyond loopback one FastMDXplora did not
                    # write is served as no run at all.
                    root = app_runtime.workspace_root / _NO_CURRENT_RUN
            remote_answer = remote_desk.get(path, parse_qs(parsed.query))
            if remote_answer is not None:
                self._send_json(remote_answer)
                return
            study_root = root
            if path in _READ_FROM_THE_RUN_SHOWN:
                from fastmdxplora.gui.runs_together import run_shown

                if path in ("/structure/frames.dcd", "/structure/frames-topology.pdb") \
                        and "run" in parse_qs(parsed.query):
                    self._send_run_frames(root, parse_qs(parsed.query)["run"][0],
                                          path.endswith(".pdb"))
                    return
                # Chosen in a read held to the study (`_confined`): a run
                # folder linked out of it is passed over, never played.
                shown = _confined(root, run_shown)
                root = shown if isinstance(shown, Path) else root
            if path in {"/", "/index", "/results", "/live"}:
                self._send_html(page_for(self.headers.get(ACCOUNT_HEADER)))
                return
            if path == "/api/stream":
                self._stream_changes()
                return
            if path == "/api/app-state" or path == "/api/explore/state":
                self._send_json(app_runtime.snapshot())
                return
            if path == "/api/agent/conversation":
                from fastmdxplora.gui.agent_panel import read_conversation

                # The study the page is for, by its key: another study's
                # conversation is not given to it.
                self._send_json(read_conversation(
                    app_runtime, page_study=(parse_qs(parsed.query).get("study") or [""])[0]))
                return
            if path == "/api/agent/receipt":
                # What the AI model was sent for one reply, kept beside the
                # conversation; private as the conversations are.
                from fastmdxplora.gui.agent_panel import receipt_endpoint

                self._send_json(receipt_endpoint(
                    app_runtime, (parse_qs(parsed.query).get("sha256") or [""])[0]))
                return
            if path == "/api/file-text":
                # A run's own text file, for the Files tab's preview.
                # Confined to the run root, over the same list of types
                # the Agent's + accepts.
                from fastmdxplora.gui.agent_panel import read_text_file

                # The run being watched, as `/artifacts/` reads it. The
                # workspace was the fallback, and with no run open that is
                # wherever `fastmdx gui` was typed, often a home folder.
                wanted = (parse_qs(parsed.query).get("path") or [""])[0]
                target = root / wanted
                if not allow_control and not _served_beyond_loopback(root, target):
                    self._send_json({"ok": False,
                                     "error": "That file is outside this study."})
                    return
                answer = read_text_file(target, within=root)
                if answer.get("ok") and not _no_study(root):
                    # The study it was read from, as the app state names it
                    # (`active_run`): a page just loaded may not know it yet,
                    # and another study may be opened as it reads.
                    answer["study"] = str(root)
                if answer.get("ok") and answer.get("suffix") in ("md", "markdown"):
                    from fastmdxplora.gui.report_page import render_markdown

                    answer["html"], answer["rendered"] = render_markdown(answer["text"])
                # A file's contents are shown as they are on disk.
                self._send_json(answer, verbatim=("text", "html"))
                return
            if path == "/api/agent/memory":
                # What the Agent remembers of the person: theirs, so on
                # loopback only (unlisted), or hosted in its host's store.
                from fastmdxplora.gui.agent_panel import memory_endpoint

                self._send_json(memory_endpoint(
                    {"reply": (parse_qs(parsed.query).get("reply") or [""])[0]},
                    **_memory_kept()))
                return
            if path == "/api/agent/conversations":
                from fastmdxplora.gui.agent_panel import list_conversations

                self._send_json(list_conversations(app_runtime))
                return
            if path == "/api/browse":
                # Typing a path is a poor ask, and a browser cannot offer a
                # dialog for a folder the server will read: the one it has
                # uploads files to a page. So the walking happens here.
                from fastmdxplora.gui.browse import browse

                query = parse_qs(parsed.query)
                where = query.get("path", [""])[0]
                kind = query.get("kind", [""])[0]
                if hosting is None:
                    self._send_json(browse(where or None, kind or None))
                    return
                inside = self._inside_or_refuse(where)
                if inside is None:
                    return
                listing = browse(inside, kind or None)
                if listing.get("ok"):
                    # The workspace is the top: nothing above it to go to.
                    here = Path(listing["path"])
                    if here == hosting.workspace:
                        listing["parent"] = None
                    listing["home"] = str(hosting.workspace)
                self._send_json(listing)
                return
            if path in ("/api/studies", "/api/compared", "/api/study-thumbnail"):
                # The studies in the workspace, two of them compared, and a
                # figure for a card: read from the studies' records, inside
                # the workspace when hosted, loopback otherwise, as browsing
                # folders is. Two compared are read only as the Compare page
                # reads them, each held to itself (`/api/studies-compared`,
                # which read them unheld, is retired: no page asked it).
                from fastmdxplora.gui import workspace

                query = parse_qs(parsed.query)

                def one(key: str) -> str:
                    return (query.get(key) or [""])[0]

                if path == "/api/studies":
                    named = self._path_for(one("path") or str(app_runtime.exploration_root))
                    if named is None:
                        return
                    # A study linked into the workspace from outside it is
                    # listed; hosted, not read, as every route refuses a
                    # path outside the workspace there.
                    self._send_json(workspace.studies_in(named, linked_in_read=hosting is None))
                    return
                if path == "/api/compared":
                    # The Compare page: two studies or runs, their series too.
                    first, second = self._path_for(one("a")), self._path_for(one("b"))
                    if first is None or second is None:
                        return
                    from fastmdxplora.gui.compare_view import compared

                    # Each of the two read held to itself (`_confined`).
                    self._send_json(compared(first, second))
                    return
                named = self._path_for(one("path"))
                if named is None:
                    return
                # Read held to the study (`workspace.study_thumbnail`): a
                # figure or structure linked out of it is not read.
                # `is_study` is the module's: imported here, it would be a
                # local of the whole handler, unbound on every other route.
                answer = (workspace.study_thumbnail(named, scheme=one("scheme") or "light",
                                                    series=bool(one("series")))
                          if is_study(Path(named)) else {"ok": False, "reason": "not a study"})
                if one("series"):
                    # The numbers of the card's series, for the card to plot
                    # in the page's colours.
                    self._send_json(answer)
                    return
                if not answer.get("data"):
                    # No picture: said why where a record was not read.
                    if answer.get("unavailable"):
                        self._send_json({key: answer[key] for key in
                                         ("ok", "unavailable", "unavailable_why", "not_read")
                                         if key in answer}, status=404)
                    else:
                        self.send_error(404, "Not found")
                    return
                data, kind = answer["data"], answer["kind"]
                self.send_response(200)
                self.send_header("Content-Type", kind)
                if kind == "image/svg+xml":
                    self.send_header("Content-Security-Policy", "default-src 'none'")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/inspect-directory":
                # Someone with a trajectory already should be able to point at
                # the folder and be offered the analyses, rather than being
                # asked to reproduce the simulation first.
                from fastmdxplora.gui.directory_inspect import inspect_directory

                target = parse_qs(parsed.query).get("path", [""])[0]
                if not target:
                    self._send_json(
                        {"ok": False, "error": "No directory given."}, status=400
                    )
                    return
                if hosting is not None:
                    inside = self._inside_or_refuse(target)
                    if inside is None:
                        return
                    target = str(inside)
                self._send_json(inspect_directory(target))
                return
            if path == "/api/schema":
                # Every setting the software accepts, described well enough
                # for the page to draw a control for it. The form used to be
                # written by hand and offered eleven of eighty-three.
                from fastmdxplora.config.loader import ConfigError
                from fastmdxplora.gui.agent_panel import your_defaults
                from fastmdxplora.gui.schema_payload import schema_payload

                # The workspace's defaults offered as the form's: a setting
                # left at one runs with it. A defaults file that is wrong is
                # said, and the form offers FastMDXplora's own meanwhile.
                # Bound beyond loopback the folder's file is neither shown
                # nor said, as `/api/defaults-file` refuses it there: its
                # values, its path and a refusal of it are the workspace's.
                if not allow_control:
                    payload = schema_payload()
                else:
                    try:
                        payload = schema_payload(your_defaults(app_runtime))
                    except ConfigError as exc:
                        payload = schema_payload()
                        payload["defaults_refused"] = str(exc)
                # Where a results folder named rather than pathed will land.
                # The page can then say it instead of leaving somebody to
                # guess which directory "analysis_output" is relative to.
                payload["workspace"] = str(app_runtime.exploration_root)
                self._send_json(payload)
                return
            if path == "/api/defaults-file":
                # The workspace's fastmdx-defaults.yml as Settings' This folder
                # shows it (settings_page.py). Not a service's guests': the
                # workspace and its defaults are the service's.
                if hosting is not None:
                    self._send_json({"ok": False,
                                     "reason": "Not shown or changed here when the GUI is served."},
                                    status=403)
                    return
                from fastmdxplora.gui.settings_page import defaults_said

                self._send_json(defaults_said(app_runtime.exploration_root))
                return
            if path == "/api/problems":
                # A read-only list of the records already shown by status
                # and analysis. Commands and proposed Configs stay on the
                # private fixes route. The key prevents a late request
                # from reading a different study after a switch.
                from fastmdxplora.gui.problems_view import problems_payload
                from fastmdxplora.gui.workspace import study_key

                if _no_study(root):
                    # No study open: said as that, not read as a folder.
                    self._send_json({"ok": True, "study": "", "active_run": None,
                                     "items": [], "notes": [], "read": [],
                                     "unavailable": [], "available": False})
                    return
                wanted = (parse_qs(parsed.query).get("study") or [""])[0]
                if wanted and wanted != study_key(root):
                    self._send_json({"ok": False, "study": study_key(root),
                                     "reason": "The open study changed."})
                    return
                answer = problems_payload(root, admit_evidence=True)
                # A study whose folder has gone is still the one open.
                answer["active_run"] = (str(root) if answer.get("state") == "gone"
                                        or is_study(root) else None)
                self._send_json(answer)
                return
            if path == "/api/status":
                from fastmdxplora.gui.workspace import study_key

                # Read from the study's own records only (`_confined`).
                payload = _confined(root, _status_records)
                if "status" not in payload:
                    # The study's folder could not be opened to hold the
                    # reads to it: nothing of it is read or said.
                    payload = _status_unread()
                payload.update({
                    # Which study this is, as a key (no path said beyond
                    # this computer): a page told of a run ending tells it
                    # from another study's status, read as a study was
                    # opened elsewhere between two polls.
                    "study": study_key(root),
                    # A folder that is not yet a study is not named in the
                    # address: it cannot be opened again as one.
                    "study_named": is_study(root),
                })
                self._send_json(payload)
                return
            if path == "/api/metrics":
                # The whole run, thinned evenly, for the charts: the newest
                # 500 samples alone left a long run's charts its last
                # stretch, without its equilibration or most of production.
                # As many as the person's setting keeps (Chart history).
                from fastmdxplora.gui.overview_view import thinned_metrics

                try:
                    most = int((parse_qs(parsed.query).get("most") or [""])[0])
                except ValueError:
                    most = MOST_CHART_SAMPLES
                most = max(60, min(most, 5000))
                # Read from the study's own records only (`_confined`).
                # A record of it not read gives no chart of the rest.
                self._send_json(_withheld_where_not_read(_confined(
                    root, lambda inside: {"metrics": thinned_metrics(
                        read_metrics(inside, limit=None), most)}), "metrics"))
                return
            if path == "/api/figure-data":
                # The numbers behind an analysis's other figures, to plot
                # them in the page's colours (figure_data.py).
                from fastmdxplora.gui.figure_data import figure_payload

                wanted = (parse_qs(parsed.query).get("figure") or [""])[0]
                # Read from the study's own results only (`_confined`), the
                # figure saying which of its records were not read.
                answer = _confined(root, lambda inside: figure_payload(inside, wanted))
                said = _refusals_said(answer)
                if said:
                    answer["not_read"] = said
                if said and answer.get("ok"):
                    answer["note"] = " ".join(filter(None, [answer.get("note"), said]))
                elif said:
                    answer["reason"] = said
                self._send_json(answer)
                return
            if path == "/api/overview":
                # What the Overview leads with (overview_view.py).
                # Read from the study's own results only (`_confined`).
                from fastmdxplora.gui.overview_view import overview_payload

                # Its ``not_read`` is the count of means not read, which its
                # tiles say each with why (`overview_payload`).
                self._send_json(_confined(
                    root, lambda inside, refused: overview_payload(inside, refused=refused),
                    keeps=True))
                return
            if path == "/api/events":
                # Read from the study's own records only (`_confined`).
                self._send_json(_withheld_where_not_read(_confined(
                    root, lambda inside: {"events": read_events(inside)}), "events"))
                return
            if path == "/api/report":
                from fastmdxplora.gui.report_page import report_payload

                # Read from the study's own records only (`_confined`), the
                # page saying which were not read.
                self._send_json(_said_not_read(_confined(root, report_payload)))
                return
            if path == "/api/study-timeline":
                # What happened to the study, newest first (side panel).
                # Read from the study's own records only (`_confined`), the
                # page saying which were not read.
                from fastmdxplora.gui.study_timeline import timeline_of

                self._send_json(_said_not_read(_confined(root, timeline_of)))
                return
            if path == "/api/timeline":
                # What the Viewer's timeline marks on the frames it plays.
                # Read from the study's own records only (`_confined`).
                from fastmdxplora.gui.timeline_view import timeline_payload

                self._send_json(_said_not_read(_confined(root, timeline_payload)))
                return
            if path == "/api/status-bar":
                # This computer and its GPUs, for the strip under every
                # page. Not for a service's guests: the computer is the
                # service's, not theirs.
                if hosting is not None:
                    self._send_json({"ok": False, "reason": "Not said when the GUI is served."})
                    return
                from fastmdxplora.gui.status_bar import status_bar

                self._send_json(status_bar())
                return
            if path == "/api/methods":
                from fastmdxplora.gui.report_page import methods_payload

                may_read = (None if hosting is None
                            else lambda path: hosting.inside(str(path)) is not None)
                # Read from the study's own records only (`_confined`). A
                # methods text written without a record it reads would say
                # that record's part was not recorded: not given at all.
                answer = _confined(root, lambda inside: methods_payload(inside, may_read=may_read))
                said = _refusals_said(answer)
                if said:
                    answer = {"ok": False, "reason": said,
                              "unavailable": answer["unavailable"],
                              "unavailable_why": answer["unavailable_why"]}
                self._send_json(answer)
                return
            if path == "/api/files-page":
                # The Files page, rendered (`gui/files_page.py`).
                view = (parse_qs(parsed.query).get("view") or ["phases"])[0]
                self._send_files_page(root, "folders" if view == "folders" else "phases")
                return
            if path == "/api/files/deposit":
                # What a data deposit of the study would carry, and the
                # README it would be written with (`fastmdxplora.deposit`).
                from fastmdxplora.deposit import deposit_plan

                query = parse_qs(parsed.query)
                sets = query.get("sets")
                # Read from the study's own records only (`_confined`).
                self._send_json(_said_not_read(_confined(root, lambda inside: deposit_plan(
                    inside, _artifact_records(inside),
                    figures=(query.get("figures") or ["svg"])[0],
                    sets=None if sets is None else [k for k in ",".join(sets).split(",") if k]))),
                    verbatim=("readme",))
                return
            if path == "/api/files/sha256":
                # A file's SHA-256, for a record or a deposit: read once a
                # version of the file. Loopback, like every route not
                # listed: reading a 10 GB trajectory through is work.
                target = self._a_file_of_the_study(
                    root, (parse_qs(parsed.query).get("path") or [""])[0])
                if target is None:
                    return
                from fastmdxplora.deposit import sha256_of

                self._send_json({"ok": True, "path": target.relative_to(root.resolve()).as_posix(),
                                 "sha256": sha256_of(target)})
                return
            if path == "/api/files/zip":
                # Files of the study in one zip: a trajectory and its
                # topology, an analysis's folder. Loopback, like every route
                # not listed: it is work the server does, and a zip of a
                # trajectory is as large as the trajectory.
                query = parse_qs(parsed.query)
                self._send_zip(root, query.get("path") or [],
                               (query.get("name") or ["files"])[0])
                return
            if path == "/api/artifacts" or path == "/api/files":
                self._send_json({"artifacts": self._where_each_is(root, _artifact_records(root))})
                return
            if path == "/api/results" or path == "/api/analyses":
                # Read from the study's own results only (`_confined`).
                payload = _said_not_read(_confined(root, _results_payload))
                if payload.get("ok", True):
                    if payload.get("output_dir"):
                        # The folder as it was opened, not where its links lead.
                        payload["output_dir"] = str(root)
                    self._where_each_is(root, payload.get("artifacts") or [])
                self._send_json(payload)
                return
            if path == "/api/series":
                from fastmdxplora.gui.series import series_over_time, series_payload

                query = parse_qs(parsed.query)
                name = (query.get("analysis") or [""])[0]
                run = (query.get("run") or [""])[0]
                # Read from the study's own results only (`_confined`), a
                # record not read said so (`_said_not_read`): a chart whose
                # structure was not read says that, not that it found none.
                if not name and not run:
                    # Which series there are, for the Viewer's.
                    self._send_json(_said_not_read(_confined(root, series_over_time)))
                    return
                if run:
                    # One run of a study of several, named by its id: only
                    # a run the study records, never a path.
                    from fastmdxplora.gui.runs_compared import run_folder

                    def of_the_run(inside: Path) -> dict[str, Any]:
                        folder = run_folder(inside, run)
                        return (series_payload(folder, name) if folder is not None
                                else {"ok": False, "reason": "no such run in this study"})

                    self._send_json(_said_not_read(_confined(root, of_the_run)))
                    return
                self._send_json(_said_not_read(_confined(
                    root, lambda inside: series_payload(inside, name))))
                return
            if path == "/api/analysis-overview":
                # What every analysis recorded, read together, from the
                # study's own results only: a record linked out of the study,
                # or to a hidden file in it, is not read (`record_access`).
                from fastmdxplora.gui.analysis_overview import overview_of

                self._send_json(_said_not_read(_confined(root, overview_of)))
                return
            if path == "/api/convergence":
                from fastmdxplora.gui.analysis_overview import convergence_payload

                name = (parse_qs(parsed.query).get("analysis") or [""])[0]
                # Read from the study's own results only (`_confined`).
                self._send_json(_said_not_read(_confined(
                    root, lambda inside: convergence_payload(inside, name))))
                return
            if path == "/api/selection":
                from fastmdxplora.gui.selection import selection_for

                query = parse_qs(parsed.query)

                def one(key: str) -> str:
                    return (query.get(key) or [""])[0]

                # Read from the study's own records only (`_confined`): the
                # structure the analyses read and the frames' index, a study
                # copied whole its own (`series.topology_held`).
                self._send_json(_said_not_read(_confined(root, lambda inside: selection_for(
                    inside, chain=one("chain"), resseq=one("resseq"), resname=one("resname"),
                    atom=one("atom"), frames_atom=one("frames_atom") or None))))
                return
            if path == "/api/residue-states":
                # A clicked residue's states, for a new study of the same
                # structure with that residue set.
                from fastmdxplora.gui.selection import states_for

                query = parse_qs(parsed.query)
                # Read from the study's own records only (`_confined`): its
                # Config and the structure it was given, as its setup placed it.
                self._send_json(_said_not_read(_confined(root, lambda inside: states_for(
                    inside, chain=(query.get("chain") or [""])[0],
                    resseq=(query.get("resseq") or [""])[0],
                    resname=(query.get("resname") or [""])[0]))))
                return
            if path == "/api/measure-over-frames":
                from fastmdxplora.gui.measure import over_frames

                query = parse_qs(parsed.query)
                # Read from the study's own records only (`_confined`), and
                # its files named from the study's folder beyond loopback.
                answer = _said_not_read(_confined(root, lambda inside: over_frames(
                    inside, (query.get("a") or [""])[0], (query.get("b") or [""])[0],
                    relative=not allow_control)))
                inside, opened = str(root.resolve()), str(root)
                self._send_json(answer if inside == opened or not allow_control
                                else _as_opened(answer, inside, opened))
                return
            if path == "/api/residue-values":
                # The per-residue results the viewer colours the structure by.
                from fastmdxplora.gui.by_residue import values_by_residue

                # Read from the study's own records only (`_confined`).
                self._send_json(_said_not_read(_confined(root, values_by_residue)))
                return
            if path == "/api/secondary-structure":
                # DSSP for the structure, live frame or frames the viewer was
                # sent, so its cartoon is the study's assignment.
                from fastmdxplora.gui.by_residue import secondary_structure

                of = (parse_qs(parsed.query).get("of") or ["structure"])[0]
                # The frames' read from the study's own records only, and only
                # of the frames it plays (`_from_the_frames`); the structure's
                # and the live frame's from its own records only (`_confined`).
                self._send_json(self._from_the_frames(
                    root, lambda inside: secondary_structure(inside, of))
                    if of == "frames" else _said_not_read(_confined(
                        root, lambda inside: secondary_structure(inside, of))))
                return
            if path == "/api/stopping":
                self._send_json(stopping_card(root))
                return
            if path == "/api/again":
                # What can be run again on the study on screen, and why not,
                # with the analyses it ran last and those this release has.
                # Not answered beyond loopback, like the POST it offers.
                # Read from the study's own records only (`_confined`): what
                # is offered again is planned from its own Config, and is what
                # the POST would do (`_again_answer`).
                self._send_json(_again_answer(root))
                return
            if path == "/api/fixes":
                # What would fix the study on screen, its command and its
                # price. Not answered beyond loopback: it names the
                # commands the POST below runs.
                # Read from the study's own records only (`_fixes_held`): a
                # remedy is not priced from a record linked out of it.
                self._send_json(_fixes_offered(root))
                return
            if path == "/api/runs-compared":
                from fastmdxplora.gui.runs_compared import runs_compared

                # Read from the study's own records only (`_confined`): a
                # batch manifest linked out of it names no run of it. Its
                # runs' paths said as the study was opened.
                answer = _said_not_read(_confined(root, runs_compared))
                inside, opened = str(root.resolve()), str(root)
                self._send_json(answer if inside == opened
                                else _as_opened(answer, inside, opened))
                return
            # The structure, the live frame and what is read of them, below,
            # are read from the study's own records only (`_confined`): one
            # linked out of it, or named outside it, is not read, no other is
            # read in its place, and the answer says it was not read.
            if path == "/api/protein-preview":
                # Beyond loopback a viewer reads what the run has; it does
                # not set this machine redoing work on request.
                regenerate = allow_control and parsed.query == "regenerate=1"
                self._send_json(_said_not_read(_confined(root, lambda inside: (
                    protein_preview_payload(inside, regenerate=regenerate)))))
                return
            if path == "/api/structure-info":
                self._send_json(_said_not_read(_confined(
                    root, lambda inside: _structure_info_payload(inside, cfg))))
                return
            if path == "/api/ligands":
                self._send_json(_said_not_read(_confined(
                    root, lambda inside: _ligands_payload(inside, cfg))))
                return
            if path == "/api/live-frame-index":
                self._send_json(_said_not_read(_confined(root, _live_frame_index)))
                return
            if path == "/api/live-coordinates":
                self._send_json(_said_not_read(_confined(root, _live_coordinates_payload)))
                return
            if path == "/api/frames-info":
                # The trajectory as binary frames: a topology and a DCD.
                from fastmdxplora.gui.runs_together import runs_together
                from fastmdxplora.gui.trajectory_frames import frames_info

                force = allow_control and "force=1" in parsed.query
                # Read from the study's own records only (`_confined`), as
                # an exact frame is: a trajectory or topology linked out of
                # it, or named outside it, is not played, and is said not read.
                together = _confined(study_root, lambda inside: runs_together(
                    inside, most_frames=cfg.max_browser_frames, force=force))
                if together is not None:
                    self._send_json(_said_not_read(together))
                    return
                self._send_json(_said_not_read(_confined(root, lambda inside: frames_info(
                    inside, most_frames=cfg.max_browser_frames,
                    simulation_time_ns_total=_load_json(
                        inside / "simulation" / "simulation_parameters.json"
                    ).get("duration_ns_actual"), force=force))))
                return
            if path == "/api/exact-frame":
                from fastmdxplora.gui.trajectory_frames import exact_frame_info

                query = parse_qs(parsed.query)
                frame = _source_frame_number(query)
                if frame is None:
                    self._send_json({"ok": False,
                                     "reason": "A source frame is a non-negative integer.",
                                     "code": "config.option.wrong_type"})
                    return
                one = lambda key: (query.get(key) or [""])[0]  # noqa: E731
                # Read from the study's own records only (`_confined`): a
                # trajectory or topology linked out of it is said not read.
                self._send_json(_said_not_read(_confined(root, lambda inside: exact_frame_info(
                    inside, frame, most_frames=cfg.max_browser_frames,
                    source_signature=one("signature") or None,
                    on=one("on") or "none", ligand=one("ligand") or None,
                    cutoff_angstrom=one("cutoff") or 5.0, to=one("to") or "first"))))
                return
            if path == "/api/open-output":
                if hosting is not None:
                    # A file manager would open on the server, not in front
                    # of the person; the Files tab is how they reach it.
                    self._send_json({"opened": False, "path": str(root),
                                     "detail": "Not available in a hosted GUI."})
                    return
                if _no_study(root):
                    self._send_json({"opened": False, "path": "",
                                     "detail": "No study is open."})
                    return
                opened, detail = _open_local_path(root)
                self._send_json({
                    "opened": opened,
                    "path": str(root),
                    "detail": detail,
                })
                return
            if path == "/analysis-figures-svg.zip":
                self._send_svg_bundle(root)
                return
            if path == "/structure/topology.pdb":
                wanted = parse_qs(parsed.query).get("solvent", ["0"])[0]
                self._send_structure(
                    root, with_solvent=wanted.lower() in {"1", "true", "yes"}
                )
                return
            if path == "/structure/live-frame.pdb":
                self._send_live_frame(root)
                return
            if path == "/structure/live-frame.dcd":
                self._send_live_coordinates(root)
                return
            if path in ("/structure/frames.dcd", "/structure/frames-topology.pdb"):
                self._send_frames(root, path.rsplit("/", 1)[1],
                                  parse_qs(parsed.query, keep_blank_values=True))
                return
            if path == "/structure/exact-frame.xtc":
                from fastmdxplora.gui.trajectory_frames import exact_frame_xtc

                query = parse_qs(parsed.query)
                frame = _source_frame_number(query)
                signature = (query.get("signature") or [""])[0]
                if frame is None or not signature:
                    self.send_error(400, "A source frame and its trajectory signature are required")
                    return
                one = lambda key: (query.get(key) or [""])[0]  # noqa: E731
                # Read from the study's own records only (`_confined`).
                data, details = _bytes_confined(root, lambda inside: exact_frame_xtc(
                    inside, frame, most_frames=cfg.max_browser_frames,
                    source_signature=one("signature") or None,
                    on=one("on") or "none", ligand=one("ligand") or None,
                    cutoff_angstrom=one("cutoff") or 5.0, to=one("to") or "first"))
                if data is None:
                    # A fixed reason: the details are said by /api/exact-frame,
                    # where a hosted page has them scrubbed of paths.
                    busy = details.get("code") == "environment.service.busy"
                    self.send_error(503 if busy else 404, "Exact frame unavailable")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/frames-pieces":
                from fastmdxplora.gui.trajectory_frames import frames_pieces

                # Read from the study's own records only (`_confined`), and
                # only of the frames the study plays now (`_frames_played`).
                self._send_json(_said_not_read(_confined(root, lambda inside: frames_pieces(
                    inside) if self._frames_played(inside) else {
                        "ok": False, "reason": "There are no frames yet."})))
                return
            if path == "/structure/frames-piece.xtc":
                from fastmdxplora.gui.trajectory_frames import PIECES

                k = (parse_qs(parsed.query).get("k") or [""])[0]
                if not (k.isascii() and k.isdigit()):
                    self.send_error(404, "No such piece of the frames")
                    return
                # Read from the study's own records only (`_bytes_confined`).
                data, _ = _bytes_confined(root, lambda inside: (_held_bytes(
                    inside / "simulation" / PIECES / f"piece_{k}.xtc")
                    if self._frames_played(inside) else None, {}))
                if data is None:
                    self.send_error(404, "No such piece of the frames")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/views":
                from fastmdxplora.gui.saved_views import views_of

                # Read from the study's own records only (`_confined`).
                self._send_json(_said_not_read(_confined(root, views_of)))
                return
            if path == "/api/viewer-atoms":
                # The atoms a typed selection names in what the Viewer renders.
                from fastmdxplora.gui.viewer_selections import atoms_selected

                query = parse_qs(parsed.query)
                one = lambda key: (query.get(key) or [""])[0]  # noqa: E731
                def selected(inside: Path) -> dict[str, Any]:
                    pdb, key = _viewer_structure(
                        inside, one("of"), with_solvent=one("solvent").lower() in {"1", "true"})
                    return atoms_selected(pdb, one("expression"), key=key)

                # The frames' topology read from the study's own records only,
                # and only of the frames it plays (`_from_the_frames`); the
                # structure and the live frame from its own records only.
                self._send_json(self._from_the_frames(root, selected) if one("of") == "frames"
                                else _said_not_read(_confined(root, selected)))
                return
            if path == "/api/viewer-selections":
                from fastmdxplora.gui.viewer_selections import selections_of

                # Read from the study's own records only (`_confined`).
                self._send_json(_said_not_read(_confined(root, selections_of)))
                return
            if path == "/api/scenes":
                from fastmdxplora.scenes import scenes_of

                # Read from the study's own records only (`_confined`).
                self._send_json(_said_not_read(_confined(root, scenes_of)))
                return
            if path == "/api/movies":
                # What a movie is made with on this computer, and the movies
                # made. Not answered beyond loopback: it names this
                # computer's ffmpeg, and making one writes the study.
                from fastmdxplora.movies import encoding, movies_of

                # Read from the study's own records only (`_confined`).
                made = _said_not_read(_confined(root, movies_of))
                self._send_json({**encoding(), **{key: made[key] for key in
                                                  ("not_read", "unavailable") if key in made},
                                 "movies": made.get("movies") or []})
                return
            if path.startswith("/scenes/"):
                # One file of a scene written with the study, so a viewer
                # given the scene's address finds the files it names.
                self._send_scene_member(root, path.removeprefix("/scenes/"))
                return
            # What the Viewer computes from the frames it plays, below, is
            # read from the study's own records only, and only of the frames
            # it plays (`_from_the_frames`): a frame, topology or record
            # beside them linked out of it is not read, and said not read.
            if path == "/api/chain-contacts":
                from fastmdxplora.gui.chain_contacts import CONTACTS_FILE, chain_contacts

                self._send_json(self._from_the_frames(root, chain_contacts,
                                                      f"simulation/{CONTACTS_FILE}"))
                return
            if path == "/api/interactions-over-frames":
                from fastmdxplora.gui.interactions_over_frames import interactions_over_frames

                self._send_json(self._from_the_frames(
                    root, interactions_over_frames,
                    "analysis/pl_interactions/pl_interactions_frames.json",
                    "analysis/pl_interactions/pl_interactions.dat"))
                return
            if path == "/api/frames-superposed":
                query = parse_qs(parsed.query)
                self._send_json(self._from_the_frames(
                    root, lambda inside: _frames_superposed_payload(inside, query)))
                return
            if path == "/api/occupancy":
                query = parse_qs(parsed.query)
                self._send_json(self._from_the_frames(
                    root, lambda inside: _occupancy_payload(inside, query),
                    *_occupancy_records(query)))
                return
            if path == "/structure/occupancy.dx":
                self._send_occupancy(root, parse_qs(parsed.query))
                return
            if path == "/api/motion":
                from fastmdxplora.gui.motion import motion

                query = parse_qs(parsed.query)
                self._send_json(self._from_the_frames(
                    root, lambda inside: motion(inside, (query.get("mode") or ["1"])[0],
                                                (query.get("scale") or ["1"])[0]),
                    "simulation/motion_modes.npz", "analysis/dimred/dimred_pca_modes.npz",
                    "analysis/dimred/options.json"))
                return
            if path == "/api/beside":
                # Another study's frames beside this one's. Not answered
                # beyond loopback: it reads a study the request names.
                from fastmdxplora.gui.beside import beside

                named = self._path_for((parse_qs(parsed.query).get("path") or [""])[0])
                if named is None:
                    return
                if not named:
                    self._send_json({"ok": False, "reason": "No study was named."})
                    return
                # The study named is read first, held to itself (`_confined`),
                # as `/api/compared` reads each study it is named: its frames,
                # topology and RMSF linked out of it are not read, and said
                # not read by its name. Then this study's frames, what is
                # written beside them and the records read with them, its own
                # records only (`_from_the_frames`).
                from fastmdxplora.gui.beside import BESIDE, the_other

                other = _confined(Path(named).expanduser(), lambda inside: the_other(
                    inside, most_frames=cfg.max_browser_frames))
                unread = _the_other_not_read(other)
                if not other.get("ok"):
                    # What it did not read is said where the Viewer says why
                    # it shows nothing.
                    said = {key: value for key, value in other.items()
                            if key in ("ok", "reason", "code")}
                    if unread:
                        said.update(not_read=unread, reason=f"{said.get('reason')} {unread}")
                    self._send_json(said)
                    return
                answer = self._from_the_frames(root, lambda inside: beside(
                    inside, other, most_frames=cfg.max_browser_frames), BESIDE)
                unsaved = answer.get("not_saved")
                if not answer.get("ok") and unsaved and unsaved not in str(answer.get("reason")):
                    # A record not saved (a full disk) is said where the
                    # Viewer says why the study beside is not shown.
                    answer["reason"] = f"{answer.get('reason')} {unsaved}"
                if unread:
                    answer["not_read"] = " ".join(filter(None, (answer.get("not_read"),
                                                                unread)))
                    if answer.get("ok") and answer.get("said"):
                        # Said beside what it plays, as the Viewer shows it.
                        answer["said"] = f"{answer['said']} {unread}"
                    elif not answer.get("ok"):
                        answer["reason"] = f"{answer.get('reason')} {unread}"
                self._send_json(answer)
                return
            if path in ("/structure/beside.pdb", "/structure/beside.dcd"):
                from fastmdxplora.gui.beside import BESIDE, beside_file

                name = beside_file((parse_qs(parsed.query).get("key") or [""])[0],
                                   path[-4:])
                # Read from the study's own records only (`_bytes_confined`).
                data, _ = _bytes_confined(root, lambda inside: (_held_bytes(
                    inside / BESIDE / name) if name else None, {}))
                if data is None:
                    self.send_error(404, "No such study beside this one")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream"
                                 if path.endswith(".dcd") else "chemical/x-pdb; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path in ("/api/pocket-volume", "/structure/pocket.dx"):
                from fastmdxplora.gui.pocket_volume import pocket_points, pocket_volume

                asked = parse_qs(parsed.query)
                one = lambda key: (asked.get(key) or [None])[0]  # noqa: E731
                if path == "/api/pocket-volume":
                    self._send_json(self._from_the_frames(
                        root, lambda inside: pocket_volume(inside, one("ligand"),
                                                           one("cutoff") or 5.0),
                        *_pocket_records(one("ligand"), one("cutoff") or 5.0)))
                    return
                said = self._from_the_frames(root, lambda inside: dict(zip(
                    ("text", "reason"), pocket_points(inside, one("ligand"),
                                                      one("cutoff") or 5.0, one("frame")))))
                text = said.get("text")
                # A fixed reason where a record was refused: no path is said.
                reason = said.get("reason") or "No pocket for that frame"
                if text is None:
                    self.send_error(404, reason)
                    return
                data = text.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path in ("/api/contact-map", "/api/contact-pair"):
                from fastmdxplora.gui.contact_map import contact_map, contact_pair

                from fastmdxplora.gui.contact_map import MAP_FILE

                asked = parse_qs(parsed.query)
                one = lambda key: (asked.get(key) or [None])[0]  # noqa: E731
                self._send_json(self._from_the_frames(
                    root, lambda inside: contact_pair(inside, one("a"), one("b"))
                    if path == "/api/contact-pair"
                    else contact_map(inside, one("first"), one("second"), one("method")),
                    f"simulation/{MAP_FILE}", *_CLUSTER_RECORDS))
                return
            if path == "/api/backbone-angles":
                from fastmdxplora.gui.backbone_angles import ANGLES_FILE, backbone_angles

                self._send_json(self._from_the_frames(root, backbone_angles,
                                                      f"simulation/{ANGLES_FILE}"))
                return
            if path == "/api/states":
                from fastmdxplora.gui.states import states_of

                method = (parse_qs(parsed.query).get("method") or [None])[0]
                self._send_json(self._from_the_frames(
                    root, lambda inside: states_of(inside, method), *_CLUSTER_RECORDS))
                return
            if path == "/api/state-difference":
                query = parse_qs(parsed.query)
                self._send_json(self._from_the_frames(
                    root, lambda inside: _state_difference_payload(inside, query),
                    *_superposed_records(query)))
                return
            if path == "/api/water-sites":
                from fastmdxplora.gui.occupancy import water_sites_placed

                self._send_json(self._from_the_frames(
                    root, water_sites_placed, "analysis/water_sites/options.json",
                    "analysis/water_sites/water_sites.dat"))
                return
            if path in ("/api/pore-profile", "/structure/pore.dx"):
                from fastmdxplora.gui.pore import RECORDS, pore_profile, pore_surface

                if path == "/api/pore-profile":
                    self._send_json(self._from_the_frames(root, pore_profile, *RECORDS))
                    return
                said = self._from_the_frames(root, lambda inside: dict(zip(
                    ("text", "reason"), pore_surface(inside))), *RECORDS)
                text = said.get("text")
                if text is None:
                    # A fixed reason where a record was refused: no path is said.
                    self.send_error(404, said.get("reason") or "No pore to show")
                    return
                data = text.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path.startswith("/static/"):
                self._send_static_asset(path.removeprefix("/static/"))
                return
            if path.startswith("/artifacts/"):
                self._send_artifact(
                    root,
                    path.removeprefix("/artifacts/"),
                    download="download=1" in parsed.query,
                )
                return
            self.send_error(404, "Not found")

        def _dispatch_post(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if self._refused_as_not_through_the_proxy(posting=True):
                return
            if self._refused_without_the_key(posting=True):
                return
            if self._refused_as_from_elsewhere(api=True, posting=True):
                return
            if not allow_control and path not in POSTS_ANSWERED_BEYOND_LOOPBACK:
                # Refused unless listed as open; see the list for why.
                self._refuse_beyond_loopback()
                return
            if path.startswith("/api/movies/") and path.endswith("/frame"):
                # A frame of a movie, a PNG as the body rather than JSON.
                self._add_movie_frame(path.removeprefix("/api/movies/").removesuffix("/frame"))
                return
            payload = self._read_json_body()
            remote_answer = remote_desk.post(path, payload or {})
            if remote_answer is not None:
                self._send_json(remote_answer)
                return
            if path == "/api/files/reveal":
                # A file of the study shown in the file manager, selected:
                # on the person's own computer only, where a window opening
                # is in front of them.
                if hosting is not None:
                    self._send_json({"ok": False, "error": "Not available in a hosted GUI."})
                    return
                target = self._a_file_of_the_study(app_runtime.data_root(),
                                                   str((payload or {}).get("path") or ""))
                if target is None:
                    return
                shown, detail = _reveal_local_path(target)
                self._send_json({"ok": shown, "error": "" if shown else detail})
                return
            if path == "/api/files/deposit":
                # The deposit written into the study's deposit/ folder: it
                # writes on this machine, so loopback, as every route not
                # listed, or a hosted GUI's own study.
                from fastmdxplora.deposit import write_deposit

                root = app_runtime.data_root()
                if _no_study(root):
                    self._send_json({"ok": False, "error": "No study is open."})
                    return
                if app_runtime.snapshot().get("process_running"):
                    self._send_json({"ok": False, "error": "The study is running: a deposit of "
                                     "it now would carry what is still being written."})
                    return
                asked = payload if isinstance(payload, dict) else {}

                def written(inside: Path) -> dict[str, Any]:
                    # Held to the study (`_confined`): its records read from
                    # it alone, and nothing written through a link out of it.
                    from fastmdxplora.gui.trajectory_frames import _linked_out

                    if _linked_out(inside / "deposit"):
                        return {"ok": False, "error": "Where the deposit would be written is "
                                                      "not one of this study's own records."}
                    return write_deposit(inside, _artifact_records(inside),
                                         sets=[str(k) for k in asked.get("sets") or []],
                                         figures=str(asked.get("figures") or "svg"))

                said = _said_not_read(_confined(root, written))
                if said.get("ok"):
                    said["href"] = f"/artifacts/{quote(said['path'])}?download=1"
                self._send_json(said)
                return
            if path == "/api/files/clear-scratch":
                # The Viewer's and the live view's scratch removed, after the
                # page has asked (`dry` says what would go). On the person's
                # own computer only: it deletes files.
                if hosting is not None:
                    self._send_json({"ok": False, "error": "Not available in a hosted GUI."})
                    return
                from fastmdxplora.gui.files_page import clear_scratch

                root = app_runtime.data_root()
                if _no_study(root):
                    self._send_json({"ok": False, "error": "No study is open."})
                    return
                records = _artifact_records(root)
                running = bool(app_runtime.snapshot().get("process_running"))
                # Each run's records read held to the study (`_confined`): a
                # run whose record is linked out of it keeps its snapshots.
                said = _confined(root, lambda inside: clear_scratch(
                    inside, records, running=running, dry=bool((payload or {}).get("dry"))))
                if "files" not in said:
                    said = {"ok": False, "error": said.get("reason"), "files": 0, "bytes": 0,
                            "snapshots": 0, "kept": []}
                self._send_json(_said_not_read(said))
                return
            if path == "/api/study-tags":
                # A study's tags and note, as the person set them on its card,
                # kept in its folder beside its records (study_tags.py).
                from fastmdxplora.gui.workspace import _out_of_its_study
                from fastmdxplora.study_tags import change_tags, set_tags

                named = self._path_for(str(payload.get("path") or ""))
                if named is None:
                    return
                out = _out_of_its_study(Path(named))
                if out:
                    # A run linked out of its study, as All studies lists
                    # it: not read, so not tagged or archived there.
                    self._send_json({"ok": False, "reason": (
                        f"{out} is a link to a folder outside the study: it is not read, "
                        "and its tags are not changed.")})
                    return
                if not is_study(Path(named)):
                    self._send_json({"ok": False, "reason": f"{named} is not a study."})
                    return

                # The page sends a change (tags added and taken off, archived
                # or not), applied to the tags as kept: a tag kept since it
                # read the study, by an AI app or another window, stays. A
                # whole list given replaces them, as before. Held to the
                # study, as its card is read: tags linked out of it are not
                # read, so not changed.
                def kept(inside: Path) -> dict[str, Any]:
                    if "tags" in payload:
                        return set_tags(inside, payload.get("tags"), payload.get("note"),
                                        archived=payload.get("archived"))
                    return change_tags(inside, payload.get("add"), payload.get("remove"),
                                       payload.get("note"), archived=payload.get("archived"))

                self._send_json(_confined(Path(named), kept))
                return
            if path == "/api/movies":
                # A movie of the study's frames started: ffmpeg on this
                # computer encodes the frames the Viewer sends (movies.py).
                from fastmdxplora.movies import start_movie

                study = app_runtime.data_root()
                if not is_study(study):
                    self._send_json({"ok": False, "reason": "No study is open to save it in."})
                    return
                from fastmdxplora.gui.trajectory_frames import _linked_out
                from fastmdxplora.movies import MOVIES_DIR

                # Held to the study (`_confined`): nothing is written through
                # a folder linked out of it.
                linked = _said_not_read(_confined(study, lambda inside: {
                    "ok": not _linked_out(inside / MOVIES_DIR)}))
                if not linked.get("ok"):
                    self._send_json({**linked, "reason": (
                        "Where the movie would be written is not one of this study's own "
                        "records, so it is not made.")})
                    return
                self._send_json(start_movie(study, payload.get("name"), fps=payload.get("fps"),
                                            width=payload.get("width"),
                                            height=payload.get("height"),
                                            about=str(payload.get("about") or "")))
                return
            if path.startswith("/api/movies/"):
                from fastmdxplora.movies import cancel_movie, finish_movie

                key, _, action = path.removeprefix("/api/movies/").partition("/")
                if action == "finish":
                    self._send_json(finish_movie(key))
                elif action == "cancel":
                    self._send_json(cancel_movie(key))
                else:
                    self.send_error(404, "Not found")
                return
            if path == "/api/scenes":
                # A view of the Viewer written with the study as a scene.
                from fastmdxplora.gui.viewer_selections import selections_of
                from fastmdxplora.scenes import write_scene

                study = app_runtime.data_root()
                refused = _page_study_refused(study, payload)
                if refused:
                    self._send_json(refused, status=409)
                    return
                if not is_study(study):
                    self._send_json({"ok": False, "reason": "No study is open to save it in."})
                    return
                ligands = payload.get("ligands")
                highlight = payload.get("highlight")
                view = payload.get("view")
                # A scene at a frame is made of the frames the Viewer plays.
                framed = isinstance(view, dict) and type(view.get("frame")) is int
                from fastmdxplora.gui.runs_together import run_shown

                def made(inside: Path) -> dict[str, Any]:
                    # Read from the study's own records only (`_confined`):
                    # its selections, the run it plays, the structure, the
                    # frames and what colours them. A frame, topology or
                    # record linked out of it is not read, and said not read.
                    selections = (selections_of(inside)["selections"]
                                  if payload.get("selections", True) else [])
                    if isinstance(highlight, str) and highlight.strip():
                        # Atoms to show, as a scene the Agent proposed names them.
                        from fastmdxplora.scenes import highlighted

                        selections = [*selections, highlighted(highlight.strip()[:500],
                                                               payload.get("labels") is True)]
                    # A study of several runs: the run the Viewer plays, alone.
                    played = run_shown(inside)
                    played = played if isinstance(played, Path) else None
                    refused = self._frames_refused(played or inside) if framed else None
                    if refused:
                        return refused
                    said = write_scene(
                        inside, payload.get("name"), view, selections=selections or None,
                        ligands=[str(n) for n in ligands][:20] if isinstance(ligands, list)
                        else None, source=played, most_frames=cfg.max_browser_frames)
                    if played is not None and said.get("ok"):
                        said["notes"] = [*said.get("notes", []),
                                         f"The scene is of the run played ({played.name}) "
                                         "alone: the other runs are not part of it."]
                    return said

                said = _said_not_read(_confined(study, made))
                inside, opened = str(study.resolve()), str(study)
                self._send_json(said if inside == opened else _as_opened(said, inside, opened))
                return
            if path == "/api/viewer-selections":
                # A selection of the Viewer named in the study, or forgotten.
                from fastmdxplora.gui.viewer_selections import delete_selection, save_selection

                study = app_runtime.data_root()
                refused = _page_study_refused(study, payload)
                if refused:
                    self._send_json(refused, status=409)
                    return
                if not is_study(study):
                    self._send_json({"ok": False, "reason": "No study is open to save it in."})
                    return
                # Held to the study (`_confined`): selections linked out of it
                # are not read, nor written over.
                self._send_json(_said_not_read(_confined(study, lambda inside: (
                    delete_selection(inside, payload.get("name"))
                    if payload.get("action") == "delete"
                    else save_selection(inside, payload.get("name"),
                                        payload.get("selection"))))))
                return
            if path == "/api/views":
                # A view of the Viewer saved with the study, or forgotten.
                from fastmdxplora.gui.saved_views import delete_view, save_view

                study = app_runtime.data_root()
                refused = _page_study_refused(study, payload)
                if refused:
                    self._send_json(refused, status=409)
                    return
                if not is_study(study):
                    self._send_json({"ok": False, "reason": "No study is open to save it in."})
                    return
                # Held to the study (`_confined`): views linked out of it are
                # not read, nor written over.
                self._send_json(_said_not_read(_confined(study, lambda inside: (
                    delete_view(inside, payload.get("name"))
                    if payload.get("action") == "delete"
                    else save_view(inside, payload.get("name"), payload.get("view"))))))
                return
            if path == "/api/run":
                # Runs what the config describes rather than what a form was
                # wired for, which is how an analysis of an existing
                # trajectory can be started at all.
                self._send_json(_with_its_study_key(app_runtime.launch_from_config(
                    payload or {},
                    dashboard_url=self.headers.get("Origin"),
                )))
                return
            if path == "/api/agent/model":
                # Reading and setting which AI model to ask. The key is
                # accepted here and stored by `save_choice`, which puts it
                # in a file of its own; it is never echoed back, never put
                # in a config, and never logged.
                from fastmdxplora.gui.agent_panel import model_endpoint

                self._send_json(model_endpoint(payload or {}))
                return
            if path == "/api/agent/memory":
                # Changing what the Agent remembers of the person, from
                # Settings: loopback only, or hosted in its host's store.
                from fastmdxplora.gui.agent_panel import memory_endpoint

                self._send_json(memory_endpoint(payload or {}, **_memory_kept()))
                return
            if path == "/api/agent/run":
                # Starting a study, so it needs the machine's trust -- which
                # it has only on loopback, like every route not listed open.
                from fastmdxplora.gui.agent_panel import run_endpoint

                self._send_json(run_endpoint(
                    payload or {}, app_runtime,
                    dashboard_url=self.headers.get("Origin")))
                return
            if path == "/api/agent/run-summary":
                # What a run the Agent started found, from its records.
                from fastmdxplora.gui.agent_panel import run_summary_endpoint

                self._send_json(run_summary_endpoint(
                    payload or {}, app_runtime,
                    path_for=hosting.inside if hosting is not None else None))
                return
            if path == "/api/agent/review-config":
                # Choosing among actual Config values, never applying paths
                # supplied by the browser. This checks; it does not launch.
                from fastmdxplora.gui.config_review import review_config

                self._send_json(review_config(payload or {}))
                return
            if path == "/api/agent/propose":
                # A sentence in, a config out -- through the same
                # `propose_config` the CLI uses and the same validator a
                # hand-written config goes through. Nothing here decides
                # whether a config is acceptable.
                from fastmdxplora.gui.agent_panel import propose_endpoint

                self._send_json(propose_endpoint(
                    payload or {}, app_runtime,
                    path_for=hosting.inside if hosting is not None else None,
                    memory_store=_memory_kept()["store"]))
                return
            if path == "/api/agent/propose-stream":
                # The same, sent on as the AI model writes it, and stopped when
                # the page stops reading.
                self._stream_proposal(payload or {})
                return
            if path == "/api/load-config":
                # Bringing a config into the form so it can be changed. The
                # file is read and never written: anything altered is saved as
                # a new one.
                #
                # Either a path or the config itself. The agent panel holds
                # one as a mapping and never as a path, and the mapping from
                # a config to form state is here rather than in the browser
                # -- it decides the starting point from whether an analysis
                # names a trajectory, strips the keys the form owns, and
                # splits a comma-joined analysis list. A second copy of that
                # in JavaScript is where the two would drift.
                from fastmdxplora.gui.config_builder import (
                    load_config_into_state,
                    state_from_config,
                )

                request = payload or {}
                given = request.get("config")
                if isinstance(given, dict):
                    self._send_json(state_from_config(given))
                else:
                    named = self._path_for(request.get("path"))
                    if named is None:
                        return
                    self._send_json(load_config_into_state(named))
                return
            if path == "/api/run-config":
                # Running a config exactly as it stands, which is a different
                # act from running what the form currently describes.
                request = payload or {}
                named = self._path_for(request.get("path"))
                if named is None:
                    return
                self._send_json(_with_its_study_key(app_runtime.launch_existing_config(
                    named,
                    output=request.get("output"),
                    dashboard_url=self.headers.get("Origin"),
                )))
                return
            if path == "/api/check-config":
                # A config that has been elsewhere -- edited by hand, carried
                # to a cluster and back -- should be able to say whether it
                # still runs before an hour of compute queues behind it.
                from fastmdxplora.gui.config_builder import check_config_file

                named = self._path_for((payload or {}).get("path"))
                if named is None:
                    return
                # As Run as it stands will judge it: systems required, and
                # with the defaults the run will find where it writes. It
                # said "Runs." of a config the run then refused.
                from fastmdxplora.gui.exploration import (
                    _defaults_found_from,
                    _folder_taken_said,
                    _no_such_home_said,
                )

                no_home = None
                try:
                    where = app_runtime.output_of_existing_config(named)
                except RuntimeError as exc:
                    where, no_home = None, _no_such_home_said(exc)
                checked = check_config_file(
                    named, to_run=True,
                    defaults=_defaults_found_from(where) if where is not None else None,
                    base=app_runtime.exploration_root)
                if checked.get("ok"):
                    checked["folder_refused"] = no_home if where is None else (
                        _folder_taken_said(where, hosted=hosting is not None))
                self._send_json(checked)
                return
            if path == "/api/start-waits":
                # A start refused because other work is going here (another
                # window's run, an AI app's): asked again, of the form or the
                # file as it is now, so the refusal goes when that work ends.
                asked = payload if isinstance(payload, dict) else {}
                if asked.get("path"):
                    named = self._path_for(asked.get("path"))
                    if named is None:
                        return
                    from fastmdxplora.gui.exploration import _json_mapping_or_yaml

                    config = _json_mapping_or_yaml(Path(named))
                    where = _asked_of_the_disk(
                        lambda: app_runtime.output_of_existing_config(named))
                else:
                    from fastmdxplora.gui.config_builder import build_config

                    form = asked.get("form") if isinstance(asked.get("form"), dict) else {}
                    yours, where = _defaults_of_the_form(app_runtime, form, hosting is not None)
                    try:
                        config = build_config(form, defaults=yours)
                    except Exception:  # noqa: BLE001 -- a value half typed, said by the check
                        config = {}
                if not config:
                    # What would start is not known, so nor is whether it waits.
                    self._send_json({"ok": False})
                    return
                self._send_json({"ok": True, "waits": app_runtime.still_waits(config, where)})
                return
            if path == "/api/preview-system":
                # What the form's study will build and cost, while the form
                # is still open: the box, the particle count, the time on
                # this machine and what is worth knowing about the structure.
                from fastmdxplora.gui.preview import system_preview

                form = payload if isinstance(payload, dict) else {}
                # As `/api/config` does, and only where it does.
                yours = _defaults_of_the_form(app_runtime, form, hosting is not None)[0] \
                    if allow_control else None
                self._send_json(system_preview(
                    form, path_for=_structure_path_rule(), defaults=yours))
                return
            if path == "/api/structure-facts":
                # What a structure in the form's list of systems holds, for
                # its row: read, never prepared. The same path rule as the
                # preview, so a hosted form reads only its workspace.
                from fastmdxplora.gui.preview import structure_facts

                self._send_json(structure_facts(
                    (payload or {}).get("system"), path_for=_structure_path_rule()))
                return
            if path == "/api/save-config":
                # Hosted, for the service's page that runs a study on its
                # own compute (--runs-url): the builder's config saved in
                # the workspace, for that page to open with. Offered only
                # when the service said where that page is.
                if hosting is None or not hosting.runs_url:
                    self._send_json({"ok": False, "error": "Not offered here."}, status=404)
                    return
                self._send_json(app_runtime.save_config_for_elsewhere(payload or {}))
                return
            if path == "/api/defaults-file":
                # A setting of This folder set, taken back or given its
                # reason, written into the file and checked as any defaults
                # file is; refused with why, the file left as it was.
                if hosting is not None:
                    self._send_json({"ok": False, "reason": "Not changed here when the GUI is served."},
                                    status=403)
                    return
                from fastmdxplora.gui.settings_page import defaults_changed

                self._send_json(defaults_changed(app_runtime.exploration_root, payload or {}))
                return
            if path == "/api/config":
                # The file the page would run, handed back instead. A laptop
                # is a poor place to run fifty nanoseconds and a cluster is a
                # poor place to decide what to run, so the decisions are made
                # here and the file goes where the compute is. It is put
                # through the command line's own validator first, so a
                # configuration that would fail there fails here, while the
                # form that produced it is still on the screen.
                from fastmdxplora.gui.config_builder import config_yaml, export_config

                request = payload or {}
                if isinstance(request.get("config"), dict):
                    self._send_json(export_config(request["config"], full=bool(request.get("full"))))
                    return
                # With your defaults, as Run will be given them: the plan
                # says the values the run takes, and a value set back to
                # FastMDXplora's own over yours is kept in the file. A
                # defaults file that is wrong is said by the schema's route,
                # and the file is written without it meanwhile. Bound beyond
                # loopback the folder's file is neither shown nor said, as the
                # schema's route offers FastMDXplora's own values there: the
                # config is drawn from those, as the form's fields are.
                yours = asked_for = None
                if allow_control:
                    yours, asked_for = _defaults_of_the_form(
                        app_runtime, request, hosting is not None)
                # On a person's own machine what can be seen before a run is
                # judged too (a structure file not there); beyond loopback,
                # and hosted, this route reads no file, so it is not.
                judged_from = (app_runtime.exploration_root
                               if allow_control and hosting is None else None)
                built = config_yaml(request, full=bool(request.get("full")), defaults=yours,
                                    base=judged_from)
                if judged_from is not None and built.get("ok"):
                    # The file may be taken elsewhere; started here, Run
                    # would refuse its folder.
                    built["folder_refused"] = _asked_of_the_disk(
                        lambda: app_runtime.folder_refused(request))
                if judged_from is not None:
                    # Where the form's captions say the workspace's defaults
                    # and the run takes the results folder's.
                    from fastmdxplora.gui.schema_payload import defaults_there

                    built["defaults_there"] = None if asked_for is None else (
                        _asked_of_the_disk(lambda: defaults_there(
                            asked_for, app_runtime.exploration_root)))
                self._send_json(built)
                return
            if path == "/api/explore/stop":
                self._send_json(app_runtime.stop())
                return
            if path == "/api/fix":
                # Running a fix starts work on this machine, so it needs the
                # machine's trust, which it has only on loopback, like every
                # route not listed open. The page asks the person first.
                asked = payload if isinstance(payload, dict) else {}
                # The study walked before any record of it is read: a fix
                # read through a link out of it is not even looked at.
                refused = _fix_walked(app_runtime, asked)
                if refused is not None:
                    self._send_json(refused)
                    return
                if "windows" in asked:
                    # Windows the person named, at the values they named.
                    self._send_json(app_runtime.run_windows_again(
                        asked.get("windows"), force_constant=asked.get("force_constant"),
                        duration_ns=asked.get("duration_ns"),
                        dashboard_url=self.headers.get("Origin")))
                    return
                # What the page was given (`/api/fixes`, of the data shown)
                # against what `run_a_fix` reads (the study open).
                if not _the_fix_shown(app_runtime.data_root(), asked.get("index"),
                                      getattr(app_runtime, "active_root", None)):
                    # The page's fixes were read from the study's own records
                    # (`_fixes_held`); one read through a link is not run in
                    # its place.
                    self._send_json({"ok": False, "error": (
                        "That fix is not the one the page showed: the study's fixes "
                        "were read from its own records. Look at them again.")})
                    return
                self._send_json(app_runtime.run_a_fix(
                    asked.get("index"), dashboard_url=self.headers.get("Origin")))
                return
            if path == "/api/again":
                # A study's analysis or report run again in its folder
                # (`fastmdxplora.again`). It starts work on this machine, so
                # loopback only, like every route not listed open; the page
                # asks the person first. Refused, as the GET offers nothing,
                # where the study's Config or manifest is not its own.
                asked = payload if isinstance(payload, dict) else {}
                # Said with the command the run asked for would be.
                from fastmdxplora import again as _again

                try:
                    phases = list(_again.phases_named(asked.get("phases") or []))
                except Exception:  # noqa: BLE001 - refused below as it was
                    phases = []
                refused = _again_refused(
                    app_runtime.active_root, phases or "analysis",
                    asked.get("analyses") if isinstance(asked.get("analyses"), list) else None)
                if refused is not None:
                    self._send_json(refused)
                    return
                self._send_json(app_runtime.run_again(
                    asked.get("phases") or [], asked.get("analyses"),
                    dashboard_url=self.headers.get("Origin")))
                return
            if path == "/api/report/write":
                # The report phase alone on the study open, from its records.
                # It starts work on this machine, so it needs the machine's
                # trust, which it has only on loopback, like every route not
                # listed open. The page asks the person first. Refused as
                # `POST /api/again` is.
                refused = _again_refused(app_runtime.active_root, "report")
                if refused is not None:
                    self._send_json(refused)
                    return
                self._send_json(app_runtime.write_the_report_again(
                    dashboard_url=self.headers.get("Origin")))
                return
            if path == "/api/agent/conversation":
                from fastmdxplora.gui.agent_panel import page_study_refused, write_conversation

                asked = payload or {}
                # Named, the conversation is written where it lives, a chat
                # of no study (study null) included; else where the GUI is.
                if "seen" in asked:
                    # The page's save, merged into what is kept: its entries,
                    # the ones it has held (`merge_conversation`).
                    from fastmdxplora.gui.agent_panel import _HERE, merge_conversation

                    study = _HERE
                    if (asked.get("id") or asked.get("key")) and "study" in asked:
                        study = self._optional_path_for(asked.get("study"))
                        if study is False:
                            return
                    refused = page_study_refused(app_runtime, study, asked.get("page_study"))
                    if refused:
                        self._send_json(refused, status=409)
                        return
                    self._send_json(merge_conversation(
                        app_runtime, asked.get("entries"), asked.get("seen"),
                        asked.get("id") or None, study, key=asked.get("key"),
                        current=asked.get("current") is not False,
                        append=asked.get("append") is True,
                        dropped=asked.get("cut") if isinstance(asked.get("cut"), list) else None,
                        keep=asked.get("keep") if isinstance(asked.get("keep"), str) else None,
                        keep_current=asked.get("keep_current") is True))
                    return
                if asked.get("id") and "study" in asked:
                    study = self._optional_path_for(asked.get("study"))
                    if study is False:
                        return
                    refused = page_study_refused(app_runtime, study, asked.get("page_study"))
                    if refused:
                        self._send_json(refused, status=409)
                        return
                    self._send_json(write_conversation(
                        app_runtime, asked.get("entries"), asked.get("id"), study))
                    return
                from fastmdxplora.gui.agent_panel import _HERE

                refused = page_study_refused(app_runtime, _HERE,
                                             asked.get("page_study"))
                if refused:
                    self._send_json(refused, status=409)
                    return
                self._send_json(write_conversation(app_runtime, asked.get("entries")))
                return
            if path == "/api/agent/conversation/clear":
                from fastmdxplora.gui.agent_panel import clear_conversation

                self._send_json(clear_conversation(app_runtime))
                return
            if path == "/api/agent/conversation/new":
                from fastmdxplora.gui.agent_panel import new_conversation

                asked = payload or {}
                if "study" in asked:
                    study = self._optional_path_for(asked.get("study"))
                    if study is False:
                        return
                    self._send_json(new_conversation(app_runtime, study,
                                                     key=asked.get("key")))
                    return
                self._send_json(new_conversation(app_runtime, key=asked.get("key")))
                return
            if path == "/api/agent/conversation/rename":
                from fastmdxplora.gui.agent_panel import rename_conversation

                study = self._optional_path_for((payload or {}).get("study"))
                if study is False:
                    return
                self._send_json(rename_conversation(app_runtime, (payload or {}).get("id"),
                                                    study, (payload or {}).get("title")))
                return
            if path == "/api/agent/conversation/open":
                from fastmdxplora.gui.agent_panel import open_conversation

                study = self._optional_path_for((payload or {}).get("study"))
                if study is False:
                    return
                opened = open_conversation(app_runtime, (payload or {}).get("id"), study)
                if opened.get("ok") and opened.get("study"):
                    from fastmdxplora.gui.workspace import study_key

                    # The study the page then opens, by the key its address
                    # names it by: this one, not whichever is open by then.
                    opened["study_key"] = study_key(opened["study"])
                self._send_json(opened)
                return
            if path == "/api/agent/attachment":
                from fastmdxplora.gui.agent_panel import read_attachment

                named = self._path_for((payload or {}).get("path"))
                if named is None:
                    return
                self._send_json(read_attachment(named), verbatim=("text",))
                return
            if path == "/api/agent/conversation/attach":
                from fastmdxplora.gui.agent_panel import attach_conversation

                study = self._optional_path_for((payload or {}).get("study"))
                from_study = self._optional_path_for((payload or {}).get("from_study"))
                if study is False or from_study is False:
                    return
                self._send_json(attach_conversation(app_runtime, study,
                                                    (payload or {}).get("id"),
                                                    from_study))
                return
            if path == "/api/agent/conversation/delete":
                from fastmdxplora.gui.agent_panel import delete_conversation

                study = self._optional_path_for((payload or {}).get("study"))
                if study is False:
                    return
                self._send_json(delete_conversation(app_runtime,
                                                    (payload or {}).get("id"),
                                                    study, key=(payload or {}).get("key")))
                return
            if path == "/api/demo":
                # The demo study, copied into the workspace and opened
                # (fastmdxplora.demo); loopback only, as switching is.
                self._send_json(app_runtime.open_the_demo())
                return
            if path == "/api/open-shared":
                # A shared study, from its DOI, its Zenodo address or a zip
                # on this computer, checked and opened (fastmdxplora.sharing);
                # loopback only, as switching is.
                source = str((payload or {}).get("source") or "").strip()
                if not source:
                    self._send_json({"ok": False, "error": "Give a DOI, a Zenodo address "
                                     "or the path of a zip."}, status=400)
                    return
                self._send_json(app_runtime.open_shared_study(source))
                return
            if path == "/api/explore/switch":
                # A folder, or a study an address names by its key (a page
                # opened, or gone back to, on a study): the answer names
                # the study now open by its key, for the page's address.
                from fastmdxplora.gui.workspace import study_key, study_keyed

                folder = str((payload or {}).get("folder") or "").strip()
                keyed = str((payload or {}).get("study") or "").strip()
                # The folders opened in this session, by their keys, and the
                # one the GUI started on (a study or not yet): Back to any of
                # them finds it at once, wherever it is, with no search.
                opened_here = getattr(app_runtime, "studies_opened", None)
                if opened_here is None:
                    opened_here = {}
                    app_runtime.studies_opened = opened_here
                for one in (getattr(app_runtime, "workspace_root", None),
                            getattr(app_runtime, "active_root", None)):
                    if one is not None:
                        opened_here.setdefault(study_key(one), Path(one))
                if keyed and not folder:
                    found = opened_here.get(keyed) or study_keyed(keyed, [
                        getattr(app_runtime, "active_root", None),
                        getattr(app_runtime, "running_root", None),
                    ], [getattr(app_runtime, "exploration_root", None)])
                    if found is None:
                        self._send_json({"ok": False, "error": "The study this address names "
                                         "is not among the studies here."}, status=404)
                        return
                    folder = str(found)
                if not folder:
                    self._send_json({"ok": False, "error": "No folder given."},
                                    status=400)
                    return
                named = self._path_for(folder)
                if named is None:
                    return
                opened = getattr(app_runtime, "active_root", None)
                if keyed and opened is not None and Path(named) == opened:
                    # Already open: a page loaded again on its own address
                    # leaves the study, and what its run is doing, as it is.
                    self._send_json({"ok": True, "state": app_runtime.snapshot(),
                                     "study_key": study_key(opened)})
                    return
                answer = app_runtime.switch_to(named)
                opened = getattr(app_runtime, "active_root", None)
                if answer.get("ok") and opened is not None:
                    opened_here[study_key(opened)] = Path(opened)
                    answer = {**answer, "study_key": study_key(opened)}
                self._send_json(answer)
                return
            self.send_error(404, "Not found")

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _refused_as_from_elsewhere(self, *, api: bool, posting: bool = False) -> bool:
            """Refuse what a page on another site asked a browser to send.

            A browser sends a request to 127.0.0.1 for any page it has open,
            so on loopback "only this machine" meant "any website visited
            while the GUI runs": a form posted as text/plain switched the
            served folder, stored an AI model and key, or started a run, and a
            name that resolves to 127.0.0.1 (DNS rebinding) let a page read
            the answers too. On loopback the server answers only to a
            loopback name, and anywhere it refuses a POST whose Origin is
            not its own, and an API request a browser marks as cross-site.
            A script or `curl` sends no Origin and is answered as before.
            """
            host = self.headers.get("Host") or ""
            if hosting is not None and not hosting.answers_to(host):
                why = "This server does not answer to that name."
            elif hosting is None and allow_control and host and not _names_this_machine(host):
                why = "This server answers only to localhost."
            else:
                origin = self.headers.get("Origin")
                fetched_from = (self.headers.get("Sec-Fetch-Site") or "").lower()
                crossing = fetched_from in {"cross-site", "same-site"}
                if posting and origin is not None:
                    own = (hosting.own_origin(origin) if hosting is not None
                           else origin.lower() == f"http://{host.lower()}")
                    crossing = crossing or not own
                if not (crossing and (api or posting)):
                    return False
                why = "A request from another site is refused."
            if posting:
                self._drain_request_body()
            self._send_json({"ok": False, "error": why}, status=403)
            return True

        def _refused_as_not_through_the_proxy(self, *, posting: bool = False) -> bool:
            """Hosted, refuse whatever did not come through the proxy.

            The proxy signs the person in and adds the secret; a caller who
            reaches the port some other way has neither. Refused before the
            request is looked at, with nothing that says what is served.
            """
            if hosting is None or hosting.admits(self.headers.get(SECRET_HEADER)):
                return False
            if posting:
                self._drain_request_body()
            self.send_response(403)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True

        def _refused_without_the_key(self, *, posting: bool = False,
                                     ticketed: bool = False) -> bool:
            """Refuse a request that does not carry this launch's key.

            The key arrives once in the printed address (``/?key=...``),
            answered by a redirect to the same address without it that sets
            this launch's cookie; then in that cookie, or in the
            ``X-FastMDX-Key`` header. Checked before anything else is read,
            so another account on the machine learns nothing but the
            refusal. Hosted, the proxy's secret is the trust instead.
            """
            if hosting is not None:
                return False
            key = getattr(self.server, "launch_key", None)
            asked = key.key_asked(self.path) if key is not None else None
            given = asked is not None and key is not None and key.matches(asked)
            # An earlier launch's address, opened in a browser this launch has
            # let in: it is let in still, at the address without that key.
            known = asked is not None and key is not None and key.admits(self.headers)
            if not posting and key is not None and (given or known):
                # The path and query only: an absolute-form request line
                # names a host this answer must not send anyone to.
                asked_parts = urlparse(self.path)
                kept = without_the_key(asked_parts.path + (
                    "?" + asked_parts.query if asked_parts.query else ""))
                self.send_response(303)
                self.send_header("Location", kept)
                if given:
                    self.send_header("Set-Cookie", key.set_cookie())
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return True
            if asked is None and key is not None and key.admits(self.headers):
                return False
            if ticketed:
                # `_send_artifact` sends it an image of the study or nothing.
                self._by_ticket_alone = True
                return False
            if posting:
                self._drain_request_body()
            # Named without this machine's paths: whoever reads this page
            # may be the account it refuses.
            said = ["This FastMDXplora GUI answers only the address printed when it "
                    "started, which carries its key. Each start makes a new address: "
                    "one from an earlier start no longer works.",
                    "The address is also saved on the machine running the GUI, in "
                    "gui-keys/<machine>-<port>.url in your FastMDXplora settings folder "
                    "(~/.config/fastmdxplora if you have not moved it)."]
            for_programs = f"A program sends the key in the {KEY_HEADER} header."
            # JSON to a program only. The page's own requests are answered as
            # they were: many read any JSON as their route's answer, so an old
            # tab, after a relaunch, took the refusal for the defaults or the
            # list it had asked for. `REFUSED_HEADER` is there for them to read.
            from_a_browser = ("Sec-Fetch-Mode" in self.headers
                              or "Mozilla" in self.headers.get("User-Agent", ""))
            if urlparse(self.path).path.startswith("/api/") and not from_a_browser:
                kind = "application/json"
                body = json.dumps({"ok": False, "refused": "launch_key",
                                   "error": " ".join([*said, for_programs])}).encode("utf-8")
            else:
                if self.headers.get("Sec-Fetch-Dest") in ("iframe", "frame", "embed", "object"):
                    said.insert(0, "Shown inside another page, the GUI may not be sent "
                                   "the browser's cookie: open it in a tab of its own.")
                said.append("127.0.0.1 and localhost count as two addresses: use the one "
                            "printed.")
                kind = "text/html"
                body = ("<!doctype html><meta charset=\"utf-8\">"
                        "<meta name=\"viewport\" content=\"width=device-width\">"
                        "<title>FastMDXplora</title><h1>Open the address with the key</h1>"
                        + "".join(f"<p>{_escape(line)}</p>" for line in [*said, for_programs])
                        + "\n").encode("utf-8")
            self.send_response(403)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            # For a program, and a page of an earlier launch, which can say why.
            self.send_header(REFUSED_HEADER, "launch-key")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            return True

        def _inside_or_refuse(self, given: Any) -> Path | None:
            """Hosted, the path a request named, inside the workspace; or
            None, after refusing it."""
            assert hosting is not None
            inside = hosting.inside(given)
            if inside is None:
                self._send_json({"ok": False,
                                 "error": "That is outside your workspace."},
                                status=403)
            return inside

        def _path_for(self, given: Any) -> str | None:
            """A path a request named, as the route reads it: as given on a
            person's own machine; hosted, inside the workspace or refused."""
            if hosting is None:
                return str(given or "")
            inside = self._inside_or_refuse(given)
            return None if inside is None else str(inside)

        def _optional_path_for(self, given: Any) -> Any:
            """As `_path_for`, for a path that may be absent (None stays
            None). False means it was refused and answered."""
            if hosting is None or not given:
                return given
            named = self._path_for(given)
            return False if named is None else named

        # ---- Generic response helpers ----
        def _refuse_beyond_loopback(self) -> None:
            # The body is drained before the refusal, not after: an unread
            # body turns the close into an RST and the caller loses the 403
            # it explains itself with. See `_drain_request_body`.
            self._drain_request_body()
            self._send_json(
                {
                    "ok": False,
                    "error": (
                        "This is disabled when the dashboard is bound to a "
                        "non-loopback address."
                    ),
                },
                status=403,
            )

        def _drain_request_body(self) -> None:
            """Read and discard what the caller sent, before refusing it.

            A handler that answers without reading the request body leaves
            that body in the socket's receive buffer, and closing a socket
            with unread data sends RST rather than FIN. The peer then loses
            the response that was already on the wire.

            That is not a theoretical tidiness. These refusals answer 403
            with a sentence saying *why* the endpoint is closed, and a
            refusal nobody receives is indistinguishable from a broken
            server. On Windows the client raises `ConnectionAbortedError:
            [WinError 10053]` for a twenty-byte body and never sees the
            explanation; on Linux the same request is refused cleanly until
            the body outgrows the socket buffer, at which point it becomes
            `BrokenPipeError` there too. The Windows CI run found it first,
            intermittently, which is how a race presents.

            Bounded by the same limit the parser enforces. Past that the
            body is one this server would refuse to parse in any case, so
            reading it to be polite about the refusal would be reading an
            unbounded amount from a caller already being told no.

            Idempotent, and that is not a nicety. `rfile.read(n)` blocks
            until it has `n` bytes or the peer closes, so draining a body
            that was already read waits for bytes nobody is going to send --
            the whole server stops answering. The first version of this
            hung the dashboard tests that way, from the error path, where
            the body had usually been read before the error.
            """
            if getattr(self, "_body_was_read", False):
                return
            self._body_was_read = True
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                return
            remaining = min(max(length, 0), MOST_A_BODY_MAY_BE)
            while remaining > 0:
                try:
                    chunk = self.rfile.read(min(remaining, 65536))
                except OSError:
                    return
                if not chunk:
                    return
                remaining -= len(chunk)

        def _add_movie_frame(self, key: str) -> None:
            from fastmdxplora.movies import MOST_A_FRAME_MAY_BE, add_frame

            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                length = -1
            if not 0 < length <= MOST_A_FRAME_MAY_BE:
                # Not read: the answer is sent and the connection closed,
                # with whatever body there is left on it.
                self.close_connection = True
                self._body_was_read = True
                self._send_json({"ok": False, "reason": "A frame is a PNG of at most "
                                 f"{MOST_A_FRAME_MAY_BE // 1_000_000} MB."}, status=413
                                if length > MOST_A_FRAME_MAY_BE else 400)
                return
            self._body_was_read = True
            data = self.rfile.read(length)
            self._send_json(add_frame(key, data))

        def _read_json_body(self) -> dict[str, Any]:
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                length = 0
            if length <= 0:
                self._body_was_read = True
                return {}
            if length > MOST_A_BODY_MAY_BE:
                raise StudyError("Request body is too large",
                                 code="config.option.wrong_type")
            # Marked before the read, not after: a read that fails partway
            # has still taken bytes off the socket, and a drain that then
            # asked for the whole length again would block on bytes that
            # are gone.
            self._body_was_read = True
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise StudyError("JSON body must be an object", code="config.option.wrong_type")
            return data

        def _send_json(self, payload: dict[str, Any], *, status: int = 200,
                       verbatim: tuple[str, ...] = ()) -> None:
            if hosting is not None:
                # Every answer, so a route added later cannot show a path
                # on the server by forgetting to hide it. The fields named
                # in `verbatim` are a file's own contents, shown as on disk.
                kept = {key: payload[key] for key in verbatim if key in payload}
                payload = {**hosting.scrub(payload), **kept}
            body = json.dumps(payload, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _stream_changes(self) -> None:
            """`GET /api/stream`: one event each time the study the page
            shows changes (`fastmdxplora.gui.stream`)."""
            from fastmdxplora.gui.stream import changes, signature

            def look() -> tuple:
                state = app_runtime.snapshot()
                # With no study open the data root is the workspace, often
                # a home folder: nothing there for the page, and not a
                # place to walk twice a second.
                shown = app_runtime.data_root() if state.get("active_run") else None
                if shown is not None and not allow_control and not is_study(shown):
                    shown = None
                return signature(shown, state)

            def write(chunk: bytes) -> None:
                self.wfile.write(chunk)
                self.wfile.flush()

            # Looked at before the headers: the page's stream opens on them,
            # and a study switched after must then be a change.
            first = look()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            # A proxy that buffers would hold every event until the stream
            # ended, which is what the stream exists to avoid.
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            changes(write, look, closing=lambda: bool(getattr(self.server, "closing", False)),
                    first=first)
            self.close_connection = True

        def _stream_proposal(self, payload: dict[str, Any]) -> None:
            """`POST /api/agent/propose-stream`: the Agent's reply as it is
            written, one JSON event a line, ending with the answer
            `/api/agent/propose` gives. The page stopping the request is
            the reply stopping: the next write fails, and the AI model's
            request is closed with it."""
            from fastmdxplora.gui.agent_panel import propose_endpoint

            def emit(event: dict[str, Any]) -> None:
                self.wfile.write((json.dumps(event, default=str) + "\n").encode("utf-8"))
                self.wfile.flush()

            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.close_connection = True
            try:
                answer = propose_endpoint(
                    payload, app_runtime,
                    path_for=hosting.inside if hosting is not None else None, emit=emit,
                    memory_store=_memory_kept()["store"])
                emit({"type": "done", "answer": answer})
            except (BrokenPipeError, ConnectionResetError):
                logger.debug("the page stopped reading the Agent's reply")
            except Exception as exc:  # noqa: BLE001 - said in the stream, which has begun
                from fastmdxplora.refusals import refusal_of

                found = refusal_of(exc)
                try:
                    emit({"type": "done", "answer": {"ok": False, "error": found.message,
                                                     "code": found.code}})
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def _send_html(self, html_text: str) -> None:
            body = html_text.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_scene_member(self, root: Path, rest: str) -> None:
            from fastmdxplora.scenes import SCENES_DIR, read_scene

            name, _, member = unquote(rest).partition("/")
            archive = root / SCENES_DIR / f"{name}.mvsx"
            # Read from the study's own records only (`_confined`).
            data = _confined(root, lambda inside: read_scene(
                inside, name, "index.mvsj" if member == "view" else member or "index.mvsj"))
            data = data if isinstance(data, bytes) else None
            if data is None or (not allow_control
                                and not _served_beyond_loopback(root, archive)):
                self.send_error(404, "Scene not found")
                return
            if member == "view":
                from html import escape

                # The scene on a page of its own, as Mol* shows it.
                page = (Path(__file__).with_name("templates") / "scene.html").read_text(
                    encoding="utf-8")
                self._send_html(page
                                .replace("__SCENE_TITLE__", escape(name))
                                .replace("__SCENE_NAME__", escape(name, quote=True))
                                .replace("__SCENE_ARCHIVE__", escape(
                                    f"/artifacts/{SCENES_DIR}/{quote(name)}.mvsx?download=1",
                                    quote=True)))
                return
            content_type = ("application/json" if member.endswith((".mvsj", ".json"))
                            else "chemical/x-pdb" if member.endswith(".pdb")
                            else "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _files_links(self) -> Any:
            from fastmdxplora.gui.files_page import Links, reveal_word

            own = allow_control and hosting is None
            return Links(can={"zip": allow_control, "reveal": own, "sha": allow_control,
                              "clear": own, "deposit": allow_control},
                         reveal_word=reveal_word())

        def _send_files_page(self, root: Path, view: str) -> None:
            from fastmdxplora.gui.files_page import files_model, render

            links = self._files_links()
            records = self._where_each_is(root, _artifact_records(root))
            values = _determined_values(root, records)
            # The study's own records only (`_confined`): a record linked out
            # of it is not read, its tile says so, and the answer names it.
            model = _said_not_read(_confined(root, lambda inside: files_model(
                inside, records, values=values)))
            if "files" not in model:
                # The study's folder could not be opened to hold its reads.
                self._send_json({"ok": False, "reason": model.get("reason")})
                return
            payload = {"ok": True, "html": render(model, links, view=view), "view": view,
                       "can": links.can, "reveal_word": links.reveal_word,
                       "runs": model["runs"], "files": len(model["files"])}
            if model.get("not_read"):
                payload.update(not_read=model["not_read"], unavailable=model["unavailable"])
            body = json.dumps(payload).encode("utf-8")
            if hosting is not None:
                self._send_json(payload)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            if "gzip" in (self.headers.get("Accept-Encoding") or "") and len(body) > 16384:
                import gzip

                # 435 files are about 700 KB of rows, and 30 KB compressed:
                # the difference, on every change, over an SSH tunnel.
                body = gzip.compress(body, compresslevel=5, mtime=0)
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _a_file_of_the_study(self, root: Path, rel: str) -> Path | None:
            """A file of the study a request names by its path in it, or
            None with the refusal sent: never one outside it, a hidden one
            or the Agent's conversations. The path as the request gave it,
            decoded once."""
            try:
                target = (root / rel).resolve()
                inside = target.relative_to(root.resolve())
            except (OSError, ValueError):
                self._send_json({"ok": False, "error": "That file is outside this study."},
                                status=403)
                return None
            if not rel or not target.is_file() or _private(inside.parts):
                self._send_json({"ok": False, "error": "That is not a file of this study."},
                                status=404)
                return None
            return target

        def _send_zip(self, root: Path, paths: list[str], name: str) -> None:
            """Several of the study's files in one zip, written as it is sent:
            no copy of a trajectory is made on the disk or in memory."""
            from fastmdxplora.gui.files_page import zip_entries

            found = []
            # The paths as `parse_qs` decoded them, once: decoded again, a
            # file called `a%41.dat` was asked for as `aA.dat`. The
            # refusals name no path: one carrying a line break would have
            # been a header of the answer.
            for rel in dict.fromkeys(paths):
                try:
                    target = (root / rel).resolve()
                    inside = target.relative_to(root.resolve())
                except (OSError, ValueError):
                    self.send_error(403, "A file named is outside the study")
                    return
                if not target.is_file() or _private(inside.parts):
                    self.send_error(404, "A file named is not a file of this study")
                    return
                found.append((target, inside.as_posix()))
            if not found:
                self.send_error(404, "No file was named")
                return
            # Each file opened before the answer starts: one that cannot be
            # read is refused, not found out halfway through the zip.
            for target, _ in found:
                try:
                    with target.open("rb"):
                        pass
                except OSError:
                    self.send_error(404, "A file named cannot be read")
                    return
            safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)[:80] or "files"
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Disposition", attachment_named(f"{safe}.zip"))
            self.end_headers()
            # HTTP/1.0: the end of the zip is the end of the connection.
            self.close_connection = True
            try:
                zip_entries(self.wfile, found)
            except ConnectionError:
                raise
            except Exception:  # noqa: BLE001 - said to the browser as a failed download
                # A file gone or failing halfway. The headers are sent, so
                # no error can be: the connection is reset instead of
                # closed, which a browser reports as a failed download
                # rather than a finished one of a broken zip.
                logger.warning("a zip of %d files stopped partway", len(found), exc_info=True)
                import socket
                import struct

                try:
                    self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                                               struct.pack("ii", 1, 0))
                    # Closed here, both its files first, so the close is
                    # the socket's own and not the polite one after.
                    self.rfile.close()
                    self.wfile.close()
                    self.connection.close()
                except OSError:
                    pass

        def _where_each_is(self, root: Path,
                           records: list[dict[str, str]]) -> list[dict[str, str]]:
            """Each file's full path on this computer, which Copy path
            copies. It copied the path inside the study (`simulation/
            production.dcd`), of no use in a terminal or a script opened
            elsewhere. Only where the GUI is on the person's own computer:
            beyond loopback and hosted, a path on the server is not theirs
            to know, and the path inside the study is what is said."""
            if not allow_control or hosting is not None:
                return records
            for record in records:
                record["absolute_path"] = str(root / record["path"])
            return records

        def _send_artifact(
            self,
            root: Path,
            raw_rel: str,
            *,
            download: bool = False,
        ) -> None:
            """A study's file, sent from the disk in pieces.

            It was read whole into memory and sent with `no-store`: a 10 GB
            trajectory took 10 GB of the server's memory, a download cut
            short started again from nothing, and a figure seen twice was
            sent twice. Now it is sent a megabyte at a time, a range of it
            on request (`Range`, so a download resumes), and a copy the
            browser holds is checked rather than sent again (`ETag`)."""
            try:
                target = (root / unquote(raw_rel)).resolve()
                target.relative_to(root)
            except ValueError:
                self.send_error(403, "Artifact path is outside the output directory")
                return
            if self._ticket_stale and (
                    download or "html" not in (mimetypes.guess_type(target.name)[0] or "")):
                # A link of a page of the study open before: the file of the
                # same name in the one open now is not what it means.
                self.send_error(403, "This page is of a study no longer open here, or of an "
                                     "earlier launch. Open it again from the GUI")
                return
            if not target.is_file() or (
                    not allow_control and not _served_beyond_loopback(root, target)):
                self.send_error(404, "Artifact not found")
                return
            content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if self._by_ticket_alone and (
                    download or not content_type.startswith("image/")
                    or not _served_beyond_loopback(root, target)):
                self.send_error(403, "Only an image of the study is shown in its page")
                return
            key = getattr(self.server, "launch_key", None)
            if ("html" in content_type and not download and not self._ticket_held
                    and key is not None and hosting is None):
                asked = urlparse(self.path).query
                self.send_response(303)
                self.send_header("Location", f"/artifacts/~{key.images_ticket(root)}/{raw_rel}"
                                             + (f"?{asked}" if asked else ""))
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            try:
                handle = target.open("rb")
            except OSError:
                self.send_error(404, "Artifact not found")
                return
            with handle:
                info = os.fstat(handle.fileno())
                size = info.st_size
                tag = f'"{info.st_mtime_ns:x}-{size:x}"'
                modified = formatdate(info.st_mtime, usegmt=True)
                if _names_the_tag(self.headers.get("If-None-Match"), tag):
                    self.send_response(304)
                    self.send_header("ETag", tag)
                    self.send_header("Cache-Control", "private, no-cache")
                    self.end_headers()
                    return
                first, last, status = 0, size - 1, 200
                asked = self.headers.get("Range")
                kept = self.headers.get("If-Range")
                if asked and (kept is None or kept.strip() in (tag, modified)):
                    span = byte_range(asked, size)
                    if span is None:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    if span:
                        first, last = span
                        status = 206
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", "private, no-cache")
                self.send_header("ETag", tag)
                self.send_header("Last-Modified", modified)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("X-Content-Type-Options", "nosniff")
                if _can_run_script(content_type):
                    # A study's own page, or one somebody put in it, runs as a
                    # page from nowhere: its scripts work, and it can neither
                    # read this server's answers nor act as the GUI does.
                    self.send_header("Content-Security-Policy", ARTIFACT_SANDBOX)
                    # Its address holds the ticket for the study's images.
                    self.send_header("Referrer-Policy", "no-referrer")
                if download:
                    self.send_header("Content-Disposition", attachment_named(target.name))
                if status == 206:
                    self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                self.send_header("Content-Length", str(max(0, last - first + 1)))
                self.end_headers()
                if self.command == "HEAD":
                    return
                handle.seek(first)
                left = last - first + 1
                while left > 0:
                    piece = handle.read(min(SENT_AT_A_TIME, left))
                    if not piece:
                        # Shorter now than when it was looked at: what was
                        # promised cannot be sent, so the connection ends.
                        self.close_connection = True
                        break
                    self.wfile.write(piece)
                    left -= len(piece)

        def _send_svg_bundle(self, root: Path) -> None:
            """Download every generated SVG analysis/report figure as one ZIP."""
            def bundled(inside: Path) -> tuple[bytes | None, dict[str, Any]]:
                # Read from the study's own records only (`_bytes_confined`):
                # a figure, or a folder of them, linked out of it is not.
                svg_paths = [path for path in _svg_figure_paths(inside)
                             if allow_control or _served_beyond_loopback(inside, path)]
                buffer = io.BytesIO()
                written = 0
                with zipfile.ZipFile(buffer, mode="w",
                                     compression=zipfile.ZIP_DEFLATED) as archive:
                    for source in svg_paths:
                        figure = _held_bytes(source)
                        if figure is None:
                            continue
                        archive.writestr(source.relative_to(inside).as_posix(), figure)
                        written += 1
                return (buffer.getvalue() if written else None), {}

            data, _ = _bytes_confined(root, bundled)
            if data is None:
                self.send_error(404, "No SVG figures are available yet")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Disposition",
                'attachment; filename="fastmdxplora_svg_figures.zip"',
            )
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_structure(self, root: Path, *, with_solvent: bool = False) -> None:
            # Draw the system that was simulated, with bulk solvent stripped
            # -- the same filter the live frames already go through. Serving
            # the prepared solute kept the file small but omitted the ligand,
            # which is put back only when the system is built, so a ligand run
            # drew a bare protein and said nothing about the absence.
            # Water and ions on request only. The viewer's Water and Ions
            # toggles had nothing to act on, because the copy sent to the
            # browser has bulk solvent stripped -- and before that it was the
            # prepared solute, which has none either. So the controls have
            # never shown anything. Sending the whole box every time would
            # cost every reader the download for a view most of them never
            # open; sending it when asked costs only them.
            def held(inside: Path) -> tuple[bytes | None, dict[str, Any]]:
                # Read from the study's own records only (`_bytes_confined`).
                target = _structure_file(inside)
                if target is None:
                    return None, {}
                try:
                    return (_held_bytes(target) if with_solvent
                            else _display_structure_bytes(target)), {}
                except OSError:
                    return None, {}

            data, _ = _bytes_confined(root, held)
            if data is None:
                self.send_error(404, "Structure not found")
                return
            self.send_response(200)
            self.send_header("Content-Type", "chemical/x-pdb; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_live_frame(self, root: Path) -> None:
            from fastmdxplora.gui.live_frames import live_frame_text

            # Made whole, so a bound ligand is shown in its pocket rather
            # than in the copy of the box the snapshot wrapped it into. Read
            # from the study's own records only (`_confined`).
            text = _confined(root, lambda inside: live_frame_text(_live_dir(inside)))
            if not isinstance(text, str):
                self.send_error(404, "Live frame not available")
                return
            data = text.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "chemical/x-pdb; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_live_coordinates(self, root: Path) -> None:
            from fastmdxplora.gui.live_frames import live_frame_coordinates

            # Read from the study's own records only (`_confined`).
            said = _confined(root, lambda inside: live_frame_coordinates(_live_dir(inside)))
            if not isinstance(said, dict) or "data" not in said:
                self.send_error(404, "Live frame not available")
                return
            data = said["data"]
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-FastMDX-Atoms", str(said["atoms"]))
            # Percent-encoded: a header's leading spaces are not kept, and the
            # fingerprint is columns of a PDB line, spaces and all.
            self.send_header("X-FastMDX-Fingerprint", quote(said["fingerprint"]))
            self.end_headers()
            self.wfile.write(data)

        def _send_frames(self, root: Path, name: str,
                         query: dict[str, list[str]] | None = None) -> None:
            if "exact_frame" in (query or {}):
                from fastmdxplora.gui.trajectory_frames import exact_frames_dcd

                signature = ((query or {}).get("signature") or [""])[0]
                frame = _source_frame_number(query or {}, "exact_frame")
                if frame is None or not signature:
                    self.send_error(400, "A source frame and its trajectory signature are required")
                    return
                one = lambda key: ((query or {}).get(key) or [""])[0]  # noqa: E731
                # Read from the study's own records only (`_confined`).
                data, details = _bytes_confined(root, lambda inside: exact_frames_dcd(
                    inside, frame, most_frames=cfg.max_browser_frames,
                    source_signature=signature, on=one("on") or "none",
                    ligand=one("ligand") or None, cutoff_angstrom=one("cutoff") or 5.0,
                    to=one("to") or "first"))
                if data is None:
                    # A fixed reason: the details are said by /api/exact-frame,
                    # where a hosted page has them scrubbed of paths.
                    busy = details.get("code") == "environment.service.busy"
                    self.send_error(503 if busy else 404, "Exact frame unavailable")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            # Read from the study's own records only (`_bytes_confined`), as
            # an exact frame is: frames written from a trajectory or topology
            # linked out of the study, or named outside it, are not sent.
            data, said = _bytes_confined(root, lambda inside: self._frames_held(
                inside, name, query or {}))
            if data is None:
                self.send_error(404, said.get("reason") or "Frames not available")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream" if name.endswith(".dcd")
                             else "chemical/x-pdb; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _frames_played(self, inside: Path) -> bool:
            """Whether the frames written beside the study's trajectory may be
            sent (`frames_info`, in the held read the caller is in): not
            where it refused a record, so frames written before a record was
            linked out of the study are not; frames with no trajectory left
            to write them from are sent as they are."""
            from fastmdxplora import record_access
            from fastmdxplora.gui.trajectory_frames import frames_info

            with record_access.refusals_noted() as refused:
                said = frames_info(inside, most_frames=cfg.max_browser_frames)
            return bool(said.get("playback_available")) or not refused

        def _frames_refused(self, inside: Path, *records: str) -> dict[str, Any] | None:
            """Why what the study ``inside`` computes from the frames it plays
            is not given, in the held read the caller is in: the frames are
            not its own (`_frames_played`), or they or their topology, or one
            of the ``records`` (named in the study) it reads beside them, is
            linked out of it. Each such record is named, so the answer says it
            was not read; none is opened where it leads, or written over.
            The frames' index linked out is not read and not saved, and what
            was said of the frames when written is read in its place
            (`trajectory_frames._load_json`), so the frames are computed from
            all the same. None where every one is the study's own."""
            from fastmdxplora.gui.trajectory_frames import (FRAMES_FILE, FRAMES_TOPOLOGY,
                                                            _NOT_SENT, _linked_out)

            played = self._frames_played(inside)
            frames = [_linked_out(inside / "simulation" / name)
                      for name in (FRAMES_FILE, FRAMES_TOPOLOGY)]
            beside = [_linked_out(inside / name) for name in records]
            if not played or any(frames):
                return {"ok": False, "available": False, "reason": _NOT_SENT[0],
                        "code": _NOT_SENT[1]}
            if any(beside):
                return {"ok": False, "available": False,
                        "reason": "A record this is read from is not one of the study's own.",
                        "code": _NOT_SENT[1]}
            return None

        def _from_the_frames(self, root: Path, read: Callable[[Path], Any],
                             *records: str) -> Any:
            """``read(study)`` of what the study computes from the frames it
            plays, held to the study (`_confined`) and given only where they
            and the ``records`` beside them are its own (`_frames_refused`):
            MDTraj reads a DCD by its name, in C, where a link out is
            followed. A record refused is said not read (`_said_not_read`)."""
            return _said_not_read(_confined(root, lambda inside: (
                self._frames_refused(inside, *records) or read(inside))))

        def _frames_held(self, inside: Path, name: str, query: dict[str, list[str]]
                         ) -> tuple[bytes | None, dict[str, Any]]:
            """The frames written beside the study's trajectory for the
            browser (or their topology, or the frames superposed, in between
            or as XTC), read in `_bytes_confined`: none where the frames the
            study plays now are not its own (`frames_info`), and the reason
            a fixed one, never a path."""
            from fastmdxplora import record_access
            from fastmdxplora.gui.trajectory_frames import (FRAMES_FILE, FRAMES_TOPOLOGY,
                                                            superposed_frames, superposed_name)

            simulation = inside / "simulation"
            if not self._frames_played(inside):
                return None, {"reason": "Frames not available"}
            target = simulation / (FRAMES_FILE if name.endswith(".dcd") else FRAMES_TOPOLOGY)
            one = lambda key: (query.get(key) or [""])[0]  # noqa: E731
            on = one("superposed")
            if on and name.endswith(".dcd"):
                # The frames superposed, by a name made from the request's
                # words, written if they are not yet.
                to, smooth = one("to") or "first", one("smooth") or "1"
                file, _, reason = superposed_name(on, one("ligand"), one("cutoff") or 5.0, to,
                                                  smooth)
                if file is None:
                    return None, {"reason": reason}
                if not record_access.is_file(simulation / file):
                    # Written now; one linked out of the study is refused
                    # there before it is opened.
                    said = superposed_frames(inside, on, ligand=one("ligand"),
                                             cutoff_angstrom=one("cutoff") or 5.0, to=to,
                                             smooth=smooth)
                    if not said.get("ok"):
                        return None, {"reason": said.get("reason")}
                target = simulation / file
            between = one("between")
            if between and name.endswith(".dcd"):
                # A movie's frames with frames in between them.
                from fastmdxplora.gui.trajectory_frames import frames_between

                tweened, reason = frames_between(target, one("span"), between)
                if tweened is None:
                    return None, {"reason": reason}
                target = tweened
            if one("as") == "xtc" and name.endswith(".dcd"):
                # As the frames were loaded in pieces: XTC, read in place of
                # them without loading them again.
                from fastmdxplora.gui.trajectory_frames import as_xtc

                target = as_xtc(target)
                if target is None:
                    return None, {"reason": "Frames not available"}
            data = _held_bytes(target)
            return (data, {}) if data is not None else (None, {"reason": "Frames not available"})

        def _send_occupancy(self, root: Path, query: dict[str, list[str]]) -> None:
            """A map written beside the frames, named by the request's words."""
            from fastmdxplora.gui.occupancy import occupancy_file

            one = lambda key: (query.get(key) or [""])[0]  # noqa: E731
            name, reason = occupancy_file(one("of"), one("ligand"), one("cutoff") or 5.0)
            # Read from the study's own records only, and only of the frames
            # it plays (`_frames_refused`).
            data, _ = _bytes_confined(root, lambda inside: (None if name is None or (
                self._frames_refused(inside, *_occupancy_records(query)))
                else _held_bytes(inside / "simulation" / name), {}))
            if data is None:
                self.send_error(404, reason or "No such map yet")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_run_frames(self, root: Path, run: str, topology: bool = False) -> None:
            """Another run's frames, fitted to the run shown's first frame,
            or the atoms of a run still running: named by its place in the
            study, never a path."""
            from fastmdxplora.gui.runs_together import TOGETHER

            if not (run.isascii() and run.isdigit()):
                self.send_error(404, "No such run's frames")
                return
            # Read from the study's own records only (`_bytes_confined`).
            data, _ = _bytes_confined(root, lambda inside: (_held_bytes(
                inside / TOGETHER / f"run_{run}.{'pdb' if topology else 'dcd'}"), {}))
            if data is None:
                self.send_error(404, "No such run's frames")
                return
            self.send_response(200)
            self.send_header("Content-Type", "chemical/x-pdb; charset=utf-8" if topology
                             else "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_static_asset(self, raw_name: str) -> None:
            static_root = Path(__file__).with_name("static")
            target = (static_root / unquote(raw_name)).resolve()
            try:
                target.relative_to(static_root.resolve())
            except ValueError:
                self.send_error(404, "Static asset not found")
                return
            if not target.is_file():
                self.send_error(404, "Static asset not found")
                return
            # Python 3.10's table has no woff2.
            content_type = ("font/woff2" if target.suffix == ".woff2"
                            else mimetypes.guess_type(target.name)[0] or "application/octet-stream")
            data = target.read_bytes()
            vendored = target.relative_to(static_root.resolve()).parts[0] in ("molstar", "fonts")
            compressed = None
            if "gzip" in (self.headers.get("Accept-Encoding") or "") and len(data) > 65536 \
                    and content_type.startswith(("text/", "application/javascript")):
                compressed = _gzipped(target, data)
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            # The vendored Mol*, 5 MB, is named by its version in the page
            # (`molstar.js?v=5.12.0`), as the fonts are in theme.css, so a
            # browser keeps them until the version changes; FastMDXplora's
            # own scripts are asked for afresh each time.
            self.send_header("Cache-Control", "public, max-age=31536000, immutable"
                             if vendored else "no-store")
            if compressed is not None:
                data = compressed
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return LiveDashboardHandler


_GZIPPED: dict[tuple[str, int, int], bytes] = {}
_GZIPPED_LOCK = threading.Lock()


def _gzipped(path: Path, data: bytes) -> bytes:
    """A static file compressed once for each version of it: the vendored
    Mol* is 5.2 MB as sent and 1.5 MB compressed."""
    import gzip

    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    with _GZIPPED_LOCK:
        kept = _GZIPPED.get(key)
        if kept is None:
            kept = gzip.compress(data, compresslevel=6, mtime=0)
            for old in [k for k in _GZIPPED if k[0] == key[0]]:
                del _GZIPPED[old]
            _GZIPPED[key] = kept
        return kept


def _load_template() -> str:
    try:
        return DASHBOARD_TEMPLATE_PATH.read_text(encoding="utf-8")
    except OSError:
        return (
            "<!doctype html><html><head><meta charset=\"utf-8\"><title>"
            "FastMDXplora Live Dashboard</title></head><body>"
            "<h1>Dashboard template unavailable</h1>"
            "<p>The dashboard HTML template could not be loaded. "
            "Reinstall the fastmdxplora package or run from the editable checkout.</p>"
            "</body></html>"
        )


def _where_new_studies_go(root: Path, home_mode: bool,
                          exploration_root: str | Path | None) -> Path:
    """The folder new studies are put in, relative paths read from and
    your defaults found from: the one named; else, with no study open, the
    folder the GUI was started in; else, beside the study it watches.

    In home mode it was the parent of the folder the GUI was started in, so
    a study designed there went one folder up, a structure beside the
    person was previewed but not found by Run, and the folder's own
    fastmdx-defaults.yml was not used."""
    if exploration_root is not None:
        return Path(exploration_root).resolve()
    return root if home_mode else root.parent


def _stopping_on_hangup_and_terminate() -> Callable[[], None]:
    """SIGTERM and SIGHUP raise `SystemExit` in the main thread while the
    GUI is served, so its session stops and its key file is removed; the
    handlers they had are given back by the function returned."""
    import signal

    if threading.current_thread() is not threading.main_thread():
        return lambda: None
    earlier = {}

    def stop(signum: int, _frame: Any) -> None:
        raise SystemExit(128 + signum)

    for name in ("SIGTERM", "SIGHUP"):
        number = getattr(signal, name, None)
        # One ignored (`nohup`) stays ignored.
        if number is None or signal.getsignal(number) is signal.SIG_IGN:
            continue
        try:
            earlier[number] = signal.signal(number, stop)
        except (OSError, ValueError):
            pass

    def restore() -> None:
        for number, handler in earlier.items():
            # None: a handler set outside Python, which cannot be given back.
            if handler is None:
                continue
            try:
                signal.signal(number, handler)
            except (OSError, ValueError, TypeError):
                pass
    return restore


def _said(text: str) -> None:
    """``text`` printed by the GUI's command and written out at once, unless
    its terminal or the reader of its output is gone. Written out: to a
    file (a job's output) the address and "GUI stopped." were held in
    Python's buffer until the GUI ended. Let go when no one reads: a failed
    write would replace the stop with a traceback and exit 1."""
    try:
        print(text, flush=True)
    except UnicodeError:
        # A word its encoding cannot say: the output itself still works.
        pass
    except (OSError, ValueError):
        # What the write left in the buffer would be written again as
        # Python exits, and fail there ("Exception ignored", exit 120):
        # the output goes nowhere from now on, as Python's own advice for
        # a broken pipe says. Met as the GUI starts, the GUI (or the study
        # behind `--dashboard`) goes on without its words, its results
        # still written to its folder.
        try:
            nowhere = os.open(os.devnull, os.O_WRONLY)
            try:
                os.dup2(nowhere, sys.stdout.fileno())
            finally:
                os.close(nowhere)
        except (OSError, ValueError, AttributeError):
            pass


def _said_stopped_by_a_signal(stop: SystemExit) -> None:
    """"GUI stopped." for a SIGTERM or SIGHUP as for a Ctrl-C, with the
    signal named; a terminal already closed is not written to."""
    import signal

    named = {128 + int(getattr(signal, name)): name
             for name in ("SIGTERM", "SIGHUP") if hasattr(signal, name)}
    name = named.get(stop.code) if isinstance(stop.code, int) else None
    if name is not None:
        _said(f"\nGUI stopped ({name}).")


def serve_dashboard(
    *,
    output: str | Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    config: DashboardConfig | None = None,
    home_mode: bool = False,
    exploration_root: str | Path | None = None,
    on_ready: Callable[[str], None] | None = None,
    hosting: Hosting | None = None,
) -> None:
    # Stopped by a signal other than Ctrl-C, as a job's end or a closed
    # terminal sends, the session still stops and its key file goes: taken
    # before the session starts, so no moment of it is left to the default.
    restore = _stopping_on_hangup_and_terminate()
    try:
        _serve_until_stopped(output=output, host=host, port=port, config=config,
                             home_mode=home_mode, exploration_root=exploration_root,
                             on_ready=on_ready, hosting=hosting)
    finally:
        restore()


def _serve_until_stopped(
    *,
    output: str | Path,
    host: str,
    port: int,
    config: DashboardConfig | None,
    home_mode: bool,
    exploration_root: str | Path | None,
    on_ready: Callable[[str], None] | None,
    hosting: Hosting | None,
) -> None:
    session = start_dashboard_session(
        output=output,
        host=host,
        port=port,
        config=config,
        home_mode=home_mode,
        exploration_root=exploration_root,
        hosting=hosting,
    )
    try:
        # Inside from the first line said, so a stop at any moment of it
        # stops the session and is said.
        #
        # The one place the key is said: the address to open, printed once (to
        # a terminal; a job's output file names where it is saved instead).
        _said("FastMDXplora GUI running at "
              f"{_launch_key.address_said(session.url, session.keyed_url, session.key, sys.stdout)}")
        if on_ready is not None:
            # After the socket answers, not before. One request that returns
            # confirms the handler is serving, and only then is the browser
            # pointed at it, so the first page it asks for is one the server
            # can give -- a completed-run folder has more to read before the
            # first response, which is where the race showed.
            import threading
            import time
            import urllib.request

            def _open_when_ready(url: str) -> None:
                # With the key in its header: without it every try is refused,
                # and the browser opened only after the hundredth.
                probe = urllib.request.Request(
                    session.url + "/api/app-state",
                    headers={KEY_HEADER: session.key.key} if session.key is not None else {})
                # Straight to the GUI: a proxy set in the environment would be
                # sent the key.
                direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                for _ in range(100):
                    try:
                        with direct.open(probe, timeout=0.5) as response:
                            response.read(1)
                        break
                    except Exception:  # noqa: BLE001 - keep polling
                        time.sleep(0.1)
                on_ready(url)

            threading.Thread(target=_open_when_ready, args=(session.keyed_url,),
                             daemon=True).start()
        if session.port_was_changed:
            _said(
                f"Requested port {session.requested_port} was busy, "
                f"so FastMDXplora used {session.port}."
            )
        _said(f"Watching: {session.root}")
        _said("Press Ctrl+C to stop.")
        session.wait_forever()
    except KeyboardInterrupt:
        # On its own line: the terminal has just echoed ^C, and without a
        # newline the shell's next prompt starts where it left off.
        _said("\nGUI stopped.")
    except SystemExit as stop:
        _said_stopped_by_a_signal(stop)
        raise
    finally:
        session.stop()
        # The run is its own session and is not stopped by stopping the
        # server. Say so, and say where, so nobody assumes it died with
        # the terminal or wonders where it went.
        runtime = getattr(session, "runtime", None)
        proc = getattr(runtime, "process", None)
        if proc is not None and proc.poll() is None:
            where = getattr(runtime, "running_root", None) or getattr(runtime, "active_root", None)
            _said(
                f"\nThe study in {where} is still running (pid {proc.pid}).\n"
                f"Reopen the GUI on it to watch, or stop it with:  kill {proc.pid}")


def start_dashboard_session(
    *,
    output: str | Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    max_port_tries: int = 50,
    config: DashboardConfig | None = None,
    home_mode: bool = False,
    exploration_root: str | Path | None = None,
    hosting: Hosting | None = None,
) -> DashboardSession:
    """Start the dashboard server in a background thread.

    With `hosting`, it is served to someone else through a proxy, and the
    workspace is the one folder it reads and writes: new studies go there,
    and nothing outside it is opened.
    """
    root = Path(output).resolve()
    root.mkdir(parents=True, exist_ok=True)
    # Before the server's threads: MDTraj's notes on reading a structure,
    # its frames' included, kept out of the terminal for every one of them.
    from fastmdxplora.utils.native_output import keep_notes_on_reading_quiet

    keep_notes_on_reading_quiet()
    if hosting is not None:
        exploration_root = hosting.workspace
    runtime = DashboardRuntime(
        workspace_root=root,
        exploration_root=_where_new_studies_go(root, home_mode, exploration_root),
        active_root=None if home_mode else root,
    )
    runtime.hosting = hosting
    requested_port = int(port)
    # A key for this launch, on every bind; none hosted (the proxy's secret).
    key = None if hosting is not None else LaunchKey()
    candidates = [0] if requested_port == 0 else range(requested_port, requested_port + max_port_tries)
    last_error: OSError | None = None
    for candidate in candidates:
        try:
            handler = make_handler(
                root,
                config=config,
                runtime=runtime,
                allow_control=_is_loopback_host(host),
                hosting=hosting,
            )
            server = _DashboardServer((host, int(candidate)), handler)
        except OSError as exc:
            last_error = exc
            continue
        server.launch_key = key
        if hosting is not None:
            logger.info(
                "Hosted: answering only requests that carry the proxy's secret, "
                "under %s, inside %s.",
                ", ".join(sorted(hosting.allowed_hosts)), hosting.workspace)
        elif not _is_loopback_host(host):
            # Said out loud, because the alternative is that somebody
            # discovers it afterwards. `allow_control` leaves only the routes
            # listed as open, and those answer anyone given the printed
            # address, which carries the key, over a network that may not be
            # private.
            logger.warning(
                "Serving on %s, which is not loopback. Only the address printed "
                "as the GUI starts is answered. Browsing, config reading and run "
                "control are disabled, and the key travels unencrypted over "
                "this network. Prefer an SSH tunnel: ssh -L %s:localhost:%s <this host>",
                host, int(candidate) or "PORT", int(candidate) or "PORT")
        actual_port = int(server.server_address[1])
        session = DashboardSession(
            server=server,
            thread=threading.Thread(
                target=server.serve_forever,
                name=f"FastMDXLiveDashboard:{actual_port}",
                daemon=True,
            ),
            root=root,
            host=host,
            port=actual_port,
            requested_port=requested_port,
            config=config,
            runtime=runtime,
            key=key,
        )
        if key is not None:
            # Saved before the first request can be answered, for the
            # person to open again; removed when the session stops. A key
            # folder not this account's alone is left alone: the printed
            # address still opens the GUI.
            try:
                saved = key.save(actual_port, session.keyed_url)
            except OSError as exc:
                logger.warning("The GUI's address was not saved in %s: %s",
                               _launch_key.key_folder(), exc)
            else:
                if saved is None:
                    logger.warning("The GUI's address was not saved: %s is not a "
                                   "folder of this account's alone.", _launch_key.key_folder())
            _launch_key.started(actual_port, key)
        session.thread.start()
        return session
    if last_error is not None:
        raise last_error
    raise BackendUnavailable("No dashboard ports were available", code="environment.platform.unavailable")


def start_test_server(
    project_root: str | Path,
    *,
    config: DashboardConfig | None = None,
    home_mode: bool = False,
) -> tuple[ThreadingHTTPServer, str]:
    root = Path(project_root).resolve()
    runtime = DashboardRuntime(
        workspace_root=root,
        exploration_root=_where_new_studies_go(root, home_mode, None),
        active_root=None if home_mode else root,
    )
    handler = make_handler(root, config=config, runtime=runtime)
    server = _DashboardServer(("127.0.0.1", 0), handler)
    # Keyed as every launch is; the key file is left out (no person opens a
    # test's server), the key known by port in this process.
    server.launch_key = LaunchKey()
    _launch_key.started(int(server.server_address[1]), server.launch_key)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def _determined_values(root: Path, records: list[dict[str, str]]) -> dict[str, Any]:
    """Each analysis's recorded mean, where its error was determined, as the
    Analysis page's table says it: beside the analysis on the Files page.
    None for a study with no analysis, and none where it cannot be read.
    A mean whose record a confined read refused is ``{"said": "Not read",
    "why": ...}``: said not read, as the Overview says it, not left out."""
    if not any(record["path"].startswith("analysis/") for record in records):
        return {}
    try:
        from fastmdxplora.gui.analysis_overview import overview_of

        # From the study's own records only, as the Analysis page reads them.
        rows = _confined(root, overview_of).get("rows") or []
    except Exception:  # noqa: BLE001 - a value beside a file is not load-bearing
        logger.debug("the analyses' values could not be read for the Files page", exc_info=True)
        return {}
    said = {}
    for row in rows:
        mean = row.get("mean") if isinstance(row, dict) else None
        quantities = (row.get("quantities") if isinstance(row, dict) else None) or []
        if isinstance(mean, dict) and mean.get("determined") and mean.get("said"):
            said[str(row.get("analysis"))] = str(mean["said"])
        elif (quantities and isinstance(quantities[0], dict)
              and quantities[0].get("key") == "mean" and quantities[0].get("unavailable")):
            said[str(row.get("analysis"))] = {"said": "Not read",
                                              "why": str(quantities[0].get("why") or "")}
    return said


def _artifact_records(root: Path) -> list[dict[str, str]]:
    """Every file a run has written, for the Files page.

    Read while the run is still writing. The live-frame history keeps the
    last two hundred frames, so each new frame deletes the oldest, and every
    atomic write passes through a `.tmp` file renamed into place. A file
    that vanished between the walk and its `stat` raised out of here and
    failed the whole listing -- "dashboard route failed: No such file"
    scattered through a production run, each one a refresh that landed in
    the gap. Now each file
    is read once, a file gone since the walk is left out, and a `.tmp` is
    never listed: a half-written file is nothing to show or download. One
    reading also keeps `href`, `mtime` and `size` from disagreeing.
    """
    import stat as _stat

    records: list[dict[str, str]] = []
    if not root.exists():
        return records
    from fastmdxplora.gui.report_dashboard import files_under

    found: list[Path] = []
    try:
        # In a read held to the study, each folder is listed through
        # `record_access`, opened from the study.
        for path in files_under(root):
            found.append(path)
    except OSError:
        # A folder removed while it was walked: list what was reached.
        pass
    real_root = Path(os.path.realpath(root))
    for path in sorted(found):
        if path.suffix == ".tmp" or "__pycache__" in path.parts:
            continue
        try:
            relative = path.relative_to(root)
            # Where it leads before anything of it is asked: a link out of
            # the run is not looked at.
            inside = Path(os.path.realpath(path)).relative_to(real_root)
            info = path.stat()
        except (OSError, ValueError):
            continue
        # Nothing offered that `/artifacts/` would refuse: a link that
        # leads out of the run, or a file that is not one of its results.
        if _private(relative.parts) or _private(inside.parts):
            continue
        rel = relative.as_posix()
        if not _stat.S_ISREG(info.st_mode):
            continue
        label, group = _artifact_label(rel)
        version = int(info.st_mtime)
        records.append(
            {
                "path": rel,
                "name": path.name,
                "href": f"{artifact_address(rel)}?v={version}",
                "download_href": f"{artifact_address(rel)}?download=1&v={version}",
                "size": str(info.st_size),
                "mtime": str(info.st_mtime),
                "display_path": _compact_path(rel),
                "label": label,
                "group": group,
            }
        )
    _pair_the_trajectories(records)
    return records


def trajectory_topology(simulation: str, have: set[str]) -> str | None:
    """The topology a trajectory in ``simulation`` (a study's folder, as
    the listing says it) is read with: the atoms it saved where it saved
    some (`trajectory_topology.pdb`), else the whole system's."""
    for name in ("trajectory_topology.pdb", "topology.pdb"):
        if f"{simulation}/{name}" in have:
            return f"{simulation}/{name}"
    return None


def _pair_the_trajectories(records: list[dict[str, str]]) -> None:
    """Each trajectory names the topology it is read with.

    A run saves the trajectory without its water by default, so
    `production.dcd` holds the protein, its ligand and ions, and only
    `trajectory_topology.pdb` describes it. The list offered
    `topology.pdb` beside it, the solvated system of 18,320 atoms against
    the trajectory's 3,257, and put the one that loads it unlabelled in the
    folded record."""
    have = {record["path"] for record in records}
    by_path = {record["path"]: record for record in records}
    for record in records:
        path = PurePosixPath(record["path"])
        if path.name != "production.dcd" or path.parent.name not in ("simulation", "joined"):
            continue
        simulation = (path.parent.parent / "simulation").as_posix() \
            if path.parent.name == "joined" else path.parent.as_posix()
        if simulation.startswith("./"):
            simulation = simulation[2:]
        topology = trajectory_topology(simulation, have)
        if topology is None:
            continue
        record["opens_with"] = topology
        record["label"] = f"{record['label']}, read with {PurePosixPath(topology).name}"
        whole = by_path.get(f"{simulation}/topology.pdb")
        if topology.endswith("/trajectory_topology.pdb") and whole is not None \
                and "not the trajectory's" not in whole["label"]:
            whole["label"] = f"{whole['label']}: not the trajectory's topology"


def _compact_path(path: str, *, keep: int = 2) -> str:
    parts = Path(path).parts
    if len(parts) <= keep:
        return path
    return ".../" + "/".join(parts[-keep:])



def _report_panels(root: Path) -> dict[str, Any]:
    """Summary cards and metric statistics, shared with the static report.

    These are computed by :mod:`fastmdxplora.gui.report_dashboard`, which the
    report phase already uses, so the browser and the generated report show
    the same numbers rather than two independent calculations.
    """
    from dataclasses import asdict

    from fastmdxplora.gui.report_dashboard import (
        _metric_rows,
        _phase_rows,
        _summary_cards,
    )

    manifest = _load_json(root / "manifest.json")
    analysis_manifest = _load_json(root / "analysis" / "analysis_manifest.json")
    sim_manifest = _load_json(root / "simulation" / "simulation_parameters.json")
    try:
        cards = _summary_cards(
            project_root=root,
            manifest=manifest,
            analysis_manifest=analysis_manifest,
            sim_manifest=sim_manifest,
        )
        metrics = _metric_rows(root, analysis_manifest)
        # The live status too: during a run the manifest holds nothing, and
        # a phase with no record is not one that did not happen.
        from fastmdxplora.gui.telemetry import read_study_status

        phases = _phase_rows(manifest, read_study_status(root))
    except Exception:  # noqa: BLE001 - a panel must never break the dashboard
        logger.debug("report panels unavailable", exc_info=True)
        return {"summary_cards": [], "metric_rows": [], "phase_rows": []}
    sections: list[dict[str, Any]] = []
    try:
        from fastmdxplora.gui.report_dashboard import analysis_sections_for

        built = analysis_sections_for(root)
        sections = [
            {
                "title": section.title,
                "anchor": section.anchor,
                "theme": section.theme,
                "panels": [
                    {
                        "title": panel.title,
                        "category": panel.category,
                        "summary": panel.summary,
                        "mode": panel.mode,
                        "source": panel.source,
                        "href": artifact_address(panel.source),
                        "original_source": panel.original_source,
                        "original_href": artifact_address(panel.original_source),
                    }
                    for panel in section.panels
                ],
            }
            for section in built
            if section.panels
        ]
    except Exception:  # noqa: BLE001 - a panel must never break the dashboard
        logger.debug("analysis sections unavailable", exc_info=True)

    try:
        from fastmdxplora.gui.figure_provenance import figure_provenance

        provenance = figure_provenance(root)
    except Exception:  # noqa: BLE001 - a chip must never break the dashboard
        logger.debug("figure provenance unavailable", exc_info=True)
        provenance = {}
    return {
        "summary_cards": [asdict(card) for card in cards],
        "metric_rows": [asdict(row) for row in metrics],
        "phase_rows": [asdict(row) for row in phases],
        "analysis_sections": sections,
        # What made each analysis's figures, and the command that makes
        # them again, for the chip on each figure.
        "figure_provenance": provenance,
    }


def _results_payload(root: Path) -> dict[str, Any]:
    artifacts = _artifact_records(root)
    by_path = {record["path"]: record for record in artifacts}
    manifest = _load_json(root / "manifest.json")
    analysis_manifest = _load_json(root / "analysis" / "analysis_manifest.json")
    sim_manifest = _load_json(root / "simulation" / "simulation_parameters.json")
    plots = _plot_records(artifacts)
    report_suffixes = {".md", ".html", ".htm", ".pdf", ".pptx", ".zip"}
    reports = [
        record
        for record in artifacts
        if record["path"].startswith("report/")
        and len(Path(record["path"]).parts) == 2
        and Path(record["path"]).suffix.lower() in report_suffixes
    ]
    reports.sort(key=lambda record: _report_order(record["path"]))
    dashboard = by_path.get("report/dashboard.html")
    from fastmdxplora.simulation.resume import extended_production

    from fastmdxplora.refusals import OutsideWorkspace

    # An extended study's length is its pieces', not its first piece's.
    production_not_read = None
    try:
        extended = extended_production(root)
    except OutsideWorkspace as refusal:
        # A record of its pieces a held read refused: its production was not
        # read, which is neither the first piece's nor a part of it.
        from fastmdxplora.gui.series import refused_said

        extended = None
        production_not_read = refused_said(root, Path(refusal.filename or root))
    summary = _summary_records(root, manifest, analysis_manifest, sim_manifest,
                               extended=extended, production_not_read=production_not_read)
    setup_manifest = _load_json(_setup_of(root) / "setup_parameters.json")
    system = _system_info(root, manifest, analysis_manifest, sim_manifest)
    return {
        "refreshed_at": _iso_now(),
        "has_analysis": any(record["path"].startswith("analysis/") for record in artifacts),
        "has_report": any(record["path"].startswith("report/") for record in artifacts),
        # No folder and no title where no study is open: the root is then a
        # name that is never created, and it was shown as the study's.
        "output_dir": "" if _no_study(root) else str(root),
        "run_title": "" if _no_study(root) else _run_title(root, manifest),
        "summary": summary,
        "system": system,
        "setup": _setup_details(setup_manifest),
        "simulation": _simulation_details(sim_manifest, read_study_status(root),
                                          extended=extended,
                                          production_not_read=production_not_read),
        "phases": _phase_records(manifest),
        "analyses": _analysis_records(analysis_manifest, artifacts, plots, root),
        "dashboard": dashboard,
        "plots": plots,
        "key_plots": [plot for plot in plots if plot["title"] in KEY_PLOT_TITLES][:6],
        "svg_figure_count": len(_svg_figure_paths(root)),
        # The zip holds the report's figures too: said, so its count is not
        # read against the page's count of the analyses' figures.
        "svg_report_count": sum(1 for path in _svg_figure_paths(root)
                                if (root / "report") in path.parents),
        "svg_bundle_href": "/analysis-figures-svg.zip",
        "reports": reports,
        "artifacts": artifacts,
        **_report_panels(root),
    }


def _settings_for_advice(config: DashboardConfig) -> dict[str, Any]:
    """The settings an advisory reads, flattened out of the config.

    Only what is set: an advisory about a value nobody has chosen would fire
    on an empty form, which is where people are least able to act on it.
    """
    resolved = getattr(config, "resolved", None) or {}
    flat: dict[str, Any] = {}
    for phase in ("setup", "simulation"):
        block = resolved.get(phase)
        if isinstance(block, dict):
            flat.update(block)
    return flat


def _structure_info_payload(
    root: Path, config: DashboardConfig
) -> dict[str, Any]:
    # What the system contains, not what is drawn.
    structure_path = find_system(root)
    if structure_path is None:
        return {
            "valid": False,
            "reason": "missing",
            "ligand_resnames": [],
            "ligand_instances": [],
        }
    info = count_structure(structure_path, max_bytes=_MAX_PDB_BYTES_FOR_SYSTEM_SCAN)
    info = dict(info)
    # A system setup wrote: any ligand in it had its chemistry found or given.
    from fastmdxplora.gui.protein_preview import SYSTEM_CANDIDATES

    info["prepared"] = any(structure_path == root / rel for rel in SYSTEM_CANDIDATES)
    info["interactions"] = _ligand_interactions(root)
    info["crystal_positions"] = _crystal_positions(root)
    if not info.get("valid"):
        return dict(
            info,
            structure_available=True,
            structure_url="/structure/topology.pdb",
            ligand_resnames=[],
            ligand_instances=[],
        )
    info["atoms_by_resname"] = ligand_atom_counts(structure_path)
    info["explicit_ligand"] = config.ligand_resname

    # What is worth knowing before the run, beside the settings rather than
    # in the log afterwards. A metal that this force field will not hold in
    # its site is a thing to say while somebody is still choosing, not once
    # they have stopped watching.
    from fastmdxplora.advisories import advise

    info["advisories"] = [
        {"setting": a.setting, "summary": a.summary,
         "detail": a.detail, "remedy": a.remedy}
        for a in advise(info, _settings_for_advice(config))
    ]
    try:
        info["structure_path"] = structure_path.relative_to(root).as_posix()
    except ValueError:
        info["structure_path"] = structure_path.as_posix()
    info["structure_url"] = (
        f"/structure/topology.pdb?v={int(_records_stat(structure_path).st_mtime_ns)}"
    )
    info["structure_available"] = True
    return info


def _ligands_payload(
    root: Path, config: DashboardConfig
) -> dict[str, Any]:
    # Preparation strips the ligand and puts it back with small-molecule
    # parameters, so the prepared structure is the one file that never has it.
    structure_path = find_system(root)
    if structure_path is None or not _records_is_file(structure_path):
        return {"ligands": [], "explicit": normalise_ligand_resname(config.ligand_resname), "valid": False}
    info = count_structure(structure_path, max_bytes=_MAX_PDB_BYTES_FOR_SYSTEM_SCAN)
    instances = []
    if info.get("valid"):
        explicit = [config.ligand_resname] if config.ligand_resname else None
        detected = detect_ligands(
            # Reconstruct (chain, resname, resi) keys from info — a
            # already collected them in count_structure. To avoid a
            # second PDB walk is avoided, so callers that want full
            # ligand IDs receive them via /api/structure-info.
            (
                (str(ins.get("chain", "A")), str(ins.get("resname", "")), str(ins.get("resi", "")))
                for ins in info.get("ligand_instances", [])
                if isinstance(ins, dict)
            ),
            explicit=explicit,
            include_cofactors=config.include_cofactors,
        )
        instances = [
            {
                "chain": inst["chain"],
                "resname": inst["resname"],
                "resi": inst["resi"],
                "explicit": inst["explicit"],
            }
            for inst in detected["instances"]
        ]
    return {
        "ligands": instances,
        "resnames": sorted({inst["resname"] for inst in instances}),
        "explicit": normalise_ligand_resname(config.ligand_resname),
        "include_cofactors": config.include_cofactors,
        "valid": True,
    }


#: The cluster analysis's records the states are read from.
_CLUSTER_RECORDS = ("analysis/cluster/options.json",
                    *(f"analysis/cluster/cluster_{method}.dat"
                      for method in ("kmeans", "hierarchical", "dbscan")))


def _records_stat(path: Path) -> os.stat_result:
    from fastmdxplora import record_access

    return record_access.stat(path)


def _records_is_file(path: Path) -> bool:
    from fastmdxplora import record_access

    return record_access.is_file(path)


def _occupancy_records(query: dict[str, list[str]]) -> tuple[str, ...]:
    """The records a map over the frames is read from and written to, named
    in the study, as the request's words name the map."""
    from fastmdxplora.gui.occupancy import occupancy_file

    one = lambda key: (query.get(key) or [""])[0]  # noqa: E731
    name, _ = occupancy_file(one("of"), one("ligand"), one("cutoff") or 5.0)
    return () if name is None else (f"simulation/{name}", f"simulation/{name[:-3]}.json")


def _pocket_records(ligand: Any, cutoff: Any) -> tuple[str, ...]:
    """The record a pocket's volume over the frames is kept in, in the study."""
    from fastmdxplora.gui.pocket_volume import _ligand_and_cutoff

    name, value, _ = _ligand_and_cutoff(ligand, cutoff)
    return () if name is None else (f"simulation/pocket_volume_{name}_{value:.2f}.json",)


def _superposed_records(query: dict[str, list[str]]) -> tuple[str, ...]:
    """The frames superposed a comparison of two states reads, as the
    request's words name them, in the study."""
    from fastmdxplora.gui.trajectory_frames import superposed_name

    one = lambda key: (query.get(key) or [""])[0]  # noqa: E731
    if (one("on") or "none") == "none":
        return ()
    name, _, _ = superposed_name(one("on"), one("ligand"), one("cutoff") or 5.0,
                                 one("to") or "first", one("smooth") or "1")
    return () if name is None else (f"simulation/{name}",)


def _frames_superposed_payload(root: Path, query: dict[str, list[str]]) -> dict[str, Any]:
    """The frames superposed as asked, written if they are not yet, and the
    address the viewer loads them from."""
    from urllib.parse import urlencode

    from fastmdxplora.gui.trajectory_frames import superposed_frames

    def one(key: str) -> str:
        return (query.get(key) or [""])[0]

    on, ligand, cutoff = one("on"), one("ligand"), one("cutoff") or "5"
    to = one("to") or "first"
    smooth = one("smooth") or "1"
    said = superposed_frames(root, on, ligand=ligand or None, cutoff_angstrom=cutoff, to=to,
                             smooth=smooth)
    if not said.get("ok"):
        return said
    # Asked for again under a new address once written again.
    version = _records_stat(root / "simulation" / said["file"]).st_mtime_ns
    asked = {"superposed": on, "v": version}
    if to != "first":
        asked["to"] = to
    if said["smooth"] > 1:
        asked["smooth"] = said["smooth"]
    if on == "pocket":
        asked.update(ligand=ligand, cutoff=cutoff)
    return {"ok": True, "said": said["said"], "atoms": said["atoms"], "to": to,
            "smooth": said["smooth"],
            "url": "/structure/frames.dcd?" + urlencode(asked)}


def _state_difference_payload(root: Path, query: dict[str, list[str]]) -> dict[str, Any]:
    """Two states' representatives compared, the second placed on the first
    as the Viewer shows the frames: superposed as its words say, or not."""
    from fastmdxplora.gui.states import state_difference
    from fastmdxplora.gui.trajectory_frames import superposed_frames, superposed_name

    def one(key: str) -> str:
        return (query.get(key) or [""])[0]

    on = one("on") or "none"
    frames_file = None
    if on != "none":
        to, smooth = one("to") or "first", one("smooth") or "1"
        frames_file, _, reason = superposed_name(on, one("ligand"), one("cutoff") or 5.0, to,
                                                 smooth)
        if frames_file is None:
            return {"ok": False, "reason": reason}
        if not _records_is_file(root / "simulation" / frames_file):
            said = superposed_frames(root, on, ligand=one("ligand"),
                                     cutoff_angstrom=one("cutoff") or 5.0, to=to, smooth=smooth)
            if not said.get("ok"):
                return said
    return state_difference(root, one("a"), one("b"), frames_file)


def _occupancy_payload(root: Path, query: dict[str, list[str]]) -> dict[str, Any]:
    """A map of the ligand or the water over the frames played, written if
    it is not yet, and the address the Viewer reads it from."""
    from urllib.parse import urlencode

    from fastmdxplora.gui.occupancy import occupancy

    def one(key: str) -> str:
        return (query.get(key) or [""])[0]

    said = occupancy(root, one("of"), ligand=one("ligand"), cutoff_angstrom=one("cutoff") or 5.0)
    if not said.get("ok"):
        return said
    version = _records_stat(root / "simulation" / said["file"]).st_mtime_ns
    asked = {"of": said["of"], "ligand": said["ligand"], "cutoff": f"{said['cutoff']:g}",
             "v": version}
    return {**said, "url": "/structure/occupancy.dx?" + urlencode(asked)}


def _live_dir(root: Path) -> Path:
    """Where the study's newest live frame is: its newest piece's, where it
    was carried on (the Viewer showed the first piece's stop beside an
    Overview saying Completed), else its own."""
    from fastmdxplora.gui.telemetry import _pieces_of

    for piece in reversed(_pieces_of(Path(root))):
        if live_frame_exists(piece / "simulation"):
            return piece / "simulation"
    return Path(root) / "simulation"


def _live_frame_index(root: Path) -> dict[str, Any]:
    """The live frame's index, its step and time on the study's clock
    where it is a piece's (a piece counts from its own start)."""
    sim_dir = _live_dir(root)
    index = read_live_frame_index(sim_dir)
    if sim_dir.parent == Path(root) or not index.get("live_frame_available"):
        return index
    from fastmdxplora.gui.telemetry import _offsets_of, _pieces_of, read_status

    try:
        pieces = _pieces_of(Path(root))
        offsets = _offsets_of(Path(root), read_status(root), pieces[:pieces.index(sim_dir.parent) + 1])
        timestep = read_status(sim_dir.parent).get("timestep_fs")
    except Exception:  # noqa: BLE001 - the piece's own clock stands
        return index
    if not offsets:
        return index
    before = offsets[-1][0]
    step = index.get("live_frame_index")
    if isinstance(step, (int, float)):
        index = {**index, "live_frame_index": int(step) + before}
        if isinstance(timestep, (int, float)):
            index["simulation_time_ns"] = (int(step) + before) * float(timestep) / 1e6
    return index


def _live_coordinates_payload(root: Path) -> dict[str, Any]:
    sim_dir = _live_dir(root)
    index = _live_frame_index(root)
    return {
        "live_frame_exists": live_frame_exists(sim_dir),
        "index": index,
        "available": bool(index.get("live_frame_available")),
    }


def _load_json(path: Path) -> dict[str, Any]:
    from fastmdxplora import record_access

    try:
        data = json.loads(record_access.read_text(path, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _summary_records(
    root: Path,
    manifest: dict[str, Any],
    analysis_manifest: dict[str, Any],
    sim_manifest: dict[str, Any],
    *,
    extended: tuple[float, int] | None = None,
    production_not_read: str | None = None,
) -> list[dict[str, str]]:
    from fastmdxplora.gui.telemetry import live_records_refused
    from fastmdxplora.simulation.pipeline import _refused

    phase_statuses = [
        str(item.get("status") or "unknown").lower()
        for item in manifest.get("phases", [])
        if isinstance(item, dict)
    ]
    if not manifest and _refused(root / "manifest.json"):
        # The run's manifest not read is not a run that wrote none.
        status = "not read"
    elif phase_statuses and all(value in {"ok", "completed", "skipped"} for value in phase_statuses):
        status = "completed"
    elif any(value in {"error", "failed"} for value in phase_statuses):
        # A phase asked to stop is said as stopped, as the study's card says.
        from fastmdxplora.simulation.runner import STOPPED_CODE

        stopped = any((item.get("refusal") or {}).get("code") == STOPPED_CODE
                      for item in manifest.get("phases", []) if isinstance(item, dict))
        status = "stopped" if stopped else "failed"
    elif phase_statuses:
        status = "in progress"
    elif read_status(root):
        # No manifest yet, but telemetry says a run is going. The manifest is
        # written when the run ends, so its absence is not a fact about the
        # run. Unless the run ended without saying so.
        status = ("interrupted" if status_as_it_stands(root).get("status") == "interrupted"
                  else "in progress")
    else:
        status = "not run"
    state = None
    if phase_statuses:
        # One reading for both rows: the study's state, as its header and
        # every page read it (`workspace.study_state`). Its Manifest is its
        # first piece's, or its run's before its rule's round, and read
        # completed beside a round that failed or was cut, or beside a run
        # whose process was gone ("completed" over "interrupted").
        try:
            from fastmdxplora.gui.workspace import study_state

            state = study_state(root)
        except Exception:  # noqa: BLE001 - the Manifest's word stands
            state = None
        if state in ("completed", "stopped", "failed", "interrupted"):
            status = state
        elif state == "running":
            status = "in progress"
    frames = _first_present(
        analysis_manifest.get("n_frames"),
        sim_manifest.get("n_production_frames"),
    )
    atoms = analysis_manifest.get("n_atoms")
    sim_time = sim_manifest.get("duration_ns_actual")
    if extended:
        # The pieces' production, not the first piece's record of its own.
        sim_time = extended[0]
    from fastmdxplora.gui.simulated_time import say_length
    live_status = status_as_it_stands(root)
    temperature = _first_present(
        live_status.get("target_temperature_K"),
        _last_metric_value(root, "temperature"),
    )
    latest = _first_present(live_status.get("status"), status)
    if not live_status and live_records_refused(root):
        # Its live record not read, or a piece's: not the manifest's word,
        # nor the first piece's, in its place.
        latest = "not read"
    elif state == "running" and str(latest).lower() == "waiting":
        # A run waiting for its study's next round: going, and said so on
        # both rows, as its status card says it.
        status = "waiting"
    elif status in ("completed", "stopped", "failed", "interrupted") and latest != status:
        # The live record is a piece's or the run's own, and said
        # "completed" beside a round that stopped: the one reading on both.
        latest = status
    records = [
        {"label": "Project status", "value": status},
        {"label": "Latest status", "value": str(latest or "—")},
        {"label": "Frames", "value": _display_value(frames)},
        {"label": "Atoms", "value": _display_value(atoms)},
        {
            # The production, which the analyses average; the live record's
            # simulated time has equilibration in it.
            "label": "Production",
            "value": say_length(float(sim_time)) if sim_time is not None else "—",
        },
        {
            "label": "Temperature",
            "value": f"{temperature} K" if temperature not in (None, "") else "—",
        },
    ]
    if extended:
        records[4]["value"] += f" in {extended[1]} pieces"
        # Its last piece not joined: its frames are of the pieces before it
        # (`records_answer._span_analysed`), as the Agent says.
        try:
            from fastmdxplora.gui.records_answer import _span_analysed
            from fastmdxplora.simulation.resume import _extended_since_it_finished

            span = _span_analysed(root) if _extended_since_it_finished(root) else None
        except Exception:  # noqa: BLE001 - a record, not a verdict
            span = None
        if span is not None and span < float(extended[0]) - 1e-6:
            records[4]["value"] += ", its last not joined"
            records[2]["value"] += f" (of its first {say_length(span)}, joined)"
    elif production_not_read:
        records[4]["value"] = "not read"
    return records


def _last_metric_value(root: Path, field: str) -> str | None:
    metrics = read_metrics(root, limit=1)
    if not metrics:
        return None
    value = metrics[-1].get(field)
    return str(value) if value not in (None, "") else None


#: The three interaction kinds the ligand panel has rows for, and the label
#: each row carries. `pl_interactions` records eight; these are the three a
#: reader is shown without opening the analysis.
_PANEL_INTERACTION_KINDS = {
    "hydrogen_bond": "hbonds",
    "hydrogen_bond_ligand_donor": "hbonds",
    "hydrogen_bond_protein_donor": "hbonds",
    "hydrophobic": "hydrophobic",
    "salt_bridge": "salt_bridges",
}


def _ligand_interactions(root: Path) -> dict[str, Any]:
    """What holds the ligand, from the analysis that measured it.

    The panel used to print "Requires analysis output" in all three rows,
    unconditionally -- including for a run that had produced exactly that
    output. It also could not distinguish a contact type that was looked for
    and not found from one that was never looked for, which are different
    things to tell somebody about a binding site.
    """
    from fastmdxplora import record_access

    # Through `record_access`: held to the study where the read is.
    table = root / "analysis" / "pl_interactions" / "pl_interactions.dat"
    if not record_access.is_file(table):
        return {"analysed": False, "kinds": {}}

    # Counted by residue, not by row. Each row is one ligand-atom /
    # protein-atom pair, so a twelve-atom benzene against six residues
    # produces scores of rows -- and reporting that count read as though the
    # ligand were held by eighty-four separate things. What a binding site is
    # described by is which residues touch it.
    seen: dict[str, dict[str, Any]] = {
        label: {"residues": {}, "pairs": 0} for label in _PANEL_INTERACTION_KINDS.values()
    }
    try:
        with record_access.open_text(table, newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                label = _PANEL_INTERACTION_KINDS.get(str(row.get("kind", "")).strip())
                if label is None:
                    continue
                entry = seen[label]
                entry["pairs"] += 1
                residue = str(row.get("residue", "")).strip() or "?"
                record = entry["residues"].setdefault(
                    residue, {"occupancy": None, "well_sampled": False}
                )
                occupancy = _safe_float_value(row.get("occupancy"))
                if occupancy is not None:
                    best = record["occupancy"]
                    record["occupancy"] = occupancy if best is None else max(best, occupancy)
                if str(row.get("well_sampled", "")).strip().lower() in {"true", "1"}:
                    record["well_sampled"] = True
    except (OSError, csv.Error):
        return {"analysed": False, "kinds": {}}

    # Every residue that met an interaction criterion, whichever kind, best
    # observed first. Distinct from the viewer's pocket button, which takes
    # everything within a distance cutoff: these are contacts that were
    # measured, not neighbours that were counted.
    contacts: dict[str, float] = {}
    for entry in seen.values():
        for residue, record in entry["residues"].items():
            occupancy = record["occupancy"] or 0.0
            contacts[residue] = max(contacts.get(residue, 0.0), occupancy)
    ranked_contacts = [
        name for name, _ in sorted(contacts.items(), key=lambda item: -item[1])
    ]

    kinds: dict[str, Any] = {}
    for label, entry in seen.items():
        residues = entry["residues"]
        ranked = sorted(
            residues.items(),
            key=lambda item: (item[1]["occupancy"] is None, -(item[1]["occupancy"] or 0.0)),
        )
        best_name, best = (ranked[0] if ranked else (None, {}))
        kinds[label] = {
            "residues": len(residues),
            "pairs": entry["pairs"],
            "best_residue": best_name,
            "best_occupancy": best.get("occupancy") if best else None,
            # A residue whose every contact is thinly observed is a weaker
            # claim than the count alone suggests.
            "thinly_sampled": sum(
                1 for record in residues.values() if not record["well_sampled"]
            ),
        }
    return {"analysed": True, "kinds": kinds, "contact_residues": ranked_contacts}


def _safe_float_value(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


#: What a reader is looking for when they open the Report tab, in the order
#: they are likely to want it. Grouping by top-level directory instead put the
#: trajectory beside the dashboard's own scratch, and sorted everything by
#: filename -- so finding `production.dcd` meant knowing it was called that.
ARTIFACT_GROUPS = (
    ("deliverables", "Reports and deliverables"),
    ("simulation", "Simulation data"),
    ("analysis", "Analysis data"),
    ("figures", "Figures"),
    ("record", "Run record"),
    ("previous", "Set aside by --rerun"),
)

#: Files whose purpose is not guessable from the name.
_ARTIFACT_LABELS = {
    "report/report.pdf": ("Report (PDF)", "deliverables"),
    "report/report.md": ("Report (Markdown)", "deliverables"),
    "report/slides.pptx": ("Slide deck", "deliverables"),
    "report/slides_outline.md": ("Slide outline", "deliverables"),
    "report/dashboard.html": ("Standalone dashboard", "deliverables"),
    "report/project_bundle.zip": ("Everything, zipped", "deliverables"),
    "simulation/production.dcd": ("Production trajectory", "simulation"),
    "simulation/topology.pdb": ("Simulated system, solvated", "simulation"),
    "simulation/trajectory_topology.pdb": ("Topology of the trajectory: the atoms it saved",
                                           "simulation"),
    "joined/production.dcd": ("The whole trajectory, its segments joined", "simulation"),
    "simulation/state_final.xml": ("Final state: positions, velocities, box", "simulation"),
    "simulation/state_minimized.xml": ("State after minimisation", "simulation"),
    "simulation/checkpoint.chk": ("Checkpoint: positions and velocities, for recovery by hand", "simulation"),
    "simulation/energy.csv": ("Energy log written by OpenMM", "simulation"),
    "simulation/frames.dcd": ("Trajectory frames prepared for the viewer", "record"),
    "simulation/frames_topology.pdb": ("Topology of the frames prepared for the viewer", "record"),
    "simulation/simulation.log": ("Simulation log", "record"),
    "simulation/simulation_parameters.json": ("Settings this simulation used", "record"),
    "analysis/analysis_manifest.json": ("What each analysis produced", "record"),
    "manifest.json": ("What each phase produced", "record"),
    "resolved_config.yml": ("The configuration this run resolved to", "record"),
}

#: Where a name says enough on its own, with the extension deciding the group.
_ARTIFACT_SUFFIXES = {
    ".png": ("figure (PNG)", "figures"),
    ".svg": ("figure (SVG)", "figures"),
    ".dat": ("data", "analysis"),
    ".csv": ("data (CSV)", "analysis"),
    ".npy": ("array", "analysis"),
}


def _artifact_label(rel: str) -> tuple[str, str]:
    """A description a reader can act on, and the group it belongs in."""
    named = _ARTIFACT_LABELS.get(rel)
    if named:
        return named

    path = Path(rel)
    if path.parts[:1] in (("previous",), ("superseded",)) and len(path.parts) > 1:
        # What `--rerun` replaced (`previous/<phase>`) and the windows a
        # study of windows ran again (`superseded/`): kept, and apart. They
        # were listed with the analyses and figures they were replaced by,
        # two of each title and nothing to say which was which.
        inner = Path(*path.parts[1:]).as_posix()
        if path.parts[0] == "superseded":
            inner = Path(*path.parts[2:]).as_posix() if len(path.parts) > 2 else inner
        said, _ = _artifact_label(inner)
        return (f"{said}, set aside" if path.parts[0] == "previous"
                else f"{said}, of a window run again", "previous")
    if path.parts[:1] == ("viewer_beside",):
        return (f"Another study's frames fitted beside this one's for the Viewer: {path.name}",
                "record")
    if path.parts[:1] == ("viewer_runs",):
        return ((f"Frames of a run fitted for the Viewer: {path.name}" if path.suffix == ".dcd"
                 else "Which runs the Viewer plays together"), "record")
    if "live_frames" in path.parts or path.name.startswith("live_"):
        return (f"Live viewer scratch: {path.name}", "record")
    if path.name == "options.json":
        # The analysis it belongs to is its parent directory, and sixteen of
        # these listed by name were indistinguishable.
        return (f"{path.parent.name}: options used", "record")

    described, group = _ARTIFACT_SUFFIXES.get(path.suffix.lower(), ("", ""))
    if described:
        stem = path.stem.replace("_", " ")
        return (f"{stem}: {described}", group)
    return (path.name, "record")


def _crystal_positions(root: Path) -> dict[str, list[str]]:
    """Where each ligand sits in the structure the run started from.

    The chain and residue number the panel shows otherwise are OpenMM's, from
    the solvated system it built -- `X 0` for a benzene the PDB entry calls
    `BNZ A400`. The crystal numbering is the durable one: it is what the entry
    says, what a reader would check, and what any other tool will expect.

    Read from `setup/input.pdb`, the source structure placed there unaltered,
    rather than plumbed through the setup pipeline -- the file is already in
    every run directory.
    """
    from fastmdxplora import record_access

    # Its own, through `record_access`, before it is read by its name: in a
    # held read, a setup linked out of the study or named outside it is not.
    source = _setup_of(root) / "input.pdb"
    if not record_access.is_file(source):
        return {}
    info = count_structure(source)
    if not info.get("valid"):
        return {}
    positions: dict[str, list[str]] = {}
    for instance in info.get("ligand_instances", []):
        resname = str(instance.get("resname") or "").strip()
        chain = str(instance.get("chain") or "").strip()
        resi = str(instance.get("resi") or "").strip()
        if not resname or not (chain or resi):
            continue
        positions.setdefault(resname, []).append(f"{chain}{resi}".strip())
    return positions


def _setup_of(root: Path) -> Path:
    """The setup record of the system a run simulated: its own ``setup/``,
    or, for a run given `setup_from`, the named system's. A run that
    prepared nothing showed no setup details and no ligand positions."""
    from fastmdxplora.simulation.pipeline import setup_records_of

    try:
        return setup_records_of(root) or root / "setup"
    except Exception:  # noqa: BLE001 - a page to draw, not a record to write
        return root / "setup"


def _system_name(root: Path, manifest: dict[str, Any]) -> str:
    """What this run is of, from whichever record has it yet."""
    named = manifest.get("system")
    if named:
        return str(named)
    setup_manifest = _load_json(_setup_of(root) / "setup_parameters.json")
    recorded = setup_manifest.get("input")
    if isinstance(recorded, dict) and recorded.get("system"):
        return str(recorded["system"])
    # Empty rather than a dash: with no name anywhere, the browser's own
    # fallback label is better than a dash overriding it.
    return ""


def _system_info(
    root: Path,
    manifest: dict[str, Any],
    analysis_manifest: dict[str, Any],
    sim_manifest: dict[str, Any],
) -> dict[str, str]:
    live_status = read_study_status(root)
    params = sim_manifest.get("parameters")
    if not isinstance(params, dict):
        params = sim_manifest
    return {
        # The setup phase records the system before simulation starts, so a
        # run in progress has had a name from its first minute. Reading only
        # the manifest, which is written when the run ends, the top bar spent
        # the whole run showing the browser's placeholder label instead.
        "system": _system_name(root, manifest),
        "output_folder": "" if _no_study(root) else root.as_posix(),
        "atoms": _display_value(analysis_manifest.get("n_atoms")),
        "frames": _display_value(
            _first_present(
                analysis_manifest.get("n_frames"),
                sim_manifest.get("n_production_frames"),
            )
        ),
        "platform": _display_value(
            _first_present(
                live_status.get("platform"),
                sim_manifest.get("platform_used"),
                sim_manifest.get("platform"),
                params.get("platform"),
            )
        ),
        "timestep_fs": _display_value(
            _first_present(live_status.get("timestep_fs"), params.get("timestep_fs"))
        ),
        "checkpoint": _display_value(
            _first_present(
                live_status.get("current_checkpoint_path"),
                live_status.get("checkpoint_path"),
            )
        ),
    }


def _run_title(root: Path, manifest: dict[str, Any]) -> str:
    options = manifest.get("options") if isinstance(manifest.get("options"), dict) else {}
    report_options = options.get("report") if isinstance(options.get("report"), dict) else {}
    title = (
        report_options.get("title")
        or report_options.get("report_title")
        or manifest.get("title")
    )
    if title:
        return str(title)
    system = manifest.get("system")
    if system:
        # Just the system. The product name is already in the sidebar.
        return Path(str(system)).stem
    return root.name or "FastMDXplora Live"


def _force_field_files(forcefield: dict[str, Any]) -> str | None:
    """"amber14-all.xml, amber14/tip3p.xml (amber-openff)", or None where the
    record names no files."""
    xmls = forcefield.get("xmls")
    if not isinstance(xmls, list) or not xmls:
        return None
    files = ", ".join(str(x) for x in xmls)
    name = forcefield.get("name")
    return f"{files} ({name})" if isinstance(name, str) and name else files


def _setup_details(setup_manifest: dict[str, Any]) -> dict[str, Any]:
    params = setup_manifest.get("parameters")
    if not isinstance(params, dict):
        params = setup_manifest
    forcefield = setup_manifest.get("resolved_forcefield")
    if not isinstance(forcefield, dict):
        forcefield = {}
    ligand = forcefield.get("ligand") or params.get("ligand")
    if isinstance(ligand, dict):
        ligand = ligand.get("name") or ligand.get("files")
    return {
        "ph": _first_present(params.get("ph"), params.get("pH")),
        "ion_concentration_M": _first_present(
            params.get("ion_concentration_M"),
            params.get("ion_concentration_m"),
        ),
        # The files the run used, as the report's Methods names them, with
        # FastMDXplora's name for the choice beside them: "amber-openff" alone
        # named a preset, not a force field a reader can look up.
        "force_field": _first_present(
            _force_field_files(forcefield),
            forcefield.get("name"),
            forcefield.get("protein_forcefield"),
            forcefield.get("forcefield"),
            params.get("forcefield"),
            params.get("force_field"),
        ),
        "water_model": _first_present(
            forcefield.get("water_name"),
            forcefield.get("water_model"),
            params.get("water_model"),
        ),
        "ligand": ligand,
    }


def _simulation_details(
    sim_manifest: dict[str, Any],
    live_status: dict[str, Any],
    *,
    extended: tuple[float, int] | None = None,
    production_not_read: str | None = None,
) -> dict[str, Any]:
    params = sim_manifest.get("parameters")
    if not isinstance(params, dict):
        params = sim_manifest
    details = {
        "platform": _first_present(
            live_status.get("platform"),
            sim_manifest.get("platform_used"),
            sim_manifest.get("platform"),
            params.get("platform"),
        ),
        "precision": _first_present(
            live_status.get("precision"),
            params.get("precision"),
        ),
        "temperature_K": _first_present(
            live_status.get("target_temperature_K"),
            params.get("temperature_K"),
        ),
        "timestep_fs": _first_present(
            live_status.get("timestep_fs"),
            params.get("timestep_fs"),
        ),
        "friction_per_ps": params.get("friction_per_ps"),
        "pressure_bar": _first_present(
            params.get("pressure_bar"),
            params.get("pressure_atm"),
        ),
        "duration_ns_actual": (extended[0] if extended else _first_present(
            sim_manifest.get("duration_ns_actual"),
            params.get("duration_ns"),
        )),
        "pieces": extended[1] if extended else 1,
        "n_production_frames": _first_present(
            sim_manifest.get("n_production_frames"),
            live_status.get("current_frame_count"),
        ),
    }
    if production_not_read:
        # Its production and the pieces it ran in were not read: neither the
        # first piece's record nor one piece.
        details.update(duration_ns_actual=None, pieces=None,
                       production_not_read=production_not_read)
    return details


def _analysis_records(
    analysis_manifest: dict[str, Any],
    artifacts: list[dict[str, str]],
    plots: list[dict[str, str]],
    root: Path | None = None,
) -> list[dict[str, Any]]:
    results = analysis_manifest.get("results")
    if not isinstance(results, dict):
        if analysis_manifest.get("status"):
            return [
                {
                    "name": "analysis",
                    "title": "Analysis",
                    "status": str(analysis_manifest.get("status")),
                    "message": str(analysis_manifest.get("note") or ""),
                    "artifacts": [],
                    "plot": None,
                }
            ]
        return []

    from fastmdxplora.gui.report_dashboard import (
        ANALYSIS_SECTION_BY_FOLDER, SECTION_ANCHORS, SECTION_THEME)

    records: list[dict[str, Any]] = []
    for name, raw in results.items():
        data = raw if isinstance(raw, dict) else {}
        prefix = f"analysis/{name}/"
        # The Analysis page's section it belongs in, so one that did not
        # finish has a card there saying what to set: with no figure it had
        # none, and the grid that showed it is hidden beside the sections.
        section = ANALYSIS_SECTION_BY_FOLDER.get(str(name), "")
        related = [record for record in artifacts if record["path"].startswith(prefix)]
        plot = next(
            (
                item
                for item in plots
                if item["path"].startswith(prefix)
                or _normalise_analysis_name(item["title"]) == _normalise_analysis_name(str(name))
            ),
            None,
        )
        # What its record says it could not do for memory: the figures not
        # plotted and the files not saved, said on the page with what to
        # set (the section counted three figures and showed them, and said
        # nothing of the map not plotted); and whether it was refused before
        # it ran, not "did not finish".
        findings = (_load_json(root / "analysis" / str(name) / "options.json").get("findings")
                    if root is not None else None)
        findings = findings if isinstance(findings, dict) else {}
        # Each named by the title its card would have had (the line named
        # files, "cluster_hierarchical_dendrogram.png", beside cards titled
        # "Hierarchical dendrogram").
        from fastmdxplora.gui.report_dashboard import _figure_title_from_path

        not_plotted = [
            {"file": str(file), "said": str(said),
             "title": (_figure_title_from_path(Path("analysis") / str(name) / str(file))
                       if key == "figures_not_plotted" else str(file))}
            for key in ("figures_not_plotted", "not_saved")
            if isinstance(findings.get(key), dict)
            for file, said in findings[key].items()
        ]
        refused = findings.get("refused") if isinstance(findings.get("refused"), dict) else {}
        records.append(
            {
                "name": str(name),
                "title": PLOT_TITLE_ALIASES.get(str(name).lower(), _humanize_stem(str(name))),
                "not_plotted": not_plotted,
                "refused_before_it_ran": bool(refused.get("before_it_ran")),
                "status": str(data.get("status") or "unknown"),
                "message": str(data.get("message") or ""),
                "started_at": data.get("started_at"),
                "finished_at": data.get("finished_at"),
                "artifacts": related,
                "plot": plot,
                "section": section,
                "section_anchor": SECTION_ANCHORS.get(section, ""),
                "theme": SECTION_THEME.get(section, ""),
            }
        )
    return records


def _normalise_analysis_name(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum())


def _report_order(path: str) -> tuple[int, str]:
    preferred = {
        "report/dashboard.html": 0,
        "report/report.md": 1,
        "report/slides.pptx": 2,
        "report/project_bundle.zip": 3,
    }
    return preferred.get(path, 99), path


def _first_present(*values: Any) -> Any:
    return next((value for value in values if value not in (None, "")), None)


def _display_value(value: Any) -> str:
    """A value, or a dash where there is not one yet.

    This used to return the string "not available", which is a verdict rather
    than a value: it travelled into the results payload and was rendered under
    labels promising a system name, an atom count, a platform. A run in
    progress has no manifest to read those from, and saying so with a dash is
    the same convention the rest of the page uses for "not yet".
    """
    return "—" if value in (None, "") else str(value)


def _phase_records(manifest: dict[str, Any]) -> list[dict[str, str]]:
    seen: dict[str, str] = {}
    for phase in manifest.get("phases", []):
        if isinstance(phase, dict):
            name = str(phase.get("name") or "").lower()
            if name:
                seen[name] = str(phase.get("status") or "unknown")
    records = []
    for name in ("setup", "simulation", "analysis", "report"):
        status = seen.get(name, "not run")
        records.append({"name": name.title() if name != "simulation" else "Simulation", "status": status})
    return records


def _plot_records(artifacts: list[dict[str, str]]) -> list[dict[str, str]]:
    """Return one display record per scientific figure, paired with SVG.

    PNG is preferred for fast browser previews while a matching true-vector
    SVG is exposed for publication download.  Pairing by normalized title also
    handles report/dashboard_assets copies and per-analysis artifact names.
    """
    image_suffixes = {".png", ".jpg", ".jpeg", ".gif", ".svg"}
    candidates = [
        record for record in artifacts
        if Path(record["path"]).suffix.lower() in image_suffixes
        and (
            record["path"].startswith("report/dashboard_assets/")
            or record["path"].startswith("analysis/")
        )
    ]
    grouped: dict[str, list[dict[str, str]]] = {}
    for record in candidates:
        title = _plot_title(record["path"])
        if title:
            grouped.setdefault(title, []).append(record)

    results: list[dict[str, str]] = []
    for title, records in grouped.items():
        display = min(records, key=lambda item: _plot_record_priority(item["path"]))
        svg_candidates = [item for item in records if Path(item["path"]).suffix.lower() == ".svg"]
        svg = min(svg_candidates, key=lambda item: _plot_priority(item["path"])) if svg_candidates else None
        # Prefer what the analysis wrote over the report's restyled copy, so
        # every surface shows the same figure.
        analysis_first = [
            item for item in records
            if not item["path"].startswith("report/dashboard_assets/")
        ]
        if analysis_first:
            display = min(analysis_first, key=lambda item: _plot_record_priority(item["path"]))
        mode = "analysis figure"
        enriched = dict(display)
        enriched.update(
            {
                "title": title,
                "category": PLOT_CATEGORY_BY_TITLE.get(title, _plot_category(display["path"])),
                "mode": mode,
            }
        )
        if svg is not None:
            enriched.update(
                {
                    "svg_path": svg["path"],
                    "svg_href": svg["href"],
                    "svg_download_href": svg["download_href"],
                }
            )
        results.append(enriched)
    return sorted(results, key=lambda item: (_category_order(item["category"]), item["title"]))


def _plot_record_priority(path: str) -> tuple[int, int]:
    suffix = Path(path).suffix.lower()
    suffix_priority = {".png": 0, ".jpg": 1, ".jpeg": 1, ".gif": 2, ".svg": 3}
    return _plot_priority(path), suffix_priority.get(suffix, 9)


def _plot_priority(path: str) -> int:
    # dashboard_assets/ now holds only the viewer's protein preview, so it
    # should never be chosen ahead of a figure an analysis produced.
    return 1 if path.startswith("report/dashboard_assets/") else 0


def _plot_title(path: str) -> str | None:
    stem = Path(path).stem
    if stem in DASHBOARD_ASSET_TITLES:
        return DASHBOARD_ASSET_TITLES[stem]
    if stem in PLOT_TITLE_ALIASES:
        return PLOT_TITLE_ALIASES[stem]
    lower = stem.lower()
    for key, title in PLOT_TITLE_ALIASES.items():
        if lower == key or lower.endswith(f"_{key}") or key in lower:
            return title
    return _humanize_stem(stem)


def _humanize_stem(stem: str) -> str:
    return stem.replace("_", " ").replace("-", " ").strip().title()


def _plot_category(path: str) -> str:
    parts = Path(path).parts
    if "cluster" in parts or "dashboard_assets" in parts and "cluster" in path:
        return "Clustering"
    if any(part in {"rmsd", "rmsf", "rg", "hbonds", "hbond"} for part in parts):
        return "Core Metrics"
    if any(part in {"sasa", "ss", "dimred", "dihedrals", "qvalue"} for part in parts):
        return "Additional Analysis"
    return "Other"


def _category_order(category: str) -> int:
    order = {"Core Metrics": 0, "Additional Analysis": 1, "Clustering": 2, "Other": 3}
    return order.get(category, 99)


def _svg_figure_paths(root: Path) -> list[Path]:
    """Return generated SVG figures, excluding branding/static assets."""
    import fnmatch

    from fastmdxplora import record_access
    from fastmdxplora.gui.report_dashboard import files_under

    paths: list[Path] = []
    for base in (root / "analysis", root / "report" / "dashboard_assets", root / "report"):
        if not record_access.is_dir(base):
            continue
        for path in files_under(base):
            if not fnmatch.fnmatchcase(path.name, "*.svg"):
                continue
            if path not in paths and record_access.is_file(path):
                paths.append(path)
    return sorted(paths)


def _iso_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def _no_study(root: Path) -> bool:
    """Whether ``root`` is the name the runtime gives when no study is open."""
    return Path(root).name == _NO_CURRENT_RUN


def _open_local_path(path: Path) -> tuple[bool, str]:
    """Open ``path`` in the host file manager on a best-effort basis."""

    # macOS's `open` said "The file ... does not exist." in the terminal
    # the GUI runs in, for a folder that was never there.
    if not os.path.exists(path):
        return False, f"{path} does not exist."

    try:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as exc:  # noqa: BLE001 - dashboard helper only
        return False, str(exc)
    return True, "opened"


def _reveal_local_path(path: Path) -> tuple[bool, str]:
    """Show a file in the host's file manager, selected where the file
    manager can be asked to: Finder, Explorer, or one that answers the
    freedesktop call; else its folder opened."""
    path = Path(path)
    if not path.exists():
        return False, f"{path} does not exist."
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
        elif os.name == "nt":
            subprocess.Popen(["explorer", f"/select,{path}"])
        else:
            import shutil

            sender = shutil.which("dbus-send")
            if sender:
                asked = subprocess.run(
                    [sender, "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
                     "--type=method_call", "/org/freedesktop/FileManager1",
                     "org.freedesktop.FileManager1.ShowItems",
                     f"array:string:{path.as_uri()}", "string:"],
                    capture_output=True, timeout=5, check=False)
                if asked.returncode == 0:
                    return True, "shown"
            return _open_local_path(path.parent)
    except Exception as exc:  # noqa: BLE001 - dashboard helper only
        return False, str(exc)
    return True, "shown"


def _is_loopback_host(host: str) -> bool:
    normalized = str(host).strip().lower().strip("[]")
    return normalized in {"127.0.0.1", "localhost", "::1"}


def _names_this_machine(host_header: str) -> bool:
    """Whether a Host header names this machine by loopback, port aside."""
    import ipaddress

    value = host_header.strip().lower()
    if value.startswith("["):
        name = value[1:value.find("]")] if "]" in value else value[1:]
    else:
        name = value.rsplit(":", 1)[0] if value.count(":") == 1 else value
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False
