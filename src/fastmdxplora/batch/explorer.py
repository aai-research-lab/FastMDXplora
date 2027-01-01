"""Batch orchestration — the single execution path for all runs.

Every FastMDXplora run goes through :class:`BatchExplorer`. There is no
separate "single run" path: a one-system config is simply a batch of
one. This keeps one code path, one config shape (``systems:`` is always
a list), and one mental model.

Output layout adapts to the run count:

  - **One run** → flat, familiar layout written directly to the output
    directory: ``output/setup/``, ``output/simulation/``, etc., with the
    usual ``manifest.json`` and ``resolved_config.yml``. No ``runs/``
    wrapper, no ``batch_manifest.json``.
  - **Many runs** → each run in ``output/runs/<id>/`` (a complete study),
    plus a top-level ``batch_manifest.json`` indexing them all.

Execution modes (``execution:`` block):

  - **sequential** (default) — one run at a time, in process.
  - **parallel** — a process pool of ``workers`` runs at once. Setting
    ``devices: [0, 1, ...]`` pins each worker to a distinct device
    round-robin, one run per GPU, which is the safe default where there is
    more than one card.

    ``workers`` without ``devices`` puts them all on the same GPU. This
    said that was always slower than sequential, and that is not a
    measurement -- it depends entirely on whether one run saturates the
    card, and a modestly sized solvated system on a large modern GPU does
    not. A thirty-window umbrella study of trypsin and benzamidine, three
    at a time on one RTX 4090, ran ten groups of three at about 390 ns/day
    aggregate; the claim above would have had it run one at a time. How
    many fit is a property of the system and the card, so measure it rather
    than take a number from here.

Process-based (not thread-based) parallelism is mandatory: OpenMM
contexts and the GIL don't share across threads. Each run is therefore
dispatched to a subprocess via a module-level worker function.
"""

from __future__ import annotations

import json
import math
import os
import signal as _signal
import time
from contextlib import contextmanager
from concurrent.futures import (
    FIRST_COMPLETED,
    ProcessPoolExecutor,
    wait as wait_for_any,
)
from multiprocessing import get_context
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastmdxplora.batch.sweep import (
    RunSpec,
    expand_runs,
    normalize_sweep,
    normalize_systems,
)
from fastmdxplora.config import load_config_file, validate_config
from fastmdxplora.utils.logging import get_logger
from fastmdxplora.refusals import RunStopped, StudyError
from fastmdxplora.refusals import MissingResultError
from fastmdxplora.refusals import OutputExistsError

if TYPE_CHECKING:
    from fastmdxplora.orchestrator import RunResult

logger = get_logger("batch")


#: How long the terminal may say nothing before it says something. A window of
#: a real study runs for hours, and every worker's output goes to its own log
#: so three of them do not interleave -- which left the terminal silent for the
#: whole run, with no way to tell a study that is working from one that has
#: hung.
HEARTBEAT_SECONDS = 60.0


def _elapsed(seconds: float) -> str:
    """A duration a person can read at a glance."""
    seconds = int(seconds)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    if hours:
        return f"{hours}h{minutes:02d}m"
    return f"{minutes}m{seconds:02d}s"


#: How wide the bar is drawn. Narrow enough to leave room for the counts on
#: an eighty-column terminal.
_BAR_WIDTH = 28


def _progress_line(*, running: int, done: int, queued: int, total: int,
                   seconds: float) -> str:
    """What is happening, for a terminal that would otherwise show nothing.

    A bar rather than a sentence. A study of nine windows on a laptop prints
    one of these a minute for an hour, and sixty lines saying almost the same
    thing bury the ones that matter -- the windows finishing, and anything
    that went wrong. The stage runners already draw a bar for the steps
    inside a run; this is the same thing for the runs inside a study.
    """
    filled = int(round(_BAR_WIDTH * done / total)) if total else 0
    bar = "━" * filled + "─" * (_BAR_WIDTH - filled)
    percent = (100.0 * done / total) if total else 0.0
    return (f"    {bar} {percent:5.1f}%  {done}/{total} done, "
            f"{running} running, {queued} queued  {_elapsed(seconds)}")


def _is_a_terminal() -> bool:
    """Whether stdout is somewhere a redrawn line means anything."""
    import sys

    stream = sys.stdout
    if not hasattr(stream, "isatty"):
        return False
    try:
        return bool(stream.isatty())
    except Exception:  # noqa: BLE001 - a stream that cannot say is not one.
        return False


def _how_far_along(run_dirs) -> str:
    """Step progress for the runs in flight, from what they already write.

    A member of a campaign has no terminal. Its stage bars go to
    `on_step_progress`, which in a worker goes nowhere, and the runner
    deliberately keeps them out of the run log -- a file of the same line at
    one per cent intervals is noise. The consequence was that a campaign
    printed "0/3 done" for hours with no way to tell a healthy run from a
    stalled one, and the only recourse was watching a DCD grow.

    Nothing new is recorded here. `live_status.json` already carries
    `current_step` against `total_planned_steps`, written by the telemetry
    the runner starts by default. This reads it back, so the study's own
    heartbeat can say how far its members have got.

    Returns empty where nothing can be read: telemetry switched off, a run
    that has not written its first status, or a file caught mid-write. A
    heartbeat that fails is worse than a heartbeat that says less.
    """
    parts = []
    for run_id, run_dir in run_dirs:
        # A run being carried on writes its status in the segment it runs
        # now, so the newest is read; the run's own stood still at the step
        # where it stopped for as long as the rest took.
        found = [Path(run_dir) / "simulation" / "live_status.json",
                 *Path(run_dir).glob("segment-*/simulation/live_status.json")]
        try:
            status_path = max((path for path in found if path.is_file()),
                              key=lambda path: path.stat().st_mtime)
        except (ValueError, OSError):
            continue
        try:
            status = json.loads(status_path.read_text())
        except Exception:  # noqa: BLE001 -- absent, partial, or unreadable
            continue
        done = status.get("current_step")
        total = status.get("total_planned_steps")
        if not isinstance(done, int) or not isinstance(total, int) or total <= 0:
            continue
        # The short form of the run id: the axis value is what distinguishes
        # members, and the shared prefix is the same on every one of them.
        label = str(run_id).split("__")[-1]
        parts.append(f"{label} {100.0 * done / total:.0f}%")
    return ("  [" + ", ".join(parts) + "]") if parts else ""


def _clear_progress_line() -> None:
    """Wipe the bar before an event is printed over it.

    A finished window prints its own line, and without this it would land on
    top of a bar that ends with no newline.
    """
    if _is_a_terminal():
        print("\r" + " " * 78 + "\r", end="", flush=True)


def _give_this_worker_its_share(threads: int) -> None:
    """Cap the threads one parallel run may take, in the worker that runs it.

    OpenMM's CPU platform takes every core it can see, and a pool of workers
    each doing that does not divide the machine between them -- it has them
    fight over it. Six runs on eight cores oversubscribe by six times, and
    the study finishes slower than three would have.

    Set in the worker process rather than passed down through the runner,
    because it is a property of being one of several on a machine and not of
    the simulation, and because the libraries below read it once at import.
    """
    import os

    for variable in ("OPENMM_CPU_THREADS", "OMP_NUM_THREADS",
                     "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                     "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ[variable] = str(threads)
    _listen_for_a_stop_in_this_worker()


#: Set while a worker is running a run, so a stop that reaches an idle
#: worker (between runs, waiting for work) is not raised into the pool's
#: own loop, which would break the pool and every run in it.
_running_a_run = False

#: What a run ended by a stop outside production is recorded as, where no
#: phase was running to carry the refusal.
STOPPED_ERROR_TYPE = "Stopped"

#: What a run of a parallel study is recorded as where its worker ended
#: abruptly (killed, out of memory) while it ran: carried on by `fastmdx
#: resume` from its last checkpoint (`BatchExplorer._as_its_records_say`).
WORKER_ENDED = "WorkerEnded"

#: What a run of a study being resumed is recorded as where its resume
#: refused it (`_resume_run`).
RESUME_REFUSED = "ResumeRefused"

#: What a run its study's round stopped or cut is recorded as: not a run's
#: own refusal, and fixed as the round's sentence says (`round_ended`), so
#: no remedy of its own, nor the exit code of an error.
STOPPED_IN_THE_ROUNDS = "StoppedInTheRounds"
CUT_IN_THE_ROUNDS = "CutInTheRounds"


#: What the worker's stop listener calls, bound as it is installed: a
#: listener importing it as it ran could be signalled again inside that
#: import, raise ImportError into the pool's loop and end the worker.
_STOP_HEARD: Any = None


def _listen_for_a_stop_in_this_worker() -> None:
    """Have a stop end this worker's run with a record, not end the worker.

    Without it, SIGTERM or Ctrl-C reaching a worker outside production
    killed it, and a worker dying breaks a ``ProcessPoolExecutor``: every
    run still going lost its result with it. Production has its own
    listener, which ends on a frame (see ``simulation/runner.py``); outside
    it, the phase that was running ends with the retryable refusal
    ``simulation.run.stopped``, and `fastmdx resume` runs that phase again.
    What the listener calls is imported here, so it imports nothing.
    """
    import signal
    import threading

    global _STOP_HEARD

    if threading.current_thread() is not threading.main_thread():  # pragma: no cover
        return
    from fastmdxplora.simulation import runner
    from fastmdxplora.simulation.runner import _a_stop_heard

    _STOP_HEARD = _a_stop_heard
    # Its parent says a stop's lines, once (`runner._say_stop`).
    runner._IN_A_POOL_WORKER = True
    for number in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(number, _stop_this_run)
        except (ValueError, OSError):  # pragma: no cover - a platform without it
            continue


def _stop_this_run(number: int, _frame: Any) -> None:
    """The worker's stop listener; see :func:`_listen_for_a_stop_in_this_worker`."""
    global _STOP_HEARD

    if _STOP_HEARD is None:
        # Called where it was not installed (a test calling it directly).
        from fastmdxplora.simulation.runner import _a_stop_heard as _STOP_HEARD
    heard = _STOP_HEARD(number)
    if heard == "again":
        return
    if heard == "now":
        # Asked twice: stop now, as the signal would have with no listener.
        _signal.signal(number, _signal.SIG_DFL)
        os.kill(os.getpid(), number)
        return
    if not _running_a_run:
        return
    raise RunStopped(_signal.Signals(number).name)


def _without_the_study_rule(options: dict[str, Any]) -> dict[str, Any]:
    """A run's settings without `simulation.stop_when`. The study applies
    its stopping rule across its runs once they finish; a run is one piece
    of it, and a length."""
    options = dict(options)
    simulation = options.get("simulation")
    if isinstance(simulation, dict) and "stop_when" in simulation:
        options["simulation"] = {key: value for key, value in simulation.items()
                                 if key != "stop_when"}
    return options


#: Set while the study's stopping rule extends its runs: each run's
#: extension builds the study's comparison again, and the runs' reports are
#: written again once, after the rule's last round, not after each run.
_extending_in_rounds = False


@contextmanager
def _within_the_rounds():
    """While the stopping rule extends the runs (`_extending_in_rounds`)."""
    global _extending_in_rounds
    was, _extending_in_rounds = _extending_in_rounds, True
    try:
        yield
    finally:
        _extending_in_rounds = was


def _extend_one(run: str, more_ns: float | None, device: str | None,
                total_ns: float | None = None) -> dict[str, Any]:
    """One run extended, by ``more_ns`` or to ``total_ns``, in a worker of
    its own."""
    from fastmdxplora.simulation.resume import extend_study

    with _within_the_rounds():
        return extend_study(run, more_ns=more_ns, device_index=device,
                            **({"total_ns": total_ns} if total_ns is not None else {}))


#: How a run a stopped study did not start begins its message.
NOT_STARTED_BY_A_STOP = "Not started: the study was asked to stop."


def _not_started_by_a_stop(result: Any) -> bool:
    """Whether a run was not started because its study was asked to stop."""
    return (getattr(result, "status", None) == "skipped"
            and str(getattr(result, "message", "") or "").startswith(NOT_STARTED_BY_A_STOP))


def _what_runs_it_again() -> dict[str, Any]:
    """What runs the study again, its setup first, as its records say it
    (`run_again`, `run_again_argv`, `run_again_cwd`), while a budget study
    runs its setup stage and pricing (`runner.run_again_before_its_price`);
    empty otherwise."""
    from fastmdxplora.simulation.runner import (run_again_argv, run_again_before_its_price,
                                                run_again_cwd)

    again = run_again_before_its_price()
    if not again:
        return {}
    return {"run_again": again, "run_again_argv": run_again_argv(),
            "run_again_cwd": run_again_cwd()}


def _begun_here(folder: Path) -> bool:
    """Whether a run of the study has records of its own: begun."""
    return any((Path(folder) / name).exists()
               for name in ("manifest.json", "resolved_config.yml",
                            "simulation/live_status.json"))


def _stopped_at_once_said(now: BaseException, folder: Path, study: Path) -> str:
    """What a run stopped at once says: the two stops it took, and what
    carries it on, from its last checkpoint only where it wrote one (one
    stopped before its first checkpoint was told of a checkpoint it did not
    have)."""
    from fastmdxplora.remedies import _checkpoint_written
    from fastmdxplora.simulation.runner import StopNow

    asked = now.said() if isinstance(now, StopNow) else "Ctrl+C twice"
    try:
        written = bool(_checkpoint_written(Path(folder)))
    except Exception:  # noqa: BLE001 - said without it
        written = False
    if written:
        return (f"Stopped at once when asked ({asked}): `fastmdx resume {study}` carries it "
                "on from its last checkpoint.")
    return (f"Stopped at once when asked ({asked}), before its first checkpoint: "
            f"`fastmdx resume {study}` runs it again.")


def _its_report_cut(result: Any, now: BaseException, study: Path) -> Any:
    """A run whose report, written again after the study's runs ended, a
    stop now cut: said stopped, its report not written, and what writes it."""
    from dataclasses import replace

    from fastmdxplora.simulation.runner import StopNow

    asked = now.said() if isinstance(now, StopNow) else "Ctrl+C twice"
    return replace(result, status="error", error_type=STOPPED_ERROR_TYPE, message=(
        f"Stopped at once when asked ({asked}) as its report was written again: its "
        f"report is not written. `fastmdx resume {study}` writes it."))


def _same_folder(one: Any, other: Any) -> bool:
    """Whether two paths name the same folder."""
    try:
        return Path(one).resolve() == Path(other).resolve()
    except (OSError, TypeError, ValueError):
        return False


def _said_stopped(folder: Path, said: str) -> None:
    """A run's own live records (its pieces' too) left going by a worker a
    stop now ended mid-step, said stopped, with what carries it on: the GUI
    read the run interrupted beside a study said stopped."""
    from fastmdxplora.gui.telemetry import _GOING_STATUSES, TelemetryWriter, read_status

    for project in [folder, *sorted(Path(folder).glob("segment-*"))]:
        try:
            going = str(read_status(project).get("status") or "").lower() in _GOING_STATUSES
            if going:
                TelemetryWriter(project / "simulation").write_status(
                    status="stopped", latest_error=said)
        except Exception:  # noqa: BLE001 - a record, not the stop
            logger.debug("The live record of %s was not said stopped", project,
                         exc_info=True)


def ended_by_a_stop_asked(results: Any) -> bool:
    """Whether a study ended because it was asked to stop (Ctrl+C, SIGTERM,
    the GUI's Stop): a run of it stopped, or was not started for it (one
    asked for as the run before it had ended), and none ended in an error of its
    own (a worker killed, an analysis that failed: that is an error, exit
    1), the same for `fastmdx explore` and `fastmdx resume`."""
    stopped = [run for run in results if _was_stopped(run) or _not_started_by_a_stop(run)]
    erred = [run for run in results if run.status == "error" and not _was_stopped(run)
             and getattr(run, "error_type", None) not in (
                 STOPPED_ERROR_TYPE, STOPPED_IN_THE_ROUNDS, CUT_IN_THE_ROUNDS)]
    return bool(stopped) and not erred


def _was_stopped(result: Any) -> bool:
    """Whether a run ended because it was asked to stop."""
    from fastmdxplora.simulation.runner import STOPPED_CODE

    # A run carried on to the end keeps the record of the stop it came back
    # from; only one that ended stopped counts.
    if getattr(result, "status", None) != "error":
        return False
    if getattr(result, "error_type", None) == STOPPED_ERROR_TYPE:
        return True
    if getattr(result, "error_type", None) == RESUME_REFUSED:
        # A resume that refused ran nothing: the stop its run's records hold
        # is the one it came back from, not one asked of this resume.
        return False
    return any((getattr(phase, "refusal", None) or {}).get("code") == STOPPED_CODE
               for phase in getattr(result, "phases", None) or ())


class _StudyStop:
    """SIGTERM and SIGINT to the parent of a parallel study.

    No further run is started, each run in progress ends where it can be
    carried on, and the study then writes its record and returns. SIGTERM
    is passed on to every worker, since it is sent to one process: a Stop
    pressed in the GUI signals this one alone, and before this the workers
    never heard it. Ctrl-C reaches them from the terminal. A second, later
    one is obeyed at once.
    """

    def __init__(self, pool: Any, folder: Any = None) -> None:
        self.pool = pool
        #: The study, so a stop asked without a signal reaches this one
        #: (`runner.stop_what_listens_here`).
        self.folder = folder
        self.signal: int | None = None
        #: Stopped now: further stops are that one (`_heard`).
        self.now_under_way = False
        self._previous: dict[int, Any] = {}

    @property
    def requested(self) -> bool:
        return self.signal is not None

    def __enter__(self) -> "_StudyStop":
        import signal
        import threading

        from fastmdxplora.simulation.runner import _LISTENING, _listen_afresh

        _LISTENING.append(self)
        if threading.current_thread() is not threading.main_thread():
            return self
        _listen_afresh()
        for number in (signal.SIGTERM, signal.SIGINT):
            try:
                self._previous[number] = signal.signal(number, self._heard)
            except (ValueError, OSError):  # pragma: no cover
                continue
        self._the_stop_asked_before()
        return self

    def _the_stop_asked_before(self) -> None:
        """A stop the study noted before its pool began (`runner._StopInTheStudy`,
        its round's): no run is begun, and it is still the one stop, so a
        Ctrl-C now is it under way and a later second one stop now."""
        import signal
        import time

        from fastmdxplora.simulation import runner

        pending = next((listener for listener in reversed(runner._LISTENING[:-1])
                        if isinstance(listener, runner._StopInTheRounds)
                        and listener.signal is not None), None)
        if pending is None or self.signal is not None:
            return
        self.signal = pending.signal
        if runner._first_stop_at is None:
            runner._first_stop_at = time.monotonic()
            runner._ctrl_c_heard = pending.signal == signal.SIGINT and not pending.asked_here
            runner._first_stop_signal = pending.signal

    def _pass_on(self, number: int, *, now: bool = False) -> None:
        import signal

        if _a_worker_ended(self.pool):
            # Its workers are asked by the pool as it breaks (or as soon as
            # it is woken to see it): a SIGTERM from here as well would be
            # taken as stop now, before the frame. Asked again (``now``),
            # the study ends at once, and its workers are ended first: a
            # worker of a broken pool waits for work for ever.
            if now:
                # By the pool's own process objects, never by a number a
                # worker reaped meanwhile may have handed on.
                for worker in list((getattr(self.pool, "_processes", None) or {}).values()):
                    _kill(worker)
                logger.warning(
                    "Stopping now: the study's workers were ended; `fastmdx resume %s` "
                    "carries its runs on from their last checkpoints.", self.folder or "")
            return
        # Ctrl-C reaches the workers already: a terminal sends it to the
        # whole process group. SIGTERM is sent to one process.
        if number != signal.SIGTERM:
            return
        # Private to the executor, and the only list of its workers there is.
        for pid in list(getattr(self.pool, "_processes", None) or {}):
            try:
                os.kill(int(pid), number)
            except (ProcessLookupError, PermissionError, OSError, ValueError):
                continue

    def _heard(self, number: int, _frame: Any) -> None:
        import signal

        from fastmdxplora.simulation.runner import (CTRL_C_UNDER_WAY, _a_stop_heard,
                                                    stop_grace_seconds, stop_now_said)

        if self.now_under_way:
            # Stopped now already, its workers ending (`_shut_down`) and its
            # runs read from their records: a further stop is that one, and
            # says nothing. Raised again, it left the study before its runs
            # were read, and each was said not started.
            return
        heard = _a_stop_heard(number)
        if heard == "again" or (heard == "first" and self.signal is not None):
            if number == signal.SIGINT:
                logger.warning("%s", CTRL_C_UNDER_WAY)
            return
        ended = _a_worker_ended(self.pool)
        self._pass_on(number, now=heard != "first")
        if heard == "first":
            self.signal = number
            logger.warning(
                "%s received: each run in progress ends where it can be carried "
                "on (in production, at its next frame if that is within %.0f s), "
                "and no further run starts. %s",
                signal.Signals(number).name, stop_grace_seconds(), stop_now_said(number))
            return
        if not ended:
            logger.warning(
                "Stopping now: each run in progress ends at once, and no further run starts; "
                "`fastmdx resume %s` carries the runs on from their last checkpoints.",
                self.folder or "")
        # Listening on, silent, until the pool has ended (`__exit__`).
        self.now_under_way = True
        # Raised whatever the signal, so the study's records say it stopped
        # when asked, by this signal, before it ends (`runner._stop_now`).
        from fastmdxplora.simulation import runner

        now = runner._a_stop_now(number)
        raise now

    def _restore(self) -> None:
        import signal

        for number, previous in self._previous.items():
            try:
                signal.signal(number, previous)
            except (ValueError, OSError, TypeError):  # pragma: no cover
                pass
        self._previous = {}

    def __exit__(self, *_exc: Any) -> bool:
        from fastmdxplora.simulation.runner import _LISTENING, _the_study_heard

        if self in _LISTENING:
            _LISTENING.remove(self)
        self._restore()
        _the_study_heard(self)
        return False

    def ask_here(self) -> str:
        """Asked to stop as a first SIGTERM asks, without a signal to this
        process (its own GUI's Stop): the workers are told, and no further
        run starts."""
        import signal

        from fastmdxplora.simulation.runner import stop_grace_seconds

        if self.signal is not None:
            # Passed on once: a worker takes a second SIGTERM, later than
            # `STOP_REPEAT_SECONDS`, as stop now, and dies without the
            # checkpoint its first was ending at.
            return "Stopping: asked already."
        from fastmdxplora.simulation.runner import _a_stop_asked_here

        _a_stop_asked_here()
        self.signal = signal.SIGTERM
        logger.warning(
            "Stop asked from the GUI: each run in progress ends where it can be carried "
            "on (in production, at its next frame if that is within %.0f s), and no "
            "further run starts.", stop_grace_seconds())
        self._pass_on(signal.SIGTERM)
        return ("Stopping: each run in progress ends where it can be carried on, and no "
                "further run starts.")


#: Seconds past the stop grace (`runner.stop_grace_seconds`) the other
#: workers of a broken pool are given to end before they are killed: time
#: to write the checkpoint at the frame a run stopped on.
BROKEN_POOL_MARGIN_SECONDS = 10.0


def _broken(pool: Any) -> bool:
    """Whether the pool's own thread has found a worker ended abruptly
    (killed, out of memory): set before any of its runs' futures is given
    `BrokenProcessPool`, and only once that thread wakes and looks
    (`_a_worker_ended`)."""
    return bool(getattr(pool, "_broken", False))


def _a_worker_ended(pool: Any) -> bool:
    """Whether a worker of ``pool`` has ended, seen from this thread: its
    sentinel is ready the moment it ends. The pool's own thread sees it only
    once it wakes, and it may not have been watching that worker (CPython's
    reads its workers as it wakes, and a worker started since is missed
    until the next result or wake), so a run handed to the pool meanwhile
    was failed with `BrokenProcessPool`, or, on Python 3.12 and later, left
    the study waiting for ever on a lock that thread holds. Workers end
    only when the pool is shut down, after the study's last run."""
    if _broken(pool):
        return True
    processes = getattr(pool, "_processes", None)
    if not isinstance(processes, dict) or not processes:
        return False
    from multiprocessing.connection import wait

    try:
        sentinels = [worker.sentinel for worker in list(processes.values())]
        return bool(wait(sentinels, timeout=0))
    except (AttributeError, OSError, RuntimeError, ValueError):
        return False


def _wake_the_pool(pool: Any) -> None:
    """The pool's own thread woken, so it reads its workers again and finds
    the one that ended: it then fails that run's future and asks the others
    to stop."""
    if _broken(pool) or getattr(pool, "_shutdown_thread", False):
        # Found already, or shutting down: its thread may be closing what it
        # is woken by (Python 3.12 and earlier take no lock to wake it).
        return
    wakeup = getattr(pool, "_executor_manager_thread_wakeup", None)
    try:
        wakeup.wakeup()
    except Exception:  # noqa: BLE001 - closed meanwhile: nothing left to wake
        pass


def _until_the_pool_has_seen_it(pool: Any, seconds: float = 10.0) -> None:
    """A worker seen ended here: the pool's own thread woken until it has
    found it too (`_broken`), so the other workers are asked to stop before
    the study waits on them."""
    until = time.monotonic() + seconds
    while not _broken(pool) and time.monotonic() < until:
        _wake_the_pool(pool)
        time.sleep(0.05)


class _BreakWatch:
    """A pool watched from its making for a worker that ended. On every
    Python its own thread is woken to see it (`_wake_the_pool`), from here,
    never from a signal's listener: a study waiting on a run's answer (a
    round's extensions) woke it from nowhere else, and the other workers
    were not asked to stop until that answer came, a stop asked meanwhile
    with them. On Python 3.12 and later its other workers are then ended as
    each frees (`_end_the_other_workers`), once, from here or from
    `_shut_down`: a run handed to the pool in the moment a worker ended
    waits on a lock the pool's own thread holds while it waits on those
    workers, and only their end lets it go (it then reads not started)."""

    def __init__(self, pool: Any, stop: Any = None, folder: Any = None) -> None:
        import sys
        import threading

        self.pool, self.stop, self.folder = pool, stop, folder
        self._ending = threading.Lock()
        self._ended = False
        self._done = threading.Event()
        self._ends_them = sys.version_info >= (3, 12)
        threading.Thread(target=self._watch, name="fastmdx-pool-end", daemon=True).start()

    def _watch(self) -> None:
        while not self._done.wait(0.25):
            if _broken(self.pool):
                if self._ends_them:
                    self.end()
                return
            if _a_worker_ended(self.pool):
                _wake_the_pool(self.pool)

    def end(self) -> None:
        with self._ending:
            if self._ended:
                return
            self._ended = True
            _end_the_other_workers(self.pool, stop=self.stop, folder=self.folder)

    def close(self) -> None:
        self._done.set()


def _shut_down(pool: Any, stop: Any = None, folder: Any = None, watch: Any = None) -> None:
    """``pool`` shut down, its workers waited for, also where one of them
    ended abruptly (killed, out of memory) and broke it. Called with the
    study's stop listener (``stop``) still listening, so a stop asked
    meanwhile is heard as anywhere else in the study.

    A broken pool ends its other workers with SIGTERM. On Python 3.12 and
    later that is all it sends before waiting for each to end, and a worker
    takes SIGTERM as a request to stop where its run can be carried on
    (`_listen_for_a_stop_in_this_worker`): an idle one goes on waiting for
    work, so the study waited for ever. There each is ended once it holds
    no run (``folder``'s process records), or once the stop grace and a
    margin have passed (`_end_the_other_workers`), from here or by the
    pool's watch (``watch``, `_BreakWatch`), whichever is first. Python 3.11
    and earlier also send each its end on the pool's queue, and they end
    by themselves: there the watch only wakes the pool."""
    import sys

    if sys.version_info < (3, 12):
        try:
            pool.shutdown(wait=True, cancel_futures=True)
        finally:
            if watch is not None:
                watch.close()
        return
    watch = watch if watch is not None else _BreakWatch(pool, stop, folder)
    try:
        if _a_worker_ended(pool):
            _until_the_pool_has_seen_it(pool)
            watch.end()
        # A worker that ends now, as the pool is shut down, is ended by the
        # watch: the pool's thread holds its lock while it waits on the
        # others, and `shutdown` waits on that lock.
        pool.shutdown(wait=True, cancel_futures=True)
    finally:
        watch.close()


def _holding_a_run(folder: Any, pids: set[int]) -> dict[int, Path | None]:
    """Which of ``pids`` a process record of the study in ``folder`` names
    (`resume._process_records`), with the run each holds: a worker holds its
    run's record while it runs it, and gives it back as the run ends, saved
    or not. A record left by a process that has ended is written over as a
    run takes its hold (`orchestrator._hold_run_process`), so the run's
    worker is named."""
    from fastmdxplora.simulation.resume import _process_records

    held: dict[int, Path | None] = {}
    try:
        records = _process_records(Path(folder))
    except OSError:
        return {pid: None for pid in pids}
    for path in records:
        try:
            pid = json.loads(path.read_text(encoding="utf-8")).get("pid")
        except (OSError, ValueError, AttributeError):
            continue
        if pid in pids:
            # A piece's record is its run's.
            run = path.parent
            held[pid] = run.parent if run.name.startswith("segment-") else run
    return held


def _how_it_ended(run: Path | None) -> str:
    """How the run a freed worker carried stands, as its pages read it:
    ``"done"``, ``"stopped"`` where it can be carried on, or ``"ended"``
    where neither can be read."""
    if run is None:
        return "ended"
    try:
        from fastmdxplora.gui.workspace import study_state

        state = study_state(run)
    except Exception:  # noqa: BLE001 - said without it
        return "ended"
    return {"completed": "done", "stopped": "stopped", "interrupted": "stopped"}.get(
        state, "ended")


def _end_the_other_workers(pool: Any, *, stop: Any = None, folder: Any = None) -> None:
    """The workers of a broken pool still alive, each ended (`_shut_down`):
    with ``folder``, once it holds no run, so a run it was stopping saves at
    its frame first; without, at a stop asked meanwhile (``stop``); else once
    the stop grace and `BROKEN_POOL_MARGIN_SECONDS` have passed; and on any
    other way out of the wait (a KeyboardInterrupt), so none is left behind.
    The warning says what each had done."""
    from multiprocessing.connection import wait

    from fastmdxplora.simulation.runner import stop_grace_seconds

    # Private to the executor, and the only list of its workers there is.
    processes = getattr(pool, "_processes", None)
    if not isinstance(processes, dict):
        logger.warning(
            "A worker of the study ended abruptly, and this Python's pool does not list its "
            "other workers: they cannot be ended from here, and the study may wait on them.")
        return
    allowed = stop_grace_seconds() + BROKEN_POOL_MARGIN_SECONDS
    deadline = time.monotonic() + allowed
    # Each worker's sentinel is ready once it has ended; it is not reaped
    # here, so the pool's own thread waiting on it is left as it was.
    alive = {}
    for worker in list(processes.values()):
        try:
            alive[worker.sentinel] = worker
        except (AttributeError, ValueError):
            continue
    # The worker that ended (and any other already ended) is not waited on.
    try:
        for sentinel in wait(list(alive), timeout=0):
            alive.pop(sentinel, None)
    except (OSError, ValueError):
        pass
    if not alive:
        return
    asked_before = stop is not None and stop.requested
    # What each did: carried no run, ended the run it carried, still held
    # one at the end of the wait, or was ended at a stop with none known.
    carried = (_holding_a_run(folder, {worker.pid for worker in alive.values()})
               if folder is not None else {})
    done: dict[str, int] = {"none": 0, "done": 0, "stopped": 0, "ended": 0, "held": 0,
                            "stop": 0}

    def freed(worker: Any) -> str:
        return _how_it_ended(carried[worker.pid]) if worker.pid in carried else "none"

    try:
        while alive:
            if folder is not None:
                holding = _holding_a_run(folder, {worker.pid for worker in alive.values()})
                for sentinel, worker in list(alive.items()):
                    if worker.pid not in holding:
                        _kill(worker)
                        alive.pop(sentinel)
                        done[freed(worker)] += 1
                if not alive:
                    break
            elif stop is not None and stop.requested and not asked_before:
                # Which holds a run cannot be told here: ended at once.
                done["stop"] += len(alive)
                break
            left = deadline - time.monotonic()
            if left <= 0:
                done["held"] += len(alive)
                break
            for sentinel in wait(list(alive), timeout=min(left, 0.5)):
                worker = alive.pop(sentinel, None)
                if worker is not None:
                    done[freed(worker)] += 1
    finally:
        # However the wait ended: a worker left waiting for work outlives
        # the study, holding the pool's pipe it never reads the end of.
        for worker in alive.values():
            _kill(worker)
    said = []
    if done["none"]:
        said.append(f"{done['none']} carried no run")
    if done["done"]:
        said.append(f"{done['done']} had finished the run it carried")
    if done["stopped"]:
        said.append(f"{done['stopped']} had stopped the run it carried where it can be "
                    "carried on")
    if done["ended"]:
        said.append(f"{done['ended']} had ended the run it carried")
    if done["stop"]:
        said.append(f"{done['stop']} were ended at the stop asked meanwhile")
    if done["held"]:
        said.append(f"{done['held']} still held a run {allowed:.0f} s after being asked to "
                    "stop, and `fastmdx resume` carries that run on from its last checkpoint")
    if said and getattr(stop, "now_under_way", False):
        # Its workers ended by the stop now passed on to them, as asked: no
        # worker ended abruptly.
        logger.warning("Stopped now; of the study's workers still going, %s: each was "
                       "ended.", "; ".join(said))
    elif said:
        logger.warning("A worker of the study ended abruptly; of its other workers, %s: "
                       "each was ended.", "; ".join(said))


def _kill(worker: Any) -> None:
    try:
        worker.kill()
    except (OSError, ValueError, AttributeError):
        pass


def _threads_for_each(n_workers: int) -> int:
    """The cores each worker may use, so together they fill the machine once.

    At least one: a worker with no threads runs nothing, and a study with
    more workers than cores is a scheduling choice rather than an error.
    """
    import os

    cores = os.cpu_count() or 1
    return max(1, cores // max(1, n_workers))


def _the_coordinate_has_a_volume(plan: Any) -> bool:
    """Whether a standard-state correction has anything to correct.

    The correction is about the volume a ligand gives up on binding. Along a
    torsion there is no volume and no concentration, so a number computed
    there would be a category error rather than an inaccuracy.

    The coordinates with a volume are `umbrella.SHELL_COORDINATES`, the same
    list that decides where `pmf.json` carries W(r) beside A(r), so a study
    given a binding free energy is one whose curve is plotted as W(r).
    """
    from fastmdxplora.simulation.umbrella import SHELL_COORDINATES

    return getattr(plan, "collective_variable", None) in SHELL_COORDINATES


def _a_binding_free_energy_belongs_here(payload: dict[str, Any],
                                        plan: Any) -> bool:
    """Whether this study is one the number can honestly be taken from.

    There has to be a curve, and the overlap and sampling gates are what
    decide that: a number integrated over a curve stitched across a gap would
    be the most quotable thing the study produced and the least supported. And
    the coordinate has to be one with a volume.

    A predicate rather than a condition written inline, because it is the rule
    itself and a rule that can only be checked by reading the source around
    the call is a rule two tests broke on the day the call moved.
    """
    return bool(payload.get("pmf")) and _the_coordinate_has_a_volume(plan)


class _WindowsRanOtherwise(StudyError):
    """Windows on disk that ran with settings the config no longer gives."""

    default_code = "config.option.conflicting"


def _a_finite_number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _the_binding_s_interval(binding: dict[str, Any]) -> list[str]:
    """The binding free energy's interval as the console says it, with its
    level, or why there is none (`delta_g_no_interval`).

    A record from before the interval was t's (no `delta_g_confidence_level`)
    says neither: its `delta_g_confidence_kjmol` was the resamples'
    percentiles, which held the answer too seldom to be called 95%. An
    interval whose error is a floor (`delta_g_uncertainty_is_a_floor`) is
    said as at least that wide.
    """
    level = binding.get("delta_g_confidence_level")
    if not _a_finite_number(level):
        return []
    interval = binding.get("delta_g_confidence_kjmol")
    if (isinstance(interval, (list, tuple)) and len(interval) == 2
            and all(_a_finite_number(bound) for bound in interval)):
        from fastmdxplora.simulation.binding import FLOOR_SAID

        label = f"{level:.0%} interval:"
        return [f"{label:<16}{interval[0]:.1f} to {interval[1]:.1f} kJ/mol"
                + (f" {FLOOR_SAID}" if binding.get(
                    "delta_g_uncertainty_is_a_floor") is True else "")]
    reason = str(binding.get("delta_g_no_interval") or "").strip()
    if not reason:
        return []
    reason = reason.removeprefix("There is no interval: ")
    return [f"No interval:    {reason[:1].upper()}{reason[1:]}"]


def _what_the_binding_says(binding: "dict[str, Any] | None") -> list[str]:
    """The binding free energy as the console says it, with its warnings.

    It was written to `pmf.json` and said nowhere, so the number a study of
    this kind exists for, or the reason it was withheld, had to be looked for.
    """
    if not isinstance(binding, dict):
        return []
    lines = []
    value = binding.get("delta_g_kjmol")
    if value is not None:
        error = binding.get("delta_g_standard_error_kjmol")
        spread = f" +/- {error:.1f}" if _a_finite_number(error) else ""
        lines.append(f"Binding:        {value:.1f}{spread} kJ/mol "
                     "(standard state, 1 M)")
        lines.extend(_the_binding_s_interval(binding))
    elif binding.get("refused"):
        from fastmdxplora.simulation.binding import the_kt_refusal

        # A kT refusal whole: what it means at 1 M and, near kT, that it is
        # marginal. Its first sentence alone read the same for a free
        # particle and for a well 0.04 kJ/mol short of kT.
        refused = str(binding["refused"])
        lines.append("Binding:        not reported -- "
                     + (refused if the_kt_refusal(binding)
                        else refused.split(". ")[0].rstrip(".") + "."))
    from fastmdxplora.simulation.binding import (
        BULK_RESIDUAL_KJMOL, the_depth_s_verdict)

    # Said once: where the interval's line says no bootstrap was run, the
    # tail's warning does not say it again.
    said_no_bootstrap = any("bootstrap_resamples: 0" in line for line in lines)

    if value is not None and the_depth_s_verdict(binding):
        lines.append(f"Warning:        {the_depth_s_verdict(binding)}")

    if value is not None and binding.get("bulk_judged_by") == (
            f"{BULK_RESIDUAL_KJMOL} kJ/mol alone"):
        lines.append(
            f"Warning:        The tail was judged against "
            f"{BULK_RESIDUAL_KJMOL} kJ/mol alone and its tilt was not "
            "judged" + (": the study ran no bootstrap "
                        "(bootstrap_resamples: 0)."
                        if "bootstrap_resamples: 0" in str(
                            binding.get("bulk_judged") or "")
                        and not said_no_bootstrap else "."))
    given = binding.get("delta_g_resamples")
    missing = binding.get("delta_g_resamples_without_a_number")
    if (value is not None and isinstance(given, int) and isinstance(missing, int)
            and given + missing and missing > 0.1 * (given + missing)):
        # The interval is made of the resamples that gave a number, and
        # those that did not are not a random few: said, so a narrow error
        # from half a bootstrap is not read as a whole one.
        lines.append(
            f"Warning:        {missing} of {given + missing} resamples gave no "
            f"binding free energy; its error is from the other {given}.")
    for warning in (binding.get("reference") or {}).get("warnings") or []:
        lines.append(f"Warning:        {warning}")
    return lines


def _finite_or_null(value: Any) -> Any:
    """`value` with every NaN or infinite float replaced by None, through
    dicts, lists and tuples, so that it can be written as strict JSON."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: _finite_or_null(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite_or_null(item) for item in value]
    return value


def _the_system_named(named: Any) -> Path | None:
    """Where `simulation.setup_from` names a prepared system: the folder as
    given where it, its `setup/` or its `shared_setup/setup/` holds one, or,
    for a study that named another's in its turn, the system it simulated."""
    from fastmdxplora.simulation.pipeline import (
        the_system_a_study_simulated,
        where_a_prepared_system_sits,
    )

    where = Path(str(named)).expanduser()
    if _a_prepared_system_is_there(where_a_prepared_system_sits(where)):
        # As it was named: the simulation phase looks inside it itself.
        return where
    try:
        found = the_system_a_study_simulated(where)
    except (StudyError, OSError, ValueError):
        return None
    return found if found is not None and _a_prepared_system_is_there(found) else None


def _a_prepared_system_is_there(setup_dir: Path) -> bool:
    """Whether the three files a simulation starts from are on disk.

    Asked through the simulation phase's own check, so what counts as
    prepared is decided in one place. Its answer is a tuple of paths, and an
    empty answer is a tuple of Nones -- which is truthy, so it is the first
    element that has to be read.
    """
    from fastmdxplora.simulation.pipeline import _setup_outputs_present

    return _setup_outputs_present(setup_dir)[0] is not None


def _first_error_phase_message(phases: list[Any]) -> str:
    for phase in phases:
        if getattr(phase, "status", None) == "error":
            return getattr(phase, "message", "") or f"Phase '{phase.name}' failed."
    return ""


#: Umbrella's own settings, which the collective-variable layer does not take.
_UMBRELLA_ONLY = frozenset({
    "centres", "centers", "centre", "from", "to", "n_windows",
    "force_constant", "minimum_overlap", "minimum_samples",
    "bootstrap_resamples",
    # The wall on the angle is umbrella's own: the coordinate layer biases a
    # distance and knows nothing about the cone around it.
    "cone",
    "index",
})


def _resolve_umbrella_selections(spec: dict[str, Any], topology: Any) -> None:
    """Resolve an umbrella block's coordinate, and check its windows.

    Two checks, because they catch different things. `plan_windows` reads the
    positions and the force constant. The selections go through the shared
    collective-variable layer, which is where a selection matching no atoms
    is caught -- and that layer belongs to metadynamics, so it asks for a
    `sigma` an umbrella study has no use for. Steered MD had the same problem
    and answered it by supplying one and ignoring it; the same answer serves
    here rather than a second copy of the resolver.
    """
    from fastmdxplora.simulation.metadynamics import plan_from_config
    from fastmdxplora.simulation.umbrella import plan_windows

    # The windows, only where the study's own spec is still intact. By the
    # time this runs the block has been expanded: each window carries the
    # single `centre` it sits at, and `from`, `to` and `n_windows` are gone.
    # Asking the study's planner to validate a window's spec reported `from`
    # as missing from a config that had it -- a refusal for the absence of a
    # key that expansion had consumed on purpose.
    if any(key in spec for key in ("centres", "centers", "from", "n_windows")):
        plan_windows(spec)

    coordinate = {k: v for k, v in spec.items() if k not in _UMBRELLA_ONLY}
    coordinate.setdefault("sigma", 0.05)
    coordinate.setdefault("unbounded", True)
    plan_from_config(coordinate, topology)


def _check_selections_against(prepared: Path, spec: dict[str, Any]) -> None:
    """Resolve a biasing block's selections before any window is launched.

    A selection is checked when a window starts, which is after the shared
    system has been built and a run submitted. `resid 3 and name CA` on a
    tripeptide -- MDTraj counts residues from zero, so there is no resid 3 --
    cost a full preparation and a failed run to discover, and in a parallel
    study it failed three windows at once. The topology is on disk by then
    and the selections are in the config, so nothing about it needed a
    simulation to find out.

    Silent where it cannot tell: a selection this cannot resolve is not
    thereby wrong, and refusing on that basis would be worse than the wait.
    """
    # Each method's own planner, not one for both. `plan_from_config` is
    # metadynamics', and it requires `sigma` -- the width of a hill. An
    # umbrella study has no hills and no sigma, so checking one through that
    # planner refused a valid config for lacking a setting the method does
    # not have. The selection-resolving code is shared between the methods;
    # the validation around it is not.
    planners = []
    if isinstance(spec.get("umbrella"), dict):
        umbrella = dict(spec["umbrella"])
        planners.append(
            lambda: _resolve_umbrella_selections(umbrella, _mdtop()))
    if isinstance(spec.get("metadynamics"), dict):
        from fastmdxplora.simulation.metadynamics import plan_from_config

        metadynamics = dict(spec["metadynamics"])
        planners.append(lambda: plan_from_config(metadynamics, _mdtop()))
    if isinstance(spec.get("steered"), dict):
        from fastmdxplora.simulation.steered import plan_steered

        steered = dict(spec["steered"])
        planners.append(lambda: plan_steered(steered, _mdtop()))
    if not planners:
        return
    topology = prepared / "topology.pdb"
    if not topology.is_file():
        return

    def _mdtop():
        import mdtraj as md

        return md.load(str(topology)).topology

    try:
        for planner in planners:
            planner()
    except ValueError as exc:
        raise StudyError(
            f"{exc}\n\nFound before any window ran, by resolving the "
            "selection against the prepared system. Nothing has been "
            "simulated."
        , code="simulation.cv.selection_empty") from exc
    except Exception:  # noqa: BLE001 - anything else is not a verdict
        # Could not resolve it here, which is not the same as it being wrong.
        return


def _what_would_fix_it(study: Any, *, leave_out: Any = (), said: str = "") -> list[str]:
    """What would fix each thing that stopped the study, and its price, as
    the console says it. Nothing where nothing stopped it. ``leave_out``:
    runs, by name, whose remedies are not said. ``said``: a refusal just
    printed; a remedy that only repeats it is not printed after it."""
    try:
        from fastmdxplora.remedies import remedies_of

        found = remedies_of(study)
    except Exception:  # noqa: BLE001 - advice, never the study's outcome
        logger.debug("What would fix the study could not be read", exc_info=True)
        return []
    left = set(leave_out or ())
    found = [remedy for remedy in found or []
             if not (remedy.where in left or (remedy.covers and set(remedy.covers) <= left))]
    if said:
        from fastmdxplora.remedies import NOT_CARRIED_ON

        found = [remedy for remedy in found
                 if not (remedy.fix.startswith(NOT_CARRIED_ON)
                         and remedy.fix[len(NOT_CARRIED_ON):].rstrip(".") in said)]
    if not found:
        return []
    lines = ["What would fix it:"]
    for remedy in found:
        lines.extend("  " + line for line in remedy.as_lines())
    return lines


def _why_it_failed(result: Any) -> str:
    """The reason a run stopped, ready to print.

    The message was written into the manifest and never to the screen, so a
    study that stopped said only which run had failed. Three separate causes
    -- a selection matching no atoms, a box collapsing under NPT, a directory
    already holding output -- each looked identical from the terminal, and
    each needed the manifest opened to tell apart. A run's own log has the
    detail; the reason it stopped belongs where the reader is looking.
    """
    message = str(getattr(result, "message", "") or "").strip()
    if not message:
        return "No reason was recorded. The run's own log may say more."
    return message


#: How a window of a study only prepared is said: skipped, its preparing
#: done once for every window. Read by the Agent's summary as completed.
PREPARED_ONCE = "Prepared once"


def _skipped_run_result(spec: RunSpec, run_out: Path, message: str) -> "RunResult":
    from fastmdxplora.orchestrator import RunResult

    return RunResult(
        run_id=spec.run_id,
        system=spec.system,
        status="skipped",
        output_dir=run_out,
        sweep_values=spec.sweep_values,
        phases=[],
        message=message,
    )


# ---------------------------------------------------------------------------
# Module-level worker (must be top-level so ProcessPoolExecutor can pickle it)
# ---------------------------------------------------------------------------
@contextmanager
def _nothing_to_silence():
    """A context manager that lets the output through."""
    yield


#: What a study is cleared of to be run again, and the record it then has,
#: saved in its folder until that is done.
CLEARING = ".fastmdxplora-clearing.json"
#: The system an umbrella study's windows share, and the pull and the starts
#: taken from it: of another system once its setup is another.
SHARED = ("shared_setup", "seed_pull", "seeds")
#: Those of before, until the study is no longer refused.
SHARED_BEFORE = ".fastmdxplora-shared-before"


def _to_be_cleared(study: Path) -> dict[str, Any] | None:
    """What `CLEARING` says, None where nothing is to be cleared."""
    try:
        return json.loads((Path(study) / CLEARING).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def refuse_while_part_cleared(study: Path, planned: list[str], *, windows: bool = False) -> None:
    """Refuse to run a study stopped as it was cleared to be run again from a
    later phase than it is cleared from, to extend it (no phase), or to run
    some of its windows: what is not cleared yet, read as this study's, was
    recorded at the settings of before, and then simulated at them."""
    from fastmdxplora.replaced import ORDER

    asked = _to_be_cleared(study)
    if asked is None or (planned and not windows and min(map(ORDER.index, planned))
                         <= min(map(ORDER.index, asked["plan"] or ["setup"]))):
        return
    raise OutputExistsError(
        f"{study} was stopped as its earlier results were being cleared, to be "
        f"run again, and some are still there. Run `fastmdx resume {study}` "
        "first: it clears the rest and runs the study.", code="environment.path.exists")


def clear_the_runs(study: Path) -> None:
    """Clear a study run again as `CLEARING` says, and drop that: its runs
    and what its windows shared, or a study of one run's own phases.

    Called again as a study is resumed: stopped among its runs, it held some
    at the settings of before, taken as done."""
    from fastmdxplora.config.recorded import RECORDED
    from fastmdxplora.orchestrator import _put_in_place
    from fastmdxplora.replaced import make_way, remove
    from fastmdxplora.simulation.resume import _still_running

    asked = _to_be_cleared(study)
    if asked is None:
        return
    _put_in_place(Path(study) / RECORDED, asked["record"])
    for name in (SHARED_BEFORE, *(SHARED if asked.get("shared") else ())):
        remove(Path(study) / name)
    if "runs" not in asked:
        make_way(Path(study), asked["plan"], keep=asked["keep"], say=logger.info)
    for one in asked.get("runs", ()):
        run = Path(study) / "runs" / one["run"]
        # One still running is refused as it starts, with nothing moved.
        if run.is_dir() and not _still_running(run):
            _ask_the_run_again(run, one["options"], one["plan"])
            make_way(run, one["plan"], keep=asked["keep"],
                     say=lambda said, name=one["run"]: logger.info("%s: %s", name, said))
    (Path(study) / CLEARING).unlink()


def _ask_the_run_again(run: Path, options: dict[str, Any], plan: list[str]) -> None:
    """Make a cleared run's own record ask what the study now does, which a
    study stopped before it reaches the run is carried on from: left as it
    was, the run was simulated at the settings of before. With its setup
    kept, that is still as the record says."""
    import yaml

    from fastmdxplora.config.recorded import RECORDED
    from fastmdxplora.config.schema import PHASE_SCHEMAS
    from fastmdxplora.orchestrator import _put_in_place

    file = run / RECORDED
    if "setup" in plan or not (run / "setup").is_dir():
        file.unlink(missing_ok=True)
        return
    try:
        text = file.read_text(encoding="utf-8")
        record = yaml.safe_load(text)
    except (OSError, ValueError, yaml.YAMLError):
        return
    if not isinstance(record, dict):
        return
    for phase in plan:
        record[phase] = {**PHASE_SCHEMAS[phase].defaults(), **(options.get(phase) or {})}
    # Not its setup, which it keeps: named here, a resume prepared it again,
    # another box of water than the study's other analyses knew.
    record["include_phase"] = list(plan)
    record.pop("exclude_phase", None)
    if isinstance(record.get("decisions"), dict):
        record["decisions"] = {name: why for name, why in record["decisions"].items()
                               if str(name).partition(".")[0] not in plan}
    header = "".join(line for line in text.splitlines(keepends=True) if line.startswith("#"))
    _put_in_place(file, header + yaml.safe_dump(record, sort_keys=False))


def _resume_run(spec_dict: dict[str, Any], run_out: str,
                device_override: str | None, *, quiet: bool,
                quiet_banner: Any) -> "RunResult":
    """One run of a study being resumed, carried on from where it stopped."""
    import os as _os

    from fastmdxplora.orchestrator import RunResult, _phases_recorded_in
    from fastmdxplora.simulation.resume import resume_study

    try:
        with quiet_banner(_os.path.join(run_out, "run.log")) if quiet \
                else _nothing_to_silence():
            answer = resume_study(run_out, device_index=device_override)
    except KeyboardInterrupt as stopped:
        # Ctrl+C outside the run's production (its piece's join), or a stop
        # now: a stop asked, as one in production is, never a traceback.
        from fastmdxplora.simulation.runner import StopNow

        said = (f"at once when asked ({stopped.said()})" if isinstance(stopped, StopNow)
                else "when asked (Ctrl+C)")
        answer = {"ok": False, "stopped": True,
                  "error": f"Stopped {said} as it was carried on."}
    except (Exception, RunStopped) as exc:  # noqa: BLE001 -- isolate per-run failures
        from fastmdxplora.refusals import refusal_of
        from fastmdxplora.simulation.runner import STOPPED_CODE

        if isinstance(exc, RunStopped):
            exc = exc.as_error()
        answer = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                  "stopped": refusal_of(exc).code == STOPPED_CODE}
    ok = bool(answer.get("ok"))
    return RunResult(
        run_id=spec_dict["run_id"],
        system=spec_dict["system"],
        status="ok" if ok else "error",
        output_dir=Path(run_out),
        sweep_values=spec_dict["sweep_values"],
        phases=_phases_recorded_in(Path(run_out)),
        message=(answer.get("detail") or f"resumed: {answer.get('did')}") if ok
        else str(answer.get("error") or "it could not be resumed"),
        error_type=None if ok else (STOPPED_ERROR_TYPE if answer.get("stopped")
                                    else RESUME_REFUSED),
    )


def _not_begun_as_recorded(options: dict[str, Any], run_out: str,
                           include: list[str] | None,
                           exclude: list[str] | None) -> str | None:
    """Why a run of a resumed study that never began is not run: a biased
    value or an analysis setting this release refuses, its own, a sweep's or
    the study's. None where no phase it runs would use one."""
    import copy

    from fastmdxplora.config.before_run import phases_planned
    from fastmdxplora.config.loader import ConfigError
    from fastmdxplora.config.recorded import drop_what_no_run_used

    planned = phases_planned({"include_phase": include, "exclude_phase": exclude})
    try:
        drop_what_no_run_used({phase: copy.deepcopy(options.get(phase))
                               for phase in ("simulation", "analysis")},
                              Path(run_out).parent.parent, quietly=True,
                              carrying_on="simulation" in planned,
                              analysing="analysis" in planned)
    except ConfigError as exc:
        return str(exc)
    return None


def _execute_run(
    spec_dict: dict[str, Any],
    run_out: str,
    include: list[str] | None,
    exclude: list[str] | None,
    verbose: bool,
    device_override: str | None,
    quiet: bool = True,
    force: bool = False,
    resume: bool = False,
    keep_previous: bool = False,
) -> "RunResult":
    """Run one study and return a RunResult. Safe to call in a subprocess.

    With ``resume``, a run that started before is carried on by
    :func:`~fastmdxplora.simulation.resume.resume_study` rather than run
    again, and one that never started is run as it would have been.

    Takes plain dicts/strings (picklable) rather than RunSpec objects so it
    works cleanly across the process boundary. Returns a RunResult, which
    is a dataclass and pickles back cleanly.
    """
    # Spawned workers (Windows uses 'spawn') do not pass through the CLI
    # entry point, so their stdout/stderr are not reconfigured to UTF-8 and
    # default to the platform codec (cp1252 on Windows). The presenter prints
    # non-ASCII status glyphs (✓, ▸, box-drawing), which then raise
    # UnicodeEncodeError and fail the run. Reconfigure here, as main() does.
    import sys as _sys

    for _stream in (_sys.stdout, _sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass

    # Several workers share one terminal, so none of them should print a
    # banner to it. Three copies of the wordmark arriving a character at a
    # time is not three runs starting -- it is one unreadable screen. Each
    # run writes its own log file, and the batch prints the progress that
    # belongs to the whole study.
    # Restored when the run ends, because this function is called in-process
    # by the tests as well as in a subprocess by a real run, and a worker
    # that leaves a global changed poisons everything after it.
    import os as _os
    import sys as _sys

    class _QuietBanner:
        """Keep a worker's output out of the shared terminal.

        Two sources. FastMDXplora's obeys an environment variable. PLUMED's comes from
        C++ and writes to the file descriptor directly, so redirecting
        Python's ``sys.stdout`` does not reach it -- the same lesson as a
        Markdown renderer that printed its installation guide from a dynamic
        loader. The descriptor itself has to move.

        It moves to the run's own log, so nothing is lost: a worker's output
        belongs beside its results rather than mixed with two others'.
        """

        def __init__(self, log_path):
            self.log_path = log_path

        def __enter__(self):
            self.previous = _os.environ.get("FASTMDX_LOG_STYLE")
            _os.environ["FASTMDX_LOG_STYLE"] = "plain"
            # The presenter reads the style once, when it is made. One made
            # while the run goes is quiet and is set aside when it ends, and
            # the one from before comes back: a presenter first made inside a
            # batch run in process said nothing for everything after it.
            from fastmdxplora.utils import presenter as _presenter

            self.presenter = _presenter._PRESENTER
            _presenter._PRESENTER = None

            self.saved = None
            try:
                _os.makedirs(_os.path.dirname(self.log_path), exist_ok=True)
                self.sink = open(self.log_path, "a", encoding="utf-8")
                self.saved = (_os.dup(1), _os.dup(2))
                _os.dup2(self.sink.fileno(), 1)
                _os.dup2(self.sink.fileno(), 2)
            except OSError:
                # A worker that cannot redirect should still run.
                self.saved = None
            # A stop's lines are said on the terminal too, where the person
            # who asked reads (`runner._say_stop`).
            from fastmdxplora.simulation import runner as _runner

            with _runner._TERMINAL_LOCK:
                self.terminal_before = _runner._TERMINAL_FD
                if self.saved is not None:
                    _runner._TERMINAL_FD = self.saved[0]
            return self

        def __exit__(self, *_exc):
            from fastmdxplora.simulation import runner as _runner

            # Given back before its descriptors are closed, under the lock a
            # stop's line is said under (`runner._say_stop`).
            with _runner._TERMINAL_LOCK:
                _runner._TERMINAL_FD = self.terminal_before
            if self.saved is not None:
                # Flush while the descriptors are still moved. PLUMED's
                # writes sit in the C runtime's buffer until something
                # empties it, and whatever is still there when the
                # descriptors go back lands in the shared terminal -- the
                # leak this guard exists to prevent, arriving late. The
                # trajectory loader learned the same thing from MDTraj's
                # plugin messages on macOS.
                from fastmdxplora.utils.native_output import _LIBC

                for stream in (_sys.stdout, _sys.stderr):
                    try:
                        stream.flush()
                    except (ValueError, OSError):
                        pass
                if _LIBC is not None:
                    try:
                        _LIBC.fflush(None)  # fflush(NULL): every open stream
                    except OSError:
                        pass

                out, err = self.saved
                _os.dup2(out, 1)
                _os.dup2(err, 2)
                _os.close(out)
                _os.close(err)
                self.sink.close()
            if self.previous is None:
                _os.environ.pop("FASTMDX_LOG_STYLE", None)
            else:
                _os.environ["FASTMDX_LOG_STYLE"] = self.previous
            from fastmdxplora.utils import presenter as _presenter

            _presenter._PRESENTER = self.presenter
            return False

    # Imported here so the subprocess sets up its own logging/imports.
    from fastmdxplora import FastMDXplora
    from fastmdxplora.orchestrator import RunResult

    options = _without_the_study_rule(spec_dict["options"])
    # Round-robin GPU pinning: stamp this worker's device onto the run.
    if device_override is not None:
        sim = dict(options.get("simulation", {}))
        sim["device_index"] = device_override
        options["simulation"] = sim

    # A stop reaching a worker from here on ends this run with a record.
    global _running_a_run
    from fastmdxplora.simulation.runner import _listen_afresh

    _listen_afresh()
    _running_a_run = True
    if resume and (Path(run_out) / "resolved_config.yml").is_file():
        try:
            return _resume_run(spec_dict, run_out, device_override, quiet=quiet,
                               quiet_banner=_QuietBanner)
        finally:
            _running_a_run = False
    if resume:
        # Never started: whatever a killed parent left in its folder (the
        # folder itself, at most) is not a result to protect.
        force = True
        said = _not_begun_as_recorded(options, run_out, include, exclude)
        if said is not None:
            _running_a_run = False
            return RunResult(
                run_id=spec_dict["run_id"], system=spec_dict["system"], status="error",
                output_dir=Path(run_out), sweep_values=spec_dict["sweep_values"],
                phases=[], message=said, error_type=RESUME_REFUSED)

    try:
        # Redirected only where output would collide. The guard exists so
        # three parallel workers do not interleave three PLUMED banners into
        # one unreadable screen; with a single run there is nothing to
        # interleave with, and redirecting it left a config-driven study of
        # one system printing a line and then nothing for half an hour.
        with _QuietBanner(_os.path.join(run_out, "run.log")) if quiet \
                else _nothing_to_silence():
            fmdx = FastMDXplora(
                system=spec_dict["system"],
                output_dir=run_out,
                options=options,
                study_options=spec_dict.get("study") or None,
                verbose=verbose,
                _system_id=spec_dict.get("system_id") or None,
                # Validated as the study it was expanded from, before the
                # expansion; a run's settings are that study's, not a person's.
                _expanded_from_a_validated_study=True,
            )
            fmdx._is_a_run_whole = True
            # A single-system explore() returns a one-element list of
            # RunResult; take its phases and re-stamp the run's identity.
            inner = fmdx.explore(
                include_phase=include, exclude_phase=exclude, report=True,
                force=force, **({"keep_previous": True} if keep_previous else {}),
            )
        phases = inner[0].phases if inner else []
        status = "error" if any(p.status == "error" for p in phases) else "ok"
        message = _first_error_phase_message(phases) if status == "error" else ""
        return RunResult(
            run_id=spec_dict["run_id"],
            system=spec_dict["system"],
            status=status,
            output_dir=Path(run_out),
            sweep_values=spec_dict["sweep_values"],
            phases=phases,
            message=message,
            error_type="PhaseError" if status == "error" else None,
        )
    except (Exception, RunStopped) as exc:  # noqa: BLE001 -- isolate per-run failures
        from fastmdxplora.refusals import refusal_of
        from fastmdxplora.simulation.runner import STOPPED_CODE

        if isinstance(exc, RunStopped):
            exc = exc.as_error()
        stopped = refusal_of(exc).code == STOPPED_CODE
        return RunResult(
            run_id=spec_dict["run_id"],
            system=spec_dict["system"],
            status="error",
            output_dir=Path(run_out),
            sweep_values=spec_dict["sweep_values"],
            phases=[],
            message=f"{type(exc).__name__}: {exc}",
            error_type=STOPPED_ERROR_TYPE if stopped else type(exc).__name__,
        )
    finally:
        _running_a_run = False


def _not_submitted(after: str, *, umbrella: bool) -> str:
    """Why a run was not started.

    Umbrella windows are one measurement, so a failure ends the study rather
    than costing it a data point -- and saying so is the difference between a
    reader thinking something crashed and knowing the rest was not attempted
    on purpose.
    """
    if umbrella:
        return (
            f"Not submitted: window '{after}' failed, and a free energy needs "
            "every window -- the rest would be hours spent on runs that get "
            "thrown away."
        )
    return (
        f"Not submitted because continue_on_error=False stopped after failed "
        f"run '{after}'."
    )


# The dashboard matches this to explain the commonest failure a run has.
# A constant rather than a literal on both sides: a reworded message would
# otherwise stop being recognised with nothing failing anywhere.
ALREADY_HOLD_RESULTS = "These output directories already hold results:"


def campaign_of(run: Path) -> Path | None:
    """The study of several runs ``run`` (``<study>/runs/<run>``) is one of,
    or None: the one reading of "a run of a study". Its record of runs
    (`batch_manifest.json`) names it, or its record of rounds
    (`stopping.json`) does; a record of runs linked out of the study, and so
    not read, or naming no run yet, leaves it a run of the study by its place.
    A study of its own saved in a folder named ``runs`` is no run. Read in a
    hold of its own, the study's two records
    only, never through a link, so a reader held to the run (Problems) has
    nothing refused for it."""
    import json

    from fastmdxplora import record_access
    from fastmdxplora.refusals import OutsideWorkspace

    run = Path(run)
    if run.parent.name != "runs":
        return None
    study = run.parent.parent
    try:
        held = study.resolve()
    except OSError:
        return None
    names = ("batch_manifest.json", "stopping.json")

    def admitted(path: Path) -> bool:
        return path.parent == held and path.name in names

    def named_in(name: str, key_of: tuple[str, ...]) -> bool | None:
        try:
            record = json.loads(record_access.read_text(held / name, encoding="utf-8"))
        except OutsideWorkspace:
            return True
        except (OSError, ValueError):
            return None
        if not isinstance(record, dict):
            return None
        found = set()
        for key in key_of:
            entries = record.get(key)
            for entry in entries if isinstance(entries, list) else []:
                found.add(str(entry.get("run_id")) if isinstance(entry, dict) else str(entry))
        if not found:
            # A record of runs naming none yet: a run of it by its place.
            return True if name == "batch_manifest.json" else None
        return run.name in found

    try:
        with record_access.confined_records(held, admitted):
            said = named_in("batch_manifest.json", ("planned", "runs"))
            if not said:
                said = named_in("stopping.json", ("runs",)) or said
    except OSError:
        return None
    return study if said else None


def reported_before_the_shared_start(run: Path) -> bool:
    """Whether a run's report was written from a start its replicas share
    other than the one its records now hold: each record's
    ``start_shared_with_replicas`` against the one the report saved that it
    read (`report.document.RECORDS_READ`). A report that saved none is read
    as from no shared start. Decided by content: a record rewritten in the
    same second as the report was not newer by the clock of a filesystem
    that stamps whole seconds."""
    from fastmdxplora import record_access
    from fastmdxplora.report.document import RECORDS_READ

    run = Path(run)
    if not record_access.is_file(run / "report" / "report.md"):
        return False
    try:
        read = json.loads(record_access.read_text(run / "report" / RECORDS_READ))
    except (OSError, ValueError):
        read = {}
    starts = read.get("start_shared_with_replicas") if isinstance(read, dict) else None
    starts = starts if isinstance(starts, dict) else {}
    for path in sorted(record_access.glob(run, "analysis/*/options.json")):
        try:
            document = json.loads(record_access.read_text(path))
        except (OSError, ValueError):
            continue
        findings = document.get("findings") if isinstance(document, dict) else None
        mean = findings.get("mean") if isinstance(findings, dict) else None
        if not isinstance(mean, dict):
            continue
        if mean.get("start_shared_with_replicas") != starts.get(path.parent.name):
            return True
    return False


def write_the_reports_again(study: Path) -> list[Path]:
    """Each run's report written again where its records now hold another
    start shared with its replicas than the one it was written from
    (:func:`reported_before_the_shared_start`). The runs are the study's
    own, from its manifest (`aggregate.finished_members`); a run folder
    linked in from outside the study is not written into, and a run with
    no report is left without one. Not while the stopping rule extends the
    runs: once, after its last round. Returns the runs written again."""
    if _extending_in_rounds:
        return []
    from fastmdxplora.batch.aggregate import finished_members

    root = Path(study)
    try:
        members, _, _ = finished_members(root)
    except (OSError, ValueError):
        return []
    inside = root.resolve()
    written = []
    for _, run in members:
        if not reported_before_the_shared_start(run):
            continue
        if not run.resolve().is_relative_to(inside):
            logger.warning("The report of %s was not written again: its folder is outside "
                           "the study.", run.name)
            continue
        print(f"The report of {run.name}, written again from its records "
              "as the shared start left them.")
        BatchExplorer._report_again(run)
        written.append(run)
    return written


def _json_or_none(path: Path) -> Any:
    """A JSON record as written, or None where it cannot be read."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _only_the_report_recorded(path: Path, before: Any) -> None:
    """A run's manifest after its report was written again: every phase but
    the report as it was before (a run given `setup_from` was recorded as
    set up again, at the time of the report, and placed so on the study's
    timeline), and the report marked written again (``written_again``), so
    the timeline places the study's last round before it."""
    after = _json_or_none(path)
    if not isinstance(after, dict) or not isinstance(after.get("phases"), list):
        return
    earlier = before.get("phases") if isinstance(before, dict) else None
    earlier = {str(p.get("name")): p for p in earlier or [] if isinstance(p, dict)}
    phases = []
    for record in after["phases"]:
        name = str(record.get("name")) if isinstance(record, dict) else ""
        if name == "report":
            if record != earlier.get("report"):
                record = {**record, "written_again": True}
            phases.append(record)
        elif name in earlier:
            phases.append(earlier[name])
    if phases == after["phases"]:
        return
    after["phases"] = phases
    try:
        Path(path).write_text(json.dumps(after, indent=2), encoding="utf-8")
    except OSError as exc:
        logger.warning("The manifest of %s was not written: %s", Path(path).parent.name, exc)


def _put_in_place_bytes(path: Path, data: bytes) -> None:
    """``data`` written whole to ``path`` (`orchestrator._put_in_place`): a
    stop now as it was written left a run's config cut short, which the
    `fastmdx resume` its record names could not read."""
    from fastmdxplora.orchestrator import _put_in_place

    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        Path(path).write_bytes(data)
        return
    _put_in_place(Path(path), text)


def _the_report_recorded_stopped(path: Path, now: BaseException) -> None:
    """A run's manifest with its report phase said stopped by ``now``, a stop
    now that cut the report written again."""
    from fastmdxplora.orchestrator import PhaseResult, _stopped_by_ctrl_c
    from fastmdxplora.refusals import refusal_of

    after = _json_or_none(path)
    if not isinstance(after, dict) or not isinstance(after.get("phases"), list):
        return
    error = _stopped_by_ctrl_c("report", now)
    stopped = PhaseResult(name="report", status="error", output_dir=Path(path).parent / "report",
                          message=str(error), refusal=refusal_of(error).as_dict()).to_dict()
    after["phases"] = [*[record for record in after["phases"]
                         if not (isinstance(record, dict) and record.get("name") == "report")],
                       stopped]
    try:
        Path(path).write_text(json.dumps(after, indent=2), encoding="utf-8")
    except OSError as exc:
        logger.warning("The manifest of %s was not written: %s", Path(path).parent.name, exc)


def compare_the_runs_again(campaign: Path) -> Path | None:
    """A study of several runs' table of members and comparison, built
    again from its runs' analyses as they are now, marked as the study
    marks them. Best-effort, as after a campaign: the runs' own results
    stand whether or not these are built."""
    import yaml

    explorer = BatchExplorer.__new__(BatchExplorer)
    explorer.output_dir = Path(campaign)
    try:
        explorer._raw = yaml.safe_load(
            (explorer.output_dir / "resolved_config.yml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        explorer._raw = {}
    explorer._maybe_aggregate_members()
    try:
        from fastmdxplora.batch.compare import build_comparison_report

        with explorer._marking_for_comparison():
            path = build_comparison_report(explorer.output_dir)
    except Exception as exc:  # noqa: BLE001 -- never break the run
        logger.warning("Comparison report failed (runs are unaffected): %s", exc)
        return None
    if path is not None:
        print(f"Comparison:     {path / 'comparison_report.md'}")
    return path


def _say_if_the_replicas_will_not_share_water(run_specs) -> None:
    """Name `prepared_from` where runs differ only in how they are driven.

    Setup places hydrogens and ions at random (OpenMM's Modeller does), so
    unless `setup.random_seed` is given two preparations of one system are
    two systems; the hydrogens set the solute's extent, and the box and its
    water follow. This module already
    shares one prepared system across umbrella windows for that reason --
    "water arranged differently between windows is noise in the free energy
    rather than physics" -- but that path is gated on `_is_umbrella`, and a
    seed sweep is not umbrella.

    A seed sweep is the same case in kind: one system, one setup block, only
    the integrator's seed differing. Left alone, each member solvates
    independently. Measured on a three-member sweep: 30,654 atoms against
    30,803. Anything called a replica sweep then measures dynamics variance
    *plus* solvation variance, and nothing in the output says so, because
    every recorded setting is identical -- the difference is in water that no
    setting names.

    This says it rather than fixing it, deliberately. Sharing setup by
    default would silently change what an existing config produces, and a
    study half-run under the old behaviour would stop being comparable with
    its own earlier members. The person is told at plan time, once, with the
    setting that resolves it.
    """
    if len(run_specs) < 2:
        return

    def preparation(spec):
        return json.dumps(
            {"system": spec.system, "setup": spec.options.get("setup") or {}},
            sort_keys=True, default=str)

    if len({preparation(spec) for spec in run_specs}) != 1:
        return  # Different systems, or prepared differently on purpose.
    # Both spellings. Checking only one told a study that had already done
    # the right thing to go and do it -- the worst kind of warning, because
    # a reader who believes it concludes their config is wrong.
    if any((spec.options.get("simulation") or {}).get("setup_from")
           or (spec.options.get("simulation") or {}).get("prepared_from")
           for spec in run_specs):
        return
    # A seed for setup's random choices prepares every run alike.
    if (run_specs[0].options.get("setup") or {}).get("random_seed") is not None:
        return

    logger.warning(
        "These %d runs share one system and one setup block, so they differ "
        "only in how they are driven -- but each is prepared with a random "
        "seed of its own, which places the hydrogens and ions, and so the "
        "box and its water, differently. Differences between them will "
        "include the preparation as well as the dynamics. Set "
        "`setup.random_seed` to prepare them alike, or "
        "`simulation.setup_from` to a finished study to share one prepared "
        "system.",
        len(run_specs))


def _file_digest(system: Any) -> str | None:
    """The SHA-256 of a structure given as a file; None for anything else."""
    import hashlib

    path = Path(str(system)).expanduser()
    try:
        if not path.is_file():
            return None
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _what_it_was_prepared_for(shared: Path) -> dict[str, Any] | None:
    """What a shared system was prepared from: its `prepared_for.json`, or,
    for one prepared before that was written, its own setup record. None
    where neither can be read."""
    def read(name: str) -> dict[str, Any] | None:
        try:
            held = json.loads((shared / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return held if isinstance(held, dict) else None

    found, setup = read("prepared_for.json"), read("setup/setup_parameters.json")
    if setup is not None and not isinstance(setup.get("parameters"), dict):
        setup = None
    if found is not None:
        asked = found.get("setup")
        if setup is not None and isinstance(asked, dict) and asked.get("temperature_K") is None:
            # As the study wrote it, unset; setup recorded what it used.
            found["setup"] = {**asked, "temperature_K": setup["parameters"].get("temperature_K")}
        return found
    if setup is None:
        return None
    given = setup.get("input") or {}
    return {"system": given.get("system"), "setup": setup["parameters"],
            "structure_sha256": (given.get("structure") or {}).get("sha256"),
            "read_from": "setup record"}


def _same_setting(first: Any, second: Any) -> bool:
    """One setting, compared as a value: 7 and 7.0 are one pH."""
    numbers = (int, float)
    if (isinstance(first, numbers) and isinstance(second, numbers)
            and not isinstance(first, bool) and not isinstance(second, bool)):
        return float(first) == float(second)
    return json.dumps(first, sort_keys=True, default=str) == json.dumps(
        second, sort_keys=True, default=str)


def _what_differs(found: dict[str, Any], wanted: dict[str, Any]) -> list[str]:
    """The settings, and the system, a shared preparation differs from a
    study in. A setup record holds every setting the phase used, defaults
    included, so it is checked on what the study states; a setting it does
    not hold cannot be confirmed and counts as different. One a side does not
    state is its default: a study resumed is read from its record, which
    states every setting, and was refused as another's."""
    from fastmdxplora.config.loader import _ONE_THING_TWO_WORDS
    from fastmdxplora.config.schema import SETUP

    if found.get("structure_sha256") and wanted.get("structure_sha256"):
        same_system = found["structure_sha256"] == wanted["structure_sha256"]
    else:
        same_system = str(found.get("system")) == str(wanted["system"])
    def named_once(block: dict[str, Any] | None) -> dict[str, Any]:
        """A setting under two names, compared as one."""
        out = dict(block or {})
        for one, other in _ONE_THING_TWO_WORDS["setup"]:
            named = out.pop(other, None)
            if named is not None:
                out[one] = named
        return out

    stated, held = named_once(wanted.get("setup")), named_once(found.get("setup"))
    if found.get("read_from") == "setup record":
        # What setup worked out is held where the study leaves it to setup.
        keys = {key for key, value in stated.items() if value is not None}
    else:
        stated, held = {**SETUP.defaults(), **stated}, {**SETUP.defaults(), **held}
        keys = set(stated) | set(held)
    if stated.get("temperature_K") is None or held.get("temperature_K") is None:
        # Left to the run's own, and by one side not said which that was.
        keys.discard("temperature_K")
    changed = sorted(key for key in keys
                     if key not in held or key not in stated
                     or not _same_setting(held[key], stated[key]))
    if not same_system:
        changed.insert(0, "system")
    return changed


def _the_seeder_s_seed(given: Any) -> int:
    """The seed the window seeder counts each window's from.

    The study's where it gives one. Where it gives none, or gives 0, the
    seeder's own base stands: drawing one here would seed the windows from
    a number no record holds, and the windows would differ every run while
    the record said the study repeats. What a window's own run draws, it
    records for itself.
    """
    from fastmdxplora.simulation.seeding import WINDOW_SEED_BASE

    return int(given) if given else WINDOW_SEED_BASE


class BatchExplorer:
    """Run one or more FastMDXplora studies (systems × sweep).

    Parameters
    ----------
    config : str | os.PathLike
        Path to a YAML config with a ``systems:`` list (and optionally
        ``sweep:`` / ``execution:``).
    output_dir : str | os.PathLike | None
        Root output directory. One run → written here directly; many runs
        → each in ``runs/<id>/``. Defaults to a timestamped directory.
    verbose : bool
        Forwarded to each run.
    continue_on_error : bool | None
        Override the config's ``execution.continue_on_error``. If None,
        the config value (default True) is used.

    Examples
    --------
    >>> BatchExplorer(config="study.yml").run()       # doctest: +SKIP
    """

    def __init__(
        self,
        config: str | os.PathLike | None = None,
        *,
        config_data: dict[str, Any] | None = None,
        output_dir: str | os.PathLike | None = None,
        verbose: bool = False,
        continue_on_error: bool | None = None,
        force: bool = False,
        resume: bool = False,
        rerun_windows: "list[int] | None" = None,
        keep_previous: bool = False,
        include_phase: "list[str] | None" = None,
        exclude_phase: "list[str] | None" = None,
    ) -> None:
        if config is None and config_data is None:
            raise StudyError("BatchExplorer requires `config` (path) or `config_data` (dict).", code="config.option.missing_companion")

        if config_data is not None:
            self.config_path = str(config) if config is not None else "<in-memory>"
            raw = dict(config_data)
        else:
            self.config_path = str(config)
            raw = load_config_file(self.config_path)
        # A study carried on was accepted when it began, so its stopping rule
        # is not held to what is refused of a new one.
        from fastmdxplora.simulation.stopping import phases_of

        validate_config(raw, require_systems=True,
                        carried_on=bool(resume or rerun_windows),
                        phases=None if include_phase is None and exclude_phase is None
                        else phases_of({"include_phase": include_phase,
                                        "exclude_phase": exclude_phase}))
        self._raw = raw
        # `--rerun` is `--force-overwrite` keeping what it replaces in each
        # run's previous/ (`fastmdxplora.replaced`).
        self.keep_previous = bool(keep_previous)
        self.force = bool(force or keep_previous)
        # Carrying on a study that stopped: each run that started is resumed
        # from where it got to, and each that never started is run.
        self.resume = bool(resume)
        self.verbose = verbose
        # Umbrella windows to run again in place, every other window kept.
        # Carried out as a resume of the study with those windows moved
        # aside, so a kept window is left as it is and a named one starts
        # afresh with whatever the config now gives it.
        self.rerun_windows = sorted({int(i) for i in rerun_windows or []})
        if self.rerun_windows and self.force:
            raise StudyError(
                "--rerun-window keeps every window it does not name, and "
                "--force-overwrite or --rerun runs them all again. Choose one.",
                code="config.option.conflicting")

        # Execution settings
        execution = raw.get("execution") or {}
        self.workers = execution.get("workers")
        self.devices = execution.get("devices")
        # Asking for workers or devices is asking to run in parallel. The two
        # were read independently, so `workers: 3` on its own scheduled the
        # runs one at a time and said nothing about it -- and a study of nine
        # windows took three times as long as it was told to. Nobody sets a
        # worker count wanting one at a time, and nobody lists GPUs to leave
        # all but one idle. `mode` written out still wins, so a config that
        # asks for both a worker count and sequential gets sequential.
        self.mode = execution.get("mode") or (
            "parallel" if (self.workers or self.devices) else "sequential")
        # Umbrella windows are one measurement, not several systems. A
        # campaign should carry on when one system fails -- the others are
        # still results. A free energy cannot be computed at all if a window
        # is missing, so continuing spends hours producing runs that will be
        # thrown away.
        from fastmdxplora.simulation.umbrella import plan_from_expanded

        self._is_umbrella = plan_from_expanded(raw) is not None

        self.continue_on_error = (
            continue_on_error if continue_on_error is not None
            else execution.get(
                "continue_on_error", not self._is_umbrella)
        )
        # The cross-run comparison report is a reporting artifact, so it's
        # controlled by the `report` block (default on).
        report_block = raw.get("report") or {}
        self.comparison = report_block.get("comparison", True)

        # Output root
        resolved_output = output_dir or raw.get("output")
        from fastmdxplora.naming import default_output_name, system_of

        self.output_dir = (
            Path(resolved_output) if resolved_output
            else Path(default_output_name(system_of(raw)))
        )

        # Expand the run matrix
        self.run_specs = self._build_run_specs(raw)
        self.is_single = len(self.run_specs) == 1
        self.results: list[dict[str, Any]] = []
        if not self._is_umbrella:
            # Windows prepared alike already share one preparation.
            _say_if_the_replicas_will_not_share_water(self.run_specs)

    # ------------------------------------------------------------------
    def _build_run_specs(self, raw: dict[str, Any]) -> list[RunSpec]:
        from fastmdxplora.config import phase_options, study_options

        base_options = phase_options(raw)

        systems = normalize_systems(raw["systems"])
        sweep = (
            normalize_sweep(raw["sweep"]) if raw.get("sweep") is not None else None
        )
        specs = expand_runs(
            systems=systems, sweep=sweep, base_options=base_options
        )
        # `phase_options` keeps the four phase blocks and nothing else, so
        # the study-level settings are attached here rather than threaded
        # through the cross-product, which has no opinion about them. Every
        # run of one config shares them: they describe the study.
        study = study_options(raw)
        if study:
            from fastmdxplora.config.defaults_file import decisions_for_system

            for spec in specs:
                spec.study = dict(study)
                if "decisions" in study:
                    # A default only some systems took is the reason only in
                    # their runs' records.
                    spec.study["decisions"] = decisions_for_system(
                        study["decisions"], spec.system_id)
        return specs

    # ------------------------------------------------------------------
    def _refuse_to_read_a_study_going(self, planned: list[str]) -> None:
        """Refuse the analyses or the report of a study of several runs that
        is still going. A report was written into the runs not started, each
        of which then failed as its folder already held one; and the study's
        record was written over with what this one knew."""
        if (self.is_single or self.force or self.resume
                or not planned or {"setup", "simulation"} & set(planned)):
            return
        from fastmdxplora.again import refused_again
        from fastmdxplora.simulation.resume import _held_elsewhere, _still_running

        if _still_running(self.output_dir):
            raise StudyError(
                f"{self.output_dir} is still running. Its runs are analyzed and reported as "
                "each of them ends; run its phases again once it has stopped.",
                code="environment.workspace.run_going")
        held = _held_elsewhere(self.output_dir)
        if held:
            raise StudyError(refused_again(held), code="environment.workspace.run_going")

    def _refuse_to_overwrite_runs(
        self, include: list[str] | None, exclude: list[str] | None
    ) -> None:
        if self.force or self.resume:
            return
        from fastmdxplora.orchestrator import PHASES

        planned = [
            phase
            for phase in PHASES
            if (not include or phase in include)
            and (not exclude or phase not in exclude)
        ]
        clashes: list[str] = []
        for spec in self.run_specs:
            run_out = self._run_output_dir(spec)
            occupied = [
                phase
                for phase in planned
                if (run_out / phase).is_dir() and any((run_out / phase).iterdir())
            ]
            if occupied:
                clashes.append(f"{run_out} ({', '.join(occupied)})")
        if clashes:
            listed = "\n  ".join(clashes)
            raise OutputExistsError(
                f"{ALREADY_HOLD_RESULTS}\n  "
                f"{listed}\n"
                "Choose another output directory, delete these, or pass "
                "--force-overwrite to overwrite them (--rerun keeps what it "
                "replaces in previous/)."
            , code="environment.path.exists")

    def _make_way_for_every_run(self, include: Any, exclude: Any) -> None:
        """Say what each run of a study run again (`--force-overwrite`,
        `--rerun`) will write, to be cleared before the first of them starts
        (`_clear_every_run`), and put the study's new record in its place.

        Each run cleared its own as it started, so a study stopped in its
        first run held the others' results of before, at the settings of
        before, and carried on as if they had been asked for again."""
        from fastmdxplora.config.before_run import phases_planned
        from fastmdxplora.config.recorded import RECORDED
        from fastmdxplora.orchestrator import _put_in_place
        from fastmdxplora.replaced import remove

        self._before_it_was_asked = None
        planned = phases_planned({"include_phase": include, "exclude_phase": exclude})
        if self.is_single or not {"setup", "simulation"} & set(planned):
            # Its analyses or report again: a run not reached keeps its own.
            # A study of one run is cleared by the run itself.
            return
        # Left by a stop: this run's is there only once it sets it aside.
        remove(self.output_dir / SHARED_BEFORE)
        marker, record = self.output_dir / CLEARING, self.output_dir / RECORDED
        if not self.force or self.resume:
            # What an earlier run was clearing is not to be done to this one's.
            marker.unlink(missing_ok=True)
            return
        runs = []
        for spec in self.run_specs:
            options = dict(spec.options or {})
            simulation = options.get("simulation") or {}
            runs.append({"run": self._run_output_dir(spec).name, "options": options,
                         "plan": [phase for phase in planned if phase != "setup" or not (
                             simulation.get("setup_from") or simulation.get("prepared_from"))]})
        shared = (self._is_umbrella and "setup" in planned and len(self._setup_blocks()) == 1
                  and not any(self._named_prepared_system(spec) for spec in self.run_specs)
                  and self._shared_system_differs())
        # The marker first, with the record in it, which a study stopped from
        # here on is carried on from: at any one step, both or neither.
        asked = {"keep": self.keep_previous, "plan": max((one["plan"] for one in runs), key=len),
                 "runs": runs, "record": self._study_config_text(), "shared": shared}
        self._before_it_was_asked = {
            path: path.read_text(encoding="utf-8") if path.is_file() else None
            for path in (record, marker)}
        _put_in_place(marker, json.dumps(asked, default=str))
        _put_in_place(record, asked["record"])
        if shared:
            logger.info("The shared system was prepared from other settings than this study's, "
                        "or from some it did not record; it is prepared again.")
            before = self.output_dir / SHARED_BEFORE
            before.mkdir()
            try:
                self._move_what_is_shared(self.output_dir, before)
            except OSError:
                # All of it aside or none, as `_leave_as_it_was` reads it.
                self._move_what_is_shared(before, self.output_dir)
                before.rmdir()
                raise
            # What is there from now on is this study's own.
            _put_in_place(marker, json.dumps({**asked, "shared": False}, default=str))

    @staticmethod
    def _move_what_is_shared(source: Path, to: Path) -> None:
        for name in SHARED:
            if os.path.lexists(source / name):
                (source / name).rename(to / name)

    def _clear_every_run(self) -> None:
        """Clear what `_make_way_for_every_run` said, once the windows' system
        is there and nothing refuses the study: cleared before, a study that
        named a system that is not there lost every window it held."""
        if self._before_it_was_asked is not None:
            self._before_it_was_asked = None  # From here on it is not as it was.
            clear_the_runs(self.output_dir)

    def _leave_as_it_was(self) -> None:
        """Refused before anything was cleared: the study is as it was."""
        from fastmdxplora.orchestrator import _put_in_place
        from fastmdxplora.replaced import remove

        if self._before_it_was_asked is None:
            return
        before = self.output_dir / SHARED_BEFORE
        if before.is_dir():
            for name in SHARED:
                remove(self.output_dir / name)
            self._move_what_is_shared(before, self.output_dir)
            before.rmdir()
        # The record first: its marker says it is another until it is back.
        for path, text in self._before_it_was_asked.items():
            if text is None:
                path.unlink(missing_ok=True)
            elif not path.is_file() or path.read_text(encoding="utf-8") != text:
                # Not one that is as it was: the disk may be full.
                _put_in_place(path, text)

    def _start_from_the_study_s_own_system(self) -> None:
        """Leave out the start of each window that the study's record names,
        where the study prepared a system of its own: its windows run again
        share that one. A phase run again (`fastmdx analyze --rerun`) writes
        each window's start into the record by its path, and in a study moved,
        with another made at its old place, that path is the other's system.
        A start the config gives otherwise is left as given."""
        import yaml

        if not _a_prepared_system_is_there(self.output_dir / "shared_setup" / "setup"):
            return
        starts = ("setup_from", "prepared_from")
        given = (self._raw or {}).get("simulation") or {}
        if any(given.get(key) for key in starts):
            return  # Given for every window: the system prepared here is not theirs.
        for spec in self.run_specs:
            named = self._named_prepared_system(spec)
            if not named:
                continue
            try:
                its = (yaml.safe_load((self._run_output_dir(spec) / "resolved_config.yml")
                                      .read_text(encoding="utf-8")) or {}).get("simulation") or {}
            except (OSError, yaml.YAMLError, AttributeError):
                return
            if named not in [its.get(key) for key in starts]:
                return
        for holder in [*((self._raw or {}).get("systems") or []),
                       *(spec.options for spec in self.run_specs)]:
            simulation = holder.get("simulation") if isinstance(holder, dict) else None
            if isinstance(simulation, dict):
                holder["simulation"] = {key: value for key, value in simulation.items()
                                        if key not in starts}

    def _make_way_for_the_windows_named(self) -> None:
        """Move the windows to be run again aside, once the rest are checked.

        Refused, before anything moves, where this is not an umbrella study,
        a window named is not one of its windows, a window is still running,
        or a window kept has not finished or ran with settings the config no
        longer gives it: recombined with the new ones, it would be unbiased
        by the wrong spring. A window run again is moved, not deleted, to
        ``superseded/``, beside the study.
        """
        import shutil
        from datetime import datetime, timezone

        from fastmdxplora.simulation.resume import _still_running
        from fastmdxplora.simulation.umbrella import (
            values_swept,
            windows_run_otherwise,
        )

        self._start_from_the_study_s_own_system()
        plan = self._window_set()
        if plan is None:
            raise StudyError(
                "--rerun-window names umbrella windows, and this study has "
                "none. Run the study, or `fastmdx resume` a stopped one.",
                code="config.option.inapplicable")
        if self._has_several_window_sets():
            raise StudyError(
                "--rerun-window names a window by its number, and this study ran "
                "each window once for every value it sweeps: "
                f"{values_swept(self.run_specs)}. Run the windows again in a study "
                "of the one value.", code="config.option.inapplicable")
        directories = self._window_folders()
        unknown = [i for i in self.rerun_windows if i not in directories]
        if unknown:
            raise StudyError(
                f"This study has no window {', '.join(str(i) for i in unknown)}. "
                f"Its windows are numbered 0 to {max(directories)}.",
                code="config.option.not_permitted")
        going = [f"window {i}" for i, where in sorted(directories.items())
                 if where.is_dir() and _still_running(where)]
        if going:
            raise StudyError(
                f"{', '.join(going)} {'is' if len(going) == 1 else 'are'} still "
                "running. Run windows again once the study has stopped.",
                code="environment.path.exists")
        kept = {i: where for i, where in directories.items()
                if i not in self.rerun_windows}
        unfinished = [i for i, where in sorted(kept.items())
                      if not (where / "simulation" / "COLVAR").is_file()]
        if unfinished:
            raise StudyError(
                "Windows "
                f"{', '.join(str(i) for i in unfinished)} have no production to "
                "keep. Carry the study on first with `fastmdx resume`, or name "
                "them with --rerun-window too.",
                code="analysis.data.absent")
        differ = windows_run_otherwise(kept, plan)
        if differ:
            raise StudyError(
                "Kept windows ran with settings the config no longer gives "
                f"them: {'; '.join(differ)}. Name them with --rerun-window too, "
                "or restore the settings they ran with.",
                code="config.option.conflicting")
        from fastmdxplora.config.before_run import phases_planned

        if (self._one_preparation_for_every_window(phases_planned(self._raw or {}))
                and _a_prepared_system_is_there(self.output_dir / "shared_setup" / "setup")):
            # Asked after the window had moved, the study was left without it.
            self._refuse_another_shared_system()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        aside = self.output_dir / "superseded"
        for index in self.rerun_windows:
            where = directories[index]
            if not where.exists():
                continue
            aside.mkdir(parents=True, exist_ok=True)
            moved = aside / f"{where.name}-{stamp}"
            shutil.move(str(where), str(moved))
            print(f"Window {index} will run again; its earlier run is in "
                  f"{moved.relative_to(self.output_dir)}")

    def _keeping(self) -> dict[str, bool]:
        """``keep_previous`` for `_execute_run`, passed only when asked for."""
        return {"keep_previous": True} if self.keep_previous else {}

    def _resuming(self) -> dict[str, bool]:
        """``resume`` for `_execute_run`, passed only when resuming, so a run
        started afresh calls it as it always has."""
        return {"resume": True} if self.resume else {}

    def _run_output_dir(self, spec: RunSpec) -> Path:
        """Flat output for a single run; runs/<id>/ for many."""
        if self.is_single:
            return self.output_dir
        return self.output_dir / "runs" / spec.run_id

    def _resolve_workers(self) -> int:
        """Decide the parallel worker count."""
        if self.workers:
            return max(1, int(self.workers))
        if self.devices:
            return max(1, len(self.devices))
        # CPU default: all cores, capped at the number of runs.
        return max(1, min(os.cpu_count() or 1, len(self.run_specs)))

    def _devices_shared(self) -> str | None:
        """Said where more workers are asked for than devices listed: the
        extra runs share a card, each running slower, and nothing said so.
        Listing a device twice is how two runs on one card are asked for."""
        if not self.devices:
            return None
        workers = self._resolve_workers()
        slots = len(self.devices)
        if workers <= slots:
            return None
        return (f"{workers} workers over {slots} listed device slot(s) "
                f"({', '.join(str(d) for d in self.devices)}): up to "
                f"{-(-workers // slots)} runs will share a card at once, each "
                "slower than alone. List a device twice to mean two runs on "
                "it, or set `workers` to the number of devices.")

    def _least_used_device(self, in_flight) -> str | None:
        """The listed device with the most room, the first listed on a tie.

        Chosen by what is running, not by the run's place in the queue: by
        place, with two cards, the third run went to card 0 whenever the
        second finished first, so two runs shared one card and the other sat
        idle. A device listed twice has room for two.
        """
        if not self.devices:
            return None
        from collections import Counter

        room = Counter(str(d) for d in self.devices)
        busy = Counter(str(d) for d in in_flight)
        return min(dict.fromkeys(str(d) for d in self.devices),
                   key=lambda d: busy[d] / room[d])

    def _device_for_worker(self, worker_slot: int) -> str | None:
        """Round-robin GPU device for a worker slot, or None if no devices."""
        if not self.devices:
            return None
        dev = self.devices[worker_slot % len(self.devices)]
        return str(dev)

    # ------------------------------------------------------------------
    def run(self) -> list[dict[str, Any]]:
        """Execute every run. Returns per-run result records.

        The study's process record is held for the whole of it, a study of
        one too, and goes when it ends, however it ends, with each run's made
        in this process (`_forget_this_process_s_records`).
        """
        from fastmdxplora.gui.dashboard_ended import as_they_stand, say_how_it_ended
        from fastmdxplora.simulation.runner import StopNow, listening_for_the_study

        self._holding_its_record = False
        was = as_they_stand(self.output_dir)
        try:
            # The study's stop listener for the whole of it, its first pieces
            # to its summary (`runner._StopInTheStudy`): a second stop
            # outside its runs and rounds ended the process, its records
            # left "running".
            with listening_for_the_study(self.output_dir) as self._listens:
                try:
                    return self._run_every_run()
                except StopNow as now:
                    self._stopped_now(now)
                    raise
                finally:
                    self._forget_this_process_s_records()
                    # A run's report is written before its study's rule is
                    # done with it, and its record put back after a report
                    # written again. Within the listener: a stop here is of a
                    # study that has ended.
                    say_how_it_ended(self.output_dir, was)
        finally:
            self._forget_this_process_s_records()

    def _what_follows(self) -> str:
        """What the study does once a stop now was taken where it landed: a
        study of one has no comparison, and writes its run's report."""
        return ("the study finishes" if getattr(self, "is_single", False)
                else "the study writes its records and comparison")

    def _stop_asked(self) -> bool:
        """Whether the study was asked to stop (`runner._StopInTheStudy`)."""
        listens = getattr(self, "_listens", None)
        return bool(listens is not None and listens.signal is not None)

    def _stopped_now(self, now: BaseException) -> None:
        """A study stopped now (`runner.StopNow`) where nothing nearer recorded
        it: each run not ended said not started, its rule's record said
        stopped when asked (where its round did not say so already), the
        batch manifest written and the summary printed, as a study stopped
        at a frame ends. Its records were left "running", and the GUI read
        the study interrupted, with no fix."""
        if not getattr(self, "_holding_its_record", False):
            # Stopped before the study took its folder: nothing of it is its.
            return
        # Said stopped, its runs all ended too: what it was writing after
        # them (its comparison) was cut.
        self._was_stopped_now = True
        try:
            said = {result.run_id for result in self.results}
            order = {spec.run_id: i for i, spec in enumerate(self.run_specs)}
            left = [spec for spec in self.run_specs if spec.run_id not in said]
            # A run with records of its own (begun) is read from them, never
            # said not started: one in production had its checkpoints.
            begun = [spec for spec in left if not self.is_single
                     and _begun_here(self._run_output_dir(spec))]
            self.results = sorted(
                [*self.results, *[self._stopped_at_once(spec, now) for spec in begun],
                 *self._not_started([spec for spec in left if spec not in begun])],
                key=lambda result: order.get(result.run_id, 0))
            cut = getattr(now, "report_cut", None)
            if cut is not None:
                # Its report written again was cut, what it wrote before
                # removed: a run ended well, not its report.
                self.results = [_its_report_cut(result, now, self.output_dir)
                                if _same_folder(result.output_dir, cut) else result
                                for result in self.results]
            ruled = self._stopping_rule() is not None
            if ruled:
                self._the_rule_stopped_before_it_was_applied()
            # A run's live record a worker ended by the signal left going (an
            # extension in its round, side by side): read interrupted beside
            # a study said stopped.
            for spec in self.run_specs:
                _said_stopped(self._run_output_dir(spec), (
                    "Stopped at once when asked: `fastmdx resume "
                    f"{self.output_dir}` carries it on from its last checkpoint."))
            if ruled and not self.is_single:
                # A run its round's extension was stopped in, read as its
                # records say once they say it stopped (above): a resume
                # stopped now in its round said the run "ok, nothing to carry
                # on" beside a round saying it stopped; read before, a run a
                # worker the stop now ended left going read cut, and one of
                # this process left going "ok".
                self._the_runs_as_their_records_say()
            if not self.is_single:
                self._write_batch_manifest()
                self._print_summary()
        except Exception:  # noqa: BLE001 - the stop goes on
            logger.debug("The study's records were not all written", exc_info=True)

    def _the_rule_stopped_before_it_was_applied(self) -> None:
        """The rule's record, still "running" (no round of it was judged),
        said stopped when asked before the rule was applied."""
        from fastmdxplora.orchestrator import _put_in_place
        from fastmdxplora.simulation.stopping import (RECORD, STOPPED_BEFORE_THE_RULE,
                                                      STOPPED_BEFORE_THE_RULE_AGAIN)

        where = self.output_dir / RECORD
        try:
            record = json.loads(where.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(record, dict) or record.get("outcome") != "running":
            return
        said = (STOPPED_BEFORE_THE_RULE_AGAIN if record.get("rounds")
                else STOPPED_BEFORE_THE_RULE)
        record.update({"outcome": "stopped", "said": said})
        record.setdefault("rounds", [])
        _put_in_place(where, json.dumps(record, indent=2))
        print(said)

    def _forget_this_process_s_records(self) -> None:
        """The process records this process wrote in the study and its runs,
        removed now its run has ended: they went only when the process
        exited, so a GUI opened in a process that went on (a notebook, a
        test) took itself for the study's run. A worker's record, or one of a
        run started there since, names another process and is left alone;
        so is one a run of this process still holds (a study around this
        one)."""
        from fastmdxplora.orchestrator import _forget_run_process, _release_run_process

        if self._holding_its_record:
            self._holding_its_record = False
            _release_run_process(self.output_dir)
        for spec in self.run_specs:
            _forget_run_process(self._run_output_dir(spec))

    def _run_every_run(self) -> list[dict[str, Any]]:
        self.output_dir.mkdir(parents=True, exist_ok=True)

        n = len(self.run_specs)
        include = self._raw.get("include_phase")
        exclude = self._raw.get("exclude_phase")

        from fastmdxplora.config.before_run import phases_planned

        refuse_while_part_cleared(
            self.output_dir, phases_planned({"include_phase": include, "exclude_phase": exclude}),
            windows=bool(self.rerun_windows))
        # Before a window named is moved, and before the hold below: refused
        # after them, a window had left a study still running, and the record of
        # the process running the pull was replaced by this one's and removed.
        if self._is_umbrella:
            from fastmdxplora.simulation.resume import _still_running

            self._refuse_a_pull_still_running(self.output_dir / "seed_pull")
            if _still_running(self.output_dir):
                raise StudyError(
                    f"A run of this study is still going, in {self.output_dir}. "
                    "Run it again once it has ended.", code="environment.path.exists")

        self._refuse_to_read_a_study_going(phases_planned(
            {"include_phase": include, "exclude_phase": exclude}))
        if self.rerun_windows:
            self._make_way_for_the_windows_named()
            self.resume = True

        # Checked here, before anything starts. Each run also refuses to
        # overwrite its own directory, but that refusal is raised inside a
        # worker and recorded as a failed run -- the study exits non-zero and
        # says nothing about why, or what to do instead. A study of eight
        # systems should also not run seven of them before saying the eighth
        # cannot start.
        self._refuse_to_overwrite_runs(include, exclude)
        # A stopping rule the study cannot keep is refused now, not after
        # the first piece has run.
        stopping = self._stopping_rule()
        if stopping is not None:
            self._write_planned_stopping(stopping)
        self._past = self._past_the_ceiling_now(stopping)
        # Read before the plan is written over the study's record of its runs.
        self._as_they_were = (self._results_as_they_were()
                              if self._past or getattr(self, "resume", False) else [])

        self._read_what_the_study_said(phases_planned(
            {"include_phase": include, "exclude_phase": exclude}))

        # The study's process, at its top: each run records its own (a
        # worker's, in parallel), which says nothing between two runs,
        # while the comparison is written, or while an umbrella study
        # prepares once for every window (seventh and eighth reviews,
        # 10-08). A GUI opened on the study finds it running, and can
        # stop it. After the refusals above, so a second `explore`
        # refused for a study whose runs have begun does not write over
        # its record (one by hand during the shared preparation still
        # can; the GUI and an AI app refuse it by `runs_here`). Held for
        # a study of one too, whose folder is its run's: the run's own
        # `explore()` ends before the study does (its rounds until it is
        # determined, its report again, its campaign's comparison).
        from fastmdxplora.orchestrator import _hold_run_process

        # Its rule's round as it stood before this process took the study:
        # a study's phases run again (`fastmdx report --rerun`) carry no
        # round on, and are said with that round (`_round_ended`).
        self._round_as_it_stood = self._round_before_it_is_taken()
        # Its run going in another process, and this one only reading it (its
        # analyses, its report): that run's record is left. Written over and
        # taken away with this process, the run read as one that had ended,
        # and `fastmdx resume` started a second beside it.
        # So of a run on another machine, a cluster's node, read from here;
        # not where this process carries the study on (`resume --taken-over`,
        # whose analyses run as a study of those phases alone).
        from fastmdxplora.config.before_run import phases_planned
        from fastmdxplora.simulation.resume import _held_elsewhere, _still_running

        reads_alone = not {"setup", "simulation"} & set(phases_planned(self._raw))
        going = _still_running(Path(self.output_dir)) or (
            reads_alone and bool(_held_elsewhere(Path(self.output_dir))))
        _hold_run_process(self.output_dir, rewrite=not going)
        self._holding_its_record = True

        listens = getattr(self, "_listens", None)
        if listens is not None:
            listens.stage = "preparation"
        self._stopped_as_it_prepared = False
        try:
            self._make_way_for_every_run(include, exclude)
            shared = self._maybe_prepare_once(include, exclude)
            self._clear_every_run()
        except Exception:
            # A stop is no refusal: the study is still to be run as asked.
            if not self._stopped_as_it_prepared:
                self._leave_as_it_was()
            raise
        finally:
            if listens is not None:
                listens.stage = None
        if shared is not None:
            # The windows read the system that was just prepared, so none of
            # them prepares one of its own. Which of the two lists says so
            # depends on which the study used: naming a phase in both is
            # refused, and adding to the wrong one failed every window before
            # it had done anything.
            if include:
                include = [phase for phase in include if phase != "setup"]
            else:
                exclude = list(exclude or []) + ["setup"]
            from fastmdxplora.orchestrator import PHASES

            remaining = [] if include == [] else [
                phase for phase in PHASES
                if (not include or phase in include) and phase not in (exclude or [])]
            if not remaining:
                # Preparing was the whole study, and it is done. An empty
                # list of phases means every phase to a run, so the windows
                # are not handed one.
                (self.output_dir / "runs").mkdir(exist_ok=True)
                self.results = [_skipped_run_result(
                    spec, self._run_output_dir(spec),
                    f"{PREPARED_ONCE}, in {shared}, for every window; the "
                    "windows simulate from it.") for spec in self.run_specs]
                self._write_study_config()
                self._write_batch_manifest()
                return list(self.results)

        if self.is_single:
            logger.info("Exploring 1 molecular system in %s", self.output_dir)
        else:
            (self.output_dir / "runs").mkdir(exist_ok=True)
            self._write_study_config()
            # The plan, before any run starts: the manifest's `runs` are
            # results and fill in as runs finish, so until then nothing said
            # which runs the study would make. The dashboard reads this to
            # list them, with their status, while they run. A study whose
            # rule is applied says how its last round ended once judged.
            self._write_batch_manifest(round_said=stopping is None)
            logger.info(
                "Exploring %d molecular systems in %s (mode=%s)", n, self.output_dir, self.mode
            )
            print(f"\nFastMDXplora: exploring {n} systems ({self.mode})\n{'=' * 40}")

        if self._past:
            # A ceiling lowered since its round below a run, or below the
            # length a cut extension would carry a run to: no run is carried
            # on, each said as it stands, and the round as it ended
            # (`round_ended`, which says why), never a round judged.
            self.results = list(self._as_they_were)
        elif self.mode == "parallel" and not self.is_single:
            self.results = self._run_parallel(include, exclude)
        else:
            self.results = self._run_sequential(include, exclude)

        if stopping is not None:
            if not self.is_single:
                # The runs that finished, before the rounds: each run's
                # extension builds the comparison across them again from
                # this record, and found none while it listed only the plan.
                # A resumed study's record says the round before until its
                # rounds are judged again, so not read here.
                self._write_batch_manifest(round_said=False)
            # Stopped now in its rounds, the round's record says it stopped
            # when asked (`stopping.run_until_known`), and the study's
            # records are written as it ends (`_stopped_now`).
            self._run_until_known(stopping)
            if not self.is_single:
                self._the_runs_as_their_records_say()

        if listens is not None:
            # Every run and round ended: a first stop now ends nothing.
            listens.stage = "finishing"
        # One run of a study of several analysed again: the study's
        # comparison of its runs read this run's analyses before.
        campaign = campaign_of(self.output_dir) if self.is_single else None
        if (campaign is not None and self.results and self.results[0].status == "ok"
                and (not include or "analysis" in include)
                and "analysis" not in (exclude or [])):
            print(f"\nThe comparison of {campaign.name}'s runs, built again from "
                  f"{self.output_dir.name}'s new analyses:")
            compare_the_runs_again(campaign)

        # Only write a batch manifest when there's actually a batch.
        if not self.is_single:
            self._write_batch_manifest()
            self._maybe_aggregate_members()
            # The free energy first, because the comparison report reads it.
            # `_umbrella_result` looks for `pmf.json` beside the manifest and
            # treats its absence as "these runs are not an umbrella study",
            # so building the comparison first meant an umbrella campaign was
            # written up as a set of independent runs whose radius of
            # gyration happened to differ -- the preamble that says otherwise
            # exists, and never ran. A batch that is not umbrella exits
            # `_maybe_build_pmf` at its first check and is unaffected.
            self._maybe_build_pmf()
            self._maybe_build_comparison()
            from fastmdxplora.setup.left_out import warn_of_what_was_left_out

            # Each run's own warning is in its log, not on this terminal.
            warn_of_what_was_left_out(
                self.output_dir, runs=[self._run_output_dir(s) for s in self.run_specs])
            self._print_summary()
        return list(self.results)

    # ------------------------------------------------------------------
    def _stopping_rule(self) -> "list | None":
        """The study's `simulation.stop_when`, checked; None where it has
        none. Its phases are read after `explore()`'s own lists are applied,
        which validation of the config alone does not see."""
        from fastmdxplora.simulation.stopping import check_stopping, phases_of, replicas_of

        replicas, _ = replicas_of(self._raw)
        return check_stopping(self._raw, replicas=replicas and not self.is_single,
                              runs=len(self.run_specs), phases=phases_of(self._raw),
                              carried_on=bool(self.resume or self.rerun_windows))

    def _write_planned_stopping(self, targets: list) -> None:
        """What the study runs until, written before its first piece. A
        resumed study keeps the rounds it had."""
        from fastmdxplora.simulation.stopping import RECORD, planned_record

        where = self.output_dir / RECORD
        if self.resume and where.is_file():
            return
        stop_when = (self._raw.get("simulation") or {}).get("stop_when") or {}
        where.write_text(json.dumps(planned_record(
            targets, stop_when, [spec.run_id for spec in self.run_specs]), indent=2),
            encoding="utf-8")

    def _earlier_rounds(self) -> list:
        """A resumed study's rounds, so its record reads as one history."""
        from fastmdxplora.simulation.stopping import RECORD

        if not self.resume:
            return []
        try:
            record = json.loads((self.output_dir / RECORD).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        rounds = record.get("rounds") if isinstance(record, dict) else None
        return list(rounds) if isinstance(rounds, list) else []

    def _the_rule_s_runs(self) -> list[str]:
        """The runs the rule's rounds judged, as its record names them."""
        from fastmdxplora.simulation.stopping import RECORD

        try:
            record = json.loads((self.output_dir / RECORD).read_text(encoding="utf-8"))
            return [str(name) for name in record.get("runs") or []]
        except (OSError, ValueError, AttributeError, TypeError):
            return []

    def _past_the_ceiling_now(self, stopping: Any) -> list[str]:
        """The runs of a resumed study that keep it from running anything, by
        the ceiling its config now sets (`stopping.runs_kept_below_the_ceiling`)."""
        if not self.resume or stopping is None or self.is_single or not self._earlier_rounds():
            return []
        from fastmdxplora.simulation.stopping import runs_kept_below_the_ceiling

        return runs_kept_below_the_ceiling(self.output_dir)

    def _results_as_they_were(self) -> list[Any]:
        """Each run's result as the study's record last gave it, its phases
        as its own Manifest has them: a run nothing ran is said as it stands,
        never skipped."""
        from fastmdxplora.orchestrator import RunResult, _phases_recorded_in

        try:
            before = json.loads((self.output_dir / "batch_manifest.json").read_text(
                encoding="utf-8")).get("runs") or []
        except (OSError, ValueError, AttributeError):
            before = []
        given = {str(run.get("run_id")): run for run in before if isinstance(run, dict)}
        results = []
        for spec in self.run_specs:
            folder = self._run_output_dir(spec)
            run = given.get(spec.run_id) or {}
            results.append(RunResult(
                run_id=spec.run_id, system=spec.system,
                status=str(run.get("status") or "skipped"), output_dir=folder,
                sweep_values=spec.sweep_values, phases=_phases_recorded_in(Path(folder)),
                message=str(run.get("message") or ""), error_type=run.get("error_type")))
        return results

    def _the_runs_as_their_records_say(self) -> None:
        """A run its study's rounds extended that its own record says ended
        with an answer (its analyses failed: `resume._finished_record`, the
        reading a resume refuses it by) counted in error, not ok from its
        first piece: the summary, the manifest and the pages count it so
        before a resume as after one."""
        import yaml

        from fastmdxplora.gui.exploration import runs_of_a_study
        from fastmdxplora.simulation.resume import _finished_record

        # A run its round's extension was stopped or cut in: as the pages,
        # the Agent and the summary count it, not "ok" from its first piece.
        try:
            states = {str(run.get("run_id")): run.get("state")
                      for run in runs_of_a_study(self.output_dir) or []}
        except Exception:  # noqa: BLE001 - a record, not a verdict
            states = {}
        for index, result in enumerate(self.results):
            if result.status != "ok" or result.output_dir is None:
                continue
            folder = Path(result.output_dir)
            state = states.get(result.run_id)
            if state in ("stopped", "interrupted"):
                from dataclasses import replace

                self.results[index] = replace(
                    result, status="error",
                    error_type=(STOPPED_IN_THE_ROUNDS if state == "stopped"
                                else CUT_IN_THE_ROUNDS),
                    message=("Stopped when asked in the study's rounds." if state == "stopped"
                             else "Its process ended in the study's rounds."))
                continue
            try:
                config = yaml.safe_load((folder / "resolved_config.yml").read_text(
                    encoding="utf-8")) or {}
                _finished, answer = _finished_record(folder, config)
            except (OSError, ValueError, yaml.YAMLError):
                continue
            if answer:
                from dataclasses import replace

                from fastmdxplora.orchestrator import _phases_recorded_in

                self.results[index] = replace(result, status="error", message=answer,
                                              phases=_phases_recorded_in(folder),
                                              error_type="StudyError")

    def _run_until_known(self, targets: list) -> None:
        """Extend the runs until what the study asked for is determined, then
        write the study's report again with the record of how long it ran."""
        from fastmdxplora.simulation.stopping import (RECORD, STOPPED_BEFORE_THE_RULE,
                                                      STOPPED_BEFORE_THE_RULE_AGAIN,
                                                      WORKER_ENDED_BEFORE_THE_RULE,
                                                      WORKER_ENDED_BEFORE_THE_RULE_AGAIN,
                                                      round_ended, round_not_carried_on,
                                                      run_until_known)

        stop_when = (self._raw.get("simulation") or {}).get("stop_when") or {}

        def ended(outcome: str, said: str) -> None:
            """The planned record, told why no round was judged: the study's
            sentence, never a round's (`stopping.study_ended`). A resumed
            study keeps its rounds, each with its own sentence, and is said
            stopped before its rule was applied again."""
            where = self.output_dir / RECORD
            try:
                record = json.loads(where.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                record = {}
            if not isinstance(record, dict):
                record = {}
            if said == STOPPED_BEFORE_THE_RULE and record.get("rounds"):
                said = STOPPED_BEFORE_THE_RULE_AGAIN
            if said == WORKER_ENDED_BEFORE_THE_RULE and record.get("rounds"):
                said = WORKER_ENDED_BEFORE_THE_RULE_AGAIN
            record.update({"outcome": outcome, "said": said})
            record.setdefault("rounds", [])
            from fastmdxplora.orchestrator import _put_in_place

            _put_in_place(where, json.dumps(record, indent=2))
            print(said)

        if getattr(self, "_past", None):
            # No run carried on, nor any round judged: said by the summary's
            # last lines (`round_ended`).
            return
        # A worker that ended abruptly, no stop asked: its saved survivor is
        # no stop asked, and the record says the worker ended, as the exit
        # code (1) and the summary ("Batch failed") do.
        lost = next((result for result in self.results
                     if getattr(result, "error_type", None) == WORKER_ENDED), None)
        if lost is not None and not self._stop_asked():
            if (getattr(self, "resume", False) and self._earlier_rounds()
                    and round_ended(self.output_dir, resuming=True) is not None):
                # Resumed after a round that failed, was stopped or was cut:
                # the round says how it ended, never "Not applied" over it.
                round_not_carried_on(self.output_dir, lost.run_id,
                                     {"ok": False, "stage": "its resume",
                                      "error": lost.message or "its worker ended abruptly"})
                print(f"The stopping rule's round is not carried on: {lost.run_id}'s "
                      "worker ended abruptly.")
                return
            ended("not_applied", WORKER_ENDED_BEFORE_THE_RULE)
            return
        # A run stopped, or a stop asked before a run began (its first
        # pieces, between runs): stopped before the rule, never "Not
        # applied" for the runs it did not start.
        if any(_was_stopped(result) for result in self.results) or (
                self._stop_asked() and any(_not_started_by_a_stop(result)
                                           for result in self.results)):
            if getattr(self, "resume", False) and self._carried_its_round_on_until_stopped():
                return
            ended("stopped", STOPPED_BEFORE_THE_RULE)
            return
        finished = [result for result in self.results
                    if result.status == "ok" and result.output_dir is not None]
        # Only the runs its rounds judged: a run that failed before the rule
        # is said as it was, and was refused again at every resume.
        judged = set(self._the_rule_s_runs())
        missed = [result for result in self.results
                  if result not in finished and result.run_id in judged]
        if self.resume and missed:
            if round_ended(self.output_dir, resuming=True) is not None:
                # Resumed after a round that failed, was stopped or was cut,
                # and a run not carried on: the round is not carried on, and
                # says how it ended (`round_ended`, with what a resume does),
                # where "Not applied" was written over it.
                round_not_carried_on(self.output_dir, missed[0].run_id,
                                     {"ok": False, "stage": "its resume",
                                      "error": missed[0].message or "it did not finish"})
                print(f"The stopping rule's round is not carried on: "
                      f"{', '.join(result.run_id for result in missed)} did not finish.")
                return
        independent = str(stop_when.get("independent_starts") or "required")
        if not finished or (independent == "required" and len(finished) < 2):
            ended("not_applied", f"Not applied: {len(finished)} of {len(self.results)} runs "
                                 "finished, and the rule judges replicas against each other.")
            return
        if len(finished) < len(self.results):
            print(f"The stopping rule judges the {len(finished)} runs that finished.")
        runs = [Path(result.output_dir) for result in finished]
        print(f"\nRunning until determined\n{'=' * 40}")
        side_by_side = self.mode == "parallel" and len(runs) > 1
        earlier = len(self._earlier_rounds())
        from fastmdxplora.simulation import runner as _runner

        before = _runner._stops_now
        judged = run_until_known(
            runs, targets, stop_when, record_in=self.output_dir,
            extend_all=self._extend_runs, earlier_rounds=self._earlier_rounds(),
            extend_to=lambda some, total: self._extend_runs(some, None, total_ns=total),
            at_once=min(self._resolve_workers(), len(runs)) if side_by_side else 1)
        # A stop now its round's extension took, here in the study's process
        # (`resume.extend_study`), the round said stopped: the study goes on
        # to finish, and a further stop ends it.
        _runner._a_stop_now_absorbed(before, "the study's round", next_=self._what_follows())
        listens = getattr(self, "_listens", None)
        if listens is not None:
            # The rule's last round judged, every run ended: a first stop now
            # ends nothing (a study of one's report is written again below),
            # and said the study ends where `fastmdx resume` carries it on.
            listens.stage = "finishing"
        # Judged at these lengths already, by the rule now asked: nothing ran;
        # or judged only, no round extending a run.
        self._rule_ran_nothing = isinstance(judged, dict) and bool(judged.get("nothing_run"))
        self._rule_extended = not isinstance(judged, dict) or any(
            entry.get("decision") in ("extend", "stopped") or entry.get("brought_up")
            for entry in (judged.get("rounds") or [])[earlier:] if isinstance(entry, dict))
        if self.is_single:
            self._report_again(runs[0])

    def _carried_its_round_on_until_stopped(self) -> bool:
        """A resume carrying on its study's round that failed, was stopped or
        was cut (`round_ended`), stopped when asked as it carried a run on:
        the round is still the round's, said stopped (a cut one by this
        stop, `round_not_carried_on`), never "before the rule was applied";
        a run it stopped is a run stopped in the round, and a run it never
        reached is counted as its record last gave it, as `fastmdx explore`
        stopped in a round counts them. Whether it was so."""
        from dataclasses import replace

        from fastmdxplora.simulation.stopping import round_ended, round_not_carried_on

        if round_ended(self.output_dir, resuming=True) is None:
            return False
        # Asked as a run had just ended, a stop holds back the next alone.
        stopped = ([result for result in self.results if _was_stopped(result)]
                   or [result for result in self.results if _not_started_by_a_stop(result)])
        round_not_carried_on(self.output_dir, stopped[0].run_id,
                             {"ok": False, "stopped": True})
        before = {result.run_id: result for result in self._as_they_were}
        for index, result in enumerate(self.results):
            if _was_stopped(result):
                self.results[index] = replace(
                    result, error_type=STOPPED_IN_THE_ROUNDS,
                    message="Stopped when asked in the study's rounds.")
            elif result.status == "skipped" and result.run_id in before:
                self.results[index] = before[result.run_id]
        return True

    def _extend_runs(self, runs: list[Path], more_ns: float | None, *,
                     total_ns: float | None = None) -> list[dict[str, Any]]:
        """Every run extended by ``more_ns`` (or to ``total_ns``): side by
        side in a parallel study, as its runs were, and one after another
        otherwise."""
        if self.mode != "parallel" or len(runs) < 2:
            from fastmdxplora.simulation.resume import extend_study

            from fastmdxplora.simulation.stopping import extension_begins, to_begin_another

            device = str(self.devices[0]) if self.devices else None
            answers = []
            with _within_the_rounds():
                for run in runs:
                    if not to_begin_another():
                        # A stop asked in the round: no further run begun.
                        break
                    extension_begins(run)
                    # To a length only when asked: an extension by one is
                    # called as it always was.
                    answers.append(extend_study(
                        run, more_ns=more_ns, device_index=device,
                        **({"total_ns": total_ns} if total_ns is not None else {})))
                    if not answers[-1].get("ok"):
                        break
            return answers
        workers = min(self._resolve_workers(), len(runs))
        pool = ProcessPoolExecutor(
            max_workers=workers, mp_context=get_context("spawn"),
            initializer=_give_this_worker_its_share,
            initargs=(_threads_for_each(workers),))
        stop = _StudyStop(pool, folder=self.output_dir)
        watch = _BreakWatch(pool, stop, self.output_dir)
        try:
            stop.__enter__()
            from concurrent.futures.process import BrokenProcessPool

            from fastmdxplora.simulation.stopping import extension_begins, to_begin_another

            # Handed out as workers free, as the study's first runs are
            # (`submit_next`): all handed at once, the pool queued those not
            # yet running where a stop could not reach them, and each began
            # after the stop, "stop now" too.
            answers: dict[int, dict[str, Any]] = {}
            pending: dict[Any, int] = {}
            begun = 0

            def hand_one() -> bool:
                nonlocal begun
                if begun >= len(runs) or stop.requested or not to_begin_another():
                    return False
                if _a_worker_ended(pool):
                    _wake_the_pool(pool)
                    return False
                try:
                    future = pool.submit(_extend_one, str(runs[begun]), more_ns,
                                         self._device_for_worker(begun), total_ns)
                except (BrokenProcessPool, RuntimeError):
                    # Broken, or shut down, since the look above: not begun.
                    return False
                if (stop.requested or not to_begin_another()) and future.cancel():
                    # A stop asked as it was handed out, before a worker took
                    # it: not begun. One a worker took already cannot be
                    # called back; the stop came to that worker while it was
                    # idle, so it goes on until a second stop.
                    return False
                # Recorded begun once handed out: one refused at the hand-out
                # was recorded begun and read "did not finish".
                extension_begins(runs[begun])
                pending[future] = begun
                begun += 1
                return True

            for _ in range(workers):
                if not hand_one():
                    break
            while pending:
                finished, _waiting = wait_for_any(pending, timeout=0.25,
                                                  return_when=FIRST_COMPLETED)
                for future in finished:
                    index = pending.pop(future)
                    try:
                        answers[index] = future.result()
                    except BrokenProcessPool as exc:
                        # A worker ended abruptly (killed, out of memory): every
                        # run's future gets this, whichever worker it was, so no
                        # run is named by it (`stopping._the_round_stopped`).
                        answers[index] = {"ok": False, "stage": None, "lost": True,
                                          "error": f"{type(exc).__name__}: {exc}"}
                    except Exception as exc:  # noqa: BLE001 - said in the record
                        answers[index] = {"ok": False, "stage": "simulation",
                                          "error": f"{type(exc).__name__}: {exc}"}
                    hand_one()
            # The runs begun, in order; one never begun after a stop has no
            # answer, as one after another (`stopping` says it never began).
            answers = [answers[index] for index in range(begun)]
            return answers
        finally:
            # The study's listener still listening while its workers end.
            try:
                _shut_down(pool, stop, folder=self.output_dir, watch=watch)
            finally:
                stop.__exit__(None, None, None)

    @staticmethod
    def _report_again(run: Path) -> None:
        """A run's report once more: for a study of one run, now that the
        record of how long it ran and why is complete (each extension
        rewrote it, but before the round that decided to stop); for a
        replica, from its records as the start its replicas share left
        them. Only the report is recorded as run: a run given `setup_from`
        was recorded as set up again, at the time of the report. A stop now
        heard as it is written goes on to the study (`runner.StopNow`), the
        run named on it as ``report_cut``: its phase recorded it stopped,
        and the study ended "Batch complete", exit 0, its report removed."""
        import yaml

        from fastmdxplora import FastMDXplora
        from fastmdxplora.simulation import runner as _runner

        run = Path(run)
        resolved = run / "resolved_config.yml"
        try:
            kept = resolved.read_bytes()
            config = yaml.safe_load(kept) or {}
        except (OSError, yaml.YAMLError) as exc:
            logger.warning("The report was not written again: %s", exc)
            return
        from fastmdxplora.config.recorded import as_a_record

        # Its record, given to the run as a Config.
        config = as_a_record(config)
        manifest = _json_or_none(run / "manifest.json")
        config = {key: value for key, value in config.items() if key != "exclude_phase"}
        config["output"] = str(run)
        config["include_phase"] = ["report"]
        before = _runner._stops_now

        def put_back(now: Any = None) -> None:
            # The record of what the study ran, not of this one step, its
            # config whole or not at all; a report phase a stop now cut said
            # stopped (the phase was left out of it, what it wrote before
            # removed).
            _put_in_place_bytes(resolved, kept)
            _only_the_report_recorded(run / "manifest.json", manifest)
            if now is not None:
                _the_report_recorded_stopped(run / "manifest.json", now)
            put.append(now)

        put: list = []
        now = None
        try:
            try:
                FastMDXplora(config_data=config, output_dir=str(run)).explore(force=True)
            except Exception as exc:  # noqa: BLE001 - the runs and the record stand
                logger.warning("The report was not written again: %s", exc)
            finally:
                if _runner._stops_now != before:
                    now = _runner._the_last_stop_now()
                put_back(now)
            if now is not None:
                raise now
        except _runner.StopNow as heard:
            # Here or as its records were put back, which a stop now cut: put
            # back again, a further stop being that one (`now_under_way`).
            heard.report_cut = run
            if not put or put[-1] is None:
                put_back(heard)
            raise

    # ------------------------------------------------------------------
    def _maybe_aggregate_members(self) -> None:
        """One table across the members, written beside the manifest.

        Separate from the comparison report, which overlays series. This
        collects what each member concluded -- its recorded means and the
        error it claimed for them -- and, for a seed sweep, sets those
        errors against the spread the replicas actually show. That
        comparison is the only check a reported uncertainty gets.
        """
        import json as _json

        from fastmdxplora.batch.aggregate import aggregate_members

        try:
            summary = aggregate_members(self.output_dir)
        except Exception as exc:  # noqa: BLE001 - a summary must not
            # take the campaign down with it: every member's own results
            # are already on disk and are the thing worth keeping.
            logger.warning("Could not aggregate members: %s", exc)
            return
        finally:
            # Replicas' means are written again from the start they share
            # (`stopping.share_the_start`), here or by the stopping rule,
            # after each run wrote its report: seed 1's report said 0.07415
            # nm over all 100 frames while its record said 0.0799 nm over
            # frames 38-99. Each run's report is written again from its
            # records as they end.
            write_the_reports_again(self.output_dir)

        destination = Path(self.output_dir) / "members.json"
        destination.write_text(
            _json.dumps(summary, indent=2), encoding="utf-8")

        if summary.get("refused"):
            return
        for name, entry in summary.get("analyses", {}).items():
            note = entry.get("calibration")
            if note and "too tight" in note:
                logger.warning("%s: %s", name, note)

    # ------------------------------------------------------------------
    def _maybe_prepare_once(self, include, exclude) -> Path | None:
        """Prepare the system once for a set of umbrella windows.

        Seven windows of one real study came out with 37,212, 37,254, 37,436
        and 37,445 atoms: four different systems for one measurement. The
        windows are the same molecule held at different points along a
        coordinate, so they should be the same molecule. Unseeded, setup does
        not place hydrogens and ions the same way twice, and a system
        arranged differently between windows is noise in the free energy
        rather than physics; sharing one preparation also saves the time.

        A window is not a system of its own, so it does not get a system of
        its own. Preparing seven times was also seven times the work.

        Only for a study whose runs are one measurement. An ordinary campaign
        is untouched: different systems *are* different systems, and one
        preparation shared between them would be wrong rather than efficient.
        """
        if not self._is_umbrella:
            return None

        wanted = set(include) if include else {"setup", "simulation",
                                               "analysis", "report"}
        # Asked only to prepare, the study prepares the one system its
        # windows share, and stops there: seeding the windows is simulation,
        # and a pull is hours of it. Each window prepared a system of its own
        # instead, a box of water per window, which is what sharing exists to
        # prevent; and a budget, which prepares first and prices the rest on
        # what was prepared, found no system to price and refused every
        # umbrella study.
        only_preparing = wanted - set(exclude or []) == {"setup"}
        # A study that names a prepared system is not asking to prepare
        # another one. Preparing anyway solvates a second box, and unseeded
        # it is not the same box: the named system's frames
        # -- the seeds a study takes from a pull run in it -- then belong to
        # a different set of atoms. A real study said `setup_from`, ran with
        # the setup phase in its list, and stopped ten seconds later with
        # "the prepared system has 36075 particles and the pull's trajectory
        # has 36087". The refusal was right and the silence before it was
        # not: the setting had been ignored rather than obeyed.
        named = self._windows_share()
        named = named.get("setup_from") or named.get("prepared_from")
        if named and "setup" in wanted and "setup" not in set(exclude or []):
            if _the_system_named(named) is None:
                raise MissingResultError(
                    f"`simulation.setup_from` names {named!r}, and there is "
                    "no prepared system there: a directory holding "
                    "`system.xml`, `state.xml` and `topology.pdb`, or one "
                    "with `setup/` or `shared_setup/setup/` under it. "
                    "Preparing one instead would give this study a different "
                    "box of water from the one that setting points at, and "
                    "anything taken from it -- seeds from a pull, a frame to "
                    "start from -- would not fit."
                , code="analysis.data.absent")
            logger.info(
                "Preparing nothing: `setup_from` names %s, and this study "
                "uses that system. A second preparation would solvate a "
                "second box, the same one only with the same settings and "
                "setup seed -- so frames from the named system could belong "
                "to a different set of atoms than the one being simulated.",
                named)
            exclude = list(exclude or []) + ["setup"]
        if "setup" not in wanted or "setup" in set(exclude or []):
            # Nothing is being prepared here -- the windows are simulating
            # from something that already exists. They may still need
            # seeding, and this is the path a study takes when it reuses a
            # prepared system, which is exactly when seeding matters most.
            # Returning early without seeding meant a study could ask to be
            # seeded, say nothing, and start every window in the same place.
            # Both spellings, and this is the one that matters most: a
            # config saying `setup_from` took this path, matched nothing,
            # and started every window in the same place -- the bug this
            # branch exists to prevent, reintroduced by renaming the key
            # that reaches it.
            reused = self._windows_share()
            supplied = reused.get("setup_from") or reused.get("prepared_from")
            # Only for windows about to be simulated: their analyses or report
            # made again need no pull.
            if supplied and "simulation" in wanted - set(exclude or []):
                self._give_each_window_its_start(
                    _the_system_named(supplied) or Path(supplied))
            elif "simulation" not in wanted - set(exclude or []):
                self._leave_each_window_its_start()
            return None

        # An umbrella study is one system by the time it gets here -- expansion
        # refuses several -- but a sweep can still ask for the windows to be
        # prepared differently from one another. Sharing then would quietly
        # ignore what the sweep asked for, which is worse than preparing
        # seven times.
        preparations = self._setup_blocks()
        if len(preparations) != 1:
            logger.warning(
                "The windows are swept over %d different setup settings, so "
                "each prepares its own system.", len(preparations))
            return None

        shared = self.output_dir / "shared_setup"
        prepared = shared / "setup"
        wanted = self._what_the_windows_share_is_for()
        record = shared / "prepared_for.json"
        if _a_prepared_system_is_there(prepared):
            # With --force-overwrite, set aside by now (`_make_way_for_every_run`).
            found = self._refuse_another_shared_system()
            if found.get("read_from") == "setup record":
                logger.info(
                    "The shared system in %s was prepared before what it was "
                    "prepared from was recorded; its setup record agrees with "
                    "this study, so it is reused.", shared)
                record.write_text(json.dumps(wanted, indent=2, sort_keys=True, default=str),
                                  encoding="utf-8")
        if ((self.force or self.resume) and os.path.lexists(shared)
                and not _a_prepared_system_is_there(prepared)):
            # A half-written shared setup from an interrupted study: with
            # --force the intent is plainly to start again, and a resume
            # carries on a study whose setup never finished; leaving the
            # remains there means the preparation refuses its own directory.
            from fastmdxplora.replaced import remove

            remove(shared)
        if not _a_prepared_system_is_there(prepared):
            print("\nPreparing one system for every window\n" + "=" * 40)
            first = self.run_specs[0]
            result = _execute_run(
                first.to_dict(), str(shared), ["setup"], None,
                self.verbose, None, quiet=False, force=self.force,
            )
            if result.status == "error" or not _a_prepared_system_is_there(prepared):
                self._stopped_as_it_prepared = _was_stopped(result)
                # Every window would fail the same way, one after another,
                # for hours. Say it once here instead.
                raise MissingResultError(
                    "The system could not be prepared, so there is nothing "
                    f"for the windows to simulate: {result.message or prepared}"
                , code="analysis.data.absent")
            record.write_text(json.dumps(wanted, indent=2, sort_keys=True, default=str),
                              encoding="utf-8")

        # Outside the block that prepares, because the selections need
        # checking against whatever system the windows will use -- and a
        # study re-run with --force finds one already there and prepares
        # nothing. Inside, this checked only freshly prepared systems, which
        # is the one case where the author has just seen the structure built.
        _check_selections_against(
            prepared, self.run_specs[0].options.get("simulation") or {})

        if not only_preparing:
            self._give_each_window_its_start(prepared)
        return prepared

    # ------------------------------------------------------------------
    def _give_each_window_its_start(self, prepared: Path) -> None:
        """Point every window at the system it begins from.

        One place, because there are two ways to arrive here -- a system
        prepared just now, or one named by `prepared_from` and reused -- and
        a seeded study must behave the same either way. It did not: seeding
        lived on one of those paths, so asking to reuse a prepared system
        silently turned seeding off.
        """
        seeds = self._maybe_seed_the_windows(prepared)
        self._give_each_window_its_cone()
        for spec in self.run_specs:
            simulation = dict(spec.options.get("simulation") or {})
            index = (simulation.get("umbrella") or {}).get("index")
            mine = seeds.get(int(index)) if index is not None else None
            # Under both its names: a run reads `setup_from` first, so a study
            # that named its prepared system there had every window begin from
            # that one structure, its seeds made and used by nothing.
            simulation["prepared_from"] = simulation["setup_from"] = str(mine or prepared)
            # A window does not pull. The block travels with the study so
            # `_maybe_seed_the_windows` can find it; leaving it on the window
            # would have every one of them drag the ligand out again while
            # restrained at a fixed point.
            simulation.pop("steered", None)
            spec.options["simulation"] = simulation

    # ------------------------------------------------------------------
    def _leave_each_window_its_start(self) -> None:
        """Name the start each window has, where none is to be simulated.

        A report writes each window's record. One that had not begun was
        written with the study's pull in it and the system all of them share,
        and could not be resumed: steered and held in a window at once. A
        window that began keeps the start its own record names, whatever
        seeds are there: an earlier version could begin it elsewhere.
        """
        import yaml

        self._give_each_window_its_cone()
        shares = self._windows_share()
        seeded = shares.get("steered") or (shares.get("umbrella") or {}).get("seed_from")
        for spec in self.run_specs:
            simulation = dict(spec.options.get("simulation") or {})
            index = (simulation.get("umbrella") or {}).get("index")
            if index is None:
                continue
            simulation.pop("steered", None)
            run = self._run_output_dir(spec)
            try:
                its = (yaml.safe_load((run / "resolved_config.yml").read_text(
                    encoding="utf-8")) or {}).get("simulation") or {}
                start = its.get("setup_from") or its.get("prepared_from")
            except (OSError, yaml.YAMLError, AttributeError):
                start = None
            seed = self.output_dir / "seeds" / f"window-{int(index):02d}"
            if not (run / "simulation").is_dir():
                # Not begun: its seed, or the system all the windows share.
                # Its record is of an earlier report, which knew neither, and
                # carried on with no start it prepared a system of its own,
                # another box of water in one free energy.
                shared = self.output_dir / "shared_setup" / "setup"
                named = simulation.get("setup_from") or simulation.get("prepared_from")
                if seeded and _a_prepared_system_is_there(seed):
                    start = str(seed)
                elif named or _a_prepared_system_is_there(shared):
                    start = str(named or shared)
            if start:
                simulation["prepared_from"] = simulation["setup_from"] = str(start)
            spec.options["simulation"] = simulation

    # ------------------------------------------------------------------
    def _give_each_window_its_cone(self) -> None:
        """Hand the measured cone to every window, and to the analysis.

        A study that writes `cone: auto` has asked for an angle and an axis it
        does not know yet. The pull that seeds the windows supplies both, and
        `_maybe_seed_the_windows` has just written the measurement down. Here
        it stops being a file and becomes the restraint: the concrete angle
        and the atoms it opens away from, on every window's block.

        Written onto the expanded systems as well as onto the run specs,
        because that is where the analysis rebuilds the plan from -- and the
        correction the cone costs is several kJ/mol on the answer, so a
        recombination that read `auto` would have nothing to correct by.
        """
        from fastmdxplora.simulation.umbrella import ConeToMeasure

        plan = self._window_set()
        if plan is None or not isinstance(plan.cone, ConeToMeasure):
            return

        measured = self.output_dir / "seeds" / "cone.json"
        if not measured.is_file():
            # Nothing to hand over. Left to the window to refuse, where the
            # message can say what a measured cone needs -- a pull -- instead
            # of this one saying a file is missing.
            return
        record = json.loads(measured.read_text(encoding="utf-8"))
        block = {key: record[key] for key in
                 ("half_angle_deg", "force_constant", "axis_selection",
                  "axis_atoms") if key in record}

        for entry in (self._raw or {}).get("systems") or []:
            window = ((entry.get("simulation") or {}).get("umbrella")
                      if isinstance(entry, dict) else None)
            if window and window.get("cone"):
                window["cone"] = dict(block)
        for spec in self.run_specs:
            simulation = dict(spec.options.get("simulation") or {})
            window = dict(simulation.get("umbrella") or {})
            if not window.get("cone"):
                continue
            window["cone"] = dict(block)
            simulation["umbrella"] = window
            spec.options["simulation"] = simulation

    # ------------------------------------------------------------------
    def _maybe_seed_the_windows(self, prepared: Path) -> dict[int, str]:
        """Start each window where it belongs, from a steered pull.

        Empty where the study did not ask for it, and every window then
        shares the one prepared state as before.

        Two ways to ask, because there are two situations. A `steered` block
        beside the `umbrella` one means *pull, then seed*: one config, one
        command, which is the case this exists for. `umbrella.seed_from`
        naming a finished pull means *reuse that one*, which matters because
        retuning the spacing or the force constant should not cost another
        pull -- the windows change, the pathway does not.

        The pull runs from the same prepared system the windows will use.
        Seeds are positions in a particular `system.xml`, and positions from
        a second preparation belong to a different arrangement of water.
        """
        from fastmdxplora.simulation.metadynamics import (
            with_general_selection_names,
        )
        from fastmdxplora.simulation.seeding import seed_windows
        from fastmdxplora.simulation.umbrella import ConeToMeasure

        raw = self._raw or {}
        from fastmdxplora.simulation.seeding import (
            cut_short,
            the_pull_asked_for,
            the_pull_s_settings,
        )

        pull_spec = the_pull_asked_for(raw)
        plan = self._window_set()
        if plan is None:
            return {}

        # The first window's own settings, not the study's block: a system's
        # block or a sweep of one value can give the windows a temperature
        # the study's does not hold, and the pull ran at the study's.
        simulation = self._windows_share()
        first_window = simulation.get("umbrella") or {}
        reuse = first_window.get("seed_from")
        if not pull_spec and not reuse:
            return {}

        pull_output = (Path(reuse) if reuse
                       else self.output_dir / "seed_pull")
        self._refuse_a_pull_still_running(pull_output, named=bool(reuse))
        cut = cut_short(pull_output)
        # Not where every window is run again: they are still there now, and
        # were started from the old seeds, whatever centres are asked for.
        seeded = (self._windows_seeded_already()
                  if cut is not None and not self.force else None)
        if seeded is not None:
            from fastmdxplora.simulation.umbrella import windows_not_from_their_seeds

            if windows_not_from_their_seeds(self._window_folders(), self.output_dir / "seeds"):
                # They did not begin from it at all, which is said, with what
                # mends it, as they are recombined.
                return seeded
            logger.warning(
                "The pull that started the windows %s, so those past where it got started from "
                "its last frames. They have all begun, so nothing is pulled again; "
                "`fastmdx explore` with --force-overwrite pulls and runs them again.", cut)
            return seeded
        if cut is not None and reuse:
            raise MissingResultError(
                f"`umbrella.seed_from` names a pull that {cut}: {pull_output}. The windows past "
                "where it got would start from its last frames. Name a pull that ran to its "
                "end, or leave `seed_from` out and give `steered` beside `umbrella`.",
                code="simulation.seed.unusable")
        if cut is not None:
            # A pull is not carried on: its anchor moves by the step number.
            self._set_the_cut_pull_aside(pull_output, cut)
        if pull_spec and not _a_pull_is_there(pull_output):
            print("\nPulling once, to start every window where it belongs\n"
                  + "=" * 52)
            # `to_dict()` nests the phase blocks under "options", which is
            # where `_execute_run` reads them. Assigning `options["simulation"]`
            # put a key at the top level that nothing reads and left the
            # window's own block in place -- so the pull ran as umbrella
            # window 0, restrained at 0.4 nm, dragging nothing anywhere.
            options = dict(self.run_specs[0].to_dict())
            options["run_id"] = "seed-pull"
            carried = the_pull_s_settings(raw)
            carried["prepared_from"] = str(prepared)
            carried["steered"] = pull_spec
            # Every atom, overriding whatever the study saves elsewhere. A
            # trajectory defaults to "not water" because water is ten times
            # the file for questions nobody is asking -- but a seed is a
            # complete set of positions, and a frame without solvent cannot
            # produce one. Taking the water from the prepared system instead
            # would put bound-state solvent where the ligand now is.
            carried["save_selection"] = "all"
            options["options"] = dict(options.get("options") or {})
            options["options"]["simulation"] = carried
            result = _execute_run(
                options, str(pull_output), ["simulation"], None,
                self.verbose, None, quiet=False, force=self.force,
            )
            if result.status == "error":
                self._stopped_as_it_prepared = _was_stopped(result)
                raise MissingResultError(
                    "The pull that seeds the windows did not finish, so "
                    "there are no starting structures to take: "
                    f"{result.message or pull_output} To go on, "
                    + (f"`fastmdx resume {self.output_dir}`"
                       if (self.output_dir / "batch_manifest.json").is_file()
                       else "give `fastmdx explore` its config again")
                    + ": the system prepared is used as it is, and the pull is run again "
                      "from its start."
                , code="analysis.data.absent")

        centres = [w.centre for w in plan.windows]
        # The seeder has to read the same config the PLUMED builder reads.
        # `with_general_selection_names` is what turns the general
        # `select_atoms` into whichever role name a variable uses, and it
        # runs inside `plan_from_config` -- so the pull was translated and
        # this was not. A study written with `select_atoms`, which is the
        # spelling the documentation leads with, therefore pulled for two
        # and a half hours and then found nothing here to measure against.
        #
        # Two readers of one block again, which is what patch 0038 was
        # about. The line below it already carried the lesson for the
        # ligand and not for the selection.
        window = with_general_selection_names(
            dict(first_window),
            str(first_window.get("collective_variable", "")).lower())
        seeds = seed_windows(
            pull_output, prepared, centres, self.output_dir / "seeds",
            # Either spelling: the umbrella block accepts both, so the
            # thing reading it has to as well.
            ligand_resname=str(window.get("ligand_resname")
                               or window.get("ligand_name") or ""),
            site_selection=str(window.get("site_selection") or ""),
            temperature_K=plan.windows[0].temperature_K,
            # `or 0` turned an unset seed into 0, which OpenMM reads as a
            # request to choose one: the first window's velocities were
            # drawn afresh every time while the rest were seeded.
            random_seed=_the_seeder_s_seed(
                the_pull_s_settings(raw).get("random_seed")),
            # Measured here, off the trajectory the seeder has already
            # opened. The pull is the one continuous path from the site to
            # bulk, so it is where the way out is visible -- and reading it
            # twice would mean loading tens of thousands of atoms twice.
            #
            # A cone the study stated is handed over too, unmeasured. The
            # seeder does not need it to build a seed; it needs it to check
            # one, because a window seeded outside its own wall starts with
            # the wall pushing and no later gate can see that it did.
            cone=(plan.cone.as_asked()
                  if isinstance(plan.cone, ConeToMeasure)
                  else plan.cone.as_record() if plan.cone is not None
                  else None),
        )
        record = self.output_dir / "seeds" / "seeds.json"
        record.write_text(
            json.dumps({"pull": str(pull_output),
                        "seeds": [s.as_record() for s in seeds]}, indent=2),
            encoding="utf-8")
        return {s.index: s.directory for s in seeds}

    # ------------------------------------------------------------------
    def _window_set(self) -> Any:
        """The umbrella's windows, each at the settings its run is given, or
        None where this is no umbrella study."""
        from fastmdxplora.simulation.umbrella import plan_from_expanded

        return plan_from_expanded(self._raw or {})

    def _windows_share(self) -> dict[str, Any]:
        from fastmdxplora.simulation.umbrella import what_the_windows_share

        return what_the_windows_share(self._raw or {})

    def _has_several_window_sets(self) -> bool:
        """Whether a sweep ran every window once for each of its values: a
        new study is refused for it, one begun before is not."""
        from fastmdxplora.simulation.umbrella import windows_given_twice

        return windows_given_twice(spec.options.get("simulation") for spec in self.run_specs)

    def _window_folders(self) -> dict[int, Path]:
        """Where each window's run went, by its index, from the same method
        that put it there: reconstructing the path from the output directory
        got both the "runs" level and the slugged identifier wrong."""
        folders: dict[int, Path] = {}
        for spec in self.run_specs:
            block = (spec.options.get("simulation") or {}).get("umbrella") or {}
            if block.get("index") is not None:
                folders[int(block["index"])] = self._run_output_dir(spec)
        return folders

    # ------------------------------------------------------------------
    def _windows_seeded_already(self) -> dict[int, str] | None:
        """Where each window started, once every one has begun from its seed:
        nothing is left to pull for, whatever became of the pull since. None
        while a window has yet to run."""
        if not all((self._run_output_dir(spec) / "simulation" / "COLVAR").is_file()
                   for spec in self.run_specs):
            return None
        found = {}
        for spec in self.run_specs:
            window = (spec.options.get("simulation") or {}).get("umbrella") or {}
            index = int(window.get("index") or 0)
            found[index] = str(self.output_dir / "seeds" / f"window-{index:02d}")
        return found if all(Path(where).is_dir() for where in found.values()) else None

    # ------------------------------------------------------------------
    def _refuse_a_pull_still_running(self, pull: Path, *, named: bool = False) -> None:
        """Refuse, before anything moves, where another process runs the pull:
        its folder was moved from under it. ``named``: another study's, given
        to `umbrella.seed_from`."""
        from fastmdxplora.simulation.resume import _still_running, elsewhere_until

        if _still_running(pull):
            raise StudyError(
                f"The pull that starts the windows is still running, in {pull}. "
                "Run the study again once it has ended.", code="environment.path.exists")
        going = elsewhere_until(pull)
        if going is None:
            return
        where, last, until = going
        # Not `resume --taken-over` on the pull: a pull is not carried on.
        raise StudyError(
            f"The pull that starts the windows, in {pull}, was running {where}, which cannot be "
            f"asked from here: its records were last written at {last}. Run the study again "
            f"after {until}"
            + (", or once it has ended there." if named else
               ". If it has ended there, it can be run again now: move that folder out of the "
               "study first."), code="environment.path.exists")

    # ------------------------------------------------------------------
    def _set_the_cut_pull_aside(self, pull: Path, cut: str) -> None:
        """Move a pull that did not reach its end to ``superseded/``, and say
        so, for it to be run again."""
        import shutil
        from datetime import datetime, timezone

        aside = self.output_dir / "superseded"
        aside.mkdir(parents=True, exist_ok=True)
        moved = aside / f"{pull.name}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
        shutil.move(str(pull), str(moved))
        print(f"\nThe pull that starts the windows {cut}, and a pull cannot be carried on. "
              f"It is run again from its start; what it wrote is in {moved.relative_to(self.output_dir)}")

    # ------------------------------------------------------------------
    def _maybe_build_pmf(self, *, bootstrap_resamples: int | None = None) -> None:
        """Recombine umbrella windows once they have all run.

        The windows are ordinary runs, so nothing before this point knows
        they belong together. Here is where they have all finished and the
        set is visible -- and where the overlap between them can be checked,
        which is the thing that decides whether a free energy exists at all.

        ``bootstrap_resamples`` is the one knob a caller may need and had no
        way to reach. A study pays for it: on seventeen windows of three
        thousand samples the curve itself takes 0.04 s and the two hundred
        resamples behind its error bar take 13.6, and with a binding free
        energy riding along there are two hundred of those too. That is the
        right default for a study, whose curve is worth an interval, and the
        wrong one for a caller exercising the recombination rather than the
        statistics. Every other caller in the tree already says a number
        here -- 0, 8, 20, 25, 30, 40 -- because `compute_pmf` takes one
        directly; this path was the only one that could not, so the only
        test that takes it was paying two hundred resamples to check a
        directory name. `None` takes the study's own count, which its
        umbrella block sets as `bootstrap_resamples`.
        """
        import json

        from fastmdxplora.simulation.umbrella import (
            as_a_config_block,
            collect_samples,
            compute_pmf,
            design_from_a_pilot,
            several_window_sets,
            windows_not_from_their_seeds,
            windows_of_other_systems,
            windows_run_otherwise,
        )

        # Rebuilt from the runs rather than carried in the config: a config is
        # what a user wrote, not a place to hide state, and validation
        # rightly refused an extra key when this was smuggled through one.
        plan = self._window_set()
        if plan is None:
            return

        directories = self._window_folders()
        several = self._has_several_window_sets()
        differ = [] if several else windows_run_otherwise(directories, plan)
        temperatures = [] if several else sorted({w.temperature_K for w in plan.windows})
        try:
            if several:
                raise _WindowsRanOtherwise(several_window_sets(self.run_specs))
            if len(temperatures) > 1:
                raise _WindowsRanOtherwise(
                    "The windows are not all at one temperature ("
                    + ", ".join(f"{t:g} K" for t in temperatures) + "), and a free "
                    "energy is recombined at one. Give them one "
                    "`simulation.temperature_K` and run those at another again "
                    "with --rerun-window.")
            if differ:
                raise _WindowsRanOtherwise(
                    "The windows did not all run with the settings the config "
                    "now gives them: " + "; ".join(differ) + ". Each window is "
                    "recombined with the spring it is given, so a free energy "
                    "from these would be shifted by the difference. Restore "
                    "the settings they ran with, or run those windows again "
                    "with --rerun-window.")
            # The plan's fraction, not the function's default: a study
            # that asked to discard a third and quietly got a fifth
            # would report the third in `pmf.json` and have used the
            # other number to build the histograms.
            samples = collect_samples(
                directories,
                equilibration_fraction=plan.equilibration_fraction)
        except (FileNotFoundError, _WindowsRanOtherwise) as exc:
            # Some window did not produce sampling. Recorded rather than
            # raised: the runs that did work are still on disk and worth
            # keeping.
            payload = {"pmf": None, "refused": str(exc),
                       "plan": plan.as_record()}
        else:
            # Each window's own: read from the study's block alone, one that
            # its system's block set was missed, and 300 K used for it.
            temperature = plan.windows[0].temperature_K
            # The binding free energy rides along on the recombination's own
            # resamples. Without this it is the one headline number the study
            # produces with no statistical uncertainty at all -- only a
            # sensitivity to where the bound state is cut, which is a
            # different quantity and reads as an error bar if it is the only
            # bar there.
            #
            # Uncorrected on purpose: the cone correction and the
            # standard-state term are constants, so they move the interval
            # without widening it, and computing them per resample would mean
            # resolving the cone thirty thousand times for no change in the
            # spread.
            # Where the windows' centres are, so W's minimum is searched
            # there and not in a sparse end bin beyond them.
            span = (min(w.centre for w in plan.windows),
                    max(w.centre for w in plan.windows))

            def _binding_from(where, curve, _t=temperature, _span=span):
                from fastmdxplora.simulation.binding import binding_free_energy

                # The tail is judged once, on the real curve, against these
                # same resamples; a resample judged on its own would be
                # refused by its own noise, and the interval would be made of
                # the resamples whose tails happened to be flattest.
                return binding_free_energy(
                    where, curve, temperature_K=_t, covered_nm=_span,
                    judge_the_bulk=False).get("delta_g_kjmol")

            wants_binding = _the_coordinate_has_a_volume(plan)
            # The caller's count, else the study's own (its umbrella block's
            # `bootstrap_resamples`, two hundred unless it says otherwise).
            how_many = {"bootstrap_resamples": int(
                plan.bootstrap_resamples if bootstrap_resamples is None
                else bootstrap_resamples)}
            payload = compute_pmf(samples, plan, temperature_K=temperature,
                                  also=_binding_from if wants_binding else None,
                                  **how_many)
            payload["plan"] = plan.as_record()

            # What these windows say the study should have been. Every
            # window measures the gradient where it came to rest, and the
            # gradient fixes both settings a study has to choose, so a run
            # that has just finished can size the next one -- a short set of
            # windows run deliberately as a pilot, or this one.
            #
            # Computed whether the study passed or refused, and especially
            # when it refused: a refusal that says which windows slid is
            # worth less than one that comes with the design that holds
            # them. It sits in a `try` because it is advice, and a study
            # that produced a free energy must not lose it to a failure in
            # the paragraph recommending the next study.
            try:
                payload["next_study"] = design_from_a_pilot(
                    samples, plan, temperature_K=temperature,
                    # The curve where this study produced one: its slope is
                    # the same gradient the windows measure, with every
                    # window's sampling behind it instead of one window's
                    # median. A study that refused has none, and then the
                    # windows' own displacements are what there is.
                    curve=((payload["pmf"]["coordinate"],
                            payload["pmf"]["free_energy_kjmol"])
                           if payload.get("pmf") else None))
            except (ValueError, ZeroDivisionError) as exc:
                payload["next_study"] = {"not_designed": str(exc)}

            # A binding free energy only where there is a free energy to
            # take it from. The overlap and sampling gates decide that, and
            # this sits behind them rather than beside them: a number
            # integrated over a curve stitched across a gap would be the
            # most quotable thing the study produced and the least
            # supported. Attempted only for a ligand-distance coordinate,
            # since the standard-state correction is about the volume a
            # ligand gives up and means nothing along a torsion.
            if _a_binding_free_energy_belongs_here(payload, plan):
                from fastmdxplora.simulation.binding import (
                    binding_free_energy)

                # The cone the windows ran under, and the measurement the
                # correction for it rests on. A wall that bit where the bound
                # state is has removed part of the population the integral is
                # over, so the number it pushed is read off the runs rather
                # than assumed to be zero.
                from fastmdxplora.simulation.umbrella import (
                    cone_the_windows_ran_under,
                    wall_bias_by_window,
                )

                # What the windows ran under, not what the config asked for.
                # A cone measured from the pull was never written in the
                # config at all, and a config edited since the windows
                # finished would correct by a cone that did not run.
                cone = cone_the_windows_ran_under(directories)
                # Every window's, so the wall is judged up to the cutoff the
                # integral picks rather than a range fixed before the curve
                # is read.
                wall = (None if cone is None
                        else wall_bias_by_window(directories, plan))
                if plan.cone is not None and cone is None:
                    # Asked for a cone and no window recorded one. The
                    # correction is worth several kJ/mol, so a number without
                    # it is not the same number -- said, rather than quietly
                    # produced.
                    payload["binding"] = {"refused": (
                        "This study asked for a cone and no window recorded "
                        "one, so how much room the bulk state gave up is not "
                        "known. Without it a binding free energy would be too "
                        "negative by kT ln(4 pi / Omega) and there is nothing "
                        "here to say what Omega was.")}
                else:
                    payload["binding"] = binding_free_energy(
                        payload["pmf"]["coordinate"],
                        payload["pmf"]["free_energy_kjmol"],
                        temperature_K=temperature, covered_nm=payload.get("covered"),
                        cone=cone, wall_bias_kjmol=wall,
                        resampled=payload.get("derived"),
                        errors_kjmol=(payload["pmf"].get("uncertainty") or {})
                        .get("standard_error"),
                        resample_curves_kjmol=(
                            payload["pmf"].get("uncertainty") or {})
                        .get("resample_curves_kjmol"),
                        bulk_fixed_because=(
                            "the study ran no bootstrap "
                            "(`bootstrap_resamples: 0`)"
                            if not how_many["bootstrap_resamples"] else None),
                    )
                    payload["binding"] = self._with_the_reference_checked(
                        payload["binding"], payload["pmf"], plan, directories,
                        temperature=temperature, cone=cone)
                if (payload["binding"].get("refused")
                        and isinstance(payload.get("derived"), dict)):
                    # The resamples' statistic is the uncorrected number and
                    # rides along unjudged, so a study whose binding free
                    # energy was refused would otherwise still show one here.
                    payload["derived"] = {
                        "value": None,
                        "note": ("The binding free energy was refused (see "
                                 "`binding.refused`), so its resamples' "
                                 "interval is not given.")}

        # Only where the study asks for a pull: `seeds/` stays in the folder of
        # one run again without it.
        shared = self._windows_share()
        window = shared.get("umbrella") or {}
        astray = (windows_not_from_their_seeds(directories, self.output_dir / "seeds")
                  if shared.get("steered") or window.get("seed_from") else [])
        if astray:
            payload["not_from_their_seeds"] = astray
        others = None if several else windows_of_other_systems(
            directories, self.output_dir / "shared_setup" / "setup")
        if others:
            payload["other_systems"] = others
        if astray and several:
            payload["refused"] += (
                " Its windows did not begin from the starts its pull made (a fault of "
                "earlier versions), so each value is better run again as a study of its own.")
        destination = Path(self.output_dir) / "pmf.json"
        # Strict JSON: a NaN or an infinity is saved as null, which jq and a
        # browser's JSON.parse read, where the bare tokens refuse the file.
        destination.write_text(
            json.dumps(_finite_or_null(payload), indent=2, allow_nan=False),
            encoding="utf-8")

        # Cleared before anything is drawn, so a refusal cannot leave the
        # previous run's figure in place. `--force` clears the run
        # directories and not this one, so a study that refused where the
        # last one succeeded kept a plot from a different set of windows --
        # and the comparison report beside it linked to that plot as though
        # it were this study's result.
        self._clear_previous_drawing()
        drawn = None if payload.get("refused") else self._draw_pmf(destination)

        # Printed rather than sent to a presenter this class does not have.
        # The `getattr` chain here looked for `_presenter` and `presenter`,
        # and a BatchExplorer has neither, so the free energy -- the result
        # the whole study exists for -- was computed, written and drawn in
        # silence while the comparison of the windows' restrained
        # trajectories announced itself on the line below.
        if payload.get("refused"):
            print("Free energy:    not computed -- "
                  + payload["refused"].split(". ")[0].rstrip("."))
        else:
            drawn_note = f", plotted in {drawn.parent.name}/" if drawn else ""
            print(f"Free energy:    {destination}{drawn_note}")
            from fastmdxplora.simulation.umbrella import the_barrier_in_a_line

            barrier_line = the_barrier_in_a_line(payload)
            if barrier_line:
                print(f"Barrier:        {barrier_line}")
        from fastmdxplora.simulation.umbrella import (
            said_of_other_systems,
            said_of_starts_not_used,
        )

        systems = said_of_other_systems(payload, self.output_dir)
        if systems:
            print("Systems:        " + systems)
        starts = "" if several else said_of_starts_not_used(payload, self.output_dir)
        if starts:
            print("Starts:         " + starts)
        for line in _what_the_binding_says(payload.get("binding")):
            print(line)

        # Printed when the study refused, or when it passed with windows off
        # their centres -- the two cases where the person is about to choose
        # settings for another run. A study where everything held prints
        # nothing and leaves the design in `pmf.json`.
        design = payload.get("next_study") or {}
        if design.get("centres") and (payload.get("refused")
                                      or payload.get("drifted")):
            print(f"Next study:     {design['n_windows']} windows from these "
                  f"windows' own gradients, "
                  f"{design['covers'][0]:g} to {design['covers'][1]:g}, "
                  f"worst overlap {design['worst_predicted_overlap']:.2f} "
                  "predicted")
            print(as_a_config_block(design), end="")

    def _with_the_reference_checked(self, binding: dict[str, Any],
                                    pmf: dict[str, Any], plan: Any,
                                    directories: dict[int, Any], *,
                                    temperature: float, cone: Any) -> dict[str, Any]:
        """The binding free energy, with what its reference rests on measured.

        The shell at the outer range, a membrane, the path the pull took and
        the ligand's orientation (see `simulation.reference_state`). A shell
        that is not open, or a membrane without a cone, withholds the number;
        the other two are said beside it. Advice about the number rather than
        the number itself, so a failure here leaves the number as it was and
        says the checks were not made.
        """
        from fastmdxplora.simulation.binding import BULK_RESIDUAL_KJMOL
        from fastmdxplora.simulation.metadynamics import (
            detect_ligand,
            with_general_selection_names,
        )
        from fastmdxplora.simulation.reference_state import (
            _topology_file,
            check_the_reference,
        )

        if plan.collective_variable != "ligand_distance":
            return {**binding, "reference": {"not_checked": (
                "The coordinate is a distance between two selections, not "
                "from a ligand to its site.")}}
        first = next((((spec.options.get("simulation") or {}).get("umbrella") or {})
                      for spec in self.run_specs
                      if ((spec.options.get("simulation") or {}).get("umbrella") or {})
                      .get("index") is not None), {})
        window = with_general_selection_names(dict(first), "ligand_distance")
        centres = {w.index: float(w.centre) for w in plan.windows}
        # The well is W(r)'s minimum, A(r) + 2kT ln r, which the record
        # saves; A's own minimum sits further out and can be in bulk.
        from fastmdxplora.simulation.umbrella import KB_KJ

        # Between the windows' centres, as the binding searches it.
        low = min((float(w.centre) for w in plan.windows), default=-math.inf)
        high = max((float(w.centre) for w in plan.windows), default=math.inf)
        every = [(y + 2.0 * KB_KJ * temperature * math.log(x), x)
                 for x, y in zip(pmf.get("coordinate") or [],
                                 pmf.get("free_energy_kjmol") or [])
                 if y is not None and x is not None and x > 0]
        points = [p for p in every if low <= p[1] <= high] or every
        bound_at = (binding.get("minimum_at_nm")
                    or (min(points)[1] if points else None))
        bulk_from = binding.get("bulk_from_nm")
        if bound_at is None or bulk_from is None:
            return binding
        try:
            resname = str(window.get("ligand_resname") or window.get("ligand_name") or "")
            if not resname:
                import mdtraj as md

                some = next(iter(directories.values()))
                resname = detect_ligand(md.load_topology(
                    str(_topology_file(some)))) or ""
            checks = check_the_reference(
                directories, centres, ligand_resname=resname,
                site_selection=str(window.get("site_selection") or ""),
                bound_at_nm=float(bound_at), bulk_from_nm=float(bulk_from),
                temperature_K=temperature, cone=cone,
                allowed_kjmol=BULK_RESIDUAL_KJMOL,
                skip=plan.equilibration_fraction)
        except Exception as exc:  # noqa: BLE001 - the number stands, unchecked, and says so
            logger.debug("The reference checks failed", exc_info=True)
            return {**binding, "reference": {"not_checked": str(exc)}}
        if cone is not None:
            checks["exit"] = (
                "The cone chose one way out. The binding free energy does not "
                "depend on which, but the barrier and the path along the "
                "curve describe that exit only.")
        if checks.get("refused") and binding.get("delta_g_kjmol") is not None:
            kept = {key: binding.get(key) for key in (
                "bulk_residual_kjmol", "bulk_from_nm", "minimum_at_nm",
                "bulk_judged", "bulk_judged_by", "bulk_worst_at_nm",
                "bulk_allowed_kjmol", "bulk_tilt_kjmol",
                "bulk_tilt_error_kjmol", "bulk_tilt_allowed_kjmol",
                "bulk_resamples_used", "bulk_error_multiplier",
                "bulk_tilt_multiplier",
                "bound_cutoff_nm", "cone", "cone_correction_kjmol",
                "cone_wall_bias_kjmol", "cone_wall_infinite",
                "cone_wall_checked_up_to_nm", "cone_wall_windows",
                "cone_wall_bit_in", "cone_wall_not_read_in",
                "cone_wall_judged", "standard_volume_nm3")}
            return {"delta_g_kjmol": None, **kept, "reference": checks,
                    "refused": checks["refused"]}
        return {**binding, "reference": checks}

    def _clear_previous_drawing(self) -> None:
        """Remove a figure from an earlier study of this directory.

        A stale plot is worse than no plot: it is the previous answer,
        presented as this one.
        """
        import shutil

        drawn = Path(self.output_dir) / "free_energy"
        if drawn.is_dir():
            shutil.rmtree(drawn, ignore_errors=True)

    def _draw_pmf(self, pmf_json: Path) -> Path | None:
        """Draw the study's free energy, beside the study.

        The PMF belongs to the study rather than to any window, and putting
        the drawing in the per-run analysis phase left it undrawn: each
        window analysed itself before the last one finished, so no window
        found a result to draw, and by the time one existed no analysis
        phase remained. The windows had each produced ten figures of their
        own restrained trajectory, and the one result the study existed for
        had none.

        Best effort, like the comparison report beside it: a study whose
        windows all succeeded must not fail here.
        """
        def unaffected(reason: object) -> None:
            logger.warning(
                "The free energy was computed and written to %s but could "
                "not be plotted (%s). The numbers are unaffected.",
                pmf_json.name, reason)

        try:
            from fastmdxplora.analysis.pmf import PMF

            analysis = PMF(output_dir=Path(self.output_dir) / "free_energy")
            result = analysis.run(None)
        except Exception as exc:  # noqa: BLE001 -- never break the study
            unaffected(exc)
            return None
        # The analysis catches a failure of its own and records it in the log
        # file, off the console, because in the analysis phase its row in the
        # results table says so. Drawn here there is no table, so the failure
        # passed in silence, and the log's "Analysis 'pmf' failed" read as if
        # the free energy had failed rather than its picture.
        if getattr(result, "status", "ok") != "ok":
            unaffected(getattr(result, "message", None) or "the analysis reported an error")
            return None
        return getattr(result, "figure_path", None)

    @contextmanager
    def _marking_for_comparison(self):
        """Mark the comparison figures if nothing checked the analyses.

        Best-effort on both counts: a config that cannot be read for a mode,
        and an environment with no matplotlib, both leave the figures
        unmarked rather than stopping a campaign that has already run.
        """
        mark = ""
        try:
            from fastmdxplora.marking import mark_for

            mark = mark_for(self._raw, "analysis")
        except Exception:  # noqa: BLE001 -- never break the batch
            logger.debug("Could not work out the mark for the comparison.")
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

    def _maybe_build_comparison(self) -> None:
        """Build the cross-run comparison report (best-effort).

        Controlled by ``execution.comparison`` (default True). A failure
        here must never fail the batch — the runs themselves succeeded.
        """
        if not self.comparison:
            return
        n_ok = sum(1 for r in self.results if r.status == "ok")
        if n_ok < 2:
            return
        try:
            from fastmdxplora.batch.compare import build_comparison_report

            # Drawn by the batch layer rather than inside a phase, so the
            # orchestrator's per-phase marking does not reach it. It
            # overlays the members' analyses, so the analysis phase's mode
            # is the one that applies -- and every run of one config shares
            # it, which is what makes a single answer the right one here.
            # Left unmarked, a campaign whose analyses nothing checked
            # would produce one figure, the summary, carrying no mark.
            with self._marking_for_comparison():
                path = build_comparison_report(self.output_dir)
            if path is not None:
                print(f"Comparison:     {path / 'comparison_report.md'}")
        except Exception as exc:  # noqa: BLE001 -- never break the batch
            logger.warning("Comparison report failed (runs are unaffected): %s", exc)

    # ------------------------------------------------------------------
    def _named_prepared_system(self, spec) -> str | None:
        """The prepared system a run's `setup_from` names, as written."""
        simulation = spec.options.get("simulation") or {}
        return simulation.get("setup_from") or simulation.get("prepared_from")

    def _setup_blocks(self) -> set[str]:
        """The distinct setup blocks across the runs, for sharing one
        preparation: windows swept over setup each prepare their own."""
        return {json.dumps(spec.options.get("setup") or {}, sort_keys=True, default=str)
                for spec in self.run_specs}

    def _one_preparation_for_every_window(self, plan: list[str]) -> bool:
        """Whether `run` would prepare one system for every umbrella window,
        as `_maybe_prepare_once` decides it."""
        return (self._is_umbrella and "setup" in plan and plan != ["setup"]
                and not any(self._named_prepared_system(s) for s in self.run_specs)
                and len(self._setup_blocks()) == 1)

    def _what_the_windows_share_is_for(self) -> dict[str, Any]:
        """What the system an umbrella's windows share is prepared from, so
        that reusing it is a checked claim. Its existence was the whole
        check, so a study re-run with pH 5.0 simulated every window in the pH
        7.4 system it had prepared before, while its resolved config said 5.0."""
        from fastmdxplora.orchestrator import _fill_setup_temperature

        setup = json.loads(next(iter(self._setup_blocks())))
        # Unset, the starting velocities' temperature is the run's: compared
        # as None, a study's own system was refused as another's.
        _fill_setup_temperature({
            "setup": setup, "simulation": self.run_specs[0].options.get("simulation") or {}})
        wanted = {"system": str(self.run_specs[0].system), "setup": setup}
        # The structure's bytes too, where it is a file: the path alone
        # passed a structure edited in place.
        digest = _file_digest(self.run_specs[0].system)
        return {**wanted, **({"structure_sha256": digest} if digest is not None else {})}

    def _refuse_another_shared_system(self) -> dict[str, Any]:
        """Refuse the shared system that is there where it is another than
        this study's; what it was prepared for, where it is this study's."""
        shared = self.output_dir / "shared_setup"
        found = _what_it_was_prepared_for(shared)
        if found is None:
            # An older shared system with neither record was reused with
            # a warning, whatever it had been prepared from.
            raise StudyError(
                f"The shared system in {shared} records neither what it was "
                "prepared from (prepared_for.json) nor its setup "
                "(setup/setup_parameters.json), so whether it is the system "
                "this study asks for cannot be checked. Re-run with "
                "--force-overwrite to prepare it again.",
                code="setup.prepared.unverifiable", path=str(shared))
        changed = _what_differs(found, self._what_the_windows_share_is_for())
        if changed:
            raise StudyError(
                f"The shared system in {shared} was prepared with different "
                f"settings from this study's ({', '.join(changed)}), so every "
                "window would simulate a system other than the one asked for. "
                + ("Restore the settings it was prepared with, or run the whole study "
                   "again: --force-overwrite in place of --rerun-window."
                   if self.rerun_windows else
                   "Re-run with --force-overwrite to prepare it again, or restore the "
                   "settings it was prepared with."),
                code="setup.prepared.mismatch", changed=changed)
        return found

    def _shared_system_differs(self) -> bool:
        """Whether the shared system there is another than this study's, or
        does not say what it was prepared from."""
        shared = self.output_dir / "shared_setup"
        if not _a_prepared_system_is_there(shared / "setup"):
            return False
        found = _what_it_was_prepared_for(shared)
        return found is None or bool(_what_differs(found, self._what_the_windows_share_is_for()))

    def _what_setup_would_do(self, spec, plan: list[str]) -> tuple[bool, str]:
        """Whether the run would skip preparing its own system, and what it
        would do instead, in words ("" where it prepares as planned)."""
        if "setup" not in plan:
            return False, ""
        named = self._named_prepared_system(spec)
        if named:
            from fastmdxplora.simulation.pipeline import (
                _a_prepared_system_sits_in,
                _as_named,
                where_a_prepared_system_sits,
            )

            # As the windows' run looks for it (`_maybe_prepare_once`).
            found = _the_system_named(named) if self._is_umbrella else None
            where = where_a_prepared_system_sits(found or _as_named(named))
            if _a_prepared_system_sits_in(where):
                return True, f"not run; simulates the system prepared in {where}"
            if self._is_umbrella:
                return True, (f"`setup_from` names {named}, where there is no "
                              "prepared system, so the study stops before any window")
            return False, (f"`setup_from` names {named}, where there is no "
                           "prepared system, so the simulation will refuse")
        if self._one_preparation_for_every_window(plan):
            return True, (f"prepared once, in {self.output_dir / 'shared_setup'}, "
                          "for every window")
        return False, ""

    # ------------------------------------------------------------------
    def dry_run(self) -> list["RunResult"]:
        """Report the plan without executing anything.

        Prints each run, its system, swept values, target output directory,
        and the phases that would execute, then returns a list of
        ``RunResult`` with status ``"planned"`` (no phases populated).
        """
        from fastmdxplora.orchestrator import RunResult, PHASES

        # Refused in the plan as it would be refused in the run.
        self._stopping_rule()
        include = self._raw.get("include_phase")
        exclude = self._raw.get("exclude_phase")
        # Compute the phase plan the same way the orchestrator would.
        if include:
            plan = [p for p in PHASES if p in include]
        elif exclude:
            plan = [p for p in PHASES if p not in exclude]
        else:
            plan = list(PHASES)

        if not self.rerun_windows:  # Those are moved aside, not written over.
            self._refuse_to_overwrite_runs(include, exclude)

        n = len(self.run_specs)
        # What each run would really do about setup, as `run` decides it: a
        # run naming a prepared system prepares nothing, and umbrella
        # windows share one preparation. The plan listed setup for every
        # run either way.
        setups = [self._what_setup_would_do(spec, plan) for spec in self.run_specs]
        plans = [[p for p in plan if p != "setup" or not skips]
                 for skips, _ in setups]
        layout = "flat" if self.is_single else "runs/<id>/"
        print("\nFastMDXplora dry run (no execution)")
        print("=" * 50)
        print(f"  runs:    {n}")
        print(f"  output:  {self.output_dir}  ({layout} layout)")
        uniform = len({(tuple(p), words) for p, (_, words) in zip(plans, setups)}) <= 1
        if uniform:
            phases = plans[0] if plans else plan
            print(f"  phases:  {' → '.join(phases) if phases else '(none)'}")
            if setups and setups[0][1]:
                print(f"  setup:   {setups[0][1]}")
        if self.mode == "parallel":
            workers = self._resolve_workers()
            print(f"  mode:    parallel ({workers} worker{'' if workers == 1 else 's'}"
                  + (f", devices={self.devices}" if self.devices else "") + ")")
            shared = self._devices_shared()
            if shared:
                print(f"           {shared}")
        else:
            print("  mode:    sequential")
        print("-" * 50)

        planned: list[RunResult] = []
        for i, spec in enumerate(self.run_specs, start=1):
            run_out = self._run_output_dir(spec)
            label = spec.run_id if not self.is_single else spec.system
            sweep = ""
            if spec.sweep_values:
                sweep = "  [" + ", ".join(
                    f"{k}={v}" for k, v in spec.sweep_values.items()) + "]"
            print(f"  [{i}/{n}] {label}{sweep}")
            print(f"          → {run_out}")
            if not uniform:
                print(f"          phases: {' → '.join(plans[i - 1]) or '(none)'}")
                if setups[i - 1][1]:
                    print(f"          setup:  {setups[i - 1][1]}")
            planned.append(RunResult(
                run_id=spec.run_id, system=spec.system, status="planned",
                output_dir=run_out, sweep_values=spec.sweep_values, phases=[],
            ))
        print("=" * 50)
        return planned

    # ------------------------------------------------------------------
    def _not_started(self, specs) -> list["RunResult"]:
        """The runs a stopped study did not start, each saying so, and what
        runs them: in a budget study's setup stage, the study run again,
        its setup first, where a resume ran setup alone."""
        from fastmdxplora.simulation.runner import run_again_before_its_price

        again = run_again_before_its_price()
        said = (f"{again[0].upper()}{again[1:]}." if again else
                f"`fastmdx resume {self.output_dir}` runs it, and carries on the runs "
                "that were stopped.")
        return [_skipped_run_result(spec, self._run_output_dir(spec),
                                    f"{NOT_STARTED_BY_A_STOP} {said}") for spec in specs]

    def _stopped_at_once(self, spec, now: BaseException) -> "RunResult":
        """A run going as its study was stopped now (a second stop), read from
        its own records once its worker has ended: finished, stopped where it
        can be carried on, or stopped at once mid-step, its own live record
        said stopped (its worker ended by the signal left it "running", and
        the GUI read it interrupted)."""
        from dataclasses import replace

        from fastmdxplora.orchestrator import RunResult

        folder = self._run_output_dir(spec)
        said = _stopped_at_once_said(now, folder, self.output_dir)
        result = RunResult(run_id=spec.run_id, system=spec.system, status="error",
                           output_dir=folder, sweep_values=spec.sweep_values, phases=[],
                           message=said, error_type=STOPPED_ERROR_TYPE)
        read = self._as_its_records_say(result)
        if read.status == "ok" or read.error_type == STOPPED_ERROR_TYPE:
            return replace(read, message=read.message if read.status == "ok" else said)
        _said_stopped(folder, said)
        return result

    def _as_its_records_say(self, result: "RunResult") -> "RunResult":
        """A run of a pool a worker of which ended abruptly, read from its
        own records once the pool has ended: every one of them was given
        `BrokenProcessPool`, and read "error ... the choice is yours" with no
        resume. Its worker's own run ended with it (`WORKER_ENDED`); another
        stopped where it can be carried on (`STOPPED_ERROR_TYPE`), or
        finished, as its records say."""
        from dataclasses import replace

        try:
            from fastmdxplora.gui.telemetry import status_as_it_stands

            stands = str((status_as_it_stands(Path(result.output_dir)) or {}).get("status") or "")
        except Exception:  # noqa: BLE001 - said as its worker's end
            stands = ""
        if stands == "completed":
            return replace(result, status="ok", message="", error_type=None)
        if stands == "stopped":
            # Saved, and how it is carried on; no stop was asked of it.
            return replace(result, error_type=STOPPED_ERROR_TYPE, message=(
                "Saved where it can be carried on: a worker of the study ended abruptly "
                "(killed, out of memory, say), and its pool ended the other runs. "
                f"`fastmdx resume {self.output_dir}` carries it on."))
        return replace(result, error_type=WORKER_ENDED, message=(
            "Its worker ended abruptly (killed, out of memory, say) while it ran. "
            f"`fastmdx resume {self.output_dir}` carries it on from its last checkpoint."))

    def _not_started_in_a_broken_pool(self, specs) -> list["RunResult"]:
        """The runs a study did not start once a worker of its pool ended
        abruptly (killed, out of memory): the pool takes no more."""
        return [_skipped_run_result(
            spec, self._run_output_dir(spec),
            "Not started: a worker of the study ended abruptly (BrokenProcessPool), and its "
            f"pool takes no more runs. `fastmdx resume {self.output_dir}` runs it.")
            for spec in specs]

    def _ends_the_study(self, result: "RunResult") -> bool:
        """Whether the runs after ``result`` are not started for it.

        Not for a run refused because it has no trajectory to analyse, before
        any phase of it: the others hold theirs. One umbrella window without
        one left the finished windows after it unanalysed, and the study said
        to simulate them again."""
        if result.status != "error" or self.continue_on_error:
            return False
        return bool(result.phases) or result.error_type != "MissingResultError"

    # ------------------------------------------------------------------
    def _run_sequential(self, include, exclude) -> list["RunResult"]:
        results: list[RunResult] = []
        n = len(self.run_specs)
        from fastmdxplora.orchestrator import RunResult
        from fastmdxplora.simulation.runner import StopNow

        for i, spec in enumerate(self.run_specs, start=1):
            run_out = self._run_output_dir(spec)
            if self._stop_asked():
                # Asked between runs (`runner._StopInTheStudy`): none further.
                results.extend(self._not_started(self.run_specs[i - 1:]))
                break
            if not self.is_single:
                print(f"\n[{i}/{n}] {spec.run_id}")
                if spec.sweep_values:
                    pretty = ", ".join(f"{k}={v}" for k, v in spec.sweep_values.items())
                    print(f"        {pretty}")
            # Sequential: a single device (first listed) may still be pinned.
            device = self._device_for_worker(0) if self.devices else None
            listens = getattr(self, "_listens", None)
            if listens is not None:
                listens.in_a_run = True
                # Said of a stop as its last run writes its records.
                listens.stage = ("finishing" if i == n and not (self._raw.get(
                    "simulation") or {}).get("stop_when") else None)
            from fastmdxplora.simulation import runner as _runner

            before = _runner._stops_now
            try:
                result = _execute_run(
                    spec.to_dict(), str(run_out), include, exclude,
                    self.verbose, device, quiet=not self.is_single,
                    force=self.force, **self._resuming(), **self._keeping(),
                )
                # A stop now its phase took, the study going on to finish:
                # a further stop ends the study (`runner._a_stop_now_absorbed`).
                _runner._a_stop_now_absorbed(before, next_=self._what_follows())
            except StopNow as now:
                # Stopped now outside its phases (each records its own): said
                # stopped, the others not started, as the study ends.
                results.append(RunResult(
                    run_id=spec.run_id, system=spec.system, status="error",
                    output_dir=run_out, sweep_values=spec.sweep_values, phases=[],
                    message=_stopped_at_once_said(now, Path(run_out), self.output_dir),
                    error_type=STOPPED_ERROR_TYPE))
                results.extend(self._not_started(self.run_specs[i:]))
                self.results = results
                raise
            finally:
                if listens is not None:
                    listens.in_a_run = False
            results.append(result)
            # What the study has so far, for a stop now between runs.
            self.results = results
            if _was_stopped(result):
                results.extend(self._not_started(self.run_specs[i:]))
                break
            if self._ends_the_study(result):
                logger.error(
                    "Stopping after failed run '%s': %s",
                    spec.run_id, _why_it_failed(result))
                for skipped in self.run_specs[i:]:
                    results.append(_skipped_run_result(
                        skipped,
                        self._run_output_dir(skipped),
                        _not_submitted(
                            spec.run_id,
                            umbrella=getattr(self, "_is_umbrella", False),
                        ),
                    ))
                break
        return results

    # ------------------------------------------------------------------
    def _run_parallel(self, include, exclude) -> list["RunResult"]:
        from fastmdxplora.orchestrator import RunResult

        n_workers = self._resolve_workers()
        n = len(self.run_specs)
        print(f"Parallel execution: {n_workers} worker(s)"
              + (f", devices={self.devices}" if self.devices else ""))
        shared = self._devices_shared()
        if shared:
            logger.warning("%s", shared)

        # A worker's output goes to its own log so three of them do not
        # interleave, which means the terminal will show nothing at all unless
        # this loop says something.
        print("Each run writes its own log; the study reports here.")

        results: list[RunResult] = []
        #: Where in ``results`` the runs a broken pool failed are.
        lost: list[tuple[int, int]] = []
        futures = {}
        # The device each run was given. The runs in flight are the ones
        # still in `futures`, so what each device holds is counted from it.
        held: dict = {}
        next_index = 0
        done = 0
        stopped_after: str | None = None
        began = time.monotonic()

        def submit_next(pool: ProcessPoolExecutor) -> bool:
            nonlocal next_index
            if next_index >= n or stop.requested:
                return False
            if _a_worker_ended(pool):
                # A worker ended: the pool takes no more runs, and its own
                # thread is woken to find it (`_a_worker_ended`).
                _wake_the_pool(pool)
                return False
            spec = self.run_specs[next_index]
            run_out = self._run_output_dir(spec)
            device = self._least_used_device(held[f] for f in futures if f in held)
            from concurrent.futures.process import BrokenProcessPool

            try:
                fut = pool.submit(
                    _execute_run,
                    spec.to_dict(), str(run_out), include, exclude,
                    self.verbose, device, force=self.force, **self._resuming(),
                    **self._keeping(),
                )
            except (BrokenProcessPool, RuntimeError):
                # Broken, or shut down, since the look above: not started.
                return False
            futures[fut] = (next_index, spec)
            held[fut] = device
            next_index += 1
            # Said on the way in, so a run that is still going has been named
            # once and its log can be followed while it goes.
            print(f"       started {spec.run_id} -> {run_out / 'run.log'}",
                  flush=True)
            return True

        def await_one():
            """The next run to finish, saying what is happening until one does.

            A window runs for hours. Without this the terminal shows the last
            completion and then nothing, and a study that is working looks
            exactly like one that has hung.
            """
            said_at = time.monotonic()
            woken = False
            while True:
                # The workers watched too, in short waits: one that ends is
                # seen here at once, and its pool woken to find it, as a run
                # still going may not answer for hours.
                left = HEARTBEAT_SECONDS - (time.monotonic() - said_at)
                finished, pending = wait_for_any(
                    futures, timeout=max(0.0, min(0.25, left)),
                    return_when=FIRST_COMPLETED)
                if finished:
                    return next(iter(finished))
                if not woken and _a_worker_ended(pool):
                    woken = True
                    _wake_the_pool(pool)
                if time.monotonic() - said_at < HEARTBEAT_SECONDS:
                    continue
                said_at = time.monotonic()
                # Redrawn in place where there is a terminal to redraw on.
                # Piped to a file, a carriage return makes one endless line,
                # so there the heartbeat is written out as before -- a log is
                # read after the fact and wants the history.
                in_flight = [
                    (spec.run_id, self._run_output_dir(spec))
                    for fut, (_index, spec) in futures.items()
                    if fut in pending
                ]
                line = _progress_line(
                    running=len(pending), done=done, total=n,
                    queued=n - next_index, seconds=time.monotonic() - began
                ) + _how_far_along(in_flight)
                if _is_a_terminal():
                    print("\r" + line, end="", flush=True)
                else:
                    print(line, flush=True)

        threads_each = _threads_for_each(n_workers)
        print(f"Each worker takes up to {threads_each} thread(s) of "
              f"{os.cpu_count() or 1}; without that they compete for all of "
              "them.", flush=True)
        pool = ProcessPoolExecutor(
            max_workers=n_workers,
            # Spawn, on every platform. Linux's default is still fork, and a
            # forked worker inherits the parent as it stood -- including the
            # thread pools numpy, mdtraj and OpenMM had started, whose
            # threads do not survive the fork but whose locks do. Three CI
            # runs in a row walled silently at the first parallel test, six
            # hours each until a job timeout existed, beginning the day
            # OpenMM landed in CI -- and never on a one-core machine, where
            # those pools are never spun up, which is why it would not
            # reproduce locally. macOS and Windows have spawned all along;
            # this makes Linux match them, and it is where Python itself
            # goes in 3.14. Spawn is also what makes the initializer below
            # honest: the thread-cap variables are read once at import, and
            # only a fresh interpreter imports after they are set.
            mp_context=get_context("spawn"),
            initializer=_give_this_worker_its_share,
            initargs=(threads_each,))
        stop = _StudyStop(pool, folder=self.output_dir)
        watch = _BreakWatch(pool, stop, self.output_dir)
        from fastmdxplora.simulation.runner import StopNow

        #: The stop now that ended the runs, where one did.
        now: StopNow | None = None
        try:
            stop.__enter__()
            for _ in range(min(n_workers, n)):
                if not submit_next(pool):
                    break

            while futures:
                fut = await_one()
                _idx, spec = futures.pop(fut)
                done += 1
                try:
                    result = fut.result()
                except Exception as exc:  # noqa: BLE001
                    result = RunResult(
                        run_id=spec.run_id, system=spec.system, status="error",
                        output_dir=self._run_output_dir(spec),
                        sweep_values=spec.sweep_values, phases=[],
                        message=f"{type(exc).__name__}: {exc}",
                        error_type=type(exc).__name__,
                    )
                if result.error_type == "BrokenProcessPool":
                    # Every run of a broken pool gets this, whichever worker
                    # ended: each is read from its own records once the pool
                    # has ended (`_as_its_records_say`), and said then.
                    results.append(result)
                    lost.append((len(results) - 1, done))
                    continue
                mark = "✓" if result.status == "ok" else "✗"
                _clear_progress_line()
                print(f"[{done}/{n}] {mark} {spec.run_id}")
                if result.status == "error":
                    print(f"      {_why_it_failed(result)}")
                results.append(result)

                if _was_stopped(result) and not stop.requested:
                    # Stopped directly, not through this process: the
                    # study was asked to stop all the same.
                    stop.signal = -1
                if stop.requested:
                    continue
                if self._ends_the_study(result):
                    stopped_after = spec.run_id
                    logger.error(
                        "Stopping parallel batch after failed run '%s': %s",
                        spec.run_id, _why_it_failed(result))
                    break

                if stopped_after is None:
                    # A pool a worker of which ended takes no more runs: the
                    # ones queued are said not started, after it has ended.
                    submit_next(pool)

            if stop.requested:
                results.extend(self._not_started(self.run_specs[next_index:]))

            if stopped_after is not None:
                # Do not submit new work. Running tasks cannot always be
                # cancelled, so collect anything already in flight and mark
                # never-submitted runs explicitly as skipped.
                for fut, (_idx, spec) in list(futures.items()):
                    if fut.cancel():
                        results.append(_skipped_run_result(
                            spec,
                            self._run_output_dir(spec),
                            (
                                "Cancelled because continue_on_error=False "
                                f"stopped after failed run '{stopped_after}'."
                            ),
                        ))
                        futures.pop(fut, None)

                while futures:
                    fut = await_one()
                    _idx, spec = futures.pop(fut)
                    done += 1
                    try:
                        result = fut.result()
                    except Exception as exc:  # noqa: BLE001
                        result = RunResult(
                            run_id=spec.run_id, system=spec.system, status="error",
                            output_dir=self._run_output_dir(spec),
                            sweep_values=spec.sweep_values, phases=[],
                            message=f"{type(exc).__name__}: {exc}",
                            error_type=type(exc).__name__,
                        )
                    mark = "✓" if result.status == "ok" else "✗"
                    _clear_progress_line()
                    print(f"[{done}/{n}] {mark} {spec.run_id}")
                    results.append(result)

                for spec in self.run_specs[next_index:]:
                    results.append(_skipped_run_result(
                        spec,
                        self._run_output_dir(spec),
                        _not_submitted(
                            stopped_after,
                            umbrella=getattr(self, "_is_umbrella", False),
                        ),
                    ))
        except StopNow as heard:
            # Stopped now (a second stop): each run going is read once its
            # worker has ended, below, and the study then ends as one stopped
            # at a frame does, its records written. It left them "running".
            now = heard
        finally:
            # The study's listener still listening while its workers end.
            try:
                _shut_down(pool, stop, folder=self.output_dir, watch=watch)
            finally:
                stop.__exit__(None, None, None)

        if now is not None:
            said = {result.run_id for result in results}
            for _idx, spec in list(futures.values()):
                if spec.run_id not in said:
                    results.append(self._stopped_at_once(spec, now))

        # The runs of a broken pool, as their own records say now it has ended.
        for index, counted in lost:
            results[index] = self._as_its_records_say(results[index])
            done_said = results[index]
            print(f"[{counted}/{n}] {'✓' if done_said.status == 'ok' else '✗'} "
                  f"{done_said.run_id}")
            if done_said.status == "error":
                print(f"      {_why_it_failed(done_said)}")

        # The runs a broken pool was never given (a worker killed), or a stop
        # asked while its workers ended, each said not started.
        said = {result.run_id for result in results}
        left = [spec for spec in self.run_specs[next_index:] if spec.run_id not in said]
        if left:
            results.extend(self._not_started(left) if stop.requested
                           else self._not_started_in_a_broken_pool(left))

        # Preserve deterministic (submission) order in the manifest.
        order = {spec.run_id: i for i, spec in enumerate(self.run_specs)}
        results.sort(key=lambda r: order.get(r.run_id, 0))
        return results

    # ------------------------------------------------------------------
    def _write_study_config(self) -> None:
        """The whole study as a config: every run it makes, not one of them.

        Each run writes its own resolved config under `runs/<id>/`, and that
        file is that run. A study of several -- a sweep, several systems, an
        umbrella's windows -- is written here as well, before any run starts,
        so one file repeats all of it and survives a study that stops
        part-way. A study of one run is its own run's file, at the root.
        """
        from fastmdxplora.config import write_resolved_config
        from fastmdxplora.config.before_run import phases_planned
        from fastmdxplora.simulation.pipeline import say_where_the_study_was_begun

        say_where_the_study_was_begun(self.output_dir, anew=(
            not (self.resume or self.rerun_windows)
            and "simulation" in phases_planned(self._raw)))

        write_resolved_config(self._study_as_recorded(), self.output_dir)

    def _study_config_text(self) -> str:
        """What `_write_study_config` writes, not written."""
        from fastmdxplora.config.generate import resolved_config_text

        return resolved_config_text(self._study_as_recorded(), self.output_dir)

    def _study_as_recorded(self) -> dict[str, Any]:
        from fastmdxplora.config.before_run import phases_planned
        from fastmdxplora.config.recorded import phases_of_the_study
        from fastmdxplora.config.schema import PHASE_KEYS

        study = {key: value for key, value in self._raw.items() if key not in PHASE_KEYS}
        study["options"] = {key: value for key, value in self._raw.items() if key in PHASE_KEYS}
        study["output"] = str(self.output_dir)
        study["plan"] = phases_planned(study)
        # Some of its phases, over others it holds: still the whole of it.
        kept = phases_of_the_study(self.output_dir, study["plan"])
        if kept is not None:
            study["include_phase"], study["exclude_phase"] = kept
        return study

    def _write_batch_manifest(self, *, round_said: bool = True) -> None:
        """The study's record of its runs. ``round_said`` False leaves out
        how its rule's last round ended (`round_ended`), for the record
        written before the rounds: a resumed study's says the round before."""
        from fastmdxplora import __citation__, __doi__, __version__

        manifest = {
            "tool": "FastMDXplora",
            "kind": "batch",
            "version": __version__,
            "doi": __doi__,
            "citation": __citation__,
            "config": self.config_path,
            "output_dir": str(self.output_dir),
            "n_runs": len(self.run_specs),
            "execution": {
                "mode": self.mode,
                "workers": self._resolve_workers() if self.mode == "parallel" else 1,
                "devices": self.devices,
            },
            "systems": [
                {"id": s["id"], "system": s["system"]}
                for s in normalize_systems(self._raw["systems"])
            ],
            "sweep": self._raw.get("sweep") or {},
            "planned": [spec.to_dict() for spec in self.run_specs],
            "runs": [self._with_relative_dir(self._as_it_stands(r).to_dict())
                     for r in self.results],
        }
        ended = self._round_ended() if round_said else None
        if ended is not None:
            manifest["round_ended"] = ended.as_record()
        # A budget study stopped in its setup stage: what runs it again, said
        # where the study heard the stop. A stop as a run's setup ended left
        # no run's record saying it, and its fixes named `fastmdx resume`,
        # which ran setup alone and read it finished.
        manifest.update(_what_runs_it_again() if self._stop_asked() else {})
        path = self.output_dir / "batch_manifest.json"
        from fastmdxplora.orchestrator import _put_in_place

        # Whole or not at all: a stop now lands as it is written.
        _put_in_place(path, json.dumps(manifest, indent=2, default=str))
        logger.debug("Wrote batch manifest: %s", path)

    def _read_what_the_study_said(self, phases: list[str]) -> None:
        """What this study's records say of its runs before its analyses or
        its report are made again (``phases``), for `_as_it_stands`: nothing
        where another phase is run, which decides how each run stands."""
        import yaml

        from fastmdxplora.config.before_run import phases_planned

        self._phases_now: list[str] | None = None
        if not phases or not set(phases) <= {"analysis", "report"} or self.is_single:
            return
        self._phases_now = list(phases)
        self._said_before: dict[str, dict[str, Any]] = {}
        self._was_to_simulate = False
        self._was_to_analyse = False
        try:
            record = yaml.safe_load((self.output_dir / "resolved_config.yml").read_text(
                encoding="utf-8"))
            planned = phases_planned(record)
            self._was_to_simulate = "simulation" in planned
            self._was_to_analyse = "analysis" in planned
            runs = json.loads((self.output_dir / "batch_manifest.json").read_text(
                encoding="utf-8")).get("runs")
            self._said_before = {str(run.get("run_id")): run for run in runs or []
                                 if isinstance(run, dict)}
        except (OSError, ValueError, AttributeError, TypeError, KeyError, yaml.YAMLError):
            pass

    def _as_it_stands(self, result: Any) -> Any:
        """A run's result as the study's record gives it. A report or
        analyses made again end well of a run whose simulation failed, was
        killed or never began: recorded so, the study read "4 ok" with three
        runs unfinished. Nor is such a run's fault that it has nothing to
        analyse, which named no fix: by its own Manifest, as the study's
        record may have been written by another rerun."""
        import dataclasses

        from fastmdxplora.orchestrator import _phases_recorded_in
        from fastmdxplora.replaced import analysis_finished

        now = getattr(self, "_phases_now", None)
        if now is None or result.output_dir is None or _was_stopped(result):
            return result
        folder = Path(result.output_dir)
        phases = _phases_recorded_in(folder)
        before = self._said_before.get(result.run_id) or {}
        kind = before.get("error_type")
        # How a run ended that its own phases do not say.
        ended_so = kind in (STOPPED_ERROR_TYPE, WORKER_ENDED, STOPPED_IN_THE_ROUNDS,
                            CUT_IN_THE_ROUNDS)
        failed = next((phase for phase in phases
                       if phase.status == "error" and phase.name not in now), None)
        if failed is not None:
            return dataclasses.replace(
                # With the phase that failed, whose refusal says what fixes it.
                result, status="error", error_type=kind if ended_so else "PhaseError",
                phases=phases, message=str(failed.message or f"Its {failed.name} did not end well."))
        simulated = any(phase.name == "simulation" and phase.status == "ok" for phase in phases)
        # A study that simulates nothing has done what was owed once analyzed:
        # said to have ended with its worker, it stayed so after its resume.
        done = simulated or (not self._was_to_simulate
                             and analysis_finished(folder / "analysis") is not None)
        if ended_so and (not done or (
                # An error of its own now is said over how its round left it.
                kind in (STOPPED_IN_THE_ROUNDS, CUT_IN_THE_ROUNDS) and result.status == "ok")):
            return dataclasses.replace(result, status="error", error_type=kind, phases=phases,
                                       message=str(before.get("message") or ""))
        if (self._was_to_analyse and "analysis" not in now
                and not any(phase.name == "analysis" and phase.status == "ok" for phase in phases)
                and analysis_finished(folder / "analysis") is None
                and (simulated or (folder / "analysis").is_dir())):
            # Simulated, and killed before its analysis ended: read "ok" once
            # the report was written again, and "did not complete" by the
            # comparison beside it.
            return dataclasses.replace(
                result, status="error", error_type=kind if ended_so else WORKER_ENDED,
                phases=phases, message="Its process ended before its analysis did.")
        if not self._was_to_simulate or simulated:
            return result
        if (folder / "simulation").is_dir():
            # Killed, nothing recorded how it ended: as a run whose worker
            # was, which `fastmdx resume` carries on.
            return dataclasses.replace(
                result, status="error", error_type=WORKER_ENDED, phases=phases,
                message="Its process ended before its simulation did.")
        said = str(before.get("message") or "") if before.get("status") == "skipped" else ""
        return dataclasses.replace(
            result, status="skipped", error_type=None, phases=phases,
            message=said or "Not started: its study ended before it.")

    def _with_relative_dir(self, run: dict[str, Any]) -> dict[str, Any]:
        """A member's folder relative to the batch too, so a campaign moved
        or copied elsewhere still finds its members."""
        import os

        if run.get("output_dir"):
            try:
                run["output_dir_relative"] = os.path.relpath(
                    Path(run["output_dir"]).resolve(), self.output_dir.resolve())
            except ValueError:  # another drive
                pass
        return run

    def _record_of_rounds(self) -> bytes | None:
        try:
            return (self.output_dir / "stopping.json").read_bytes()
        except OSError:
            return None

    def _round_before_it_is_taken(self) -> tuple[bytes, Any] | None:
        """The study's record of its rounds and its round as every page read
        it before this process took the study; None for a resume (which
        carries the round on) or a study with no such record."""
        if getattr(self, "resume", False):
            return None
        record = self._record_of_rounds()
        if record is None:
            return None
        from fastmdxplora.simulation.stopping import round_ended

        try:
            return record, round_ended(self.output_dir)
        except Exception:  # noqa: BLE001 - read again at its end
            return None

    def _round_ended(self) -> Any:
        """The study's rule's last round, failed, stopped or cut, as every
        page reads it (`stopping.round_ended`): read whether or not this
        process applied the rule, so a failed study analysed again is said
        failed, as its report and pages say it."""
        from fastmdxplora.simulation.stopping import round_ended

        from fastmdxplora.orchestrator import run_process_held_here

        # A resume reads its own record "running" (a cut round not carried
        # on) as cut: the process it names is this one. So does a study's
        # phases run again (`fastmdx report --rerun`), which holds the study
        # as a resume does and carries no round on: its round as it stood.
        stood = getattr(self, "_round_as_it_stood", None)
        if (stood is not None and self._record_of_rounds() == stood[0]
                and not self._own_errors()):
            # No round carried on since it was taken (phases run again): its
            # round as every page read it then, a resume that died included.
            # A run of it that ended in an error of its own changes what
            # carries the round on: read again, as every page reads it now.
            return stood[1]
        resuming = bool(getattr(self, "resume", False)) or run_process_held_here(
            self.output_dir)
        return round_ended(self.output_dir, resuming=resuming)

    def _own_errors(self) -> set[str]:
        """The runs that ended in an error of their own in this command (its
        phases run again, its analysis that failed), whatever its round
        left them as."""
        return {r.run_id for r in getattr(self, "results", None) or []
                if r.status == "error" and not _was_stopped(r)
                and getattr(r, "error_type", None) not in (
                    STOPPED_IN_THE_ROUNDS, CUT_IN_THE_ROUNDS, RESUME_REFUSED)}

    # ------------------------------------------------------------------
    def _print_summary(self) -> None:
        listens = getattr(self, "_listens", None)
        if listens is not None and listens.signal is not None:
            # Asked to stop, and these its last lines: a further stop is that
            # one. Taken as a stop now, it said the summary twice.
            listens.now_under_way = True
        from fastmdxplora.simulation import runner as _runner

        # Said afresh by each summary: one study's said nothing of the next.
        _runner._ITS_STOP_SAID = False
        ok = sum(1 for r in self.results if r.status == "ok")
        err = sum(1 for r in self.results if r.status == "error")
        skipped = sum(1 for r in self.results if r.status == "skipped")
        stopped = sum(1 for r in self.results if _was_stopped(r))
        refused = sum(1 for r in self.results if getattr(r, "error_type", None) == RESUME_REFUSED)
        ended = self._round_ended()
        # A resume a run refused ran nothing: said refused, never stopped.
        # A worker that ended abruptly is a run that failed, no stop asked,
        # as the exit code (1) says: its survivor saved is not a stop.
        worker_ended = any(getattr(r, "error_type", None) == WORKER_ENDED for r in self.results)
        headline = ("Resume refused" if refused
                    else "Batch failed" if ended is not None and ended.state == "failed"
                    else "Batch failed" if worker_ended
                    else "Batch stopped" if stopped or ended is not None
                    or (not err and any(map(_not_started_by_a_stop, self.results)))
                    or getattr(self, "_was_stopped_now", False)
                    else "Batch failed" if err
                    else "Batch complete")
        cut = ""
        # A run that ended in an error of its own in this command (its phases
        # run again, its analysis that failed): an error, whatever its round
        # left it as, and said with what would fix it.
        own = self._own_errors()
        if ended is not None:
            from fastmdxplora.gui.exploration import runs_of_a_study

            # Each run as it stands after the rounds, counted as the GUI and
            # the Agent count it: a run whose extension was stopped is not ok.
            runs = runs_of_a_study(self.output_dir) or []
            given = {getattr(r, "run_id", None): r.status for r in self.results}
            # A run its phases run again stopped (Ctrl+C) is stopped by this
            # command, whatever its round left it as, and one they did not
            # reach is skipped (counted once).
            here = ({r.run_id for r in self.results if _was_stopped(r)}
                    if getattr(self, "keep_previous", False) else set())
            # A run "waiting" for the next round, read in this process while
            # it holds the study, has ended as its result says once it ends.
            states = [("failed" if run.get("run_id") in own
                       else "stopped here" if run.get("run_id") in here
                       else "skipped" if getattr(self, "keep_previous", False)
                       and given.get(run.get("run_id")) == "skipped"
                       else "completed" if run.get("state") == "waiting"
                       and given.get(run.get("run_id")) == "ok" else run.get("state"))
                      for run in runs]
            if len(states) == len(self.results):
                ok = states.count("completed")
                err = states.count("failed")
                halted = states.count("stopped here")
                left = len(states) - ok - err - halted - skipped
                # Cut (its process ended) is not stopped (asked to stop).
                gone = min(left, states.count("interrupted"))
                cut = (f", {halted} stopped" if halted else "") + (
                    f", {left - gone} stopped in the rounds" if left - gone > 0 else "") + (
                    f", {gone} cut in the rounds" if gone else "")
        stands = [self._as_it_stands(r) for r in self.results]
        if ended is None and any(one is not r for one, r in zip(stands, self.results)):
            # Counted as the record is; where all that was asked for was
            # done, the study is still not complete.
            ok, err, skipped = (sum(one.status == state for one in stands)
                                for state in ("ok", "error", "skipped"))
            if headline == "Batch complete":
                done = " and ".join(self._phases_now)
                headline = f"Run again: {done}. The study as it stands"
        # Each run counted once: the refused are among the errors.
        among = (f" ({refused} of them refused by {'its' if refused == 1 else 'their'} resume)"
                 if refused else "")
        print(f"\n{'=' * 40}")
        print(
            f"{headline}: {ok} ok, "
            f"{err} error(s){among}{cut}, {skipped} skipped, {len(self.results)} total"
        )
        # The round's own runs are fixed as its sentence, last, says: their
        # own remedies ("suggests nothing", a cost in production) said other.
        fixes = _what_would_fix_it(self.output_dir,
                                   leave_out=[run for run in self._the_rule_s_runs()
                                              if run not in own] if ended else ())
        # What carries the study on, said here (its fixes, its stopped runs'
        # resume, its round's sentence): a further stop need not say it again.
        carry_on_said = bool(fixes) or bool(stopped) or ended is not None
        raw = getattr(self, "_raw", None) or {}
        if (raw.get("budget_hours") is not None
                and list(raw.get("include_phase") or []) == ["setup"]):
            # Setup's stage of a study with a budget (`agent.staged`): a
            # resume of it ran setup alone and read the study finished. Its
            # fixes say what runs it again (`remedies_of`), and so does its
            # command: no line of a resume here.
            stopped, carry_on_said = 0, False
        if fixes:
            print("\n".join(fixes))
        elif stopped:
            # One command for all of it: resuming each run by name carries
            # the runs on and leaves the comparison across them unbuilt. A
            # run ended with its worker is carried on too.
            carried = stopped + sum(1 for r in self.results
                                    if getattr(r, "error_type", None) == WORKER_ENDED)
            print(f"`fastmdx resume {self.output_dir}` carries on the "
                  f"{carried} run(s) stopped or ended and runs the ones not started.")
        elif err and ended is None:
            # Nothing offered while the study's own run is going (it is read
            # by this command alone): why each failed here is still said. A
            # round that ended says its own, last.
            for result in self.results:
                if result.status == "error":
                    print(f"  {result.run_id}: {_why_it_failed(result)}")
        print(f"Batch output:   {self.output_dir}")
        print(f"Manifest:       {self.output_dir / 'batch_manifest.json'}")
        if ended is not None:
            # Last, where the eye lands: every run ended well and the study
            # did not ("Batch complete" followed the round's failure).
            print(ended.said)
            print(ended.carry_on)
        _runner._ITS_STOP_SAID = bool(listens is not None and listens.signal is not None
                                      and carry_on_said)


def _a_pull_is_there(directory: Path) -> bool:
    """Whether a finished pull already sits where one would be written.

    A study re-run with the same output does not pull again: the pathway is
    the expensive part and it does not change when the windows do.
    """
    root = directory / "simulation"
    root = root if root.is_dir() else directory
    from fastmdxplora.simulation.seeding import cut_short

    return ((any(root.glob("*.dcd")) or any(root.glob("*.xtc")))
            and cut_short(directory) is None)
