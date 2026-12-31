"""A study's runs name its shared system, and a window its seed, by the path
the study had. Moved or renamed while a run was stopped, no more of that run
could be simulated: "was simulated from a system prepared elsewhere"."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from fastmdxplora.simulation.pipeline import setup_records_of, the_system_a_study_simulated
from fastmdxplora.simulation.resume import _prepared_for_more
from tests.test_a_run_given_setup_from_prepares_nothing import _placeholders


def _a_stopped_window(study: Path, system: str, named: str | None = None) -> None:
    """A study's own system at ``system``, and a run killed with no record of
    what it simulated but its config."""
    setup = study / system
    _placeholders(setup)
    (setup / "setup_parameters.json").write_text("{}", encoding="utf-8")
    run = study / "runs" / "window-00"
    run.mkdir(parents=True)
    (run / "resolved_config.yml").write_text(yaml.safe_dump(
        {"simulation": {"setup_from": named or str(setup)}}), encoding="utf-8")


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


def test_a_system_still_where_it_was_named_is_the_one_taken(tmp_path):
    _a_stopped_window(tmp_path / "here", "shared_setup/setup")
    shutil.copytree(tmp_path / "here", tmp_path / "copy")

    assert the_system_a_study_simulated(tmp_path / "copy" / "runs" / "window-00") == (
        tmp_path / "here" / "shared_setup" / "setup").resolve()


def test_a_system_elsewhere_that_is_gone_is_still_said(tmp_path):
    """One the study was given, not one of its own."""
    _a_stopped_window(tmp_path / "here", "other", str(tmp_path / "gone" / "setup"))
    run = tmp_path / "here" / "runs" / "window-00"

    assert the_system_a_study_simulated(run) is None
    _found, refused = _prepared_for_more(run.resolve())
    assert "prepared elsewhere" in refused["error"]
