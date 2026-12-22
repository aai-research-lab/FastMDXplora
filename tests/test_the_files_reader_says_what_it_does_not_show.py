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


GROMACS_BANNER = [
    "# This file was created Mon Dec 21 10:00:00 2026",
    "# Created by:",
    "#                :-) GROMACS - gmx rms, 2024.3 (-:",
    "# Executable:   /usr/local/gromacs/bin/gmx",
    "# Data prefix:  /usr/local/gromacs",
    "# Working dir:  /home/aaina/runs/1ubq",
    "# Command line:",
    "#   gmx rms -s md.tpr -f md.xtc -o rmsd.xvg",
    "# gmx rms is part of G R O M A C S:",
    "#",
    "# Good gRace! Old Maple Actually Chews Slate",
    "#",
    "@    title \"RMSD\"",
    "@    xaxis  label \"Time (ns)\"",
    "@    yaxis  label \"RMSD (nm)\"",
    "@TYPE xy",
]


@pytest.mark.parametrize("notes, data, names", [
    # GROMACS, one set: named by its two axis labels, not "# Command line:".
    (GROMACS_BANNER, ["   0.000   0.150", "   0.010   0.160"], ["Time (ns)", "RMSD (nm)"]),
    # GROMACS, two sets with legends, "&" between them left out.
    (GROMACS_BANNER + ["@ s0 legend \"Backbone\"", "@ s1 legend \"C-alpha\""],
     ["   0.000   0.150   0.140", "&", "   0.010   0.160   0.150"],
     ["Time (ns)", "Backbone", "C-alpha"]),
    # PLUMED's COLVAR: its FIELDS, not a "#! SET" line of as many words.
    (["#! FIELDS time phi psi", "#! SET min_phi -pi", "#! SET max_phi pi"],
     ["   0.000   0.150   -1.2", "   0.010   0.160   -1.1"], ["time", "phi", "psi"]),
    # A note, then a first line of words: the words name the columns.
    (["# made by a tool"], ["frame rmsd", "0.000 0.150", "0.010 0.160"], ["frame", "rmsd"]),
    # A "#" line just before the numbers.
    (["# a note of four words", "# time rmsd"], ["   0.000   0.150", "   0.010   0.160"],
     ["time", "rmsd"]),
    # FastMDXplora's own: its names first, then notes in words.
    (["# coordinate free_energy_kjmol potential_of_mean_force_kjmol",
      "# coordinate is r in nm; both curves in kJ/mol; A(r) is zero at its",
      "# free_energy_kjmol is A(r) = -kT ln P(r), the distance's"],
     ["   0.300   0.000   0.000", "   0.310   0.500   0.400"],
     ["coordinate", "free_energy_kjmol", "potential_of_mean_force_kjmol"]),
    # An array FastMDXplora saved: its note a sentence, not names.
    (["# rmsd: whitespace-delimited, no column header. Read with np.loadtxt(path)."],
     ["1 2 3 4 5 6 7 8", "9 10 11 12 13 14 15 16"], [f"column {k}" for k in range(1, 9)]),
    # cpptraj names a dihedral by residue, "phi:2".
    (["#Frame       phi:2       psi:2"], ["       1   -63.1    -41.9", "       2   -60.4    -45.0"],
     ["Frame", "phi:2", "psi:2"]),
    # cpptraj's hbond series and secstruct names, a user's units.
    (["#Frame HB_00000[UU] ASP_1@OD1-ARG_3@NH1-HH11"], ["1 1 0", "2 0 1"],
     ["Frame", "HB_00000[UU]", "ASP_1@OD1-ARG_3@NH1-HH11"]),
    (["#Residue Extended Bridge 3-10 Alpha"], ["1 0.1 0.0 0.2 0.7", "2 0.0 0.1 0.3 0.6"],
     ["Residue", "Extended", "Bridge", "3-10", "Alpha"]),
    (["# time_ps energy_kJ/mol"], ["0.0 -1.5", "1.0 -1.6"], ["time_ps", "energy_kJ/mol"]),
    # Names over units.
    (["# time rmsd", "# ps nm"], ["0.0 0.15", "1.0 0.16"], ["time", "rmsd"]),
    # numpy's header under notes: its names last.
    (["# made by x", "# with y", "# time rmsd rg"], ["1 2 3", "4 5 6"], ["time", "rmsd", "rg"]),
    # A first line of names starting with a digit: names, not a number.
    ([], ["1ubq_time 1ubq_rmsd", "0.0 0.15", "1.0 0.16"], ["1ubq_time", "1ubq_rmsd"]),
    # A first line of words starting "inf": words, not the number inf.
    ([], ["information value", "1 0.150", "2 0.160"], ["information", "value"]),
    # A first row that is not a number to a reader of words: still a row.
    ([], ["nan   0.150", "0.010   0.160"], ["column 1", "column 2"]),
    # Nothing naming two columns: numbered.
    (["@TYPE xy", "# a note of four words"], ["   0.000   0.150", "   0.010   0.160"],
     ["column 1", "column 2"]),
])
def test_a_table_of_words_keeps_its_notes_out_of_its_rows(page, study, notes, data, names):
    """An MD program's .dat keeps notes on "#" and "@" lines: the first was
    read as the header and the others as rows of words."""
    (study / "analysis" / "notes.dat").write_text(
        "\n".join(notes + data) + "\n", encoding="utf-8")
    rows = _table(page, "notes.dat")
    head = page.evaluate("""() => [...document.querySelectorAll(
        '#side-preview-body table.file-table thead th')].map((th) => th.textContent)""")
    assert page.errors == []
    assert head == names, head
    wanted = [line.split() for line in data
              if line.strip() not in ("&", "frame rmsd", "information value",
                                     "1ubq_time 1ubq_rmsd")]
    assert [row["cells"] for row in rows] == wanted, rows


def test_a_dat_written_as_csv_is_read_as_csv(page, study):
    """FastMDXplora writes some tables of frames as CSV under .dat
    (cluster_<method>.dat): split on words they were one column."""
    (study / "analysis" / "cluster_kmeans.dat").write_text(
        "frame,cluster\n0,0\n1,1\n2,0\n", encoding="utf-8")
    rows = _table(page, "cluster_kmeans.dat")
    head = page.evaluate("""() => [...document.querySelectorAll(
        '#side-preview-body table.file-table thead th')].map((th) => th.textContent)""")
    assert page.errors == []
    assert head == ["frame", "cluster"], head
    assert [row["cells"] for row in rows] == [["0", "0"], ["1", "1"], ["2", "0"]], rows


def test_a_dat_written_as_csv_keeps_its_notes_out_of_its_rows(page, study):
    """numpy writes "# time,rmsd" over a CSV: the note was the header and
    "time,rmsd" one cell of it."""
    (study / "analysis" / "csv_notes.dat").write_text(
        "# note\n# time,rmsd\n0.0,0.15\n1.0,0.16\n", encoding="utf-8")
    rows = _table(page, "csv_notes.dat")
    head = page.evaluate("""() => [...document.querySelectorAll(
        '#side-preview-body table.file-table thead th')].map((th) => th.textContent)""")
    assert page.errors == []
    assert head == ["time", "rmsd"], head
    assert [row["cells"] for row in rows] == [["0.0", "0.15"], ["1.0", "0.16"]], rows


def test_a_dat_written_comma_space_keeps_its_first_row(page, study):
    """numpy's delimiter=", ": "0.0," was not a number, so the first row
    was taken for the names."""
    (study / "analysis" / "comma_space.dat").write_text(
        "# time, rmsd\n0.0, 0.15\n1.0, 0.16\n", encoding="utf-8")
    rows = _table(page, "comma_space.dat")
    head = page.evaluate("""() => [...document.querySelectorAll(
        '#side-preview-body table.file-table thead th')].map((th) => th.textContent)""")
    assert page.errors == []
    assert head == ["time", "rmsd"], head
    assert [row["cells"] for row in rows] == [["0.0", "0.15"], ["1.0", "0.16"]], rows


@pytest.mark.parametrize("lines, notes, shown", [
    # FastMDXplora's own warning, said above the table, open.
    (["# phi psi free_energy_kjmol",
      "# provisional: the bias had not converged when this was cut",
      "0.0 0.0 1.5", "0.1 0.0 1.6"],
     ["# provisional: the bias had not converged when this was cut"], True),
    # A GROMACS banner, folded; not its "@" lines, nor its names.
    (["# This file was created Mon Dec 21 10:00:00 2026", "# Created by:",
      "#                :-) GROMACS - gmx rms, 2024.3 (-:", "# Command line:",
      "#   gmx rms -s md.tpr -f md.xtc -o rmsd.xvg",
      '@    xaxis  label "Time (ns)"', '@    yaxis  label "RMSD (nm)"', "@TYPE xy",
      "   0.000   0.150", "   0.010   0.160"],
     ["# This file was created Mon Dec 21 10:00:00 2026", "# Created by:",
      "#                :-) GROMACS - gmx rms, 2024.3 (-:", "# Command line:",
      "#   gmx rms -s md.tpr -f md.xtc -o rmsd.xvg"], False),
    # A restart's notes written again: said once.
    (["#! FIELDS time phi", "#! SET min_phi -pi", "0.0 1.0",
      "#! FIELDS time phi", "#! SET min_phi -pi", "1.0 2.0"],
     ["#! SET min_phi -pi"], True),
    # Only names: nothing above the table.
    (["#! FIELDS time phi", "0.0 1.0", "1.0 2.0"], None, None),
])
def test_a_table_of_words_says_its_notes_above_it(page, study, lines, notes, shown):
    """The notes kept out of the rows were shown nowhere in View, a
    surface's "provisional" among them."""
    (study / "analysis" / "said.dat").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _table(page, "said.dat")
    box = page.query_selector("#side-preview-body details.file-table-notes")
    assert page.errors == []
    if notes is None:
        assert box is None
        return
    assert box is not None
    assert page.evaluate("(b) => b.open", box) is shown
    said = page.evaluate("(b) => b.querySelector('pre').textContent", box)
    assert said.split("\n") == notes, said
    count = page.evaluate("(b) => b.querySelector('summary').textContent", box)
    assert count == ("1 note in the file" if len(notes) == 1 else f"{len(notes)} notes in the file")


def test_a_table_is_sorted_from_the_keyboard(page, study):
    """A column was sorted only by a click on its heading, which took no
    focus: now each heading is a button, and says how it is sorted. Only
    the sorted column says so (every other said "none"), and an arrow
    shows the way, on screen only."""
    (study / "analysis" / "keys.csv").write_text("frame,rmsd\n0,0.3\n1,0.1\n2,0.2\n", encoding="utf-8")
    _table(page, "keys.csv")
    button = "#side-preview-body table.file-table thead th:nth-child(2) button"
    page.focus(button, timeout=10000)
    page.keyboard.press("Enter")
    column = page.evaluate("""() => [...document.querySelectorAll(
        '#side-preview-body table.file-table tbody tr')].map((tr) => tr.cells[1].textContent)""")
    sort = page.get_attribute("#side-preview-body table.file-table thead th:nth-child(2)", "aria-sort")
    arrow = page.evaluate("""() => getComputedStyle(document.querySelector(
        '#side-preview-body table.file-table thead th:nth-child(2) button'), '::after').content""")
    assert column == ["0.1", "0.2", "0.3"], column
    assert sort == "ascending"
    # Shown, not said: aria-sort says it.
    assert arrow == '" \u2191" / ""', arrow
    page.keyboard.press("Space")
    column = page.evaluate("""() => [...document.querySelectorAll(
        '#side-preview-body table.file-table tbody tr')].map((tr) => tr.cells[1].textContent)""")
    sorts = page.evaluate("""() => [...document.querySelectorAll(
        '#side-preview-body table.file-table thead th')].map((th) => th.getAttribute('aria-sort'))""")
    arrows = page.evaluate("""() => [...document.querySelectorAll(
        '#side-preview-body table.file-table thead th button')].map((b) =>
        getComputedStyle(b, '::after').content)""")
    assert column == ["0.3", "0.2", "0.1"], column
    assert sorts == [None, "descending"], sorts
    assert arrows == ["none", '" \u2193" / ""'], arrows
    # A click beside the heading's words, at the cell's right edge, still sorts.
    box = page.query_selector("#side-preview-body table.file-table thead th:nth-child(1)").bounding_box()
    page.mouse.click(box["x"] + box["width"] - 3, box["y"] + box["height"] / 2)
    sorts = page.evaluate("""() => [...document.querySelectorAll(
        '#side-preview-body table.file-table thead th')].map((th) => th.getAttribute('aria-sort'))""")
    assert sorts == ["ascending", None], sorts
    assert page.errors == []


FOCUSED = """() => { const on = document.activeElement;
    const row = on.closest('[data-path]');
    return [on.className, row && row.getAttribute('data-path')]; }"""


def test_the_files_page_gives_a_gone_file_s_focus_to_its_section(page, study):
    """A file taken away while its button had the focus: the page, drawn
    again without it, left the focus to the top; its section's button has
    it now."""
    page.evaluate("() => { location.hash = '#files'; }")
    row = "#files-page .files-body:not([hidden]) .files-row[data-path='analysis/gone.csv']"
    page.wait_for_selector(row, state="attached")
    # Folded sections opened, so its row is reached as a person reaches it.
    page.evaluate("""() => document.querySelectorAll(
        "#files-page .files-fold[aria-expanded='false']").forEach((b) => b.click())""")
    page.focus(row + " [data-preview]")
    (study / "analysis" / "gone.csv").unlink()
    page.evaluate("() => window.FastMDXFiles.refresh()")
    page.wait_for_function("(row) => !document.querySelector(row)", arg=row)
    assert "files-fold" in page.evaluate(FOCUSED)[0]
    assert page.errors == []


def test_the_files_page_drawn_again_keeps_the_focus_on_its_control(page, study):
    """Drawn again as a run writes, the Files page left the focus to the
    top of the page; it stays on the same file's same button."""
    page.evaluate("() => { location.hash = '#files'; }")
    row = "#files-page .files-body:not([hidden]) .files-row[data-path='analysis/even.csv']"
    page.wait_for_selector(row, state="attached")
    page.evaluate("""() => document.querySelectorAll(
        "#files-page .files-fold[aria-expanded='false']").forEach((b) => b.click())""")
    page.focus(row + " [data-menu]")
    before = page.evaluate(FOCUSED)
    (study / "analysis" / "new.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    page.evaluate("() => window.FastMDXFiles.refresh()")
    page.wait_for_selector("#files-page .files-row[data-path='analysis/new.csv']", state="attached")
    assert page.evaluate(FOCUSED) == before
    assert page.errors == []


def _drawn_again(page) -> None:
    """The Files page asked for again, and drawn."""
    page.evaluate("""() => new Promise((done) => {
        window.addEventListener('files:rendered', () => done(), {once: true});
        window.FastMDXFiles.refresh(); })""")


def _written_again(path) -> None:
    import os

    with open(path, "a", encoding="utf-8") as file:
        file.write("9,9\n")
    os.utime(path, (path.stat().st_mtime + 60, path.stat().st_mtime + 60))


def test_download_keeps_the_focus_as_its_own_file_is_written(page, study):
    """A file's Download names when the file was last written, so on a log a
    run writes it was taken for another button."""
    page.evaluate("() => { location.hash = '#files'; }")
    row = "#files-page .files-body:not([hidden]) .files-row[data-path='analysis/even.csv']"
    page.wait_for_selector(row, state="attached")
    page.evaluate("""() => document.querySelectorAll(
        "#files-page .files-fold[aria-expanded='false']").forEach((b) => b.click())""")
    page.focus(row + " a[download]")
    before, link = page.evaluate(FOCUSED), page.get_attribute(row + " a[download]", "href")
    _written_again(study / "analysis" / "even.csv")
    _drawn_again(page)
    assert page.get_attribute(row + " a[download]", "href") != link
    assert before[1] == "analysis/even.csv" and page.evaluate(FOCUSED) == before
    # Its menu, open as the page is drawn, gives the focus back to its button.
    page.click(row + " [data-menu]")
    _written_again(study / "analysis" / "even.csv")
    _drawn_again(page)
    page.keyboard.press("Escape")
    assert page.evaluate("() => document.activeElement.hasAttribute('data-menu')")
    assert page.evaluate(FOCUSED)[1] == "analysis/even.csv"
    assert page.errors == []


def test_find_keeps_its_caret_as_the_files_page_is_drawn_again(page, study):
    page.evaluate("() => { location.hash = '#files'; }")
    page.wait_for_selector("#files-page [data-find]")
    page.fill("#files-page [data-find]", "even")
    page.evaluate("() => document.querySelector('#files-page [data-find]').setSelectionRange(2, 2)")
    _written_again(study / "analysis" / "even.csv")
    _drawn_again(page)
    page.keyboard.type("Z")
    assert page.input_value("#files-page [data-find]") == "evZen"


def test_a_chosen_run_s_button_keeps_the_focus(tmp_path):
    """The runs' tiles hold the same buttons: the focus goes back to the run
    chosen, not to the first run's, which is not shown."""
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _replicas

    root = _replicas(tmp_path / "chignolin")
    for n in (1, 2, 3):
        run = root / "runs" / f"seed{n}"
        (run / "report").mkdir()
        (run / "report" / "report.md").write_text("# Report\n", encoding="utf-8")
        (run / "simulation").mkdir()
        (run / "simulation" / "production.dcd").write_bytes(b"dcd")
        (run / "simulation" / "topology.pdb").write_text("END\n", encoding="utf-8")
    session = start_dashboard_session(output=str(root), host="127.0.0.1", port=0)
    on = """() => { const tile = document.activeElement.closest('.files-tile');
        return tile && [tile.dataset.run, tile.dataset.key, document.activeElement.textContent]; }"""
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(60000)
            page.goto(session.url + "#files", wait_until="domcontentloaded")
            page.wait_for_selector("#files-page [data-run-pick]")
            run = page.evaluate("() => document.querySelector('[data-run-pick]').options[2].value")
            page.select_option("#files-page [data-run-pick]", run)
            tile = f"#files-page .files-tile[data-run='{run}']"
            page.focus(tile + " button, " + tile + " a")
            before = page.evaluate(on)
            _written_again(root / "runs" / "seed1" / "report" / "report.md")
            _drawn_again(page)
            after = page.evaluate(on)
            browser.close()
    finally:
        session.server.shutdown()
    assert before and before[0] == run and after == before


def test_a_change_made_as_the_files_page_is_read_is_asked_for_again(page, study):
    """A run's last change, come while the page was being asked for, is
    asked for again once the answer is in."""
    page.evaluate("() => { location.hash = '#files'; }")
    page.wait_for_selector("#files-page .files-row", state="attached")
    page.wait_for_timeout(3000)
    source = page.get_attribute("#files-page", "data-source")
    asked = page.evaluate("""(source) => {
        const real = window.fetch;
        window.filesAsked = 0;
        window.fetch = function (url, ...rest) {
            const answer = real.call(this, url, ...rest);
            if (!String(url).includes(source)) return answer;
            window.filesAsked += 1;
            // The first answer kept back until the change has come.
            return window.filesAsked > 1 ? answer
                : answer.then((said) => new Promise((go) => setTimeout(() => go(said), 1500)));
        };
        window.FastMDXFiles.refresh();
        const asked = window.filesAsked;
        window.dispatchEvent(new CustomEvent('dashboard:results-updated', {detail: {}}));
        return asked;
    }""", source)
    assert asked == 1
    page.wait_for_function("() => window.filesAsked > 1", timeout=9000)
    assert page.errors == []
