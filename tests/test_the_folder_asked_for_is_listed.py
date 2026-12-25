"""A folder asked for in All studies is the one listed.

One list is read at a time, and a list asked for while another was being
read was answered with that one: All studies opened on its page reads the
workspace, and a folder typed and asked for before that answer came showed
the workspace's studies under the workspace's name, the folder asked for
never read.
"""

from __future__ import annotations

import pytest

from tests.test_the_workspace_says_its_studies import _study


def test_a_folder_asked_for_while_another_is_read_is_listed(tmp_path):
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session

    here, there = tmp_path / "here", tmp_path / "there"
    study = _study(here / "alpha")
    _study(there / "beta")
    _study(there / "gamma")
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(session.url + "#studies", wait_until="domcontentloaded")
            page.wait_for_selector("#studies-table tbody tr.studies-row")
            # The first list's answer is held in the page until the others
            # have been asked for, so they are always asked for meanwhile.
            shown = page.evaluate("""async ([here, there]) => {
                const real = window.fetch;
                const asked = [];
                let release;
                const held = new Promise((resolve) => { release = resolve; });
                window.fetch = async (url, options) => {
                    if (!String(url).startsWith('/api/studies?')) return real(url, options);
                    asked.push(new URL(url, location.href).searchParams.get('path'));
                    if (asked.length === 1) await held;
                    return real(url, options);
                };
                const load = window.FastMDXStudies.load;
                const first = load(here), second = load(there), third = load(there);
                release();
                await Promise.all([first, second, third]);
                window.fetch = real;
                return {asked, where: document.getElementById('studies-where').title,
                        rows: document.querySelectorAll('#studies-table tbody tr.studies-row').length};
            }""", [str(here), str(there)])
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    # The folder asked for twice meanwhile is read once.
    assert shown["asked"] == [str(here), str(there)]
    assert str(there) in shown["where"] and shown["where"].startswith("2 studies")
    assert shown["rows"] == 2
