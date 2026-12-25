"""A study's documents read in the side panel.

A Markdown file showed none of its figures (asked for at the GUI's address,
not the study's), a person's own HTML page lost its scripts and styles with
nothing said, and below 800 px the Files page's eye showed nothing.
"""

from __future__ import annotations

import pytest

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de"
    "0000000c49444154789c63f8cfc0000003010100c9fe92ef0000000049454e44ae426082")

OWN = """<!doctype html><html><head><title>Mine</title>
<link rel="stylesheet" href="mine.css"><script src="mine.js"></script>
<script src="more.js"></script><script src="https://example.org/far.js"></script></head>
<body><h1>Mine</h1><img src="../figures/a%20b.png"><video src="movie.mp4"></video></body></html>"""


@pytest.fixture
def session(tmp_path):
    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "study")
    for name in ("figures", "report", "my notes"):
        (study / name).mkdir(exist_ok=True)
    (study / "figures" / "a b.png").write_bytes(PNG)
    (study / "report" / "own.png").write_bytes(PNG)
    (study / "report" / "report.md").write_text(
        "# Report\n\n![one](own.png)\n\n![two](../figures/a%20b.png)\n\n"
        "[the notes](<../my%20notes/read.md>) [a site](https://example.org/)\n", encoding="utf-8")
    (study / "my notes" / "read.md").write_text("![one](../figures/a%20b.png)\n", encoding="utf-8")
    (study / "my notes" / "own.html").write_text(OWN, encoding="utf-8")
    (study / "my notes" / "based.html").write_text(
        "<script src='own.js'></script><link rel='stylesheet' href='own.css'>"
        "<base href='https://example.org/x/'>"
        "<script src='theirs.js'></script><iframe src='theirs.html'></iframe>", encoding="utf-8")
    (study / "my notes" / "whole.html").write_text(
        "<h1>Whole</h1><script>1</script><img src='../figures/a%20b.png'>", encoding="utf-8")
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    yield session
    session.stop()


@pytest.fixture
def opened(session):
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])

        def at(width: int):
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.set_default_timeout(60000)
            page.errors = []
            page.on("pageerror", lambda error: page.errors.append(str(error)))
            page.goto(session.url + "#files", wait_until="domcontentloaded")
            page.wait_for_selector("body.state-ready")
            page.evaluate("() => localStorage.setItem('fmx.previewMode', 'view')")
            return page

        yield at
        browser.close()


def _shown(page, path: str) -> None:
    page.evaluate("(path) => window.FastMDXFrame.previewPath(path)", path)
    page.wait_for_function("(path) => document.getElementById('side-preview-name')"
                           ".textContent === path", arg=path)


def _as_view(page) -> None:
    page.wait_for_selector("#side-preview-modes [data-mode=view]")
    page.click("#side-preview-modes [data-mode=view]")
    page.wait_for_selector("#side-preview-body .report-document img")


def test_a_markdown_file_shows_its_figures_and_its_links_lead_to_the_study(session, opened) -> None:
    page = opened(1440)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    for path, figures in (("report/report.md", 2), ("my notes/read.md", 1)):
        _shown(page, path)
        _as_view(page)
        page.wait_for_function("""(n) => { const all = [...document.querySelectorAll(
            '#side-preview-body .report-document img')];
            return all.length === n && all.every((one) => one.naturalWidth === 1); }""", arg=figures)
    assert not [url for url in asked if url.endswith("/own.png") and "/artifacts/" not in url], asked
    _shown(page, "report/report.md")
    _as_view(page)
    links = page.eval_on_selector_all("#side-preview-body .report-document a",
                                      "(all) => all.map((a) => [a.href, a.target, a.rel])")
    assert links == [[session.url + "/artifacts/my%20notes/read.md", "_blank", "noopener"],
                     ["https://example.org/", "_blank", "noopener"]], links
    assert page.errors == []


def test_a_page_of_one_s_own_says_what_of_it_is_not_loaded(opened) -> None:
    page = opened(1440)
    _shown(page, "my notes/own.html")
    said = page.wait_for_selector("#side-preview-body .side-preview-not-loaded").text_content()
    assert said.startswith("Not loaded here: 2 scripts, 1 style sheet and 1 video named beside "
                           "this page."), said
    # Named before a `<base>`, a script and a style sheet are of its folder.
    _shown(page, "my notes/based.html")
    page.wait_for_function("""() => (document.querySelector('.side-preview-not-loaded') || {textContent: ''})
        .textContent.startsWith('Not loaded here: 1 script and 1 style sheet named beside')""")
    # Nothing is said of a page that loads whole, its images among it.
    _shown(page, "my notes/whole.html")
    page.wait_for_selector("#side-preview-body iframe[src]")
    page.wait_for_timeout(1500)
    assert page.query_selector(".side-preview-not-loaded") is None
    assert page.errors == []


def test_the_eye_shows_a_file_below_a_phone_s_width_too(opened) -> None:
    page = opened(700)
    eye = page.wait_for_selector("#files-page [data-path='my notes/own.html'] [data-preview],"
                                 " #files-page [data-preview-path]")
    path = eye.evaluate("(e) => e.dataset.previewPath || e.closest('.files-row').dataset.path")
    eye.evaluate("(e) => { e.focus(); e.click(); }")
    page.wait_for_function("""(path) => { const name = document.getElementById('side-preview-name');
        return name.textContent === path && name.offsetParent !== null
            && document.getElementById('problems-mobile').open; }""", arg=path)
    page.click("#problems-mobile .problems-mobile-head button")
    page.wait_for_function("() => !document.getElementById('problems-mobile').open")
    assert page.evaluate("() => document.activeElement.matches('[data-preview], [data-preview-path]')")
    # Wider, the panel is beside the page and no sheet opens.
    page.set_viewport_size({"width": 1440, "height": 900})
    _shown(page, "my notes/own.html")
    assert not page.evaluate("() => document.getElementById('problems-mobile').open")
    assert page.errors == []
