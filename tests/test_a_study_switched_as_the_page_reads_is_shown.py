"""A study switched while the page reads the server is shown at once.

The page drops its change stream's first event when it has read the server
since the stream opened. A poll asked before the stream opened, whose reads
on the server came before a switch, was counted as having read it: the
switch was left to the 30 s poll. And the server looked at the study for
the stream's first time after sending its headers, on which the page counts
the stream open.
"""

from __future__ import annotations

import tempfile
import threading
import time
from urllib.parse import urlparse

import pytest

from fastmdxplora.gui import stream


def _study(folder):
    (folder / "simulation").mkdir(parents=True)
    (folder / "exploration.yml").write_text("systems: []\n", encoding="utf-8")
    return folder


def test_a_look_taken_before_the_stream_opened_is_its_first():
    """Given a look from before the headers, a later different one is a
    change, though nothing changes after the stream begins."""
    written = []
    looks = iter([("B",), ("B",), ("B",)])
    stream.changes(written.append, lambda: next(looks), closing=lambda: len(written) >= 2,
                   sleep=lambda _s: None, first=("A",))
    assert written[0].startswith(b"retry:")
    assert written[1] == b"event: change\ndata: {}\n\n", written


def test_the_server_looks_before_it_sends_the_stream_s_headers(tmp_path, monkeypatch):
    """The page counts the stream open on its headers: a study switched
    after must differ from the stream's first look."""
    from fastmdxplora.gui.server import start_dashboard_session

    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", tempfile.mkdtemp())
    here = _study(tmp_path / "workspace" / "here")
    session = start_dashboard_session(output=str(here), host="127.0.0.1", port=0)
    order = []
    handler = session.server.RequestHandlerClass
    sent = handler.end_headers

    def end_headers(self):
        if self.path.startswith("/api/stream"):
            order.append("headers")
        sent(self)

    looked = stream.signature

    def signature(*args, **kwargs):
        order.append("look")
        return looked(*args, **kwargs)

    monkeypatch.setattr(handler, "end_headers", end_headers)
    monkeypatch.setattr(stream, "signature", signature)
    import http.client

    connection = http.client.HTTPConnection("127.0.0.1", session.server.server_address[1], timeout=10)
    try:
        # With the launch's key, as every caller of the GUI is asked.
        headers = {"X-FastMDX-Key": session.key.key} if getattr(session, "key", None) else {}
        connection.request("GET", "/api/stream", headers=headers)
        answer = connection.getresponse()
        answer.read1(64)
    finally:
        connection.close()
        session.server.closing = True
        session.server.shutdown()
    assert order[:2] == ["look", "headers"], order


def test_a_study_switched_while_a_poll_asked_before_the_stream_reads_is_shown(tmp_path, monkeypatch):
    """The page's poll reads the study on the server, the GUI switches, the
    stream opens, the poll's answer arrives: the page shows the new study
    within seconds, not at the 30 s poll."""
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from fastmdxplora.gui.workspace import study_key

    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", tempfile.mkdtemp())
    workspace = tmp_path / "workspace"
    here = _study(workspace / "here")
    other = _study(workspace / "other")
    # Each study read once first: what a first read writes in it is no
    # change the stream could see later.
    session = start_dashboard_session(output=str(other), host="127.0.0.1", port=0)
    hold = {"on": False, "stream": False}
    read = set()
    release = threading.Event()
    streamed = threading.Event()
    errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))

            def poll(route):
                if not hold["on"]:
                    route.continue_()
                    return
                # Read on the server now; answered only once released.
                answer = route.fetch()
                read.add(urlparse(route.request.url).path)
                while not release.is_set():
                    page.wait_for_timeout(50)
                route.fulfill(response=answer)

            def opening(route):
                if hold["stream"]:
                    while not streamed.is_set():
                        page.wait_for_timeout(50)
                route.continue_()

            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_function("(key) => window.FastMDXDashboard.state.studyShown === key",
                                   arg=study_key(other), timeout=30000)
            page.wait_for_timeout(1000)
            session.runtime.active_root = here
            page.wait_for_function("(key) => window.FastMDXDashboard.state.studyShown === key",
                                   arg=study_key(here), timeout=30000)
            page.wait_for_timeout(1000)
            hold["on"] = True
            hold["stream"] = True
            page.route(lambda url: urlparse(url).path in ("/api/status", "/api/app-state"), poll)
            page.route("**/api/stream*", opening)
            # The page reloads: its first poll reads `here`, held; its stream
            # waits to be sent.
            page.reload(wait_until="domcontentloaded")
            while read != {"/api/status", "/api/app-state"}:
                page.wait_for_timeout(50)
            session.runtime.active_root = other
            time.sleep(0.5)
            streamed.set()
            page.wait_for_function("() => window.FastMDXDashboard.state.streaming", timeout=15000)
            hold["on"] = False
            release.set()
            began = time.monotonic()
            page.wait_for_function("(key) => window.FastMDXDashboard.state.studyShown === key",
                                   arg=study_key(other), timeout=10000)
            took = time.monotonic() - began
            browser.close()
    finally:
        session.server.closing = True
        session.server.shutdown()
    assert took < 10, took
    assert errors == []
