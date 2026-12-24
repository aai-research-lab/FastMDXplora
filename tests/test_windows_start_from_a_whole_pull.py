"""The pull that seeds an umbrella's windows is whole, and of their ensemble.

Killed part way, it was taken as finished when the study was run again: any
trajectory would do. And it was run with the study's settings alone, so a
system with a temperature of its own was pulled at 300 K.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import fastmdxplora.batch.explorer as explorer_module
from fastmdxplora.batch.explorer import BatchExplorer
from fastmdxplora.simulation.seeding import cut_short, the_pull_s_settings

CV = {"collective_variable": "ligand_distance", "ligand_name": "BEN",
      "select_atoms": "resSeq 189 to 195 and name CA"}
PULL = {**CV, "from": 0.4, "to": 2.0}


def _pull(root: Path, *, step: int | None = None, finished: bool | None = None,
          begun: bool = True, frames: bool = True, state: bool = False,
          empty: bool = False) -> Path:
    simulation = root / "simulation"
    simulation.mkdir(parents=True)
    if frames:
        (simulation / "production.dcd").write_bytes(b"" if empty else b"frames")
    if begun:
        (simulation / "live_status.json").write_text("{}")
    if state:
        (simulation / "state_final.xml").write_text("<State/>")
    if step is not None:
        (simulation / "checkpoint.chk").write_bytes(b"state")
        side = {"stage": "production", "step": step}
        if finished is not None:
            side["finished"] = finished
        (simulation / "checkpoint.chk.json").write_text(json.dumps(side))
    return root


@pytest.mark.parametrize("made, said", [
    (dict(step=6000, finished=True), None),
    (dict(step=1600, finished=False), "stopped after step 1,600"),
    # An earlier version's checkpoint did not say.
    (dict(step=6000, state=True), None),
    (dict(step=1600), "stopped after step 1,600"),
    (dict(), "stopped before its first checkpoint"),
    (dict(frames=False), "stopped before its first checkpoint"),
    # A trajectory put there by hand.
    (dict(begun=False), None),
    # Killed as it opened its trajectory, or written over by another run.
    (dict(empty=True, step=6000, finished=True), "wrote no frame")])
def test_a_pull_that_did_not_end_is_told(tmp_path, made, said):
    pull = _pull(tmp_path / "pull", **made)
    assert cut_short(pull) == said
    assert explorer_module._a_pull_is_there(pull) is (said is None)


@pytest.mark.parametrize("name, record", [
    ("manifest.json", {"phases": [{"name": "simulation", "status": "ok"}]}),
    ("simulation/live_status.json", {"status": "completed"}),
    ("simulation/steered_work.json", {"work_kjmol": 1.0})])
def test_any_one_record_of_its_end_is_enough(tmp_path, name, record):
    pull = _pull(tmp_path / "pull", step=6000)
    assert cut_short(pull)
    (pull / name).write_text(json.dumps(record))
    assert cut_short(pull) is None and cut_short(pull / "simulation") is None
    assert cut_short(tmp_path / "nothing") is None


def _expanded(study: dict, own: dict | None = None) -> dict:
    return {"simulation": study, "systems": [
        {"id": f"window_{i:02d}", "system": "x.pdb", "simulation": {
            **study, **(own or {}), "umbrella": {
                **CV, "index": i, "centre": 0.4 + 0.1 * i, "force_constant": 3000.0}}}
        for i in range(2)]}


def _study(raw: dict, out: Path) -> BatchExplorer:
    explorer = BatchExplorer.__new__(BatchExplorer)
    explorer.output_dir, explorer.verbose, explorer.force = out, False, False
    explorer._raw = raw
    explorer._run_output_dir = lambda spec: out / "runs" / "window_00"
    window = {"simulation": raw["systems"][0]["simulation"]}
    explorer.run_specs = [SimpleNamespace(options=window, to_dict=lambda: {
        "run_id": "window_00", "system_id": "s", "system": "x.pdb", "sweep_values": {},
        "options": dict(window)})]
    return explorer


@pytest.fixture
def ran(monkeypatch):
    """What a pull was run with, stood in for, and seeds taken of anything."""
    seen: list[dict] = []

    def execute(spec, run_out, *_args, **_kwargs):
        seen.append(spec["options"]["simulation"])
        return SimpleNamespace(status="ok", message="")

    monkeypatch.setattr(explorer_module, "_execute_run", execute)
    monkeypatch.setattr("fastmdxplora.simulation.seeding.seed_windows",
                        lambda *_args, **_kwargs: [])
    return seen


def test_a_cut_pull_is_set_aside_and_run_again(tmp_path, ran, capsys):
    raw = _expanded({"duration_ns": 1, "steered": PULL})
    _pull(tmp_path / "seed_pull", step=1600, finished=False)
    (tmp_path / "seeds").mkdir()
    _study(raw, tmp_path)._maybe_seed_the_windows(tmp_path / "prepared")
    assert len(ran) == 1 and ran[0]["steered"] == PULL
    [aside] = (tmp_path / "superseded").iterdir()
    assert (aside / "simulation" / "production.dcd").is_file()
    assert not (tmp_path / "seed_pull").exists()
    assert "stopped after step 1,600" in capsys.readouterr().out


def test_a_pull_still_running_is_not_moved(tmp_path, ran, monkeypatch):
    from fastmdxplora.refusals import StudyError
    from fastmdxplora.simulation import resume

    pull = _pull(tmp_path / "seed_pull", step=1600, finished=False)
    monkeypatch.setattr(resume, "_still_running", lambda root: Path(root) == pull)
    with pytest.raises(StudyError, match="still running"):
        _study(_expanded({"duration_ns": 1, "steered": PULL}), tmp_path)._maybe_seed_the_windows(
            tmp_path / "prepared")
    assert (pull / "simulation" / "production.dcd").is_file() and ran == []


def test_a_pull_given_by_a_sweep_of_one_is_run(tmp_path, ran):
    (tmp_path / "seeds").mkdir()
    raw = {**_expanded({"duration_ns": 1}), "sweep": {"simulation.steered": [PULL]}}
    _study(raw, tmp_path)._maybe_seed_the_windows(tmp_path / "prepared")
    assert ran[0]["steered"] == PULL


def test_windows_that_never_used_a_cut_pull_are_not_said_to_have(tmp_path, ran, caplog,
                                                                  monkeypatch):
    import logging

    monkeypatch.setattr(logging.getLogger("fastmdxplora"), "propagate", True)
    _pull(tmp_path / "seed_pull", step=1600, finished=False)
    (tmp_path / "seeds" / "window-00").mkdir(parents=True)
    window = tmp_path / "runs" / "window_00" / "simulation"
    window.mkdir(parents=True)
    (window / "COLVAR").write_text("1 1\n")
    raw = _expanded({"duration_ns": 1, "steered": PULL})
    for began, said in (("seeds/window-00", True), ("prepared", False)):
        caplog.clear()
        (window / "simulation_parameters.json").write_text(json.dumps(
            {"parameters": {"setup_from": str(tmp_path / began)}}))
        _study(raw, tmp_path)._maybe_seed_the_windows(tmp_path / "prepared")
        assert ("from its last frames" in caplog.text) is said
    assert ran == []


@pytest.mark.parametrize("window_ran", [True, False])
def test_nothing_is_pulled_once_every_window_has_run(tmp_path, ran, window_ran):
    _pull(tmp_path / "seed_pull", step=1600, finished=False)
    (tmp_path / "seeds" / "window-00").mkdir(parents=True)
    if window_ran:
        (tmp_path / "runs" / "window_00" / "simulation").mkdir(parents=True)
        (tmp_path / "runs" / "window_00" / "simulation" / "COLVAR").write_text("1 1\n")
    given = _study(_expanded({"duration_ns": 1, "steered": PULL}), tmp_path
                   )._maybe_seed_the_windows(tmp_path / "prepared")
    assert (ran == []) is window_ran
    if window_ran:
        assert given == {0: str(tmp_path / "seeds" / "window-00")}


def test_the_pull_starts_in_the_system_its_windows_share(tmp_path):
    settings = the_pull_s_settings(_expanded(
        {"duration_ns": 1}, {"setup_from": "elsewhere", "device_index": "3", "timestep_fs": 1}))
    assert settings == {"duration_ns": 1, "timestep_fs": 1, "device_index": "3"}


def test_a_whole_pull_is_used_and_not_run_again(tmp_path, ran):
    _pull(tmp_path / "seed_pull", step=6000, finished=True)
    (tmp_path / "seeds").mkdir()
    _study(_expanded({"duration_ns": 1, "steered": PULL}), tmp_path)._maybe_seed_the_windows(
        tmp_path / "prepared")
    assert ran == [] and not (tmp_path / "superseded").exists()


def test_a_cut_pull_named_to_seed_from_is_refused(tmp_path, ran):
    from fastmdxplora.refusals import MissingResultError

    pull = _pull(tmp_path / "earlier", step=1600, finished=False)
    raw = _expanded({"duration_ns": 1})
    for entry in raw["systems"]:
        entry["simulation"]["umbrella"]["seed_from"] = str(pull)
    with pytest.raises(MissingResultError, match="stopped after step 1,600"):
        _study(raw, tmp_path / "out")._maybe_seed_the_windows(tmp_path / "prepared")
    assert (pull / "simulation" / "production.dcd").is_file()


def test_the_pull_runs_with_its_system_s_own_settings(tmp_path, ran):
    (tmp_path / "seeds").mkdir()
    raw = _expanded({"duration_ns": 5, "temperature_K": 300, "pressure_bar": 1.0,
                     "steered": PULL}, {"temperature_K": 340, "duration_ns": 2})
    _study(raw, tmp_path)._maybe_seed_the_windows(tmp_path / "prepared")
    [given] = ran
    assert (given["temperature_K"], given["duration_ns"], given["pressure_bar"]) == (340, 2, 1.0)
    assert "umbrella" not in given and given["save_selection"] == "all"


def test_a_pull_asked_for_in_the_system_s_own_block_is_run(tmp_path, ran):
    (tmp_path / "seeds").mkdir()
    _study(_expanded({"duration_ns": 1}, {"steered": PULL}), tmp_path)._maybe_seed_the_windows(
        tmp_path / "prepared")
    assert ran[0]["steered"] == PULL


def test_a_budget_prices_the_pull_as_it_runs(tmp_path):
    from fastmdxplora.agent.staged import _runs_of, _what_each_runs_on

    config = {"systems": [{"id": "s", "system": "x.pdb", "simulation": {
        "production_steps": 900, "platform": "CPU"}}],
        "simulation": {"production_steps": 100, "nvt_steps": 0, "npt_steps": 0,
                       "platform": "CUDA", "steered": PULL,
                       "umbrella": {**CV, "centres": [0.5, 0.6], "force_constant": 3000}}}
    runs, _ = _runs_of(config, tmp_path)
    assert [steps for _, _, steps in runs] == [900, 900, 900]
    assert _what_each_runs_on(config, 3, "", "") == [("CPU", "mixed")] * 3


def test_a_study_with_nothing_of_its_own_is_pulled_as_before():
    study = {"duration_ns": 5, "temperature_K": 310, "steered": PULL}
    assert the_pull_s_settings(_expanded(study)) == {"duration_ns": 5, "temperature_K": 310}


def test_a_study_stopped_in_its_pull_says_how_to_go_on(tmp_path):
    from fastmdxplora.simulation.resume import resume_study

    prepared = tmp_path / "s" / "shared_setup" / "setup"
    prepared.mkdir(parents=True)
    answer = resume_study(tmp_path / "s")
    assert not answer["ok"] and "again, with --force-overwrite" in answer["error"]
    for name in ("system.xml", "state.xml", "topology.pdb"):
        (prepared / name).write_text("x")
    assert "again: the system prepared is used" in resume_study(tmp_path / "s")["error"]


def test_windows_run_again_are_started_from_a_new_pull(tmp_path, ran):
    """Forced, every window is run again, at the centres asked for now: the old
    windows, still there, were taken as having run from their seeds."""
    _pull(tmp_path / "seed_pull", step=1600, finished=False)
    (tmp_path / "seeds" / "window-00").mkdir(parents=True)
    (tmp_path / "runs" / "window_00" / "simulation").mkdir(parents=True)
    (tmp_path / "runs" / "window_00" / "simulation" / "COLVAR").write_text("1 1\n")
    study = _study(_expanded({"duration_ns": 1, "steered": PULL}), tmp_path)
    study.force = True
    study._maybe_seed_the_windows(tmp_path / "prepared")
    assert len(ran) == 1 and any((tmp_path / "superseded").iterdir())


def _umbrella(tmp_path: Path, **simulation) -> BatchExplorer:
    study = _expanded({"duration_ns": 1, "steered": PULL, **simulation})
    study["systems"][0]["system"] = "x.pdb"
    explorer = _study(study, tmp_path / "s")
    explorer.rerun_windows, explorer.resume, explorer._listens = [], False, None
    for name in ("_refuse_to_overwrite_runs", "_make_way_for_every_run"):
        setattr(explorer, name, lambda *_a, **_k: None)
    explorer._stopping_rule = lambda: None
    explorer._past_the_ceiling_now = lambda _rule: []
    explorer._round_before_it_is_taken = lambda: None
    return explorer


@pytest.mark.parametrize("live", ["s/seed_pull", "s"])
def test_a_start_refused_for_a_live_run_leaves_the_study_s_record(tmp_path, monkeypatch, live):
    """The record of the process running the study was replaced by the refused
    one's and removed, and a forced start then took the pull."""
    from fastmdxplora.orchestrator import RUN_PROCESS_FILE
    from fastmdxplora.refusals import StudyError
    from fastmdxplora.simulation import resume

    explorer = _umbrella(tmp_path)
    monkeypatch.setattr(BatchExplorer, "_is_umbrella", True, raising=False)
    _pull(tmp_path / "s" / "seed_pull", step=1600, finished=False)
    record = tmp_path / "s" / RUN_PROCESS_FILE
    record.write_text('{"pid": 1, "of": "the first"}')
    monkeypatch.setattr(resume, "_still_running", lambda root: Path(root) == tmp_path / live)
    with pytest.raises(StudyError, match="still (running|going)"):
        explorer._run_every_run()
    assert record.read_text() == '{"pid": 1, "of": "the first"}'


def _on_another_machine(folder: Path) -> Path:
    import time

    from fastmdxplora.orchestrator import RUN_PROCESS_FILE

    record = folder / RUN_PROCESS_FILE
    record.write_text(json.dumps({"pid": 4, "host": "node17", "machine": "another",
                                  "boot_id": "another", "alive_at": time.time()}))
    return record


def test_a_pull_on_another_machine_says_what_can_be_done(tmp_path, ran):
    """It named `fastmdx resume --taken-over` for the pull, which is refused."""
    from fastmdxplora.refusals import StudyError

    raw = _expanded({"duration_ns": 1, "steered": PULL})
    pull = _pull(tmp_path / "seed_pull", step=1600, finished=False)
    _on_another_machine(pull)
    with pytest.raises(StudyError) as refused:
        _study(raw, tmp_path)._maybe_seed_the_windows(tmp_path / "prepared")
    said = str(refused.value)
    assert "node17" in said and "--taken-over" not in said and "move that folder out" in said
    # As it says.
    pull.rename(tmp_path / "elsewhere")
    (tmp_path / "seeds").mkdir()
    _study(raw, tmp_path)._maybe_seed_the_windows(tmp_path / "prepared")
    assert len(ran) == 1


def test_a_study_taken_over_takes_its_pull_too(tmp_path):
    from fastmdxplora.simulation.resume import resume_study

    record = _on_another_machine(_pull(tmp_path / "s" / "seed_pull", step=1600, finished=False))
    # Named by `setup_from`, its system is not in the study.
    assert "its config again: the system" in resume_study(tmp_path / "s", taken_over=True)["error"]
    assert not record.exists()


@pytest.mark.parametrize("study, own, seed", [
    (None, None, 1), (7, None, 7), (7, 9, 9), (7, 0, 1)])
def test_the_seeds_are_drawn_from_the_windows_own_seed(tmp_path, ran, monkeypatch, study, own, seed):
    given: dict = {}
    monkeypatch.setattr("fastmdxplora.simulation.seeding.seed_windows",
                        lambda *_a, **kw: given.update(kw) or [])
    (tmp_path / "seeds").mkdir()
    raw = _expanded({"duration_ns": 1, "steered": PULL,
                     **({} if study is None else {"random_seed": study})},
                    None if own is None else {"random_seed": own})
    _study(raw, tmp_path)._maybe_seed_the_windows(tmp_path / "prepared")
    assert given["random_seed"] == seed


@pytest.mark.parametrize("begun, said", [(False, "give `fastmdx explore` its config again"),
                                         (True, "fastmdx resume")])
def test_a_pull_that_failed_says_what_goes_on(tmp_path, monkeypatch, begun, said):
    from fastmdxplora.refusals import MissingResultError

    monkeypatch.setattr(explorer_module, "_execute_run", lambda *_a, **_k: SimpleNamespace(
        status="error", message="It blew up.", error=None))
    monkeypatch.setattr(explorer_module, "_was_stopped", lambda _result: False)
    if begun:
        (tmp_path / "batch_manifest.json").write_text("{}")
    with pytest.raises(MissingResultError) as failed:
        _study(_expanded({"duration_ns": 1, "steered": PULL}), tmp_path
               )._maybe_seed_the_windows(tmp_path / "prepared")
    assert said in str(failed.value)


@pytest.mark.parametrize("phases, seeded", [(["analysis"], False), (["simulation"], True)])
def test_analyses_made_again_pull_nothing(tmp_path, monkeypatch, phases, seeded):
    study = _study(_expanded({"duration_ns": 1, "steered": PULL, "setup_from": "p"}), tmp_path)
    monkeypatch.setattr(BatchExplorer, "_is_umbrella", True, raising=False)
    asked: list = []
    study._give_each_window_its_start = asked.append
    study._maybe_prepare_once(phases, None)
    assert bool(asked) is seeded


def test_a_pull_put_there_by_hand_with_its_plumed_files_is_whole(tmp_path):
    pull = _pull(tmp_path / "pull", begun=False)
    for name in ("steered.plumed", "COLVAR"):
        (pull / "simulation" / name).write_text("x")
    assert cut_short(pull) is None


@pytest.mark.parametrize("name", ["resolved_config.yml", "fastmdxplora.log"])
@pytest.mark.parametrize("frames", [True, False])
def test_a_pull_killed_early_with_no_telemetry_is_told(tmp_path, name, frames):
    pull = _pull(tmp_path / "pull", begun=False, frames=frames)
    (pull / name).write_text("x")
    assert cut_short(pull) == cut_short(pull / "simulation") == "stopped before its first checkpoint"
    (pull / "simulation" / "checkpoint.chk").write_bytes(b"state")
    (pull / "simulation" / "checkpoint.chk.json").write_text('{"finished": true}')
    assert cut_short(pull) is None


def test_a_stop_in_the_pull_names_what_goes_on(tmp_path, monkeypatch):
    import signal

    from fastmdxplora.simulation import runner

    said: list[str] = []
    monkeypatch.setattr(runner, "_say_stop", said.append)
    for record in (False, True):
        if record:
            (tmp_path / "resolved_config.yml").write_text("{}")
        runner._listen_afresh()
        listener = runner._StopInTheStudy(folder=tmp_path)
        listener.stage = "preparation"
        listener._note(signal.SIGTERM, None)
        assert ("`fastmdx resume`" in said[-1]) is record
        assert ("give `fastmdx explore` its config again" in said[-1]) is not record
