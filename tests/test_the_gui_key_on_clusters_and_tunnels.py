"""The launch's key where people meet it: two nodes with one home folder, an
SSH session, a remote editor, a frame, a script.

Each launch saves its address, with its key, in a file named for the machine
and the port. Named for the port alone, a second node's GUI replaced the first
one's file, and in a job's output nothing else said the address.
"""

from __future__ import annotations

import argparse
import http.client
import io
import json
import os
import re
import socket
import sys
import webbrowser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from fastmdxplora.gui import launch_key
from fastmdxplora.gui.server import start_dashboard_session

DOCS = Path(__file__).resolve().parents[1] / "docs"
REMOTE = ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY", "BROWSER", "DISPLAY")


@pytest.fixture(autouse=True)
def at_this_machine(monkeypatch):
    """No SSH session, editor or display of the person running the tests."""
    for name in REMOTE:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture()
def settings(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "settings"
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(folder))
    return folder


@pytest.fixture()
def study(tmp_path) -> Path:
    folder = tmp_path / "study"
    (folder / "simulation").mkdir(parents=True)
    (folder / "exploration.yml").write_text("systems: []\n", encoding="utf-8")
    return folder


@pytest.fixture()
def session(study, settings):
    started = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    yield started
    started.stop()


@pytest.fixture()
def opened(monkeypatch) -> list[str]:
    seen: list[str] = []

    def opens(url: str, new: int = 0) -> bool:
        seen.append(url)
        return True

    monkeypatch.setattr(webbrowser, "open", opens)
    return seen


def _ask(port: int, path: str, headers: dict | None = None, method: str = "GET"):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        connection.request(method, path, headers=headers or {})
        answer = connection.getresponse()
        return answer.status, answer.headers, answer.read().decode("utf-8")
    finally:
        connection.close()


class TestTwoNodesWithOneHomeFolder:

    def test_each_keeps_its_own_address_on_one_port(self, settings, monkeypatch):
        keys = {}
        for node in ("gpu-07.cluster", "gpu-08.cluster"):
            monkeypatch.setattr(socket, "gethostname", lambda node=node: node)
            key = keys[node] = launch_key.LaunchKey()
            key.save(8765, key.keyed("http://127.0.0.1:8765/"))
            key.opener(8765, key.keyed("http://127.0.0.1:8765/"))
        first, second = keys.values()
        assert first.file.name == "gpu-07.cluster-8765.url"
        assert first.key in first.file.read_text(encoding="utf-8")
        assert first.key in first.opener_file.read_text(encoding="utf-8")
        assert second.key in second.file.read_text(encoding="utf-8")
        second.remove()
        assert first.file.exists() and first.opener_file.exists()
        first.remove()
        assert list((settings / "gui-keys").iterdir()) == []

    def test_a_launch_replaces_what_one_killed_left_on_its_machine_and_port(self, settings):
        killed, now = launch_key.LaunchKey(), launch_key.LaunchKey()
        killed.save(8765, killed.keyed("http://127.0.0.1:8765/"))
        now.save(8765, now.keyed("http://127.0.0.1:8765/"))
        assert killed.file == now.file
        assert now.key in now.file.read_text(encoding="utf-8")

    @pytest.mark.parametrize("name", ["../../etc/x", "a b", "a_b", "", ".", "nöde", "n" * 300])
    def test_any_machine_s_name_is_one_file_in_the_folder(self, settings, monkeypatch, name):
        monkeypatch.setattr(socket, "gethostname", lambda: name)
        key = launch_key.LaunchKey()
        assert key.save(8765, key.keyed("http://127.0.0.1:8765/")) is not None
        assert [path.name for path in (settings / "gui-keys").iterdir()] == [key.file.name]
        assert re.fullmatch(r"[A-Za-z0-9._-]+-8765\.url", key.file.name)

    def test_names_that_differ_only_in_what_is_changed_are_told_apart(self, settings, monkeypatch):
        files = set()
        for name in ("a b", "a_b", "a/b", "n" * 120, "n" * 121):
            monkeypatch.setattr(socket, "gethostname", lambda name=name: name)
            key = launch_key.LaunchKey()
            files.add(key.save(8765, key.keyed("http://127.0.0.1:8765/")))
        assert len(files) == 5


class TestTheBrowserOnAnotherMachine:

    @pytest.mark.parametrize("given", [
        {"SSH_CONNECTION": "10.0.0.1 5 10.0.0.2 22"},
        {"SSH_TTY": "/dev/pts/3"},
        {"SSH_CONNECTION": "10.0.0.1 5 10.0.0.2 22", "DISPLAY": ":0", "BROWSER": "/x/browser.sh"},
        # A container or a tunnel of an editor: no SSH variable.
        {"BROWSER": "/home/me/.vscode-server/cli/servers/s/server/bin/helpers/browser.sh"},
    ])
    def test_nothing_is_opened_and_the_port_to_forward_is_said(self, session, opened, capsys,
                                                               monkeypatch, given):
        for name, value in given.items():
            monkeypatch.setenv(name, value)
        launch_key.open_in_browser(session.keyed_url)
        said = capsys.readouterr().err
        assert opened == [] and session.key.opener_file is None
        assert "The browser was not opened" in said
        # Printed to no terminal, the address above is one that is refused.
        assert str(session.key.file) in said and "printed above" not in said
        assert (f"ssh -L {session.port}:localhost:{session.port} {socket.gethostname()} "
                "(for a compute node, add -J") in said
        monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
        launch_key.open_in_browser(session.keyed_url)
        assert "Open the address printed above on your own machine" in capsys.readouterr().err
        assert session.key.key not in said

    @pytest.mark.parametrize("bound, forward, instead", [
        ("127.0.0.1", "8765:localhost:8765", ""),
        ("0.0.0.0", "8765:localhost:8765", ", with 127.0.0.1 in place of 0.0.0.0,"),
        ("10.1.2.3", "8765:10.1.2.3:8765", ", with 127.0.0.1 in place of 10.1.2.3,"),
    ])
    def test_the_tunnel_ends_where_the_gui_listens(self, opened, capsys, monkeypatch, bound,
                                                   forward, instead):
        monkeypatch.setenv("SSH_TTY", "/dev/pts/3")
        launch_key.open_in_browser(f"http://{bound}:8765/?key=k")
        said = capsys.readouterr().err
        assert f"ssh -L {forward} " in said and opened == []
        assert f"on your own machine{instead or ','} with port 8765" in said

    def test_whatever_goes_wrong_the_command_says_the_browser_was_not_opened(
            self, tmp_path, capsys, monkeypatch):
        from fastmdxplora.cli.main import main

        def fails(_url: str) -> None:
            raise RuntimeError("anything")

        monkeypatch.setattr(launch_key, "open_in_browser", fails)
        monkeypatch.setattr("fastmdxplora.gui.server.serve_dashboard",
                            lambda **given: given["on_ready"]("http://127.0.0.1:9/?key=k"))
        main(["gui", "--output", str(tmp_path)])
        said = capsys.readouterr()
        assert "The browser was not opened" in said.err and "key=k" not in said.err + said.out

    @pytest.mark.parametrize("given", [
        {}, {"BROWSER": "firefox"}, {"DISPLAY": ":0"},
        # `ssh -X`: the browser runs on this machine and is shown on theirs.
        {"SSH_CONNECTION": "10.0.0.1 5 10.0.0.2 22", "DISPLAY": "localhost:10.0"},
    ])
    def test_a_browser_of_this_machine_is_opened(self, session, opened, capsys, monkeypatch, given):
        for name, value in given.items():
            monkeypatch.setenv(name, value)
        launch_key.open_in_browser(session.keyed_url)
        assert len(opened) == 1 and opened[0].startswith("file://")
        assert capsys.readouterr().err == ""

    @pytest.mark.parametrize("answer", [False, webbrowser.Error("none"), OSError("none")])
    def test_a_machine_with_no_browser_says_so(self, session, capsys, monkeypatch, answer):
        def opens(url: str, new: int = 0) -> bool:
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(webbrowser, "open", opens)
        launch_key.open_in_browser(session.keyed_url)
        said = capsys.readouterr().err
        assert "The browser was not opened" in said and session.key.key not in said


def test_a_settings_folder_given_from_here_is_opened_and_removed_from_anywhere(
        study, opened, tmp_path, monkeypatch):
    """`FASTMDXPLORA_CONFIG_DIR=conf`: no `file://` address can be made of a
    path given from the working folder, so nothing opened, with no word."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", "conf")
    started = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        assert started.key.file.parent == tmp_path / "conf" / "gui-keys"
        launch_key.open_in_browser(started.keyed_url)
        assert Path(unquote(urlsplit(opened[0]).path)) == started.key.opener_file
        monkeypatch.chdir(elsewhere)
    finally:
        started.stop()
    assert list((tmp_path / "conf" / "gui-keys").iterdir()) == []


def test_a_working_folder_that_is_gone_does_not_stop_the_launch(study, tmp_path, monkeypatch, caplog):
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", "conf")
    gone.rmdir()
    started = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        assert started.key.file is None
        assert any("was not saved" in record.getMessage() for record in caplog.records)
    finally:
        started.stop()
        monkeypatch.chdir(tmp_path)


class TestTheRefusal:

    def test_a_script_is_told_the_header_in_json(self, session):
        status, headers, said = _ask(session.port, "/api/app-state")
        answer = json.loads(said)
        assert status == 403 and headers["Content-Type"].startswith("application/json")
        assert headers[launch_key.REFUSED_HEADER] == "launch-key"
        assert answer["ok"] is False and answer["refused"] == "launch_key"
        assert launch_key.KEY_HEADER in answer["error"]
        assert "only the address printed" in answer["error"]

    @pytest.mark.parametrize("sent", [{"Sec-Fetch-Mode": "cors"},
                                      {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}])
    def test_the_page_s_own_requests_get_no_json_to_take_for_an_answer(self, session, sent):
        """An old tab, after a relaunch on the port, read the refusal as its
        defaults: a false notice, and fields lost from the New study form."""
        status, headers, said = _ask(session.port, "/api/defaults", sent)
        assert status == 403 and headers[launch_key.REFUSED_HEADER] == "launch-key"
        assert headers["Content-Type"].startswith("text/html") and said.startswith("<!doctype")

    def test_a_head_is_sent_no_body(self, session):
        """A body after a HEAD's headers would be read as the next answer."""
        with socket.create_connection(("127.0.0.1", session.port), timeout=10) as sock:
            sock.sendall(b"HEAD /api/app-state HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                         b"Connection: close\r\n\r\n")
            answer = sock.makefile("rb").read()
        assert b" 403 " in answer.split(b"\r\n")[0] and answer.endswith(b"\r\n\r\n")

    def test_the_page_says_where_the_file_is_and_what_a_name_lets_in(self, session, settings):
        _, headers, said = _ask(session.port, "/")
        assert headers["Content-Type"].startswith("text/html")
        for words in ("on the machine running the GUI", "one from an earlier start no longer works",
                      "gui-keys/&lt;machine&gt;-&lt;port&gt;.url", "127.0.0.1 and localhost count as two addresses", "width=device-width",
                      "<h1>Open the address with the key</h1>",
                      launch_key.KEY_HEADER):
            assert words in said
        assert "tab of its own" not in said
        # Whoever reads it may be the account it refuses.
        assert str(settings) not in said and socket.gethostname() not in re.sub("localhost", "", said)

    @pytest.mark.parametrize("dest", ["iframe", "frame", "embed", "object"])
    def test_in_a_frame_it_says_to_open_a_tab(self, session, dest):
        _, _, said = _ask(session.port, "/", {"Sec-Fetch-Dest": dest, "Sec-Fetch-Site": "cross-site"})
        assert "open it in a tab of its own" in said
        _, _, said = _ask(session.port, "/", {"Sec-Fetch-Dest": "document"})
        assert "tab of its own" not in said


class TestAnEarlierLaunchSAddress:

    def test_a_browser_let_in_is_sent_to_the_address_without_that_key(self, session):
        cookie = {"Cookie": f"{session.key.cookie_name}={session.key.key}"}
        status, headers, _ = _ask(session.port, "/?key=an-earlier-launch-s&panel=files", cookie)
        assert status == 303 and headers["Location"] == "/?panel=files"
        assert "Set-Cookie" not in headers

    def test_a_post_with_it_is_refused_not_redirected(self, session):
        status, headers, _ = _ask(session.port, "/?key=an-earlier-launch-s",
                                  {"Cookie": f"{session.key.cookie_name}={session.key.key}"}, "POST")
        assert status == 403 and "Location" not in headers

    def test_one_not_let_in_is_refused(self, session):
        other = launch_key.LaunchKey()
        for sent in ({}, {"Cookie": f"{other.cookie_name}={other.key}"},
                     {"Cookie": f"{session.key.cookie_name}={other.key}"}):
            status, headers, _ = _ask(session.port, "/?key=an-earlier-launch-s", sent)
            assert status == 403 and "Set-Cookie" not in headers


class TestTheAddressSaidAgain:

    def test_as_an_exploration_ends_the_file_is_named_and_never_the_key(self, session, capsys,
                                                                       monkeypatch):
        from fastmdxplora.cli.main import _finish_dashboard_for_command

        monkeypatch.setattr(type(session), "wait_forever", lambda self: None)
        file, key = session.key.file, session.key.key
        _finish_dashboard_for_command(session, argparse.Namespace(dashboard_stop_on_complete=False))
        said = capsys.readouterr().out
        line = next(line for line in said.splitlines() if "still running at" in line)
        assert str(file) in line and session.url in line and key not in said

    def test_with_no_file_the_printed_address_is_named(self):
        key = launch_key.LaunchKey()
        said = launch_key.address_said_again("http://127.0.0.1:8765", key)
        assert "printed as it started" in said and key.key not in said
        assert launch_key.address_said_again("http://127.0.0.1:8765", None) == "http://127.0.0.1:8765"

    def test_the_run_s_banner_sends_to_the_address_with_the_key(self, session, monkeypatch):
        """Its Watch and GUI lines said a bare address, which is refused, at
        the port asked for though another was taken."""
        from fastmdxplora.utils import presenter

        for name in ("FASTMDX_DASHBOARD_ACTIVE", "FASTMDX_DASHBOARD_URL"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setattr(sys, "argv", ["fastmdx", "explore", "--system", "1L2Y", "--dashboard"])

        def banner() -> str:
            stream = io.StringIO()
            presenter.SessionPresenter(stream=stream).banner(system="1L2Y", output="runs/x")
            return stream.getvalue()

        monkeypatch.setattr(launch_key, "_live", {session.port: session.key})
        said = banner()
        assert said.count("open the address with the key, as said above") == 2
        assert "http://" not in said and session.key.key not in said
        monkeypatch.setattr(launch_key, "_live", {})
        assert banner().count("http://127.0.0.1:8765") == 2

    @pytest.mark.parametrize("terminal", [True, False])
    def test_bound_to_every_address_it_says_what_another_machine_opens(self, settings, terminal):
        stream = io.StringIO()
        stream.isatty = lambda: terminal
        key = launch_key.LaunchKey()
        for host, said_so in (("0.0.0.0", True), ("127.0.0.1", False)):
            bare = f"http://{host}:8765"
            key.save(8765, key.keyed(bare))
            said = launch_key.address_said(bare, key.keyed(bare), key, stream)
            assert ("in place of 0.0.0.0" in said) is said_so
            assert ("in place of 0.0.0.0" in launch_key.address_said_again(bare, key)) is said_so
            assert (key.key in said) is terminal


def test_the_docs_say_the_file_and_the_address_as_they_are():
    for name in ("gui.md", "clusters.md"):
        text = " ".join((DOCS / name).read_text(encoding="utf-8").split())
        assert "gui-keys/<machine>-<port>.url" in text and "gui-keys/<port>.url" not in text
        assert "with `localhost` in place of" not in text
    assert "open it in a tab of its own" in " ".join(
        (DOCS / "gui.md").read_text(encoding="utf-8").split())
    assert os.sep not in launch_key._file_stem(8765)
