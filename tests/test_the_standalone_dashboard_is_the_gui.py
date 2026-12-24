"""The standalone dashboard is laid out as the GUI is.

`report/dashboard.html` had a layout of its own: a sidebar of initials,
figure cards to resize, "Top Metrics", "Recent Outputs" and "Quick
Actions", styled by a second stylesheet written to look like the GUI's. A
study read in the GUI and in the file its report phase wrote looked like two
programs. The page is now written in the GUI's markup, styled by the GUI's
own stylesheet inlined, its series plotted by the GUI's own chart script,
and its phases, files and report read by the functions the GUI reads them
with.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

import fastmdxplora.gui as gui_pkg
from fastmdxplora.gui.report_dashboard import _phase_rows, build_dashboard

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
    b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc```\x00\x00\x00\x04\x00\x01"
    b"\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
)
STATIC = Path(gui_pkg.__file__).with_name("static")


def _study(root: Path, *, manifest: dict | None = None) -> Path:
    rmsd = root / "analysis" / "rmsd"
    rmsd.mkdir(parents=True)
    (rmsd / "rmsd.png").write_bytes(PNG)
    (rmsd / "rmsd.dat").write_text("0 0.10\n1 0.20\n2 0.15\n3 0.18\n", encoding="utf-8")
    (root / "analysis" / "analysis_manifest.json").write_text(
        json.dumps({"n_frames": 4, "n_atoms": 20, "results": {"rmsd": {"status": "ok"}}}),
        encoding="utf-8")
    if manifest is not None:
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return root


def _write(root: Path, **kwargs) -> str:
    (root / "report").mkdir(exist_ok=True)
    build_dashboard(orchestrator=SimpleNamespace(output_dir=root, system="1L2Y"),
                    output_dir=root / "report", title="A study", **kwargs)
    return (root / "report" / "dashboard.html").read_text(encoding="utf-8")


FINISHED = {"system": "1L2Y", "phases": [{"name": "analysis", "status": "ok"},
                                         {"name": "report", "status": "ok"}]}


def test_the_page_is_styled_by_the_gui_s_own_stylesheet(tmp_path: Path) -> None:
    html = _write(_study(tmp_path, manifest=FINISHED))

    from fastmdxplora.gui.report_dashboard import _theme_tokens

    # The tokens with their fonts carried in the page, and the sheet as it
    # ships.
    assert _theme_tokens() in html
    assert (STATIC / "dashboard.css").read_text(encoding="utf-8") in html
    for shell in ('class="app-shell"', '<aside class="sidebar"', 'class="sidebar-nav"',
                  'class="sidebar-stages"', 'class="page-shell"'):
        assert shell in html
    for page in ("overview", "analysis", "report", "files"):
        assert f'<a href="#{page}" class="nav-link' in html
    # What needs the server is not offered by a page without one.
    for live in ("viewer", "agent", "run", "studies"):
        assert f'data-view-link="{live}"' not in html


def test_a_series_is_plotted_by_the_gui_s_chart_script(tmp_path: Path) -> None:
    html = _write(_study(tmp_path, manifest=FINISHED))

    assert (STATIC / "series-chart.js").read_text(encoding="utf-8") in html
    assert '<div class="ac-frame" data-series="rmsd">' in html
    assert "data-series-toggle hidden>Show the figure</a>" in html
    held = re.search(r'<script type="application/json" id="fmx-series">(.*?)</script>',
                     html, re.S)
    assert held is not None
    series = json.loads(held.group(1))
    assert series["rmsd"]["ok"] is True
    assert series["rmsd"]["y"] == [0.10, 0.20, 0.15, 0.18]


def test_a_run_writing_its_report_is_in_its_report_phase() -> None:
    """The phase in progress was always taken to be the simulation, so a
    run writing its report read "Simulation: report", analysis not yet."""
    rows = {row.name: row for row in _phase_rows({}, {"status": "running", "stage": "report"})}

    assert rows["Report"].status == "running"
    assert rows["Analysis"].status == "ok"
    assert rows["Simulation"].status == "ok"


def test_the_page_written_during_a_run_reads_the_live_record(tmp_path: Path) -> None:
    """The manifest is written when the run ends, after this page: a first
    run's page said every phase was "Not run" beside cards saying which had
    finished, because the page read the phases without the live record."""
    root = _study(tmp_path)
    (root / "simulation").mkdir()
    (root / "simulation" / "live_status.json").write_text(json.dumps({
        "status": "running", "stage": "report", "platform": "CUDA",
        "stage_states": {"setup": "completed", "production": "completed",
                         "analysis": "completed", "report": "current"}}), encoding="utf-8")

    html = _write(root)

    assert '<tr><td>Setup</td><td><span class="stage-pill">ok</span>' in html
    assert '<tr><td>Report</td><td><span class="stage-pill">running</span>' in html
    assert '<li class="stage-step" data-stage="report" data-state="current">' in html
    assert '<span class="status-platform" title="Platform">CUDA</span>' in html
    # A run going on when the page was written: its progress card, at the
    # stage it was in.
    assert '<div class="sidebar-progress" data-run="running">' in html
    assert '<span class="progress-stage">Report</span>' in html


def test_only_the_stages_the_study_reaches_are_listed(tmp_path: Path) -> None:
    html = _write(_study(tmp_path, manifest=FINISHED))

    assert '<li class="stage-step" data-stage="nvt" data-state="waiting" hidden>' in html
    assert '<li class="stage-step" data-stage="analysis" data-state="completed">' in html


def test_what_was_not_produced_is_said_and_an_old_record_is_not(tmp_path: Path) -> None:
    root = _study(tmp_path, manifest=FINISHED)
    (root / "report").mkdir()
    (root / "report" / "report.md").write_text("# A study\n\nText.\n", encoding="utf-8")
    # Left by an earlier run; the report phase writes or removes it after
    # this page, so it may no longer be true.
    (root / "report" / "not_produced.json").write_text(json.dumps(
        [{"artifact": "report.pdf", "reason": "an earlier run's reason"}]), encoding="utf-8")

    assert "an earlier run" not in _write(root)
    html = _write(root, not_produced=[("report.pdf", "WeasyPrint is not installed")])
    assert "not produced · report.pdf</span>WeasyPrint is not installed" in html
    assert 'class="card report-document"' in html


def test_the_files_are_the_gui_s_files(tmp_path: Path) -> None:
    html = _write(_study(tmp_path, manifest=FINISHED), include_bundle_link=True)

    # The GUI's page, rendered by the GUI's renderer, named by its labels,
    # this page and the bundle included though written after the list is
    # read; both views, since there is no server to ask for the other.
    from fastmdxplora.gui.files_page import FOLDED

    assert 'data-path="report/dashboard.html"' in html
    assert "Standalone dashboard: this page as one file" in html
    assert 'data-path="report/project_bundle.zip"' in html
    assert 'data-body="phases"' in html and 'data-body="folders" hidden' in html
    for phase in FOLDED & {"record"}:
        section = html[html.index(f'data-phase="{phase}"'):]
        assert 'aria-expanded="false"' in section[:section.index("</button>")]
    # Opened in place, beside the page, and its menu; nothing needing the server.
    assert '<a class="files-act" href="../analysis/rmsd/rmsd.png" target="_blank"' in html
    assert "/api/files/zip" not in html and "data-deposit" not in html
    assert 'class="files-act" data-preview' not in html
    assert "window.FastMDXFiles" in html
    # What the bundle leaves out is not listed: this page travels in it.
    assert 'data-phase="scratch"' not in html and 'data-phase="previous"' not in html


def test_the_pages_open_from_the_sidebar_and_the_series_is_plotted(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    _write(_study(tmp_path, manifest=FINISHED))
    page_url = (tmp_path / "report" / "dashboard.html").as_uri()
    problems: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.on("pageerror", lambda error: problems.append(str(error)))
            page.goto(page_url)
            assert page.locator('section[data-page="overview"]').is_visible()

            page.click('.sidebar-nav a[data-view-link="analysis"]')
            page.wait_for_selector(".series-chart svg", timeout=30_000)
            assert page.locator('section[data-page="overview"]').is_hidden()
            page.click("[data-series-toggle]")
            assert page.evaluate(
                "[document.querySelector('.ac-frame[data-series=rmsd]').hidden,"
                " document.querySelector('.series-chart').hidden]") == [False, True]
            assert page.evaluate("document.documentElement.dataset.page") == "analysis"

            page.click("#settings-open")
            page.click('.seg-btn[data-theme="light"]')
            assert page.evaluate("document.documentElement.dataset.theme") == "light"

            # An analysis's anchor opens the page it is on.
            page.goto(page_url + "#rmsd")
            assert page.evaluate("document.documentElement.dataset.page") == "analysis"
        finally:
            browser.close()
    assert problems == []


def test_the_sidebar_says_states_as_the_gui_says_them() -> None:
    from fastmdxplora.gui.files_page import human_size
    from fastmdxplora.gui.report_dashboard import (
        _normalise_stage,
        _phase_state,
        _stage_steps,
        _study_state,
    )

    assert [_normalise_stage(v) for v in ("NVT equilibration", "Loading structure", "odd")] \
        == ["nvt", "setup", "odd"]
    assert [_phase_state(v) for v in ("ok", "error", "skipped", "running", "")] \
        == ["completed", "failed", "skipped", "current", "waiting"]
    assert _study_state({"phases": [{"name": "setup", "status": "error"}]}, None) \
        == ("failed", "error")
    assert _study_state({"phases": [{"name": "setup", "status": "odd"}]}, None) \
        == ("recorded", "stale")
    assert _study_state({}, {"status": "failed"}) == ("failed", "error")
    assert _study_state({}, {"status": "completed"}) == ("completed", "completed")
    assert _study_state({}, {"status": "running"}) == ("running", "waiting")
    assert _study_state({}, None) == ("not run", "stale")
    assert [human_size(v) for v in (512, 2048, 3 * 1024 ** 2, 5 * 1024 ** 3, None)] \
        == ["512 B", "2.0 KB", "3.0 MB", "5.00 GB", ""]
    # A stage the live record says is running is current, whatever else.
    steps = {s.stage: s.state for s in _stage_steps(
        {}, {"stage": "npt", "stage_states": {"npt": "running", "nvt": "failed"}}, None)}
    assert steps["npt"] == "current" and steps["nvt"] == "failed" and steps["setup"] == "completed"


def test_a_part_that_cannot_be_read_leaves_its_page_empty(tmp_path: Path, monkeypatch) -> None:
    """The report, the methods and a series are each read on their own: one
    that fails leaves its page as the GUI leaves it with nothing to show,
    never the page unwritten."""
    import fastmdxplora.gui.report_page as report_page
    import fastmdxplora.gui.series as series

    def broken(*args, **kwargs):
        raise RuntimeError("unreadable")

    monkeypatch.setattr(report_page, "report_payload", broken)
    monkeypatch.setattr(report_page, "methods_payload", broken)
    monkeypatch.setattr(series, "series_payload", broken)
    root = _study(tmp_path, manifest=FINISHED)
    (root / "report").mkdir()
    (root / "report" / "report.md").write_text("# A study\n", encoding="utf-8")

    html = _write(root)

    assert "No report yet." in html
    assert 'id="overview-methods-card"' not in html
    assert 'data-series="rmsd"' not in html
    assert '<article class="analysis-card"' in html


@pytest.fixture
def report_in_the_gui(tmp_path: Path):
    """A finished study's report, its GUI open in a browser."""
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session

    root = _study(tmp_path / "study", manifest=FINISHED)
    (root / "resolved_config.yml").write_text("systems: [{system: 1L2Y}]\n", encoding="utf-8")
    (root / "report").mkdir()
    (root / "report" / "report.md").write_text("# A study\n\nText.\n", encoding="utf-8")
    odd = root / "%2e%2e" / "api"
    odd.mkdir(parents=True)
    (odd / "notes.txt").write_text("a file\n", encoding="utf-8")
    _write(root)
    session = start_dashboard_session(output=str(root), host="127.0.0.1", port=0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_context(viewport={"width": 1600, "height": 900},
                                       accept_downloads=True).new_page()
            page.set_default_timeout(30000)
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_selector("body.state-ready")
            page.study = root
            yield page, session.url
            browser.close()
    finally:
        session.stop()


def _framed(page):
    page.evaluate("() => window.FastMDXFrame.previewPath('report/dashboard.html')")
    handle = page.wait_for_selector("#side-preview-body iframe")
    frame = handle.content_frame()
    frame.wait_for_selector("body[data-theme]")
    return frame


def test_a_report_s_links_work_in_the_gui_s_side_panel(report_in_the_gui) -> None:
    """The report shown in the side panel is sandboxed: its links to files
    were refused by the launch key, "Open full size" did nothing and
    Download saved nothing. The GUI follows them."""
    page, url = report_in_the_gui
    frame = _framed(page)
    frame.evaluate("() => { location.hash = '#analysis'; }")
    with page.expect_popup() as opened:
        frame.click(".ac-footer a[target='_blank']")
    opened.value.wait_for_load_state()
    assert opened.value.url.split("?")[0] == url + "/artifacts/analysis/rmsd/rmsd.png"
    opened.value.close()
    frame.evaluate("() => { location.hash = '#report'; }")
    page.wait_for_timeout(500)  # a double click follows once
    with page.expect_download() as saved:
        frame.click("a[download][href$='report.md']")
    assert Path(saved.value.path()).read_text(encoding="utf-8").startswith("# A study")
    # The report is still there, where it was.
    assert frame.is_visible("section[data-page='report']")


def test_a_page_of_a_study_asks_the_gui_for_nothing_else(report_in_the_gui) -> None:
    """Any HTML in a study can ask as the report does: nothing without a
    person's press, no address of its own, no file the study does not list."""
    page, url = report_in_the_gui
    frame = _framed(page)
    opened: list = []
    page.context.on("page", lambda new: opened.append(new))
    # Asked by a timer, once a press (and Playwright's own `evaluate`, which
    # counts as one) is over: a browser holds it for about 5 s.
    frame.evaluate("""() => setTimeout(() =>
        parent.postMessage({fastmdx: 'follow', href: 'report.md', download: false}, '*'), 7000)""")
    page.wait_for_timeout(9000)
    assert opened == []
    for href in ("https://example.org/", "javascript:alert(1)", "/api/app-state", "/?x=1",
                 "../../outside.txt", "/artifacts/../api/app-state", "gone.md",
                 "https://doi.org.example.org/x", "//example.org/artifacts/report/report.md",
                 "https://github.com/aai-research-lab/../evil/x",
                 "https://github.com/aai-research-lab/%2e%2e/evil/x",
                 "https://github.com/aai-research-lab/%2e%2e%2fevil"):
        _pressed(frame, [href])
        page.wait_for_timeout(1100)
    assert opened == []
    # A folder named as an escaped "..": its file, never the GUI's own route.
    _pressed(frame, ["/artifacts/%252e%252e/api/notes.txt"])
    page.wait_for_timeout(1500)
    assert [tab.url for tab in opened] == [
        url + "/artifacts/%252e%252e/api/notes.txt"]
    # A burst asked in one press: one link followed.
    saved: list[str] = []
    page.on("download", lambda file: saved.append(file.suggested_filename))
    _pressed(frame, ["report.md"] * 10, download=True)
    page.wait_for_timeout(2000)
    assert saved == ["report.md"] and len(opened) == 1


def _pressed(frame, hrefs, *, download: bool = False) -> None:
    """A press in the page, asking for each of ``hrefs``."""
    frame.evaluate("""([hrefs, download]) => { document.onclick = () => hrefs.forEach((href) =>
        parent.postMessage({fastmdx: 'follow', href, download}, '*')); }""", [hrefs, download])
    frame.click("h1:visible")


def _switched(page, folder) -> None:
    """Another study opened by another window."""
    page.evaluate("""(folder) => fetch('/api/explore/switch', {method: 'POST',
        headers: {'content-type': 'application/json'}, body: JSON.stringify({folder})})""",
                  str(folder))


def _another(page) -> Path:
    other = _study(page.study.parent / "other", manifest=FINISHED)
    (other / "resolved_config.yml").write_text("systems: [{system: 1UAO}]\n", encoding="utf-8")
    (other / "report").mkdir()
    (other / "report" / "report.md").write_text("# Another\n", encoding="utf-8")
    _write(other)
    return other


def _save_pressed(page, frame) -> str:
    """Report, Download pressed: what was saved, or what was said."""
    frame.evaluate("() => { location.hash = '#report'; }")
    page.evaluate("() => { const t = document.getElementById('dashboard-toast');"
                  " if (t) t.textContent = ''; }")
    saved: list = []

    def keep(file) -> None:
        saved.append(file)

    page.on("download", keep)
    frame.click("a[download][href$='report.md']")
    for _ in range(80):
        page.wait_for_timeout(100)
        said = page.evaluate(
            "() => (document.getElementById('dashboard-toast') || {}).textContent || ''")
        if saved or "links" in said:
            break
    page.remove_listener("download", keep)
    return Path(saved[0].path()).read_text(encoding="utf-8") if saved else said


def test_a_report_of_a_study_left_opens_no_file_of_the_one_open(report_in_the_gui) -> None:
    """Another study opened elsewhere while its report was shown: a link of
    the report saved the other study's file of the same name."""
    page, _ = report_in_the_gui
    frame = _framed(page)
    # Pressed at once, before this window has heard of the switch.
    _switched(page, _another(page))
    assert "no longer open here" in _save_pressed(page, frame)


def test_a_report_shown_just_after_a_switch_is_of_the_study_switched_to(report_in_the_gui) -> None:
    """Shown before this window had heard of the switch, a report was taken
    for the study left: its links were refused, and saved that study's files
    once it was open again."""
    page, _ = report_in_the_gui
    _switched(page, _another(page))
    frame = _framed(page)
    assert _save_pressed(page, frame) == "# Another\n"
    page.wait_for_timeout(1100)
    _switched(page, page.study)
    assert "no longer open here" in _save_pressed(page, frame)


def test_a_study_switched_as_its_report_is_shown_is_told(report_in_the_gui) -> None:
    """Switched between the page and the word of whose it is: no link of it
    is followed as either study's."""
    page, _ = report_in_the_gui
    other = _another(page)
    page.evaluate("""() => { const real = window.fetch; let asked = 0;
        window.fetch = function (url, ...rest) {
            // The second ask, once the page is in, kept back.
            if (String(url).includes('/api/app-state') && ++asked === 2) {
                return new Promise((go) => { window.askNow = go; })
                    .then(() => real.call(this, url, ...rest));
            }
            return real.call(this, url, ...rest); }; }""")
    frame = _framed(page)
    page.wait_for_function("() => window.askNow")
    _switched(page, other)
    page.evaluate("() => window.askNow()")
    said = _save_pressed(page, frame)
    assert "could not be told" in said or "no longer open here" in said, said


def test_a_file_written_since_and_an_outside_link_are_followed_or_said(report_in_the_gui) -> None:
    page, url = report_in_the_gui
    frame = _framed(page)
    page.evaluate("() => { window.FastMDXFrame.showTab('files'); }")
    (Path(page.study) / "analysis" / "rmsd" / "a#b 50%.txt").write_text("1\n", encoding="utf-8")
    with page.expect_popup() as opened:
        _pressed(frame, ["../analysis/rmsd/a%23b%2050%25.txt"])
    opened.value.wait_for_load_state()
    assert opened.value.url == url + "/artifacts/analysis/rmsd/a%23b%2050%25.txt"
    assert opened.value.text_content("body").strip() == "1"
    opened.value.close()
    page.wait_for_timeout(1100)
    _pressed(frame, ["https://example.org/paper"])
    page.wait_for_function("() => /outside the study, to example.org/.test("
                           "(document.getElementById('dashboard-toast') || {}).textContent)")


def test_a_report_in_a_tab_of_its_own_opens_its_figures_and_says_no_download(
        report_in_the_gui) -> None:
    page, url = report_in_the_gui
    page.goto(url + "/artifacts/report/dashboard.html#analysis")
    page.click(".ac-footer a[target='_blank']")
    page.wait_for_url("**/analysis/rmsd/rmsd.png*")
    page.go_back()
    page.evaluate("() => { location.hash = '#report'; }")
    page.click("a[download][href$='report.md']")
    page.wait_for_selector("#dashboard-toast.show")
    assert "Files page" in page.text_content("#dashboard-toast")
    assert "dashboard.html" in page.url


def test_a_series_range_is_applied_in_the_gui_s_side_panel(report_in_the_gui) -> None:
    """The sandbox submits no form: Apply range did nothing there, by its
    button or by Enter."""
    page, _ = report_in_the_gui
    frame = _framed(page)
    frame.evaluate("() => { location.hash = '#analysis'; }")
    status = frame.wait_for_selector(".series-range .series-range-status", state="attached")
    ends = frame.query_selector_all(".series-range input")
    ends[0].fill("1")
    frame.click(".series-range button:has-text('Apply range')")
    assert status.text_content() == "Showing the selected range."
    ends[1].fill("99")
    ends[1].press("Enter")
    assert status.text_content() == "End must be within the available range."
