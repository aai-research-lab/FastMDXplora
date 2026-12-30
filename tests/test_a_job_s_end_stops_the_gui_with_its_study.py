"""`explore --dashboard` in a batch job: the job's end (SIGTERM) stopped the
study, and the GUI then waited for a Ctrl-C until the scheduler killed the
job. A closed terminal (SIGHUP) during the study left the GUI's key file."""

from __future__ import annotations

import argparse
import importlib
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

import pytest

#: The command, its study a stand-in that listens for a stop as a real one
#: does (`listening_for_the_study`) and says when it does.
_COMMAND = """
import sys, time
from pathlib import Path
from types import SimpleNamespace

import fastmdxplora
from fastmdxplora.simulation import runner


class Study:
    def __init__(self, config_data=None, output_dir=None, **_):
        self.output_dir = Path(config_data.get("output") or output_dir)

    def explore(self, **_):
        self.output_dir.mkdir(parents=True, exist_ok=True)
        if MODE == "before it listens":
            print("studying", flush=True)
            time.sleep(60)
        with runner.listening_for_the_study(self.output_dir) as listener:
            if MODE == "the GUI's Stop":
                listener.ask_here()
            print("studying", flush=True)
            ends = time.monotonic() + 60
            while listener.signal is None and time.monotonic() < ends:
                time.sleep(0.05)
        return [SimpleNamespace(status="error", phases={}, message="", run_id="one",
                                error_type="StoppedWhenAsked", output_dir=self.output_dir)]


MODE = sys.argv.pop(1)
fastmdxplora.FastMDXplora = Study
import importlib

cli = importlib.import_module("fastmdxplora.cli.main")
cli._the_study_s_exit = lambda *_: (130, None)
cli._analyses_asked_for_that_failed = lambda *_: []
sys.exit(cli.main())
"""


def _explore(tmp_path: Path, mode: str) -> subprocess.Popen:
    script = tmp_path / "command.py"
    script.write_text(_COMMAND, encoding="utf-8")
    source = Path(__file__).resolve().parents[1] / "src"
    env = {**os.environ, "PYTHONPATH": str(source), "PYTHONUNBUFFERED": "1",
           "FASTMDXPLORA_CONFIG_DIR": str(tmp_path / "settings")}
    return subprocess.Popen(
        [sys.executable, str(script), mode, "explore", "--system", "1L2Y", "--output",
         str(tmp_path / "study"), "--dashboard", "--dashboard-port", "0"],
        cwd=tmp_path, env=env, text=True, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        # As a shell starts one: tests run under `nohup` have SIGHUP ignored,
        # and hand that on.
        preexec_fn=(lambda: signal.signal(signal.SIGHUP, signal.SIG_DFL))
        if hasattr(signal, "SIGHUP") else None)


def _once_said(command: subprocess.Popen, words: str) -> list[str]:
    lines = []
    for line in command.stdout:
        lines.append(line)
        if line.startswith(words):
            break
    return lines


@pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="POSIX signals")
@pytest.mark.parametrize("mode, number, code", [
    ("listening", signal.SIGTERM, 130),
    ("listening", signal.SIGINT, 130),
    ("listening", getattr(signal, "SIGHUP", 0), -getattr(signal, "SIGHUP", 0)),
    ("before it listens", signal.SIGTERM, -signal.SIGTERM),
])
def test_a_signal_during_the_study_ends_the_command_and_leaves_no_key(
        tmp_path, mode, number, code) -> None:
    command = _explore(tmp_path, mode)
    deadline = threading.Timer(120, command.kill)
    deadline.start()
    try:
        lines = _once_said(command, "studying")
        keys = list((tmp_path / "settings" / "gui-keys").glob("*.url"))
        command.send_signal(number)
        said, _ = command.communicate(timeout=40)
    finally:
        deadline.cancel()
        if command.poll() is None:
            command.kill()
    assert keys, "".join(lines)
    assert command.returncode == code, said
    assert not any(key.exists() for key in keys)
    if code == 130:
        name = signal.Signals(number).name
        assert said.endswith(f"\nGUI stopped ({name}), as its study was.\n"), said[-300:]


def test_the_gui_s_own_stop_leaves_the_gui_to_look_at_the_study(tmp_path) -> None:
    command = _explore(tmp_path, "the GUI's Stop")
    deadline = threading.Timer(120, command.kill)
    deadline.start()
    try:
        lines = _once_said(command, "Press Ctrl+C to stop the GUI.\n")
        assert lines[-1] == "Press Ctrl+C to stop the GUI.\n", "".join(lines)
        assert command.poll() is None
        command.send_signal(signal.SIGTERM)
        said, _ = command.communicate(timeout=40)
    finally:
        deadline.cancel()
        if command.poll() is None:
            command.kill()
    assert "GUI stopped (SIGTERM)." in said


def test_a_ctrl_c_at_a_terminal_leaves_the_gui_up(monkeypatch, capsys) -> None:
    """A person who stopped the study can still look at it."""
    cli = importlib.import_module("fastmdxplora.cli.main")
    from fastmdxplora.simulation import runner

    did = []

    class Session:
        url = "http://127.0.0.1:9"

        def wait_forever(self) -> None:
            did.append("waited")
            raise KeyboardInterrupt

        def stop(self) -> None:
            did.append("stopped")

    args = argparse.Namespace(dashboard_stop_on_complete=False)
    monkeypatch.setattr(runner, "_stop_signals_heard", {int(signal.SIGINT)})
    monkeypatch.setattr(cli, "_is_a_terminal", lambda stream: stream is sys.stderr)
    cli._finish_dashboard_for_command(Session(), args, 130)
    assert did == ["waited", "stopped"]
    assert "Exploration stopped." in capsys.readouterr().out


def test_the_handlers_a_caller_had_are_given_back(tmp_path, monkeypatch) -> None:
    """Called in a process that goes on, the command leaves its signals as
    they were."""
    cli = importlib.import_module("fastmdxplora.cli.main")

    if signal.getsignal(signal.SIGTERM) is not signal.SIG_DFL:
        pytest.skip("SIGTERM is handled here already")

    def refused(_argv):
        cli._no_key_left_by_a_signal()
        assert signal.getsignal(signal.SIGTERM) is not signal.SIG_DFL
        return 2

    monkeypatch.setattr(cli, "_main", refused)
    assert cli.main(["explore"]) == 2
    assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL


def test_a_stop_heard_outside_the_command_is_not_its_job_s_end(monkeypatch) -> None:
    """A study run from Python in the same process, stopped earlier, ended the
    GUI of a later command."""
    from fastmdxplora.simulation import runner

    monkeypatch.setattr(runner, "_first_stop_at", None)
    monkeypatch.setattr(runner, "_stop_signals_heard", set())
    for in_a_command in (False, True):
        monkeypatch.setattr(runner, "_QUIET_ONCE_STOPPED", in_a_command)
        runner._a_stop_heard(int(signal.SIGTERM))
        assert bool(runner._stop_signals_heard) is in_a_command
