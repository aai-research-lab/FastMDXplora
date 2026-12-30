"""A study that ended is not said to be running, nor failed for what it was refused.

Two studies finished by 2.6.1 opened with a state that was not theirs. One
whose last temperature was far from its target read "Running, with a
warning", hours after its end. One whose extension was refused before its
first step read "Failed", its health the refusal, beside results that were
whole; its records are those of such an extension, made with 2.6.1.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fastmdxplora.gui.problems_view import problems_payload
from fastmdxplora.gui.telemetry import analyze_health, read_metrics, status_as_it_stands
from fastmdxplora.gui.workspace import study_state
from tests.test_a_resumed_study_reads_as_one_run import _ago, _write

WHY = "setup_from points at /old, and neither it, nor /old/setup holds a prepared system."


def _finished(root: Path, *, temperature: float = 300.0, status: str = "completed") -> Path:
    simulation = root / "simulation"
    _write(simulation / "live_status.json", {
        "stage": "report", "status": status, "current_step": 1000, "total_planned_steps": 1000,
        "current_frame_count": 10, "planned_frame_count": 10, "timestep_fs": 2.0,
        "target_temperature_K": 300.0, "latest_error": None, "last_update_timestamp": _ago(90),
        "stage_states": {name: "completed" for name in (
            "setup", "minimization", "nvt", "npt", "production", "analysis", "report")}})
    (simulation / "live_metrics.csv").write_text(
        "timestamp,stage,step,simulation_time_ns,temperature,current_frame_count\n"
        f"{_ago(91)},production,1000,0.002,{temperature},10\n", encoding="utf-8")
    _write(root / "manifest.json", {"system": "1UBQ", "phases": [
        {"name": name, "status": "ok"} for name in ("setup", "simulation", "analysis", "report")]})
    return root


def _refused_piece(root: Path, *, frames: bytes = b"", planned: int | None = None) -> Path:
    simulation = root / "segment-001" / "simulation"
    _write(simulation / "live_status.json", {
        "stage": "production", "status": "failed",
        # As a run begins it writes the steps it plans, at step 0.
        "current_step": None if planned is None else 0, "total_planned_steps": planned, "latest_error": WHY, "last_update_timestamp": _ago(60),
        "stage_states": {"setup": "skipped", "minimization": "waiting", "nvt": "waiting",
                         "npt": "waiting", "production": "failed", "analysis": "skipped",
                         "report": "skipped"}})
    if frames:
        (simulation / "production.dcd").write_bytes(frames)
    return root


def _said(root: Path) -> tuple[str, dict]:
    status = status_as_it_stands(root)
    return status["status"], analyze_health(status, read_metrics(root), root=root)


def test_a_refused_extension_leaves_a_finished_study_finished(tmp_path) -> None:
    root = _refused_piece(_finished(tmp_path / "study"))
    status, health = _said(root)
    assert (status, health["state"], study_state(root)) == ("completed", "ok", "completed")
    assert WHY in health["explanation"] and "segment-001" in health["explanation"]
    # One that blew up in its first steps, had frames, or carried on a study
    # not finished, is its failure.
    for case in (_refused_piece(_finished(tmp_path / "blew up"), planned=1000),
                 _refused_piece(_finished(tmp_path / "stepped"), frames=b"frames"),
                 _refused_piece(_finished(tmp_path / "unfinished", status="failed"))):
        status, health = _said(case)
        assert (status, health["state"], study_state(case)) == ("failed", "failed", "failed")


def test_and_its_refusal_is_listed_as_a_warning(tmp_path) -> None:
    # Beside a health warning of its own too, whose words take the card's place.
    root = _refused_piece(_finished(tmp_path / "study", temperature=80.0))
    [item] = [one for one in problems_payload(root)["items"] if WHY in one["reason"]]
    assert (item["title"], item["kind"]) == ("An extension did not start", "warning")


def test_and_so_the_timeline_says_it(tmp_path) -> None:
    from fastmdxplora.gui.study_timeline import timeline_of

    said = []
    for name, planned in (("refused", None), ("blew up", 1000)):
        root = _refused_piece(_finished(tmp_path / name), planned=planned)
        _write(root / "segment-001" / "manifest.json", {"phases": [
            {"name": "simulation", "status": "error", "started_at": _ago(61),
             "finished_at": _ago(60)}]})
        said += [event["said"] for event in timeline_of(root)["events"]
                 if event["kind"] == "piece"]
    assert said == ["Extension 1 did not start", "Carried on, piece 1"]


def test_an_extension_killed_as_it_started_is_said_interrupted(tmp_path) -> None:
    """Its steps not written yet, the study read "Completed", at the end of
    the pieces before it, with no word that the extension was not there.
    `fastmdx resume` carries it on."""
    from tests.test_a_run_that_ended_unsaid_is_interrupted import _a_gone_process, _its_process

    root = _finished(tmp_path / "study")
    _write(root / "segment-001" / "simulation" / "live_status.json", {
        "stage": "simulation", "status": "running", "current_step": None,
        "total_planned_steps": None, "last_update_timestamp": _ago(60),
        "stage_states": {"production": "current"}})
    _its_process(root / "segment-001", _a_gone_process())
    status, health = _said(root)
    assert (status, health["state"], study_state(root)) == ("interrupted",) * 3
    assert any(item["id"] == "health:interrupted" for item in problems_payload(root)["items"])


def test_a_run_killed_and_then_analysed_is_not_said_running(tmp_path) -> None:
    """The analysis wrote its process over the run's and took it away as it
    ended: the Overview said "1 running" of a run killed hours before."""
    from fastmdxplora.gui.exploration import runs_of_a_study

    run = tmp_path / "study" / "runs" / "one"
    _finished(run, status="running")
    live = run / "simulation" / "live_status.json"
    status = json.loads(live.read_text())
    _write(live, {**status, "stage": "production", "current_step": 400,
                  "stage_states": {"production": "current"}})
    _write(tmp_path / "study" / "batch_manifest.json", {
        "planned": [{"run_id": "one"}], "runs": [{"run_id": "one", "status": "ok"}]})
    _write(run / "manifest.json", {"phases": [
        {"name": "analysis", "status": "ok", "finished_at": _ago(1)}]})
    [said] = runs_of_a_study(tmp_path / "study")
    assert (said["state"], study_state(run)) == ("interrupted", "interrupted")
    # As `fastmdx analyze` records such a run now.
    _write(tmp_path / "study" / "batch_manifest.json", {"planned": [{"run_id": "one"}], "runs": [
        {"run_id": "one", "status": "error", "error_type": "WorkerEnded"}]})
    assert runs_of_a_study(tmp_path / "study")[0]["state"] == "interrupted"
    # One whose study recorded why it failed (its worker killed) is failed.
    _write(tmp_path / "study" / "batch_manifest.json", {
        "planned": [{"run_id": "one"}], "runs": [{"run_id": "one", "status": "error"}]})
    assert runs_of_a_study(tmp_path / "study")[0]["state"] == "failed"
    # A phase that ended before it last wrote says nothing of it.
    _write(run / "manifest.json", {"phases": [
        {"name": "setup", "status": "ok", "finished_at": _ago(100)}]})
    assert status_as_it_stands(run)["status"] == "running"


@pytest.mark.parametrize("width", [390, 1440])
def test_a_finished_run_with_a_warning_is_not_said_running(tmp_path, width) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session

    root = _finished(tmp_path / "study", temperature=80.0)
    session = start_dashboard_session(output=str(root), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": width, "height": 844})
            page.set_default_timeout(60000)
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_function(
                "() => (document.getElementById('topbar-status-text') || {}).textContent"
                " === 'Completed, with a warning'")
            wide = page.evaluate("document.documentElement.scrollWidth")
            browser.close()
    finally:
        session.server.shutdown()
    assert wide <= width


def test_a_failed_round_of_a_stopping_rule_is_not_said_a_refused_extension(
        tmp_path, monkeypatch) -> None:
    root = _refused_piece(_finished(tmp_path / "study"))
    monkeypatch.setattr("fastmdxplora.simulation.stopping.round_failed",
                        lambda _study: "Its stopping rule's round 1 failed.")
    assert status_as_it_stands(root)["status"] == "failed"
