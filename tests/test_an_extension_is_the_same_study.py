"""An extension is more of the same study, or it is refused.

`simulation.resume_from` naming a study took the length from the config and
dropped the rest without a word: a study at 300 K extended "at 350 K" ran at
300 K. A study made with `setup_from` could not be extended at all, and one
split into segments with no length stated ran 1,000,000 steps at whatever
timestep it had.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from fastmdxplora.simulation import resume
from fastmdxplora.simulation.extending import extend_as_configured, settings_not_kept
from tests.test_a_study_is_extended_in_place import _study


@pytest.fixture
def asked(monkeypatch):
    """What `extend_study` is asked for, nothing run."""
    calls = []

    def extend(study, **kwargs):
        calls.append(kwargs)
        return {"ok": True, "segment": str(Path(study) / "segment-001"),
                "joined": {"segments": [0, 1]}}

    monkeypatch.setattr(resume, "extend_study", extend)
    return calls


def _with(study: Path, **simulation) -> Path:
    file = study / "resolved_config.yml"
    config = yaml.safe_load(file.read_text(encoding="utf-8"))
    config["simulation"].update(simulation)
    file.write_text(yaml.safe_dump(config), encoding="utf-8")
    return study


def _more(study: Path, simulation=None, **rest) -> dict:
    return {"simulation": {"resume_from": str(study), "extra_ns": 0.1,
                           **(simulation or {})}, **rest}


@pytest.mark.parametrize("name, value, has", [
    ("temperature_K", 350, "300"), ("friction_per_ps", 5, "1"),
    ("pressure_bar", 10, "1.0 bar"), ("pressure_atm", 1, "1.0 bar"),
    ("timestep_fs", 4, "2"), ("ensemble", "nvt", "npt"),
    ("integrator", "langevin", "langevin_middle"), ("npt_steps", 7, "50000"),
    ("minimize_max_iterations", 5, "0"), ("setup_from", "/another", ""),
    ("restrain", {"selection": "protein"}, "none")])
def test_a_setting_that_is_not_the_study_s_is_refused(asked, name, value, has) -> None:
    study = _study()
    answer = extend_as_configured(study, _more(study, {name: value}))
    assert answer["ok"] is False and answer["stage"] == "planning"
    assert answer["refusal"]["code"] == "simulation.resume.setting_differs"
    assert f"simulation.{name}" in answer["error"] and has in answer["error"]
    assert asked == []
    assert not list(study.glob("segment-*"))


@pytest.mark.parametrize("settings", [
    {"temperature_K": 300}, {"temperature_K": 300.0, "timestep_fs": 2},
    {"pressure_bar": 1.0}, {"ensemble": "npt"}, {"nvt_duration_ns": 0.1},
    {"npt_steps": 50000}, {"minimize": False, "nvt_steps": 0, "npt_steps": 0},
    {"minimize": True}, {"production_steps": 250_000}, {"live_telemetry": False},
    {"friction_per_ps": None}, {"checkpoint_interval_steps": 1000}])
def test_the_study_s_own_settings_said_again_extend_it(asked, settings) -> None:
    study = _study()
    assert extend_as_configured(study, _more(study, settings))["ok"]
    assert len(asked) == 1


def test_its_whole_recorded_config_said_again_extends_it(asked) -> None:
    study = _with(_study(), pressure_atm=1.2, pressure_bar=None)
    config = yaml.safe_load((study / "resolved_config.yml").read_text(encoding="utf-8"))
    config["simulation"].update(resume_from=str(study), duration_ns=0.8)
    assert settings_not_kept(study, config) == ([], [])
    assert extend_as_configured(study, config)["ok"]
    assert asked[0]["total_ns"] == 0.8


def test_the_study_is_held_to_what_ran_not_to_a_record_written_over(asked) -> None:
    """Its next piece runs at the 310 K its simulation ran at, whatever its
    record was made to say: 310 K stated was refused as another."""
    study = _with(_study(), temperature_K=300.0, pressure_bar=1.0)
    (study / "simulation" / "simulation_parameters.json").write_text(json.dumps(
        {"parameters": {"temperature_K": 310, "pressure_atm": 3, "duration_ns": 0.5}}),
        encoding="utf-8")
    own = {"temperature_K": 310, "pressure_atm": 3}
    assert extend_as_configured(study, _more(study, own))["ok"]
    answer = extend_as_configured(study, _more(study, {"temperature_K": 300}))
    assert "`simulation.temperature_K: 300` (the study has 310)" in answer["error"]
    answer = extend_as_configured(study, _more(study, {"pressure_bar": 1}))
    assert "(the study has 3.03975 bar)" in answer["error"]
    plan = resume.extension_of(study, more_ns=0.1).config["simulation"]
    assert plan["temperature_K"] == 310 and plan["pressure_bar"] == 3.03975
    assert plan.get("pressure_atm") is None


def test_a_record_given_its_new_length_says_what_ran() -> None:
    """An extension wrote its length in a record that said another
    temperature, and the study then read as that long at it."""
    study = _with(_study(), temperature_K=300.0)
    (study / "simulation" / "simulation_parameters.json").write_text(json.dumps(
        {"parameters": {"temperature_K": 310, "duration_ns": 0.5}}), encoding="utf-8")
    kept = (study / "resolved_config.yml").read_text(encoding="utf-8")
    written = yaml.safe_load(resume._keep_the_study_s_config(study, kept))["simulation"]
    assert (written["temperature_K"], written["duration_ns"]) == (310, 0.5)


def test_a_dry_run_gives_the_length_whole() -> None:
    """3.25 ps was said to be 3.2 ps."""
    said = resume.extension_said(_study(), more_ns=0.00325)[1]
    assert "by 3.25 ps, to 503.25 ps of production in all (500 ps is there)" in said, said
    assert "to 1.5 ns of" in resume.extension_said(_study(), more_ns=1.0)[1]


def test_the_length_that_would_end_on_a_frame_is_said_as_the_extension_s() -> None:
    """"0.004 ns more would end on one" read as so much beside what was asked."""
    from fastmdxplora.simulation.extending import asked_of

    study = _with(_study(), trajectory_interval_steps=1000)
    said = asked_of(study, _more(study, {"extra_ns": 0.003})).uneven
    assert said.endswith("An extension of 0.004 ns would end on one."), said


def test_a_system_s_own_settings_and_a_sweep_are_read_too(asked) -> None:
    study = _study()
    for rest in ({"systems": [{"id": "s1", "system": "1L2Y",
                               "simulation": {"temperature_K": 350}}]},
                 {"systems": [{"id": "s1", "system": "1UBQ"}]},
                 {"setup": {"solvent_padding_nm": 2.0}},
                 {"sweep": {"simulation.temperature_K": [300, 310]}}):
        answer = extend_as_configured(study, _more(study, **rest))
        assert answer["refusal"]["code"] == "simulation.resume.setting_differs", rest
    assert asked == []


def test_the_same_structure_named_from_another_folder_is_one_system(asked, tmp_path) -> None:
    study = _study()
    file = study / "resolved_config.yml"
    file.write_text(file.read_text(encoding="utf-8").replace("1L2Y", "data/a.pdb"),
                    encoding="utf-8")
    there = tmp_path / "a.pdb"
    config = _more(study, systems=[{"id": "s1", "system": str(there)}])
    assert extend_as_configured(study, config)["ok"]
    (study.parent / "data").mkdir()
    for place in (study.parent / "data" / "a.pdb", there):
        place.write_text("ALA", encoding="utf-8")
    assert extend_as_configured(study, config)["ok"]
    there.write_text("GLY", encoding="utf-8")
    assert extend_as_configured(study, config)["ok"] is False


def test_the_study_s_own_length_said_again_beside_extra_ns_is_not_a_total(asked) -> None:
    """The study's config with two lines added: it holds `duration_ns`, which
    won over `extra_ns`, and nothing was run."""
    study = _study()
    assert extend_as_configured(study, _more(study, {"duration_ns": 0.5}))["ok"]
    assert asked == [{"total_ns": None, "more_ns": 0.1, "checkpoint_interval_steps": None}]
    answer = extend_as_configured(study, _more(study, {"duration_ns": 0.9}))
    assert answer["refusal"]["code"] == "config.option.conflicting"
    assert len(asked) == 1


def test_a_first_run_s_steps_are_known_once_it_was_stopped_and_extended(asked) -> None:
    study = _with(_study(), duration_ns=0.9)
    (study / "simulation" / "live_status.json").write_text(
        json.dumps({"production_steps_planned": 250_000}), encoding="utf-8")
    for settings in ({"production_steps": 250_000}, {"duration_ns": 0.5}):
        assert extend_as_configured(study, _more(study, settings))["ok"], settings
    assert not extend_as_configured(study, _more(study, {"production_steps": 7}))["ok"]


@pytest.mark.parametrize("extra, said", [(-1.0, "smallest value"), (0.0, "above 0"), (0.0001, "would add none")])
def test_a_length_that_adds_no_frame_is_refused(asked, extra, said) -> None:
    study = _with(_study(), trajectory_interval_steps=500)
    answer = extend_as_configured(study, _more(study, {"extra_ns": extra}))
    assert answer["ok"] is False and said in answer["error"]
    assert asked == []


def test_a_misspelled_setting_is_said_misspelled(asked) -> None:
    study = _study()
    answer = extend_as_configured(study, _more(study, {"temperature_k": 350}))
    assert answer["ok"] is False and "temperature_K" in answer["error"]
    assert "does not have" not in answer["error"]


def test_a_folder_of_several_runs_is_said_to_be_one(asked, tmp_path) -> None:
    study = _study()
    several = tmp_path / "sweep"
    (several / "runs").mkdir(parents=True)
    study.rename(several / "runs" / "s1__a")
    answer = extend_as_configured(several, _more(several))
    assert str(several / "runs" / "s1__a") in answer["error"]
    assert asked == []


def test_the_device_is_the_extension_s_own(asked) -> None:
    study = _study()
    extend_as_configured(study, _more(study, {"device_index": "1"}))
    assert asked[0]["device_index"] == "1"


def test_analysis_settings_not_used_are_named(asked, monkeypatch) -> None:
    from fastmdxplora.simulation import extending

    said = []
    monkeypatch.setattr(extending.logger, "warning",
                        lambda text, *args: said.append(text % args))
    study = _study()
    assert extend_as_configured(study, _more(study, analysis={"include": ["rmsd"]}))["ok"]
    assert said == []
    assert extend_as_configured(study, _more(study, analysis={"include": ["rg"]}))["ok"]
    assert "`analysis.include`" in said[0]


@pytest.mark.parametrize("dry", [False, True])
def test_the_command_line_and_python_refuse_alike(asked, tmp_path, capsys, dry) -> None:
    from fastmdxplora import FastMDXplora
    from fastmdxplora.cli.main import main

    study = _study(done_steps=50_000, finished=False)
    config = _more(study, {"temperature_K": 350})
    file = tmp_path / "more.yml"
    file.write_text(yaml.safe_dump(config), encoding="utf-8")
    assert main(["explore", "-c", str(file), *(["--dry-run"] if dry else [])]) == 1
    assert "temperature_K: 350" in capsys.readouterr().err
    [result] = FastMDXplora(config_data=config).explore(dry_run=dry)
    assert result.status == "error" and "temperature_K: 350" in result.message
    assert asked == []


def test_a_dry_run_from_the_command_line_says_the_extension(asked, tmp_path, capsys) -> None:
    from fastmdxplora.cli.main import main

    study = _study()
    file = tmp_path / "more.yml"
    file.write_text(yaml.safe_dump(_more(study)), encoding="utf-8")
    assert main(["explore", "-c", str(file), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "by 100 ps, to 600 ps of production in all" in out
    assert asked == []


@pytest.mark.parametrize("dry", [True, False])
@pytest.mark.parametrize("own", [True, False])
def test_a_whole_config_that_resumes_from_nothing_is_refused_at_once(
        tmp_path, capsys, monkeypatch, dry, own) -> None:
    """With `systems:` beside it, it was found once the system was prepared."""
    from fastmdxplora.cli.main import main

    monkeypatch.chdir(tmp_path)
    block = {"simulation": {"resume_from": "gone", "extra_ns": 0.1}}
    entry = {"id": "a", "system": "1L2Y"}
    config = {"systems": [{**entry, **block}]} if own else {"systems": [entry], **block}
    (tmp_path / "s.yml").write_text(yaml.safe_dump(config), encoding="utf-8")
    assert main(["explore", "-c", "s.yml", "--output", "study",
                 *(["--dry-run"] if dry else [])]) == 2
    assert "names gone, which is not there" in capsys.readouterr().err
    assert not (tmp_path / "study").exists()


@pytest.mark.parametrize("asked", [
    ["analyze", "-c", "s.yml"], ["report", "-c", "s.yml"], ["analyze"],
    ["explore", "-c", "s.yml", "--include-phase", "analysis", "report"]])
def test_a_recorded_study_begun_from_what_is_gone_is_analysed_again(
        tmp_path, capsys, monkeypatch, asked) -> None:
    from fastmdxplora import orchestrator
    from fastmdxplora.cli.main import main

    monkeypatch.chdir(tmp_path)
    ran = []

    def phase(run, name, given):
        ran.append(name)
        where = run.output_dir / name
        where.mkdir(parents=True, exist_ok=True)
        return orchestrator.PhaseResult(
            name=name, status="ok", output_dir=where, started_at="2026-01-01T00:00:00+00:00",
            finished_at="2026-01-01T00:00:01+00:00")

    monkeypatch.setattr(orchestrator.FastMDXplora, "_run_phase", phase)
    study = _with(_study(), resume_from="/gone/simulation/checkpoint.chk")
    (tmp_path / "s.yml").write_text((study / "resolved_config.yml").read_text(encoding="utf-8"),
                                    encoding="utf-8")
    code = main([*asked, "--output", str(study)])
    said = capsys.readouterr()
    assert code == 0 and "which is not there" not in said.err, said.err
    assert ran and "simulation" not in ran


class TestAStudySplit:

    CONFIG = {"systems": [{"id": "a", "system": "1UBQ"}]}

    @pytest.mark.parametrize("timestep", [1.0, 2.0, 4.0])
    def test_with_no_length_it_runs_the_default_time(self, timestep) -> None:
        from fastmdxplora.simulation.lengths import DEFAULT_PRODUCTION_NS

        pieces = resume.plan_segments(
            {**self.CONFIG, "simulation": {"timestep_fs": timestep}}, segments=3)
        assert sum(p.steps for p in pieces) * timestep * 1e-6 == pytest.approx(
            DEFAULT_PRODUCTION_NS)

    @pytest.mark.parametrize("simulation, interval", [
        ({"production_steps": 1_000_001}, 500),
        ({"duration_ns": 0.01, "trajectory_interval_steps": 300}, 300)])
    def test_each_piece_ends_on_a_frame_at_the_study_s_spacing(self, simulation,
                                                               interval) -> None:
        pieces = resume.plan_segments({**self.CONFIG, "simulation": simulation}, segments=7)
        assert {p.config["simulation"]["trajectory_interval_steps"]
                for p in pieces} == {interval}
        assert all(p.steps > 0 and p.steps % interval == 0 for p in pieces[:-1])
        whole = simulation.get("production_steps", 5000)
        assert sum(p.steps for p in pieces) == whole

    def test_more_pieces_than_frames_are_refused(self) -> None:
        from fastmdxplora.refusals import StudyError

        with pytest.raises(StudyError, match="cannot be split into 4"):
            resume.plan_segments({**self.CONFIG, "simulation": {
                "production_steps": 300, "trajectory_interval_steps": 100}}, segments=4)

    def test_later_pieces_start_from_the_first_one_s_system(self, tmp_path) -> None:
        from fastmdxplora.agent import study_runner, submit_study, work
        from fastmdxplora.agent.queue import Queue

        seen = []

        def explore(*, config, output_dir):
            seen.append(config["simulation"].get("setup_from"))
            return {}

        queue = Queue(tmp_path / "queue.db")
        try:
            submit_study(queue, "c", {**self.CONFIG, "simulation": {"duration_ns": 1}},
                         study="s", segments=3)
            work(queue, study_runner(tmp_path / "runs", queue=queue, explore=explore),
                 campaign="c")
        finally:
            queue.close()
        first = str(tmp_path / "runs" / "c" / "s" / "segment-000")
        assert seen == [None, first, first]


# --- a study made with `setup_from`, run ---------------------------------

@pytest.fixture(scope="module")
def prepared(tmp_path_factory) -> Path:
    """A small box of water, as setup leaves one."""
    openmm = pytest.importorskip("openmm")
    from openmm import app, unit

    place = tmp_path_factory.mktemp("made") / "ref" / "setup"
    place.mkdir(parents=True)
    field = app.ForceField("amber14/tip3p.xml")
    model = app.Modeller(app.Topology(), [] * unit.nanometer)
    model.addSolvent(field, boxSize=openmm.Vec3(2.2, 2.2, 2.2) * unit.nanometer)
    system = field.createSystem(model.topology, nonbondedMethod=app.PME,
                                nonbondedCutoff=0.9 * unit.nanometer,
                                constraints=app.HBonds, rigidWater=True)
    context = openmm.Context(system, openmm.VerletIntegrator(0.001),
                             openmm.Platform.getPlatformByName("CPU"))
    context.setPositions(model.positions)
    context.setPeriodicBoxVectors(*model.topology.getPeriodicBoxVectors())
    openmm.LocalEnergyMinimizer.minimize(context, 100, 200)
    context.setVelocitiesToTemperature(300 * unit.kelvin, 1)
    state = context.getState(getPositions=True, getVelocities=True)
    (place / "system.xml").write_text(openmm.XmlSerializer.serialize(system), encoding="utf-8")
    (place / "state.xml").write_text(openmm.XmlSerializer.serialize(state), encoding="utf-8")
    with (place / "topology.pdb").open("w", encoding="utf-8") as out:
        app.PDBFile.writeFile(model.topology, state.getPositions(), out)
    return place.parent


@pytest.fixture(scope="module")
def made(prepared) -> Path:
    from fastmdxplora import FastMDXplora

    study = prepared.parent / "study"
    [result] = FastMDXplora(config_data={
        "systems": [{"id": "w", "system": "water.pdb"}],
        "include_phase": ["simulation"],
        "simulation": {"setup_from": str(prepared), "platform": "CPU", "minimize": False,
                       "nvt_steps": 20, "npt_steps": 20, "production_steps": 200,
                       "trajectory_interval_steps": 50, "checkpoint_interval_steps": 100,
                       "save_selection": "all"}}, output_dir=str(study)).explore()
    assert result.status == "ok", result.message
    return study


@pytest.fixture
def copied(made, tmp_path) -> Path:
    """The study and the system it was made from, moved together."""
    import shutil

    shutil.copytree(made.parent, tmp_path / "all")
    study = tmp_path / "all" / "study"
    for record in (study / "manifest.json", study / "simulation" / "simulation_parameters.json",
                   study / "resolved_config.yml"):
        # Nothing names the first folder, so only the copy can be found.
        record.write_text(record.read_text(encoding="utf-8").replace(
            str(made.parent), str(tmp_path / "all")), encoding="utf-8")
    return study


def test_a_study_made_with_setup_from_is_extended(copied) -> None:
    config = {"simulation": {"resume_from": str(copied), "extra_ns": 0.0002}}
    for index in (1, 2):
        answer = extend_as_configured(copied, config)
        assert answer["ok"], answer.get("error")
        assert answer["joined"]["segments"] == list(range(index + 1))
        record = json.loads((copied / f"segment-{index:03d}" / "simulation" /
                             "simulation_parameters.json").read_text(encoding="utf-8"))
        assert Path(record["prepared_system"]["resolved"]) == (
            copied.parent / "ref" / "setup").resolve()


def test_a_prepared_system_replaced_since_is_refused_before_a_run(copied) -> None:
    system = copied.parent / "ref" / "setup" / "system.xml"
    system.write_text(system.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    answer = resume.extend_study(copied, more_ns=0.0002)
    assert answer["ok"] is False and answer["stage"] == "planning"
    assert answer["refusal"]["code"] == "analysis.data.not_this_system"
    assert not list(copied.glob("segment-*"))


def test_its_prepared_system_under_another_spelling_is_its_own(copied, asked,
                                                               monkeypatch) -> None:
    ref = copied.parent / "ref"
    monkeypatch.chdir(ref)
    for spelled in (ref, ref / "setup", "../ref", "setup", "."):
        config = _more(copied, {"setup_from": str(spelled)})
        assert extend_as_configured(copied, config)["ok"], spelled
    other = _prepared_beside(copied, "other/ref")
    monkeypatch.chdir(other.parent.parent)
    answer = extend_as_configured(copied, _more(copied, {"setup_from": "ref"}))
    assert "`simulation.setup_from: ref`" in answer["error"]
    assert "prepared_from" not in answer["error"]


def _prepared_beside(study: Path, name: str) -> Path:
    """Another prepared system: as many atoms, other masses."""
    import shutil

    place = study.parent / name / "setup"
    shutil.copytree(study.parent / "ref" / "setup", place)
    system = place / "system.xml"
    system.write_text(system.read_text(encoding="utf-8").replace(
        'mass="15.99943"', 'mass="17.5"'), encoding="utf-8")
    assert system.read_bytes() != (study.parent / "ref" / "setup" / "system.xml").read_bytes()
    return place


def _killed(study: Path, setup_from: str) -> Path:
    """As a kill leaves it: no record of the run, only its config."""
    (study / "simulation" / "simulation_parameters.json").unlink()
    (study / "manifest.json").unlink()
    return _with(study, setup_from=setup_from, prepared_from=None)


def _runs_on(study: Path) -> str:
    record = json.loads((study / "segment-001" / "simulation" /
                         "simulation_parameters.json").read_text(encoding="utf-8"))
    return record["prepared_system"]["resolved"]


def test_a_killed_study_goes_on_with_the_system_it_was_run_from(copied, monkeypatch) -> None:
    """Not with whatever has its name where the resume is run, nor with an
    older `setup/` of its own."""
    other = _prepared_beside(copied, "elsewhere/ref")
    _prepared_beside(copied, "study")
    _killed(copied, "ref")
    monkeypatch.chdir(other.parent.parent)
    answer = resume.extend_study(copied, more_ns=0.0002)
    assert answer["ok"], answer.get("error")
    assert Path(_runs_on(copied)) == (copied.parent / "ref" / "setup").resolve()


def test_a_killed_rerun_from_a_bare_system_is_joined(copied) -> None:
    """Its record holds no pressure and its piece an unsealed resume, and the
    piece names the other system: said to be two studies once it had run."""
    _prepared_beside(copied, "study")
    side = copied / "simulation" / "checkpoint.chk.json"
    side.write_text(json.dumps({**json.loads(side.read_text(encoding="utf-8")),
                                "finished": False}), encoding="utf-8")
    _with(_killed(copied, "ref"), pressure_bar=None, ensemble=None,
          production_steps=None, duration_ns=0.0006)
    answer = resume.resume_study(copied)
    assert answer["ok"], answer.get("error")
    assert answer["joined"]["segments"] == [0, 1]


def test_a_manifest_of_an_earlier_run_is_not_of_this_one(copied) -> None:
    from fastmdxplora.simulation.pipeline import the_system_a_study_simulated

    other = _prepared_beside(copied, "ref2")
    (copied / "simulation" / "simulation_parameters.json").unlink()
    (copied / "simulation" / "checkpoint.chk.json").unlink()
    _with(copied, setup_from="ref2", prepared_from=None)
    assert "taken_from" in (copied / "manifest.json").read_text(encoding="utf-8")
    assert the_system_a_study_simulated(copied) == other.resolve()


def test_a_study_made_from_one_made_with_setup_from_is_followed(copied) -> None:
    from fastmdxplora.simulation.pipeline import the_system_a_study_simulated

    second = _with(_study(), setup_from=str(copied))
    assert the_system_a_study_simulated(second) == (copied.parent / "ref" / "setup").resolve()


def test_its_first_run_s_steps_may_stay_beside_a_total(asked) -> None:
    study = _with(_study(), production_steps=250_000, duration_ns=None)
    assert extend_as_configured(study, _more(
        study, {"extra_ns": None, "production_steps": 250_000, "duration_ns": 0.8}))["ok"]
    assert asked[0]["total_ns"] == 0.8


def test_two_systems_under_one_name_are_not_chosen_between(copied, monkeypatch) -> None:
    other = _prepared_beside(copied, "elsewhere/ref")
    _killed(copied, "ref")
    side = copied / "simulation" / "checkpoint.chk.json"
    record = json.loads(side.read_text(encoding="utf-8"))
    assert record["system_digest"]
    side.write_text(json.dumps({**record, "system_digest": None}), encoding="utf-8")
    monkeypatch.chdir(other.parent.parent)
    answer = resume.extend_study(copied, more_ns=0.0002)
    assert answer["ok"] is False and "different systems" in answer["error"]
    assert not list(copied.glob("segment-*"))


def test_a_checkpoint_is_not_loaded_into_another_system(copied) -> None:
    from fastmdxplora import FastMDXplora

    other = _prepared_beside(copied, "other")
    [result] = FastMDXplora(config_data={
        "systems": [{"id": "w", "system": "water.pdb"}], "include_phase": ["simulation"],
        "simulation": {"setup_from": str(other), "platform": "CPU", "minimize": False,
                       "nvt_steps": 0, "npt_steps": 0, "ensemble": "npt",
                       "production_steps": 100,
                       "resume_from": str(copied / "simulation" / "checkpoint.chk")}},
        output_dir=str(copied.parent / "raw")).explore()
    assert result.status == "error" and "another prepared system" in result.message


def test_a_resume_refused_for_its_system_moves_nothing(copied) -> None:
    import shutil

    _with(copied, production_steps=None, duration_ns=0.0008)
    piece = copied / "segment-001"
    (piece / "simulation").mkdir(parents=True)
    (piece / "simulation" / "production.dcd").write_bytes(b"")
    shutil.rmtree(copied.parent / "ref")
    answer = resume.resume_study(copied)
    assert answer["ok"] is False and "not there now" in answer["error"]
    assert piece.is_dir()
    assert "not there now" in resume.why_not_carried_on(copied)
    assert resume.extension_said(copied, more_ns=0.0002)[0] is False


def test_a_run_begun_again_finds_its_system_from_the_study(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    study = tmp_path / "a" / "study"
    place = tmp_path / "a" / "ref" / "setup"
    place.mkdir(parents=True)
    study.mkdir()
    for name in ("system.xml", "state.xml", "topology.pdb"):
        (place / name).write_text("x", encoding="utf-8")
    block = resume._named_from_the_study(study, {"setup_from": "ref", "prepared_from": "ref"})
    assert block == {"setup_from": str(place.resolve())}
    assert resume._named_from_the_study(study, {"setup_from": "gone"}) == {"setup_from": "gone"}


def test_a_join_reads_the_atoms_the_trajectory_holds(copied) -> None:
    """The queue's join took the whole system's topology, and a trajectory
    leaves the water out by default."""
    import shutil

    import mdtraj

    from fastmdxplora.analysis.joining import join_segments

    base = copied.parent / "queued"
    simulation = copied / "simulation"
    some = mdtraj.load(str(simulation / "production.dcd"),
                       top=str(simulation / "topology.pdb")).atom_slice(range(30))
    some.save_dcd(str(simulation / "production.dcd"))
    some[0].save_pdb(str(simulation / "trajectory_topology.pdb"))
    shutil.copytree(copied, base / "segment-000")
    answer = join_segments(base, base / "all.dcd")
    assert answer["frames"] == some.n_frames


def test_a_prepared_system_named_from_where_it_ran_is_found(tmp_path) -> None:
    """A run stopped before its record names it only as it was typed."""
    from fastmdxplora.simulation.pipeline import the_system_a_study_simulated

    study = _with(_study(), setup_from="ref")
    assert the_system_a_study_simulated(study) is None
    answer = resume.extend_study(study, more_ns=0.1)
    assert answer["ok"] is False and "prepared elsewhere, ref" in answer["error"]
    place = study.parent / "ref" / "setup"
    place.mkdir(parents=True)
    for name in ("system.xml", "state.xml", "topology.pdb"):
        (place / name).write_text("x", encoding="utf-8")
    assert the_system_a_study_simulated(study) == place.resolve()


@pytest.mark.parametrize("more", [False, True])
def test_a_killed_study_from_a_study_is_joined_from_any_folder(copied, tmp_path, monkeypatch,
                                                               more) -> None:
    """Its prepared system's study was found by the piece's record, and by the
    killed run only where the resume was run: all its production ran, then
    was said to be of two studies."""
    (copied.parent / "ref" / "resolved_config.yml").write_text(yaml.safe_dump(
        {"systems": [{"id": "w", "system": "water.pdb"}],
         "simulation": {"temperature_K": 300}}), encoding="utf-8")
    side = copied / "simulation" / "checkpoint.chk.json"
    side.write_text(json.dumps({**json.loads(side.read_text(encoding="utf-8")),
                                "finished": False}), encoding="utf-8")
    _with(_killed(copied, "ref"), production_steps=None, duration_ns=0.0006)
    monkeypatch.chdir(tmp_path)
    answer = (resume.extend_study(copied, more_ns=0.0002) if more
              else resume.resume_study(copied))
    assert answer["ok"], answer.get("error")
    assert answer["joined"]["segments"] == [0, 1]


def _setup_recorded(study: Path) -> Path:
    (study / "setup").mkdir()
    for name in ("system.xml", "state.xml", "topology.pdb"):
        (study / "setup" / name).write_text("x", encoding="utf-8")
    (study / "setup" / "setup_parameters.json").write_text(json.dumps({
        "parameters": {"solvent_padding_nm": 1.0, "forcefield": "auto"},
        "resolved": {"solvent_padding_nm": 1.2},
        "resolved_forcefield": {"name": "amber14"}}), encoding="utf-8")
    return study


def test_the_config_a_study_was_made_with_extends_it(asked) -> None:
    """Its record holds the padding setup grew, and `auto` as asked."""
    study = _setup_recorded(_study())
    for setup in ({"solvent_padding_nm": 1.0}, {"solvent_padding_nm": 1.2},
                  {"forcefield": "auto"}, {"forcefield": "amber14"}):
        assert extend_as_configured(study, _more(study, setup=setup))["ok"], setup
    for setup in ({"solvent_padding_nm": 1.5}, {"forcefield": "charmm36"}):
        assert not extend_as_configured(study, _more(study, setup=setup))["ok"], setup


def test_a_length_in_its_system_s_own_block_is_read(asked) -> None:
    study = _study()
    system = {"id": "s1", "system": "1L2Y", "simulation": {"duration_ns": 0.9}}
    answer = extend_as_configured(study, _more(study, systems=[system]))
    assert answer["refusal"]["code"] == "config.option.conflicting"
    assert extend_as_configured(study, _more(study, {"extra_ns": None}, systems=[system]))["ok"]
    assert asked[0]["total_ns"] == 0.9


def test_a_dry_run_after_a_piece_never_checkpointed_asks_what_the_run_asks() -> None:
    study = _study()
    (study / "segment-001" / "simulation").mkdir(parents=True)
    possible, said = resume.extension_said(study, more_ns=0.1)
    assert possible and said.startswith("Would set segment-001 aside")
    assert "to 600 ps of production in all" in said
    # A total already run, or a first piece whose checkpoint is gone.
    assert resume.extension_said(study, total_ns=0.5)[0] is False
    (study / "simulation" / "checkpoint.chk").unlink()
    assert resume.extension_said(study, more_ns=0.1)[0] is False
    assert (study / "segment-001").is_dir()


def test_a_segment_s_folder_gone_is_said_before_a_run(copied) -> None:
    import shutil

    for _ in range(2):
        assert resume.extend_study(copied, more_ns=0.0002)["ok"]
    shutil.rmtree(copied / "segment-001")
    answer = resume.extend_study(copied, more_ns=0.0002)
    assert answer["ok"] is False and answer["stage"] == "planning"
    assert "segment-001 is not in" in answer["error"]
    assert resume.extension_said(copied, more_ns=0.0002)[0] is False
    assert not (copied / "segment-003").exists()


def test_analyses_that_fail_are_not_said_to_be_run(copied, monkeypatch) -> None:
    """The report's or the analyses' failure was said as `the analyses and
    report were run`."""
    import fastmdxplora

    class Phase:
        name, status, refusal = "analysis", "error", {}

    class Run:
        status, message, phases = "error", "its system is another one now", [Phase()]

    class Study:
        def __init__(self, **_kwargs) -> None:
            pass

        def explore(self, **_kwargs):
            return [Run()]

    _with(copied, production_steps=200)
    config = yaml.safe_load((copied / "resolved_config.yml").read_text(encoding="utf-8"))
    config.pop("include_phase", None)
    (copied / "resolved_config.yml").write_text(yaml.safe_dump(config), encoding="utf-8")
    monkeypatch.setattr(fastmdxplora, "FastMDXplora", Study)
    answer = resume._carry_the_run_on(copied, {"study": str(copied)},
                                      standing=(False, None, False, None))
    assert answer["ok"] is False and answer["stage"] == "analysis"
    assert answer["error"] == "its system is another one now"


def test_a_gap_is_known_before_a_resume_is_offered(copied) -> None:
    import shutil

    for _ in range(2):
        assert resume.extend_study(copied, more_ns=0.0002)["ok"]
    shutil.move(copied / "segment-001", copied.parent / "out")
    _with(copied, production_steps=None, duration_ns=0.01)
    assert "segment-001 is not in" in resume.why_not_carried_on(copied)
    # Also where the last piece holds nothing to go on from: set aside, the
    # study would be carried on as though the missing one had never run.
    for name in ("checkpoint.chk", "state_final.xml"):
        (copied / "segment-002" / "simulation" / name).unlink()
    answer = resume._carry_the_run_on(copied, {"study": str(copied)},
                                      standing=(False, None, False, None))
    assert "segment-001 is not in" in answer["error"]
    assert "segment-001 is not in" in resume.extend_study(copied, more_ns=0.0002)["error"]
    assert (copied / "segment-002").is_dir()


def test_a_read_held_to_a_study_does_not_follow_its_prepared_system_out(copied) -> None:
    from fastmdxplora.analysis.joining import survey_segments
    from fastmdxplora.record_access import confined_records

    assert resume.extend_study(copied, more_ns=0.0002)["ok"]
    piece = copied / "segment-001"
    (piece / "simulation" / "simulation_parameters.json").unlink()
    _with(piece, setup_from="ref", prepared_from=None)
    home = copied.resolve()
    with confined_records(home, lambda path: path.is_relative_to(home)) as scope:
        assert len(survey_segments(home)) == 2
    assert not scope.denied


def test_a_sweep_stopped_in_its_first_run_goes_on_from_its_own_system(copied,
                                                                     monkeypatch) -> None:
    import shutil

    study = copied.parent / "sweep"
    (study / "runs").mkdir(parents=True)
    shutil.copytree(copied, study / "runs" / "a")
    _killed(study / "runs" / "a", "ref")
    other = _prepared_beside(copied, "elsewhere/ref")
    monkeypatch.chdir(other.parent.parent)
    block = resume._named_from_the_study(study, {"setup_from": "ref"})
    assert block == {"setup_from": str((copied.parent / "ref" / "setup").resolve())}


def test_a_resume_names_the_analyses_that_failed(tmp_path, capsys, monkeypatch) -> None:
    from fastmdxplora.cli.main import main

    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "analysis_manifest.json").write_text(json.dumps({"results": {
        "rmsd": {"status": "ok"}, "cluster": {"status": "error", "message": "needs 5 frames"},
        "rg": {"status": "error", "message": "rg: no atom is selected"}}}), encoding="utf-8")
    monkeypatch.setattr(resume, "resume_study", lambda study, **_: {
        "ok": True, "did": "analysed", "study": str(study)})
    assert main(["resume", str(tmp_path)]) == 0
    assert "1 of its analyses failed: rg (no atom is selected)." in capsys.readouterr().err
