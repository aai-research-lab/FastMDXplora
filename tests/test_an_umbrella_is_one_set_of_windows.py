"""An umbrella study is one set of windows and gives one free energy.

A sweep over an umbrella ran every window once for each value and made the
study's one free energy of the last value's windows alone, recombined at the
study's temperature: two temperatures gave one barrier, from the second's
runs, at neither's conditions, and seeds swept as replicas gave the last
seed's. Nothing said so.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest

from fastmdxplora.batch import explorer as explorer_module
from fastmdxplora.batch.explorer import BatchExplorer
from fastmdxplora.config import validate_config
from fastmdxplora.config.loader import ConfigError
from fastmdxplora.orchestrator import RunResult
from fastmdxplora.simulation import umbrella as umbrella_module

R = 0.008314462618
CENTRES = [0.3, 0.35, 0.4, 0.45, 0.5]
#: The curve the stand-in windows are drawn from, per kelvin, so that windows
#: at two temperatures sample two different free energies, both known.
PER_KELVIN = 0.02


def _config(root: Path, **more) -> dict:
    prepared = root / "prepared"
    prepared.mkdir(exist_ok=True)
    for name in ("system.xml", "state.xml", "topology.pdb"):
        (prepared / name).write_text("x", encoding="utf-8")
    simulation = {"setup_from": str(prepared), "umbrella": {
        "collective_variable": "torsion", "selection": "index 4 6 8 14",
        "centres": CENTRES, "force_constant": 2000, "bootstrap_resamples": 0}}
    simulation.update(more.pop("simulation", {}))
    return {"systems": [{"id": "s", "system": "181L"}], "simulation": simulation, **more}


def _slope(kelvin: float) -> float:
    """dF/dx of the made-up surface at this temperature, kJ/mol per rad."""
    return PER_KELVIN * 1000.0 * (kelvin - 280.0) / 20.0


def _stand_in(ran: list[dict]):
    """Each window drawn from its exact biased density: a line of the slope
    its temperature gives, under its own spring."""
    def run(spec, run_out, include, exclude, verbose, device, quiet=True,
            force=False, resume=False):
        out = Path(run_out)
        given = spec["options"]["simulation"]
        if resume and (out / "simulation" / "COLVAR").is_file():
            return RunResult(run_id=spec["run_id"], system="181L", status="ok",
                             output_dir=out, message="resumed: nothing")
        ran.append({"run_id": spec["run_id"], **given})
        block, kelvin = given["umbrella"], float(given.get("temperature_K") or 300.0)
        k = float(block["force_constant"])
        folder = out / "simulation"
        folder.mkdir(parents=True, exist_ok=True)
        rng = np.random.default_rng(int(block["index"]) + int(kelvin))
        values = rng.normal(float(block["centre"]) - _slope(kelvin) / k,
                            (R * kelvin / k) ** 0.5, 6000)
        (folder / "COLVAR").write_text(
            "#! FIELDS time cv restraint.bias\n"
            + "\n".join(f"{i * 0.1:.1f} {v:.6f} 0.0" for i, v in enumerate(values)),
            encoding="utf-8")
        (folder / "umbrella_window.json").write_text(json.dumps(
            {key: block[key] for key in ("index", "centre", "force_constant")}),
            encoding="utf-8")
        (folder / "simulation_parameters.json").write_text(json.dumps(
            {"parameters": {"temperature_K": kelvin}}), encoding="utf-8")
        return RunResult(run_id=spec["run_id"], system="181L", status="ok", output_dir=out,
                         sweep_values=spec.get("sweep_values") or {})
    return run


@pytest.fixture
def ran(monkeypatch) -> list[dict]:
    started: list[dict] = []
    monkeypatch.setattr(explorer_module, "_execute_run", _stand_in(started))
    monkeypatch.setattr(BatchExplorer, "_draw_pmf", lambda self, path: None)
    return started


def _pmf(out: Path) -> dict:
    return json.loads((out / "pmf.json").read_text(encoding="utf-8"))


def _fitted_slope(record: dict) -> float:
    x = np.array(record["pmf"]["coordinate"], float)
    y = np.array([np.nan if v is None else v for v in record["pmf"]["free_energy_kjmol"]], float)
    held = np.isfinite(y) & (x > 0.31) & (x < 0.49)
    return float(np.polyfit(x[held], y[held], 1)[0])


class TestASweepIsRefusedBeforeAnythingRuns:

    @pytest.mark.parametrize("sweep, said", [
        ({"simulation.temperature_K": [300, 340]}, "simulation.temperature_K (300 and 340)"),
        ({"simulation.random_seed": [1, 2, 3]}, "simulation.random_seed (1, 2 and 3)"),
    ])
    def test_and_says_what_is_swept(self, tmp_path, ran, sweep, said) -> None:
        out = tmp_path / "out"
        with pytest.raises(ConfigError) as refused:
            BatchExplorer(config_data=_config(tmp_path, sweep=sweep), output_dir=str(out))
        assert said in str(refused.value) and "study of its own" in str(refused.value)
        assert "one prepared system" in str(refused.value)
        assert refused.value.refusal.code == "config.option.conflicting"
        assert not ran and not out.exists()

    def test_only_a_sweep_of_seeds_is_called_replicas(self, tmp_path) -> None:
        def told(sweep) -> str:
            with pytest.raises(ConfigError) as refused:
                validate_config(_config(tmp_path, sweep=sweep), require_systems=True)
            return str(refused.value)

        assert "replicas" in told({"simulation.random_seed": [1, 2]})
        assert "replicas" not in told({"simulation.temperature_K": [300, 340]})

    def test_two_axes_are_combinations_and_an_analysis_s_is_no_free_energy(
            self, tmp_path) -> None:
        def told(sweep) -> str:
            with pytest.raises(ConfigError) as refused:
                validate_config(_config(tmp_path, sweep=sweep), require_systems=True)
            return str(refused.value)

        assert "4 free energies, one for each combination of values" in told(
            {"simulation.temperature_K": [300, 340], "simulation.random_seed": [1, 2]})
        said = told({"analysis.stride": [1, 2]})
        assert "every window 2 times" in said and "free energies" not in said
        # Prepared differently, they cannot share one system.
        assert "one prepared system" not in told({"setup.ph": [6.0, 7.4]})

    def test_a_config_opened_to_be_edited_is_not_refused(self, tmp_path) -> None:
        validate_config(_config(tmp_path, sweep={"simulation.temperature_K": [300, 340]}),
                        being_built=True)

    def test_a_record_of_one_is_still_read(self, tmp_path) -> None:
        swept = _config(tmp_path, sweep={"simulation.temperature_K": [300, 340]})
        validate_config(dict(swept), require_systems=True, as_record=True)
        validate_config(dict(swept), require_systems=True, phases=["report"])

    def test_a_block_swept_is_refused(self, tmp_path) -> None:
        config = _config(tmp_path)
        block = config["simulation"].pop("umbrella")
        config["sweep"] = {"simulation.umbrella": [block, {**block, "force_constant": 3000}]}
        with pytest.raises(ConfigError, match="umbrella block is swept"):
            validate_config(config, require_systems=True)


class TestTheTemperatureIsTheWindowsOwn:

    def _slope_of(self, tmp_path, config) -> float:
        out = tmp_path / "out"
        BatchExplorer(config_data=config, output_dir=str(out)).run()
        record = _pmf(out)
        assert not record.get("refused"), record["refused"]
        assert record["temperature_K"] == 340
        return _fitted_slope(record)

    def test_where_a_sweep_of_one_value_gives_it(self, tmp_path, ran) -> None:
        found = self._slope_of(tmp_path, _config(
            tmp_path, sweep={"simulation.temperature_K": [340]}))
        assert found == pytest.approx(_slope(340), rel=0.03)

    def test_where_its_system_s_block_gives_it(self, tmp_path, ran) -> None:
        config = _config(tmp_path)
        config["systems"][0]["simulation"] = {"temperature_K": 340}
        assert self._slope_of(tmp_path, config) == pytest.approx(_slope(340), rel=0.03)


class TestThePullRunsAsTheWindowsDo:

    @pytest.mark.parametrize("where", ["system", "sweep"])
    def test_at_their_temperature_and_seed(self, tmp_path, ran, monkeypatch, where) -> None:
        given = {"temperature_K": 330, "random_seed": 7}
        config = _config(tmp_path, simulation={
            "umbrella": {"collective_variable": "ligand_distance", "ligand_resname": "LIG", "site_selection": "resid 1", "centres": CENTRES, "force_constant": 2000, "bootstrap_resamples": 0},
            "temperature_K": 300,
            "steered": {"collective_variable": "ligand_distance", "ligand_resname": "LIG", "site_selection": "resid 1",
                        "from": 0.3, "to": 0.5}})
        if where == "system":
            config["systems"][0]["simulation"] = given
        else:
            config["sweep"] = {f"simulation.{key}": [value] for key, value in given.items()}
        seeded: dict = {}
        monkeypatch.setattr("fastmdxplora.simulation.seeding.seed_windows",
                            lambda *args, **kw: seeded.update(kw) or [])
        (tmp_path / "out" / "seeds").mkdir(parents=True)
        pulls: list[dict] = []
        real = explorer_module._execute_run

        def run(spec, *args, **kwargs):
            if spec["run_id"] == "seed-pull":
                pulls.append(spec["options"]["simulation"])
                return RunResult(run_id="seed-pull", system="181L", status="ok",
                                 output_dir=Path(args[0]))
            return real(spec, *args, **kwargs)

        monkeypatch.setattr(explorer_module, "_execute_run", run)
        BatchExplorer(config_data=config, output_dir=str(tmp_path / "out")).run()
        assert [pull["temperature_K"] for pull in pulls] == [330]
        assert pulls[0]["random_seed"] == 7 and "umbrella" not in pulls[0]
        assert pulls[0]["steered"]["to"] == 0.5
        # The dry run, the budget and the GPU count read the same pull.
        import copy

        from fastmdxplora.agent.staged import _runs_of
        from fastmdxplora.gui.preview import _run_plan
        from fastmdxplora.remote.send import _runs_of as sent

        own = {**given, "production_steps": 1234, "device_index": "1"}
        if where == "system":
            config["systems"][0]["simulation"] = own
        else:
            config["sweep"] = {f"simulation.{key}": [value] for key, value in own.items()}
        *_, (name, _, steps) = _runs_of(copy.deepcopy(config), tmp_path / "out")[0]
        assert name == "the pull that seeds the windows"
        assert steps == _runs_of(copy.deepcopy(config), tmp_path / "out")[0][0][2]
        planned = _run_plan(copy.deepcopy(config))
        assert len(planned) == 6 and planned[-1][1]["production_steps"] == 1234
        assert set(sent(copy.deepcopy(config), 4).named) == {1}
        assert (seeded["temperature_K"], seeded["random_seed"]) == (330, 7)


class TestAnUmbrellaInItsSystemsOwnBlock:

    def test_is_expanded_into_its_windows(self, tmp_path, ran) -> None:
        config = _config(tmp_path)
        config["systems"][0]["simulation"] = {
            "umbrella": config["simulation"].pop("umbrella"), "temperature_K": 340}
        out = tmp_path / "out"
        BatchExplorer(config_data=config, output_dir=str(out)).run()
        assert sorted(run["umbrella"]["index"] for run in ran) == [0, 1, 2, 3, 4]
        assert _pmf(out)["temperature_K"] == 340

    def test_with_all_that_is_beside_it(self, tmp_path, ran) -> None:
        """A `setup_from` there was not used, and another system was prepared."""
        config = _config(tmp_path)
        config["systems"][0]["simulation"] = config.pop("simulation")
        named = config["systems"][0]["simulation"]["setup_from"]
        BatchExplorer(config_data=config, output_dir=str(tmp_path / "out")).run()
        assert len(ran) == 5 and {run["prepared_from"] for run in ran} == {named}
        assert not (tmp_path / "out" / "shared_setup").exists()

    def test_beside_the_same_one_is_read_once(self, tmp_path) -> None:
        config = _config(tmp_path)
        same = dict(config["simulation"]["umbrella"])
        same["centers"] = same.pop("centres")
        config["systems"][0]["simulation"] = {"umbrella": same}
        validate_config(config, require_systems=True)
        assert len(config["systems"]) == 5

    def test_beside_another_is_refused(self, tmp_path) -> None:
        config = _config(tmp_path)
        config["systems"][0]["simulation"] = {"umbrella": {"force_constant": 3000}}
        with pytest.raises(ConfigError, match="Write it once, whole"):
            validate_config(config, require_systems=True)

    def test_of_several_is_refused(self, tmp_path) -> None:
        config = _config(tmp_path)
        config["systems"][0]["simulation"] = {"umbrella": config["simulation"].pop("umbrella")}
        config["systems"].append({"id": "other", "system": "1L2Y"})
        with pytest.raises(ConfigError, match="belongs to one system"):
            validate_config(config, require_systems=True)


@pytest.fixture
def begun_before(tmp_path, ran, monkeypatch) -> Path:
    """A swept umbrella study as 2.6.1 left it: every run finished, and one
    free energy, of the last value's windows, at the study's 300 K."""
    out = tmp_path / "older"
    monkeypatch.setattr(umbrella_module, "check_one_set_of_windows", lambda runs: None)
    config = _config(tmp_path, sweep={"simulation.temperature_K": [300, 340]})
    BatchExplorer(config_data=config, output_dir=str(out)).run()
    monkeypatch.undo()
    assert len(ran) == 10
    planned = json.loads((out / "batch_manifest.json").read_text(encoding="utf-8"))["planned"]
    last = [run for run in planned if run["sweep_values"]["simulation.temperature_K"] == 340]
    held = [run["options"]["simulation"] for run in last]
    plan = umbrella_module.plan_from_runs(held)
    samples = umbrella_module.collect_samples(
        {one["umbrella"]["index"]: out / "runs" / run["run_id"]
         for one, run in zip(held, last)})
    record = umbrella_module.compute_pmf(samples, plan, temperature_K=300.0,
                                         bootstrap_resamples=0)
    (out / "pmf.json").write_text(json.dumps(record, default=float), encoding="utf-8")
    return out


class TestAStudyBegunBefore:

    def test_finishes_its_runs_and_gives_no_free_energy(self, tmp_path, begun_before,
                                                        monkeypatch) -> None:
        started: list[dict] = []
        monkeypatch.setattr(explorer_module, "_execute_run", _stand_in(started))
        gone = next((begun_before / "runs").glob("window-03*340*"))
        (gone / "simulation" / "COLVAR").unlink()
        config = _config(tmp_path, sweep={"simulation.temperature_K": [300, 340]})
        BatchExplorer(config_data=config, output_dir=str(begun_before), resume=True).run()
        assert [run["run_id"] for run in started] == [gone.name]
        record = _pmf(begun_before)
        assert record["pmf"] is None
        assert "simulation.temperature_K (300 and 340)" in record["refused"]

    def test_the_free_energy_it_saved_is_shown_by_nothing(self, begun_before) -> None:
        from fastmdxplora.analysis.pmf import PMF
        from fastmdxplora.batch.compare import _umbrella_barrier, _umbrella_result
        from fastmdxplora.gui.records_answer import _free_energy
        from fastmdxplora.remedies import remedies_of

        assert _pmf(begun_before)["pmf"] is not None
        drawn, refused = _umbrella_result(begun_before / "comparison" / "comparison_report.md")
        assert drawn is None and "several free energies" in refused
        assert _umbrella_barrier(
            begun_before / "comparison" / "comparison_report.md") is None
        assert "gave no free energy" in _free_energy(begun_before)
        assert PMF(output_dir=begun_before / "free_energy").run(None).status != "ok"
        said = [remedy for remedy in remedies_of(begun_before)
                if remedy.where == "the free energy"]
        assert len(said) == 1 and "docs/studies.md" in said[0].fix and not said[0].command
        self._shown_by_no_page(begun_before)

    def _shown_by_no_page(self, study: Path) -> None:
        from fastmdxplora.gui.files_page import files_model
        from fastmdxplora.gui.report_page import _study_of_runs_payload
        from fastmdxplora.gui.workspace import card_of

        report = study / "comparison" / "comparison_report.md"
        report.parent.mkdir(exist_ok=True)
        report.write_text("# Runs\n\nBarrier: 9.3 kJ/mol\n", encoding="utf-8")
        page = _study_of_runs_payload(study)["html"]
        assert page.index("is withheld") < page.index("Barrier: 9.3")
        assert f"fastmdx report --output {study} --rerun" in page
        # Refused since, with the comparison not written again.
        record = json.loads((study / "pmf.json").read_text(encoding="utf-8"))
        (study / "pmf.json").write_text(json.dumps(
            {**record, "pmf": None, "refused": "Refused since."}), encoding="utf-8")
        assert "Refused since." in _study_of_runs_payload(study)["html"]
        (study / "pmf.json").write_text(json.dumps(record), encoding="utf-8")
        assert "several" not in str(card_of(study)["free_energy"].get("recombined"))
        assert "once for each value" in card_of(study)["free_energy"]["refused"]
        model = files_model(study, [{"path": "free_energy/pmf/pmf.png", "size": 1}])
        assert "Free energy (withheld)" in json.dumps(model, default=str)

    def test_nor_one_saved_before_each_run_s_settings_were(self, begun_before) -> None:
        """Before 2.5.7 the study's record names its runs and not their settings."""
        path = begun_before / "batch_manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        del manifest["planned"]
        path.write_text(json.dumps(manifest), encoding="utf-8")
        read = umbrella_module.free_energy_as_read(begun_before, _pmf(begun_before))
        assert read["withheld"] and "(300 and 340)" in read["refused"]
        assert "docs/studies.md" not in read["refused"] and "run again" in read["refused"]

    def test_a_window_that_failed_is_carried_on_not_named_by_number(self, begun_before) -> None:
        from fastmdxplora.remedies import remedies_of

        path = begun_before / "batch_manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["runs"][7].update(status="error", error_type="StudyError", message="It failed.")
        path.write_text(json.dumps(manifest), encoding="utf-8")
        said = [remedy.command for remedy in remedies_of(begun_before) if remedy.command]
        assert said and all("resume" in one and "--rerun-window" not in one for one in said)

    def test_no_window_of_it_runs_again_by_number(self, tmp_path, begun_before) -> None:
        config = _config(tmp_path, sweep={"simulation.temperature_K": [300, 340]})
        with pytest.raises(ValueError, match="once for every value it sweeps"):
            BatchExplorer(config_data=config, output_dir=str(begun_before),
                          rerun_windows=[2]).run()
        assert not (begun_before / "superseded").exists()

    def test_the_guide_recombines_each_value(self, begun_before, capsys) -> None:
        guide = (Path(__file__).parents[1] / "docs" / "studies.md").read_text(encoding="utf-8")
        section = guide.split("### One free energy for each value")[1]
        code = re.search(r"```python\n(.*?)```", section, re.S).group(1)
        scope: dict = {}
        exec(code.replace("my_swept_study", str(begun_before)), scope)  # noqa: S102
        assert scope["result"]["temperature_K"] == 340
        assert _fitted_slope(scope["result"]) == pytest.approx(_slope(340), rel=0.03)

    def test_one_recombined_at_another_temperature_is_withheld(self, tmp_path, ran) -> None:
        out = tmp_path / "out"
        BatchExplorer(config_data=_config(
            tmp_path, sweep={"simulation.temperature_K": [340]}), output_dir=str(out)).run()
        record = _pmf(out)
        assert umbrella_module.free_energy_as_read(out, record) == record
        read = umbrella_module.free_energy_as_read(out, {**record, "temperature_K": 300.0})
        assert read["pmf"] is None and "340 K" in read["refused"] and "300 K" in read["refused"]

        # And the command it names does what it says.
        from fastmdxplora.simulation.resume import resume_batch

        (out / "pmf.json").write_text(json.dumps({**record, "temperature_K": 300.0}),
                                      encoding="utf-8")
        before = len(ran)
        assert resume_batch(out)["ok"]
        assert _pmf(out)["temperature_K"] == 340 and len(ran) == before
