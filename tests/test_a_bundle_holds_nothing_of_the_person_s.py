"""The report's bundle, and a share of everything, name nobody.

The bundle zipped the study's folder whole: the Agent's conversations, tags
and the private note, the record of the running process, and records that say
the home folder and the computer. A PDF says them too, in its links as well.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from fastmdxplora.report import bundle, pdf
from fastmdxplora.sharing import pack
from fastmdxplora.sharing.pack import document_scrubbed, never_shared, scrubber_of

HOME = "/home/drsmith"
HOST = "smithlab-ws"


@pytest.fixture
def study(tmp_path):
    root = tmp_path / "study"
    was = f"{HOME}/runs/study"
    for name, text in {
        "manifest.json": json.dumps({
            "output_dir": was, "phases": [{"name": "setup", "status": "ok",
                                           "produced_by": {"host": HOST}}]}),
        "resolved_config.yml": f"systems: {HOME}/pep.pdb\noutput: {was}\n",
        "agent/conversations/one.json": '{"asked": "is ACME compound 7 a binder?"}',
        "study_tags.json": '{"note": "do not tell ACME"}',
        ".fastmdxplora_run.json": json.dumps({"pid": 41, "host": HOST, "boot_id": "b"}),
        ".notes": "mine", "fetched.json": f'{{"from": "{HOME}"}}',
        "runs/a/agent/conversations/two.json": '{"asked": "and this?"}',
        "runs/a/study_tags.json": "{}",
        "simulation/simulation_parameters.json": json.dumps({"resume_from": was, "n": 3}),
        "simulation/live_status.json": json.dumps({"host": HOST}),
        "simulation/system.xml": "<System/>",
        "analysis/rg/rg.csv": "1,2\n",
        "report/report.md": f"# A study\n\nRun in `{was}` on {HOST}. [Page](dashboard.html)\n",
        "report/dashboard.html": f"<p>{was}</p>",
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (root / "simulation" / "production.dcd").write_bytes(b"\x00\xff frames " + HOST.encode())
    with zipfile.ZipFile(root / "report" / "slides.pptx", "w") as made:
        made.writestr("ppt/slides/slide1.xml", f"<a:t>System: {HOME}/pep.pdb</a:t>")
        made.writestr("ppt/media/image1.png", b"\x89PNG")
    return root


def _bundled(root: Path) -> dict[str, bytes]:
    bundle.build_bundle(orchestrator=SimpleNamespace(output_dir=root), output_dir=root / "report")
    return _held(root)


def _held(root: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(root / "report" / "project_bundle.zip") as made:
        assert len(made.namelist()) == len(set(made.namelist()))
        return {name: made.read(name) for name in made.namelist()}


def _names_nobody(held: dict[str, bytes]) -> None:
    for name, body in held.items():
        if name.endswith(".dcd"):
            continue
        assert b"drsmith" not in body and HOST.encode() not in body, name


def test_the_bundle_leaves_out_what_a_share_leaves_out(study):
    held = _bundled(study)
    assert not [name for name in held if never_shared(name)]
    assert {"manifest.json", "resolved_config.yml", "simulation/production.dcd",
            "analysis/rg/rg.csv", "report/report.md", "report/slides.pptx"} <= set(held)


def test_the_bundle_names_no_folder_and_no_computer(study):
    held = _bundled(study)
    _names_nobody(held)
    assert json.loads(held["simulation/simulation_parameters.json"]) == {
        "resume_from": "__FASTMDX_STUDY__", "n": 3}
    assert held["simulation/production.dcd"] == (study / "simulation/production.dcd").read_bytes()
    # The study's own files are as they were.
    assert HOME in (study / "resolved_config.yml").read_text()


def test_what_is_put_in_as_the_study_ends_names_none_either(study):
    _bundled(study)
    (study / "resolved_config.yml").write_text(f"output: {HOME}/runs/study\nlast: 1\n")
    bundle.refresh_bundle(study)
    held = _held(study)
    assert held["resolved_config.yml"] == b"output: __FASTMDX_STUDY__\nlast: 1\n"
    _names_nobody(held)


def test_the_slides_are_whole_without_the_names(study):
    slides = zipfile.ZipFile(io.BytesIO(_bundled(study)["report/slides.pptx"]))
    assert slides.read("ppt/slides/slide1.xml") == b"<a:t>System: __FASTMDX_HOME__/pep.pdb</a:t>"
    assert slides.read("ppt/media/image1.png") == b"\x89PNG"


def test_a_pdf_is_made_again_of_the_report_without_the_names(study, monkeypatch):
    (study / "report" / "report.pdf").write_bytes(b"%PDF of the folder")
    asked: dict = {}

    def render(source, target, *, title, text, within):
        assert within == study
        asked.update(source=source, title=title, text=text)
        Path(target).write_bytes(b"%PDF again")
        return Path(target)

    monkeypatch.setattr(pdf, "render_pdf", render)
    assert _bundled(study)["report/report.pdf"] == b"%PDF again"
    assert asked["title"] == "A study" and "drsmith" not in asked["text"]
    assert HOST not in asked["text"]
    assert (study / "report" / "report.pdf").read_bytes() == b"%PDF of the folder"


def test_a_pdf_that_cannot_be_made_again_is_left_out_and_said(study, monkeypatch):
    (study / "report" / "report.pdf").write_bytes(b"%PDF of the folder")

    def render(*_args, **_kwargs):
        raise pdf.PdfUnavailable("WeasyPrint is not installed.")

    monkeypatch.setattr(pdf, "render_pdf", render)
    held = _bundled(study)
    assert "report/report.pdf" not in held
    assert b"report/report.pdf" in held[bundle.LEFT_OUT_LIST]
    # And the list holds as the study ends.
    bundle.refresh_bundle(study)
    held = _held(study)
    assert "report/report.pdf" not in held and b"report/report.pdf" in held[bundle.LEFT_OUT_LIST]


def test_a_pdf_that_names_nothing_goes_as_it_is(study):
    (study / "report" / "report.md").write_text("# A study\n\n![Rg](rg.png) [w](https://x.org)\n")
    made = study / "report" / "report.pdf"
    made.write_bytes(b"%PDF")
    assert document_scrubbed("report/report.pdf", made, scrubber_of(study)) is None


def test_a_link_to_a_file_is_words_in_a_pdf_given_to_somebody(monkeypatch, tmp_path):
    pytest.importorskip("markdown")
    html = pdf._markdown_to_html("[a](dashboard.html) [b](../x) [c](https://x.org) [d](#top)", "t")
    said = pdf._LINK_TO_A_FILE.sub("<a>", html)
    assert re.findall(r'href="([^"]*)"', said) == ["https://x.org", "#top"]


def test_a_share_of_everything_names_nobody_in_its_pdf(study, monkeypatch, tmp_path):
    """`--share-all` put the PDF in as it was."""
    (study / "report" / "report.pdf").write_bytes(b"%PDF of /home/drsmith")
    (study / "simulation" / "topology.pdb").write_text("END\n")
    monkeypatch.setattr(pack, "finished_manifest",
                        lambda root: json.loads((root / "manifest.json").read_text()))
    monkeypatch.setattr(pdf, "render_pdf", lambda *_a, **_k: (_ for _ in ()).throw(
        pdf.PdfUnavailable("not installed")))
    said: list[str] = []
    pack.share_study(study, tmp_path / "s.zip", everything=True, authors=[("A B", "")],
                     said=said.append)
    with zipfile.ZipFile(tmp_path / "s.zip") as made:
        assert "report/report.pdf" not in made.namelist()
        with zipfile.ZipFile(io.BytesIO(made.read("report/slides.pptx"))) as slides:
            assert b"drsmith" not in slides.read("ppt/slides/slide1.xml")
    assert said[0].startswith("report/report.pdf is left out")


def test_a_bundle_of_an_earlier_version_is_cleared_as_it_is_refreshed(study):
    """It was given the study's new records and left with the rest."""
    made = study / "report" / "project_bundle.zip"
    (study / "report" / "slides.pptx").write_bytes(b"PK another")
    (study / "simulation" / "system.xml").write_text(f"<System from='{HOME}/x'/>")
    names = [p.relative_to(study).as_posix() for p in study.rglob("*")
             if p.is_file() and p != made]
    with zipfile.ZipFile(made, "w") as archive:
        for name in names:
            archive.write(study / name, name)
    (study / "report" / "slides.pptx").write_bytes(b"PK made since")
    bundle.refresh_bundle(study)
    held = _held(study)
    _names_nobody(held)
    assert set(held) == {n for n in names if not never_shared(n)} - {
        "report/slides.pptx", "simulation/system.xml"} | {bundle.LEFT_OUT_LIST}
    assert b"report/slides.pptx" in held[bundle.LEFT_OUT_LIST]
    assert held["analysis/rg/rg.csv"] == b"1,2\n"
    assert held["simulation/production.dcd"] == (study / "simulation/production.dcd").read_bytes()


def test_a_run_s_bundle_does_not_name_its_study_s_folder(tmp_path):
    """On a cluster's scratch, no home folder's pattern finds it."""
    study = tmp_path / "scratch" / "drsmith" / "camp"
    run = study / "runs" / "a"
    for name, record in {
        "batch_manifest.json": {"runs": [{"run_id": "a"}]},
        "runs/a/manifest.json": {"output_dir": str(run)},
        "runs/a/simulation/simulation_parameters.json": {"prepared_system": {
            "system_xml_sha256": "0", "resolved": "/scratch/drjones/prep/setup"}},
        "runs/a/analysis/options.json": {
            "chemistry": f"{study}/shared_setup/setup/x.json",
            "other": "/scratch/drjones/prep/setup/y.json", "own": f"{run}/simulation"},
    }.items():
        (study / name).parent.mkdir(parents=True, exist_ok=True)
        (study / name).write_text(json.dumps(record))
    (run / "report").mkdir()
    held = _bundled(run)
    assert json.loads(held["analysis/options.json"]) == {
        "chemistry": "__FASTMDX_STUDY__/../../shared_setup/setup/x.json",
        "other": "__FASTMDX_HOME__/prep/setup/y.json", "own": "__FASTMDX_STUDY__/simulation"}
    assert not [n for n, body in held.items() if b"drsmith" in body or b"drjones" in body]


@pytest.mark.parametrize("written, said", [
    # Markdown, HTML, an address, JSON.
    (r"in /home/j\.smith/my\_data/x\.csv.", r"in __FASTMDX_HOME__/my\_data/x\.csv."),
    (r"/Users/mary\-ann/x", "__FASTMDX_HOME__/x"),
    ("<p>/data/Lee &amp; Smith/st/a</p>", "<p>__FASTMDX_STUDY__/a</p>"),
    ("file:///data/Lee%20%26%20Smith/st/a", "file://__FASTMDX_STUDY__/a"),
    (r"on smith\-lab\-ws, and smith-lab-ws.csudh.edu", "on __FASTMDX_HOST__, and __FASTMDX_HOST__"),
    ("/gpfs/home/jones/x and /export/home/jones", "__FASTMDX_HOME__/x and __FASTMDX_HOME__"),
    # Not of them.
    ("/data/Lee & Smith/st2/a", "/data/Lee & Smith/st2/a"),
    (r"/data/Lee & Smith/st\_2/a", r"/data/Lee & Smith/st\_2/a"),
    ("https://x.org/home/page", "https://x.org/home/page"),
    ("about ~kJ/mol and ~2 nm/ns", "about ~kJ/mol and ~2 nm/ns"), ("~~old/new~~", "~~old/new~~")])
def test_a_name_is_found_as_each_file_writes_it(written, said):
    scrub = pack._Scrubber(["/data/Lee & Smith/st"], ["smith-lab-ws"])
    assert scrub(written)[0] == said and scrub.left(said) == ""
    assert scrub.may_name(written.encode()) or written == said


@pytest.mark.parametrize("name, text", [
    ("report/structure_region_highlights.pml", f"load {HOME}/st/a.pdb\n".encode()),
    ("simulation/COLVAR", f"#! {HOME}/x\n".encode()),
    ("setup/old.pdb", f"REMARK \u00c5 {HOME}/x\n".encode("latin-1"))])
def test_a_file_is_read_by_what_it_holds_not_its_name(study, name, text):
    (study / name).parent.mkdir(exist_ok=True)
    (study / name).write_bytes(text)
    assert _bundled(study)[name] == text.replace(HOME.encode(), b"__FASTMDX_HOME__")


def test_a_study_with_no_home_folder_has_its_bundle(study, monkeypatch):
    def none(*_args):
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", none)
    (study / "manifest.json").write_text(json.dumps({"runs": [{"run_id": "a"}]}))
    assert "drsmith" not in _bundled(study)["report/report.md"].decode()


def test_slides_that_cannot_be_read_are_left_out(study):
    slides = study / "report" / "slides.pptx"
    slides.write_bytes(slides.read_bytes()[:60])
    held = _bundled(study)
    assert "report/slides.pptx" not in held and b"slides.pptx" in held[bundle.LEFT_OUT_LIST]


def test_a_system_that_names_a_folder_is_left_out_whole(study):
    (study / "simulation" / "system.xml").write_text(f"<System from='{HOME}/x'/>")
    held = _bundled(study)
    assert "simulation/system.xml" not in held
    assert b"simulation/system.xml" in held[bundle.LEFT_OUT_LIST]


def test_a_pdf_older_than_the_report_is_made_again(study, monkeypatch):
    import os

    (study / "report" / "report.md").write_text("# My\\_study \\(310 K\\)\n")
    made = study / "report" / "report.pdf"
    made.write_bytes(b"%PDF of /home/drsmith")
    os.utime(made, (10**9, 10**9))
    asked: list = []
    monkeypatch.setattr(pdf, "render_pdf", lambda _s, target, *, title, text, within: (
        asked.append(title), Path(target).write_bytes(b"%PDF again"), Path(target))[-1])
    assert _bundled(study)["report/report.pdf"] == b"%PDF again"
    assert asked == ["My_study (310 K)"]


def test_the_pdf_somebody_is_given_links_no_file_of_this_computer(tmp_path):
    pytest.importorskip("weasyprint")
    pypdf = pytest.importorskip("pypdf")
    report = tmp_path / "report.md"
    report.write_text("# A\n\n[page](dashboard.html) [w](https://x.org/a)\n")
    made = document_scrubbed("report/report.pdf", _made(report), scrubber_of(tmp_path))
    pages = pypdf.PdfReader(io.BytesIO(made)).pages
    assert [a.get_object()["/A"]["/URI"] for page in pages for a in page["/Annots"]] == [
        "https://x.org/a"]


def _made(report: Path) -> Path:
    pdf.render_pdf(report)
    return report.with_suffix(".pdf")


def test_the_files_page_says_what_an_earlier_bundle_may_hold(study):
    from fastmdxplora.gui.files_page import _bundle_said

    _bundled(study)
    made = study / "report" / "project_bundle.zip"
    assert "--share" in _bundle_said(made) and "conversations" not in _bundle_said(made)
    with zipfile.ZipFile(made, "w") as archive:
        archive.writestr("agent/conversations/a.json", "{}")
    assert "may hold your conversations" in _bundle_said(made)


def test_a_file_that_is_not_utf_8_gets_its_study_s_folder_back(tmp_path):
    from fastmdxplora.sharing.opening import _put_back

    old = tmp_path / "old.pdb"
    old.write_bytes("REMARK Andr\u00e9 __FASTMDX_STUDY__/x\r\n".encode("latin-1"))
    assert _put_back(tmp_path, ["old.pdb"], Path("/data/st")) == ["old.pdb"]
    assert old.read_bytes() == "REMARK Andr\u00e9 /data/st/x\r\n".encode("latin-1")
