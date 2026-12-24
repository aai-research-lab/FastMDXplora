"""A stopping rule is checked against each run the study makes, before its
first piece: the study's settings with its system's laid over them."""

from __future__ import annotations

import pytest

from fastmdxplora.batch.sweep import expand_runs, normalize_systems
from fastmdxplora.config.before_run import refuse_what_can_be_seen
from fastmdxplora.config.loader import ConfigError, validate_config
from fastmdxplora.refusals import refusal_of


def _study(*systems, analysis=None, simulation=None, **rest) -> dict:
    return {"systems": [{"system": "1L2Y", "id": f"p{n}", **entry}
                        for n, entry in enumerate(systems, start=1)],
            **({"analysis": analysis} if analysis else {}),
            "simulation": {"duration_ns": 1, **(simulation or {}), "stop_when": {
                "measures": [{"analysis": "rmsd", "standard_error": 0.01}],
                "max_duration_ns": 5, "independent_starts": "not_required"}}, **rest}


def _refused(study: dict):
    with pytest.raises(ConfigError) as caught:
        validate_config(study, require_systems=True)
    return refusal_of(caught.value)


@pytest.mark.parametrize("phases", [
    {"exclude_phase": ["analysis", "report"]}, {"include_phase": ["setup", "simulation"]}])
def test_a_study_that_leaves_its_analyses_out_is_refused(phases) -> None:
    refusal = _refused(_study({}, **phases))
    assert "analysis phase is left out" in refusal.message
    # One begun so, by an earlier version, still reads and is carried on.
    validate_config(_study({}, **phases), require_systems=True, as_record=True)


def test_the_batch_refuses_it_too(tmp_path) -> None:
    from fastmdxplora.batch.explorer import BatchExplorer

    explorer = BatchExplorer(config_data=_study({}), output_dir=tmp_path / "s")
    explorer._raw["exclude_phase"] = ["analysis"]
    with pytest.raises(Exception, match="analysis phase is left out"):
        explorer._stopping_rule()


@pytest.mark.parametrize("system, rest", [
    ({}, {"exclude_phase": ["analysis", "report"]}),
    ({"analysis": {"exclude": ["rmsd"]}}, {}),
    ({"simulation": {"duration_ns": 8}}, {}),
    ({"simulation": {"duration_ns": 0}}, {}),
    ({"simulation": {"metadynamics": {"collective_variable": "rg", "sigma": 0.05}}}, {}),
    ({"simulation": {"stop_when": None}}, {}),
    ({"simulation": {"stop_when": {"measures": [{"analysis": "rg", "standard_error": 1}],
                                   "max_duration_ns": 9}}}, {})])
def test_one_begun_so_by_an_earlier_version_is_resumed(tmp_path, monkeypatch, system,
                                                       rest) -> None:
    import yaml

    from fastmdxplora.batch.explorer import BatchExplorer
    from fastmdxplora.simulation.resume import resume_batch

    study = _study({}, system, **rest)
    _refused(yaml.safe_load(yaml.safe_dump(study)))
    (tmp_path / "resolved_config.yml").write_text(yaml.safe_dump(study), encoding="utf-8")
    ruled = []
    monkeypatch.setattr(BatchExplorer, "run", lambda self: ruled.append(
        self._stopping_rule()) or [])
    resume_batch(tmp_path)
    assert len(ruled) == 1


def test_a_call_that_names_its_phases_is_judged_by_them(tmp_path) -> None:
    from fastmdxplora import FastMDXplora

    study = _study({}, exclude_phase=["analysis", "report"], output=str(tmp_path / "s"))
    for phases in ({"include": ["setup"]}, {"exclude": []}):
        assert FastMDXplora(config_data=dict(study)).explore(dry_run=True, **phases)
    whole = _study({}, output=str(tmp_path / "t"))
    with pytest.raises(Exception, match="analysis phase is left out"):
        FastMDXplora(config_data=whole).explore(include=["setup", "simulation"], dry_run=True)


@pytest.mark.parametrize("entry, sweep, whose", [
    (True, {}, "System 'p1' gives"), (False, {"simulation.stop_when": [1]}, "The sweep gives")])
def test_a_rule_the_study_does_not_have_is_refused(entry, sweep, whose) -> None:
    study = _study({})
    rule = study["simulation"].pop("stop_when")
    if entry:
        study["systems"][0]["simulation"] = {"stop_when": rule}
    if sweep:
        study["sweep"] = {"simulation.stop_when": [rule]}
    refusal = _refused(study)
    assert whose in refusal.message and "would not be applied" in refusal.message


def test_every_system_at_fault_is_named_once() -> None:
    out = {"analysis": {"exclude": ["rmsd"]}}
    refusal = _refused(_study(out, {}, out, sweep={"simulation.random_seed": [1, 2, 3]}))
    assert "leaves out for system 'p1', system 'p3'. Take" in refusal.message


def test_replicas_of_several_systems_are_each_a_study() -> None:
    study = _study({}, {}, sweep={"simulation.random_seed": [1, 2, 3]})
    del study["simulation"]["stop_when"]["independent_starts"]
    assert "judges the replicas of one system; this study has 2" in _refused(study).message


def test_one_system_that_leaves_it_out_is_named() -> None:
    refusal = _refused(_study({}, {"analysis": {"exclude": ["rmsd"]}}))
    assert "leaves out for system 'p2'" in refusal.message
    refusal = _refused(_study({}, {"analysis": {"include": ["rg"]}}))
    assert "does not run for system 'p2'" in refusal.message


@pytest.mark.parametrize("study, system", [
    ({"include": ["rg"]}, {"include": ["rmsd"]}),
    ({"exclude": ["rmsd"]}, {"include": ["rmsd", "rg"]}),
    ({"include": ["rg"]}, {"exclude": ["rg"]})])
def test_a_system_that_runs_it_is_not_refused(study, system) -> None:
    validate_config(_study({"analysis": system}, analysis=study), require_systems=True)


def test_a_system_beside_one_that_keeps_the_study_s_is_still_judged() -> None:
    refusal = _refused(_study({"analysis": {"include": ["rmsd"]}}, {},
                              analysis={"include": ["rg"]}))
    assert "does not run. Add it to `include` there" in refusal.message


def test_a_sweep_of_the_analyses_is_judged_value_by_value() -> None:
    refusal = _refused(_study({}, sweep={"analysis.include": [["rmsd"], ["rg"]]}))
    assert "does not run for run 'p1__" in refusal.message


@pytest.mark.parametrize("simulation, said", [
    ({"duration_ns": 8}, "the 8 ns the first piece of system 'p2' runs"),
    ({"duration_ns": 0}, "system 'p2' runs none"),
    ({"metadynamics": {"collective_variable": "rg", "sigma": 0.05}}, "system 'p2' cannot be split"),
    ({"stop_when": {"measures": [{"analysis": "rg", "standard_error": 0.1}],
                    "max_duration_ns": 9}}, "system 'p2' gives its own"),
    ({"stop_when": None}, "system 'p2' turns it off")])
def test_a_system_s_simulation_is_judged_too(simulation, said) -> None:
    assert said in _refused(_study({}, {"simulation": simulation})).message


@pytest.mark.parametrize("study, system, runs", [
    ({"exclude": ["rmsd"]}, {"include": ["rg"]}, {"include": ["rg"]}),
    ({"include": ["rmsd"]}, {"exclude": ["rg"]}, {"exclude": ["rg"]}),
    ({"include": ["rmsd"]}, {"stride": 2}, {"include": ["rmsd"], "stride": 2})])
def test_which_analyses_run_is_one_choice(study, system, runs) -> None:
    """Both reached the run, which refused them once it had simulated."""
    made = expand_runs(systems=normalize_systems([{"system": "1L2Y", "analysis": system}]),
                       sweep=None, base_options={"analysis": study})
    assert made[0].options["analysis"] == runs


@pytest.mark.parametrize("name", ["selection", "select_atoms"])
def test_a_bad_selection_is_refused_by_the_name_the_file_has(name) -> None:
    study = {"systems": [{"system": "1L2Y"}], "analysis": {name: "nam CA (("}}
    validate_config(study, require_systems=True)
    with pytest.raises(ConfigError) as caught:
        refuse_what_can_be_seen(study)
    assert name in str(caught.value).partition(":")[0]


def test_the_report_lists_no_empty_stopping_rule(tmp_path) -> None:
    from fastmdxplora.report.document import _settings_listed

    said = "\n".join(_settings_listed({"duration_ns": 1, "stop_when": None}, tmp_path))
    assert "stop" not in said and "duration" in said


def test_the_study_s_own_list_is_named_beside_a_system_s() -> None:
    refusal = _refused(_study({}, {"analysis": {"include": ["rg", "rmsf"]}},
                              {"analysis": {"exclude": ["rmsd"]}}, analysis={"include": ["rg"]}))
    assert "does not run for the study, system 'p2'; and rmsd, which" in refusal.message
    assert "leaves out for system 'p3'" in refusal.message


def test_the_study_s_own_fault_is_not_put_on_a_sweep_s_runs() -> None:
    sweep = {"simulation.temperature_K": [300, 310]}
    assert "leaves out. Take" in _refused(
        _study({}, analysis={"exclude": ["rmsd"]}, sweep=sweep)).message
    assert "the first piece runs" in _refused(
        _study({}, simulation={"duration_ns": 8}, sweep=sweep)).message


def test_a_system_with_no_id_is_named_by_its_place_and_structure() -> None:
    study = _study({}, {"analysis": {"exclude": ["rmsd"]}})
    for entry in study["systems"]:
        del entry["id"]
    assert "for system 2 ('1L2Y')" in _refused(study).message


def test_a_system_that_turns_it_off_is_named_beside_a_sweep() -> None:
    refusal = _refused(_study({}, {"simulation": {"stop_when": None}},
                              sweep={"simulation.temperature_K": [300, 310]}))
    assert "and system 'p2' turns it off" in refusal.message


def test_a_budget_refuses_it_before_setup_is_paid_for(tmp_path) -> None:
    from fastmdxplora.agent.staged import run_in_stages

    ran = []
    found = run_in_stages(_study({}, exclude_phase=["analysis", "report"]), tmp_path / "s",
                          budget_hours=1, explore=lambda **given: ran.append(given))
    assert not ran and "analysis phase is left out" in found.refusal.message


def test_a_budget_says_which_setting_is_mistyped(tmp_path) -> None:
    """YAML reads `1e-3` as text, and the rule compared it with a number."""
    from fastmdxplora.agent.staged import run_in_stages

    study = _study({})
    study["simulation"]["duration_ns"] = "1e-3"
    found = run_in_stages(study, tmp_path / "s", budget_hours=1, explore=lambda **given: None)
    assert found.refusal.code == "config.option.wrong_type"
    assert "duration_ns" in found.refusal.message


def test_a_rule_of_your_defaults_is_refused_by_their_file(tmp_path) -> None:
    from fastmdxplora.config.defaults_file import (
        DEFAULTS_FILE, read_defaults, refused_with, with_defaults)

    path = tmp_path / DEFAULTS_FILE
    path.write_text("simulation:\n  stop_when:\n    measures:\n"
                    "    - {analysis: rmsd, standard_error: 0.01}\n    max_duration_ns: 5\n"
                    "    independent_starts: not_required\n", encoding="utf-8")
    study = {"systems": [{"system": "1L2Y"}], "simulation": {"duration_ns": 1},
             "exclude_phase": ["analysis", "report"]}
    yours = read_defaults(path)
    filled, _ = with_defaults(study, yours)
    assert str(path) in str(refused_with(study, filled, yours))
