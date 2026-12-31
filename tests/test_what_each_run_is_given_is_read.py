"""The cost card's speed, its advice and the comparison report read what each
run is given: a system's own block and a sweep's values, not the study's
block alone."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

ATOMS = "ATOM      1  N   ALA A   1       0.0     0.0     0.0  1.00  0.00           N\n"


def _said(config) -> list[str]:
    from fastmdxplora.advisories import advise_study

    return [one.summary for one in advise_study(config) if one.setting == "timestep_fs"]


def _study(*own, **more) -> dict:
    return {"systems": [{"id": name, "system": "1L2Y", **({"simulation": block} if block else {})}
                        for name, block in own], **more}


def test_advice_is_of_each_run_and_names_those_it_is_of() -> None:
    [alone] = _said(_study(("a", None), simulation={"timestep_fs": 5}))
    assert _said(_study(("a", {"timestep_fs": 5}))) == [alone]
    assert _said(_study(("a", None), ("b", {"timestep_fs": 5}))) == [f"b: {alone}"]
    assert _said(_study(("a", None), ("b", None), simulation={"timestep_fs": 5})) == [alone]
    assert _said(_study(("a", None), sweep={"simulation.timestep_fs": [2, 5]})) == [
        f"1 of the 2 runs: {alone}"]
    # A system's own value in place of the study's.
    assert _said(_study(("a", {"timestep_fs": 2}), simulation={"timestep_fs": 5})) == []


def test_the_check_of_a_file_and_the_command_line_say_the_same() -> None:
    from fastmdxplora.cli.main import _worth_knowing
    from fastmdxplora.gui.config_builder import check_config

    config = _study(("a", None), ("b", {"timestep_fs": 5}))
    assert any(line.startswith("b: ") for line in check_config(dict(config))["worth_knowing"])
    assert any(" b: " in line for line in _worth_knowing(config))
    assert not any("b: " in line for line in _worth_knowing({**config, "include_phase": ["setup"]}))


def test_the_speed_is_of_each_run_s_timestep(tmp_path, monkeypatch) -> None:
    from fastmdxplora.cost import calibrate
    from fastmdxplora.gui import preview

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("FASTMDXPLORA_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "settings"))
    calibrate(particles=30_000, steps=5_000, seconds=42.0, platform_name="CPU", precision="mixed")
    path = tmp_path / "p.pdb"
    path.write_text(ATOMS + "END\n", encoding="utf-8")

    def speed(*own, **more) -> str:
        config = _study(*own, output=str(tmp_path / "out"), **more)
        for one in config["systems"]:
            one["system"] = str(path)
        config["simulation"] = {"platform": "CPU", **config.get("simulation", {})}
        [said] = [line["said"] for line in preview.system_preview(config)["cost"]
                  if line["kind"] == "speed"]
        return said.split(" on ")[0]

    two = speed(("a", None), simulation={"timestep_fs": 2})
    five = speed(("a", None), simulation={"timestep_fs": 5})
    assert two != five
    assert speed(("a", {"timestep_fs": 5})) == five
    low, high = (one.removeprefix("about ").removesuffix(" ns/day") for one in (two, five))
    assert speed(("a", {"timestep_fs": 2}), ("b", {"timestep_fs": 5})) == (
        f"about {low} to {high} ns/day")
    assert speed(("a", None), sweep={"simulation.timestep_fs": [5, 2]}) == (
        f"about {low} to {high} ns/day")


def _compared(root: Path, sweep: dict, runs: dict[str, dict]) -> str:
    from fastmdxplora.batch.compare import build_comparison_report

    listed = []
    for name, simulation in runs.items():
        folder = root / "runs" / name
        (folder / "analysis" / "rmsd").mkdir(parents=True)
        (folder / "analysis" / "rmsd" / "rmsd.dat").write_text("0.1\n0.2\n0.3\n", encoding="utf-8")
        kelvin = simulation.get("temperature_K", 300)
        (folder / "resolved_config.yml").write_text(yaml.safe_dump({
            "systems": [{"id": name, "system": f"{name}.pdb"}], "output": str(folder),
            "setup": {"temperature_K": kelvin}, "simulation": simulation}), encoding="utf-8")
        listed.append({"run_id": name, "system": f"{name}.pdb", "status": "ok",
                       "output_dir": str(folder),
                       "sweep_values": {axis: simulation[axis.split(".")[1]] for axis in sweep}})
    (root / "batch_manifest.json").write_text(json.dumps({"sweep": sweep, "runs": listed}),
                                              encoding="utf-8")
    return (build_comparison_report(root) / "comparison_report.md").read_text(encoding="utf-8")


def test_the_comparison_says_settings_that_are_not_the_same(tmp_path) -> None:
    said = _compared(tmp_path, {}, {"warm": {"temperature_K": 340, "timestep_fs": 1.0},
                                    "plain": {"temperature_K": 300.0, "random_seed": 5}})
    assert "The runs did not have the same settings" in said
    assert "| `simulation.temperature_K` | 340 K (warm); 300 K (plain) |" in said
    assert "| `simulation.timestep_fs` | 1 fs (warm); 2 fs (plain) |" in said
    # Filled from the run's own, and what is no setting of the system's.
    assert "setup.temperature_K" not in said and "random_seed" not in said


def test_the_comparison_of_a_sweep_says_nothing_of_what_it_swept(tmp_path) -> None:
    said = _compared(tmp_path, {"simulation.temperature_K": [300, 340]},
                     {"cold": {"temperature_K": 300}, "warm": {"temperature_K": 340}})
    assert "not have the same settings" not in said


def test_what_the_scheduler_gave_and_what_a_swept_force_field_brings_is_not_said(tmp_path) -> None:
    said = _compared(tmp_path, {}, {"a": {"device_index": "0"}, "b": {"device_index": "1"}})
    assert "not have the same settings" not in said


def test_a_value_of_several_lines_or_a_list_stays_in_its_cell(tmp_path) -> None:
    said = _compared(tmp_path, {}, {"a": {"restrain": "name CA\nor name CB"}, "b": {}})
    assert "name CA or name CB (a)" in said


def test_a_trend_is_read_within_one_system(tmp_path) -> None:
    """It set the first system's lowest value against the last one's highest."""
    axis = "simulation.pressure_bar"
    said = _compared(tmp_path, {axis: [1, 2]}, {
        "warm__pressure-bar-1": {"pressure_bar": 1, "temperature_K": 340},
        "warm__pressure-bar-2": {"pressure_bar": 2, "temperature_K": 340},
        "plain__pressure-bar-1": {"pressure_bar": 1},
        "plain__pressure-bar-2": {"pressure_bar": 2}})
    assert said.count("From `pressure_bar` 1 to 2") == 2
    assert "**warm.** From" in said and "**plain.** From" in said
    # Named by their runs: their values alone are the same for both.
    assert ("340 K (warm__pressure-bar-1, warm__pressure-bar-2); "
            "300 K (plain__pressure-bar-1, plain__pressure-bar-2)") in said


def test_a_setting_no_run_used_is_not_a_difference_between_them(tmp_path) -> None:
    """2.6.1 took `height` for `height_kjmol`, recorded it, and ran 1.2."""
    def block(height, **more):
        return {"metadynamics": {"collective_variable": "torsion", "sigma": 0.3,
                                 "height": height, **more}}

    said = _compared(tmp_path / "a", {}, {"low": block(2.0), "high": block(3.0)})
    assert ("**`simulation.metadynamics.height` was recorded and never used.** The method has no "
            "such setting, and the version that ran these accepted it, so the runs do not differ "
            "in it.") in said
    assert "not have the same settings" not in said
    # One that was used is still a difference.
    said = _compared(tmp_path / "b", {}, {"low": block(2.0, pace_steps=250),
                                          "high": block(3.0, pace_steps=500)})
    assert "never used" in said and "| `simulation.metadynamics.pace_steps` | " in said
    assert "| `simulation.metadynamics.height` |" not in said


@pytest.mark.parametrize("other, differ", [(["rg", "rmsd"], False), (["rg"], True)])
def test_the_image_check_in_one_run_s_list_is_no_other_setting(tmp_path, other, differ) -> None:
    """It joins any plan, and a run carried on did not list it: the comparison
    said that the runs did not have the same settings."""

    from fastmdxplora.batch.compare import _settings_that_differ

    runs = []
    for name, include in (("a", ["image_check", "rg", "rmsd"]), ("b", other)):
        folder = tmp_path / "runs" / name
        folder.mkdir(parents=True)
        (folder / "resolved_config.yml").write_text(yaml.safe_dump(
            {"system": "1L2Y", "analysis": {"include": include}}), encoding="utf-8")
        runs.append({"run_id": name, "output_dir": str(folder)})
    said = "\n".join(_settings_that_differ(tmp_path, runs, None, {}))
    assert ("analysis.include" in said) is differ
