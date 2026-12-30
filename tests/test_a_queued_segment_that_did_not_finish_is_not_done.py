"""A queued segment that fails or is stopped was recorded as done.

The orchestrator returns such a run rather than raising, so the queue
counted it finished and started the next segment from its checkpoint.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from fastmdxplora.agent import study_runner, submit_study, work
from fastmdxplora.agent.queue import ABANDONED, DONE, FAILED, Queue
from fastmdxplora.orchestrator import PhaseResult, RunResult

CONFIG = {"systems": [{"id": "a", "system": "1UBQ"}],
          "simulation": {"duration_ns": 3}}
STOPPED = {"code": "simulation.run.stopped"}
FAILED_BY = {"code": "simulation.seed.unusable"}


def _phase(name: str, status: str = "ok", refusal=None) -> PhaseResult:
    return PhaseResult(name=name, status=status,
                       message="it went wrong" if status == "error" else "",
                       refusal=(refusal or {}) if status == "error" else {})


def _campaign(tmp_path: Path, returns) -> tuple[list, list]:
    ran: list[str] = []

    def explore(*, config, output_dir):
        ran.append(Path(output_dir).name)
        return returns(len(ran) - 1)

    queue = Queue(tmp_path / "queue.db")
    try:
        submit_study(queue, "c", CONFIG, study="s", segments=3)
        worker = (queue, study_runner(tmp_path / "runs", queue=queue, explore=explore))
        try:
            work(*worker, campaign="c")
        except KeyboardInterrupt:
            ran.append("the worker stopped")
        jobs = list(queue.jobs("c"))
    finally:
        queue.close()
    return ran, jobs


def _of_one_run(failed: str, refusal=None):
    phases = [_phase(n, "error" if n == failed else "ok", refusal)
              for n in ("setup", "simulation", "analysis")]
    return [RunResult(run_id="a", system="1UBQ", status="error", phases=phases)]


@pytest.mark.parametrize("shape", ["runs", "phases"])
@pytest.mark.parametrize("failed", ["setup", "simulation"])
def test_what_follows_an_unfinished_segment_is_not_run(tmp_path, shape, failed):
    def returns(piece):
        if piece != 1:
            return []
        runs = _of_one_run(failed, FAILED_BY)
        return runs if shape == "runs" else runs[0].phases

    ran, jobs = _campaign(tmp_path, returns)

    assert ran == ["segment-000", "segment-001"]
    assert [j.status for j in jobs] == [DONE, FAILED, ABANDONED]
    assert jobs[1].refusal.code == FAILED_BY["code"]
    assert "Segment 2 of 3 of `s`" in jobs[1].refusal.message
    assert "under another name" in jobs[1].refusal.message


@pytest.mark.parametrize("how", ["in production", "before it began", "in a round",
                                 "outside a phase"])
def test_a_study_asked_to_stop_stops_the_worker(tmp_path, monkeypatch, how):
    from types import SimpleNamespace

    from fastmdxplora.batch.explorer import NOT_STARTED_BY_A_STOP, STOPPED_ERROR_TYPE
    from fastmdxplora.simulation import stopping

    def returns(piece):
        if how == "in production":
            return _of_one_run("simulation", STOPPED)
        if how == "before it began":
            return [RunResult(run_id="a", system="1UBQ", status="skipped",
                              message=NOT_STARTED_BY_A_STOP)]
        if how == "outside a phase":
            return [RunResult(run_id="a", system="1UBQ", status="error",
                              error_type=STOPPED_ERROR_TYPE, message="Stopped.")]
        monkeypatch.setattr(stopping, "round_ended", lambda study: SimpleNamespace(
            state="stopped", said="Its stopping rule's round 1 was stopped."))
        return _of_one_run("")

    ran, jobs = _campaign(tmp_path, returns)

    assert ran == ["segment-000", "the worker stopped"]
    assert [j.status for j in jobs] == [FAILED, ABANDONED, ABANDONED]
    assert jobs[0].refusal.code == STOPPED["code"]


def test_a_failed_analysis_leaves_the_segment_done(tmp_path):
    """Its trajectory is whole, so what waits on it is sound."""
    ran, jobs = _campaign(tmp_path, lambda piece: _of_one_run("analysis"))

    assert len(ran) == 3
    assert [j.status for j in jobs] == [DONE, DONE, DONE]


def test_a_killed_worker_is_not_a_stop_anybody_asked(tmp_path):
    """Its other runs are filed as stopped, and the campaign goes on."""
    from fastmdxplora.batch.explorer import STOPPED_ERROR_TYPE, WORKER_ENDED

    def returns(piece):
        if piece:
            return []
        return [RunResult(run_id=run, system="1UBQ", status="error",
                          error_type=ended, message="It ended.")
                for run, ended in (("a", WORKER_ENDED), ("b", STOPPED_ERROR_TYPE))]

    ran, jobs = _campaign(tmp_path, returns)

    assert "the worker stopped" not in ran
    assert [j.status for j in jobs] == [FAILED, ABANDONED, ABANDONED]
