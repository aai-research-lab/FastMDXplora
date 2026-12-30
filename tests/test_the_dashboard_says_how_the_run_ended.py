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

from fastmdxplora.report import bundle as bundled
from tests._bundled import as_bundled

pytest.importorskip("mdtraj")

RECORDED = Path(__file__).parent / "data" / "report_traced" / "clean-tri-alanine"
STRUCTURE = Path(__file__).parent / "data" / "ligands_real" / "2gqg_1N1.pdb"
GOING = re.compile(r"Running(?! <| `)|is being written|In progress|recorded when the run ends|>running<")


@pytest.fixture
def study(tmp_path, monkeypatch):
    """A study run with its simulation and analysis stood in by recorded
    ones, its report real."""
    from fastmdxplora.orchestrator import FastMDXplora
    from fastmdxplora.simulation import runner

    # A listener another test's thread left would keep the study from hearing a stop.
    monkeypatch.setattr(runner, "_LISTENING", [])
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
        for name in ("manifest.json", "simulation/live_status.json", "resolved_config.yml"):
            assert bundle.read(name) == as_bundled(root, name), name
    page = (root / "report" / "dashboard.html").read_text(encoding="utf-8")
    assert inside.encode() == as_bundled(root, "report/dashboard.html")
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
    put = bundled._put

    def full(archive, path, *given):
        if path.name == "dashboard.html":
            raise OSError(28, "No space left on device")
        return put(archive, path, *given)

    monkeypatch.setattr(bundled, "_put", full)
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


@pytest.fixture
def stopped_as_it_is_written(monkeypatch):
    """A stop sent to this process as a page is written again, and as the
    bundle is refreshed, once each: what was asked in ``sent``."""
    import signal

    from fastmdxplora.gui import report_dashboard
    from fastmdxplora.report import bundle

    build, refresh = report_dashboard.build_dashboard, bundle.refresh_bundle
    real = {number: signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)}

    def stop(number, at):
        sent = []

        def asked(where):
            if where == at and not sent:
                sent.append(where)
                signal.raise_signal(number)

        def page(**given):
            from types import SimpleNamespace

            if isinstance(given["orchestrator"], SimpleNamespace):  # not the report phase's
                asked("page")
            return build(**given)

        def refreshed(root):
            asked("bundle")
            return refresh(root)

        monkeypatch.setattr(report_dashboard, "build_dashboard", page)
        monkeypatch.setattr(bundle, "refresh_bundle", refreshed)
        return sent

    yield stop
    for number, handler in real.items():
        signal.signal(number, handler)


@pytest.mark.parametrize("name", ["SIGTERM", "SIGINT"])
@pytest.mark.parametrize("at", ["page", "bundle"])
def test_a_stop_as_a_finished_run_s_page_is_written_leaves_the_run_ended(
        study, stopped_as_it_is_written, capsys, name, at) -> None:
    """It said the run failed, and its study listed no runs, though its
    manifest says that every phase of it ended well."""
    import signal

    sent = stopped_as_it_is_written(getattr(signal, name), at)
    runs = study(sweep={"simulation.temperature_K": [300, 310]})
    assert sent
    # Its study asked to stop: the next run is not started.
    assert [run.status for run in runs] == ["ok", "skipped"]
    listed = json.loads((study.root / "batch_manifest.json").read_text(encoding="utf-8"))["runs"]
    assert [run["status"] for run in listed] == ["ok", "skipped"]
    # Said stopped, as the command's exit code (130) says it.
    from fastmdxplora.batch.explorer import ended_by_a_stop_asked

    assert ended_by_a_stop_asked(runs)
    said = capsys.readouterr().out
    assert "Batch stopped: 1 ok" in said
    assert f"Run: fastmdx resume {study.root}" in said
    from fastmdxplora.gui.workspace import card_of

    assert card_of(study.root)["state"] == "stopped"
    [page] = _pages(Path(runs[0].output_dir))
    assert not GOING.search(page), GOING.search(page)


def test_a_resume_stopped_so_says_it_was_stopped(study, stopped_as_it_is_written) -> None:
    """`fastmdx resume` exited 1 for it, beside "Batch stopped"."""
    import signal

    from fastmdxplora.simulation.resume import resume_study

    stopped_as_it_is_written(signal.SIGTERM, "page")
    study(sweep={"simulation.temperature_K": [300, 310, 320]})
    sent = stopped_as_it_is_written(signal.SIGTERM, "page")
    answer = resume_study(study.root)
    assert sent
    assert [run["status"] for run in answer["runs"]] == ["ok", "ok", "skipped"]
    assert answer.get("stopped") is True
    answer = resume_study(study.root)
    assert answer["ok"] and not answer.get("stopped"), answer


@pytest.mark.parametrize("name", ["SIGTERM", "SIGINT"])
@pytest.mark.parametrize("at", ["page", "bundle"])
def test_a_stop_with_nothing_listening_is_obeyed_once_the_page_is_written(
        study, stopped_as_it_is_written, name, at) -> None:
    import signal

    from fastmdxplora.gui.dashboard_ended import say_how_it_ended

    class Asked(Exception):
        pass

    def obey(number, _frame):
        raise Asked(signal.Signals(number).name)

    study()
    page = study.root / "report" / "dashboard.html"
    page.write_text(page.read_text(encoding="utf-8").replace("Completed", "Running"),
                    encoding="utf-8")
    signal.signal(getattr(signal, name), obey)
    assert stopped_as_it_is_written(getattr(signal, name), at) == []
    with pytest.raises(Asked, match=name):
        say_how_it_ended(study.root)
    assert signal.getsignal(getattr(signal, name)) is obey
    [said] = _pages(study.root)
    assert not GOING.search(said), GOING.search(said)


def test_a_second_stop_is_obeyed_at_once() -> None:
    import signal

    from fastmdxplora.simulation.runner import writing_how_it_ended

    before = signal.getsignal(signal.SIGINT)
    done = []
    with pytest.raises(KeyboardInterrupt):
        with writing_how_it_ended(), writing_how_it_ended():
            signal.raise_signal(signal.SIGINT)
            done.append("first")
            signal.raise_signal(signal.SIGINT)
            done.append("second")
    assert done == ["first"]
    assert signal.getsignal(signal.SIGINT) is before


def test_a_bundle_killed_as_it_is_refreshed_is_the_one_before(study, monkeypatch) -> None:
    """Killed, nothing puts it back: whatever the process was writing, the
    bundle in the study's folder is whole at every moment."""
    from fastmdxplora.report.bundle import refresh_bundle

    study()
    path = study.root / "report" / "project_bundle.zip"
    before = path.read_bytes()
    for name in ("resolved_config.yml", "manifest.json"):
        record = study.root / name
        record.write_text(record.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    put, seen = bundled._put, []

    def looked_at(archive, *given):
        put(archive, *given)
        archive.fp.flush()
        seen.append(path.read_bytes() == before)

    monkeypatch.setattr(bundled, "_put", looked_at)
    refresh_bundle(study.root)
    assert seen and all(seen)
    assert not list(path.parent.glob("project_bundle.zip.*"))


def test_a_bundle_with_no_room_for_a_copy_is_refreshed_in_place(study, monkeypatch) -> None:
    """And nothing is written through a link left where the copy would be."""
    from fastmdxplora.report import bundle

    study()
    path = study.root / "report" / "project_bundle.zip"
    theirs = study.root.parent / "theirs.txt"
    theirs.write_text("theirs", encoding="utf-8")
    for name in ("project_bundle.zip.tmp", "project_bundle.zip.part"):
        path.with_name(name).symlink_to(theirs)
    record = study.root / "manifest.json"
    for full in (False, True):
        record.write_text(record.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        if full:
            refresh = bundle._refresh

            def no_room(root, where, refresh=refresh):
                if where != path:
                    raise OSError(28, "No space left on device")
                refresh(root, where)

            monkeypatch.setattr(bundle, "_refresh", no_room)
        bundle.refresh_bundle(study.root)
        with zipfile.ZipFile(path) as made:
            assert made.read("manifest.json") == as_bundled(study.root, "manifest.json")
        assert not path.is_symlink()
        assert theirs.read_text(encoding="utf-8") == "theirs"


@pytest.mark.parametrize("before", [True, False])
def test_a_stop_beside_the_writing_of_the_page_is_not_the_run_s(study, monkeypatch, before) -> None:
    """Just before it, as the live record says the end, and just after it."""
    import signal

    from fastmdxplora.gui.telemetry import TelemetryWriter
    from fastmdxplora.orchestrator import FastMDXplora
    from fastmdxplora.utils.presenter import SessionPresenter as Presenter

    sent = []

    def stop():
        if not sent:
            sent.append(1)
            signal.raise_signal(signal.SIGTERM)

    if before:
        write = TelemetryWriter.write_status

        def writes(self, **given):
            if given.get("status") == "completed" and "latest_error" in given:
                stop()
            return write(self, **given)

        monkeypatch.setattr(TelemetryWriter, "write_status", writes)
    else:
        ended = FastMDXplora._write_how_it_ended
        done = Presenter.done
        wrote = []
        monkeypatch.setattr(FastMDXplora, "_write_how_it_ended",
                            lambda self: (ended(self), wrote.append(1))[0])
        monkeypatch.setattr(Presenter, "done", lambda self, **given: (wrote and stop(), done(self, **given))[1])
    runs = study(sweep={"simulation.temperature_K": [300, 310]})
    assert sent
    assert [run.status for run in runs] == ["ok", "skipped"]


@pytest.mark.parametrize("name", ["SIGTERM", "SIGINT"])
@pytest.mark.parametrize("at", ["as its work is done", "as it is said complete", "as it is marked"])
def test_a_stop_as_the_last_phase_ends_leaves_a_whole_study(study, monkeypatch, name, at) -> None:
    """It ended as "stopped before it finished", with no Manifest though the
    last line named it, and its page said "Running"."""
    import signal

    from fastmdxplora.orchestrator import FastMDXplora
    from fastmdxplora.utils.presenter import SessionPresenter

    sent = []

    def stop(phase):
        if phase == "report" and not sent:
            sent.append(phase)
            signal.raise_signal(getattr(signal, name))

    if at == "as its work is done":
        going, provenance = [], FastMDXplora._phase_provenance
        run = FastMDXplora._run_phase
        monkeypatch.setattr(FastMDXplora, "_run_phase",
                            lambda self, phase, given: (going.append(phase), run(self, phase, given))[1])
        monkeypatch.setattr(FastMDXplora, "_phase_provenance",
                            staticmethod(lambda: (stop(going[-1]), provenance())[1]))
    elif at == "as it is said complete":
        ended = SessionPresenter.phase_end
        monkeypatch.setattr(SessionPresenter, "phase_end", lambda self, phase, **given: (
            stop(phase), ended(self, phase, **given))[1])
    else:
        marked = FastMDXplora._mark_dashboard_phase_end
        monkeypatch.setattr(FastMDXplora, "_mark_dashboard_phase_end", staticmethod(
            lambda writer, phase, *given: (stop(phase), marked(writer, phase, *given))[1]))
    [run_] = study()
    assert sent
    assert run_.status == "ok"
    recorded = json.loads((study.root / "manifest.json").read_text(encoding="utf-8"))["phases"]
    assert [(one["name"], one["status"]) for one in recorded] == [
        (one, "ok") for one in ("setup", "simulation", "analysis", "report")]
    [page] = _pages(study.root)
    assert not GOING.search(page), GOING.search(page)


@pytest.mark.parametrize("carried_on", [False, True])
def test_a_study_killed_before_its_manifest_names_every_phase_once_resumed(
        study, carried_on) -> None:
    """Its Manifest listed the analysis and the report alone, and its page
    said that setup and simulation were not run."""
    from fastmdxplora.orchestrator import FastMDXplora

    study()
    root = study.root
    was = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    (root / "manifest.json").unlink()
    (root / "setup" / "system.xml").touch()
    (root / "simulation" / "production.dcd").write_bytes(b"frames")
    if carried_on:
        # Killed in its first piece, which wrote no record; the next one did.
        piece = root / "segment-001" / "simulation"
        piece.mkdir(parents=True)
        (root / "simulation" / "simulation_parameters.json").rename(
            piece / "simulation_parameters.json")
    again = FastMDXplora(system=was["system"], output_dir=str(root),
                         options={"report": {"pdf": False, "slides": False}})
    again.explore(include_phase=["analysis", "report"], force=True)
    recorded = json.loads((root / "manifest.json").read_text(encoding="utf-8"))["phases"]
    assert [(one["name"], one["status"]) for one in recorded] == [
        (one, "ok") for one in ("setup", "simulation", "analysis", "report")]
    # Neither when they ran nor what version ran them is known, or made up,
    # then or when the Manifest is written again.
    again.explore(include_phase=["report"], force=True)
    for one in json.loads((root / "manifest.json").read_text(encoding="utf-8"))["phases"][:2]:
        assert one["started_at"] == "" and "produced_by" not in one, one
        assert "when it ran is not recorded" in one["message"]
    page = (root / "report" / "dashboard.html").read_text(encoding="utf-8")
    assert "not run in this workflow" not in page


def test_a_simulation_never_finished_is_not_said_done(study) -> None:
    from fastmdxplora.orchestrator import FastMDXplora
    from fastmdxplora.report.context import load_phase_context

    study()
    root = study.root
    (root / "manifest.json").unlink()
    (root / "setup" / "system.xml").touch()
    (root / "simulation" / "production.dcd").write_bytes(b"frames")
    (root / "simulation" / "simulation_parameters.json").unlink()
    (root / "simulation" / "simulation.log").touch()
    again = FastMDXplora(system="1UBQ", output_dir=str(root),
                         options={"report": {"pdf": False, "slides": False}})
    again.explore(include_phase=["analysis", "report"], force=True)
    recorded = json.loads((root / "manifest.json").read_text(encoding="utf-8"))["phases"]
    assert [one["name"] for one in recorded] == ["setup", "analysis", "report"]
    # Its frames are this study's all the same, and its page does not say they are not.
    assert load_phase_context(root).simulation_present


@pytest.mark.parametrize("wrong", ["failed", "stopped", "linked", "no system"])
def test_a_phase_that_failed_or_was_stopped_is_not_said_done(study, wrong) -> None:
    """Each writes its record too. Said done, `fastmdx resume` of a study
    stopped in production had nothing to do."""
    from fastmdxplora.orchestrator import _done_and_not_said

    study()
    root = study.root
    (root / "setup" / "system.xml").touch()
    assert [one.name for one in _done_and_not_said(root, set())] == ["setup", "simulation"]
    prepared = root / "setup" / "setup_parameters.json"
    simulated = root / "simulation" / "simulation_parameters.json"

    def noted(path, note, **more):
        record = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**record, "notes": [note], **more}), encoding="utf-8")

    if wrong == "failed":
        noted(prepared, "preparation failed: no parameters for residue 3")
        noted(simulated, "Simulation failed: UnstableRun: NaN", duration_ns_actual=None)
    elif wrong == "stopped":
        noted(prepared, "preparation failed: stopped")
        noted(simulated, "Simulation failed: RunStopped: stopped when asked")
    elif wrong == "linked":
        for name in ("setup", "simulation"):
            (root / name).rename(root.parent / name)
            (root / name).symlink_to(root.parent / name, target_is_directory=True)
    else:
        (root / "setup" / "system.xml").unlink()
        noted(simulated, "", duration_ns_actual=None)
    assert _done_and_not_said(root, set()) == []


def test_a_report_alone_that_failed_is_not_said_stopped(study, monkeypatch) -> None:
    import importlib

    study()
    report = importlib.import_module("fastmdxplora.report.run")
    build = report.build_bundle

    def cut(**given):
        build(**given)
        raise RuntimeError("no room left")

    monkeypatch.setattr(report, "build_bundle", cut)
    from fastmdxplora.orchestrator import FastMDXplora

    FastMDXplora(system=str(study.root.parent / "p.pdb"), output_dir=study.root,
                 options={"report": {"title": "A <study> & its report", "pdf": False, "slides": False}}
                 ).explore(include_phase=["report"], force=True)
    [page] = _pages(study.root)
    words = re.sub(r"[\s|]*\|[\s|]*", "|", re.sub(r"<[^>]+>", "|", page))
    assert "|Failed|" in words
    assert "Stopped" not in words, words[words.index("Stopped") - 200:][:300]
