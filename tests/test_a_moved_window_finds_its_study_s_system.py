"""A study's runs name its shared system, and a window its seed, by the path
the study had. Moved or renamed while a run was stopped, no more of that run
could be simulated: "was simulated from a system prepared elsewhere"."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from fastmdxplora.refusals import MissingResultError
from fastmdxplora.simulation.pipeline import (
    _say_where_the_run_was_begun,
    say_where_the_study_was_begun,
    say_which_systems_a_resume_takes,
    setup_records_of,
    system_digest,
    the_system_a_study_simulated,
    the_system_named_from,
)
from fastmdxplora.simulation.resume import _named_from_the_study, _prepared_for_more
from tests.test_a_real_study_runs_end_to_end import TRI_ALANINE
from tests.test_a_run_given_setup_from_prepares_nothing import _placeholders


def _the_study_s_record(study: Path) -> None:
    study.mkdir(parents=True, exist_ok=True)
    (study / "resolved_config.yml").write_text(
        yaml.safe_dump({"output": str(study)}), encoding="utf-8")


def _a_stopped_window(study: Path, system: str, named: str | None = None) -> None:
    """A study's own system at ``system``, and a run killed with no record of
    what it simulated but its config."""
    setup = study / system
    _placeholders(setup)
    (setup / "setup_parameters.json").write_text("{}", encoding="utf-8")
    run = study / "runs" / "window-00"
    run.mkdir(parents=True)
    _the_study_s_record(study)
    (run / "resolved_config.yml").write_text(yaml.safe_dump(
        {"output": str(run), "simulation": {"setup_from": named or str(setup)}}),
        encoding="utf-8")


@pytest.mark.parametrize("system", ["shared_setup/setup", "seeds/window-00"])
@pytest.mark.parametrize("relative", [False, True])
def test_moved_and_renamed_it_is_found_in_the_study(tmp_path, monkeypatch, system, relative):
    monkeypatch.chdir(tmp_path)
    _a_stopped_window(tmp_path / "here", system,
                      f"here/{system}" if relative else None)
    shutil.move(tmp_path / "here", tmp_path / "there")
    run = tmp_path / "there" / "runs" / "window-00"
    own = (tmp_path / "there" / system).resolve()

    assert the_system_a_study_simulated(run) == own
    assert setup_records_of(run).resolve() == own
    found, refused = _prepared_for_more(run.resolve())
    assert refused is None


@pytest.mark.parametrize("system", ["shared_setup/setup", "seeds/window-00"])
def test_the_study_s_own_goes_before_another_at_the_old_name(tmp_path, caplog, system):
    """The study moved, and a new one made under its old name."""
    _a_stopped_window(tmp_path / "here", system)
    # As a killed run's manifest says where its setup was taken from.
    (tmp_path / "here" / "runs" / "window-00" / "manifest.json").write_text(json.dumps(
        {"phases": [{"name": "setup", "status": "ok",
                     "taken_from": str(tmp_path / "here" / system)}]}), encoding="utf-8")
    (tmp_path / "here" / system / "setup_parameters.json").write_text("{}", encoding="utf-8")
    shutil.move(tmp_path / "here", tmp_path / "there")
    _placeholders(tmp_path / "here" / system)
    (tmp_path / "here" / system / "system.xml").write_text("<another/>", encoding="utf-8")
    run = tmp_path / "there" / "runs" / "window-00"
    own = (tmp_path / "there" / system).resolve()

    with caplog.at_level("WARNING"):
        assert the_system_a_study_simulated(run) == own
    with caplog.at_level("WARNING"):
        the_system_a_study_simulated(run)
    assert caplog.text.count("Taken: the study's own") == 1


def test_the_checkpoint_chooses_the_study_s_own(tmp_path):
    _a_stopped_window(tmp_path / "here", "shared_setup/setup")
    shutil.move(tmp_path / "here", tmp_path / "there")
    _placeholders(tmp_path / "here" / "shared_setup" / "setup")
    (tmp_path / "here" / "shared_setup" / "setup" / "system.xml").write_text(
        "<another/>", encoding="utf-8")
    run = tmp_path / "there" / "runs" / "window-00"
    own = (tmp_path / "there" / "shared_setup" / "setup").resolve()
    (run / "simulation").mkdir()
    (run / "simulation" / "checkpoint.chk.json").write_text(
        json.dumps({"system_digest": system_digest(own)}), encoding="utf-8")

    assert the_system_a_study_simulated(run) == own


def test_the_checkpoint_chooses_it_after_the_record_was_written_again(tmp_path):
    """A report on the window writes its `output:` as where it is now."""
    _a_stopped_window(tmp_path / "here", "shared_setup/setup")
    shutil.move(tmp_path / "here", tmp_path / "there")
    old = tmp_path / "here" / "shared_setup" / "setup"
    _placeholders(old)
    (old / "system.xml").write_text("<another/>", encoding="utf-8")
    (old / "setup_parameters.json").write_text("{}", encoding="utf-8")
    run = tmp_path / "there" / "runs" / "window-00"
    own = (tmp_path / "there" / "shared_setup" / "setup").resolve()
    (own / "setup_parameters.json").write_text("{}", encoding="utf-8")
    (run / "resolved_config.yml").write_text(yaml.safe_dump(
        {"output": str(run), "simulation": {"setup_from": str(old)}}), encoding="utf-8")
    (run / "simulation").mkdir()
    (run / "simulation" / "checkpoint.chk.json").write_text(
        json.dumps({"system_digest": system_digest(own)}), encoding="utf-8")

    assert the_system_a_study_simulated(run) == own
    assert setup_records_of(run).resolve() == own


@pytest.mark.parametrize("spelled", ["{given}", "{given}/", "{tmp}/./other/shared_setup/setup"])
def test_one_the_study_was_given_is_the_one_taken(tmp_path, spelled):
    """Another study's shared system, with one of an earlier run left here."""
    given = tmp_path / "other" / "shared_setup" / "setup"
    _placeholders(given)
    (given / "setup_parameters.json").write_text("{}", encoding="utf-8")
    _a_stopped_window(tmp_path / "here", "shared_setup/setup",
                      spelled.format(given=given, tmp=tmp_path))
    run = tmp_path / "here" / "runs" / "window-00"

    assert the_system_a_study_simulated(run) == given.resolve()
    assert setup_records_of(run).resolve() == given.resolve()


def test_a_system_elsewhere_that_is_gone_is_still_said(tmp_path):
    """One the study was given, not one of its own."""
    _a_stopped_window(tmp_path / "here", "other", str(tmp_path / "gone" / "setup"))
    run = tmp_path / "here" / "runs" / "window-00"

    assert the_system_a_study_simulated(run) is None
    _found, refused = _prepared_for_more(run.resolve())
    assert "prepared elsewhere" in refused["error"]


def test_a_window_killed_as_it_began_is_run_again_from_where_the_study_is(tmp_path):
    """No checkpoint yet: it is run again, by the names in its config."""
    _a_stopped_window(tmp_path / "here", "shared_setup/setup")
    old = tmp_path / "here" / "shared_setup" / "setup"
    shutil.move(tmp_path / "here", tmp_path / "there")

    again = _named_from_the_study(tmp_path / "there" / "runs" / "window-00",
                                  {"setup_from": str(old), "prepared_from": str(old)})

    assert again == {"setup_from": str(tmp_path / "there" / "shared_setup" / "setup")}


def test_a_given_system_that_is_gone_is_not_replaced_by_a_leftover(tmp_path):
    _a_stopped_window(tmp_path / "here", "shared_setup/setup",
                      str(tmp_path / "gone" / "shared_setup" / "setup"))
    block = {"setup_from": str(tmp_path / "gone" / "shared_setup" / "setup")}

    assert _named_from_the_study(tmp_path / "here" / "runs" / "window-00", block) == block


def test_where_the_run_was_begun_outlasts_its_record(tmp_path):
    """A report on the window writes its `output:` as where it is now."""
    _a_stopped_window(tmp_path / "here", "shared_setup/setup")
    begun = tmp_path / "here" / "runs" / "window-00"
    old = tmp_path / "here" / "shared_setup" / "setup"
    _say_where_the_run_was_begun(begun / "simulation", begun, old, old)
    shutil.move(tmp_path / "here", tmp_path / "there")
    _placeholders(old)
    (old / "system.xml").write_text("<another/>", encoding="utf-8")
    run = tmp_path / "there" / "runs" / "window-00"
    (run / "resolved_config.yml").write_text(yaml.safe_dump(
        {"output": str(run), "simulation": {"setup_from": str(old)}}), encoding="utf-8")

    assert the_system_a_study_simulated(run) == (
        tmp_path / "there" / "shared_setup" / "setup").resolve()


def _another(folder: Path) -> None:
    _placeholders(folder)
    (folder / "system.xml").write_text("<another/>", encoding="utf-8")
    (folder / "setup_parameters.json").write_text("{}", encoding="utf-8")


@pytest.mark.parametrize("recorded", [True, False], ids=["with its record", "without"])
def test_a_run_moved_into_another_study_is_not_given_that_study_s_system(tmp_path, recorded):
    _a_stopped_window(tmp_path / "a", "shared_setup/setup")
    given = tmp_path / "a" / "shared_setup" / "setup"
    (given / "setup_parameters.json").write_text("{}", encoding="utf-8")
    begun = tmp_path / "a" / "runs" / "window-00"
    if recorded:
        _say_where_the_run_was_begun(begun / "simulation", begun, given, given)
    _the_study_s_record(tmp_path / "b")
    _another(tmp_path / "b" / "shared_setup" / "setup")
    run = tmp_path / "b" / "runs" / "window-07"
    shutil.copytree(begun, run)
    block = {"setup_from": str(given)}

    if recorded:
        assert the_system_a_study_simulated(run) == given.resolve()
        assert _named_from_the_study(run, block) == block
        assert setup_records_of(run).resolve() == given.resolve()
    else:
        with pytest.raises(MissingResultError, match="different systems"):
            the_system_a_study_simulated(run)
        with pytest.raises(MissingResultError, match="different systems"):
            _named_from_the_study(run, block)
        assert setup_records_of(run) is None


def test_a_run_not_yet_begun_is_given_the_moved_study_s_own(tmp_path, caplog):
    """The study's config names its shared system, and another study was made
    under its old name."""
    old = tmp_path / "here" / "shared_setup" / "setup"
    _the_study_s_record(tmp_path / "here")
    _placeholders(old)
    (tmp_path / "here" / "runs").mkdir()
    shutil.move(tmp_path / "here", tmp_path / "there")
    _another(old)

    with caplog.at_level("WARNING"):
        again = _named_from_the_study(tmp_path / "there", {"setup_from": str(old)})

    assert again == {"setup_from": str((tmp_path / "there" / "shared_setup" / "setup").resolve())}
    assert caplog.text.count("Taken: the study's own") == 1


def test_nothing_is_said_where_the_two_are_the_same(tmp_path, caplog):
    _a_stopped_window(tmp_path / "here", "shared_setup/setup")
    shutil.copytree(tmp_path / "here", tmp_path / "copy")
    _the_study_s_record(tmp_path / "copy")

    with caplog.at_level("WARNING"):
        the_system_a_study_simulated(tmp_path / "copy" / "runs" / "window-00")

    assert "Taken" not in caplog.text


def test_a_study_reached_through_a_link_is_known(tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    old = tmp_path / "link" / "here" / "shared_setup" / "setup"
    _a_stopped_window(tmp_path / "link" / "here", "shared_setup/setup")
    begun = tmp_path / "link" / "here" / "runs" / "window-00"
    _say_where_the_run_was_begun(begun / "simulation", begun, old, old)
    shutil.move(tmp_path / "real" / "here", tmp_path / "real" / "there")
    run = tmp_path / "link" / "there" / "runs" / "window-00"

    assert _named_from_the_study(run, {"setup_from": str(old)}) == {
        "setup_from": str((tmp_path / "real" / "there" / "shared_setup" / "setup").resolve())}


@pytest.mark.slow
def test_the_record_is_written_as_the_run_begins(tmp_path, monkeypatch):
    """By the simulation itself, with the digest of the system it was given."""
    pytest.importorskip("openmm")
    pytest.importorskip("pdbfixer")
    from fastmdxplora import FastMDXplora

    structure = tmp_path / "tri.pdb"
    structure.write_text(TRI_ALANINE, encoding="utf-8")
    monkeypatch.setenv("OPENMM_CPU_THREADS", "1")
    FastMDXplora(system=str(structure), output_dir=tmp_path / "prepared").explore(
        include_phase=["setup"])
    given = tmp_path / "prepared" / "setup"

    FastMDXplora(system=str(structure), output_dir=tmp_path / "run", options={"simulation": {
        "setup_from": str(given), "nvt_steps": 20, "npt_steps": 20, "production_steps": 20,
        "minimize_max_iterations": 100, "platform": "CPU",
        "trajectory_interval_steps": 10}}).explore(include_phase=["simulation"])

    record = json.loads((tmp_path / "run" / "simulation" / "begun_in.json").read_text())
    assert record == {"run": str(tmp_path / "run"), "setup_from": str(given),
                      "system_digest": system_digest(given)}


def _a_sweep_never_begun(tmp_path, *, output: str, setup_from: str) -> tuple[Path, str]:
    """A study killed before its first run, moved, another made under its old
    name. Recorded paths are absolute or relative as asked."""
    here = tmp_path / "from"
    old = here / "S" / "shared_setup" / "setup"
    _placeholders(old)
    (here / "S" / "runs").mkdir()
    (here / "S" / "resolved_config.yml").write_text(yaml.safe_dump(
        {"output": "S" if output == "relative" else str(here / "S")}), encoding="utf-8")
    shutil.move(here / "S", here / "M")
    _another(old)
    named = "S/shared_setup/setup" if setup_from == "relative" else str(old)
    return here / "M", named


@pytest.mark.parametrize("output", ["relative", "absolute"])
@pytest.mark.parametrize("setup_from", ["relative", "absolute"])
def test_where_the_resume_is_run_does_not_say_which_system(
        tmp_path, monkeypatch, output, setup_from):
    moved, named = _a_sweep_never_begun(tmp_path, output=output, setup_from=setup_from)
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")

    again = _named_from_the_study(moved, {"setup_from": named})

    assert again == {"setup_from": str((moved / "shared_setup" / "setup").resolve())}


def test_a_study_named_by_its_folder_is_its_own(tmp_path):
    moved, named = _a_sweep_never_begun(tmp_path, output="absolute", setup_from="absolute")

    again = _named_from_the_study(moved, {"setup_from": str(Path(named).parent.parent)})

    assert again == {"setup_from": str((moved / "shared_setup" / "setup").resolve())}


def test_a_moved_study_whose_config_was_written_again_is_still_known(tmp_path):
    """A resume writes `output:` as the folder is now, before every run has
    been run again."""
    moved, named = _a_sweep_never_begun(tmp_path, output="absolute", setup_from="absolute")
    say_where_the_study_was_begun(moved, anew=False)
    (moved / "resolved_config.yml").write_text(
        yaml.safe_dump({"output": str(moved)}), encoding="utf-8")
    run = moved / "runs" / "one"
    run.mkdir()
    (run / "resolved_config.yml").write_text(yaml.safe_dump(
        {"output": str(Path(named).parents[2] / "runs" / "one"),
         "simulation": {"setup_from": named}}), encoding="utf-8")
    say_where_the_study_was_begun(moved, anew=False)  # once: not said again

    assert the_system_named_from(run, named) == (moved / "shared_setup" / "setup").resolve()


def test_a_study_written_over_a_folder_does_not_keep_where_the_last_was_begun(tmp_path):
    say_where_the_study_was_begun(tmp_path / "S", anew=True)
    shutil.move(tmp_path / "S", tmp_path / "M")

    say_where_the_study_was_begun(tmp_path / "M", anew=True)

    assert json.loads((tmp_path / "M" / "begun_in.json").read_text())["run"] == str(tmp_path / "M")


def test_a_report_of_the_moved_study_does_not_hand_its_root_to_the_new_one(tmp_path):
    """The config then says `output:` as the folder is now; the record does
    not."""
    moved, named = _a_sweep_never_begun(tmp_path, output="absolute", setup_from="absolute")
    say_where_the_study_was_begun(moved, anew=False)
    (moved / "resolved_config.yml").write_text(
        yaml.safe_dump({"output": str(moved)}), encoding="utf-8")

    again = _named_from_the_study(moved, {"setup_from": named})

    assert again == {"setup_from": str((moved / "shared_setup" / "setup").resolve())}


def test_a_study_saved_in_a_folder_called_runs_is_not_taken_for_a_run(tmp_path):
    (tmp_path / "runs").mkdir()
    old = tmp_path / "runs" / "S" / "shared_setup" / "setup"
    _placeholders(old)
    (tmp_path / "runs" / "S" / "runs").mkdir()
    _the_study_s_record(tmp_path / "runs" / "S")
    moved = tmp_path / "runs" / "M"
    shutil.move(tmp_path / "runs" / "S", moved)
    _another(old)

    again = _named_from_the_study(moved, {"setup_from": str(old)})

    assert again == {"setup_from": str((moved / "shared_setup" / "setup").resolve())}


def test_the_resume_of_the_study_says_what_its_runs_take_and_once(tmp_path, caplog):
    """A study that prepared its own system names it in its runs' configs
    alone."""
    old = tmp_path / "here" / "shared_setup" / "setup"
    _placeholders(old)
    for name in ("window-00", "window-01"):
        run = tmp_path / "here" / "runs" / name
        run.mkdir(parents=True)
        (run / "resolved_config.yml").write_text(yaml.safe_dump(
            {"output": str(run), "simulation": {"setup_from": str(old)}}), encoding="utf-8")
    _the_study_s_record(tmp_path / "here")
    shutil.move(tmp_path / "here", tmp_path / "there")
    _another(old)

    with caplog.at_level("WARNING"):
        say_which_systems_a_resume_takes(tmp_path / "there")

    assert caplog.text.count("Taken: the study's own") == 1


@pytest.mark.parametrize("content", [b"\xff\xfe", b"when: 2026-13-45\n"],
                         ids=["not text", "no such date"])
def test_one_run_s_unreadable_config_does_not_stop_the_study_s_resume(tmp_path, content):
    """Its own resume says what is wrong with it."""
    moved, named = _a_sweep_never_begun(tmp_path, output="absolute", setup_from="absolute")
    (moved / "runs" / "one").mkdir()
    (moved / "runs" / "one" / "resolved_config.yml").write_bytes(content)

    say_which_systems_a_resume_takes(moved)
    again = _named_from_the_study(moved, {"setup_from": named})

    assert again == {"setup_from": str((moved / "shared_setup" / "setup").resolve())}
