"""The side panel's Files reader: what it asks for, and what it does not show.

Three faults of the reader (the TODO's "Files as their own working area",
first round):
- the file list was fetched on every poll, the Files tab shown or not: the
  test was for an element no page has (`side-pane-files-hidden`);
- a path asked for (the Files page's View) that the list does not hold did
  nothing and said nothing;
- a CSV too long to send whole comes as its start, a line saying how much of
  its middle is not shown, and its end: read as a table, that line was a row
  of one cell and the rows either side of it were cut mid-row.
"""

from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")


@pytest.fixture
def study(tmp_path):
    from tests.test_the_workspace_says_its_studies import _study

    root = _study(tmp_path / "ubiquitin", system="1UBQ")
    # A table too long to send whole: about 1.4 MB of rows "k,k*2,k*3".
    rows = ["frame,rmsd_nm,rg_nm"] + [f"{k},{k * 2},{k * 3}" for k in range(80_000)]
    (root / "analysis").mkdir(exist_ok=True)
    (root / "analysis" / "long.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    # Rows of ten bytes each: both cuts fall on a newline, every row sent whole.
    rows = ["frame_num"] + [f"{k:09d}" for k in range(30_000)]
    (root / "analysis" / "even.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    # Windows line endings, the start's cut falling between a row's "\r" and
    # its "\n"; and old Mac ones ("\r" alone), both cuts on a line's end.
    rows = ["frame_num"] + [f"{k:08d}" for k in range(30_000)]
    (root / "analysis" / "crlf.csv").write_bytes(("\r\n".join(rows) + "\r\n").encode())
    rows = ["frame_num"] + [f"{k:09d}" for k in range(30_000)]
    (root / "analysis" / "cr.csv").write_bytes(("\r".join(rows) + "\r").encode())
    # The start's cut falling just before a row's line ending: the row is
    # whole, though its text alone cannot say so.
    rows = ["frame_numb"] + [f"{k:09d}" for k in range(30_000)]
    (root / "analysis" / "before.csv").write_bytes(("\n".join(rows) + "\n").encode())
    rows = ["frame_numb"] + [f"{k:08d}" for k in range(30_000)]
    (root / "analysis" / "before_crlf.csv").write_bytes(("\r\n".join(rows) + "\r\n").encode())
    (root / "analysis" / "gone.csv").write_text("frame\n0\n", encoding="utf-8")
    return root


@pytest.fixture
def page(study):
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session

    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1600, "height": 900})
            page.set_default_timeout(60000)
            page.errors = []
            page.on("pageerror", lambda error: page.errors.append(str(error)))
            page.asked = []
            page.on("request", lambda request: page.asked.append(request.url))
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_selector("body.state-ready")
            page.evaluate("() => window.FastMDXFrame.setCollapsed(false)")
            yield page
            browser.close()
    finally:
        session.server.shutdown()


def _table(page, name: str) -> list[dict]:
    page.evaluate(f"() => window.FastMDXFrame.previewPath('analysis/{name}')")
    page.click("#side-preview-modes .mode-btn[data-mode='view']")
    page.wait_for_function(
        f"() => document.getElementById('side-preview-name').textContent === 'analysis/{name}'"
        " && document.querySelector('#side-preview-body table.file-table tbody tr')")
    return page.evaluate("""() => [...document.querySelectorAll(
        '#side-preview-body table.file-table tbody tr')].map((tr) => ({
            gap: tr.classList.contains('file-table-gap'),
            cells: [...tr.cells].map((td) => td.textContent)}))""")


def _sent(study, name: str) -> tuple[list[str], list[str], int]:
    """The whole rows the server's preview sends of a file cut in its middle:
    the start's and the end's, and the bytes between."""
    from fastmdxplora.gui.agent_panel import PREVIEW_KEEP_EACH_END as keep

    raw = (study / "analysis" / name).read_bytes()

    def lines(part: bytes) -> list[str]:
        return part.decode().replace("\r\n", "\n").replace("\r", "\n").split("\n")

    start = lines(raw[:keep])[1:]            # after the header
    if raw[keep:keep + 1] not in (b"\n", b"\r"):
        start = start[:-1]                   # a line cut short
    end = lines(raw[-keep:])[:-1]
    if raw[-keep - 1:-keep] not in (b"\n", b"\r"):
        end = end[1:]
    return ([line for line in start if line], [line for line in end if line],
            len(raw) - 2 * keep)


def _listed(page) -> int:
    return sum(1 for url in page.asked if "/api/artifacts" in url)


def test_the_list_is_not_fetched_while_its_tab_is_not_shown(page):
    page.evaluate("() => window.FastMDXFrame.showTab('files')")
    page.wait_for_selector("#side-files .side-file")
    page.evaluate("() => window.FastMDXFrame.showTab('log')")
    # Three polls' answers heard again, as the page hears each poll's.
    page.evaluate("""() => new Promise((done) => {
        window.addEventListener('dashboard:app-state', (e) => { window.__state = e.detail; done(); },
                                {once: true}); })""")
    hear = """() => { for (let k = 0; k < 3; k++) window.dispatchEvent(
        new CustomEvent('dashboard:app-state', {detail: window.__state})); }"""
    before = _listed(page)
    page.evaluate(hear)
    page.wait_for_timeout(1500)
    hidden = _listed(page) - before
    page.evaluate("() => window.FastMDXFrame.showTab('files')")
    page.wait_for_timeout(500)
    before = _listed(page)
    page.evaluate(hear)
    page.wait_for_timeout(1500)
    shown = _listed(page) - before
    assert page.errors == []
    assert hidden == 0, hidden
    assert shown >= 1, shown


def test_a_path_the_study_does_not_hold_is_said_so(page):
    page.evaluate("() => window.FastMDXFrame.previewPath('analysis/never.csv')")
    page.wait_for_function(
        "() => /not among this study's files/.test("
        "document.getElementById('side-preview-body').textContent)")
    name = page.text_content("#side-preview-name")
    download = page.is_hidden("#side-preview-download")
    # A file the study holds is read after it as before, its download back.
    page.evaluate("() => window.FastMDXFrame.previewPath('analysis/long.csv')")
    page.click("#side-preview-modes .mode-btn[data-mode='view']")
    page.wait_for_selector("#side-preview-body table.file-table")
    assert page.errors == []
    assert name == "analysis/never.csv" and download
    assert page.is_visible("#side-preview-download")


@pytest.mark.parametrize("name", ["long.csv", "even.csv", "crlf.csv", "cr.csv", "before.csv",
                                  "before_crlf.csv"])
def test_a_table_cut_in_its_middle_is_shown_whole_either_side_of_the_cut(page, study, name):
    rows = _table(page, name)
    assert page.errors == []
    gaps = [k for k, row in enumerate(rows) if row["gap"]]
    assert len(gaps) == 1, gaps
    start, end, cut = _sent(study, name)
    shown = 2500
    said = rows[gaps[0]]["cells"]
    more = max(len(start) - shown, 0) + max(len(end) - shown, 0)
    assert said == [f"{cut:,} bytes from the middle of the file not shown"
                    + (f", nor {more:,} rows beside them" if more else "")], said
    # Each side's rows whole and in order, as the file has them, the end's
    # first row not dropped where the cut fell on a newline.
    before = [",".join(row["cells"]) for row in rows[:gaps[0]]]
    after = [",".join(row["cells"]) for row in rows[gaps[0] + 1:]]
    assert before == start[:shown], (before[:2], before[-2:])
    assert after == end[-shown:], (after[:2], after[-2:])


def test_a_file_gone_since_the_list_was_read_is_said_not_held(page, study):
    page.evaluate("() => window.FastMDXFrame.showTab('files')")
    page.wait_for_selector("#side-files .side-file")
    (study / "analysis" / "gone.csv").unlink()
    page.evaluate("() => window.FastMDXFrame.previewPath('analysis/gone.csv')")
    page.wait_for_function(
        "() => /not among this study's files/.test("
        "document.getElementById('side-preview-body').textContent)")
    assert page.errors == []
    said = page.text_content("#side-preview-body")
    assert said.startswith("analysis/gone.csv is not among") and str(study) not in said, said
    assert page.is_hidden("#side-preview-download")


def test_a_list_that_could_not_be_read_does_not_say_a_file_gone(page):
    page.route("**/api/artifacts*", lambda route: route.abort())
    page.evaluate("() => window.FastMDXFrame.previewPath('analysis/long.csv')")
    page.wait_for_function(
        "() => /could not be listed/.test("
        "document.getElementById('side-preview-body').textContent)")
    assert page.errors == []
    assert "not among" not in page.text_content("#side-preview-body")


@pytest.mark.parametrize("header", ["  frame  rmsd", "# frame rmsd"])
def test_a_table_of_words_with_leading_spaces_keeps_its_columns(page, study, header):
    """A .dat's lines start with spaces, its columns named on a comment line:
    split on its words, the first cell was empty, or the "#" a column, and
    every column one along from its name."""
    (study / "analysis" / "lead.dat").write_text(
        header + "\n    0   0.50\n    1   0.60\n", encoding="utf-8")
    rows = _table(page, "lead.dat")
    head = page.evaluate("""() => [...document.querySelectorAll(
        '#side-preview-body table.file-table thead th')].map((th) => th.textContent)""")
    assert page.errors == []
    assert head == ["frame", "rmsd"], head
    assert [row["cells"] for row in rows] == [["0", "0.50"], ["1", "0.60"]], rows
