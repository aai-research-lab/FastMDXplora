"""A trajectory of one's own: what it needs is asked for, and can be given.

Design & Review, 12-24, rows 13 and 14: `analyze --trajectory my.dcd -s my.pdb`
ended in "Topology file not found: .../simulation/topology.pdb. Fix: Take the
step the refusal names", and no step was; and the warning after it asked for
`saving_interval_ps`, which no flag or setting took.
"""

import json
import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_report_wiring import _make_traj_files  # noqa: E402

from fastmdxplora.cli.main import main  # noqa: E402

md = pytest.importorskip("mdtraj")


@pytest.fixture
def own(tmp_path, monkeypatch):
    """my.dcd and first-frame.pdb, 24 frames, in the folder worked in."""
    made = _make_traj_files(tmp_path / "made", n_frames=24) / "simulation"
    (tmp_path / "my.dcd").write_bytes((made / "production.dcd").read_bytes())
    (tmp_path / "first-frame.pdb").write_bytes((made / "topology.pdb").read_bytes())
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _analyse(*more: str) -> int:
    return main(["analyze", "--output", "out", "--analyses", "rg", *more])


def _loaded(root: Path) -> dict:
    return json.loads((root / "out" / "analysis" / "analysis_manifest.json").read_text())


def test_no_topology_names_the_one_to_give(own, capsys) -> None:
    assert _analyse("--trajectory", "my.dcd", "-s", "first-frame.pdb") != 0
    said = capsys.readouterr()
    said = " ".join((said.out + said.err).split())
    assert "my.dcd holds coordinates and no atom names" in said
    assert "Give --topology (`analysis.topology`)" in said
    assert "simulation/topology.pdb" not in said


def test_the_pdb_file_of_the_same_name_is_read(own) -> None:
    (own / "first-frame.pdb").rename(own / "my.pdb")
    assert _analyse("--trajectory", "my.dcd", "-s", "my.pdb") == 0


def test_a_file_that_names_its_atoms_needs_no_topology(own) -> None:
    traj = md.load("my.dcd", top="first-frame.pdb")
    traj.time = [5.0 * (k + 1) for k in range(24)]
    traj.save_hdf5("my.h5") if _has_tables() else traj.save_pdb("my.pdb")
    name = "my.h5" if _has_tables() else "my.pdb"
    assert _analyse("--trajectory", name, "-s", "first-frame.pdb") == 0


def _has_tables() -> bool:
    try:
        import tables  # noqa: F401
    except ImportError:
        return False
    return True


GIVEN = ("--trajectory", "my.dcd", "--topology", "first-frame.pdb", "-s", "first-frame.pdb")


def test_the_time_between_frames_is_given_as_the_warning_says(own, capsys) -> None:
    import numpy as np

    assert _analyse(*GIVEN) == 0
    said = capsys.readouterr()
    warned = " ".join((said.out + said.err).split())
    assert "Give --saving-interval-ps (`analysis.saving_interval_ps`)" in warned

    assert _analyse(*GIVEN, "--saving-interval-ps", "50", "--force-overwrite") == 0
    said = capsys.readouterr()
    assert "No saving interval" not in said.out + said.err
    assert _loaded(own)["load_kwargs"]["saving_interval_ps"] == 50.0

    from fastmdxplora.analysis.loading import load_trajectory

    traj = load_trajectory("my.dcd", "first-frame.pdb", saving_interval_ps=50.0, stride=2)
    assert np.allclose(traj.time[:3], [50.0, 150.0, 250.0])


@pytest.mark.parametrize("value", ["0", "-5"])
def test_an_interval_is_above_0(own, value) -> None:
    assert _analyse(*GIVEN, f"--saving-interval-ps={value}") != 0


def test_a_file_s_own_clock_is_not_overruled(own, capsys) -> None:
    traj = md.load("my.dcd", top="first-frame.pdb")
    traj.time = [5.0 * (k + 1) for k in range(24)]
    traj.save_xtc("my.xtc")
    given = ("--trajectory", "my.xtc", *GIVEN[2:])
    assert _analyse(*given, "--saving-interval-ps", "5", "--stride", "3") == 0
    assert _analyse(*given, "--saving-interval-ps", "50", "--force-overwrite") != 0
    said = capsys.readouterr()
    assert "itself gives 5 ps between frames" in " ".join((said.out + said.err).split())


def test_a_study_s_own_record_is_used_and_said(own, caplog) -> None:
    from fastmdxplora.analysis.analyze import _interval_to_read_with

    study = own / "made"
    trajectory = study / "simulation" / "production.dcd"
    (study / "simulation" / "simulation_parameters.json").write_text(json.dumps(
        {"parameters": {"trajectory_interval_steps": 5000, "timestep_fs": 2.0}}))
    with caplog.at_level(logging.WARNING):
        assert _interval_to_read_with(study, trajectory, trajectory, 10.0) == (10.0, False)
        assert not caplog.records
        assert _interval_to_read_with(study, trajectory, trajectory, 50.0) == (10.0, False)
    assert "The run that wrote these frames has one every 10 ps in its record" in caplog.text
    inside = study / "theirs.dcd"
    inside.write_bytes((own / "my.dcd").read_bytes())
    assert _interval_to_read_with(study, inside, trajectory, 50.0) == (50.0, True)
    assert _interval_to_read_with(study, inside, trajectory, None) == (None, False)
    # Another's file is never read at this study's interval; another study's, at its own.
    assert _interval_to_read_with(study, own / "my.dcd", trajectory, 50.0) == (50.0, True)
    assert _interval_to_read_with(study, own / "my.dcd", trajectory, None) == (None, False)
    new = own / "new"
    assert _interval_to_read_with(
        new, trajectory, new / "simulation" / "production.dcd", None) == (10.0, False)


def test_a_run_whose_integrator_chose_its_step_is_given_no_clock(own, caplog) -> None:
    from fastmdxplora.analysis.analyze import _interval_to_read_with

    study = own / "made"
    trajectory = study / "simulation" / "production.dcd"
    (study / "simulation" / "simulation_parameters.json").write_text(json.dumps(
        {"parameters": {"integrator": "variable_langevin", "trajectory_interval_steps": 5000,
                        "timestep_fs": 2.0}}))
    with caplog.at_level(logging.WARNING):
        assert _interval_to_read_with(study, trajectory, trajectory, 5.0) == (None, False)
    assert "chose its own step" in caplog.text


def test_a_file_with_a_gap_is_read_by_its_step(own) -> None:
    traj = md.load("my.dcd", top="first-frame.pdb")
    traj.time = [10.0 * k + (5000.0 if k > 4 else 0.0) for k in range(24)]
    traj.save_xtc("gap.xtc")
    assert _analyse("--trajectory", "gap.xtc", *GIVEN[2:], "--saving-interval-ps", "10") == 0


def test_a_refusal_comes_before_what_is_there_is_cleared(own) -> None:
    traj = md.load("my.dcd", top="first-frame.pdb")
    traj.time = [5.0 * (k + 1) for k in range(24)]
    traj.save_xtc("my.xtc")
    assert _analyse(*GIVEN) == 0
    before = (own / "out" / "analysis" / "analysis_manifest.json").read_bytes()
    assert _analyse("--trajectory", "my.xtc", *GIVEN[2:], "--saving-interval-ps", "50",
                    "--force-overwrite") != 0
    assert _analyse("--trajectory", "my.dcd", "-s", "first-frame.pdb", "--force-overwrite") != 0
    assert (own / "out" / "analysis" / "analysis_manifest.json").read_bytes() == before


def test_the_record_of_a_study_s_own_frames_holds_no_interval(own) -> None:
    from fastmdxplora.config.generate import _leave_its_own_trajectory

    study = own / "made"
    for named in (None, str(study / "simulation" / "production.dcd")):
        block = {"trajectory": named, "saving_interval_ps": 50.0}
        _leave_its_own_trajectory(block, study, analysed={})
        assert block == {"trajectory": None, "saving_interval_ps": None}
    block = {"trajectory": str(own / "my.dcd"), "saving_interval_ps": 50.0}
    _leave_its_own_trajectory(block, study, analysed={})
    assert block["saving_interval_ps"] == 50.0


@pytest.mark.parametrize("name, stated, said, unsaid", [
    ("my.dcd", "10", ["(110.00 ps, counting the first as 10 ps)",
                      "The time between the frames written, 10 ps, was given with the trajectory",
                      "the 3 frames analysed span 100.00 ps"], ["into production"]),
    ("my.xtc", None, ["(100.10 ns by the file's own clock)", "are 10 ps apart by the trajectory file's own clock."], ["into production", "was given"]),
    ("my.xtc", "10", ["(100.10 ns by the file's own clock)", "are 10 ps apart by the trajectory file's own clock."], ["into production", "was given"]),
])
def test_the_methods_give_the_time_the_file_does(own, name, stated, said, unsaid) -> None:
    from fastmdxplora.report.methods import _frames_said

    traj = md.load("my.dcd", top="first-frame.pdb")
    traj.time = [100_000.0 + 10.0 * k for k in range(24)]
    traj.save_xtc("my.xtc")
    more = ["--saving-interval-ps", stated] if stated else []
    assert _analyse("--trajectory", name, *GIVEN[2:], *more, "--stride", "5", "--first", "2") == 0
    text = _frames_said(own / "out", {}, None)
    # What the GUI's axes are made of: no interval where the file's clock is used.
    assert bool(_loaded(own)["load_kwargs"]["saving_interval_ps"]) is (name == "my.dcd")
    assert all(one in text for one in said), text
    assert not any(one in text for one in unsaid), text


def test_a_run_made_elsewhere_is_not_offered_an_extension(own) -> None:
    from fastmdxplora.report.document import _what_more_sampling_needs
    from fastmdxplora.simulation.sampling_ask import sampling_asked_for

    folder = own / "out" / "analysis" / "rg"
    folder.mkdir(parents=True)
    (folder / "options.json").write_text(json.dumps({"analysis": "rg", "findings": {
        "mean": {"shortfall": {"more_ns": 4.8, "target_independent": 10}}}}))
    (own / "out" / "analysis" / "analysis_manifest.json").write_text(json.dumps(
        {"trajectory_read_at": str(own / "my.dcd"), "trajectory_input": "my.dcd",
         "analysed_in": str(own / "out" / "analysis")}))
    assert sampling_asked_for(own / "out") is None
    said = _what_more_sampling_needs(own / "out")
    assert "4.8 ns more production" in said and "it is extended there" in said
    assert "resume_from" not in said
    # In the folder of a study that simulated, extending which would not help.
    simulation = own / "out" / "simulation"
    simulation.mkdir()
    (simulation / "simulation_parameters.json").write_text("{}")
    (simulation / "production.dcd").write_bytes((own / "my.dcd").read_bytes())
    assert "resume_from" not in _what_more_sampling_needs(own / "out")
    (own / "out" / "analysis" / "analysis_manifest.json").unlink()
    assert "resume_from" in _what_more_sampling_needs(own / "out")


def test_a_study_that_simulates_is_told_what_sets_its_frames() -> None:
    from fastmdxplora.config.before_run import refuse_what_can_be_seen
    from fastmdxplora.config.loader import ConfigError

    with pytest.raises(ConfigError, match="simulation.trajectory_interval_steps"):
        refuse_what_can_be_seen({"systems": [{"system": "1UBQ"}],
                                 "analysis": {"saving_interval_ps": 100.0}})


def test_the_form_keeps_the_interval_beside_its_trajectory(own) -> None:
    import yaml

    from fastmdxplora.gui.config_builder import build_config, load_config_into_state

    study = {"output": "out", "include_phase": ["analysis", "report"],
             "systems": [{"system": "first-frame.pdb"}],
             "analysis": {"trajectory": str(own / "my.dcd"),
                          "topology": str(own / "first-frame.pdb"),
                          "saving_interval_ps": 12.5, "include": ["rg"]}}
    (own / "study.yml").write_text(yaml.safe_dump(study))
    state = load_config_into_state(str(own / "study.yml"))["state"]
    # What the page fills its controls with, and sends back as the phase's block.
    filled = state["phases"]["analysis"]
    assert filled["saving_interval_ps"] == 12.5
    built = build_config({**state, "analysis": {
        **filled, "trajectory": state["trajectory"], "topology": state["topology"]}})
    assert built["analysis"]["saving_interval_ps"] == 12.5
