"""Each umbrella window begins from the start the pull made for it.

The explorer wrote a window's start under `prepared_from` and a run reads
`setup_from` first, so a study naming its prepared system with `setup_from`,
as the guide says to, began every window from the same structure.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from fastmdxplora.agent.staged import _runs_of
from fastmdxplora.batch import explorer as explorer_module
from fastmdxplora.batch.explorer import BatchExplorer
from fastmdxplora.orchestrator import RunResult
from fastmdxplora.simulation import seeding
from fastmdxplora.simulation.pipeline import _where_the_system_was_prepared


def _a_prepared_system(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("system.xml", "state.xml", "topology.pdb"):
        (folder / name).write_text("x", encoding="utf-8")
    return folder


@pytest.fixture
def began(monkeypatch, tmp_path) -> dict[str, Path]:
    """Where each window's simulation phase finds the system it begins from."""
    found: dict[str, Path] = {}
    out = tmp_path / "out"

    def run(spec, run_out, include, exclude, *args, **kwargs):
        run_out = Path(run_out)
        if include == ["setup"]:
            _a_prepared_system(run_out / "setup")
        elif spec["run_id"] != "seed-pull":
            params = spec["options"]["simulation"]
            found[spec["run_id"].replace("_", "-")] = _where_the_system_was_prepared(
                SimpleNamespace(output_dir=run_out),
                params.get("setup_from") or params.get("prepared_from"))[0]
            block = params["umbrella"]
            (run_out / "simulation").mkdir(parents=True, exist_ok=True)
            values = np.random.default_rng(block["index"]).normal(block["centre"], 0.035, 1500)
            (run_out / "simulation" / "COLVAR").write_text(
                "#! FIELDS time cv restraint.bias\n" + "\n".join(
                    f"{i} {v:.6f} 0.0" for i, v in enumerate(values)), encoding="utf-8")
            (run_out / "simulation" / "simulation_parameters.json").write_text(json.dumps(
                {"parameters": {"temperature_K": 300.0, "setup_from": params["setup_from"]}}),
                encoding="utf-8")
        return RunResult(run_id=spec["run_id"], system="181L", status="ok", output_dir=run_out)

    def seed(pull, prepared, centres, where, **kwargs):
        assert Path(prepared).name in ("prepared", "setup"), prepared
        return [SimpleNamespace(index=i, as_record=dict, directory=str(
            _a_prepared_system(Path(where) / f"window-{i:02d}"))) for i in range(len(centres))]

    monkeypatch.setattr(explorer_module, "_execute_run", run)
    monkeypatch.setattr(BatchExplorer, "_draw_pmf", lambda self, path: None)
    monkeypatch.setattr(BatchExplorer, "_maybe_build_comparison", lambda self: None)
    monkeypatch.setattr("fastmdxplora.simulation.seeding.seed_windows", seed)
    (out / "seeds").mkdir(parents=True)
    return found


PULL = {"collective_variable": "ligand_distance", "ligand_resname": "LIG", "site_selection": "resid 1", "from": 0.3, "to": 0.5}


def _config(**simulation) -> dict:
    return {"systems": [{"id": "s", "system": "181L"}], "simulation": {
        "umbrella": {"collective_variable": "ligand_distance", "ligand_resname": "LIG", "site_selection": "resid 1",
                     "centres": [0.3, 0.35, 0.4], "force_constant": 2000,
                     "bootstrap_resamples": 0}, **simulation}}


def _the_seeds(out: Path) -> dict[str, Path]:
    return {f"window-{i:02d}": out / "seeds" / f"window-{i:02d}" for i in range(3)}


@pytest.mark.parametrize("named", ["setup_from", "prepared_from", None])
@pytest.mark.parametrize("asked", ["steered", "seed_from"])
def test_whatever_names_the_prepared_system(tmp_path, began, named, asked) -> None:
    config = _config(**({named: str(_a_prepared_system(tmp_path / "prepared"))} if named else {}))
    if asked == "seed_from":
        config["simulation"]["umbrella"]["seed_from"] = str(tmp_path / "pull")
    else:
        config["simulation"]["steered"] = PULL
    BatchExplorer(config_data=config, output_dir=str(tmp_path / "out")).run()
    assert began == _the_seeds(tmp_path / "out")


def test_one_explorer_run_twice_seeds_them_twice(tmp_path, began) -> None:
    """The first run points its windows at their seeds; read back, window 0's
    was taken for the system all of them share."""
    batch = BatchExplorer(config_data=_config(
        setup_from=str(_a_prepared_system(tmp_path / "prepared")), steered=PULL),
        output_dir=str(tmp_path / "out"), force=True)
    batch.run()
    began.clear()
    batch.run()
    assert began == _the_seeds(tmp_path / "out")


@pytest.mark.parametrize("named", [True, False])
def test_a_record_written_from_the_windows_that_ran_is_carried_on(
        tmp_path, began, named) -> None:
    """`report --rerun` writes what each window ran into the study's record,
    its own seed as the system it simulated."""
    out = tmp_path / "out"
    prepared = _a_prepared_system(tmp_path / "prepared")
    batch = BatchExplorer(config_data=_config(
        steered=PULL, **({"setup_from": str(prepared)} if named else {})), output_dir=str(out))
    batch.run()
    record = copy.deepcopy(batch._raw)
    for entry, spec in zip(record["systems"], batch.run_specs):
        entry["simulation"] = copy.deepcopy(spec.options["simulation"])
        assert "seeds" in entry["simulation"]["setup_from"]
    began.clear()
    again = BatchExplorer(config_data=record, output_dir=str(out), force=True)
    again.run()             # the seeder is given the shared system, or refuses
    assert began == _the_seeds(out)


def _a_seed(folder: Path, prepared: Path | None) -> Path:
    from fastmdxplora.simulation.pipeline import prepared_system_reference

    _a_prepared_system(folder)
    if prepared is not None:
        (prepared / "setup_parameters.json").write_text("{}", encoding="utf-8")
        (folder / "seeded_from.json").write_text(json.dumps(
            prepared_system_reference(prepared, folder, prepared)), encoding="utf-8")
    return folder


@pytest.mark.parametrize("unused", [False, True])
@pytest.mark.parametrize("others", ["name it", "are seeds"])
def test_a_system_only_the_windows_name_is_not_prepared_again(
        tmp_path, began, monkeypatch, others, unused) -> None:
    """One window run again and the report made again: its seed beside the
    system the others name, and nothing in the study's own block. Another
    system was prepared, and one free energy held two boxes of water."""
    out, prepared = tmp_path / "out", _a_prepared_system(tmp_path / "prepared")
    record = copy.deepcopy(BatchExplorer(config_data=_config(steered=PULL),
                                         output_dir=str(out))._raw)
    for index, entry in enumerate(record["systems"]):
        seed = _a_seed(out / "seeds" / f"window-{index:02d}", prepared)
        entry["simulation"]["setup_from"] = str(
            seed if index == 0 or others == "are seeds" else prepared)
    if unused:              # prepared by 2.6.1 and simulated by no window
        _a_prepared_system(out / "shared_setup" / "setup")
    given: list[Path] = []
    seed_windows = seeding.seed_windows
    monkeypatch.setattr(seeding, "seed_windows", lambda pull, system, *args, **kwargs: (
        given.append(Path(system)) or seed_windows(pull, system, *args, **kwargs)))
    BatchExplorer(config_data=record, output_dir=str(out)).run()
    assert began == _the_seeds(out) and given == [prepared]
    assert (out / "shared_setup").exists() is unused


def test_a_seed_whose_system_is_gone_is_not_given_the_unused_one(tmp_path) -> None:
    out, prepared = tmp_path / "out", _a_prepared_system(tmp_path / "prepared")
    record = copy.deepcopy(BatchExplorer(config_data=_config(), output_dir=str(out))._raw)
    for index, entry in enumerate(record["systems"]):
        entry["simulation"]["setup_from"] = str(
            _a_seed(out / "seeds" / f"window-{index:02d}", prepared))
    _a_prepared_system(out / "shared_setup" / "setup")
    prepared.rename(tmp_path / "moved away")
    batch = BatchExplorer(config_data=record, output_dir=str(out))
    assert "seeds/window-00" in batch._windows_share()["setup_from"]


def test_a_seed_of_the_system_the_study_prepared_names_none(tmp_path) -> None:
    """The study finds that one, and a forced run prepares it again."""
    out = tmp_path / "out"
    shared = _a_prepared_system(out / "shared_setup" / "setup")
    record = copy.deepcopy(BatchExplorer(config_data=_config(), output_dir=str(out))._raw)
    for index, entry in enumerate(record["systems"]):
        entry["simulation"]["setup_from"] = str(
            _a_seed(out / "seeds" / f"window-{index:02d}", shared))
    batch = BatchExplorer(config_data=record, output_dir=str(out))
    assert "setup_from" not in batch._windows_share()


def test_a_seed_that_does_not_say_what_it_was_made_from_is_not_replaced(tmp_path) -> None:
    """The record is read, and no other system is prepared in its place."""
    record = copy.deepcopy(BatchExplorer(config_data=_config(),
                                         output_dir=str(tmp_path / "out"))._raw)
    for index, entry in enumerate(record["systems"]):
        entry["simulation"]["setup_from"] = str(
            _a_seed(tmp_path / "other" / "seeds" / f"window-{index:02d}", None))
    batch = BatchExplorer(config_data=record, output_dir=str(tmp_path / "again"))
    assert "seeds/window-00" in batch._windows_share()["setup_from"]


def test_a_study_that_named_another_s_system_can_be_named(tmp_path, began) -> None:
    prepared, first = _a_prepared_system(tmp_path / "prepared"), tmp_path / "first"
    first.mkdir()
    (first / "resolved_config.yml").write_text(
        f"simulation:\n  setup_from: {prepared}\n", encoding="utf-8")
    config = _config(setup_from=str(first))
    plan = BatchExplorer(config_data=copy.deepcopy(config), output_dir=str(tmp_path / "plan"))
    assert str(prepared) in plan._what_setup_would_do(plan.run_specs[0], ["setup"])[1]
    runs, _ = _runs_of(copy.deepcopy(config), tmp_path / "plan")
    assert {where for _, where, _ in runs} == {prepared}
    BatchExplorer(config_data=config, output_dir=str(tmp_path / "out")).run()
    assert set(began.values()) == {prepared} and len(began) == 3


def test_windows_an_earlier_version_began_elsewhere_are_said(tmp_path, began, capsys) -> None:
    from fastmdxplora.simulation.umbrella import said_of_starts_not_used

    out = tmp_path / "out"
    config = _config(setup_from=str(_a_prepared_system(tmp_path / "prepared")), steered=PULL)
    BatchExplorer(config_data=copy.deepcopy(config), output_dir=str(out)).run()
    assert "not_from_their_seeds" not in json.loads((out / "pmf.json").read_text())
    for index in (0, 2):
        record = next((out / "runs").glob(f"window?{index:02d}")) / "simulation" \
            / "simulation_parameters.json"
        record.write_text(json.dumps({"parameters": {
            "temperature_K": 300.0, "setup_from": str(tmp_path / "prepared"),
            "prepared_from": str(out / "seeds" / f"window-{index:02d}")}}), encoding="utf-8")
    batch = BatchExplorer(config_data=config, output_dir=str(out))
    capsys.readouterr()
    batch._maybe_build_pmf()
    record = json.loads((out / "pmf.json").read_text(encoding="utf-8"))
    assert record["not_from_their_seeds"] == [0, 2] and record["pmf"] is not None
    assert "--rerun-window 0 2`" in said_of_starts_not_used(record, out)
    assert "--output '/my studies/a' " in said_of_starts_not_used(record, "/my studies/a")
    assert "Windows 0 2 did not begin" in capsys.readouterr().out


def _astray(out: Path, config: dict) -> list[int]:
    BatchExplorer(config_data=copy.deepcopy(config), output_dir=str(out))._maybe_build_pmf()
    return json.loads((out / "pmf.json").read_text(encoding="utf-8")).get(
        "not_from_their_seeds", [])


def test_a_window_cut_short_is_judged_by_the_config_it_began_with(tmp_path, began) -> None:
    out, prepared = tmp_path / "out", _a_prepared_system(tmp_path / "prepared")
    config = _config(setup_from=str(prepared), steered=PULL)
    BatchExplorer(config_data=copy.deepcopy(config), output_dir=str(out)).run()
    run = next((out / "runs").glob("window?01"))
    (run / "simulation" / "simulation_parameters.json").unlink()
    (run / "resolved_config.yml").write_text(
        f"simulation:\n  setup_from: {prepared}\n", encoding="utf-8")
    assert _astray(out, config) == [1]
    (run / "resolved_config.yml").write_text(
        "simulation:\n  setup_from: 'C:\\old\\seeds\\window-01'\n", encoding="utf-8")
    assert _astray(out, config) == []


def test_seeds_left_by_an_earlier_run_are_not_asked_for(tmp_path, began) -> None:
    out = tmp_path / "out"
    named = {"setup_from": str(_a_prepared_system(tmp_path / "prepared"))}
    BatchExplorer(config_data=_config(**named, steered=PULL), output_dir=str(out)).run()
    BatchExplorer(config_data=_config(**named), output_dir=str(out), force=True).run()
    assert set(began.values()) == {tmp_path / "prepared"}
    assert _astray(out, _config(**named)) == []


def test_a_swept_study_s_fix_says_its_windows_ignored_the_pull(tmp_path, began,
                                                                monkeypatch) -> None:
    from fastmdxplora.remedies import remedies_of
    from fastmdxplora.simulation import umbrella

    out, prepared = tmp_path / "out", _a_prepared_system(tmp_path / "prepared")
    config = _config(setup_from=str(prepared), steered=PULL)
    config["sweep"] = {"simulation.random_seed": [1, 2]}
    monkeypatch.setattr(umbrella, "check_one_set_of_windows", lambda runs: None)
    BatchExplorer(config_data=copy.deepcopy(config), output_dir=str(out)).run()
    for record in out.glob("runs/*/simulation/simulation_parameters.json"):
        record.write_text(json.dumps({"parameters": {"setup_from": str(prepared)}}),
                          encoding="utf-8")
    assert _astray(out, config) == [0, 1, 2]
    fix = next(r.fix for r in remedies_of(out) if r.where == "the free energy")
    assert "did not begin from the starts its pull made" in fix


@pytest.mark.parametrize("named", [True, False])
def test_a_window_not_begun_is_carried_on_after_a_report(tmp_path, began, named) -> None:
    """Killed before its last window, its report written and carried on, that
    window's record held the study's pull and the shared system: refused as
    steered and held in a window at once, for good."""
    out = tmp_path / "out"
    config = _config(steered=PULL, **(
        {"setup_from": str(_a_prepared_system(tmp_path / "prepared"))} if named else {}))
    BatchExplorer(config_data=copy.deepcopy(config), output_dir=str(out)).run()
    runs = sorted((out / "runs").iterdir())
    # One began elsewhere, as an earlier version began it, and keeps saying so.
    (runs[1] / "resolved_config.yml").write_text(
        "simulation:\n  setup_from: /elsewhere\n", encoding="utf-8")
    runs[2].rename(tmp_path / "never begun")
    batch = BatchExplorer(config_data=copy.deepcopy(config), output_dir=str(out))
    assert batch._maybe_prepare_once(["report"], None) is None
    held = [spec.options["simulation"] for spec in batch.run_specs]
    assert not any("steered" in one for one in held)
    assert held[1]["setup_from"] == held[1]["prepared_from"] == "/elsewhere"
    assert held[2]["setup_from"] == str(out / "seeds" / "window-02")


@pytest.mark.parametrize("left", [None, "steered: {to: 0.5}\n  setup_from: {shared}"])
@pytest.mark.parametrize("seeded", [True, False])
def test_a_window_not_begun_is_given_what_the_others_have(tmp_path, began, seeded, left) -> None:
    """With no pull and no system named, it was given nothing, and prepared a
    system of its own: another box of water, recombined with the others."""
    out = tmp_path / "out"
    config = _config(**({"steered": PULL} if seeded else {}))
    BatchExplorer(config_data=copy.deepcopy(config), output_dir=str(out)).run()
    shared = out / "shared_setup" / "setup"
    run = sorted((out / "runs").iterdir())[2]
    run.rename(tmp_path / "never begun")
    if left:            # by a report an earlier version wrote
        run.mkdir()
        (run / "resolved_config.yml").write_text(
            "simulation:\n  " + left.replace("{shared}", str(shared)) + "\n", encoding="utf-8")
    batch = BatchExplorer(config_data=copy.deepcopy(config), output_dir=str(out))
    batch._maybe_prepare_once(["report"], None)
    start = batch.run_specs[2].options["simulation"]["setup_from"]
    assert start == str(out / "seeds" / "window-02" if seeded else shared)


def test_a_window_named_stays_where_the_study_is_still_running(tmp_path, began, monkeypatch) -> None:
    from fastmdxplora.refusals import StudyError
    from fastmdxplora.simulation import resume

    out = tmp_path / "out"
    config = _config(setup_from=str(_a_prepared_system(tmp_path / "prepared")))
    BatchExplorer(config_data=copy.deepcopy(config), output_dir=str(out)).run()
    before = sorted(path.name for path in (out / "runs").iterdir())
    monkeypatch.setattr(resume, "_still_running", lambda root: Path(root) == out)
    with pytest.raises(StudyError, match="still going"):
        BatchExplorer(config_data=config, output_dir=str(out), rerun_windows=[1]).run()
    assert sorted(path.name for path in (out / "runs").iterdir()) == before
    assert not (out / "superseded").exists()


@pytest.mark.parametrize("shared", [True, False])
def test_windows_of_another_system_are_said(tmp_path, began, capsys, shared) -> None:
    """A study moved and resumed by 2.6.2 could hold windows of another study's
    system, and its free energy was given with no word."""
    from fastmdxplora.gui.records_answer import _windows_mixed

    out = tmp_path / "out"
    BatchExplorer(config_data=_config(), output_dir=str(out)).run()
    runs = sorted((out / "runs").glob("window*"))
    held = [(out / "shared_setup" / "setup" / "topology.pdb", 5 if shared else 9)]
    held += [(run / "simulation" / "topology.pdb", n) for run, n in zip(runs, (5, 8, 5))]
    for file, atoms in held:
        file.write_text("CRYST1\n" + "ATOM  \n" * (atoms - 1) + "HETATM\nEND\n", encoding="utf-8")
    capsys.readouterr()
    BatchExplorer(config_data=_config(), output_dir=str(out))._maybe_build_pmf()
    said = capsys.readouterr().out
    assert "Window 1 simulated another system, of 8 atoms, than the rest, of 5" in said
    assert ("--rerun-window 1`" in said) is shared
    assert "Window 1 simulated another system" in _windows_mixed(out)
    held[2][0].write_text("ATOM  \n" * 5, encoding="utf-8")
    BatchExplorer(config_data=_config(), output_dir=str(out))._maybe_build_pmf()
    assert "another system" not in capsys.readouterr().out and not _windows_mixed(out)
