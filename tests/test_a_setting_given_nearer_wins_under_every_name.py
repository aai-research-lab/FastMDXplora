"""A setting given nearer the run replaces the study's under every name.

Laid over by name alone, a system's `pressure_atm: 2` left the study's
`pressure_bar: 1.5` beside it. The runner reads bar, so the system ran at
1.5 bar and nothing said so; a flag over a file did the same.
"""

from __future__ import annotations

import pytest
import yaml

from fastmdxplora.config import ConfigError, validate_config
from fastmdxplora.config.loader import over

PAIRS = [
    ("simulation", {"pressure_bar": 1.5}, {"pressure_atm": 2}),
    ("simulation", {"pressure_atm": 2}, {"pressure_bar": 1.5}),
    ("simulation", {"duration_ns": 10}, {"production_steps": 500}),
    ("simulation", {"production_steps": 500}, {"duration_ns": 10}),
    ("simulation", {"nvt_duration_ns": 0.5}, {"nvt_steps": 50}),
    ("simulation", {"npt_steps": 50}, {"npt_duration_ns": 0.5}),
    ("setup", {"force_field": ["amber14-all.xml", "amber14/tip3p.xml"]},
     {"forcefield": "charmm36"}),
    ("setup", {"heterogens": "drop"}, {"keep_heterogens": True}),
]


def _one(name, block):
    return {key: block.get(key) for key in name if block.get(key) is not None}


@pytest.mark.parametrize("phase, study, nearer", PAIRS)
def test_a_system_s_a_sweep_s_and_a_flag_s(phase, study, nearer) -> None:
    from fastmdxplora.batch.sweep import expand_runs, normalize_systems
    from fastmdxplora.config.recorded import laid_over

    names = {**study, **nearer}
    (run,) = expand_runs(systems=normalize_systems(
        [{"id": "a", "system": "1UBQ", phase: nearer}]), sweep=None,
                         base_options={phase: study}, base_system="")
    assert _one(names, run.options[phase]) == nearer
    (key, value), = nearer.items()
    runs = expand_runs(systems=normalize_systems([{"id": "a", "system": "1UBQ"}]),
                       sweep={f"{phase}.{key}": [value]},
                       base_options={phase: study}, base_system="")
    assert _one(names, runs[0].options[phase]) == nearer
    assert _one(names, laid_over(study, nearer, phase)) == nearer


def test_the_defaults_a_record_writes_replace_nothing() -> None:
    files = {"force_field": ["a.xml"], "heterogens": "drop"}
    assert over("setup", files, {"forcefield": "auto", "keep_heterogens": False}) == {
        **files, "forcefield": "auto", "keep_heterogens": False}
    assert over("simulation", {"pressure_bar": 2.0}, {"pressure_atm": None})[
        "pressure_bar"] == 2.0
    # Both given nearer are both kept, for the checks to judge.
    both = {"pressure_bar": 2.0, "pressure_atm": 1.0}
    assert over("simulation", {"pressure_bar": 3.0}, both) == both


def _config(study, **entry):
    return {"systems": [{"id": "a", "system": "1UBQ", **entry}], "simulation": study}


def test_two_pressures_in_one_place_are_refused() -> None:
    for config in (_config({"pressure_bar": 1.5, "pressure_atm": 2}),
                   _config({}, simulation={"pressure_bar": 1.5, "pressure_atm": 2})):
        with pytest.raises(ConfigError, match="two pressures") as caught:
            validate_config(config)
        assert caught.value.refusal.code == "config.option.conflicting"
    validate_config(_config({"pressure_bar": 1.5, "pressure_atm": 2}), as_record=True)
    # One pressure said twice, as a record says it.
    validate_config(_config({"pressure_bar": 2.0265, "pressure_atm": 2}))
    validate_config(_config({"pressure_bar": 1.5}, simulation={"pressure_atm": 2}))


@pytest.mark.parametrize("bar", [1.013, 1.01, 1.01325])
def test_one_atmosphere_written_in_bar_beside_itself_is_one_pressure(bar) -> None:
    from fastmdxplora.config.loader import _check_pressures_agree

    _check_pressures_agree({"pressure_bar": bar, "pressure_atm": 1}, where="")
    with pytest.raises(ConfigError, match="two pressures"):
        _check_pressures_agree({"pressure_bar": 1, "pressure_atm": 1}, where="")


@pytest.mark.parametrize("flag, value, key, given", [
    ("--simulate-pressure-atm", "2", "pressure_atm", 2.0),
    ("--simulate-production-steps", "500", "production_steps", 500)])
def test_a_flag_wins_over_the_file_s_other_name(tmp_path, flag, value, key, given) -> None:
    from fastmdxplora.cli.main import _build_explore_config, _build_parser

    file = tmp_path / "study.yml"
    file.write_text(yaml.safe_dump(_config({"pressure_bar": 1.5, "duration_ns": 10})),
                    encoding="utf-8")
    args = _build_parser().parse_args(["explore", "-c", str(file), flag, value])
    block = _build_explore_config(args)["simulation"]
    assert block[key] == given
    assert ("pressure_bar" in block) is (key != "pressure_atm")
    assert ("duration_ns" in block) is (key != "production_steps")


def test_a_flag_wins_over_a_system_s_own_and_an_umbrella_window_s(tmp_path, capsys) -> None:
    from fastmdxplora.batch.sweep import expand_runs, normalize_systems
    from fastmdxplora.cli.main import _build_explore_config, _build_parser
    from fastmdxplora.config.loader import phase_options

    umbrella = {"collective_variable": "distance", "selection_a": "resid 0",
                "selection_b": "resid 5", "from": 0.5, "to": 0.7, "n_windows": 2,
                "force_constant": 1000}
    for study in (_config({"pressure_bar": 1.5}, simulation={"pressure_atm": 2,
                                                             "duration_ns": 5}),
                  _config({"pressure_bar": 1.5, "duration_ns": 5, "umbrella": umbrella})):
        file = tmp_path / "study.yml"
        file.write_text(yaml.safe_dump(study), encoding="utf-8")
        args = _build_parser().parse_args([
            "explore", "-c", str(file), "--simulate-pressure-bar", "3",
            "--simulate-production-steps", "500"])
        config = _build_explore_config(args)
        validate_config(config)
        for run in expand_runs(systems=normalize_systems(config["systems"]), sweep=None,
                               base_options=phase_options(config), base_system=""):
            assert _one({"pressure_bar", "pressure_atm", "duration_ns", "production_steps"},
                        run.options["simulation"]) == {"pressure_bar": 3.0,
                                                       "production_steps": 500}
    said = capsys.readouterr().err
    assert "a: the flag's pressure_bar (3.0) replaces its own pressure_atm (2)" in said
    assert "window" not in said


def test_an_umbrella_window_takes_its_system_s_pressure() -> None:
    config = _config({"pressure_bar": 1.5, "umbrella": {
        "collective_variable": "distance", "selection_a": "resid 0", "selection_b": "resid 5",
        "from": 0.5, "to": 0.7, "n_windows": 2, "force_constant": 1000}},
        simulation={"pressure_atm": 2})
    validate_config(config)
    for window in config["systems"]:
        assert _one({"pressure_bar", "pressure_atm"}, window["simulation"]) == {
            "pressure_atm": 2}


def test_a_selection_given_nearer_is_the_one_read_under_both_words() -> None:
    study = {"selection": "protein", "select_atoms": "protein"}
    for word in study:
        assert over("analysis", study, {word: "name CA"}) == {
            "selection": "name CA", "select_atoms": "name CA"}


def test_a_record_of_two_pressures_is_read_by_the_one_it_ran_at(tmp_path) -> None:
    from fastmdxplora.config.loader import RECORD_HEADER, load_config_file
    from fastmdxplora.config.recorded import as_a_record, study_config

    text = yaml.safe_dump(_config({"pressure_bar": 1.5, "pressure_atm": 2}))
    record = tmp_path / "resolved_config.yml"
    record.write_text(RECORD_HEADER + "\n#\n" + text, encoding="utf-8")
    for read in (load_config_file(record), study_config(tmp_path),
                 as_a_record(yaml.safe_load(text))):
        validate_config(read)
        assert _one({"pressure_bar", "pressure_atm"}, read["simulation"]) == {
            "pressure_bar": 1.5}
    # Written by a person, it is refused.
    record.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError):
        validate_config(load_config_file(record))


def test_the_header_a_record_is_told_by_is_the_one_written(tmp_path) -> None:
    from fastmdxplora.config import write_resolved_config
    from fastmdxplora.config.loader import RECORD_HEADER

    written = write_resolved_config({"system": "1UBQ", "options": {}}, tmp_path)
    assert written.read_text(encoding="utf-8").startswith(RECORD_HEADER)


def test_a_study_of_several_is_finished_at_the_pressure_it_was_begun_at(tmp_path) -> None:
    from fastmdxplora.simulation.resume import _as_its_runs_were_begun

    run = tmp_path / "runs" / "a"
    run.mkdir(parents=True)
    for recorded, own in (({"pressure_bar": 1.5, "pressure_atm": 2}, None),
                          ({"pressure_bar": None, "pressure_atm": 2}, 2),
                          ({"pressure_bar": 2.0265, "pressure_atm": 2}, 2)):
        (run / "resolved_config.yml").write_text(
            yaml.safe_dump({"simulation": recorded}), encoding="utf-8")
        config = _config({"pressure_bar": 1.5}, simulation={"pressure_atm": 2})
        _as_its_runs_were_begun(tmp_path, config)
        assert config["systems"][0]["simulation"].get("pressure_atm") == own


def test_the_plan_says_what_will_run() -> None:
    from fastmdxplora.gui.plan import plan_of

    said = str(plan_of(_config({"pressure_bar": 1.5, "production_steps": 500},
                               simulation={"pressure_atm": 2, "duration_ns": 5})))
    assert "2 atm" in said and "5 ns" in said and "1.5 bar" not in said


def test_settings_given_to_explore_win_too(tmp_path) -> None:
    from fastmdxplora import FastMDXplora

    study = FastMDXplora(system="1UBQ", output_dir=str(tmp_path / "s"),
                         options={"simulation": {"pressure_bar": 1.5}})
    merged = study._merge_options({"simulation": {"pressure_atm": 2.0}})
    assert merged["simulation"] == {"pressure_atm": 2.0}


def _built(tmp_path, study, *flags):
    from fastmdxplora.cli.main import _build_explore_config, _build_parser

    file = tmp_path / "study.yml"
    file.write_text(yaml.safe_dump(study), encoding="utf-8")
    return _build_explore_config(_build_parser().parse_args(
        ["explore", "-c", str(file), *flags]))


@pytest.mark.parametrize("phase, own, flag, value, names", [
    ("setup", {"ligand_resname": "BEN"}, "--setup-ligand-name", "LIG",
     {"ligand_name", "ligand_resname"}),
    ("simulation", {"setup_from": "old"}, "--simulate-prepared-from", "new",
     {"prepared_from", "setup_from"}),
    ("analysis", {"select_atoms": "protein"}, "--analyze-selection", "name CA",
     {"selection", "select_atoms"}),
])
def test_a_flag_wins_over_a_system_s_other_word(tmp_path, phase, own, flag, value,
                                                names) -> None:
    from fastmdxplora.batch.sweep import expand_runs, normalize_systems
    from fastmdxplora.config.loader import normalise_config, phase_options

    config = _built(tmp_path, {"systems": [{"id": "a", "system": "1UBQ", phase: own}]},
                    flag, value)
    normalise_config(config)
    (run,) = expand_runs(systems=normalize_systems(config["systems"]), sweep=None,
                         base_options=phase_options(config), base_system="")
    assert set(_one(names, run.options[phase]).values()) == {value}


def test_a_flag_s_options_and_plumed_script_win_over_a_system_s_own(tmp_path, capsys) -> None:
    study = {"systems": [{"id": "a", "system": "1UBQ",
                          "analysis": {"options": {"hbonds": {"distance_cutoff": 0.3,
                                                              "freq": 0.2},
                                                   "rmsd": {"ref": 4}}},
                          "simulation": {"plumed": {"enabled": True, "script": "old.dat"}}}]}
    config = _built(tmp_path, study, "--analyze-options",
                    "{hbonds: {distance_cutoff: 0.35}}",
                    "--simulate-plumed-script", "new.dat")
    (entry,) = config["systems"]
    assert entry["analysis"]["options"] == {
        "hbonds": {"distance_cutoff": 0.35, "freq": 0.2}, "rmsd": {"ref": 4}}
    assert "plumed" not in entry["simulation"]
    assert config["simulation"]["plumed"]["script"] == "new.dat"
    said = capsys.readouterr().err
    assert "a: the flag's hbonds distance_cutoff (0.35) replaces its own (0.3)" in said
    assert "a: the flag's PLUMED script (new.dat) replaces its own plumed block" in said


def test_a_system_s_own_two_pressures_in_a_record_are_read_as_run_and_said(
        tmp_path, caplog) -> None:
    from fastmdxplora.config.loader import RECORD_HEADER, load_config_file
    from fastmdxplora.config.recorded import as_a_record, study_config

    text = yaml.safe_dump(_config({}, simulation={"pressure_bar": 1.5, "pressure_atm": 2}))
    record = tmp_path / "resolved_config.yml"
    record.write_text(RECORD_HEADER + "\n#\n" + text, encoding="utf-8")
    with caplog.at_level("WARNING"):
        for read in (load_config_file(record), study_config(tmp_path)):
            validate_config(read)
            assert _one({"pressure_bar", "pressure_atm"},
                        read["systems"][0]["simulation"]) == {"pressure_bar": 1.5}
    assert caplog.text.count(
        "states two pressures for a, 1.5 bar and 2 atm: 1.5 bar is used") == 2
    validate_config(as_a_record(yaml.safe_load(text)))


def test_a_study_of_several_is_analysed_again_at_the_pressure_it_ran_at(tmp_path) -> None:
    from fastmdxplora.config.recorded import study_config

    (tmp_path / "resolved_config.yml").write_text(yaml.safe_dump(
        _config({"pressure_bar": 1.5}, simulation={"pressure_atm": 2})), encoding="utf-8")
    run = tmp_path / "runs" / "a"
    run.mkdir(parents=True)
    for recorded, own in (({"pressure_bar": 1.5, "pressure_atm": 2}, None),
                          ({"pressure_bar": None, "pressure_atm": 2}, 2)):
        (run / "resolved_config.yml").write_text(
            yaml.safe_dump({"simulation": recorded}), encoding="utf-8")
        again = study_config(tmp_path, ["analysis"])
        assert again["systems"][0]["simulation"].get("pressure_atm") == own


FF14, FF36 = ["amber14-all.xml", "amber14/tip3p.xml"], ["charmm36.xml", "charmm36/water.xml"]


def test_a_flag_typed_auto_replaces_every_list(tmp_path) -> None:
    config = _built(tmp_path, {
        "systems": [{"id": "a", "system": "1UBQ", "setup": {"force_field": FF14}}],
        "setup": {"force_field": FF36}}, "--setup-forcefield", "auto")
    assert _one({"forcefield", "force_field"}, config["setup"]) == {"forcefield": "auto"}
    assert not _one({"forcefield", "force_field"}, config["systems"][0]["setup"])


def test_a_flag_over_systems_that_are_no_list_is_left_to_the_check(tmp_path) -> None:
    with pytest.raises(ConfigError, match="list of mappings"):
        validate_config(_built(tmp_path, {"systems": 5}, "--simulate-pressure-atm", "2"))


@pytest.mark.parametrize("phase, study, own, ran", [
    ("simulation", {"pressure_bar": 0}, {"pressure_atm": 2},
     {"pressure_bar": 0, "pressure_atm": 2}),
    ("simulation", {"setup_from": "old", "prepared_from": "old"}, {"prepared_from": "new"},
     {"setup_from": "old", "prepared_from": "new"}),
    ("setup", {"ligand_name": "INH", "ligand_resname": "INH"}, {"ligand_resname": "BEN"},
     {"ligand_name": "INH", "ligand_resname": "BEN"}),
    ("analysis", {"selection": "protein"}, {"select_atoms": "name CA"},
     {"selection": "protein", "select_atoms": "name CA"}),
])
def test_what_the_first_runs_did_not_read_is_not_read_now(tmp_path, phase, study, own,
                                                          ran) -> None:
    from fastmdxplora.simulation.resume import _as_its_runs_were_begun

    run = tmp_path / "runs" / "a"
    run.mkdir(parents=True)
    read = next(iter(ran))
    for recorded, left in ((ran, {read: ran[read]}), (over(phase, study, own), own)):
        (run / "resolved_config.yml").write_text(
            yaml.safe_dump({phase: recorded}), encoding="utf-8")
        config = {"systems": [{"id": "a", "system": "1UBQ", phase: dict(own)}],
                  phase: dict(study)}
        _as_its_runs_were_begun(tmp_path, config)
        assert config["systems"][0][phase] == left
    _as_its_runs_were_begun(tmp_path, {"systems": 5, phase: 3})


@pytest.mark.parametrize("block, a, b, ran", [
    # Both were kept: `keep_heterogens: false`, a default, is no value.
    ("setup", {"keep_heterogens": True}, {"heterogens": "keep"},
     {"keep_heterogens": True, "heterogens": "drop"}),
    # `ligand_name: LIG` is what a record writes where none is stated.
    ("setup", {"ligand_resname": "BEN"}, {"ligand_name": "INH", "ligand_resname": "BEN"},
     {"ligand_name": "LIG", "ligand_resname": "BEN"}),
    # Begun by this version, whatever two names one system gives.
    ("simulation", {"setup_from": "old", "prepared_from": "new"}, {"prepared_from": "new"},
     {"setup_from": "old", "prepared_from": "new"}),
])
def test_a_study_begun_as_it_reads_now_keeps_each_system_s_own(tmp_path, block, a, b,
                                                               ran) -> None:
    from fastmdxplora.batch.sweep import expand_runs, normalize_systems
    from fastmdxplora.simulation.resume import _as_its_runs_were_begun

    study = {"setup": {"keep_heterogens": False, "heterogens": "drop", "ligand_name": "LIG",
                       "ligand_resname": None},
             "simulation": {"setup_from": "old", "prepared_from": "old"}}
    config = {**study, "systems": [{"id": "a", "system": "1UBQ", block: a},
                                   {"id": "b", "system": "1LYZ", block: b}]}

    def b_s():
        return expand_runs(systems=normalize_systems(config["systems"]), sweep=None,
                           base_options=study)[1].options[block]

    was = b_s()
    # A record that cannot be read hides nothing and stops nothing.
    for name, held in (("a", yaml.safe_dump({block: ran}).encode()), ("b", b"\xff\xfe")):
        (tmp_path / "runs" / name).mkdir(parents=True)
        (tmp_path / "runs" / name / "resolved_config.yml").write_bytes(held)
    _as_its_runs_were_begun(tmp_path, config)
    names = {"keep_heterogens": ("keep_heterogens",), "ligand_resname": ("ligand_name",),
             "setup_from": ("setup_from",)}[next(iter(a))]
    if block == "setup" and "heterogens" in b:
        assert b_s()["heterogens"] == "keep"
    else:
        assert _one(names, b_s()) == _one(names, was)


def test_the_prepared_system_looked_for_is_the_nearer_one(tmp_path) -> None:
    from fastmdxplora import FastMDXplora

    (tmp_path / "old" / "setup").mkdir(parents=True)
    new = tmp_path / "new" / "setup"
    new.mkdir(parents=True)
    for place in (tmp_path / "old" / "setup", new):
        for name in ("system.xml", "state.xml", "topology.pdb"):
            (place / name).write_text("x", encoding="utf-8")
    study = FastMDXplora(system="1UBQ", output_dir=str(tmp_path / "s"), options={
        "simulation": {"prepared_from": str(tmp_path / "old")}})
    found = study._prepared_system_named(
        {"simulation": {"prepared_from": str(tmp_path / "new")}})
    assert found == new


def test_a_run_reported_alone_still_says_what_it_ran_at(tmp_path) -> None:
    import json

    from fastmdxplora.simulation.resume import _as_its_runs_were_begun

    run = tmp_path / "runs" / "a"
    (run / "simulation").mkdir(parents=True)
    # Written again by its report, read at bar.
    (run / "resolved_config.yml").write_text(yaml.safe_dump(
        {"simulation": {"pressure_bar": 1.5, "pressure_atm": None}}), encoding="utf-8")
    (run / "simulation" / "simulation_parameters.json").write_text(json.dumps(
        {"parameters": {"pressure_bar": 1.5, "pressure_atm": 2}}), encoding="utf-8")
    config = _config({"pressure_bar": 1.5}, simulation={"pressure_atm": 2})
    _as_its_runs_were_begun(tmp_path, config)
    assert config["systems"][0]["simulation"] == {"pressure_bar": 1.5}
