"""A value that would stop the run at production's start, or not stop it.

`height_kjmol: -2` laid hills of -2.2 kJ/mol, digging the bias into the
state the system was already in, and the run blew up with the height named
nowhere. `bias_factor: 0.5`, `pace_steps: 0` and `sigma: abc` stopped where
PLUMED was written, with PLUMED's or Python's own words ("could not convert
string to float: 'abc'"). `pace_steps: 2.7` ran at 2 and was recorded as
2.7. All of them are known while the config file is read.
"""

from __future__ import annotations

import pathlib

import pytest

from fastmdxplora.config import validate_config
from fastmdxplora.config.loader import ConfigError

TORSION = {"collective_variable": "torsion", "selection": "name CA", "sigma": 0.35}
PULL = {"collective_variable": "distance", "selection_a": "name CA",
        "selection_b": "name CB", "to": 1.5}


def _study(block):
    return {"systems": [{"system": "x.pdb"}], "simulation": block}


class TestANumberOnTheWrongSideOfItsBound:
    @pytest.mark.parametrize("given, said", [
        ({"height_kjmol": -2.0}, "digs the bias into the state"),
        ({"height_kjmol": 0.0}, "must be above 0"),
        ({"sigma": 0.0}, "no hill"),
        ({"height_kjmol": 0.0}, "leave the block out"),
        ({"sigma": -0.35}, "must be above 0"),
        ({"bias_factor": 0.5}, "below 1 they would grow"),
        ({"bias_factor": 1.0}, "must be above 1"),
        ({"pace_steps": 0}, "must be at least 1"),
        ({"pace_steps": -100}, "must be at least 1"),
    ])
    def test_in_a_metadynamics_block(self, given, said):
        with pytest.raises(ConfigError) as refused:
            validate_config(_study({"metadynamics": {**TORSION, **given}}),
                            require_systems=True)
        assert said in str(refused.value)
        # Named, which PLUMED's own words did not do.
        assert f"metadynamics.{next(iter(given))}" in str(refused.value)

    @pytest.mark.parametrize("given", [
        {"force_constant": 0.0}, {"force_constant": -2000.0}, {"steps": 0},
    ])
    def test_in_a_steered_block(self, given):
        with pytest.raises(ConfigError, match="must be a"
                           "|must be above|must be at least"):
            validate_config(_study({"steered": {**PULL, **given}}),
                            require_systems=True)

    def test_inside_a_wall(self):
        with pytest.raises(ConfigError, match="walls.kappa"):
            validate_config(_study({"metadynamics": {
                **TORSION, "walls": {"upper": 2.0, "kappa": -5}}}),
                require_systems=True)

    def test_inside_a_funnel(self):
        with pytest.raises(ConfigError, match="funnel.cylinder_radius_nm"):
            validate_config(_study({"metadynamics": {
                "collective_variable": "ligand_distance", "sigma": 0.05,
                "ligand_resname": "LIG", "site_selection": "protein",
                "funnel": {"axis_selection": "name CA",
                           "cylinder_radius_nm": 0.0}}}),
                require_systems=True)

    def test_inside_one_variable_of_two(self):
        with pytest.raises(ConfigError, match=r"variables\[1\].sigma"):
            validate_config(_study({"metadynamics": {"variables": [
                TORSION, {**TORSION, "sigma": -1}]}}), require_systems=True)


class TestAValueOfTheWrongKind:
    @pytest.mark.parametrize("given", [
        {"sigma": "abc"}, {"bias_factor": [10]}, {"height_kjmol": "x"},
    ])
    def test_a_number_that_is_not_one(self, given):
        with pytest.raises(ConfigError, match="Write it as a number") as refused:
            validate_config(_study({"metadynamics": {**TORSION, **given}}),
                            require_systems=True)
        assert next(iter(given)) in str(refused.value)

    def test_a_number_of_steps_that_is_not_whole(self):
        """2 ran and 2.7 was recorded."""
        with pytest.raises(ConfigError, match="is not whole") as refused:
            validate_config(_study({"metadynamics": {**TORSION,
                                                     "pace_steps": 2.7}}),
                            require_systems=True)
        assert "2 would run" in str(refused.value)

    def test_a_switch_that_is_not_one(self):
        with pytest.raises(ConfigError, match="true or false"):
            validate_config(_study({"metadynamics": {
                "collective_variable": "ligand_distance", "sigma": 0.05,
                "ligand_resname": "LIG", "site_selection": "protein",
                "unbounded": "yes"}}), require_systems=True)

    def test_a_true_switch_is_fine(self):
        validate_config(_study({"metadynamics": {
            "collective_variable": "ligand_distance", "sigma": 0.05,
            "ligand_resname": "LIG", "site_selection": "protein",
            "unbounded": True}}), require_systems=True)


class TestWhatIsStillAccepted:
    @pytest.mark.parametrize("block", [
        {"metadynamics": {**TORSION, "height_kjmol": 1.2, "pace_steps": 500,
                          "bias_factor": 10}},
        {"metadynamics": {**TORSION, "pace_steps": 500.0}},
        {"steered": {**PULL, "from": 0.3, "force_constant": 2000.0,
                     "steps": 500000}},
        # A pull towards 0, and a wall below the variable: a bound of its own
        # is not a bound on the value.
        {"steered": {**PULL, "to": 0.0}},
        {"metadynamics": {**TORSION, "walls": {"lower": -2.0, "upper": 2.0}}},
    ])
    def test_a_block_of_usable_values(self, block):
        validate_config(_study(block), require_systems=True)

    def test_the_registered_configs(self):
        import glob

        from fastmdxplora.config import load_config_file

        for path in sorted(glob.glob("preregistration/jcc/configs/*.y*ml")):
            validate_config(load_config_file(path), require_systems=True)

    def test_a_record_of_a_study_that_ran_with_one(self):
        """An older study is still read and reported on."""
        validate_config(_study({"metadynamics": {**TORSION,
                                                 "height_kjmol": -2.0}}),
                        require_systems=True, as_record=True)


class TestAHandWrittenPlumedBlock:
    def test_what_it_takes(self):
        validate_config(_study({"plumed": {"enabled": True,
                                           "script": "METAD ARG=d1 ..."}}),
                        require_systems=True)

    @pytest.mark.parametrize("given, said", [
        ({"input": "METAD ..."}, "did you mean 'script'?"),
        ({"bananas": 7}, "'bananas'"),
    ])
    def test_a_setting_it_does_not_have(self, given, said):
        with pytest.raises(ConfigError,
                           match="Unknown setting in the plumed block") as refused:
            validate_config(_study({"plumed": {"enabled": True, **given}}),
                            require_systems=True)
        assert said in str(refused.value)

    def test_the_names_the_runner_uses_are_not_a_person_s_to_set(self):
        """It builds its own copy of this block; `reanchor` written here
        would be setting the runner's working state."""
        with pytest.raises(ConfigError, match="Unknown setting"):
            validate_config(_study({"plumed": {
                "enabled": True, "script": "x", "reanchor": True}}),
                require_systems=True)

    def test_a_number_written_as_text_is_the_number(self):
        """YAML reads `1e4` as text, and the planner's `float()` reads it."""
        validate_config(_study({"metadynamics": {
            **TORSION, "height_kjmol": "1e4", "pace_steps": "500"}}),
            require_systems=True)

    def test_said_on_is_said_with_nothing_to_run(self):
        with pytest.raises(ConfigError, match="would be unbiased"):
            validate_config(_study({"plumed": {"enabled": True}}),
                            require_systems=True)

    def test_a_script_nothing_turns_on(self):
        with pytest.raises(ConfigError, match="would not be run"):
            validate_config(_study({"plumed": {"script": "METAD ..."}}),
                            require_systems=True)

    def test_enabled_as_text_counts_as_on_and_is_refused(self):
        with pytest.raises(ConfigError, match="any text is true"):
            validate_config(_study({"plumed": {"enabled": "no",
                                               "script": "x"}}),
                            require_systems=True)


class TestAStudyThatRanWithOne:
    """A value this release refuses is in records of studies that ran. Those
    studies must still be read, reported on, analysed and carried on: the
    route `fastmdx report` takes re-validates the recorded config as a
    study, so a refusal there stops the report of work already done."""

    def _read(self, block):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"metadynamics": block}}
        drop_what_no_run_used(config, pathlib.Path("."))
        validate_config(config, require_systems=True)
        return config["simulation"]["metadynamics"]

    def test_a_pace_that_is_not_whole_is_read_as_the_run_read_it(self):
        assert self._read({**TORSION, "pace_steps": 2.7})["pace_steps"] == 2

    def test_a_value_the_release_refuses_is_left_out_of_what_runs_again(self):
        assert "height_kjmol" not in self._read({**TORSION,
                                                 "height_kjmol": -2.0})

    def test_said_for_what_it_is(self, caplog):
        self._read({**TORSION, "height_kjmol": -2.0})
        said = " ".join(record.getMessage() for record in caplog.records)
        # Not "no run used it", nor that one did: it may not have begun.
        assert "a value this release refuses" in said
        assert "run used" not in said

    def test_a_number_written_as_text_is_left_alone(self):
        block = self._read({**TORSION, "walls": {"upper": "1e3",
                                                 "kappa": 1000}})
        assert block["walls"]["upper"] == "1e3"

    def test_and_what_the_method_does_have_is_untouched(self, caplog):
        whole = {**TORSION, "height_kjmol": 1.2, "pace_steps": 500}
        assert self._read(dict(whole)) == whole
        assert not caplog.records


class TestCarryingAStudyOnIsNotReadingIt:
    """Taking a value out of a record is right for reading it and wrong for
    running more of it: an unbiased control with `height_kjmol: 0` would
    come back biased at the method's default, and its record would not say
    so."""

    BLOCK = {**TORSION, "height_kjmol": 0.0}

    def test_reading_it_takes_the_value_out(self):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"metadynamics": dict(self.BLOCK)}}
        drop_what_no_run_used(config, pathlib.Path("."))
        assert "height_kjmol" not in config["simulation"]["metadynamics"]
        validate_config(config, require_systems=True)

    def test_carrying_it_on_refuses_and_says_what_to_do(self):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"metadynamics": dict(self.BLOCK)}}
        with pytest.raises(ConfigError, match="would simulate something else") as refused:
            drop_what_no_run_used(config, pathlib.Path("."), carrying_on=True)
        assert "resolved_config.yml" in str(refused.value)
        # And nothing is taken out on the way to refusing.
        assert config["simulation"]["metadynamics"]["height_kjmol"] == 0.0

    def test_a_name_no_run_used_is_still_taken_out_either_way(self):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"metadynamics": {**TORSION, "height": 2.0}}}
        drop_what_no_run_used(config, pathlib.Path("."), carrying_on=True)
        assert config["simulation"]["metadynamics"] == TORSION

    def test_and_a_pace_that_is_not_whole_is_read_as_it_ran(self):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"metadynamics": {**TORSION, "pace_steps": 2.7}}}
        drop_what_no_run_used(config, pathlib.Path("."), carrying_on=True)
        assert config["simulation"]["metadynamics"]["pace_steps"] == 2


class TestARuleTwoSettingsBreakTogether:
    """The record reader checks one setting at a time, so a rule that two
    break together (walls with no room, a script nothing turns on) used to
    refuse the study it was reading."""

    @pytest.mark.parametrize("block", [
        {"collective_variable": "distance", "selection_a": "a",
         "selection_b": "b", "sigma": 0.05, "walls": {"lower": 3, "upper": 2}},
        {**TORSION, "walls": {}},
    ])
    def test_a_metadynamics_record(self, block):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"metadynamics": dict(block)}}
        drop_what_no_run_used(config, pathlib.Path("."))
        validate_config(config, require_systems=True)

    @pytest.mark.parametrize("block", [
        {"enabled": "no", "script": "x"},
        {"enabled": True},
        {"enabled": True, "input": "x"},
        {"script": "x"},
    ])
    def test_a_plumed_record(self, block):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"plumed": dict(block)}}
        drop_what_no_run_used(config, pathlib.Path("."))
        validate_config({**config, "include_phase": ["analysis", "report"]},
                        require_systems=True)

    def test_what_this_release_reads_is_left_alone(self, caplog):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        whole = {"enabled": True, "script": "METAD ARG=d1 ..."}
        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"plumed": dict(whole)}}
        drop_what_no_run_used(config, pathlib.Path("."))
        assert config["simulation"]["plumed"] == whole
        assert not caplog.records


def test_a_torsion_s_walls_may_wrap():
    """`lower: 2.5, upper: -2.5` holds a torsion near trans, and PLUMED
    measures the distance to each wall round the circle."""
    validate_config(_study({"metadynamics": {
        **TORSION, "walls": {"lower": 2.5, "upper": -2.5}}}),
        require_systems=True)
    # On a coordinate that does not wrap, the same pair bounds nothing.
    with pytest.raises(ConfigError, match="no room between them"):
        validate_config(_study({"metadynamics": {
            "collective_variable": "distance", "selection_a": "a",
            "selection_b": "b", "sigma": 0.05,
            "walls": {"lower": 3.0, "upper": 2.0}}}), require_systems=True)


def test_the_report_says_what_the_run_read_a_pace_as():
    from fastmdxplora.report.document import _settings_listed

    said = "\n".join(_settings_listed(
        {"metadynamics": {**TORSION, "pace_steps": 2.7}}, pathlib.Path(".")))
    assert "2.7 was recorded and 2 ran" in said


class TestAnEmptySettingIsNotAWrongOne:
    """`null` where the planner reads "not given" is what the planner reads:
    a wall with one bound, a pull whose start is measured in the structure,
    a switch left unset. Only where the planner would read it with `float()`
    is an empty value refused."""

    @pytest.mark.parametrize("block", [
        {"metadynamics": {**TORSION, "walls": {"upper": 2.0, "lower": None}}},
        {"metadynamics": {**TORSION, "unbounded": None}},
        {"steered": {**PULL, "from": None}},
    ])
    def test_what_the_planner_reads_as_not_given(self, block):
        validate_config(_study(block), require_systems=True)

    def test_what_the_planner_reads_with_float(self):
        with pytest.raises(ConfigError, match="Leave it out"):
            validate_config(_study({"metadynamics": {**TORSION,
                                                     "height_kjmol": None}}),
                            require_systems=True)

    def test_a_pull_with_no_destination(self):
        with pytest.raises(ConfigError, match="nothing to steer"):
            validate_config(_study({"steered": {**PULL, "to": None}}),
                            require_systems=True)

    def test_an_empty_hill_width_is_the_width_refusal(self):
        with pytest.raises(ConfigError, match="needs a `sigma`"):
            validate_config(_study({"metadynamics": {**TORSION,
                                                     "sigma": None}}),
                            require_systems=True)

    def test_and_a_block_being_edited_keeps_its_empty_width(self):
        validate_config({"simulation": {"metadynamics": {**TORSION,
                                                         "sigma": None}}},
                        being_built=True)


class TestWhichEntranceIsRunningMoreOfTheStudy:
    """Every entrance that would simulate more refuses a value this release
    refuses; the ones that only read take it out."""

    RECORD = {"systems": [{"id": "a", "system": "x.pdb"}],
              "simulation": {"duration_ns": 1.0, "metadynamics": {
                  **TORSION, "height_kjmol": 0.0}}}

    def _study_folder(self, tmp_path):
        import yaml

        from fastmdxplora.config.recorded import RECORDED

        (tmp_path / RECORDED).write_text(yaml.safe_dump(self.RECORD),
                                         encoding="utf-8")
        return tmp_path

    @pytest.mark.parametrize("phases", [None, ["simulation"],
                                        ["setup", "simulation", "analysis"]])
    def test_a_command_that_simulates_refuses(self, tmp_path, phases):
        from fastmdxplora.config.recorded import study_config

        with pytest.raises(ConfigError, match="would simulate something else"):
            study_config(self._study_folder(tmp_path), phases)

    @pytest.mark.parametrize("phases", [["report"], ["analysis"],
                                        ["analysis", "report"]])
    def test_a_command_that_only_reads_takes_it_out(self, tmp_path, phases):
        from fastmdxplora.config.recorded import study_config

        config = study_config(self._study_folder(tmp_path), phases)
        assert "height_kjmol" not in config["simulation"]["metadynamics"]
        validate_config(config, require_systems=True)


def test_a_number_of_steps_no_run_could_read_is_not_called_what_ran():
    """`int("5e5")` is what the run does, and it raises: nothing ran."""
    from fastmdxplora.simulation.metadynamics import what_the_run_made_of_it

    assert what_the_run_made_of_it("steps", 2.7) == 2
    assert what_the_run_made_of_it("steps", "500000") == 500000
    assert what_the_run_made_of_it("steps", "5e5") is None


def test_the_report_says_both_things_about_one_block():
    from fastmdxplora.report.document import _settings_listed

    said = "\n".join(_settings_listed(
        {"metadynamics": {**TORSION, "pace_steps": 2.7, "height": 2.0}},
        pathlib.Path(".")))
    assert "used by no run" in said
    assert "2.7 was recorded and 2 ran" in said


def test_an_empty_width_in_a_pull_is_refused():
    """A pull supplies its own, and `setdefault` does not replace an empty
    one: it used to stop later, in metadynamics' words."""
    with pytest.raises(ConfigError, match="steered.sigma"):
        validate_config(_study({"steered": {**PULL, "sigma": None}}),
                        require_systems=True)


class TestTheRecordKeepsWhatTheRunUsed:
    """A command that only reads a study writes the config it read back as
    the study's record. Taking the value out of that config would take it
    out of the only copy there is -- a study set up but not yet simulated
    has no `simulation_parameters.json` to keep it -- and the simulation
    that followed would be biased with nothing refusing it."""

    BLOCK = {**TORSION, "height_kjmol": 0.0}

    def test_reading_keeps_it_where_the_pipeline_keeps_its_own(self):
        from fastmdxplora.config.recorded import AS_RECORDED, drop_what_no_run_used

        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"metadynamics": dict(self.BLOCK)}}
        drop_what_no_run_used(config, pathlib.Path("."))
        block = config["simulation"]["metadynamics"]
        assert "height_kjmol" not in block
        assert block[AS_RECORDED] == {"height_kjmol": 0.0}
        # And the config is one this release reads.
        validate_config(config, require_systems=True)

    def test_and_what_was_kept_still_stops_a_run(self):
        """The read config is written back as the record, so the next
        command reads what was kept and must refuse it just the same."""
        from fastmdxplora.config.recorded import drop_what_no_run_used

        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"metadynamics": dict(self.BLOCK)}}
        drop_what_no_run_used(config, pathlib.Path("."))
        with pytest.raises(ConfigError, match="would simulate something else"):
            drop_what_no_run_used(config, pathlib.Path("."), carrying_on=True)

    def test_a_name_the_pipeline_wrote_is_not_a_misspelt_setting(self):
        """`_ligand_protonation` and the rest are in records already."""
        validate_config(_study({"metadynamics": {
            **TORSION, "_as_recorded": {"height_kjmol": 0.0}}}),
            require_systems=True)


class TestWhatACleaRingKeeps:
    """A rule two settings break together is cleared for reading, and what
    it clears is kept the same way a refused value is: the record still
    says what the study was asked to do, and the next command that would
    simulate more of it refuses on what is there."""

    @pytest.mark.parametrize("block, where", [
        ({"metadynamics": {"variables": [TORSION, {**TORSION, "sigma": -1}]}},
         "metadynamics"),
        ({"plumed": {"enabled": "no", "script": "x"}}, "plumed"),
        ({"metadynamics": {"collective_variable": "distance",
                           "selection_a": "a", "selection_b": "b",
                           "sigma": 0.05,
                           "walls": {"lower": 3.0, "upper": 1.0}}},
         "metadynamics"),
    ])
    def test_read_then_written_back_still_refuses_a_run(self, block, where):
        import copy as copying

        from fastmdxplora.config.recorded import AS_RECORDED, drop_what_no_run_used

        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": copying.deepcopy(block)}
        drop_what_no_run_used(config, pathlib.Path("."))
        validate_config({**config, "include_phase": ["analysis", "report"]},
                        require_systems=True)
        kept = config["simulation"][where].get(AS_RECORDED)
        assert kept, "what was cleared is kept where the record says it"
        with pytest.raises(ConfigError, match="would simulate something else"):
            drop_what_no_run_used(config, pathlib.Path("."), carrying_on=True)


def test_a_value_put_right_clears_the_way():
    """The refusal's own remedy has to work: a value this release accepts,
    in the block, is what the study would run."""
    from fastmdxplora.config.recorded import AS_RECORDED, drop_what_no_run_used

    config = {"systems": [{"system": "x.pdb"}], "simulation": {
        "metadynamics": {**TORSION, "height_kjmol": 1.2,
                         AS_RECORDED: {"height_kjmol": 0.0}}}}
    drop_what_no_run_used(config, pathlib.Path("."), carrying_on=True)
    assert config["simulation"]["metadynamics"]["height_kjmol"] == 1.2


def test_what_a_reading_kept_is_read_as_it_is_found():
    """A record is a file people edit, and the refusal invites editing it."""
    from fastmdxplora.config.recorded import AS_RECORDED, drop_what_no_run_used

    for odd in ("oops", ["oops"], 7):
        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"metadynamics": {**TORSION, AS_RECORDED: odd}}}
        drop_what_no_run_used(config, pathlib.Path("."))


@pytest.mark.parametrize("key", ["_height", "_sigma", "_bananas"])
def test_an_underscore_does_not_excuse_a_misspelling(key):
    with pytest.raises(ConfigError, match="Unknown setting"):
        validate_config(_study({"metadynamics": {**TORSION, key: 2.0}}),
                        require_systems=True)


def test_the_report_does_not_print_what_a_reading_kept():
    from fastmdxplora.config.recorded import AS_RECORDED
    from fastmdxplora.report.document import _settings_listed

    said = "\n".join(_settings_listed(
        {"metadynamics": {**TORSION, AS_RECORDED: {"height_kjmol": 0.0}}},
        pathlib.Path(".")))
    assert AS_RECORDED not in said


def test_a_block_kept_whole_is_refused_as_a_block():
    """No one setting of it is named as the fault: what this release does
    not read is the block."""
    from fastmdxplora.config.recorded import drop_what_no_run_used

    config = {"systems": [{"system": "x.pdb"}],
              "simulation": {"plumed": {"enabled": "no", "script": "METAD"}}}
    drop_what_no_run_used(config, pathlib.Path("study"))
    with pytest.raises(ConfigError, match="a plumed block this release does "
                       "not read") as refused:
        drop_what_no_run_used(config, pathlib.Path("study"), carrying_on=True)
    assert "'script'" not in str(refused.value).split(":")[0]


class TestAResumeRefusesOnlyWhatItWouldSimulate:
    """A finished control with `height_kjmol: 0` could no longer be resumed,
    with nothing of it left to simulate."""

    def _run(self, root, step, **more):
        import yaml

        from tests.test_a_biased_production_is_not_run_over import _study as ran

        ran(root, "metadynamics", step, **more)
        record = root / "resolved_config.yml"
        config = yaml.safe_load(record.read_text(encoding="utf-8"))
        config["simulation"]["metadynamics"]["height_kjmol"] = 0
        record.write_text(yaml.safe_dump(config), encoding="utf-8")
        return root

    @pytest.fixture
    def explored(self, monkeypatch):
        from fastmdxplora import FastMDXplora
        from fastmdxplora.orchestrator import RunResult

        ran = []

        def explore(self, **_given):
            ran.append(self._config_data.get("include_phase"))
            return [RunResult(run_id="a", system="x.pdb", status="ok",
                              output_dir=self.output_dir)]

        monkeypatch.setattr(FastMDXplora, "explore", explore)
        return ran

    def test_production_done_is_analysed(self, tmp_path, explored):
        from fastmdxplora.simulation.resume import resume_study

        answer = resume_study(self._run(tmp_path / "s", 4000))
        assert answer["ok"] and answer["did"] == "analysed", answer
        assert explored == [["analysis", "report"]]

    def test_production_to_run_is_refused(self, tmp_path, explored):
        from fastmdxplora.simulation.resume import resume_study

        root = self._run(tmp_path / "s", 0, checkpoint=False)
        (root / "simulation" / "production.dcd").unlink()
        answer = resume_study(root)
        assert not answer["ok"] and "would simulate something else" in answer["error"]
        assert explored == []

    @pytest.mark.parametrize("swept", [False, True])
    def test_of_several_runs_only_the_one_to_simulate_is(self, tmp_path, monkeypatch, swept):
        import yaml

        from fastmdxplora.batch import explorer
        from fastmdxplora.orchestrator import RunResult
        from fastmdxplora.simulation.resume import resume_study

        control = {**TORSION, "height_kjmol": 0}
        (tmp_path / "x.pdb").write_text("END\n", encoding="utf-8")
        config = {"systems": [{"id": "a", "system": str(tmp_path / "x.pdb")}],
                  "simulation": {} if swept else {"metadynamics": control},
                  "sweep": {"simulation.metadynamics": [control, {**control, "sigma": 0.2}]}
                  if swept else {"simulation.temperature_K": [300, 310]}}
        study = tmp_path / "study"
        (study / "runs").mkdir(parents=True)
        (study / "resolved_config.yml").write_text(yaml.safe_dump(config), encoding="utf-8")
        (study / "batch_manifest.json").write_text('{"runs": []}', encoding="utf-8")
        real, begun = explorer._execute_run, []

        def execute(spec, run_out, *given, **more):
            if not begun:  # the first run finished before
                begun.append(run_out)
                return RunResult(run_id=spec["run_id"], system=spec["system"], status="ok",
                                 output_dir=pathlib.Path(run_out))
            return real(spec, run_out, *given, **more)

        monkeypatch.setattr(explorer, "_execute_run", execute)
        answer = resume_study(study)
        assert [run["status"] for run in answer["runs"]] == ["ok", "error"], answer
        assert "would simulate something else" in answer["runs"][1]["message"]
        assert answer["refused"] == [answer["runs"][1]["run"]]

    @pytest.mark.parametrize("phases, code", [
        (["--include-phase", "analysis", "report"], 0),
        (["--exclude-phase", "setup", "simulation"], 0), ([], 2)])
    def test_a_record_given_back_is_read_where_nothing_is_simulated(
            self, tmp_path, phases, code):
        from fastmdxplora.cli.main import main

        root = self._run(tmp_path / "s", 4000)
        assert main(["explore", "-c", str(root / "resolved_config.yml"), "--output",
                     str(tmp_path / "again"), "--dry-run", *phases]) == code


def test_a_swept_plumed_block_is_checked_as_the_others_are():
    def swept(block):
        return {"systems": [{"system": "x.pdb"}], "sweep": {"simulation.plumed": [block]}}

    validate_config(swept({"enabled": True, "script": "METAD ..."}), require_systems=True)
    for block in ({"enabled": True}, {"enabled": "no", "script": "METAD ..."}):
        with pytest.raises(ConfigError, match=r"sweep\[simulation.plumed\]\[0\]"):
            validate_config(swept(block), require_systems=True)


@pytest.mark.parametrize("name", ["metadynamics", "steered", "plumed"])
def test_a_new_study_of_what_a_reading_kept_alone_is_refused(name):
    study = _study({name: {"_as_recorded": {"height_kjmol": 0}}})
    with pytest.raises(ConfigError, match="holds only `_as_recorded`"):
        validate_config(study, require_systems=True)
    # Read to be analysed, or opened to be edited, it is not a new one.
    validate_config({**study, "include_phase": ["analysis"]}, require_systems=True)
    validate_config(study, being_built=True)


class TestARecordHoldingARefusedValueIsSaidTruly:
    """The check of a file to run said "Runs." of a study's record holding
    `height_kjmol: 0`, and the run was refused; the refusal said "The run used
    it" of a run that had not begun, over a fix that offered the same resume."""

    @pytest.fixture
    def not_begun(self, tmp_path):
        import yaml

        from tests.test_a_biased_production_is_not_run_over import _study as ran

        root = ran(tmp_path / "s", "metadynamics", 0, checkpoint=False)
        (root / "simulation" / "production.dcd").unlink()
        record = root / "resolved_config.yml"
        config = yaml.safe_load(record.read_text(encoding="utf-8"))
        config["simulation"]["metadynamics"]["height_kjmol"] = 0
        record.write_text(yaml.safe_dump(config), encoding="utf-8")
        return root

    def test_the_check_of_a_file_to_run_refuses_it(self, not_begun):
        import yaml

        from fastmdxplora.gui.config_builder import check_config_file

        record = not_begun / "resolved_config.yml"
        checked = check_config_file(str(record), to_run=True, base=not_begun)
        assert not checked["ok"] and "height_kjmol: 0" in checked["error"]
        assert checked["refusal"]["code"] == "config.option.not_permitted"
        assert checked["path"] == str(record)
        # Opened to be changed, or run for its analyses alone, it is read.
        assert check_config_file(str(record))["ok"]
        config = yaml.safe_load(record.read_text(encoding="utf-8"))
        record.write_text(yaml.safe_dump(
            {**config, "include_phase": ["analysis", "report"]}), encoding="utf-8")
        checked = check_config_file(str(record), to_run=True, base=not_begun)
        assert checked["ok"], checked

    def test_a_resume_refuses_it_once_and_is_not_offered_again(self, not_begun, caplog):
        from fastmdxplora.simulation.resume import resume_study, why_not_carried_on

        answer = resume_study(not_begun)
        assert not answer["ok"] and "height_kjmol: 0" in answer["error"]
        assert "run used" not in answer["error"].lower()
        assert why_not_carried_on(not_begun) == answer["error"]
        assert sum("this release refuses" in one.getMessage()
                   for one in caplog.records) == 1

    @pytest.mark.parametrize("block", [
        {"walls": {"lower": 1.5, "upper": 0.5}}, {"sigma": None}])
    def test_nor_is_a_rule_broken_said_used(self, block):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        held = {**TORSION, "collective_variable": "distance", **block}
        with pytest.raises(ConfigError, match="The record of this study says so") as refused:
            drop_what_no_run_used({"simulation": {"metadynamics": held}},
                                  pathlib.Path("study"), carrying_on=True)
        assert "run used" not in str(refused.value)


def test_a_pull_with_no_end_is_refused_before_setup():
    block = {"collective_variable": "distance", "selection_a": "index 0",
             "selection_b": "index 3"}
    with pytest.raises(ConfigError, match="needs a `to`"):
        validate_config(_study({"steered": block}), require_systems=True)
    validate_config(_study({"steered": {**block, "to": 1.5}}), require_systems=True)
    validate_config(_study({"steered": block}), being_built=True)


def test_a_value_is_said_as_it_was_written():
    with pytest.raises(ConfigError, match=r"is -2, and it must be above 0\. It is"):
        validate_config(_study({"metadynamics": {**TORSION, "height_kjmol": -2}}))
