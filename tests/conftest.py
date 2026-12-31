"""Shared fixtures for the suite.

There is deliberately nothing here about optional chemistry backends. An
autouse fixture used to monkeypatch `cli.main._missing_chemistry_backends`
to `lambda: []` for every test, described as neutralising "an early
dependency preflight" that the CLI performs. The CLI does not perform one:
the decision not to was taken in `main()`, the two functions implementing
the other policy were left behind with no caller, and one of them
referenced a name defined nowhere in the tree. The fixture was protecting
the suite from code that could not run.

If a real preflight is added, its test isolation belongs beside it, and it
should be opt-in per test rather than autouse over the whole suite -- an
autouse fixture that disables a guard is indistinguishable from a guard
that does not work.
"""

from __future__ import annotations

import logging

import pytest


@pytest.fixture(autouse=True)
def _logging_state_is_restored():
    """Give each test back the logging state it started with.

    `main()` calls `setup_console()`, which configures the package logger for
    a command-line session: it sets `propagate = False` so records are not
    printed twice, sets the level, and installs a console handler cached in a
    module-level global. That is right for a process that is a run of the
    tool, and wrong for a process that is a test suite, because it persists
    for every test that follows.

    The visible failure is a `caplog` assertion on a message the code did
    emit: `caplog` reads through propagation to the root logger, so once any
    earlier test has invoked the CLI, every later test asserting on log text
    sees an empty string. It is silent, it depends on collection order, and
    it points at the test that reads the log rather than the one that
    invoked the CLI.

    This restores state rather than suppressing behaviour: a test that
    configures the console still gets a configured console, and only the
    tests after it are protected. The distinction matters here -- the note
    above about autouse fixtures is about ones that switch a guard off, and
    a guard that is off is indistinguishable from a guard that does not
    work. Nothing is switched off below.
    """
    from fastmdxplora.utils import logging as fastmdx_logging

    base = logging.getLogger("fastmdx")
    propagate, level = base.propagate, base.level
    handlers = list(base.handlers)
    console = fastmdx_logging._console_handler
    try:
        yield
    finally:
        base.propagate = propagate
        base.setLevel(level)
        base.handlers[:] = handlers
        fastmdx_logging._console_handler = console


@pytest.fixture(autouse=True)
def _a_stop_is_heard_as_before():
    """What a stop does is given back after each test: a test that runs a
    pool worker's start in this process, or the command line to its end,
    left the next to be ended by its own SIGTERM, or deaf to its Ctrl-C."""
    import signal
    import sys

    before = {number: signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)}
    yield
    for number, handler in before.items():
        if handler is not None and signal.getsignal(number) != handler:
            signal.signal(number, handler)
    runner = sys.modules.get("fastmdxplora.simulation.runner")
    if runner is not None:
        runner._IN_A_POOL_WORKER = False


@pytest.fixture(autouse=True)
def _a_test_closes_the_figures_it_opens():
    """Figures a test opened and left open are closed after it, as
    matplotlib's own suite does. Only the test's own: one left open before
    it is not its to close. Tests that a failure leaves no figure open look
    inside their own body, so this cannot hide a leak from them."""
    import matplotlib.pyplot as plt

    before = set(plt.get_fignums())
    yield
    for number in set(plt.get_fignums()) - before:
        plt.close(number)


@pytest.fixture(autouse=True)
def _no_run_outlives_the_test_that_started_it(monkeypatch):
    """A study the GUI's runtime started during a test is stopped after it.

    `_spawn` starts `fastmdx explore` in a session of its own, so a run
    outlives the server that started it; that is the point of it, and it
    meant a test that launched one left it running. Tests that check what
    a launch writes started real studies of 1UAO and 1L2Y and let them
    run: eight were found still going an hour after the suite, taking most
    of a two-core machine and roughly doubling the suite's time. The runs
    a test started are stopped here, their whole process group, and a test
    that needs one running still has it while it runs.
    """
    import os
    import signal

    from fastmdxplora.gui.exploration import DashboardRuntime

    import functools

    started = []
    spawn = DashboardRuntime._spawn

    # Wrapped, so a test reading the method's source still reads its own.
    @functools.wraps(spawn)
    def spawn_and_remember(self, *args, **kwargs):
        result = spawn(self, *args, **kwargs)
        if getattr(self, "process", None) is not None:
            started.append(self.process)
        return result

    monkeypatch.setattr(DashboardRuntime, "_spawn", spawn_and_remember)
    yield
    for process in started:
        if process.poll() is not None:
            continue
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=10)
        except (ProcessLookupError, PermissionError):  # gone, or (macOS) zombies
            continue
        except Exception:  # noqa: BLE001 - it must not outlive the suite either way
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def pytest_configure(config):
    """The person's own settings and caches are not the suite's.

    A test that recorded a calibration wrote it to the real settings
    directory: running the suite on a workstation left it measured as a CUDA
    machine doing a step of 30,000 particles in 8.4 ms, and every budget and
    time estimate there was then priced on it. The agent's chosen model and
    the machines a study can be sent to live in the same directory, and
    fetched chemistry in the cache beside it. For the whole session both
    point somewhere of the suite's own, set before any fixture reads them.
    """
    import os
    import signal
    import tempfile

    if signal.getsignal(signal.SIGINT) is signal.SIG_IGN:
        # Started in the background by a shell, which has it ignored: the tests
        # that press Ctrl+C failed there and nowhere else.
        signal.signal(signal.SIGINT, signal.default_int_handler)
    root = tempfile.mkdtemp(prefix="fastmdx-suite-")
    os.environ["FASTMDXPLORA_CONFIG_DIR"] = os.path.join(root, "settings")
    os.environ["FASTMDXPLORA_CACHE_DIR"] = os.path.join(root, "cache")
    _OUTSIDE.lay_out(os.path.join(root, "asks-outside"))
    _pathlib_calls_what_a_test_patches()


class _Outside:
    """Stand-ins for the programs whose only work is asking another host.

    A test that ran the real script `fastmdx remote` sends a machine asked
    conda.anaconda.org each time, through the `curl` of whatever computer
    ran the suite, and what the machine was found to have then depended on
    that computer's network. Each stand-in answers as its program does
    without a network, and writes down that it was asked.
    """

    #: Each program and what it exits with when it cannot reach a host.
    EXITS = {"curl": 6, "wget": 4, "ssh": 255, "scp": 255, "sftp": 255}

    def lay_out(self, root):
        import os
        import shutil

        self.asked = os.path.join(root, "asked")
        #: The PATH the suite was started with, and with the stand-ins first.
        #: A worker of a parallel run starts from its parent's environment,
        #: so the first process to change PATH says what it was.
        self.open = os.environ.setdefault("FASTMDX_SUITE_PATH",
                                          os.environ.get("PATH", os.defpath))
        #: Every copy of each program this computer has where one is looked
        #: for: an environment's own comes first on PATH, and a test's PATH
        #: laid out from /usr/bin holds the other.
        places = [*self.open.split(os.pathsep), "/usr/local/bin", "/usr/bin", "/bin"]
        self.real = {name: {os.path.realpath(found) for place in places if place
                            if (found := shutil.which(name, path=place))}
                     for name in self.EXITS}
        #: A folder for each, so one can stand in without the others.
        self.folders = {}
        for name, code in self.EXITS.items():
            folder = os.path.join(root, name)
            os.makedirs(folder)
            stand_in = os.path.join(folder, name)
            with open(stand_in, "w", encoding="utf-8") as handle:
                handle.write(f"#!/bin/sh\nprintf '%s\\n' \"{name} $*\" >> '{self.asked}'\n"
                             f"exit {code}\n")
            os.chmod(stand_in, 0o755)
            self.folders[name] = folder
        self.closed = os.pathsep.join([*self.folders.values(), self.open])
        os.environ["PATH"] = self.closed

    def guarded(self, path):
        """``path`` with a stand-in before each program of this computer it
        would find, or None where it finds none. A stand-in of the test's
        own is found first and left alone."""
        import os
        import shutil

        needed = []
        for name, copies in self.real.items():
            found = shutil.which(name, path=path)
            if found and os.path.realpath(found) in copies:
                needed.append(self.folders[name])
        return os.pathsep.join([*needed, path]) if needed else None

    def calls(self):
        """What was asked since the last look."""
        import os

        try:
            with open(self.asked, encoding="utf-8", errors="replace") as handle:
                said = handle.read().splitlines()
            os.unlink(self.asked)
        except FileNotFoundError:
            return []
        return said


_OUTSIDE = _Outside()


@pytest.fixture(autouse=True)
def _no_test_starts_a_program_that_asks_outside(request, monkeypatch):
    """A test whose program asks another host fails, saying what was asked.

    `_Outside` puts its stand-ins first on PATH for every test but those
    marked ``network``. A test that gives a program a PATH of its own
    holding this computer's `curl` is given the stand-in before it too: the
    machine the remote tests lay out from /usr/bin held it, which is how
    the suite came to ask. A test that needs an answer lays out a `curl` of
    its own (`test_a_machine_is_inspected_before_it_is_used`)."""
    if request.node.get_closest_marker("network"):
        yield
        return
    import functools
    import os
    import subprocess

    started = subprocess.Popen.__init__

    @functools.wraps(started)
    def start(self, *args, **kwargs):
        given = kwargs.get("env")
        path = _OUTSIDE.guarded((os.environ if given is None else given).get("PATH", ""))
        if path is not None:
            kwargs["env"] = {**(os.environ if given is None else given), "PATH": path}
        return started(self, *args, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "__init__", start)
    yield
    calls = _OUTSIDE.calls()
    if calls:
        pytest.fail(f"{request.node.nodeid} asked outside: " + "; ".join(calls)
                    + ". Give it a stand-in of its own, or mark it `network`.",
                    pytrace=False)


def _pathlib_calls_what_a_test_patches():
    """On Python 3.10, `Path.open`, `Path.stat` and `Path.iterdir` call the
    `io.open`, `os.stat` and `os.scandir` pathlib held when it was imported,
    so a test that patches those to make a file unreadable or a disk full
    patched nothing a `Path` used: eleven sharing tests failed on 3.10
    alone, "DID NOT RAISE ShareRefused". From 3.11 pathlib looks them up as
    it calls them, and this has 3.10 do the same."""
    import io
    import os
    import pathlib

    accessor = getattr(pathlib, "_NormalAccessor", None)
    if accessor is None:
        return

    def looked_up(module, name):
        return staticmethod(lambda *args, **kwargs: getattr(module, name)(*args, **kwargs))

    for name, value in list(vars(accessor).items()):
        if value is io.open:
            setattr(accessor, name, looked_up(io, "open"))
        elif not name.startswith("_") and getattr(os, name, None) is value:
            setattr(accessor, name, looked_up(os, name))


@pytest.fixture(scope="module", autouse=True)
def _a_test_file_reads_the_insertion_codes_of_its_own_structures():
    """The insertion codes read from one test file's structures are not there
    for the next. `residues._INSERTION_CODES` is kept for the process, keyed
    by atom serial, residue name and number, and trypsin's 184A read by one
    file made another file's slice of the same deposition read as having
    insertions, and its RMSF came back as a table by chain, depending on the
    order the files ran in. A topology read through `load_trajectory` starts
    from no codes
    (`test_a_second_structure_read_in_one_process_has_only_its_own_codes`),
    but a trajectory built with `md.load` reads the codes read last in the
    process. Without this, `test_a_fluctuation_is_weighted_and_needs_frames`
    run after `test_a_residue_is_named_by_its_chain` fails
    `test_the_relaxation_is_left_out` and `test_the_start_can_be_given`: their
    3PTB, built with `md.load`, read the codes the first file left. They are
    cleared once a file, before its own fixtures, which may read them for all
    its tests."""
    from fastmdxplora.analysis import residues

    residues._INSERTION_CODES.clear()
    yield
    residues._INSERTION_CODES.clear()


@pytest.fixture(autouse=True)
def _a_test_has_a_presenter_of_its_own():
    """The presenter one test made is not the next one's. It is kept for the
    process and decides once, when it is made, whether to be quiet: made
    inside a batch, which sets FASTMDX_LOG_STYLE=plain while it runs, it said
    nothing for every test after, so a test reading what a command said
    failed when a batch test had run before it in the same process. The batch
    now sets aside a presenter made while it runs
    (`test_a_run_after_a_batch_run_in_process_speaks_as_before`); this stays
    as a backstop."""
    from fastmdxplora.utils import presenter

    presenter.reset_presenter()
    yield
    presenter.reset_presenter()


@pytest.fixture(autouse=True)
def _a_test_has_settings_of_its_own(monkeypatch, tmp_path_factory):
    """And each test starts from none: a calibration or a chosen model one
    test records is not there for the next, which found "measured on
    another platform" where it was testing a machine never measured."""
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path_factory.mktemp("settings")))


@pytest.fixture(autouse=True)
def _this_computer_reads_no_gpu(monkeypatch):
    """The suite's computer is one whose GPUs ``nvidia-smi`` does not read,
    wherever it runs. On a computer with NVIDIA GPUs the tests of who
    starts beside whom would read its real GPUs, find room, and start side
    by side studies they expect to wait, each given a GPU and a reader of
    what it holds. Tests of the GPUs here stand in for ``nvidia-smi`` and
    ask for it (`test_studies_here_share_the_gpus`)."""
    from fastmdxplora import gpu_here

    monkeypatch.setattr(gpu_here, "nvidia_smi_here", lambda: False)


@pytest.fixture(autouse=True)
def _no_test_asks_a_hosted_ai_provider(monkeypatch):
    """No test reads a person's AI key or asks a hosted provider. Saving a
    choice or opening Settings asks the provider for its list, so tests
    that only meant to save one sent their stand-in key to Anthropic, and
    on a computer with ANTHROPIC_API_KEY set they sent that key, and read a
    live list where they expected the written one. Each provider's key
    variable is unset here, and a request to a hosted provider's address is
    refused as if it could not be reached. Tests of what a provider answers
    serve it from 127.0.0.1 or stand in for ``urlopen`` themselves."""
    import urllib.error
    import urllib.parse
    import urllib.request

    from fastmdxplora.agent.models import PROVIDERS

    hosts = set()
    for spec in PROVIDERS.values():
        monkeypatch.delenv(spec["env"], raising=False)
        addresses = [spec.get("url"), spec.get("models_url")]
        addresses += [example[1] for example in spec.get("examples", ())]
        for address in addresses:
            host = urllib.parse.urlsplit(address or "").hostname
            if host and host != "localhost":
                hosts.add(host)
    real = urllib.request.urlopen

    def urlopen(request, *args, **kwargs):
        url = getattr(request, "full_url", request)
        host = urllib.parse.urlsplit(str(url)).hostname
        if host in hosts:
            raise urllib.error.URLError(f"a test asked {host}, which no test asks")
        return real(request, *args, **kwargs)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)


@pytest.fixture(autouse=True)
def _no_test_asks_another_computer(request, monkeypatch):
    """A `urllib` request from this process to any computer but this one is
    refused as if there were no network, a redirect there too, unless the
    test is marked ``network``. Some hundred tests fetched an entry from RCSB
    to show a form something else was tested on, and waited, or failed, as
    RCSB did."""
    if request.node.get_closest_marker("network"):
        return
    import urllib.error
    import urllib.parse
    import urllib.request

    opened = urllib.request.OpenerDirector.open

    def open_here(director, asked, *args, **kwargs):
        parts = urllib.parse.urlsplit(str(getattr(asked, "full_url", asked)))
        if parts.scheme in ("http", "https", "ftp") and parts.hostname not in (
                "127.0.0.1", "localhost", "::1"):
            raise urllib.error.URLError(f"a test asked {parts.hostname}, which no test asks")
        return opened(director, asked, *args, **kwargs)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", open_here)


def _loopback_key(url: str):
    """The launch key of a GUI this process serves at ``url``, where ``url``
    is on loopback; None otherwise."""
    from urllib.parse import urlsplit

    from fastmdxplora.gui import launch_key

    parts = urlsplit(str(url))
    if parts.hostname not in ("127.0.0.1", "localhost", "::1") or not parts.port:
        return None
    return launch_key.for_port(parts.port)


_NO_KEY = ("If this is a GUI on one's own machine, it has no launch key here: "
           "start it with start_test_server or start_dashboard_session, or wrap a "
           "server built with make_handler in tests._launch.keyed(server). A hosted "
           "GUI has none and asks for its proxy's secret instead.")


def _on_loopback(url: str) -> bool:
    from urllib.parse import urlsplit

    parts = urlsplit(str(url))
    return parts.hostname in ("127.0.0.1", "localhost", "::1") and bool(parts.port)


@pytest.fixture(autouse=True)
def _each_test_s_launches_end_with_it():
    """A key a test's server was given is not sent to a later server that
    happens to get the same port."""
    from fastmdxplora.gui import launch_key

    with launch_key._live_lock:
        before = dict(launch_key._live)
    yield
    with launch_key._live_lock:
        launch_key._live.clear()
        launch_key._live.update(before)


#: Whether the running test is marked ``no_launch_key``, set before any of its
#: fixtures, so a fixture of its class or module sees it too.
_KEYLESS = {"now": False}


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    import os

    _KEYLESS["now"] = item.get_closest_marker("no_launch_key") is not None
    # Before any fixture, so one of a class or module is held to it too.
    os.environ["PATH"] = (_OUTSIDE.open if item.get_closest_marker("network")
                          else _OUTSIDE.closed)


def _leaving(page, url: str) -> bool:
    """Mark the page a test is leaving, and note its arrival within itself.

    A page of the GUI writes its study into its own address a moment after
    it opened. Where that fell as a test asked for the next page, `goto`
    took it for the arrival, and the test went on in the page about to go:
    "Execution context was destroyed", or a wait that nothing ended.
    """
    from playwright.sync_api import Error

    if not page.url.startswith("http"):
        return False
    try:
        page.evaluate("""(asked) => {
            const to = new URL(asked, location.href).href;
            window.__left = true;
            window.__within = location.href === to;
            window.addEventListener('hashchange', (e) => {
                if (e.newURL === to) window.__within = true; });
        }""", url)
    except Error:           # closed, or on its way elsewhere already
        return False
    return True


def _arrived(page, until: str) -> None:
    """Wait for the page asked for, as far as `goto` was asked to: another
    document, or the place asked for within the one there was."""
    from playwright.sync_api import Error

    # When the event has ended, not `document.readyState`: that says
    # "interactive" before the page's own scripts have run.
    ended = {"commit": "responseStart", "domcontentloaded": "domContentLoadedEventEnd"}.get(
        until, "loadEventEnd")

    for _ in range(5):
        try:
            page.wait_for_function("(ended) => (!window.__left || window.__within)"
                                   " && performance.getEntriesByType('navigation')[0][ended] > 0",
                                   arg=ended)
            return
        except Error as error:
            if "context was destroyed" not in str(error) and "navigat" not in str(error):
                raise


@pytest.fixture(scope="session", autouse=True)
def _a_test_holds_the_key_of_the_gui_it_started():
    """A request a test makes to a GUI it started carries that launch's key,
    as a person's browser does after opening the address the GUI printed.

    With `urllib`, a request to a GUI this process serves on loopback gets
    the `X-FastMDX-Key` header. A Playwright page that goes to such a GUI
    gets the launch's cookie first, unless the address already holds the
    key, so the real hand-over is what a test of it sees. Nothing in the
    product is switched off. `http.client`, `requests`, async Playwright and
    `context.request` before any `goto` send nothing; a test of the refusal
    itself is marked ``no_launch_key``. How to start a GUI in a test is in
    `tests/_launch.py`.

    For the whole session: a page opened by a fixture of a class or module is
    opened before any fixture of one test."""
    import urllib.error
    import urllib.request

    from fastmdxplora.gui.launch_key import KEY_HEADER, KEY_PARAMETER

    opened = urllib.request.OpenerDirector.open

    def open_with_the_key(self, fullurl, *args, **kwargs):
        url = fullurl.full_url if isinstance(fullurl, urllib.request.Request) else fullurl
        if _KEYLESS["now"]:
            return opened(self, fullurl, *args, **kwargs)
        key = _loopback_key(url)
        if key is None:
            try:
                return opened(self, fullurl, *args, **kwargs)
            except urllib.error.HTTPError as refusal:
                if refusal.code == 403 and _on_loopback(url) and hasattr(refusal, "add_note"):
                    refusal.add_note(_NO_KEY)
                raise
        if not isinstance(fullurl, urllib.request.Request):
            fullurl = urllib.request.Request(fullurl)
        if not fullurl.has_header(KEY_HEADER.capitalize()):
            fullurl.add_header(KEY_HEADER, key.key)
        return opened(self, fullurl, *args, **kwargs)

    try:
        from playwright.sync_api._generated import Page
    except ImportError:  # pragma: no cover - the browser tests skip then
        Page = None
    went = Page.goto if Page else None

    def goto_with_the_cookie(self, url, *args, **kwargs):
        key = None if _KEYLESS["now"] else _loopback_key(url)
        if key is not None:
            from urllib.parse import parse_qs, urlsplit

            parts = urlsplit(str(url))
            if KEY_PARAMETER not in parse_qs(parts.query):
                self.context.add_cookies([{
                    "name": key.cookie_name, "value": key.key,
                    "url": f"{parts.scheme}://{parts.netloc}/",
                    "httpOnly": True, "sameSite": "Lax"}])
        if _loopback_key(url) is None or not _leaving(self, str(url)):
            return went(self, url, *args, **kwargs)
        answer = went(self, url, *args, **kwargs)
        _arrived(self, kwargs.get("wait_until") or "load")
        return answer

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(urllib.request.OpenerDirector, "open", open_with_the_key)
        if Page:
            patched.setattr(Page, "goto", goto_with_the_cookie)
        yield
