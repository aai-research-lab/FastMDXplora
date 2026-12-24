"""`fastmdx explore --dry-run` with `simulation.resume_from` naming a study.

It was put to a new study's checks: refused, exit 2, for having no `systems:`
list where the same config ran with exit 0; with one, only its banner said.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest
import yaml

from fastmdxplora.simulation.extending import extend_as_configured, extension_as_configured_said
from tests.test_a_study_is_extended_in_place import _study

cli = importlib.import_module("fastmdxplora.cli.main")


def _tree(root: Path) -> list[str]:
    return sorted(str(path.relative_to(root)) for path in root.rglob("*"))


def _dry(tmp_path: Path, simulation: dict, **more) -> int:
    config = tmp_path / "cont.yml"
    config.write_text(yaml.safe_dump({"simulation": simulation, **more}), encoding="utf-8")
    return cli.main(["explore", "-c", str(config), "--dry-run"])


@pytest.mark.parametrize("more", [{}, {"systems": [{"system": "1L2Y"}]}])
def test_it_says_what_the_run_would_add_and_writes_nothing(tmp_path, capsys, more) -> None:
    root = _study()
    before = _tree(root)
    assert _dry(tmp_path, {"resume_from": str(root), "extra_ns": 0.2}, **more) == 0
    said = capsys.readouterr().out
    assert (f"Would extend {root.name} by 200 ps, to 700 ps of production in all "
            "(500 ps is there), as segment-001 inside it") in said, said
    assert _tree(root) == before


def test_it_is_refused_as_the_run_is(tmp_path, capsys) -> None:
    from fastmdxplora.simulation.resume import extend_study

    root = _study()
    asked = {"resume_from": str(root), "duration_ns": 0.4}
    assert _dry(tmp_path, asked) == 1
    said = capsys.readouterr().err
    run = extend_study(root, total_ns=0.4)
    assert run["ok"] is False and run["error"] in said, said
    assert "at or past the 0.400 ns asked for" in said
    # The study's own config with a length added holds its total still.
    assert _dry(tmp_path, {**asked, "duration_ns": 0.5, "extra_ns": 0.2}) == 0
    assert "by 200 ps, to 700 ps" in capsys.readouterr().out


def test_a_piece_the_run_sets_aside_is_said_and_left_in_place(tmp_path, capsys) -> None:
    root = _study()
    piece = root / "segment-001" / "simulation"
    piece.mkdir(parents=True)
    (piece / "production.dcd").write_bytes(b"frames")
    before = _tree(root)
    assert _dry(tmp_path, {"resume_from": str(root), "extra_ns": 0.2}) == 0
    said = capsys.readouterr().out
    assert "as segment-001 inside it" in said and "Would set segment-001 aside" in said, said
    assert _tree(root) == before


def test_a_folder_after_a_gap_and_a_piece_still_running_are_judged_as_the_run_does(
        monkeypatch) -> None:
    from fastmdxplora.simulation import resume

    root = _study()
    piece = root / "segment-002" / "simulation"
    piece.mkdir(parents=True)
    (piece / "production.dcd").write_bytes(b"frames")
    # The gap itself is refused, by the run too.
    gap = {"simulation": {"resume_from": str(root), "extra_ns": 0.2}}
    possible, said = extension_as_configured_said(root, gap)
    assert not possible and "segment-001 is not in" in said
    assert extend_as_configured(root, gap)["error"] == said
    monkeypatch.setattr(resume, "_a_segment_gone", lambda root: None)
    config = {"simulation": {"resume_from": str(root), "extra_ns": 0.2}}
    possible, said = extension_as_configured_said(root, config)
    assert possible, said
    assert "as segment-001 inside it" in said and "Would set segment-002 aside" in said, said
    # Not set aside while it runs, so refused as the run is.
    monkeypatch.setattr(resume, "_still_running",
                        lambda folder: Path(folder).name == "segment-002")
    possible, said = extension_as_configured_said(root, config)
    assert not possible and "segment-002 has no checkpoint" in said, said


def test_what_the_run_does_not_take_of_the_config_is_named(tmp_path, capsys) -> None:
    """What is the study's own is not named, what an extension does not use
    is, and a setting the study does not have is refused."""
    root = _study()
    asked = {"resume_from": str(root), "extra_ns": 0.2, "minimize": False, "nvt_steps": 0}
    # The study's own config with these added asks for nothing else.
    assert _dry(tmp_path, {**asked, "timestep_fs": 2.0}, systems=[{"system": "1L2Y"}],
                setup={"solvent_padding_nm": 1.2}, analysis={"include": ["rmsd"]}) == 0
    assert "not used" not in capsys.readouterr().out
    assert _dry(tmp_path, asked, output="elsewhere", budget_hours=2) == 0
    said = capsys.readouterr().out
    assert said.rstrip().endswith("carried on as it was made: budget_hours, output."), said
    assert _dry(tmp_path, {**asked, "temperature_K": 310}, setup={"ph": 6.5},
                systems=[{"system": "1UBQ"}]) == 1
    said = capsys.readouterr().err
    assert all(f"`{name}" in said for name in (
        "setup.ph: 6.5", "simulation.temperature_K: 310", "systems: 1UBQ")), said


MADE = {"systems": [{"system": "p.pdb"}],
        "setup": {"ph": 7.0, "constraints": "HBonds"},
        "simulation": {"duration_ns": 0.5, "nvt_steps": 50000, "npt_steps": 50000,
                       "timestep_fs": 2.0, "pressure_bar": 1.01325},
        "analysis": {"include": ["rmsd", "rg"]}}


def _recorded(tmp_path: Path) -> Path:
    """A study whose record is the one a run writes: every setting it used,
    and the check of its images added to the analyses asked for."""
    from fastmdxplora import FastMDXplora

    root = _study()
    (tmp_path / "p.pdb").write_text("END\n", encoding="utf-8")
    made = FastMDXplora(system=str(tmp_path / "p.pdb"), output_dir=str(root),
                        options={name: dict(MADE[name]) for name in
                                 ("setup", "simulation", "analysis")})
    made.options["analysis"]["include"] = ["image_check", "rmsd", "rg"]
    made._write_resolved_config()
    record = yaml.safe_load((root / "resolved_config.yml").read_text(encoding="utf-8"))
    assert len(record["simulation"]) > 30, record
    return root


@pytest.mark.parametrize("changed, named", [
    ({}, ""),
    ({"systems": [{"system": "./p.pdb"}]}, ""),
    ({"setup": {"constraints": "hbonds", "ph": 7}}, ""),
    ({"simulation": {"nvt_duration_ns": 0.1, "npt_duration_ns": 0.1, "pressure_atm": 1}}, ""),
    ({"analysis": {"include": ["rg", "rmsd"]}}, ""),
    ({"analysis": {"exclude": ["rmsd"]}}, "analysis.exclude"),
    ({"analysis": {"exclude": ["dimred"]}}, ""),
    ({"simulation": {"pressure_atm": 2}}, "simulation.pressure_atm: 2"),
    ({"simulation": {"nvt_duration_ns": 0.2}}, "simulation.nvt_duration_ns: 0.2"),
    ({"analysis": {"include": ["sasa"]}}, "analysis.include"),
    ({"systems": [{"system": "q.pdb"}]}, "systems: q.pdb"),
    ({"systems": [{"system": "p.pdb", "simulation": {"temperature_K": 310}}]},
     "simulation.temperature_K: 310"),
    ({"include_phase": ["setup", "simulation"]}, "include_phase"),
])
def test_only_what_the_study_was_not_made_with_is_named(
        tmp_path, monkeypatch, changed, named) -> None:
    """Judged against the record a run writes, which holds each value as it
    was settled: the study's own config was said not to be used."""
    monkeypatch.chdir(tmp_path)
    root = _recorded(tmp_path)
    config = {**MADE, **changed, "simulation": {
        **{name: value for name, value in MADE["simulation"].items() if name != "duration_ns"},
        **changed.get("simulation", {}), "resume_from": str(root), "extra_ns": 0.2}}
    if "simulation" in changed:
        for name in ("nvt_steps", "npt_steps", "pressure_bar"):
            del config["simulation"][name]
    possible, said = extension_as_configured_said(root, config)
    if ":" in named:
        # Of the physics: refused, and nothing else is.
        assert not possible and said.count(" (the study has ") == 1 and f"`{named}`" in said, said
        return
    assert possible, said
    if named:
        assert said.endswith(f"as it was made: {named}."), said
    else:
        assert "not used" not in said, said


def test_the_record_itself_carried_on_names_nothing(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    root = _recorded(tmp_path)
    record = yaml.safe_load((root / "resolved_config.yml").read_text(encoding="utf-8"))
    record["simulation"].update(resume_from=str(root), extra_ns=0.2, duration_ns=None)
    (tmp_path / "again.yml").write_text(yaml.safe_dump(record), encoding="utf-8")
    assert cli.main(["explore", "-c", str(tmp_path / "again.yml"), "--dry-run"]) == 0
    assert "not used" not in capsys.readouterr().out


@pytest.mark.parametrize("asked", [{"extra_ns": 0.00002}, {"extra_ns": float("inf")},
                                   {"extra_ns": float("nan")}, {"duration_ns": float("inf")},
                                   {"duration_ns": 0.50002}])
def test_a_length_that_holds_no_frame_is_refused_before_anything_runs(
        monkeypatch, asked) -> None:
    """The dry run passed it, and the run failed once it had begun."""
    from fastmdxplora.simulation.resume import extend_study

    # The study's frames are no trajectory, which is asked first.
    monkeypatch.setattr("fastmdxplora.analysis.joining.frames_missing", lambda *_: None)
    root = _study()
    sidecar = root / "simulation" / "checkpoint.chk.json"
    sidecar.write_text(json.dumps({**json.loads(sidecar.read_text(encoding="utf-8")),
                                   "trajectory_interval_steps": 1000}), encoding="utf-8")
    before = _tree(root)
    config = {"simulation": {"resume_from": str(root), **asked}}
    possible, would = extension_as_configured_said(root, config)
    assert not possible
    assert "10 steps, less than the 1,000 between" in would or "finite" in would, would
    run = extend_as_configured(root, config)
    assert run["ok"] is False and run["error"] == would
    # And from Python, where no config is read.
    run = extend_study(root, total_ns=asked.get("duration_ns"), more_ns=asked.get("extra_ns"))
    assert run["ok"] is False
    assert run["error"] == would or "no length to run" in run["error"]
    assert [one for one in _tree(root) if one not in before and "segment" in one] == []


def test_the_rest_of_a_plan_with_no_frame_in_it_is_refused_as_the_dry_run_says(
        monkeypatch) -> None:
    """With no length given, a study stopped 10 steps short of its end: the
    dry run said it would extend it, and the run failed after simulating."""
    from fastmdxplora.simulation import resume

    root = _study(done_steps=249_000)
    monkeypatch.setattr("fastmdxplora.analysis.joining.frames_missing", lambda *_: None)
    sidecar = root / "simulation" / "checkpoint.chk.json"
    written = json.loads(sidecar.read_text(encoding="utf-8"))
    asked = []
    monkeypatch.setattr(resume, "extend_study", lambda *_, **given: asked.append(given) or {
        "ok": True})
    config = {"simulation": {"resume_from": str(root)}}
    for interval, holds in ((1000, True), (3000, False)):
        sidecar.write_text(json.dumps({**written, "trajectory_interval_steps": interval}),
                           encoding="utf-8")
        possible, said = extension_as_configured_said(root, config)
        assert possible is holds, said
        answer = extend_as_configured(root, config)
        assert answer["ok"] is holds
        if not holds:
            assert "What is left of the study's plan is 1,000 steps, less than the 3,000" in said
            assert answer["error"] == said
    assert len(asked) == 1


@pytest.mark.parametrize("interval", [-5, "abc"])
def test_a_checkpoint_interval_the_run_refuses_is_refused_by_the_dry_run(tmp_path, interval):
    """It passed, and the run was refused, leaving a `segment-001.yml`."""
    root = _study()
    before = _tree(root)
    config = {"simulation": {"resume_from": str(root), "extra_ns": 0.2,
                             "checkpoint_interval_steps": interval}}
    possible, said = extension_as_configured_said(root, config)
    assert not possible and "checkpoint_interval_steps" in said
    assert extend_as_configured(root, config)["error"] == said
    assert _tree(root) == before


def test_what_setup_grew_is_the_study_s_as_asked_and_as_made(tmp_path) -> None:
    """0.5 nm asked and 1.5556 built: the study's own config was said to ask
    for something else."""
    root = _study()
    file = root / "resolved_config.yml"
    record = yaml.safe_load(file.read_text(encoding="utf-8"))
    record["setup"] = {**record.get("setup", {}), "solvent_padding_nm": 1.5556}
    file.write_text(yaml.safe_dump(record), encoding="utf-8")
    (root / "setup").mkdir(exist_ok=True)
    (root / "setup" / "setup_parameters.json").write_text(json.dumps({
        "parameters": {"solvent_padding_nm": 0.5}, "resolved": {"solvent_padding_nm": 1.5556}}),
        encoding="utf-8")
    config = {"simulation": {"resume_from": str(root), "extra_ns": 0.2}}
    for padding, possible in ((0.5, True), (1.5556, True), (2.0, False)):
        config["setup"] = {"solvent_padding_nm": padding}
        assert extension_as_configured_said(root, config)[0] is possible, padding


def test_a_study_that_is_running_is_refused_as_the_run_refuses_it(monkeypatch) -> None:
    from fastmdxplora.simulation import resume

    root = _study()
    monkeypatch.setattr(resume, "_still_running",
                        lambda folder: Path(folder).samefile(root))
    config = {"simulation": {"resume_from": str(root), "extra_ns": 0.2}}
    possible, said = extension_as_configured_said(root, config)
    assert not possible and said == extend_as_configured(root, config)["error"]


def test_from_python_it_says_the_same() -> None:
    from fastmdxplora import FastMDXplora

    root = _study()
    config = {"simulation": {"resume_from": str(root), "extra_ns": 0.2}}
    result, = FastMDXplora(config_data=config).explore(dry_run=True)
    assert result.status == "planned" and "by 200 ps, to 700 ps" in result.message
