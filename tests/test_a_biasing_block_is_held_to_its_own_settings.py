"""A setting a biasing block does not have is refused, not recorded as used.

`height: 2.0` was accepted, PLUMED was given the default 1.2, and
`simulation_parameters.json`, `resolved_config.yml` and the report all said
2.0. A paper written from that report states numbers no run simulated. The
umbrella block has refused a misspelt setting since its own was found;
metadynamics and steered pulling did not.
"""

from __future__ import annotations

import copy
import pathlib

import pytest

from fastmdxplora.config import validate_config
from fastmdxplora.config.loader import ConfigError
from fastmdxplora.simulation.metadynamics import (
    FUNNEL_KEYS,
    METADYNAMICS_KEYS,
    STEERED_KEYS,
    WALL_KEYS,
)

TORSION = {"collective_variable": "torsion", "selection": "name CA", "sigma": 0.35}
PULL = {"collective_variable": "distance", "selection_a": "name CA",
        "selection_b": "name CB", "to": 1.5}


def _study(block):
    return {"systems": [{"system": "x.pdb"}], "simulation": block}


class TestWhatIsRefused:
    @pytest.mark.parametrize("given, said", [
        ({"height": 2.0}, "'height' (did you mean 'height_kjmol'?)"),
        ({"pace": 100}, "'pace' (did you mean 'pace_steps'?)"),
        ({"biasfactor": 20}, "'biasfactor' (did you mean 'bias_factor'?)"),
        ({"bananas": 7}, "'bananas'"),
    ])
    def test_a_metadynamics_setting_that_does_not_exist(self, given, said):
        with pytest.raises(ConfigError, match="Unknown setting in the metadynamics block") as refused:
            validate_config(_study({"metadynamics": {**TORSION, **given}}),
                            require_systems=True)
        assert said in str(refused.value)
        assert refused.value.refusal.code == "simulation.cv.unknown"
        # What it would have done, and what is accepted instead.
        assert "Nothing would use it" in str(refused.value)
        assert "height_kjmol" in str(refused.value)

    @pytest.mark.parametrize("given, said", [
        ({"kappa": 100.0}, "'kappa' (did you mean 'force_constant'?)"),
        ({"bananas": 7}, "'bananas'"),
    ])
    def test_a_steered_setting_that_does_not_exist(self, given, said):
        with pytest.raises(ConfigError, match="Unknown setting in the steered block") as refused:
            validate_config(_study({"steered": {**PULL, **given}}), require_systems=True)
        assert said in str(refused.value)

    def test_one_in_a_variable_of_a_two_variable_block(self):
        with pytest.raises(ConfigError, match="did you mean 'sigma'"):
            validate_config(_study({"metadynamics": {
                "height_kjmol": 1.2,
                "variables": [TORSION, {**TORSION, "width": 0.35}]}}),
                require_systems=True)

    def test_hills_with_no_width_are_refused_while_the_file_is_read(self):
        """It used to stop after setup had run, where the umbrella's own
        mistakes are found before anything does."""
        without = {k: v for k, v in TORSION.items() if k != "sigma"}
        with pytest.raises(ConfigError, match="needs a `sigma`") as refused:
            validate_config(_study({"metadynamics": without}), require_systems=True)
        assert "(torsion)" in str(refused.value)
        assert refused.value.refusal.code == "simulation.cv.missing_companion"

    def test_and_in_one_variable_of_two(self):
        without = {k: v for k, v in TORSION.items() if k != "sigma"}
        with pytest.raises(ConfigError, match="needs a `sigma`"):
            validate_config(_study({"metadynamics": {"variables": [TORSION, without]}}),
                            require_systems=True)

    def test_a_system_s_own_block_is_held_to_it_too(self):
        with pytest.raises(ConfigError, match="Unknown setting in the metadynamics block"):
            validate_config({"systems": [{"system": "x.pdb", "simulation": {
                "metadynamics": {**TORSION, "height": 2.0}}}]}, require_systems=True)


class TestWhatIsAccepted:
    @pytest.mark.parametrize("block", [
        {"metadynamics": TORSION},
        {"metadynamics": {**TORSION, "height_kjmol": 1.2, "pace_steps": 500,
                          "bias_factor": 10, "walls": {"upper": 2.0}}},
        {"metadynamics": {"height_kjmol": 1.2, "bias_factor": 15,
                          "variables": [TORSION, TORSION]}},
        {"steered": PULL},
        {"steered": {**PULL, "from": 0.3, "force_constant": 2000.0, "steps": 500000}},
        # A pull takes a sigma it does not use, as the planner says.
        {"steered": {**PULL, "sigma": 0.05}},
    ])
    def test_a_block_of_real_settings(self, block):
        validate_config(_study(block), require_systems=True)

    def test_the_registered_configs(self):
        """`variables` was read by the planner and missing from the list."""
        import glob

        from fastmdxplora.config import load_config_file

        found = 0
        for path in sorted(glob.glob("preregistration/jcc/configs/*.y*ml")):
            data = load_config_file(path)
            validate_config(data, require_systems=True)
            found += 1
        assert found >= 20
        assert "variables" in METADYNAMICS_KEYS

    def test_a_record_of_an_older_study_still_reads(self):
        """A study run before this was refused is still reported on."""
        validate_config(_study({"metadynamics": {**TORSION, "height": 2.0}}),
                        require_systems=True, as_record=True)


def _read_at_the_top_level(source: str) -> set[str]:
    """Every `spec.get("x")` and `spec["x"]` in a planner, which is what the
    accepted list has to hold. Read from the source rather than listed by
    hand: a list kept by hand is how `variables`, `q_cutoff` and
    `coordination_r0` were read by the planner and refused by the check."""
    import re

    return set(re.findall(r'(?<![\w_])spec(?:\.get\(|\[)"(\w+)"', source))


def test_the_metadynamics_list_holds_every_setting_the_planner_reads():
    import inspect

    from fastmdxplora.simulation import metadynamics

    read = _read_at_the_top_level(
        inspect.getsource(metadynamics.plan_from_config)
        + inspect.getsource(metadynamics.plan_pair_from_config))
    assert {"sigma", "variables", "q_cutoff", "coordination_r0"} <= read
    assert read - METADYNAMICS_KEYS == set()


def test_the_steered_list_holds_every_setting_the_pull_reads():
    import inspect

    from fastmdxplora.simulation import metadynamics, steered

    read = (_read_at_the_top_level(inspect.getsource(steered.plan_steered))
            | _read_at_the_top_level(
                inspect.getsource(metadynamics.plan_from_config)))
    assert {"to", "from", "force_constant", "steps"} <= read
    # A pull lays no hills, so the deposition settings are read by the shared
    # planner and used by nothing: refused rather than accepted and ignored.
    lays_hills = {"height_kjmol", "pace_steps", "bias_factor"}
    # The bounds are read by the shared planner and written only into a
    # metadynamics script: the pull sets `unbounded` for itself and a wall
    # given to it would never be applied.
    bounds = {"walls", "funnel", "unbounded"}
    assert read - lays_hills - bounds - STEERED_KEYS == set()
    assert not ((lays_hills | bounds) & STEERED_KEYS)


def test_the_bound_lists_hold_what_the_bounds_read():
    import inspect
    import re

    from fastmdxplora.simulation import metadynamics

    source = inspect.getsource(metadynamics.plan_from_config)
    for name, keys in (("wall", WALL_KEYS), ("funnel", FUNNEL_KEYS)):
        read = set(re.findall(rf'{name}_spec(?:\.get\(|\[)"(\w+)"', source))
        assert read, name
        assert read - keys == set(), name


def test_a_setting_given_one_level_out_is_named_where_it_belongs():
    """`upper: 2.0` beside the variable did nothing; the wall is in `walls`."""
    with pytest.raises(ConfigError, match="belongs inside 'walls'"):
        validate_config(_study({"metadynamics": {**TORSION, "upper": 2.0}}),
                        require_systems=True)
    with pytest.raises(ConfigError, match="belongs inside 'funnel'"):
        validate_config(_study({"metadynamics": {**TORSION, "alpha_rad": 0.5}}),
                        require_systems=True)


@pytest.mark.parametrize("bound, given", [
    ("walls", {"uppper": 2.0}),
    ("walls", {"upper": 2.0, "kappaa": 1000}),
    ("funnel", {"alpha": 0.5}),
])
def test_a_misspelt_bound_setting(bound, given):
    with pytest.raises(ConfigError, match=f"Unknown setting in the {bound} block"):
        validate_config(_study({"metadynamics": {**TORSION, bound: given}}),
                        require_systems=True)


def test_a_block_that_names_no_variable_at_all():
    """`metadynamics: {height_kjmol: 1.2}` is hills over nothing."""
    with pytest.raises(ConfigError, match="needs a `sigma`"):
        validate_config(_study({"metadynamics": {"height_kjmol": 1.2}}),
                        require_systems=True)


@pytest.mark.parametrize("block", [
    {"metadynamics": {"collective_variable": "q", "selection": "protein",
                      "sigma": 0.05, "q_cutoff": 0.45, "q_beta": 50.0,
                      "q_lambda": 1.8, "q_min_seq_separation": 4}},
    {"metadynamics": {"collective_variable": "coordination", "sigma": 0.5,
                      "selection_a": "name CA", "selection_b": "name CB",
                      "coordination_r0": 0.3}},
    {"metadynamics": {"collective_variable": "ligand_distance", "sigma": 0.05,
                      "ligand_resname": "LIG", "site_selection": "protein",
                      "walls": {"upper": 2.0, "kappa": 1000.0}}},
    {"metadynamics": {"collective_variable": "ligand_distance", "sigma": 0.05,
                      "ligand_resname": "LIG", "site_selection": "protein",
                      "funnel": {"axis_selection": "name CA",
                                 "alpha_rad": 0.55,
                                 "switch_distance_nm": 1.5,
                                 "cylinder_radius_nm": 0.1,
                                 "kappa": 15000.0}}},
    {"steered": {"collective_variable": "q", "selection": "protein",
                 "to": 0.9, "q_cutoff": 0.45}},
])
def test_what_each_variable_s_own_definition_takes(block):
    """A setting the planner reads is accepted here, or a valid study is
    refused by the guard meant to protect it."""
    validate_config(_study(block), require_systems=True)


def test_a_swept_block_is_held_to_it_too():
    """A sweep over biasing blocks sets the option directly, not a block."""
    with pytest.raises(ConfigError, match="Unknown setting in the metadynamics block"):
        validate_config({
            "systems": [{"system": "x.pdb"}],
            "sweep": {"simulation.metadynamics": [TORSION, {**TORSION, "pace": 10}]},
        }, require_systems=True)


class TestAStudyThatAlreadyRan:
    """A release before this accepted `height`, ran at the default, and
    recorded 2.0. That study has to stay readable: reporting it, analysing
    it and carrying it on are what its author does next."""

    def _study(self, tmp_path):
        import yaml

        record = {"systems": [{"id": "a", "system": "x.pdb"}],
                  "output": str(tmp_path),
                  "simulation": {"duration_ns": 1.0, "metadynamics": {
                      "collective_variable": "distance",
                      "selection_a": "resid 0", "selection_b": "resid 2",
                      "sigma": 0.05, "height": 2.0}}}
        (tmp_path / "resolved_config.yml").write_text(
            yaml.safe_dump(record), encoding="utf-8")
        return tmp_path

    def test_the_setting_is_left_out_of_what_is_run_again(self, tmp_path, caplog):
        from fastmdxplora.config.recorded import study_config

        config = study_config(self._study(tmp_path))
        assert config is not None
        assert "height" not in config["simulation"]["metadynamics"]
        # And what the run did use is untouched.
        assert config["simulation"]["metadynamics"]["sigma"] == 0.05
        # Said, not done quietly: the record and the setting are named.
        assert any("metadynamics.height" in record.getMessage()
                   for record in caplog.records)

    def test_so_the_config_it_gives_back_validates(self, tmp_path):
        from fastmdxplora.config.recorded import study_config

        config = study_config(self._study(tmp_path))
        validate_config(config, require_systems=True)

    def test_the_report_says_the_setting_was_not_used(self):
        from fastmdxplora.report.document import _settings_listed

        lines = _settings_listed(
            {"metadynamics": {"collective_variable": "distance",
                              "selection_a": "a", "selection_b": "b",
                              "sigma": 0.05, "height": 2.0}},
            pathlib.Path("."))
        said = "\n".join(lines)
        assert "`height`" in said
        assert "used by no run" in said

    def test_and_says_nothing_of_the_sort_about_a_settled_block(self):
        from fastmdxplora.report.document import _settings_listed

        lines = _settings_listed(
            {"metadynamics": {"collective_variable": "distance",
                              "selection_a": "a", "selection_b": "b",
                              "sigma": 0.05, "height_kjmol": 1.2}},
            pathlib.Path("."))
        assert "used by no run" not in "\n".join(lines)


class TestAConfigOpenedForEditing:
    """The Config Builder holds a block a field at a time, so opening one
    does not ask for what a study needs only when it starts. What the form
    says before Run is another matter: "Checks pass" beside an enabled Run
    on a study the command line refuses is the defect that rule exists to
    stop."""

    def _without_sigma(self):
        return {"systems": [{"system": "x.pdb"}], "simulation": {
            "metadynamics": {"collective_variable": "torsion",
                             "selection": "name CA"}}}

    def test_opening_it_does_not_ask_for_the_hill_width(self):
        validate_config(self._without_sigma(), being_built=True)

    def test_the_form_asks_before_run(self):
        from fastmdxplora.gui.config_builder import render_config

        said = render_config(self._without_sigma())
        assert not said["ok"]
        assert "needs a `sigma`" in said["error"]

    def test_the_builder_opens_a_saved_file_that_has_none(self):
        from fastmdxplora.gui.config_builder import check_config

        assert check_config(self._without_sigma())["ok"]

    def test_but_a_typo_is_a_typo_wherever_the_block_is_read(self):
        from fastmdxplora.gui.config_builder import check_config

        said = check_config({"systems": [{"system": "x.pdb"}], "simulation": {
            "metadynamics": {"collective_variable": "torsion",
                             "selection": "name CA", "sigma": 0.3,
                             "height": 2.0}}})
        assert not said["ok"]
        assert "did you mean 'height_kjmol'" in said["error"]


class TestWhatIsTakenOutOfARecord:
    """What is dropped is the setting, never what holds it."""

    def _dropped(self, config):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        drop_what_no_run_used(config, pathlib.Path("."))
        return config

    def test_two_settings_in_one_block_both_go(self):
        config = self._dropped({"simulation": {"metadynamics": {
            **TORSION, "height": 2.0, "pace": 100}}})
        assert config["simulation"]["metadynamics"] == TORSION
        validate_config({**config, "systems": [{"system": "x.pdb"}]},
                        require_systems=True)

    def test_a_typo_inside_a_wall_takes_the_typo_not_the_wall(self):
        config = self._dropped({"simulation": {"metadynamics": {
            **TORSION, "walls": {"upper": 2.0, "kappaa": 1}}}})
        assert config["simulation"]["metadynamics"]["walls"] == {"upper": 2.0}

    def test_a_setting_inside_one_of_two_variables_keeps_the_variables(self):
        config = self._dropped({"simulation": {"metadynamics": {
            "height_kjmol": 1.2, "sigma": 0.35,
            "variables": [TORSION, {**TORSION, "height_kjmol": 3.0}]}}})
        block = config["simulation"]["metadynamics"]
        assert [entry["collective_variable"] for entry in block["variables"]] \
            == ["torsion", "torsion"]
        assert block["variables"][1] == TORSION
        # The one the block never used goes; the one it used stays.
        assert "sigma" not in block
        assert block["height_kjmol"] == 1.2

    def test_a_system_s_own_block_is_read_too(self):
        config = self._dropped({"systems": [{"id": "a", "system": "x.pdb",
                                             "simulation": {"metadynamics": {
                                                 **TORSION, "height": 2.0}}}]})
        assert config["systems"][0]["simulation"]["metadynamics"] == TORSION
        validate_config(config, require_systems=True)

    def test_an_umbrella_record_as_well(self):
        """A record's umbrella block is read the same way, so a setting
        umbrella does not have is taken out of what runs again rather than
        refusing the study."""
        block = {"collective_variable": "distance", "from": 0.3, "to": 1.2,
                 "n_windows": 6, "force_constant": 1000.0,
                 "selection_a": "name CA", "selection_b": "name CB",
                 "bananas": 7}
        config = self._dropped({"systems": [{"system": "x.pdb"}],
                                "simulation": {"umbrella": block}})
        assert "bananas" not in config["simulation"]["umbrella"]
        validate_config(config, require_systems=True)

    def test_a_record_the_method_does_have_is_left_alone(self, caplog):
        whole = {"collective_variable": "ligand_distance", "sigma": 0.05,
                 "ligand_resname": "LIG", "site_selection": "protein",
                 "height_kjmol": 1.2, "walls": {"upper": 2.0}}
        config = self._dropped({"simulation": {"metadynamics": dict(whole)}})
        assert config["simulation"]["metadynamics"] == whole
        assert not caplog.records

    def test_a_key_that_is_not_a_word(self):
        """A record is YAML, and YAML reads `1:` as an integer."""
        config = self._dropped({"simulation": {"metadynamics": {**TORSION, 1: 2}}})
        assert config["simulation"]["metadynamics"] == TORSION


def test_a_bare_value_where_a_wall_belongs():
    with pytest.raises(ConfigError, match="not as a bare value"):
        validate_config(_study({"metadynamics": {**TORSION, "walls": 2.5}}),
                        require_systems=True)


def test_a_key_that_is_not_a_word_is_refused_not_raised_over():
    with pytest.raises(ConfigError, match="Unknown setting"):
        validate_config(_study({"metadynamics": {**TORSION, 1: 2}}),
                        require_systems=True)


def test_the_report_names_the_setting_and_not_what_holds_it():
    from fastmdxplora.report.document import _settings_listed

    lines = _settings_listed(
        {"metadynamics": {**TORSION, "walls": {"upper": 2.0, "kappaa": 1}}},
        pathlib.Path("."))
    said = "\n".join(lines)
    assert "walls.kappaa" in said
    assert "`walls` was recorded" not in said


class TestTwoVariablesAsTheDocsWriteThem:
    """Each variable keeps its own hill width and its own bounds: the pair
    script writes `uwall_cv1: UPPER_WALLS ARG=cv1` per variable. One
    deposition is written for both, from the first entry."""

    LIGAND = {"collective_variable": "ligand_distance", "sigma": 0.05,
              "ligand_resname": "LIG", "site_selection": "protein",
              "walls": {"upper": 2.5}}

    def test_a_wall_inside_a_variable(self):
        validate_config(_study({"metadynamics": {
            "height_kjmol": 1.2, "variables": [self.LIGAND, TORSION]}}),
            require_systems=True)

    def test_an_unbounded_ligand_variable(self):
        without = {k: v for k, v in self.LIGAND.items() if k != "walls"}
        validate_config(_study({"metadynamics": {
            "variables": [{**without, "unbounded": True}, TORSION]}}),
            require_systems=True)

    def test_the_first_entry_may_carry_the_deposition(self):
        validate_config(_study({"metadynamics": {"variables": [
            {**TORSION, "height_kjmol": 0.8, "pace_steps": 250}, TORSION]}}),
            require_systems=True)

    def test_and_the_second_may_not(self):
        with pytest.raises(ConfigError, match="from the first"):
            validate_config(_study({"metadynamics": {"variables": [
                TORSION, {**TORSION, "height_kjmol": 0.8}]}}),
                require_systems=True)

    def test_none_of_it_is_dropped_from_a_record(self):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        block = {"variables": [{**TORSION, "height_kjmol": 0.8,
                                "pace_steps": 250, "walls": {"upper": 2.0}},
                               TORSION]}
        config = {"simulation": {"metadynamics": copy.deepcopy(block)}}
        drop_what_no_run_used(config, pathlib.Path("."))
        assert config["simulation"]["metadynamics"] == block


def test_the_report_says_what_the_run_was_given_instead():
    from fastmdxplora.report.document import _settings_listed

    said = "\n".join(_settings_listed(
        {"metadynamics": {**TORSION, "height": 2.0}}, pathlib.Path(".")))
    assert "The run used `height_kjmol`: 1.2" in said
    # And where the block also holds the real one, that is what ran.
    said = "\n".join(_settings_listed(
        {"metadynamics": {**TORSION, "height": 2.0, "height_kjmol": 1.5}},
        pathlib.Path(".")))
    assert "`height_kjmol`: 1.5" in said


class TestDepositionGivenTwiceToAPair:
    """The first variable's deposition is what PLUMED is written with, so
    the same setting at the top level is read and never used."""

    BLOCK = {"height_kjmol": 1.2,
             "variables": [{"collective_variable": "torsion",
                            "selection": "name CA", "sigma": 0.35,
                            "height_kjmol": 0.8},
                           {"collective_variable": "torsion",
                            "selection": "name CB", "sigma": 0.35}]}

    def test_a_config_that_gives_it_twice_is_refused(self):
        with pytest.raises(ConfigError, match="in one place") as refused:
            validate_config(_study({"metadynamics": copy.deepcopy(self.BLOCK)}),
                            require_systems=True)
        assert "first variable" in str(refused.value)

    def test_a_record_keeps_the_one_the_run_used(self):
        from fastmdxplora.config.recorded import drop_what_no_run_used

        config = {"systems": [{"system": "x.pdb"}],
                  "simulation": {"metadynamics": copy.deepcopy(self.BLOCK)}}
        drop_what_no_run_used(config, pathlib.Path("."))
        block = config["simulation"]["metadynamics"]
        assert "height_kjmol" not in block
        assert block["variables"][0]["height_kjmol"] == 0.8
        validate_config(config, require_systems=True)

    def test_and_the_report_says_the_number_that_ran(self):
        from fastmdxplora.report.document import _settings_listed

        said = "\n".join(_settings_listed(
            {"metadynamics": copy.deepcopy(self.BLOCK)}, pathlib.Path(".")))
        assert "The run used `height_kjmol`: 0.8" in said


def test_a_funnel_over_a_pair_is_told_what_a_funnel_is():
    with pytest.raises(ConfigError, match="not combined with a second"):
        validate_config(_study({"metadynamics": {
            "variables": [TORSION, TORSION],
            "funnel": {"axis_selection": "name CA"}}}), require_systems=True)


def test_the_report_never_calls_an_unused_number_the_one_that_ran():
    """The deposition is written once for the block, from the first
    variable: where a setting sits in the record says nothing about which
    number PLUMED was given."""
    from fastmdxplora.report.document import _settings_listed

    said = "\n".join(_settings_listed({"metadynamics": {"variables": [
        {**TORSION, "height_kjmol": 0.8},
        {**TORSION, "height_kjmol": 2.0}]}}, pathlib.Path(".")))
    assert "The run used `height_kjmol`: 0.8" in said
    assert "2.0." not in said.split("The run used")[1]


def test_an_empty_variables_list_is_one_variable():
    """The runner reads a block with no entries as one variable; refusing
    it here, or dropping its variable out of a record, would be this
    change's own defect."""
    from fastmdxplora.config.recorded import drop_what_no_run_used

    block = {**TORSION, "variables": [], "height_kjmol": 1.2}
    validate_config(_study({"metadynamics": dict(block)}), require_systems=True)
    config = {"simulation": {"metadynamics": dict(block)}}
    drop_what_no_run_used(config, pathlib.Path("."))
    assert config["simulation"]["metadynamics"] == block


def test_a_funnel_inside_a_variable_is_refused_while_the_file_is_read():
    """It was accepted here and refused by the planner after setup."""
    with pytest.raises(ConfigError, match="not combined with a second"):
        validate_config(_study({"metadynamics": {"variables": [
            {"collective_variable": "ligand_distance", "sigma": 0.05,
             "ligand_resname": "LIG", "site_selection": "protein",
             "funnel": {"axis_selection": "name CA"}},
            TORSION]}}), require_systems=True)


def test_an_umbrella_record_is_read_by_the_phase_settings_reader(tmp_path):
    """`again.py` reads a study's settings through this. `switch_distance_nm`
    stays accepted by an umbrella block for now, because that block is
    checked inside `expand_umbrella` as the file is read, before a record
    can have anything taken out of it."""
    import yaml

    from fastmdxplora.config.recorded import RECORDED, phase_settings

    record = {"systems": [{"id": "a", "system": "x.pdb"}],
              "simulation": {"duration_ns": 1.0, "umbrella": {
                  "collective_variable": "distance", "from": 0.3, "to": 1.2,
                  "n_windows": 6, "force_constant": 1000.0,
                  "selection_a": "name CA", "selection_b": "name CB",
                  "switch_distance_nm": 1.0}}}
    (tmp_path / RECORDED).write_text(yaml.safe_dump(record), encoding="utf-8")
    settings = phase_settings(tmp_path / RECORDED, "simulation")
    assert settings


def test_a_key_that_is_not_a_word_in_an_umbrella_block():
    from fastmdxplora.simulation.umbrella import check_umbrella_keys

    with pytest.raises(ConfigError, match="Unknown umbrella setting"):
        check_umbrella_keys({"collective_variable": "distance", 1: 2})


HILLS = {"collective_variable": "phi_psi", "residue_index": 1, "sigma": [0.35, 0.35],
         "height": 2.0}


def test_a_study_of_several_recorded_with_one_is_carried_on(tmp_path, monkeypatch):
    """Resuming it was refused for the setting, its runs to come never run."""
    import yaml

    from fastmdxplora.batch.explorer import BatchExplorer
    from fastmdxplora.simulation.resume import resume_batch

    (tmp_path / "runs").mkdir()
    (tmp_path / "resolved_config.yml").write_text(yaml.safe_dump({
        "systems": [{"id": "a", "system": "1L2Y"}, {"id": "b", "system": "1UBQ"}],
        "simulation": {"duration_ns": 1.0, "metadynamics": dict(HILLS)}}), encoding="utf-8")
    seen = []
    monkeypatch.setattr(BatchExplorer, "run", lambda self: seen.append(self._raw) or [])
    answer = resume_batch(tmp_path)
    assert seen, answer
    assert "height" not in seen[0]["simulation"]["metadynamics"]


def test_a_swept_one_is_refused_of_a_new_study_and_read_of_a_record():
    study = {"systems": [{"id": "a", "system": "1L2Y"}], "simulation": {"duration_ns": 1.0},
             "sweep": {"simulation.metadynamics": [dict(HILLS)]}}
    with pytest.raises(ConfigError, match="height"):
        validate_config(study, require_systems=True)
    # Its runs' folders are named for the values as they were given.
    validate_config(study, require_systems=True, carried_on=True)
    validate_config({**study, "include_phase": ["analysis", "report"]}, require_systems=True)
