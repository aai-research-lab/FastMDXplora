"""A study analyses the trajectory it simulated, wherever its record is read.

`resolved_config.yml` named the study's own trajectory by its absolute path.
Run again from that record into a new folder, a study simulated and then
analysed the first one's frames, so a reproduction agreed to every digit; a
copy was analysed from the original's; neither said so.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from fastmdxplora import FastMDXplora
from fastmdxplora.cli.main import main
from fastmdxplora.config.recorded import leave_the_study_s_own_files

np = pytest.importorskip("numpy")
md = pytest.importorskip("mdtraj")


def _frames(folder: Path, size: float) -> None:
    """A production of ten residues, ``size`` nm between them."""
    top = md.Topology()
    chain = top.add_chain()
    for _ in range(10):
        top.add_atom("CA", md.element.carbon, top.add_residue("ALA", chain))
    xyz = np.zeros((20, 10, 3), dtype="float32")
    xyz[:, :, 0] = np.arange(10) * size
    xyz += np.random.default_rng(1).normal(0, 0.001, xyz.shape)
    trajectory = md.Trajectory(xyz, top, time=np.arange(20) * 10.0)
    folder.mkdir(parents=True, exist_ok=True)
    trajectory.save_dcd(str(folder / "production.dcd"))
    trajectory[0].save_pdb(str(folder / "topology.pdb"))


@pytest.fixture
def simulated(tmp_path, monkeypatch):
    """Runs whose setup and simulation are stand-ins; the analysis is real.
    Each simulation is of a chain of another length."""
    from fastmdxplora.orchestrator import PhaseResult

    monkeypatch.chdir(tmp_path)
    (tmp_path / "x.pdb").write_text("END\n", encoding="utf-8")
    real, sizes = FastMDXplora._run_phase, iter((0.1, 0.2, 0.3, 0.4, 0.5))

    def phase(self, name, options, **kw):
        if name not in ("setup", "simulation"):
            return real(self, name, options, **kw)
        folder = Path(self.output_dir) / name
        folder.mkdir(parents=True, exist_ok=True)
        if name == "simulation":
            _frames(folder, next(sizes))
            (folder / "simulation_parameters.json").write_text(
                json.dumps({"parameters": {}}), encoding="utf-8")
        return PhaseResult(name=name, status="ok", output_dir=str(folder))

    monkeypatch.setattr(FastMDXplora, "_run_phase", phase)
    return tmp_path


def _study(name: str, *more: str) -> int:
    return main(["explore", "--system", "x.pdb", "--output", name, "--include", "setup",
                 "simulation", "analysis", "--analyze-analyses", "rg", *more])


def _again(record, name: str, *more: str) -> int:
    return main(["explore", "--config", str(record), "--output", name, *more])


def _rg(study: Path) -> float:
    return float(np.loadtxt(next((study / "analysis" / "rg").glob("*.dat")), ndmin=2)[:, -1].mean())


def _named(study: Path):
    return (yaml.safe_load((study / "resolved_config.yml").read_text()).get("analysis")
            or {}).get("trajectory")


def _as_2_6_1_wrote(study: Path, ran_in: Path | None = None, output: str | None = None) -> None:
    """The record as earlier versions wrote it."""
    ran_in = ran_in or study.absolute()
    path = study / "resolved_config.yml"
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["output"] = output or str(ran_in)
    record.setdefault("analysis", {}).update(
        trajectory=str(ran_in / "simulation" / "production.dcd"),
        topology=str(ran_in / "simulation" / "topology.pdb"))
    path.write_text("# FastMDXplora resolved configuration\n" + yaml.safe_dump(record),
                    encoding="utf-8")
    manifest = study / "analysis" / "analysis_manifest.json"
    said = json.loads(manifest.read_text(encoding="utf-8"))
    said.pop("analysed_in", None)
    manifest.write_text(json.dumps(said), encoding="utf-8")


def test_the_record_does_not_name_the_study_s_own(simulated):
    assert _study("one") == 0
    said = (simulated / "one" / "resolved_config.yml").read_text(encoding="utf-8")
    assert "production.dcd" not in said and "topology.pdb" not in said
    manifest = json.loads((simulated / "one/analysis/analysis_manifest.json").read_text())
    assert manifest["trajectory_read_at"] == str(simulated / "one/simulation/production.dcd")
    assert manifest["analysed_in"] == str(simulated / "one/analysis")


@pytest.mark.parametrize("record", ["new", "2.6.1", "2.6.1, as typed", "2.6.1, moved"])
def test_a_study_run_again_from_its_record_analyses_its_own(simulated, record):
    assert _study("one") == 0
    first = simulated / "one"
    if record != "new":
        _as_2_6_1_wrote(first, output="one" if "typed" in record else None)
    if "moved" in record:
        first = first.rename(simulated / "elsewhere")
    assert _again(first / "resolved_config.yml", "two") == 0
    assert _rg(simulated / "two") == pytest.approx(2 * _rg(first), rel=0.01)
    assert _named(simulated / "two") is None


@pytest.mark.parametrize("old", ["", "2.6.1", "2.6.1, reported since"])
@pytest.mark.parametrize("original", ["there", "gone", "run again"])
def test_a_copy_is_analysed_from_its_own(simulated, old, original):
    assert _study("one") == 0
    first, copy = simulated / "one", simulated / "copy"
    was = _rg(first)
    if old:
        _as_2_6_1_wrote(first, output="one")
    shutil.copytree(first, copy)
    if "reported" in old:
        # A report written of the copy changed the folder, not the trajectory.
        _as_2_6_1_wrote(copy, ran_in=first, output=str(copy))
    if original == "gone":
        shutil.rmtree(first)
    elif original == "run again":
        _frames(first / "simulation", 0.9)
    assert main(["analyze", "--output", "copy", "--rerun"]) == 0
    assert _rg(copy) == pytest.approx(was)


def test_each_run_of_several_analyses_its_own(simulated):
    (simulated / "c.yml").write_text(yaml.safe_dump({
        "output": "two", "include_phase": ["setup", "simulation", "analysis"],
        "systems": [{"id": "a", "system": "x.pdb"}, {"id": "b", "system": "x.pdb"}],
        "analysis": {"include": ["rg"]}}))
    assert main(["explore", "--config", "c.yml"]) == 0
    for run in ("a", "b"):
        assert _named(simulated / "two" / "runs" / run) is None
        _as_2_6_1_wrote(simulated / "two" / "runs" / run)
    was = [_rg(simulated / "two" / "runs" / run) for run in ("a", "b")]
    shutil.move("two", "moved")
    assert main(["analyze", "--output", "moved", "--rerun"]) == 0
    assert [_rg(simulated / "moved" / "runs" / run) for run in ("a", "b")] == pytest.approx(was)
    assert _again("moved/runs/a/resolved_config.yml", "again") == 0
    assert _rg(simulated / "again") == pytest.approx(3 * was[0], rel=0.01)


@pytest.mark.parametrize("way", ["command", "dry run", "python", "python, config", "phases"])
def test_another_s_beside_a_simulation_is_refused_with_nothing_run(simulated, way, capsys):
    from fastmdxplora.config import ConfigError

    _frames(simulated / "other", 0.7)
    config = {"output": "new", "systems": [{"id": "a", "system": "x.pdb"}],
              "analysis": {"trajectory": "other/production.dcd", "topology": "other/topology.pdb"}}
    (simulated / "c.yml").write_text(yaml.safe_dump(config))
    if way in ("command", "dry run"):
        assert main(["explore", "--config", "c.yml",
                     *(["--dry-run"] if way == "dry run" else [])]) != 0
        said = capsys.readouterr()
        said = said.err + said.out
    else:
        with pytest.raises(ConfigError) as refused:
            if way == "phases":
                FastMDXplora(system="x.pdb", output_dir="new").explore(
                    options={"analysis": config["analysis"]})
            elif way == "python":
                FastMDXplora(config="c.yml").explore()
            else:
                FastMDXplora(config_data=config).explore()
        said = str(refused.value)
        assert refused.value.code == "config.option.conflicting"
    assert "names another trajectory" in " ".join(said.split())
    assert not (simulated / "new" / "simulation").exists()


def test_a_file_named_for_an_analysis_alone_is_read(simulated):
    assert _study("one") == 0
    _as_2_6_1_wrote(simulated / "one")
    assert main(["analyze", "--config", "one/resolved_config.yml", "--output", "alone"]) == 0
    assert _rg(simulated / "alone") == pytest.approx(_rg(simulated / "one"))
    assert _named(simulated / "alone") == str(simulated / "one/simulation/production.dcd")


def test_a_file_typed_relative_is_found_again_from_another_folder(simulated, monkeypatch):
    _frames(simulated / "other", 0.7)
    assert main(["analyze", "--trajectory", "other/production.dcd", "--topology",
                 "other/topology.pdb", "--analyses", "rg", "--output", "alone"]) == 0
    was = _rg(simulated / "alone")
    monkeypatch.chdir(simulated / "other")
    assert main(["analyze", "--output", "../alone", "--rerun"]) == 0
    assert _rg(simulated / "alone") == pytest.approx(was)


def test_a_report_of_another_study_s_frames_says_so(simulated, capsys):
    assert _study("one") == 0 and _study("two") == 0
    assert main(["report", "--output", "two"]) == 0
    assert "not of the trajectory" not in (simulated / "two/report/report.md").read_text()
    capsys.readouterr()
    assert main(["analyze", "--output", "two", "--rerun",
                 "--trajectory", "one/simulation/production.dcd"]) == 0
    said = capsys.readouterr()
    assert "not this study's own trajectory" in said.err + said.out
    assert main(["report", "--output", "two", "--force-overwrite"]) == 0
    report = (simulated / "two/report/report.md").read_text()
    assert "not of the trajectory this study simulated" in report
    assert str(simulated / "one/simulation/production.dcd") in report


@pytest.mark.parametrize("was, elsewhere", [("one", False), ("other", True)])
def test_an_analysis_made_before_it_said_where_is_judged_by_its_manifest(simulated, was, elsewhere):
    from fastmdxplora.analysis.analyze import frames_from_elsewhere

    assert _study("one") == 0
    path = simulated / "one/analysis/analysis_manifest.json"
    manifest = json.loads(path.read_text())
    del manifest["analysed_in"]
    manifest["trajectory_read_at"] = str(simulated / was / "simulation/production.dcd")
    path.write_text(json.dumps(manifest))
    moved = (simulated / "one").rename(simulated / "moved")
    assert bool(frames_from_elsewhere(moved)) is elsewhere


def test_a_study_that_ran_no_simulation_keeps_a_file_of_the_same_folder_name(tmp_path):
    study = tmp_path / "here" / "study"
    study.mkdir(parents=True)
    _frames(tmp_path / "there" / "study" / "simulation", 0.1)
    named = str(tmp_path / "there" / "study" / "simulation" / "production.dcd")
    settings = {"trajectory": named}
    leave_the_study_s_own_files(settings, "study", study)
    assert settings == {"trajectory": named}


@pytest.mark.parametrize("trajectory, output, dropped", [
    ("/w/a/simulation/production.dcd", "/w/a", True),
    ("/w/a/joined/production.dcd", "/w/a", True),
    ("/w/a/simulation/production.dcd", "a", False),
    ("/w/b/simulation/production.dcd", "/w/a", False),
    ("/w/a/production.dcd", "/w/a", False)])
def test_which_trajectory_is_the_record_s_own(trajectory, output, dropped):
    from fastmdxplora.config.recorded import leave_what_it_will_simulate

    config = {"output": output, "analysis": {"trajectory": trajectory, "stride": 2}}
    assert leave_what_it_will_simulate(config) is dropped
    assert config["analysis"] == ({"stride": 2} if dropped
                                  else {"trajectory": trajectory, "stride": 2})
    alone = {"output": output, "include_phase": ["analysis"],
             "analysis": {"trajectory": trajectory}}
    assert not leave_what_it_will_simulate(alone)


def test_the_form_opens_a_record_as_the_study_it_was(simulated):
    from fastmdxplora.gui.config_builder import state_from_config

    record = {"output": "one", "systems": [{"system": "x.pdb"}], "analysis": {
        "trajectory": str(simulated / "one/simulation/production.dcd")}}
    assert state_from_config(record)["state"]["start"] != "trajectory"
    record["analysis"]["trajectory"] = "/data/mine.dcd"
    assert state_from_config(record)["state"]["start"] == "trajectory"


def test_a_copy_of_a_study_run_in_its_own_folder(simulated, monkeypatch):
    """`--output .` records no name of the folder at all."""
    (simulated / "o").mkdir()
    monkeypatch.chdir(simulated / "o")
    assert main(["explore", "--system", "../x.pdb", "--output", ".", "--include", "setup",
                 "simulation", "analysis", "--analyze-analyses", "rg"]) == 0
    was = _rg(simulated / "o")
    for old in (False, True):
        copy = simulated / f"copy{old}"
        shutil.copytree(simulated / "o", copy)
        if old:
            _as_2_6_1_wrote(copy, ran_in=simulated / "o", output=".")
    _frames(simulated / "o" / "simulation", 0.9)
    (simulated / "z").mkdir()
    monkeypatch.chdir(simulated / "z")
    for old in (False, True):
        copy = simulated / f"copy{old}"
        assert main(["report", "--output", str(copy), "--force-overwrite"]) == 0
        said = (copy / "report/report.md").read_text()
        assert "not of the trajectory" not in said and ("cannot be told" in said) is old
        assert main(["analyze", "--output", str(copy), "--rerun"]) == 0
        assert _rg(copy) == pytest.approx(was)


def _two_of_one_name(simulated, monkeypatch) -> tuple[Path, Path]:
    for folder in ("300K", "310K"):
        (simulated / folder).mkdir()
        monkeypatch.chdir(simulated / folder)
        assert main(["explore", "--system", "../x.pdb", "--output", "run1", "--include", "setup",
                     "simulation", "analysis", "--analyze-analyses", "rg"]) == 0
    return simulated / "300K" / "run1", simulated / "310K" / "run1"


def test_another_study_of_the_same_folder_name_is_another(simulated, monkeypatch):
    cold, warm = _two_of_one_name(simulated, monkeypatch)
    monkeypatch.chdir(simulated / "300K")
    named = str(warm / "simulation/production.dcd")
    assert main(["analyze", "--output", "run1", "--rerun", "--trajectory", named]) == 0
    assert _named(cold) == named
    assert main(["analyze", "--output", "run1", "--rerun"]) == 0
    assert _rg(cold) == pytest.approx(_rg(warm))
    config = {"output": "run1", "systems": [{"system": "../x.pdb"}],
              "analysis": {"trajectory": named}}
    (simulated / "m.yml").write_text(yaml.safe_dump(config))
    assert main(["explore", "--config", "../m.yml", "--dry-run"]) != 0


def _as_analysed_by_2_6_1(study: Path, named: str, read: Path) -> None:
    path = study / "analysis" / "analysis_manifest.json"
    manifest = json.loads(path.read_text())
    del manifest["analysed_in"]
    manifest["trajectory_read_at"] = str(read)
    manifest["trajectory_input"] = manifest["resolved"]["trajectory"] = named
    path.write_text(json.dumps(manifest))


def test_one_that_2_6_1_does_not_tell_is_said_and_its_own_read_next(simulated, monkeypatch):
    """The other study's frames, or the study's first folder run again: the
    report asks, the name is saved, and an analysis reads the study's own."""
    cold, warm = _two_of_one_name(simulated, monkeypatch)
    read = warm / "simulation/production.dcd"
    was = _rg(cold)
    _as_analysed_by_2_6_1(cold, str(read), read)
    assert main(["report", "--output", str(cold), "--force-overwrite"]) == 0
    assert "cannot be told whether" in (cold / "report/report.md").read_text()
    assert _named(cold) == str(read)
    assert main(["analyze", "--output", str(cold), "--rerun"]) == 0
    assert _rg(cold) == pytest.approx(was)
    assert main(["report", "--output", str(cold), "--force-overwrite"]) == 0
    assert "cannot be told" not in (cold / "report/report.md").read_text()


def test_one_typed_beside_the_study_s_folder_is_told(simulated, monkeypatch):
    from fastmdxplora.analysis.analyze import frames_from_elsewhere

    cold, warm = _two_of_one_name(simulated, monkeypatch)
    read = warm / "simulation/production.dcd"
    _as_analysed_by_2_6_1(cold, "../310K/run1/simulation/production.dcd", read)
    assert frames_from_elsewhere(cold) == str(read)


def test_one_killed_before_its_manifest_is_not_called_another_s(simulated, capsys):
    from fastmdxplora.analysis.analyze import frames_from_elsewhere, frames_not_told

    assert _study("one") == 0
    was = _rg(simulated / "one")
    _as_2_6_1_wrote(simulated / "one", output="one")
    (simulated / "one" / "manifest.json").unlink()
    shutil.copytree("one", "copy")
    _frames(simulated / "one" / "simulation", 0.9)
    assert frames_from_elsewhere(simulated / "copy") is None
    assert frames_not_told(simulated / "copy")
    capsys.readouterr()
    assert main(["report", "--output", "copy", "--force-overwrite"]) == 0
    said = capsys.readouterr()
    assert "Reading this study's own" not in said.err + said.out
    assert main(["analyze", "--output", "copy", "--rerun"]) == 0
    said = capsys.readouterr()
    assert "Reading this study's own" in said.err + said.out
    assert _rg(simulated / "copy") == pytest.approx(was)


def test_a_folder_typed_in_two_ways_is_one(simulated):
    from fastmdxplora.analysis.analyze import frames_from_elsewhere

    assert _study("one") == 0
    first = simulated / "one"
    _as_analysed_by_2_6_1(first, "one/simulation/production.dcd",
                          first / "simulation/production.dcd")
    path = first / "manifest.json"
    manifest = json.loads(path.read_text())
    for phase in manifest["phases"]:
        if phase["name"] == "analysis":
            phase["output_dir"] = f"../{simulated.name}/one/analysis"
    path.write_text(json.dumps(manifest))
    shutil.copytree("one", "far/one")
    _frames(first / "simulation", 0.9)
    assert frames_from_elsewhere(simulated / "far" / "one") is None


def test_a_copy_without_its_trajectory_is_not_judged(simulated, monkeypatch):
    from fastmdxplora.analysis.analyze import frames_from_elsewhere, frames_not_told

    assert _study("one") == 0
    _as_2_6_1_wrote(simulated / "one", output="one")
    copy = simulated / "far" / "one"
    shutil.copytree(simulated / "one", copy)
    (copy / "simulation" / "production.dcd").unlink()
    assert frames_from_elsewhere(copy) is None and frames_not_told(copy) is None


def test_a_new_record_is_still_read_by_an_analysis_alone(simulated):
    assert _study("one") == 0
    assert _named(simulated / "one") is None
    assert main(["analyze", "--config", "one/resolved_config.yml", "--output", "alone"]) == 0
    assert _rg(simulated / "alone") == pytest.approx(_rg(simulated / "one"))


def test_its_own_through_a_link_is_its_own(simulated):
    from fastmdxplora.analysis.analyze import frames_from_elsewhere

    assert _study("one") == 0
    (simulated / "link").symlink_to(simulated / "one")
    assert main(["analyze", "--output", "one", "--rerun", "--trajectory",
                 "link/simulation/production.dcd"]) == 0
    assert frames_from_elsewhere(simulated / "one") is None


def test_the_topology_goes_with_the_trajectory_taken_out_by_hand(simulated):
    assert _study("one") == 0
    record = simulated / "one" / "resolved_config.yml"
    head = record.read_text().splitlines()[0]
    _as_2_6_1_wrote(simulated / "one")
    config = yaml.safe_load(record.read_text())
    del config["analysis"]["trajectory"]
    (simulated / "c.yml").write_text(head + "\n" + yaml.safe_dump(config))
    assert _again("c.yml", "two") == 0
    manifest = json.loads((simulated / "two/analysis/analysis_manifest.json").read_text())
    assert manifest["topology_input"] == str(simulated / "two/simulation/topology.pdb")
