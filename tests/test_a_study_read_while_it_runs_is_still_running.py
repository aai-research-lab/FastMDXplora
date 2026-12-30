"""A study analysed or reported while its run goes keeps that run's record.

`fastmdx analyze` wrote its own process over the run's and took it away as it
ended. The run read as one with no process, and `fastmdx resume` started a
second beside it.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from fastmdxplora.orchestrator import RUN_PROCESS_FILE, process_start_ticks, this_machine


def _report_on(study) -> None:
    from fastmdxplora.batch import BatchExplorer

    BatchExplorer(config_data={"systems": [{"id": "s1", "system": "1UBQ"}],
                               "include_phase": ["report"]}, output_dir=study, force=True).run()


@pytest.fixture
def elsewhere(tmp_path):
    """A study going on a cluster's node, whose process cannot be asked."""
    from datetime import datetime, timezone

    study = tmp_path / "study"
    (study / "simulation").mkdir(parents=True)
    now = datetime.now(timezone.utc).isoformat()
    (study / "simulation" / "live_status.json").write_text(json.dumps({
        "status": "running", "stage": "production", "last_update_timestamp": now}))
    record = {"pid": 4242, "argv": ["fastmdx"], "started_at": now, "alive_at": now,
              **this_machine(), "host": "node42", "boot": "another"}
    (study / RUN_PROCESS_FILE).write_text(json.dumps(record), encoding="utf-8")
    return study, record


def test_so_is_one_going_on_another_machine(elsewhere) -> None:
    from fastmdxplora.simulation.resume import going_elsewhere

    study, record = elsewhere
    assert going_elsewhere(study)
    _report_on(study)
    assert json.loads((study / RUN_PROCESS_FILE).read_text()) == record


def test_one_taken_over_is_this_process_s(elsewhere) -> None:
    """`resume --taken-over` ends with the analyses and the report as a study
    of their own: the node's record left there, the finished study was refused
    as still going for an hour."""
    from fastmdxplora.simulation.resume import _carrying_on, going_elsewhere

    study, _ = elsewhere
    with _carrying_on(study):
        _report_on(study)
    assert not (study / RUN_PROCESS_FILE).exists()
    assert not going_elsewhere(study)


@pytest.mark.skipif(process_start_ticks(1) is None, reason="reads /proc")
def test_the_run_s_record_is_left(tmp_path) -> None:
    from fastmdxplora.simulation.resume import _still_running

    study = tmp_path / "study"
    (study / "simulation").mkdir(parents=True)
    going = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)",
                              "fastmdx", "explore", str(study)])
    try:
        record = {"pid": going.pid, "argv": ["fastmdx", "explore", str(study)],
                  "started_at": "2026-12-29T00:00:00+00:00",
                  "start_ticks": process_start_ticks(going.pid), **this_machine()}
        (study / RUN_PROCESS_FILE).write_text(json.dumps(record), encoding="utf-8")
        assert _still_running(study)
        _report_on(study)
        assert json.loads((study / RUN_PROCESS_FILE).read_text()) == record
        assert _still_running(study)
    finally:
        going.kill()
        going.wait()


def test_a_run_of_a_live_study_that_cannot_be_analysed_says_why(elsewhere, capsys) -> None:
    """The study going, no fix is offered; the failure was said with no name."""
    from fastmdxplora.batch import BatchExplorer

    study, _ = elsewhere
    BatchExplorer(config_data={"systems": [{"id": "s1", "system": "1UBQ"}],
                               "sweep": {"simulation.random_seed": [1, 2]},
                               "include_phase": ["analysis"]}, output_dir=study, force=True).run()
    said = capsys.readouterr().out
    assert said.count("has no trajectory to analyse") >= 2 and "random-seed-2: " in said


@pytest.mark.parametrize("command", ["report", "analyze"])
def test_a_sweep_going_is_not_reported_into_runs_not_started(elsewhere, command, capsys) -> None:
    """The report written into each run not started failed it as it began:
    its folder "already holds output from report"."""
    import yaml

    from fastmdxplora.cli.main import main

    study, _ = elsewhere
    (study / "resolved_config.yml").write_text(yaml.safe_dump({
        "systems": [{"id": "s1", "system": "1UBQ"}], "output": str(study),
        "sweep": {"simulation.random_seed": [1, 2]}}))
    (study / "batch_manifest.json").write_text(json.dumps({"runs": [], "planned": [
        {"run_id": f"s1__random-seed-{seed}"} for seed in (1, 2)]}))
    before = {path: path.read_bytes() for path in study.rglob("*") if path.is_file()}
    assert main([command, "--output", str(study)]) == 1
    assert "node42" in capsys.readouterr().err
    assert {path: path.read_bytes() for path in study.rglob("*") if path.is_file()} == before
    assert not (study / "runs").exists()
