"""No test asks another host through curl, wget or ssh.

The remote tests lay out a machine from this computer's /usr/bin, and the
real script `fastmdx remote` runs there asked conda.anaconda.org with the
`curl` it found. `conftest.py` puts stand-ins for `curl`, `wget`, `ssh`,
`scp` and `sftp` first on PATH for every test not marked ``network``, and
fails a test that asked; these tests hold it to that.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from fastmdxplora.remote.probe import PROBE_SCRIPT, parse_inspection
from tests.conftest import _OUTSIDE
from tests.test_a_study_travels_and_comes_back import machine_path  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
URL = "https://conda.anaconda.org/x"


@pytest.mark.parametrize("program, code", [
    ("curl", 6), ("wget", 4), ("ssh", 255), ("scp", 255), ("sftp", 255)])
def test_a_program_that_asks_outside_reaches_nothing_and_is_written_down(program, code):
    done = subprocess.run(["sh", "-c", f"{program} -q {URL}"], check=False)
    assert (done.returncode, _OUTSIDE.calls()) == (code, [f"{program} -q {URL}"])
    assert _OUTSIDE.calls() == []


def _real_curl(tmp_path, monkeypatch) -> tuple[Path, Path]:
    """A folder standing in for this computer's /usr/bin, whose `curl`
    leaves a mark where it is run."""
    folder, ran = tmp_path / "usr-bin", tmp_path / "ran"
    folder.mkdir()
    curl = folder / "curl"
    curl.write_text(f"#!/bin/sh\n: > '{ran}'\n", encoding="utf-8")
    curl.chmod(0o755)
    monkeypatch.setitem(_OUTSIDE.real, "curl", {os.path.realpath(curl)})
    return folder, ran


def test_a_path_laid_out_from_this_computer_s_programs_is_held_to_it(tmp_path, monkeypatch):
    folder, ran = _real_curl(tmp_path, monkeypatch)
    machine = tmp_path / "machine-bin"
    machine.mkdir()
    (machine / "curl").symlink_to(folder / "curl")
    done = subprocess.run(["/bin/sh", "-c", f"curl {URL}"], check=False,
                          env={"PATH": str(machine)})
    assert (done.returncode, _OUTSIDE.calls()) == (6, [f"curl {URL}"])
    assert not ran.exists()


def test_every_copy_this_computer_has_is_known(tmp_path, monkeypatch):
    """An environment's own `curl` comes first on PATH; a machine laid out
    from /usr/bin holds the other, and asked with it."""
    folders = [tmp_path / name for name in ("environment", "system")]
    for folder in folders:
        folder.mkdir()
        (folder / "curl").write_text("#!/bin/sh\n", encoding="utf-8")
        (folder / "curl").chmod(0o755)
    monkeypatch.setenv("PATH", os.environ["PATH"])       # laying out changes it
    monkeypatch.setenv("FASTMDX_SUITE_PATH", os.pathsep.join(map(str, folders)))
    outside = type(_OUTSIDE)()
    outside.lay_out(str(tmp_path / "asks-outside"))
    for folder in folders:
        assert outside.guarded(str(folder)) == os.pathsep.join(
            [outside.folders["curl"], str(folder)])


def test_a_stand_in_of_the_test_s_own_answers_first(tmp_path, monkeypatch):
    folder, ran = _real_curl(tmp_path, monkeypatch)
    own = tmp_path / "own"
    own.mkdir()
    (own / "curl").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (own / "curl").chmod(0o755)
    done = subprocess.run(["/bin/sh", "-c", f"curl {URL}"], check=False,
                          env={"PATH": f"{own}{os.pathsep}{folder}"})
    assert (done.returncode, _OUTSIDE.calls(), ran.exists()) == (0, [], False)


def test_the_test_that_asked_fails_by_name_unless_marked_for_the_network(tmp_path):
    (tmp_path / "test_inner.py").write_text(f"""
import shutil, subprocess
import pytest

def test_asks():
    subprocess.run(["curl", "-I", "{URL}"], check=False)

def test_asks_nothing():
    subprocess.run(["true"], check=True)

@pytest.mark.network
def test_may_ask():
    assert "asks-outside" not in (shutil.which("curl") or "")

def test_is_held_to_it_after_one_that_may():
    assert "asks-outside" in shutil.which("curl")
""", encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers = network: may ask\n",
                                         encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "tests.conftest",
         "-p", "no:cacheprovider", "test_inner.py"],
        cwd=tmp_path, capture_output=True, text=True, timeout=300, check=False,
        env={**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT)])})
    # A warning of the Python or of a plugin is counted between the two.
    assert re.search(r"\b4 passed,.*\b1 error\b", done.stdout), done.stdout + done.stderr
    assert f"test_inner.py::test_asks asked outside: curl -I {URL}." in done.stdout


def test_the_machine_the_remote_tests_lay_out_has_the_internet_and_asks_no_one(
        tmp_path, machine_path):  # noqa: F811
    """What is found there does not depend on this computer's network: the
    tests that send it a PDB ID need it to have the internet."""
    done = subprocess.run(["sh", "-s"], input=PROBE_SCRIPT, capture_output=True,
                          text=True, timeout=60, check=False,
                          env={"HOME": str(tmp_path), "PATH": machine_path})
    assert _OUTSIDE.calls() == []
    assert parse_inspection(done.stdout).internet == "yes"
