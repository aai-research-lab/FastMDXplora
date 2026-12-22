"""The GUI answers only the launch whose key it was given.

On loopback any account on the machine was answered in full: a script or
``curl`` sends no Origin, and the Origin gate let it through, so another
person on a shared workstation, a login node or a compute node could browse
the person's folders, start runs and use their AI model's key. Each launch
now makes a key; the printed address carries it once, and a cookie or a
header after that.

The requests here are made with `http.client`, not `urllib`, so a helper
that adds the key to `urllib` requests for the rest of the suite does not
reach them: these tests send the key, or not, themselves.
"""

from __future__ import annotations

import http.client
import logging
import os
import re
import stat
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from fastmdxplora.gui import launch_key
from fastmdxplora.gui.hosting import SECRET_HEADER, Hosting
from fastmdxplora.gui.server import (
    GETS_ANSWERED_BEYOND_LOOPBACK,
    POSTS_ANSWERED_BEYOND_LOOPBACK,
    DashboardSession,
    serve_dashboard,
    start_dashboard_session,
)

SRC = Path(__file__).resolve().parents[1] / "src" / "fastmdxplora" / "gui"
PREFIXES = ("/api/", "/structure/", "/artifacts/", "/scenes/", "/static/", "/movies/")
PAGES = {"/", "/index", "/results", "/live"}


def _routes() -> list[str]:
    """Every route the server has, read from its source, so a route added
    later is covered without anyone listing it here."""
    found = set(PAGES) | set(GETS_ANSWERED_BEYOND_LOOPBACK) | set(POSTS_ANSWERED_BEYOND_LOOPBACK)
    for name in ("server.py", "remote_routes.py"):
        text = (SRC / name).read_text(encoding="utf-8")
        for path in re.findall(r"""["'](/[A-Za-z0-9_./\-]*)["']""", text):
            if path.startswith(PREFIXES):
                found.add(path)
    return sorted(found)


ROUTES = _routes()


def _study(folder: Path) -> Path:
    (folder / "simulation").mkdir(parents=True)
    (folder / "analysis").mkdir()
    (folder / "report").mkdir()
    (folder / "exploration.yml").write_text("systems: []\n", encoding="utf-8")
    return folder


@pytest.fixture()
def config_dir(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "settings"
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(folder))
    return folder


@pytest.fixture()
def session(tmp_path, config_dir):
    started = start_dashboard_session(output=str(_study(tmp_path / "study")),
                                      host="127.0.0.1", port=0)
    yield started
    started.stop()


def _ask(port: int, path: str, *, method: str = "GET", headers: dict | None = None,
         body: bytes | None = None, host: str = "127.0.0.1", timeout: float = 20.0):
    """One request; the status, the headers and the body."""
    connection = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        sent = dict(headers or {})
        if body is not None:
            sent.setdefault("Content-Type", "application/json")
        connection.request(method, path, body=body, headers=sent)
        answer = connection.getresponse()
        return answer.status, answer.headers, answer.read()
    finally:
        connection.close()


def _cookie(key: launch_key.LaunchKey, *, name: str | None = None, value: str | None = None) -> dict:
    return {"Cookie": f"{name or key.cookie_name}={value if value is not None else key.key}"}


def test_the_routes_are_read_from_the_server_and_the_page_asks_only_for_them():
    """Every path the browser code names is one of the routes read from the
    server's source, exactly or as its prefix: a route the page needs is
    then among those checked below."""
    assert len(ROUTES) > 100, len(ROUTES)
    static = SRC / "static"
    named = set()
    for source in [*static.glob("*.js"), SRC / "templates" / "dashboard.html"]:
        if "molstar" in source.name:
            continue
        text = source.read_text(encoding="utf-8", errors="replace")
        for path in re.findall(r"""["'`](/(?:api|structure|artifacts|scenes|movies)/[A-Za-z0-9_./\-]*)""", text):
            named.add(path)
    unmatched = [path for path in sorted(named)
                 if not any(path == route or path.startswith(route) or route.startswith(path)
                            for route in ROUTES)]
    assert not unmatched, unmatched


class TestEveryRouteIsRefusedWithoutTheKey:

    def test_every_route_by_every_method(self, session):
        """GET, HEAD and POST of every route: refused with no key, a wrong
        key, another launch's cookie, and this key under another launch's
        name; answered with this launch's cookie and with the header."""
        key = session.key
        assert key is not None
        other = launch_key.LaunchKey()
        wrong = [
            {},
            {launch_key.KEY_HEADER: "not-the-key"},
            {launch_key.KEY_HEADER: key.key[:-1]},
            _cookie(other),
            _cookie(key, value=other.key),
            _cookie(key, name=other.cookie_name),
        ]
        refused = []
        for route in ROUTES:
            for method in ("GET", "HEAD", "POST"):
                body = b"{}" if method == "POST" else None
                for headers in wrong:
                    status, _, said = _ask(session.port, route, method=method,
                                           headers=headers, body=body)
                    if status != 403:
                        refused.append((route, method, headers, status))
                    elif method != "HEAD":
                        assert b"only the address printed" in said
        assert not refused, refused[:10]

    def test_every_route_is_answered_with_the_cookie_or_the_header(self, session):
        """The same routes with the key are not refused by it: what they
        answer is their own (a 404 for a file not there, a 400 for a body
        not given), never the key's 403 page."""
        key = session.key
        assert key is not None
        turned_away = []
        for route in ROUTES:
            # The event stream stays open: its headers are its answer.
            if route == "/api/stream":
                continue
            for headers in (_cookie(key), {launch_key.KEY_HEADER: key.key}):
                status, _, said = _ask(session.port, route, headers=headers)
                if status == 403 and b"only the address printed" in said:
                    turned_away.append((route, headers.keys()))
        assert not turned_away, turned_away[:10]

    def test_the_event_stream_is_refused_and_then_answered(self, session):
        # The status alone: an answered stream never ends.
        refused = http.client.HTTPConnection("127.0.0.1", session.port, timeout=10)
        try:
            refused.request("GET", "/api/stream")
            status = refused.getresponse().status
        finally:
            refused.close()
        assert status == 403
        connection = http.client.HTTPConnection("127.0.0.1", session.port, timeout=10)
        try:
            connection.request("GET", "/api/stream", headers=_cookie(session.key))
            answer = connection.getresponse()
            assert answer.status == 200
            assert answer.headers["Content-Type"].startswith("text/event-stream")
        finally:
            connection.close()


class TestThePrintedAddress:

    def test_the_key_is_traded_for_the_cookie_and_left_out_of_the_address(self, session):
        key = session.key
        status, headers, _ = _ask(session.port, f"/?panel=1&key={key.key}&x=2")
        assert status == 303
        assert headers["Location"] == "/?panel=1&x=2"
        cookie = headers["Set-Cookie"]
        name_value, *attributes = [part.strip() for part in cookie.split(";")]
        assert name_value == f"{key.cookie_name}={key.key}"
        assert sorted(attributes) == sorted(["HttpOnly", "SameSite=Lax", "Path=/"])
        assert not re.search(r"(?i)\b(domain|max-age|expires)\b", cookie)
        assert headers["Referrer-Policy"] == "no-referrer"
        assert headers["Cache-Control"] == "no-store"
        status, _, _ = _ask(session.port, "/?key=" + key.key[::-1])
        assert status == 403
        status, _, _ = _ask(session.port, "/?key=")
        assert status == 403

    def test_a_route_s_own_key_is_not_taken_for_the_launch_s(self, session):
        """The Viewer's study beside and the Agent's conversations name what
        they read by a ``key`` of their own: with the cookie it is theirs,
        and without it the request is refused, not redirected."""
        status, _, said = _ask(session.port, "/structure/beside.dcd?key=nothing",
                               headers=_cookie(session.key))
        assert status == 404, said
        status, headers, _ = _ask(session.port, "/structure/beside.dcd?key=" + session.key.key)
        assert status == 403 and "Set-Cookie" not in headers

    def test_the_session_says_its_keyed_address(self, session):
        parts = urlsplit(session.keyed_url)
        assert parts.port == session.port and parts.path == "/"
        assert parts.query == f"key={session.key.key}"
        assert session.key.key not in session.url


class TestTheKeyIsNeverLogged:

    def test_no_log_record_holds_the_key(self, tmp_path, config_dir, caplog, monkeypatch):
        """Over a session's life, a route that fails included, no record
        at any level holds the key."""
        from fastmdxplora.gui import server as server_module

        def fails(*_args, **_kwargs):
            raise RuntimeError("the listing broke")

        monkeypatch.setattr(server_module, "_artifact_records", fails)
        caplog.set_level(logging.DEBUG)
        started = start_dashboard_session(output=str(_study(tmp_path / "study")),
                                          host="127.0.0.1", port=0)
        try:
            key = started.key
            _ask(started.port, f"/?key={key.key}")
            _ask(started.port, f"/api/artifacts?key={key.key}")
            status, _, _ = _ask(started.port, "/api/artifacts", headers=_cookie(key))
            _ask(started.port, "/api/app-state", headers={launch_key.KEY_HEADER: key.key})
            _ask(started.port, "/api/app-state", headers={launch_key.KEY_HEADER: "wrong"})
        finally:
            started.stop()
        assert status == 500
        assert any("dashboard route" in record.getMessage() for record in caplog.records)
        for record in caplog.records:
            assert key.key not in record.getMessage(), record.getMessage()

    @pytest.mark.parametrize("terminal", [True, False], ids=["terminal", "a file"])
    def test_the_key_is_printed_once_and_only_to_a_terminal(self, tmp_path, config_dir, capsys,
                                                             monkeypatch, terminal):
        """To a terminal, the address with the key, once. To a file (a
        cluster job's output, often readable by every account), the bare
        address and the key file that holds the keyed one."""
        import sys

        monkeypatch.setattr(DashboardSession, "wait_forever", lambda self: None)
        monkeypatch.setattr(sys.stdout, "isatty", lambda: terminal, raising=False)
        seen = []
        monkeypatch.setattr(launch_key, "started",
                            lambda port, key, _real=launch_key.started: (seen.append(key), _real(port, key)))
        serve_dashboard(output=str(_study(tmp_path / "study")), host="127.0.0.1", port=0)
        printed = capsys.readouterr()
        assert len(seen) == 1
        assert printed.out.count(seen[0].key) == (1 if terminal else 0), printed.out
        assert "running at http://127.0.0.1:" in printed.out
        if not terminal:
            assert str(config_dir / "gui-keys") in printed.out
        assert seen[0].key not in printed.err

    def test_a_run_with_the_gui_prints_the_keyed_address_once(self, tmp_path, config_dir, capsys,
                                                               monkeypatch):
        """`fastmdx run --dashboard` and `explore --dashboard` start the GUI
        beside the study (`_start_dashboard_for_command`): the address with
        the key is printed once."""
        import argparse

        from fastmdxplora.cli.main import _start_dashboard_for_command

        # Set by the command for the orchestrator; given back after.
        monkeypatch.setenv("FASTMDX_DASHBOARD_ACTIVE", "")
        monkeypatch.setenv("FASTMDX_DASHBOARD_OUTPUT", "")
        args = argparse.Namespace(dashboard=True, dashboard_host="127.0.0.1", dashboard_port=0,
                                  no_dashboard=False, dashboard_stop_on_complete=False)
        import sys

        monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
        session = _start_dashboard_for_command(args, _study(tmp_path / "study"))
        try:
            printed = capsys.readouterr().out
            assert session is not None and session.key is not None
            assert printed.count(session.key.key) == 1, printed
            assert session.keyed_url in printed
        finally:
            if session is not None:
                session.stop()


class TestTheKeyFile:

    def test_it_is_private_from_the_moment_it_exists_and_gone_when_it_stops(self, tmp_path, config_dir):
        # A umask that would leave a file readable by all, had the file been
        # written first and narrowed after.
        old = os.umask(0)
        try:
            started = start_dashboard_session(output=str(_study(tmp_path / "study")),
                                              host="127.0.0.1", port=0)
        finally:
            os.umask(old)
        try:
            path = started.key.file
            assert path == config_dir / "gui-keys" / f"{launch_key._file_stem(started.port)}.url"
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
            assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
            assert path.read_text(encoding="utf-8").strip() == started.keyed_url
        finally:
            started.stop()
        assert not path.exists()

    def test_two_launches_two_files_and_neither_takes_the_other_s_cookie(self, tmp_path, config_dir):
        first = start_dashboard_session(output=str(_study(tmp_path / "one")), host="127.0.0.1", port=0)
        second = start_dashboard_session(output=str(_study(tmp_path / "two")), host="127.0.0.1", port=0)
        try:
            assert first.key.file != second.key.file
            assert first.key.file.exists() and second.key.file.exists()
            assert first.key.cookie_name != second.key.cookie_name
            for mine, theirs in ((first, second), (second, first)):
                status, _, _ = _ask(mine.port, "/api/app-state", headers=_cookie(theirs.key))
                assert status == 403
                status, _, _ = _ask(mine.port, "/api/app-state", headers=_cookie(mine.key))
                assert status == 200
        finally:
            files = first.key.file, second.key.file
            first.stop()
            second.stop()
        assert not any(path.exists() for path in files)

    def test_the_browser_is_opened_through_a_private_page(self, tmp_path, config_dir, monkeypatch):
        """The address is opened through a page as private as the key file:
        a browser started with the address in its arguments shows the key to
        every account that lists the machine's processes."""
        import webbrowser

        # Over SSH none is opened (`test_the_gui_key_on_clusters_and_tunnels`).
        for name in ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY", "BROWSER"):
            monkeypatch.delenv(name, raising=False)
        opened = []
        monkeypatch.setattr(webbrowser, "open", lambda url, new=0: opened.append(url))
        started = start_dashboard_session(output=str(_study(tmp_path / "study")),
                                          host="127.0.0.1", port=0)
        try:
            launch_key.open_in_browser(started.keyed_url + "#analysis")
            assert len(opened) == 1 and started.key.key not in opened[0]
            page = Path(urlsplit(opened[0]).path)
            assert stat.S_IMODE(page.stat().st_mode) == 0o600
            assert f'url={started.keyed_url}#analysis"' in page.read_text(encoding="utf-8")
        finally:
            started.stop()
        assert not page.exists()


class TestEdges:

    def test_an_absolute_address_in_the_request_line_is_not_redirected_to(self, session):
        """The redirect names the path and query only: an absolute-form
        request line names a host this answer must not send anyone to."""
        import socket

        with socket.create_connection(("127.0.0.1", session.port), timeout=10) as sock:
            sock.sendall(f"GET http://elsewhere.example/?key={session.key.key}&a=1 HTTP/1.1\r\n"
                         "Host: 127.0.0.1\r\n\r\n".encode())
            head = sock.makefile("rb").read(2000).decode("latin-1")
        assert head.startswith("HTTP/1.0 303") or head.startswith("HTTP/1.1 303"), head
        location = re.search(r"(?im)^Location: (.*)$", head).group(1).strip()
        assert location == "/?a=1", location

    def test_a_key_folder_that_is_a_link_is_left_alone(self, tmp_path, config_dir):
        """Another account could swap what is written in a folder that is
        not this account's alone: nothing is saved there, and the GUI is
        still answered at its printed address."""
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        config_dir.mkdir(parents=True, exist_ok=True)
        (config_dir / "gui-keys").symlink_to(elsewhere)
        started = start_dashboard_session(output=str(_study(tmp_path / "study")),
                                          host="127.0.0.1", port=0)
        try:
            assert started.key.file is None and list(elsewhere.iterdir()) == []
            status, _, _ = _ask(started.port, "/api/app-state", headers=_cookie(started.key))
            assert status == 200
        finally:
            started.stop()

    def test_a_port_without_a_key_opens_no_browser(self, monkeypatch):
        """Never the key on a browser's command line: with no opener page,
        nothing is opened and the printed address stands."""
        import webbrowser

        opened = []
        monkeypatch.setattr(webbrowser, "open", lambda url, new=0: opened.append(url))
        launch_key.open_in_browser("http://127.0.0.1:9/?key=" + "k" * 43)
        assert opened == []

    def test_a_terminate_signal_stops_the_gui_and_removes_its_key_file(self, tmp_path, config_dir,
                                                                       monkeypatch):
        import signal

        if threading.current_thread() is not threading.main_thread():
            pytest.skip("signals are handled in the main thread only")
        files = []

        def terminated(self) -> None:
            files.append(self.key.file)
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(5)

        class NotTheGuis(Exception):
            pass

        def ours(_signum, _frame):
            # Reached only if the GUI did not take the signal while serving.
            raise NotTheGuis()

        monkeypatch.setattr(DashboardSession, "wait_forever", terminated)
        before = signal.signal(signal.SIGTERM, ours)
        try:
            with pytest.raises(SystemExit) as stopped:
                serve_dashboard(output=str(_study(tmp_path / "study")), host="127.0.0.1", port=0)
            assert signal.getsignal(signal.SIGTERM) is ours
        finally:
            signal.signal(signal.SIGTERM, before)
        assert stopped.value.code == 128 + signal.SIGTERM
        assert files and not files[0].exists()

    @pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"])
    def test_a_signal_that_stops_the_gui_is_said(self, tmp_path, config_dir, monkeypatch,
                                                 capsys, name):
        """Stopped by Ctrl-C the GUI said "GUI stopped."; stopped by a job's
        end or a closed terminal it said nothing. Now it says which."""
        import signal

        if threading.current_thread() is not threading.main_thread():
            pytest.skip("signals are handled in the main thread only")
        number = getattr(signal, name)
        if signal.getsignal(number) is signal.SIG_IGN:
            pytest.skip(f"{name} is ignored here (nohup): the GUI leaves it so")

        def signalled(self) -> None:
            os.kill(os.getpid(), number)
            time.sleep(5)

        monkeypatch.setattr(DashboardSession, "wait_forever", signalled)
        with pytest.raises(SystemExit) as stopped:
            serve_dashboard(output=str(_study(tmp_path / "study")), host="127.0.0.1", port=0)
        assert stopped.value.code == 128 + number
        assert f"GUI stopped ({name})." in capsys.readouterr().out


def test_a_gui_kept_after_its_study_says_the_signal_that_stopped_it(capsys, monkeypatch):
    """The GUI kept after a `--dashboard` study, stopped by SIGTERM, says so;
    a terminal already gone is not written to."""
    import argparse
    import io
    import signal
    import sys

    from fastmdxplora.cli.main import _finish_dashboard_for_command

    class Session:
        url = "http://127.0.0.1:9"
        stopped = False

        def wait_forever(self):
            raise SystemExit(128 + signal.SIGTERM)

        def stop(self):
            Session.stopped = True

    args = argparse.Namespace(dashboard_stop_on_complete=False)
    with pytest.raises(SystemExit):
        _finish_dashboard_for_command(Session(), args)
    assert "GUI stopped (SIGTERM)." in capsys.readouterr().out and Session.stopped

    class Gone(io.StringIO):
        def write(self, _text):
            raise BrokenPipeError()

    # Its terminal closed (SIGHUP): nothing written, and no error in place
    # of the stop.
    from fastmdxplora.gui.server import _said_stopped_by_a_signal

    monkeypatch.setattr(sys, "stdout", Gone())
    _said_stopped_by_a_signal(SystemExit(128 + signal.SIGHUP))


def test_beyond_loopback_the_key_is_needed_and_the_list_still_holds(tmp_path, config_dir):
    """Bound to every address, the read-only list answers only with the key;
    a route off the list is refused with it too."""
    started = start_dashboard_session(output=str(_study(tmp_path / "study")),
                                      host="0.0.0.0", port=0)
    try:
        assert started.key is not None
        status, _, _ = _ask(started.port, "/api/app-state")
        assert status == 403
        status, _, _ = _ask(started.port, "/api/app-state", headers=_cookie(started.key))
        assert status == 200
        status, _, said = _ask(started.port, "/api/browse", headers=_cookie(started.key))
        assert status == 403 and b"only the address printed" not in said
        status, _, said = _ask(started.port, "/?key=wrong")
        # Beyond loopback the refusal names no path of this machine.
        assert status == 403 and str(config_dir).encode() not in said
    finally:
        started.stop()


def test_hosted_makes_no_key(tmp_path, config_dir):
    """Hosted, the proxy's secret is the trust: no key, no key file, no
    redirect."""
    workspace = _study(tmp_path / "person")
    hosting = Hosting(workspace=workspace.resolve(), allowed_hosts=frozenset({"gui.example"}),
                      secret="s" * 32)
    started = start_dashboard_session(output=str(workspace), host="127.0.0.1", port=0,
                                      hosting=hosting)
    try:
        assert started.key is None and started.keyed_url == started.url
        assert not (config_dir / "gui-keys").exists()
        headers = {"Host": "gui.example", SECRET_HEADER: "s" * 32}
        status, _, _ = _ask(started.port, "/api/app-state", headers=headers)
        assert status == 200
        status, _, _ = _ask(started.port, "/?key=anything", headers=headers)
        assert status == 200
    finally:
        started.stop()


def test_the_browser_is_opened_once_the_gui_answers(tmp_path, config_dir, monkeypatch):
    """The readiness probe sends the key: unkeyed, every try was refused and
    the browser opened only after its hundredth, about 10 s late."""
    opened = threading.Event()
    when = {}

    def ready(url: str) -> None:
        when["at"] = time.monotonic()
        when["url"] = url
        opened.set()

    began = {}

    def waits(self) -> None:
        began["at"] = time.monotonic()
        opened.wait(15)

    monkeypatch.setattr(DashboardSession, "wait_forever", waits)
    serve_dashboard(output=str(_study(tmp_path / "study")), host="127.0.0.1", port=0,
                    on_ready=ready)
    assert opened.is_set()
    assert when["at"] - began["at"] < 2.0
    assert "key=" in when["url"]


def test_the_readiness_probe_goes_to_no_proxy(tmp_path, config_dir, monkeypatch):
    """An `http_proxy` in the environment (common on clusters) was sent
    every try of the probe, with the key in its header."""
    import http.server

    asked = []

    class Proxy(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            asked.append(dict(self.headers))
            self.send_error(502)

        def log_message(self, *args):
            return

    proxy = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{proxy.server_address[1]}")
    monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{proxy.server_address[1]}")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    # `urlopen`'s shared opener, built earlier without the proxy, would hide
    # one the probe takes from the environment.
    import urllib.request

    monkeypatch.setattr(urllib.request, "_opener", None)
    opened = threading.Event()
    monkeypatch.setattr(DashboardSession, "wait_forever", lambda self: opened.wait(15))
    try:
        serve_dashboard(output=str(_study(tmp_path / "study")), host="127.0.0.1", port=0,
                        on_ready=lambda url: opened.set())
    finally:
        proxy.shutdown()
    assert opened.is_set()
    assert asked == [], asked[:1]


def test_in_a_browser_the_keyed_address_lands_on_its_page_and_study_files_open(tmp_path, config_dir):
    """The keyed address with `#analysis` lands on the Analysis page with
    no key in the address bar; a reload works; a study's report opened, a
    link in it followed in the same tab and a new one; an SVG opened."""
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    study = _study(tmp_path / "study")
    # Text a browser shows, not one it saves as a download.
    (study / "analysis" / "rmsd.txt").write_text("frame,rmsd\n0,0.1\n", encoding="utf-8")
    (study / "analysis" / "rmsd.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>',
        encoding="utf-8")
    (study / "report" / "dashboard.html").write_text(
        '<!doctype html><title>Report</title>'
        '<a id="same" href="../analysis/rmsd.txt">data</a>'
        '',
        encoding="utf-8")
    started = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            context = browser.new_context()
            page = context.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(started.keyed_url + "#analysis", wait_until="domcontentloaded")
            page.wait_for_function("() => document.documentElement.dataset.page === 'analysis'",
                                   timeout=30000)
            landed = page.url
            page.reload(wait_until="domcontentloaded")
            page.wait_for_function("() => document.documentElement.dataset.page === 'analysis'",
                                   timeout=30000)
            status = page.evaluate("async () => (await fetch('/api/app-state')).status")
            # In a tab of its own, as the Files page opens a study's report.
            page = context.new_page()
            report = page.goto(started.url + "/artifacts/report/dashboard.html")
            with page.expect_navigation():
                page.click("#same")
            followed = page.evaluate("() => document.body.innerText")
            # In a new tab, as a person opens it there: the sandbox the
            # study's page is served in lets it open no tab itself.
            tab = context.new_page()
            tab.goto(started.url + "/artifacts/analysis/rmsd.txt")
            in_tab = tab.evaluate("() => document.body.innerText")
            svg = page.goto(started.url + "/artifacts/analysis/rmsd.svg")
            browser.close()
    finally:
        started.stop()
    assert "key=" not in landed and landed.endswith("#analysis"), landed
    assert status == 200
    assert report is not None and report.status == 200
    assert "frame,rmsd" in followed
    assert "frame,rmsd" in in_tab
    assert svg is not None and svg.status == 200
    assert errors == [], errors


def _a_report_with_figures(study):
    """A report naming its figures as `report_dashboard` does: lazily, one far
    down the page, one with a space in its name."""
    import base64

    figures = study / "analysis" / "rmsd"
    figures.mkdir(parents=True, exist_ok=True)
    (figures / "rmsd.png").write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))
    (figures / "by residue.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>', encoding="utf-8")
    (study / "analysis" / "rmsd.txt").write_text("frame,rmsd\n", encoding="utf-8")
    (study / "report" / "dashboard.html").write_text(
        "<!doctype html><title>Report</title>"
        '<img id="near" src="../analysis/rmsd/rmsd.png" loading="lazy"><div style="height:9000px"></div>'
        '<img id="far" src="../analysis/rmsd/by%20residue.svg?v=2" loading="lazy">'
        '<a id="data" href="../analysis/rmsd.txt">data</a>', encoding="utf-8")


def _bare(started, path, cookie=None, method="GET"):
    """One request as a program sends it, no redirect followed."""
    import http.client

    parts = urlsplit(started.url)
    connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=20)
    connection.request(method, path, headers={"Cookie": cookie} if cookie else {})
    answer = connection.getresponse()
    body = answer.read()
    connection.close()
    return answer, body


def test_a_page_s_ticket_shows_its_study_s_images_and_nothing_else(tmp_path, config_dir):
    """Shown in a sandbox, a report sends no cookie with what it loads: each
    figure, a file of its own, was refused. Its address now holds a ticket
    for them, which opens nothing else, and only for this study and launch."""
    study = _study(tmp_path / "study")
    _a_report_with_figures(study)
    (study / ".kept").mkdir()
    (study / ".kept" / "hidden.png").write_bytes(b"x")
    (study / "analysis" / "named.png").symlink_to(study / "analysis" / "rmsd.txt")
    (tmp_path / "outside.png").write_bytes(b"x")
    started = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        key = started.key
        cookie = f"{key.cookie_name}={key.key}"
        page = "/artifacts/report/dashboard.html"
        refused, _ = _bare(started, page)
        moved, _ = _bare(started, page + "?v=3", cookie)
        ticketed = moved.headers["Location"]
        shown, _ = _bare(started, ticketed, cookie)
        base = ticketed.split("report/")[0]
        given = {path: _bare(started, base + path)[0].status for path in (
            "analysis/rmsd/rmsd.png", "analysis/rmsd/by%20residue.svg?v=2",
            "report/dashboard.html", "analysis/rmsd.txt", "analysis/named.png",
            "analysis/rmsd/rmsd.png?download=1", ".kept/hidden.png", "../outside.png",
            "%2e%2e/outside.png")}
        posted, _ = _bare(started, base + "analysis/rmsd/rmsd.png", method="POST")
        sized = _bare(started, base + "analysis/rmsd/rmsd.png", method="HEAD")[0].status
        elsewhere = [_bare(started, base.replace("/artifacts/", prefix) + rest)[0].status
                     for prefix, rest in (("/api/", "app-state"), ("/", ""))]
        earlier = _bare(started, "/artifacts/~" + "0" * 32 + "/analysis/rmsd/rmsd.png")[0].status
        again, _ = _bare(started, "/artifacts/~" + "0" * 32 + "/report/dashboard.html", cookie)
        # A link of a page of another study, pressed with this launch's cookie.
        left = [_bare(started, "/artifacts/~" + "0" * 32 + "/" + path, cookie)[0].status
                for path in ("analysis/rmsd/rmsd.png", "analysis/rmsd.txt",
                             "report/dashboard.html?download=1")]
        plain = _bare(started, "/artifacts/analysis/rmsd/rmsd.png")[0].status
    finally:
        started.stop()
    assert refused.status == 403 and refused.headers["Location"] is None
    assert moved.status == 303 and ticketed.endswith("/report/dashboard.html?v=3")
    assert key.key not in ticketed
    assert shown.status == 200
    assert shown.headers["Content-Security-Policy"] == "sandbox allow-scripts"
    assert shown.headers["Referrer-Policy"] == "no-referrer"
    assert [given.pop("analysis/rmsd/rmsd.png"),
            given.pop("analysis/rmsd/by%20residue.svg?v=2")] == [200, 200]
    assert set(given.values()) == {403}, given
    assert posted.status == sized == 403 and elsewhere == [403, 403]
    assert earlier == plain == 403 and left == [403, 403, 403]
    # A page kept from an earlier launch, opened again with this one's cookie.
    assert again.status == 303 and again.headers["Location"] == base + "report/dashboard.html"
    assert key.images_ticket(study) != key.images_ticket(tmp_path / "other")
    assert key.images_ticket(study) != type(key)().images_ticket(study)


def test_in_a_browser_a_report_shows_its_figures(tmp_path, config_dir):
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    study = _study(tmp_path / "study")
    _a_report_with_figures(study)
    started = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.goto(started.url + "/artifacts/report/dashboard.html")
            for figure in ("#near", "#far"):
                page.locator(figure).scroll_into_view_if_needed()
                page.wait_for_function(
                    "id => document.querySelector(id).complete", arg=figure, timeout=30000)
                assert page.evaluate("id => document.querySelector(id).naturalWidth", figure) > 0
            with page.expect_navigation():
                page.click("#data")
            assert "frame,rmsd" in page.evaluate("() => document.body.innerText")
            browser.close()
    finally:
        started.stop()


def test_fastmdx_gui_stopped_by_sigterm_says_so_and_leaves_no_key(tmp_path):
    """`fastmdx gui` ended by a job's end (SIGTERM): it says it stopped, as
    after a Ctrl-C, exits 143 and leaves no key file."""
    import signal
    import subprocess
    import sys

    settings = tmp_path / "settings"
    env = {**os.environ, "FASTMDXPLORA_CONFIG_DIR": str(settings), "PYTHONUNBUFFERED": "1"}
    gui = subprocess.Popen(
        [sys.executable, "-m", "fastmdxplora", "gui", "--output", str(tmp_path),
         "--no-browser", "--port", "0"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    lines = []
    # Ended if it never says it is ready, so the read below cannot hang.
    deadline = threading.Timer(120, gui.kill)
    deadline.start()
    try:
        for line in gui.stdout:
            lines.append(line)
            if line.startswith("Press Ctrl+C"):
                break
        keys = list((settings / "gui-keys").glob("*.url"))
        gui.send_signal(signal.SIGTERM)
        said, _ = gui.communicate(timeout=30)
    finally:
        deadline.cancel()
        if gui.poll() is None:
            gui.kill()
    assert keys, "".join(lines)
    assert gui.returncode == 128 + signal.SIGTERM, said
    assert said.endswith("\nGUI stopped (SIGTERM).\n"), said[-200:]
    assert not any(key.exists() for key in keys)


def test_a_closed_terminal_with_a_study_still_running_ends_as_the_signal_says(monkeypatch):
    """Its terminal closed (SIGHUP) with a study still running, the GUI's
    word that the study goes on raised on the dead terminal: a traceback,
    and exit 1 in place of 129."""
    import io
    import signal
    import sys

    from fastmdxplora.gui import server

    class Running:
        pid = 4242

        def poll(self):
            return None

    class Session:
        url = keyed_url = "http://127.0.0.1:9"
        key = None
        port_was_changed = False
        root = "study"
        runtime = type("Runtime", (), {"process": Running(), "running_root": "study"})()

        def wait_forever(self):
            # The terminal goes, and with it the SIGHUP.
            monkeypatch.setattr(sys, "stdout", Gone())
            raise SystemExit(128 + signal.SIGHUP)

        def stop(self):
            pass

    class Gone(io.StringIO):
        def write(self, _text):
            raise OSError(5, "Input/output error")

    monkeypatch.setattr(server, "start_dashboard_session", lambda **_: Session())
    with pytest.raises(SystemExit) as stopped:
        server._serve_until_stopped(output="study", host="127.0.0.1", port=0, config=None,
                                    home_mode=False, exploration_root=None, on_ready=None,
                                    hosting=None)
    assert stopped.value.code == 128 + signal.SIGHUP


@pytest.mark.parametrize("where", ["gui", "after a study"])
def test_a_ctrl_c_with_its_output_s_reader_gone_stops_it_quietly(monkeypatch, where):
    """`fastmdx gui | tee log` with tee gone, then Ctrl-C: "GUI stopped."
    raised on the dead pipe, a BrokenPipeError and exit 1 in place of the
    quiet stop a Ctrl-C makes."""
    import argparse
    import io
    import sys

    from fastmdxplora.cli.main import _finish_dashboard_for_command
    from fastmdxplora.gui import server

    class Gone(io.StringIO):
        def write(self, _text):
            raise BrokenPipeError(32, "Broken pipe")

    class Running:
        pid = 4242

        def poll(self):
            return None

    class Session:
        url = keyed_url = "http://127.0.0.1:9"
        key = None
        port_was_changed = False
        root = "study"
        runtime = type("Runtime", (), {"process": Running(), "running_root": "study"})()
        stopped = False

        def wait_forever(self):
            monkeypatch.setattr(sys, "stdout", Gone())
            raise KeyboardInterrupt

        def stop(self):
            Session.stopped = True

    if where == "gui":
        monkeypatch.setattr(server, "start_dashboard_session", lambda **_: Session())
        server._serve_until_stopped(output="study", host="127.0.0.1", port=0, config=None,
                                    home_mode=False, exploration_root=None, on_ready=None,
                                    hosting=None)
    else:
        _finish_dashboard_for_command(Session(), argparse.Namespace(
            dashboard_stop_on_complete=False))
    assert Session.stopped


def test_a_stop_said_to_a_dead_pipe_leaves_nothing_for_python_s_exit():
    """With its output a pipe (`| tee log`) and the reader gone, the failed
    word stayed in the buffer and Python's exit wrote it again: "Exception
    ignored ... BrokenPipeError" and exit 120 in place of a quiet stop."""
    import subprocess
    import sys

    script = ("import sys\n"
              "from fastmdxplora.gui.server import _said\n"
              "print('Watching: study')\n"
              "sys.stdin.readline()\n"
              "_said('\\nGUI stopped.')\n")
    env = {key: value for key, value in os.environ.items() if key != "PYTHONUNBUFFERED"}
    child = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    child.stdout.close()
    _, said = child.communicate(b"go\n", timeout=60)
    assert child.returncode == 0, said
    assert said == b"", said


def _gui_said_to(target, tmp_path, *, unbuffered: bool):
    """`fastmdx gui` with its output to ``target`` (a file or a pipe)."""
    import subprocess
    import sys

    env = {key: value for key, value in os.environ.items() if key != "PYTHONUNBUFFERED"}
    env["FASTMDXPLORA_CONFIG_DIR"] = str(tmp_path / "settings")
    if unbuffered:
        env["PYTHONUNBUFFERED"] = "1"
    return subprocess.Popen(
        [sys.executable, "-m", "fastmdxplora", "gui", "--output", str(tmp_path),
         "--no-browser", "--port", "0"],
        stdout=target, stderr=subprocess.PIPE, env=env)


def _key_file_made(tmp_path, gui) -> list:
    for _ in range(240):
        keys = list((tmp_path / "settings" / "gui-keys").glob("*.url"))
        if keys or gui.poll() is not None:
            return keys
        time.sleep(0.25)
    return []


def test_a_job_s_output_file_says_the_address_while_the_gui_serves(tmp_path):
    """Written to a file (a batch job's output), the GUI's address and where
    its key is saved stayed in Python's buffer until the GUI ended: the job's
    output said nothing of how to open it while it ran."""
    import signal

    log = tmp_path / "job.out"
    with open(log, "w") as target:
        gui = _gui_said_to(target, tmp_path, unbuffered=False)
    try:
        keys = _key_file_made(tmp_path, gui)
        said = ""
        for _ in range(40):
            said = log.read_text()
            if "Press Ctrl+C to stop." in said:
                break
            time.sleep(0.25)
        gui.send_signal(signal.SIGTERM)
        gui.communicate(timeout=30)
    finally:
        if gui.poll() is None:
            gui.kill()
    assert keys
    assert "FastMDXplora GUI running at" in said and keys[0].name in said, said
    assert "Press Ctrl+C to stop." in said, said


@pytest.mark.parametrize("line", ["GUI running at", "Requested port", "Watching:",
                                  "still running at"])
def test_a_stop_as_the_gui_says_its_first_lines_stops_the_session(monkeypatch, capsys, line):
    """A signal landing while the address was being said ended the GUI with
    no word and its session not stopped: only the wait after was guarded."""
    import argparse
    import signal

    from fastmdxplora.cli.main import _finish_dashboard_for_command
    from fastmdxplora.gui import server

    stopped = []

    class Session:
        url = keyed_url = "http://127.0.0.1:9"
        key = None
        port_was_changed = True
        requested_port, port = 8, 9
        root = "study"

        def wait_forever(self):
            raise AssertionError("it went on to wait")

        def stop(self):
            stopped.append(True)

    said = server._said

    def signalled(text):
        said(text)
        if line in text:
            os.kill(os.getpid(), signal.SIGTERM)

    if threading.current_thread() is not threading.main_thread():
        pytest.skip("signals are handled in the main thread only")
    monkeypatch.setattr(server, "_said", signalled)
    monkeypatch.setattr(server, "start_dashboard_session", lambda **_: Session())
    before = signal.getsignal(signal.SIGTERM)
    with pytest.raises(SystemExit) as end:
        if line == "still running at":
            _finish_dashboard_for_command(
                Session(), argparse.Namespace(dashboard_stop_on_complete=False))
        else:
            serve_dashboard(output="study", host="127.0.0.1", port=8)
    assert end.value.code == 128 + signal.SIGTERM and stopped == [True]
    assert capsys.readouterr().out.endswith("\nGUI stopped (SIGTERM).\n")
    assert signal.getsignal(signal.SIGTERM) is before
