"""A study given to the Python API is validated like any other.

The command line, the browser form, a configuration file and the language-
model interface all pass the validator. A system given to the Python API
with its options did not, so a misspelled `duraton_ns` ran the default
million production steps without a word and a temperature of -50 K was
planned as given.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from fastmdxplora import FastMDXplora
from fastmdxplora.config.loader import ConfigError
from fastmdxplora.refusals import refusal_of


@pytest.mark.parametrize("options, code, said", [
    ({"simulation": {"duraton_ns": 0.001}}, "config.option.unknown", "did you mean 'duration_ns'"),
    ({"simulation": {"temperature_K": -50}}, None, "below the smallest value"),
])
def test_a_setting_the_validator_refuses_is_refused_here(tmp_path, options, code, said) -> None:
    output = tmp_path / "study"
    # ConfigError, as a configuration file with the same settings raises.
    with pytest.raises(ConfigError) as caught:
        FastMDXplora(system="1UBQ", options=options, output_dir=str(output))
    assert said in str(caught.value)
    if code:
        assert refusal_of(caught.value).code == code
    # Refused before anything was created.
    assert not output.exists()


def test_settings_the_validator_accepts_are_taken(tmp_path) -> None:
    study = FastMDXplora(system="1UBQ", options={"simulation": {"duration_ns": 0.001}},
                         output_dir=str(tmp_path / "study"))
    assert study.options["simulation"]["duration_ns"] == 0.001


@pytest.mark.parametrize("settings, said", [
    ({"duraton_ns": 0.001}, "did you mean 'duration_ns'"),
    ({"temperature_K": -50}, "below the smallest value"),
])
def test_one_phase_run_on_its_own_is_validated(tmp_path, settings, said) -> None:
    # simulate(...) passed its settings straight to the phase, which refused
    # only because setup had not run, never over the settings themselves.
    study = FastMDXplora(system="1UBQ", output_dir=str(tmp_path / "study"))
    with pytest.raises(ConfigError) as caught:
        study.simulate(**settings)
    assert said in str(caught.value)
    assert not (tmp_path / "study" / "simulation").exists()


def test_a_phase_command_is_validated(tmp_path, capsys) -> None:
    # `fastmdx simulate` builds the same keyword arguments from its flags.
    from fastmdxplora.cli.main import main

    try:
        code = main(["simulate", "--system", "1UBQ", "--output", str(tmp_path / "study"),
                     "--temperature-K", "-50"])
    except ConfigError as refused:
        said = str(refused)
    else:
        assert code != 0
        printed = capsys.readouterr()
        said = printed.out + printed.err
    assert "below the smallest value" in said


@pytest.mark.parametrize("dry_run", [True, False])
def test_settings_given_to_explore_are_validated(tmp_path, dry_run) -> None:
    # The class's own example passes options to explore(), where they were
    # merged over the constructor's without a check.
    study = FastMDXplora(system="1UBQ", output_dir=str(tmp_path / "study"))
    with pytest.raises(ConfigError) as caught:
        # The report phase alone: were the settings not checked, it stops at
        # once over an empty folder, rather than running a real study.
        study.explore(options={"simulation": {"duraton_ns": 50}}, dry_run=dry_run,
                      include_phase=["report"])
    assert "did you mean 'duration_ns'" in str(caught.value)
    assert not (tmp_path / "study" / "setup").exists()


# --- A phase run alone takes what its study was given --------------------------------

def _what_each_phase_is_given(study, monkeypatch) -> None:
    from fastmdxplora.orchestrator import PhaseResult

    def run(phase, settings):
        given.append((phase, dict(settings)))
        return PhaseResult(name=phase, status="ok", output_dir=study.output_dir / phase)

    given: list = []
    monkeypatch.setattr(study, "_run_phase", run)

    def was_given(call):
        # An analysis alone is refused without frames.
        frames = Path(study.output_dir) / "simulation" / "production.dcd"
        frames.parent.mkdir(parents=True, exist_ok=True)
        frames.write_bytes(b"frames")
        call()
        return given[-1]

    study.was_given = was_given


GIVEN = {
    "setup": {"ph": 6.0, "ion_concentration_M": 0.1},
    "simulation": {"temperature_K": 310, "production_steps": 400},
    "analysis": {"include": ["rmsd"]},
    "report": {"author": "A. Researcher"},
}


@pytest.mark.parametrize("call, phase", [
    ("setup", "setup"), ("simulate", "simulation"), ("analyze", "analysis"), ("report", "report")])
def test_one_phase_run_alone_takes_the_study_s_options(tmp_path, monkeypatch, call, phase) -> None:
    # They were left out, unsaid: `simulate()` of a study given 400 steps at
    # 310 K ran the default million at 300 K.
    study = FastMDXplora(system="1UBQ", options=GIVEN, output_dir=str(tmp_path / "study"))
    _what_each_phase_is_given(study, monkeypatch)
    # The starting velocities' temperature is recorded, as `explore()` does.
    drawn = {"temperature_K": 310.0} if phase == "setup" else {}
    assert study.was_given(getattr(study, call)) == (phase, {**GIVEN[phase], **drawn})


def test_an_option_changed_after_the_study_was_made_is_checked(tmp_path) -> None:
    study = FastMDXplora(system="1UBQ", options={"simulation": {"temperature_K": 310}},
                         output_dir=str(tmp_path / "study"))
    study.options["simulation"]["temperature_K"] = -50
    with pytest.raises(ConfigError):
        study.simulate()


def test_a_phase_given_no_block_takes_the_defaults(tmp_path, monkeypatch) -> None:
    study = FastMDXplora(system="1UBQ", options={"report": None},
                         output_dir=str(tmp_path / "study"))
    _what_each_phase_is_given(study, monkeypatch)
    assert study.was_given(study.report) == ("report", {})


def test_what_the_call_gives_wins_and_the_rest_stays(tmp_path, monkeypatch) -> None:
    study = FastMDXplora(system="1UBQ", options=GIVEN, output_dir=str(tmp_path / "study"))
    _what_each_phase_is_given(study, monkeypatch)
    assert study.was_given(lambda: study.simulate(temperature_K=290))[1] == {"temperature_K": 290, "production_steps": 400}
    # One choice under two names is one: the call's.
    assert study.was_given(lambda: study.analyze(exclude=["sasa"]))[1] == {"exclude": ["sasa"]}
    # The study's own are as they were given, for the next call.
    assert study.was_given(study.simulate)[1] == GIVEN["simulation"]
    assert study.options == GIVEN


def test_the_banner_says_the_study_s_options_of_a_phase_run_alone(
        tmp_path, monkeypatch, capsys) -> None:
    study = FastMDXplora(system="1UBQ", options=GIVEN, output_dir=str(tmp_path / "study"))
    _what_each_phase_is_given(study, monkeypatch)
    study.simulate()
    said = capsys.readouterr()
    assert "310 K" in said.out + said.err


def test_a_call_that_does_not_go_with_the_study_s_options_is_refused(tmp_path) -> None:
    study = FastMDXplora(system="1UBQ", options={"simulation": {"nvt_steps": 10}},
                         output_dir=str(tmp_path / "study"))
    with pytest.raises(ConfigError):
        study.simulate(temperature_K=-50)
    assert not (tmp_path / "study" / "simulation").exists()


def test_one_phase_of_a_config_is_refused_with_the_call_that_runs_it(tmp_path) -> None:
    # It ended in an AttributeError.
    from fastmdxplora.refusals import StudyError

    study = FastMDXplora(config_data={"systems": [{"system": "1UBQ"}]},
                         output_dir=str(tmp_path / "study"))
    with pytest.raises(StudyError, match=r"explore\(include_phase=\['analysis'\]\)"):
        study.analyze()


# --- Settings given beside a Config -------------------------------------------------

CONFIG = {"systems": [{"id": "a", "system": "1UBQ"}], "simulation": {"temperature_K": 300}}


@pytest.mark.parametrize("given", [
    {"options": {"simulation": {"temperature_K": 310}}},
    {"study_options": {"agent": "assisted"}}])
@pytest.mark.parametrize("as_a_file", [True, False])
def test_settings_beside_a_config_are_refused(tmp_path, given, as_a_file) -> None:
    # They were dropped without a word, and the study ran at the config's own.
    import yaml

    from fastmdxplora.refusals import StudyError

    path = tmp_path / "study.yml"
    path.write_text(yaml.safe_dump(CONFIG), encoding="utf-8")
    study = {"config": str(path)} if as_a_file else {"config_data": CONFIG}
    with pytest.raises(StudyError) as caught:
        FastMDXplora(**study, **given, output_dir=str(tmp_path / "o"))
    assert refusal_of(caught.value).code == "config.option.conflicting"
    [name] = given
    assert f"`{name}` gives " in str(caught.value)
    assert not (tmp_path / "o").exists()


def test_a_phase_that_is_none_is_refused_beside_a_config(tmp_path) -> None:
    # Planned as no phase, it returned an error with no reason.
    from fastmdxplora.refusals import StudyError

    with pytest.raises(StudyError, match="simulate"):
        FastMDXplora(config_data=CONFIG, output_dir=str(tmp_path / "o"),
                     include_phase=["simulate"]).explore(dry_run=True)
    with pytest.raises(StudyError, match="study_options"):
        study = FastMDXplora(config_data=CONFIG, output_dir=str(tmp_path / "o"))
        study.study_options["budget_hours"] = 1
        study.explore(dry_run=True)
    with pytest.raises(StudyError, match="`options` gives"):
        FastMDXplora(config_data=CONFIG, options=["x"])


@pytest.mark.parametrize("where", ["the call", "the study since"])
def test_and_given_to_explore(tmp_path, where) -> None:
    from fastmdxplora.refusals import StudyError

    study = FastMDXplora(config_data=CONFIG, output_dir=str(tmp_path / "o"))
    given = {"simulation": {"temperature_K": 310}}
    if where == "the study since":
        study.options["simulation"] = given["simulation"]
    with pytest.raises(StudyError, match="simulation.temperature_K"):
        study.explore(dry_run=True, **({"options": given} if where == "the call" else {}))


def test_options_that_give_nothing_are_not_refused(tmp_path) -> None:
    study = FastMDXplora(config_data=CONFIG, output_dir=str(tmp_path / "o"),
                         options={"simulation": {"temperature_K": None}, "setup": None,
                                  "analysis": []}, study_options={})
    [run] = study.explore(dry_run=True, options={})
    assert run.status == "planned"


@pytest.mark.parametrize("given, phases", [
    ({"include_phase": ["setup"]}, "setup"), ({"include_phase": "setup"}, "setup"),
    ({"exclude": ["report"]}, "setup → simulation → analysis")])
def test_phases_chosen_beside_a_config_are_used(tmp_path, capsys, given, phases) -> None:
    # Documented as the default selection, and every phase ran.
    study = FastMDXplora(config_data=CONFIG, output_dir=str(tmp_path / "o"), **given)
    study.explore(dry_run=True)
    assert f"phases:  {phases}\n" in capsys.readouterr().out
    study.explore(dry_run=True, include_phase=["simulation"])
    assert "phases:  simulation\n" in capsys.readouterr().out


def test_the_phases_chosen_replace_a_continued_study_s_own(tmp_path, monkeypatch) -> None:
    # Beside the file's `exclude_phase` they were refused as two choices.
    (tmp_path / "old").mkdir()
    (tmp_path / "old" / "manifest.json").write_text("{}", encoding="utf-8")
    config = {"simulation": {"resume_from": str(tmp_path / "old"), "extra_ns": 1},
              "exclude_phase": ["report"]}
    given = []
    study = FastMDXplora(config_data=config, include_phase=["simulation"])
    monkeypatch.setattr("fastmdxplora.simulation.resume.study_to_continue",
                        lambda _config: tmp_path / "old")
    monkeypatch.setattr(study, "_continue_study",
                        lambda _study, config, dry_run: given.append(config) or [])
    study.explore()
    assert given[0]["include_phase"] == ["simulation"] and "exclude_phase" not in given[0]
