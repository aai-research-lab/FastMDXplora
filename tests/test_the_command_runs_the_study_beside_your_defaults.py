"""The command shown for a study, run in a folder with a fastmdx-defaults.yml.

The study gave 300 K and pH 7.4, FastMDXplora's own values, in a folder whose
defaults say 310 K and pH 7.0. The file said both; the command left them out
as defaults, and run in that folder it took 310 K and pH 7.0.
"""

from __future__ import annotations

import importlib
import shlex
from pathlib import Path

import pytest
import yaml

from fastmdxplora.config.defaults_file import defaults_for, with_defaults
from fastmdxplora.gui.config_builder import render_config

cli = importlib.import_module("fastmdxplora.cli.main")


def _yours(folder: Path, text: str):
    (folder / "fastmdx-defaults.yml").write_text(text, encoding="utf-8")
    return defaults_for(folder)


def _blocks(config: dict) -> dict:
    """What the run takes: each phase's settings, those left unset filled."""
    from fastmdxplora.config.loader import normalise_config
    from fastmdxplora.config.schema import PHASE_SCHEMAS

    settled = normalise_config({name: {**schema.defaults(), **(config.get(name) or {})}
                                for name, schema in PHASE_SCHEMAS.items()})
    return {name: settled[name] for name in ("setup", "simulation")}


def _as_run(command: str, yours) -> dict:
    args = cli._build_parser().parse_args(shlex.split(command)[1:])
    return with_defaults(cli._build_explore_config(args), yours)[0]


@pytest.mark.parametrize("given", [
    {"setup": {"ph": 7.4}, "simulation": {"temperature_K": 300, "platform": "CPU"}},
    {"setup": {"ph": 7.4}, "simulation": {"platform": "CPU"}},
    {"simulation": {"temperature_K": 310}},
    {},
])
def test_the_command_in_that_folder_runs_what_the_file_does(tmp_path, monkeypatch, given) -> None:
    monkeypatch.chdir(tmp_path)
    yours = _yours(tmp_path, "simulation: {temperature_K: 310}\nsetup: {ph: 7.0}\n")
    config = {"systems": [{"system": "1L2Y"}], **given}
    built = render_config(config, defaults=yours)
    assert built["ok"], built
    assert built["command"] in built["yaml"]
    assert _blocks(_as_run(built["command"], yours)) == _blocks(with_defaults(config, yours)[0])


def test_another_spelling_of_your_value_is_said_over_it(tmp_path, monkeypatch) -> None:
    """Your defaults keep every heterogen; the study says "auto", the usual."""
    monkeypatch.chdir(tmp_path)
    yours = _yours(tmp_path, "setup: {keep_heterogens: true}\n")
    config = {"systems": [{"system": "1L2Y"}], "setup": {"heterogens": "auto"}}
    command = render_config(config, defaults=yours)["command"]
    assert "--setup-heterogens auto" in command, command
    assert "keep_heterogens" not in (_as_run(command, yours).get("setup") or {})


@pytest.mark.parametrize("text, said", [
    ("setup: {forcefield: auto}\n", ""),
    ("setup: {forcefield: amber-fb15}\n", "--setup-forcefield auto"),
    ("setup: {heterogens: drop}\n", "--setup-heterogens auto"),
])
def test_a_config_that_holds_every_spelling_keeps_its_command(tmp_path, text, said) -> None:
    """A study's record names both spellings of its force field, one unset."""
    yours = _yours(tmp_path, text)
    config = {"systems": [{"system": "1L2Y"}], "setup": {
        "forcefield": "auto", "force_field": None, "heterogens": "auto",
        "keep_heterogens": False}}
    command = render_config(config, defaults=yours)["command"]
    assert command == " ".join(["fastmdx explore --system 1L2Y", said]).strip(), command


def test_the_command_stays_short_where_yours_say_nothing_else(tmp_path) -> None:
    config = {"systems": [{"system": "1L2Y"}], "simulation": {"temperature_K": 300}}
    assert render_config(config)["command"] == "fastmdx explore --system 1L2Y"
    same = _yours(tmp_path, "simulation: {temperature_K: 300}\n")
    assert render_config(config, defaults=same)["command"] == "fastmdx explore --system 1L2Y"


def test_a_value_left_unset_over_yours_is_the_file_s_to_say(tmp_path) -> None:
    yours = _yours(tmp_path, "simulation: {temperature_K: 310}\n")
    config = {"systems": [{"system": "1L2Y"}], "simulation": {"temperature_K": None}}
    built = render_config(config, defaults=yours)
    assert built["ok"] and built["command"] is None, built
    assert "use the config file" in " ".join(built["yaml"].replace("#", "").split())


def test_one_bar_chosen_in_the_form_over_your_atmospheres_is_kept(tmp_path) -> None:
    """1 bar is the usual value, so the form left it out, and the file ran at
    your 2 atm."""
    from fastmdxplora.batch.sweep import expand_runs, normalize_systems
    from fastmdxplora.gui.config_builder import config_yaml

    yours = _yours(tmp_path, "simulation: {pressure_atm: 2}\n")
    state = {"system": "1L2Y", "simulation": {"pressure_bar": "1"}}
    for full in (False, True):
        built = config_yaml(state, full=full, defaults=yours)
        assert built["ok"], built
        assert yaml.safe_load(built["yaml"])["simulation"]["pressure_bar"] == 1
        assert "pressure_atm" not in yaml.safe_load(built["yaml"])["simulation"]
    # A system's own 3 atm is not lost under it, and the others run at the 1 bar
    # chosen: they were given your 2 atm.
    several = {"systems": [{"id": "a", "system": "1L2Y", "simulation": {"pressure_atm": 3}},
                           {"id": "b", "system": "1UBQ"}], "simulation": {"pressure_bar": "1"}}
    for full in (False, True):
        file = yaml.safe_load(config_yaml(several, full=full, defaults=yours)["yaml"])
        ran = {run.run_id: run.options["simulation"]
               for run in expand_runs(systems=normalize_systems(file["systems"]), sweep=None,
                                      base_options={"simulation": file.get("simulation") or {}})}
        assert ran["a"].get("pressure_atm") == 3 and "pressure_bar" not in ran["a"], ran
        assert ran["b"].get("pressure_bar") == 1 and "pressure_atm" not in ran["b"], ran
    # Left alone, yours is taken; with no defaults, the file stays short.
    left = yaml.safe_load(config_yaml({"system": "1L2Y"}, defaults=yours)["yaml"])
    assert left["simulation"]["pressure_atm"] == 2
    assert "simulation" not in yaml.safe_load(config_yaml(state)["yaml"])


def test_a_value_of_several_lines_leaves_the_file_readable() -> None:
    """The command's second line stood outside the comment at the file's
    head, and `fastmdx explore --config` refused the file."""
    for title in ("Trp-cage\nin water", "Trp-cage\u2028in water", "Trp-cage \x07"):
        config = {"systems": [{"system": "1L2Y"}], "report": {"title": title}}
        built = render_config(config)
        assert yaml.safe_load(built["yaml"]) == config
        assert shlex.split(built["command"])[-1] == title
