"""A tab left open as the GUI is started again on its port.

Each launch has its own key, so the tab of the launch before is refused
everything. It said "The server did not answer" and asked some 160 times a
minute without end, and once the new address was opened beside it, went on
without its change stream until it was reloaded. It now says the GUI was
started again and what to open, asks now and then, and goes on by itself.
"""

from __future__ import annotations

import http.client

import pytest

pytest.importorskip("playwright.sync_api")


def test_a_refusal_for_the_key_is_marked_as_one(tmp_path) -> None:
    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    session = start_dashboard_session(output=str(_study(tmp_path / "study")),
                                      host="127.0.0.1", port=0)
    try:
        for headers, marked in (({}, "launch-key"), ({"X-FastMDX-Key": session.key.key}, None)):
            asked = http.client.HTTPConnection("127.0.0.1", session.port, timeout=10)
            asked.request("GET", "/api/app-state", headers=headers)
            answer = asked.getresponse()
            answer.read()
            assert answer.getheader("X-FastMDX-Refused") == marked
            asked.close()
    finally:
        session.stop()


@pytest.mark.parametrize("scheme, width", [("light", 1440), ("dark", 390)])
def test_the_tab_says_it_waits_and_goes_on(tmp_path, scheme, width) -> None:
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "study")
    first = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    second = None
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            context = browser.new_context(viewport={"width": width, "height": 900},
                                          color_scheme=scheme)
            page = context.new_page()
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(first.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_selector("body.state-ready")
            assert page.is_hidden("#gui-restarted")
            first.stop()
            second = start_dashboard_session(output=str(study), host="127.0.0.1", port=first.port)
            assert second.port == first.port and second.key.key != first.key.key
            page.wait_for_selector("#gui-restarted:not([hidden])")
            said = page.text_content("#gui-restarted")
            assert "started again" in said and "gui-keys" in said, said
            assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
            # In sight on every page, however far down it a person is, and
            # over the Agent, which fills a phone's screen.
            for where in ("overview", "files", "studies", "run", "agent"):
                page.evaluate("""(where) => { location.hash = '#' + where;
                    document.querySelector('.page-shell').style.minHeight = '4000px'; }""", where)
                page.wait_for_timeout(300)
                page.evaluate("""() => { for (const e of [document.querySelector('.main'),
                    document.body, document.documentElement]) e.scrollTop = 2000; }""")
                assert page.evaluate("""() => { const box = document.getElementById('gui-restarted');
                    const at = box.getBoundingClientRect();
                    return at.top >= 0 && at.bottom <= innerHeight && box.contains(
                        document.elementFromPoint(at.left + at.width / 2, at.top + 14)); }"""), where
            # Put away, it keeps its first words and gives back what it covered.
            page.click("#gui-restarted-fold")
            assert page.is_visible("#gui-restarted strong") and page.is_hidden("#gui-restarted-again")
            assert page.evaluate("() => document.getElementById('gui-restarted').offsetHeight") < 60
            page.click("#gui-restarted-fold")
            # Asked for by hand, it answers.
            page.click("#gui-restarted-again")
            page.wait_for_selector("#gui-restarted-again:has-text('Still refused')")
            # Asked after now and then, not some 160 times a minute.
            asked: list[str] = []
            page.on("request", lambda request: asked.append(request.url))
            page.wait_for_timeout(12000)
            assert len([url for url in asked if "/api/" in url]) <= 3, asked
            # The new address opened beside it, in the same browser.
            asked.clear()
            other = context.new_page()
            other.goto(second.url + "#overview", wait_until="domcontentloaded")
            other.wait_for_selector("body.state-ready")
            page.wait_for_selector("#gui-restarted", state="hidden")
            page.wait_for_function("() => window.FastMDXDashboard.state.streaming === true")
            assert any(url.endswith("/api/stream") for url in asked)
            assert page.text_content("#sidebar-connection-state") == "live"
            assert errors == []
            browser.close()
    finally:
        if second is not None:
            second.stop()


def test_a_paused_tab_is_told_and_let_go_too(tmp_path) -> None:
    """Paused before the restart, a tab asked nothing, so it said nothing and
    went on reading "live"."""
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "study")
    first = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    second = third = None
    says = "() => document.getElementById('sidebar-connection-state').textContent"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            page.set_default_timeout(60000)
            page.goto(first.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_selector("body.state-ready")
            page.wait_for_function("() => window.FastMDXDashboard.state.streaming === true")
            # Shown while a run is going; pressed here without one.
            page.evaluate("() => document.getElementById('pause-toggle').click()")
            first.stop()
            second = start_dashboard_session(output=str(study), host="127.0.0.1", port=first.port)
            page.wait_for_selector("#gui-restarted:not([hidden])")
            assert page.evaluate(says) == "lost"
            page.click("#gui-restarted-fold")
            assert page.inner_text("#gui-restarted-fold") == "What to do"
            other = context.new_page()
            other.goto(second.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_selector("#gui-restarted", state="hidden")
            assert page.evaluate(says) == "live"
            assert page.get_attribute("#pause-toggle", "aria-pressed") == "true"
            # And of the next restart, still paused, the notice whole again.
            page.wait_for_function("() => window.FastMDXDashboard.state.streaming === true")
            other.close()
            second.stop()
            third = start_dashboard_session(output=str(study), host="127.0.0.1", port=first.port)
            page.wait_for_selector("#gui-restarted:not([hidden])")
            assert page.inner_text("#gui-restarted-fold") == "Hide"
            assert page.get_attribute("#gui-restarted-fold", "aria-expanded") == "true"
            browser.close()
    finally:
        (third or second or first).stop()


def test_a_page_opens_one_change_stream(tmp_path) -> None:
    """A poll answered before the page had opened its stream opened another,
    left open beside the page's own for as long as the page lived."""
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    session = start_dashboard_session(output=str(_study(tmp_path / "study")),
                                      host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page()
            page.set_default_timeout(60000)
            page.add_init_script("""window.streams = 0; const Real = window.EventSource;
                window.EventSource = function (...given) {
                    window.streams += 1; return new Real(...given); };
                // The first word of the study kept back, as by a slow server.
                const fetched = window.fetch; let held = false;
                window.fetch = function (url, ...rest) {
                    const answer = fetched.call(this, url, ...rest);
                    if (held || String(url) !== '/api/status') return answer;
                    held = true;
                    return new Promise((go) => setTimeout(() => go(answer), 3000)); };""")
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_function("() => window.FastMDXDashboard")
            page.evaluate("""() => { const time = document.getElementById('setting-time-format');
                time.value = '12h'; time.dispatchEvent(new Event('change', {bubbles: true})); }""")
            page.wait_for_timeout(5000)
            assert page.evaluate("() => window.streams") == 1
            browser.close()
    finally:
        session.stop()


def test_new_study_is_checked_again_once_the_key_is_there(tmp_path) -> None:
    """Changed while the notice stood, New study said "The server could not be
    reached" after the tab had gone on, until the form was changed again."""
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_builder_runs_what_it_shows import _peptide, _system, _type
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "study")
    (tmp_path / "small.pdb").write_text(_peptide(), encoding="utf-8")
    first = start_dashboard_session(output=str(study), host="127.0.0.1", port=0,
                                    exploration_root=tmp_path)
    second = None
    status = "document.getElementById('run-status').dataset.state"
    note = "document.getElementById('run-note').textContent"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            page.set_default_timeout(60000)
            page.goto(first.url + "#run", wait_until="domcontentloaded")
            page.wait_for_selector("body.state-ready")
            page.wait_for_selector("#run-start [data-start]")
            page.evaluate("() => window.FastMDXRun.setStart('structure')")
            _system(page, "small.pdb")
            page.wait_for_function(f"() => ['ok', 'costed'].includes({status})")
            first.stop()
            second = start_dashboard_session(output=str(study), host="127.0.0.1",
                                             port=first.port, exploration_root=tmp_path)
            page.wait_for_selector("#gui-restarted:not([hidden])")
            _type(page, "#set-simulation-temperature_K", "310")
            page.wait_for_function(f"() => {status} === 'refused'")
            other = context.new_page()
            other.goto(second.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_selector("#gui-restarted", state="hidden")
            page.wait_for_function(f"() => ['ok', 'costed'].includes({status})")
            assert page.evaluate(f"() => {note}") == ""
            page.wait_for_function("() => !/could not be reached/.test("
                                   "document.getElementById('page-run')?.textContent"
                                   " || document.querySelector('[data-page=run]').textContent)")
            assert page.input_value("#set-simulation-temperature_K") == "310"
            browser.close()
    finally:
        (second or first).stop()


def test_the_machines_are_read_again_only_where_they_were_not(tmp_path) -> None:
    """Refused while the notice stood, "Your machines could not be read"
    stayed until another page was opened. Read already, the machine a person
    picked is left as it is."""
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    session = start_dashboard_session(output=str(_study(tmp_path / "study")),
                                      host="127.0.0.1", port=0)
    there = {"ok": True, "jobs": [], "machines": [{"name": "a", "ready": True},
                                                  {"name": "b", "ready": True}]}
    said = [{"ok": False, "error": "The server answered 403."}]
    asked: list[str] = []

    def machines(route) -> None:
        asked.append(route.request.url)
        route.fulfill(json=said[0])

    host = "document.getElementById('run-remote').textContent"
    # As dashboard.js says it (`keyThere`).
    key_there = "() => window.dispatchEvent(new CustomEvent('dashboard:key-there', {detail: {}}))"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(60000)
            page.route("**/api/remote/machines", machines)
            page.goto(session.url + "#run", wait_until="domcontentloaded")
            page.wait_for_function(f"() => /could not be read/.test({host})")
            # The page reads them more than once as it loads: once it is still.
            page.wait_for_timeout(3000)
            assert "could not be read" in page.evaluate(f"() => {host}")
            said[0] = there
            page.evaluate(key_there)
            page.wait_for_selector("#run-remote-machine", state="attached")
            assert "could not be read" not in page.evaluate(f"() => {host}")
            page.evaluate("() => { document.getElementById('run-remote-machine').value = 'b'; }")
            page.wait_for_timeout(500)
            before = len(asked)
            page.evaluate(key_there)
            page.wait_for_timeout(1000)
            assert page.evaluate("() => document.getElementById('run-remote-machine').value") == "b"
            assert len(asked) == before
            browser.close()
    finally:
        session.stop()
