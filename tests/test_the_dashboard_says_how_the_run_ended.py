"""`report/dashboard.html` says how the run ended, in the study and its bundle.

It is written by the report phase, before the run has ended, and was never
written again: the page of every finished study said "Running", the report
"being written", and so did the one in `project_bundle.zip`.
"""

from __future__ import annotations

import json
import re
import shutil
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("mdtraj")

RECORDED = Path(__file__).parent / "data" / "report_traced" / "clean-tri-alanine"
STRUCTURE = Path(__file__).parent / "data" / "ligands_real" / "2gqg_1N1.pdb"
GOING = re.compile(r"Running(?! <)|is being written|In progress|recorded when the run ends|>running<")


@pytest.fixture
def study(tmp_path, monkeypatch):
    """A study run with its simulation and analysis stood in by recorded
    ones, its report real."""
    from fastmdxplora.orchestrator import FastMDXplora

    monkeypatch.setenv("HOME", str(tmp_path))
    real = FastMDXplora._resolve_phase_runner

    def stood_in(phase):
        if phase == "report":
            return real(phase)

        def run(*, orchestrator, output_dir, **_options):
            shutil.copytree(RECORDED / phase, output_dir, dirs_exist_ok=True)
            return []
        return run

    monkeypatch.setattr(FastMDXplora, "_resolve_phase_runner", staticmethod(stood_in))
    structure = tmp_path / "p.pdb"
    shutil.copy(STRUCTURE, structure)

    def explore(**options):
        config = {"systems": [{"system": str(structure)}], "output": str(tmp_path / "run"),
                  "report": {"title": "A <study> & its report", "pdf": False, "slides": False},
                  **options}
        return FastMDXplora(config_data=config).explore()

    explore.root = tmp_path / "run"
    return explore


def _pages(root: Path) -> list[str]:
    with zipfile.ZipFile(root / "report" / "project_bundle.zip") as bundle:
        assert bundle.testzip() is None
        names = bundle.namelist()
        assert len(names) == len(set(names)), names
        inside = bundle.read("report/dashboard.html").decode("utf-8")
        for name in ("manifest.json", "simulation/live_status.json"):
            assert bundle.read(name) == (root / name).read_bytes(), name
    page = (root / "report" / "dashboard.html").read_text(encoding="utf-8")
    assert inside == page
    assert "<title>A &lt;study&gt; &amp; its report - FastMDXplora</title>" in page
    return [re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S)]



def test_a_finished_study_s_page_and_its_bundle_s_say_completed(study) -> None:
    [run] = study()
    assert run.status == "ok"
    [page] = _pages(study.root)
    assert not GOING.search(page), GOING.search(page)
    assert "Completed" in page


def test_a_study_whose_report_failed_or_was_stopped_says_so(study, monkeypatch) -> None:
    import importlib

    report = importlib.import_module("fastmdxplora.report.run")
    build = report.build_bundle
    for ends, said in ((RuntimeError("no room left"), "Failed"), (KeyboardInterrupt(), "Stopped")):
        def cut(ends=ends, **given):
            build(**given)
            raise ends

        monkeypatch.setattr(report, "build_bundle", cut)
        shutil.rmtree(study.root, ignore_errors=True)
        [run] = study()
        assert run.status == "error"
        [page] = _pages(study.root)
        assert not GOING.search(page), (said, GOING.search(page))
        words = re.sub(r"[\s|]*\|[\s|]*", "|", re.sub(r"<[^>]+>", "|", page))
        assert f"A &lt;study&gt; &amp; its report|{said}|" in words, said
        assert f"|Report {said.lower()}|" in words
        assert ("Failed" in page) is (said == "Failed")


def test_each_run_of_a_sweep_says_how_it_ended(study) -> None:
    runs = study(sweep={"simulation.temperature_K": [300, 310]})
    assert len(runs) == 2
    for run in runs:
        [page] = _pages(Path(run.output_dir))
        assert not GOING.search(page), GOING.search(page)


def test_a_study_carried_on_says_so_once_it_is_let_go(study) -> None:
    from fastmdxplora.simulation import resume

    study()
    root = study.root
    page = root / "report" / "dashboard.html"
    live = root / "simulation" / "live_status.json"
    ended = live.read_text(encoding="utf-8")
    with resume._carrying_on_to_its_end(root):
        # Its report written while its record says it goes on.
        live.write_text(json.dumps({**json.loads(ended), "status": "running"}), encoding="utf-8")
        page.write_text(page.read_text(encoding="utf-8").replace("Completed", "Running"),
                        encoding="utf-8")
        live.write_text(ended, encoding="utf-8")
        with resume._carrying_on_to_its_end(root):
            pass
        assert "Running" in page.read_text(encoding="utf-8")
    [said] = _pages(root)
    assert not GOING.search(said), GOING.search(said)
    # Nothing done to it since: not written again.
    written = page.stat().st_mtime_ns
    with resume._carrying_on_to_its_end(root):
        pass
    assert page.stat().st_mtime_ns == written


def test_a_study_whose_extension_stopped_says_stopped(study, monkeypatch) -> None:
    """Its manifest is of the run it carried on, all of which ended well."""
    from fastmdxplora.gui import telemetry
    from fastmdxplora.simulation import resume

    study()
    root = study.root
    read = telemetry.read_study_status
    piece = root / "segment-001" / "simulation"

    def as_one_run(where):
        return {**read(where), **({"piece": "segment-001", "status": "stopped", "stage": "production"}
                                  if (piece / "live_status.json").is_file() else {})}

    monkeypatch.setattr(telemetry, "read_study_status", as_one_run)
    with resume._carrying_on_to_its_end(root):
        piece.mkdir(parents=True)
        (piece / "live_status.json").write_text("{}", encoding="utf-8")
    [page] = _pages(root)
    words = re.sub(r"[\s|]*\|[\s|]*", "|", re.sub(r"<[^>]+>", "|", page))
    assert "its report|Stopped|" in words
    assert "|Project status|Stopped|" in words


def test_a_command_refused_leaves_the_pages_alone(study, tmp_path) -> None:
    """An `explore` refused for the folder's results wrote its pages again,
    and those of a study a linked run led to."""
    import os

    from fastmdxplora.refusals import OutputExistsError

    study(sweep={"simulation.temperature_K": [300, 310]})
    runs = sorted((study.root / "runs").iterdir())
    elsewhere = tmp_path / "elsewhere"
    runs[0].rename(elsewhere)
    runs[0].symlink_to(elsewhere, target_is_directory=True)
    files = [run / "report" / name for run in (elsewhere, runs[1])
             for name in ("dashboard.html", "project_bundle.zip")]
    for run in (elsewhere, runs[1]):
        os.utime(run / "manifest.json")
    before = [(path.stat().st_mtime_ns, path.read_bytes()) for path in files]
    with pytest.raises(OutputExistsError):
        study(sweep={"simulation.temperature_K": [300, 310]})
    assert [(path.stat().st_mtime_ns, path.read_bytes()) for path in files] == before


def test_a_bundle_cut_as_it_is_refreshed_stays_whole(study, monkeypatch) -> None:
    import os

    from fastmdxplora.report.bundle import refresh_bundle

    study()
    bundle = study.root / "report" / "project_bundle.zip"
    before = bundle.read_bytes()
    write = zipfile.ZipFile.write

    def full(self, name, *given, **more):
        if str(name).endswith("dashboard.html"):
            raise OSError(28, "No space left on device")
        return write(self, name, *given, **more)

    monkeypatch.setattr(zipfile.ZipFile, "write", full)
    with pytest.raises(OSError):
        refresh_bundle(study.root)
    assert bundle.read_bytes() == before
    monkeypatch.undo()
    # One shared by a hard link is that folder's own from here.
    other = study.root.parent / "copy.zip"
    os.link(bundle, other)
    (study.root / "manifest.json").write_text("{}", encoding="utf-8")
    refresh_bundle(study.root)
    assert other.read_bytes() == before != bundle.read_bytes()


def test_a_bundle_of_an_earlier_version_is_put_right(study) -> None:
    from fastmdxplora.report.bundle import refresh_bundle

    study()
    root = study.root
    bundle = root / "report" / "project_bundle.zip"
    with zipfile.ZipFile(bundle, "w") as made:
        made.writestr("manifest.json", "{}")
        made.writestr("report/dashboard.html", "Running")
        made.writestr("analysis/kept.dat", "0.1\n")
    refresh_bundle(root)
    with zipfile.ZipFile(bundle) as archive:
        assert archive.read("analysis/kept.dat") == b"0.1\n"
    _pages(root)
