"""A study opened from a share holds no checkpoint, and says so."""

from __future__ import annotations

import pytest

from fastmdxplora.simulation.resume import continuation_of, extension_of

CONFIG = "systems: [{system: pep.pdb}]\nsimulation: {production_steps: 500}\n"


def _study(folder):
    (folder / "simulation").mkdir(parents=True)
    (folder / "resolved_config.yml").write_text(CONFIG, encoding="utf-8")
    (folder / "simulation" / "simulation_parameters.json").write_text(
        '{"duration_ns_actual": 0.001}', encoding="utf-8")
    return folder


@pytest.mark.parametrize("where", ["study", "study/runs/one"])
def test_a_share_is_said_to_have_left_the_checkpoint_out(tmp_path, where):
    run = _study(tmp_path / where)
    (tmp_path / "study" / "shared_from.json").write_text("{}", encoding="utf-8")
    refusal = extension_of(run, more_ns=0.001).refusal
    assert "opened from a share" in refusal and "--share-all" in refusal


def test_a_study_of_one_s_own_is_not_called_a_share(tmp_path):
    run = _study(tmp_path / "study")
    assert "may not have reached it" in extension_of(run, more_ns=0.001).refusal


def test_a_run_killed_in_an_opened_folder_is_not_blamed_on_the_share(tmp_path):
    # Frames, and no record of an end: it was killed before a checkpoint.
    run = _study(tmp_path / "study")
    (run / "simulation" / "simulation_parameters.json").unlink()
    (run / "simulation" / "production.dcd").write_bytes(b"frames")
    (run / "shared_from.json").write_text("{}", encoding="utf-8")
    assert "may not have reached it" in extension_of(run, more_ns=0.001).refusal


def test_a_share_of_an_extended_study_is_said_too(tmp_path):
    # Its pieces' own frames are left out, their records kept.
    root = _study(tmp_path / "study")
    _study(root / "segment-001")
    (root / "shared_from.json").write_text("{}", encoding="utf-8")
    refusal = continuation_of(root, more_ns=0.001, from_segment=root / "segment-001").refusal
    assert refusal.startswith("segment-001 ") and "--share-all" in refusal


def test_a_run_that_failed_in_an_opened_folder_is_not_blamed_on_the_share(tmp_path):
    run = _study(tmp_path / "study")
    (run / "simulation" / "simulation_parameters.json").write_text(
        '{"duration_ns_actual": null}', encoding="utf-8")
    (run / "shared_from.json").write_text("{}", encoding="utf-8")
    assert "may not have reached it" in extension_of(run, more_ns=0.001).refusal
