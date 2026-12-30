"""A data deposit, made to be published, names nobody.

It carried the study's records as they were: the person's home folder, the
study's folder and the computer's name in each of them, and in its README
where the report's methods or the system named one.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from fastmdxplora import deposit
from fastmdxplora.deposit import SETS, deposit_plan, write_deposit
from fastmdxplora.gui.server import _artifact_records, _confined
from fastmdxplora.report import pdf
from fastmdxplora.sharing import HOME as HOME_SAID
from fastmdxplora.sharing.pack import _ESCAPED

HOME = "/home/drsmith"
HOST = "smithlab-ws"
ALL = [key for key, *_ in SETS]


@pytest.fixture
def study(tmp_path: Path) -> Path:
    root = tmp_path / "study"
    was = f"{HOME}/runs/study"
    for name, text in {
        "manifest.json": json.dumps({
            "system": f"{HOME}/pep.pdb", "output_dir": was, "phases": [
                {"name": "setup", "status": "ok", "produced_by": {"host": HOST}}]}),
        "resolved_config.yml": f"systems: {HOME}/pep.pdb\noutput: {was}\n",
        "study_tags.json": '{"note": "do not tell ACME"}',
        "agent/conversations/one.json": '{"asked": "is ACME compound 7 a binder?"}',
        "simulation/live_status.json": json.dumps({"host": HOST, "status": "completed"}),
        "setup/system.xml": "<System/>",
        "analysis/rg/rg.csv": "1,2\n",
        "report/report.md": f"# A study\n\nRun in `{was}` on {HOST}.\n",
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (root / "simulation" / "production.dcd").write_bytes(b"\x00\xff frames")
    return root


def _deposited(study: Path, sets: list[str] = ALL) -> tuple[dict, dict[str, bytes]]:
    said = _confined(study, lambda inside: write_deposit(
        inside, _artifact_records(inside), sets=sets))
    assert said["ok"], said
    with zipfile.ZipFile(study / said["path"]) as made:
        return said, {name.split("/", 1)[1]: made.read(name) for name in made.namelist()}


def _sums(held: dict[str, bytes]) -> dict[str, str]:
    return {line.partition("  ")[2]: line.partition("  ")[0]
            for line in held["SHA256SUMS"].decode().splitlines()}


def test_it_names_no_folder_and_no_computer(study):
    said, held = _deposited(study)
    for name, body in held.items():
        assert b"drsmith" not in body and HOST.encode() not in body, name
    assert held["resolved_config.yml"] == (
        b"systems: __FASTMDX_HOME__/pep.pdb\noutput: __FASTMDX_STUDY__\n")
    assert not {"study_tags.json", "agent/conversations/one.json"} & set(held)
    assert said["files"] == len(held) - 2 and said["left_out"] == []
    # What names nothing goes as it is, and so do the study's own files.
    for name in ("setup/system.xml", "analysis/rg/rg.csv", "simulation/production.dcd"):
        assert held[name] == (study / name).read_bytes()
    assert HOME in (study / "resolved_config.yml").read_text()


def test_a_study_of_several_runs_names_where_it_ran_no_more(study):
    """Its record is `batch_manifest.json`, which was not read: moved from a
    cluster's scratch, it named that folder in every record."""
    was = "/scratch/drsmith/KT"
    (study / "manifest.json").unlink()
    (study / "batch_manifest.json").write_text(json.dumps({
        "output_dir": was, "planned": [{"run_id": "a"}, {"run_id": "b"}],
        "runs": [{"run_id": "a", "output_dir": f"{was}/runs/a"}]}))
    # Run elsewhere than the rest, and carried on: said as the run's folder.
    for run, at in (("a", f"{was}/runs/a"), ("b", "/scratch/drsmith/again/b")):
        folder = study / "runs" / run
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text(json.dumps({"output_dir": at, "phases": [
            {"name": "setup", "produced_by": {"host": f"{HOST}-{run}.cluster.edu"}}]}))
        (folder / "slurm.out").write_text(f"on {HOST}-{run}.cluster.edu, in {at}/setup\n")
    _, held = _deposited(study)
    for name, body in held.items():
        assert b"drsmith" not in body and HOST.encode() not in body, name
    for run in "ab":
        assert held[f"runs/{run}/slurm.out"].decode() == (
            f"on __FASTMDX_HOST__, in __FASTMDX_STUDY__/runs/{run}/setup\n")


@pytest.mark.parametrize("runs", [(), ("a", "b")])
def test_a_study_typed_by_a_relative_name_and_moved_names_none_either(tmp_path, runs):
    """Its Manifest says `KT`; its analyses' record says where that was."""
    was = "/scratch/drsmith/KT"
    root = tmp_path / "KT"
    for inner in [f"runs/{run}/" for run in runs] or [""]:
        for name, text in {
            "manifest.json": json.dumps({"output_dir": f"KT/{inner}".rstrip("/")}),
            "analysis/analysis_manifest.json": json.dumps({
                "analysed_in": f"{was}/{inner}analysis"}),
            "fastmdxplora.log": f"writing {was}/{inner}simulation\n",
        }.items():
            path = root / inner / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    if runs:
        (root / "batch_manifest.json").write_text(json.dumps({
            "output_dir": "KT", "runs": [{"run_id": run} for run in runs]}))
    _, held = _deposited(root)
    assert not [name for name, body in held.items() if b"drsmith" in body]
    assert any(b"writing __FASTMDX_STUDY__/" in body for body in held.values())


def test_a_run_recorded_above_the_study_takes_no_other_path_along(study):
    from fastmdxplora.sharing.pack import scrubber_of

    (study / "batch_manifest.json").write_text(json.dumps({
        "output_dir": "/scratch/drsmith/KT", "runs": [{"run_id": "a"}]}))
    (study / "runs" / "a").mkdir(parents=True)
    for at in ("/scratch/drsmith", "/scratch"):
        (study / "runs" / "a" / "manifest.json").write_text(json.dumps({"output_dir": at}))
        said = scrubber_of(study)("/scratch/drsmith/pdbs/1.pdb /scratch/drsmith/KT/x")[0]
        assert said == "/scratch/drsmith/pdbs/1.pdb __FASTMDX_STUDY__/x"


def test_a_run_opened_alone_does_not_name_where_its_study_ran(study):
    from fastmdxplora.sharing.pack import scrubber_of

    (study / "batch_manifest.json").write_text(json.dumps({
        "output_dir": "/scratch/drsmith/KT", "runs": [{"run_id": "a"}]}))
    (study / "runs" / "a").mkdir(parents=True)
    said = scrubber_of(study / "runs" / "a")("/scratch/drsmith/KT/shared_setup")[0]
    assert "drsmith" not in said


def test_a_pdf_is_not_made_of_a_report_outside_the_study(study, tmp_path, monkeypatch):
    (tmp_path / "private.md").write_text(f"# Private\n\n{HOME}\n")
    (study / "report" / "report.md").unlink()
    (study / "report" / "report.md").symlink_to(tmp_path / "private.md")
    (study / "report" / "report.pdf").write_bytes(b"%PDF")
    monkeypatch.setattr(pdf, "render_pdf", lambda *_a, **_k: pytest.fail("made of it"))
    said, held = _deposited(study)
    assert "report/report.pdf" not in held
    assert [one["path"] for one in said["left_out"]] == ["report/report.pdf"]


def test_its_sums_are_of_the_files_in_it(study):
    _, held = _deposited(study)
    sums = _sums(held)
    assert set(sums) == set(held) - {"SHA256SUMS"}
    assert all(hashlib.sha256(held[name]).hexdigest() == digest for name, digest in sums.items())


def test_its_readme_says_what_stands_for_what_and_so_does_the_plan(study):
    _, held = _deposited(study)
    readme = held["README.md"].decode()
    assert "`__FASTMDX_HOME__` for a home folder" in readme
    # In Markdown a placeholder is escaped, so it does not read as bold.
    assert f"study of {_ESCAPED[HOME_SAID]}/pep.pdb" in readme
    size = len(held["resolved_config.yml"])
    assert f"| `resolved_config.yml` | {size} B |" in readme
    plan = _confined(study, lambda inside: deposit_plan(inside, _artifact_records(inside)))
    assert "drsmith" not in plan["readme"] and "`__FASTMDX_HOST__` for a computer" in plan["readme"]
    assert "unavailable" not in plan


def test_what_cannot_be_given_is_left_out_and_said(study, monkeypatch):
    (study / "report" / "report.pdf").write_bytes(b"%PDF of /home/drsmith")
    (study / "setup" / "system.xml").write_text(f"<System from='{HOME}/x'/>")

    def render(*_args, **_kwargs):
        raise pdf.PdfUnavailable("WeasyPrint is not installed.")

    monkeypatch.setattr(pdf, "render_pdf", render)
    said, held = _deposited(study)
    left = {one["path"]: one["why"] for one in said["left_out"]}
    assert set(left) == {"report/report.pdf", "setup/system.xml"}
    assert not set(left) & set(held) and not set(left) & set(_sums(held))
    readme = held["README.md"].decode()
    assert all(f"- `{path}`: {why}." in readme and f"| `{path}` |" not in readme
               for path, why in left.items())


def test_nothing_is_written_where_nothing_can_be_given(study):
    for one in (study / "setup").iterdir():
        one.write_text(f"<System from='{HOME}/x'/>")
    said = write_deposit(study, _artifact_records(study), sets=["inputs"])
    assert not said["ok"] and "setup/system.xml is left out, as it names a folder" in said["error"]
    assert list((study / "deposit").iterdir()) == []


def test_one_written_by_an_earlier_version_is_said_on_the_files_page(study):
    from fastmdxplora.gui.files_page import Links, files_model, render

    _deposited(study)
    earlier = study / "deposit" / "earlier.zip"
    with zipfile.ZipFile(earlier, "w") as made:
        made.writestr("x/resolved_config.yml", HOME)
    page = render(files_model(study, _artifact_records(study)),
                  Links())
    assert "· earlier.zip, written by an earlier version, may name your home folder" in page
    earlier.unlink()
    assert "may name your home" not in render(
        files_model(study, _artifact_records(study)), Links())


def test_a_pdf_given_to_somebody_shows_no_picture_from_outside_the_study(tmp_path):
    pytest.importorskip("weasyprint")
    pypdf = pytest.importorskip("pypdf")
    image = pytest.importorskip("PIL.Image")
    study = tmp_path / "study"
    (study / "report").mkdir(parents=True)
    (study / "figures").mkdir()
    image.new("RGB", (3, 3)).save(study / "figures" / "mine.png")
    image.new("RGB", (5, 5)).save(tmp_path / "private.png")
    report = study / "report" / "report.md"
    report.write_text(f"![a](../figures/mine.png)\n\n![b]({tmp_path}/private.png)\n\n"
                      "![c](../../private.png)\n\n![d](http://127.0.0.1:9/x.png)\n")
    made = pdf.render_pdf(report, tmp_path / "given.pdf", text=report.read_text(), within=study)
    assert [one.image.size for page in pypdf.PdfReader(made).pages for one in page.images] == [(3, 3)]


def test_two_versions_are_told_apart_by_the_archive_s_comment(study):
    said, _ = _deposited(study)
    with zipfile.ZipFile(study / said["path"]) as made:
        assert made.comment == deposit.NAMES_NOBODY
