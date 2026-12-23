"""Another account on the machine can neither read a GUI's key nor be answered.

Loopback is not private: on a shared workstation, a login node or a compute
node running other people's jobs, any account could ask the GUI on
127.0.0.1, and so could anyone who reaches that port through an SSH tunnel,
since a tunnel's requests arrive as a loopback client. Each launch now
answers only its key (`gui.launch_key`), saved in a folder only the person's
account can read. This runs a second account's process for real
(``setpriv`` to ``nobody``, as root or through passwordless ``sudo``, as
GitHub's Linux runners allow) and is skipped, saying why, where that cannot
be done.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.no_launch_key

# The system's Python, not the venv's: the other account may not be able to
# read the venv.
_PYTHON = "/usr/bin/python3"


@pytest.fixture()
def as_nobody() -> list[str]:
    """The command prefix that runs a process as ``nobody``."""
    if not sys.platform.startswith("linux"):
        pytest.skip("runs a process as another account only on Linux")
    if not shutil.which("setpriv") or not Path(_PYTHON).exists():
        pytest.skip("needs setpriv and /usr/bin/python3")
    import pwd

    try:
        nobody = pwd.getpwnam("nobody")
    except KeyError:
        pytest.skip("this machine has no account called nobody")
    prefix = ["setpriv", f"--reuid={nobody.pw_uid}", f"--regid={nobody.pw_gid}",
              "--clear-groups"]
    if os.geteuid() == 0:
        return prefix
    if shutil.which("sudo") and subprocess.run(["sudo", "-n", "true"],
                                               capture_output=True).returncode == 0:
        return ["sudo", "-n", *prefix]
    pytest.skip("needs root or passwordless sudo to run a process as another account")


# The key, when given, comes on stdin, so it is not on the command line for
# other accounts to see. No proxy is used: a proxy's own 403 is not the GUI's.
_ASK = """
import sys, urllib.error, urllib.request
key_file, url, header = sys.argv[1], sys.argv[2], sys.argv[3]
key = sys.stdin.read().strip()
try:
    open(key_file).read()
    print("key read")
except PermissionError:
    print("key refused")
request = urllib.request.Request(url, headers={header: key} if key else {})
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    opener.open(request, timeout=10)
    print("answered")
except urllib.error.HTTPError as error:
    print("refused", error.code)
    print(error.read().decode())
"""


def test_another_account_cannot_read_the_key_and_is_not_answered(as_nobody, monkeypatch):
    from fastmdxplora.gui.launch_key import KEY_HEADER
    from fastmdxplora.gui.server import start_dashboard_session

    # A settings folder the other account may walk to, so what stops it is
    # the key folder's own permissions, not a folder above it.
    settings = Path(tempfile.mkdtemp(prefix="fastmdx-another-account-", dir="/tmp"))
    try:
        settings.chmod(0o755)
        study = settings / "study"
        study.mkdir()
        monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(settings))
        session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
        try:
            key_file = session.key.file
            assert key_file is not None and key_file.exists()

            def ask(key: str) -> subprocess.CompletedProcess:
                return subprocess.run(
                    [*as_nobody, _PYTHON, "-I", "-c", _ASK, str(key_file),
                     session.url + "/api/app-state", KEY_HEADER],
                    input=key, capture_output=True, text=True, timeout=60)

            without = ask("")
            # The same account, holding the key, is answered: the refusal is
            # the key's alone.
            holding = ask(session.key.key)
        finally:
            session.stop()
    finally:
        shutil.rmtree(settings, ignore_errors=True)
    assert without.returncode == 0, without.stderr
    lines = without.stdout.splitlines()
    assert lines[0] == "key refused", without.stdout
    assert lines[1] == "refused 403", without.stdout
    assert "FastMDXplora GUI answers only" in without.stdout, without.stdout
    assert holding.stdout.splitlines()[-1] == "answered", holding.stdout + holding.stderr
