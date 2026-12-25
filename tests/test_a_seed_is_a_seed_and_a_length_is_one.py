"""A seed of 0 is not a seed, and a length in the wrong unit is not refused.

`simulation.random_seed: 0` gave a different run every time, because OpenMM
reads 0 as a request to choose a seed rather than as one, while the record
said 0 and the report said a rerun repeats. The barostat was never seeded
at all, so a constant-pressure study repeated its velocities and not its
volume moves. And an analysis setting was read only when the analysis phase
started, so `sasa.probe_radius: 1.4` (the water probe in angstrom) gave a
surface seven times the right one after the simulation had run.
"""

from __future__ import annotations

import pytest

from fastmdxplora.config import validate_config
from fastmdxplora.config.loader import ConfigError


class TestASeedOfZero:
    def test_is_drawn_and_said(self):
        from fastmdxplora.simulation.runner import the_seed_this_run_uses

        seed, drawn = the_seed_this_run_uses(0)
        assert drawn
        assert 1 <= seed < 2 ** 31 - 1

    def test_a_seed_given_is_the_seed_used(self):
        from fastmdxplora.simulation.runner import the_seed_this_run_uses

        assert the_seed_this_run_uses(5) == (5, False)
        assert the_seed_this_run_uses(None) == (None, False)

    def test_two_runs_of_it_draw_two_seeds(self):
        """A sweep over `[0, 1, 2]` is a natural thing to write."""
        from fastmdxplora.simulation.runner import the_seed_this_run_uses

        drawn = {the_seed_this_run_uses(0)[0] for _ in range(20)}
        assert len(drawn) > 1

    def test_a_bilayer_s_packing_is_seeded_where_the_study_said_zero(self):
        """`setup.random_seed: 0` repeated everything but the packing, whose
        integrator OpenMM seeds for itself when it is given 0."""
        from fastmdxplora.setup.prepare import _PACKING_SEED_FOR_ZERO

        assert _PACKING_SEED_FOR_ZERO != 0

    def test_the_report_says_the_seed_the_run_used(self):
        from fastmdxplora.report.methods import _flatten

        flat = _flatten({"parameters": {"random_seed": 0},
                                 "resolved": {"random_seed": 1234}})
        assert flat["random_seed"] == 1234
        assert flat["_random_seed_drawn_for_zero"] is True

    def test_and_leaves_a_seed_the_study_gave_alone(self):
        from fastmdxplora.report.methods import _flatten

        flat = _flatten({"parameters": {"random_seed": 7},
                                 "resolved": {}})
        assert flat["random_seed"] == 7
        assert "_random_seed_drawn_for_zero" not in flat


class TestAnAnalysisSettingIsReadBeforeTheRun:
    def _study(self, options):
        return {"systems": [{"system": "x.pdb"}],
                "analysis": {"options": options}}

    @pytest.mark.parametrize("options, said", [
        ({"sasa": {"probe_radius": 1.4}}, "water probe in angstrom"),
        ({"sasa": {"probe_radius": -3}}, "at least 0"),
        ({"sasa": {"n_sphere_points": -3}}, "at least 20"),
        ({"hbonds": {"distance_cutoff": 3.5}}, "donor"),
        ({"hbonds": {"distance_cutoff": -3}}, "above 0"),
        ({"hbonds": {"angle_cutoff": 400}}, "at most 180"),
        ({"hbonds": {"freq": 30}}, "fraction, not a percentage"),
        ({"qvalue": {"beta": -3}}, "above 0"),
        ({"qvalue": {"lambda_factor": -3}}, "above 0"),
        ({"qvalue": {"min_seq_separation": -1}}, "at least 0"),
        ({"cluster": {"n_clusters": 0}}, "at least 1"),
        ({"cluster": {"eps": -3}}, "above 0"),
        ({"dimred": {"perplexity": -3}}, "above 0"),
    ])
    def test_a_value_the_setting_cannot_have(self, options, said):
        with pytest.raises(ConfigError) as refused:
            validate_config(self._study(options), require_systems=True)
        assert said in str(refused.value)
        # Named, with its analysis, so a reader knows where to look.
        assert next(iter(options)) in str(refused.value)

    def test_a_value_of_the_wrong_kind(self):
        """`cluster.n_clusters: abc` was found when the simulation, perhaps
        days long, had ended."""
        with pytest.raises(ConfigError, match="n_clusters"):
            validate_config(self._study({"cluster": {"n_clusters": "abc"}}),
                            require_systems=True)

    def test_a_choice_the_analysis_does_not_have(self):
        with pytest.raises(ConfigError, match="mode must be one of"):
            validate_config(self._study({"sasa": {"mode": "bananas"}}),
                            require_systems=True)

    @pytest.mark.parametrize("options", [
        {"sasa": {"probe_radius": 0.14, "n_sphere_points": 960}},
        {"hbonds": {"distance_cutoff": 0.25, "angle_cutoff": 120,
                    "freq": 0.1}},
        {"qvalue": {"beta": 50, "lambda_factor": 1.8,
                    "min_seq_separation": 3}},
        {"cluster": {"n_clusters": 5, "eps": 0.2, "min_samples": 5}},
        {"dimred": {"perplexity": 30, "n_neighbors": 15, "min_dist": 0.1}},
        {"rmsd": {"align": False}},
        # A ligand analysis is given the ligand's name by setup, so a block
        # that names none is not refused while the config is read.
        {"pl_contacts": {}},
        {"ligand_rmsd": {}},
    ])
    def test_what_a_study_would_really_ask_for(self, options):
        validate_config(self._study(options), require_systems=True)

    def test_the_registered_configs(self):
        import glob

        from fastmdxplora.config import load_config_file

        for path in sorted(glob.glob("preregistration/jcc/configs/*.y*ml")):
            validate_config(load_config_file(path), require_systems=True)

    def test_a_record_of_a_study_that_ran_with_one_still_reads(self):
        validate_config(self._study({"sasa": {"probe_radius": 1.4}}),
                        require_systems=True, as_record=True)


class TestAStudyThatAlreadyRanWithOne:
    """Reading a study is one thing and running its analyses again is
    another: taking a setting out and analysing again would give numbers
    under a setting the study never used."""

    def _record(self):
        return {"systems": [{"system": "x.pdb"}], "analysis": {"options": {
            "sasa": {"probe_radius": 1.4, "mode": "total"}}}}

    def test_reading_it_keeps_what_it_takes_out(self):
        import pathlib

        from fastmdxplora.config.recorded import AS_RECORDED, drop_what_no_run_used

        config = self._record()
        drop_what_no_run_used(config, pathlib.Path("."), analysing=False)
        kept = config["analysis"]["options"]["sasa"]
        assert kept == {"mode": "total", AS_RECORDED: {"probe_radius": 1.4}}
        validate_config({**config, "include_phase": ["report"]}, require_systems=True)
        with pytest.raises(ConfigError, match="probe_radius"):
            validate_config(config, require_systems=True)

    def test_what_was_kept_still_stops_the_analyses_until_corrected(self):
        import pathlib

        from fastmdxplora.config.recorded import drop_what_no_run_used

        config = self._record()
        drop_what_no_run_used(config, pathlib.Path("."), analysing=False)
        with pytest.raises(ConfigError, match="probe_radius"):
            drop_what_no_run_used(config, pathlib.Path("."), analysing=True)
        config["analysis"]["options"]["sasa"]["probe_radius"] = 0.2
        drop_what_no_run_used(config, pathlib.Path("."), analysing=True)
        assert config["analysis"]["options"]["sasa"] == {"mode": "total", "probe_radius": 0.2}

    def test_every_door_to_the_analyses_refuses_it(self, tmp_path):
        """Each ran them at 0.14, with 1.4 in the record of what was found."""
        import argparse

        import yaml

        from fastmdxplora import FastMDXplora
        from fastmdxplora.batch.explorer import _not_begun_as_recorded
        from fastmdxplora.cli.main import _build_explore_config, _build_parser
        from fastmdxplora.gui.config_builder import check_config_file
        from fastmdxplora.simulation.resume import _before_extending, _runs_what_is_refused

        again = ["analysis", "report"]
        record = {**self._record(), "include_phase": again}
        path = tmp_path / "resolved_config.yml"
        path.write_text(yaml.safe_dump(record), encoding="utf-8")

        def typed(*phases) -> argparse.Namespace:
            return _build_parser().parse_args(
                ["explore", "-c", str(path), "--include-phase", *phases])

        with pytest.raises(ConfigError, match="the record says so"):
            _build_explore_config(typed(*again))
        _build_explore_config(typed("report"))
        with pytest.raises(ConfigError, match="the record says so"):
            FastMDXplora(config=str(path), output_dir=str(tmp_path)).explore(include_phase=again)
        assert "probe_radius" in check_config_file(str(path), to_run=True)["error"]
        assert check_config_file(str(path))["ok"]
        assert "probe_radius" in _runs_what_is_refused(tmp_path, record, simulating=False)
        assert _runs_what_is_refused(tmp_path, record, analysing=False) is None
        assert "probe_radius" in _before_extending(tmp_path)[1]["error"]
        run = str(tmp_path / "runs" / "a")
        assert "probe_radius" in _not_begun_as_recorded(record, run, again, None)
        assert _not_begun_as_recorded(record, run, ["report"], None) is None

    def test_a_swept_one_is_read_and_reported_but_not_analysed(self, tmp_path):
        """A finished study that swept it could not be resumed or reported.
        Its runs' folders are named for it, so it is not corrected in place."""
        import yaml

        from fastmdxplora.config.recorded import RECORDED, study_config

        study = {"systems": [{"system": "x.pdb"}], "sweep": {"analysis.options": [
            {"sasa": {"probe_radius": 1.4}}, {"sasa": {"probe_radius": 0.14}}]}}
        (tmp_path / RECORDED).write_text(yaml.safe_dump(study), encoding="utf-8")
        assert study_config(tmp_path, ["report"])["sweep"] == study["sweep"]
        validate_config(study, require_systems=True, carried_on=True)
        validate_config(study, require_systems=True, phases=["report"])
        with pytest.raises(ConfigError, match="in a new folder"):
            study_config(tmp_path, ["analysis"])

    def test_which_analyses_run_is_both_blocks_and_the_call(self, tmp_path):
        """An entry's setting for one the study leaves out, and `analyze
        --analyses rg`, were each refused for an analysis nothing runs."""
        import yaml

        from fastmdxplora.config.recorded import RECORDED, study_config

        def held(study, **asked):
            (tmp_path / RECORDED).write_text(yaml.safe_dump(study), encoding="utf-8")
            return study_config(tmp_path, ["analysis"], **asked)

        own = {"options": {"sasa": {"probe_radius": 1.4}}}
        assert held({"analysis": {"include": ["rg"]},
                     "systems": [{"system": "x.pdb", "analysis": own}]})
        assert held(self._record(), asked={"include": ["rg"]})
        with pytest.raises(ConfigError):
            held(self._record(), asked={"include": ["sasa"]})

    def test_analysing_again_refuses(self):
        import pathlib

        from fastmdxplora.config.recorded import drop_what_no_run_used

        with pytest.raises(ConfigError, match="numbers under a setting the "
                           "study never used"):
            drop_what_no_run_used(self._record(), pathlib.Path("."),
                                  analysing=True)

    def test_what_the_analysis_reads_is_left_alone(self, caplog):
        import pathlib

        from fastmdxplora.config.recorded import drop_what_no_run_used

        whole = {"sasa": {"probe_radius": 0.14, "mode": "total"}}
        config = {"systems": [{"system": "x.pdb"}],
                  "analysis": {"options": {"sasa": dict(whole["sasa"])}}}
        drop_what_no_run_used(config, pathlib.Path("."), analysing=True)
        assert config["analysis"]["options"] == whole
        assert not caplog.records

    def test_a_record_read_by_phase(self, tmp_path):
        """`fastmdx report` reads it; `fastmdx analyze` runs the analyses."""
        import yaml

        from fastmdxplora.config.recorded import RECORDED, study_config

        (tmp_path / RECORDED).write_text(yaml.safe_dump(self._record()),
                                         encoding="utf-8")
        assert study_config(tmp_path, ["report"]) is not None
        with pytest.raises(ConfigError):
            study_config(tmp_path, ["analysis"])


class TestASeedTheRunDrewIsTheStudysOwn:
    def test_the_record_gives_it_back(self, tmp_path):
        """A study killed before its record was written again says 0; the
        run's own record says what it drew, and that is the seed a resume
        or a run again uses."""
        import json

        import yaml

        from fastmdxplora.config.recorded import RECORDED, study_config

        (tmp_path / "simulation").mkdir()
        (tmp_path / RECORDED).write_text(yaml.safe_dump({
            "systems": [{"id": "a", "system": "x.pdb"}],
            "simulation": {"random_seed": 0, "duration_ns": 1.0}}),
            encoding="utf-8")
        (tmp_path / "simulation" / "simulation_parameters.json").write_text(
            json.dumps({"phase": "simulation",
                        "parameters": {"random_seed": 0, "duration_ns": 1.0},
                        "resolved": {"random_seed": 1234567}}),
            encoding="utf-8")
        config = study_config(tmp_path, ["report"])
        assert config["simulation"]["random_seed"] == 1234567

    def test_and_the_file_it_writes_says_it(self, tmp_path):
        import json

        import yaml

        from fastmdxplora.config.generate import resolved_config_text

        (tmp_path / "simulation").mkdir()
        (tmp_path / "simulation" / "simulation_parameters.json").write_text(
            json.dumps({"phase": "simulation",
                        "parameters": {"random_seed": 0},
                        "resolved": {"random_seed": 1234567}}),
            encoding="utf-8")
        written = yaml.safe_load(resolved_config_text(
            {"system": "x.pdb", "output": str(tmp_path),
             "options": {"simulation": {"random_seed": 0}},
             "plan": ["simulation"]}, tmp_path))
        assert written["simulation"]["random_seed"] == 1234567


class TestWhereElseAZeroWasReadAsNoSeed:
    def test_the_repair_s_clash_relief(self):
        from fastmdxplora.setup.pdbfix import _a_seed_openmm_reads_as_one

        assert _a_seed_openmm_reads_as_one(0) != 0
        assert _a_seed_openmm_reads_as_one(7) == 7
        assert _a_seed_openmm_reads_as_one(None) is None

    def test_the_window_seeder(self):
        from fastmdxplora.batch.explorer import _the_seeder_s_seed

        assert _the_seeder_s_seed(5) == 5
        # Unset is not 0: 0 seeded the first window's velocities with
        # OpenMM's own choice while the rest were seeded.
        assert _the_seeder_s_seed(None) != 0
        assert _the_seeder_s_seed(0) != 0

    @pytest.mark.parametrize("seed, ok", [
        (-1, False), (2 ** 40, False), (1.5, False), (0, True), (42, True),
        (2147483647, True),
    ])
    def test_a_seed_is_a_whole_number_in_openmm_s_range(self, seed, ok):
        study = {"systems": [{"system": "x.pdb"}],
                 "simulation": {"random_seed": seed}}
        if ok:
            validate_config(study, require_systems=True)
        else:
            with pytest.raises(ConfigError):
                validate_config(study, require_systems=True)


@pytest.mark.parametrize("options, said", [
    ({"pair_distance": {}}, "selection_a"),
    ({"coordination_number": {"cutoff": None}}, "takes a distance in nm"),
    ({"qvalue": {"cutoff": -1}}, "above 0"),
    ({"hbonds": {"candidate_freq": 2}}, "at most 1"),
])
def test_a_companion_no_run_supplies_is_asked_for_now(options, said):
    """Only the ligand's residue name comes from the run; everything else a
    study has to say, and saying so after the simulation is too late."""
    with pytest.raises(ConfigError) as refused:
        validate_config({"systems": [{"system": "x.pdb"}],
                         "analysis": {"include": list(options), "options": options}},
                        require_systems=True)
    assert said in str(refused.value)


def test_a_setting_that_is_a_fraction_is_not_read_as_whole():
    """t-SNE takes a perplexity of 30.5."""
    validate_config({"systems": [{"system": "x.pdb"}], "analysis": {
        "options": {"dimred": {"perplexity": 30.5}}}}, require_systems=True)


class TestASettingForAnAnalysisTheStudyLeavesOut:
    """A block of settings for an analysis a study does not run is carried
    along and read by nothing: refusing the study for it would stop a study
    that is right."""

    def test_left_out_by_include(self):
        validate_config({"systems": [{"system": "x.pdb"}], "analysis": {
            "include": ["rg"],
            "options": {"sasa": {"probe_radius": 1.4}}}},
            require_systems=True)

    def test_left_out_by_exclude(self):
        validate_config({"systems": [{"system": "x.pdb"}], "analysis": {
            "exclude": ["sasa"],
            "options": {"sasa": {"probe_radius": 1.4}}}},
            require_systems=True)

    def test_and_one_the_study_runs_is_read(self):
        with pytest.raises(ConfigError, match="probe_radius"):
            validate_config({"systems": [{"system": "x.pdb"}], "analysis": {
                "include": ["sasa", "rg"],
                "options": {"sasa": {"probe_radius": 1.4}}}},
                require_systems=True)

    def test_a_block_being_built_is_not_asked_for_its_companions(self):
        """The Config Builder holds a block a field at a time."""
        validate_config({"analysis": {"options": {"pair_distance": {}}}},
                        being_built=True)


@pytest.mark.parametrize("options, said", [
    ({"pl_contacts": {"cutoff": 4.0, "ligand_resname": "LIG"}}, "angstrom"),
    ({"qvalue": {"cutoff": 4.5}}, "angstrom"),
    ({"coordination_number": {"cutoff": 3.5}}, "angstrom"),
    ({"water_sites": {"cutoff_nm": 5}}, "angstrom"),
    ({"water_sites": {"minimum_occupancy": 50}}, "fraction, not a percentage"),
])
def test_a_length_in_the_wrong_unit_elsewhere(options, said):
    with pytest.raises(ConfigError) as refused:
        validate_config({"systems": [{"system": "x.pdb"}],
                         "analysis": {"options": options}},
                        require_systems=True)
    assert said in str(refused.value)


@pytest.mark.parametrize("options", [
    {"pl_contacts": {"cutoff": 0.4, "ligand_resname": "LIG"}},
    {"coordination_number": {"cutoff": 0.8}},
    # Held to half the cell by the analysis itself, which is the rule that
    # decides what a run can count.
    {"coordination_number": {"cutoff": 3.0}},
    {"coordination_number": {"cutoff": "rdf"}},
    {"qvalue": {"cutoff": 0.45, "min_seq_separation": 4}},
    {"water_sites": {"cutoff_nm": 0.5, "minimum_occupancy": 0.5,
                     "eps_nm": 0.12, "minimum_samples": 5,
                     "maximum_radius_nm": 0.15}},
    # The van der Waals surface, which is a real request.
    {"sasa": {"probe_radius": 0}},
    # A coarse-grained probe, and an unusual hydrogen-bond criterion.
    {"sasa": {"probe_radius": 0.5}},
    {"hbonds": {"distance_cutoff": 0.3, "angle_cutoff": 150}},
])
def test_what_a_study_would_really_ask_for_elsewhere(options):
    validate_config({"systems": [{"system": "x.pdb"}],
                     "analysis": {"options": options}}, require_systems=True)


def test_the_record_says_the_analyses_ran_with_it(caplog):
    """Not "no run used it": they did, which is why analysing again is
    refused rather than quietly done at another setting."""
    import pathlib

    from fastmdxplora.config.recorded import drop_what_no_run_used

    drop_what_no_run_used(
        {"systems": [{"system": "x.pdb"}], "analysis": {"options": {
            "sasa": {"probe_radius": 1.4}}}},
        pathlib.Path("."), analysing=False)
    said = " ".join(record.getMessage() for record in caplog.records)
    assert "The analyses ran with it" in said
    assert "no run used" not in said


def test_a_record_s_own_plan_decides_which_settings_are_read():
    """`analyze --analyses rg` was stopped by an old `sasa` setting."""
    import pathlib

    from fastmdxplora.config.recorded import drop_what_no_run_used

    config = {"systems": [{"system": "x.pdb"}], "analysis": {
        "include": ["rg"], "options": {"sasa": {"probe_radius": 1.4}}}}
    drop_what_no_run_used(config, pathlib.Path("."), analysing=True)
    assert config["analysis"]["options"]["sasa"]["probe_radius"] == 1.4
    validate_config(config, require_systems=True)


@pytest.mark.parametrize("options, said", [
    # The ligand's name comes from setup, so a block refused for the name
    # alone hid a value in the wrong unit until the analyses ran.
    ({"pl_contacts": {"cutoff": 4.0}}, "angstrom"),
    ({"pl_contacts": {"cutoff": "abc"}}, "pl_contacts.cutoff"),
    ({"pl_interactions": {"minimum_occupancy": 50}},
     "fraction, not a percentage"),
    ({"hbonds": {"angle_cutoff": 2.09}}, "looks like radians"),
    ({"water_sites": {"eps_nm": 1.2}}, "at most 1"),
])
def test_the_numbers_are_read_before_the_ligand_is_asked_for(options, said):
    with pytest.raises(ConfigError) as refused:
        validate_config({"systems": [{"system": "x.pdb"}],
                         "analysis": {"options": options}},
                        require_systems=True)
    assert said in str(refused.value)


class TestTheWindowSeeder:
    """Every window of an umbrella study takes its velocities from a seed
    counted off the study's. 0 is not one, and a seed at the top of the
    range plus an index is past what OpenMM takes."""

    def test_a_study_that_gives_none_still_repeats(self):
        from fastmdxplora.batch.explorer import _the_seeder_s_seed
        from fastmdxplora.simulation.seeding import WINDOW_SEED_BASE

        # Drawn here, the windows would differ every run under a record
        # that says the study repeats.
        assert _the_seeder_s_seed(None) == WINDOW_SEED_BASE
        assert _the_seeder_s_seed(0) == WINDOW_SEED_BASE
        assert _the_seeder_s_seed(5) == 5

    @pytest.mark.parametrize("base", [None, 0, 1, 5, 2147483646, 2147483647])
    def test_each_window_gets_a_seed_openmm_takes(self, base):
        from fastmdxplora.simulation.seeding import _the_window_s_seed

        seeds = [_the_window_s_seed(base, index) for index in range(8)]
        assert all(0 < seed <= 2147483647 for seed in seeds)
        assert len(set(seeds)) == len(seeds)

    def test_two_studies_a_seed_apart_do_not_share_them(self):
        """A sweep over `[1, 2]` is replicas, and replicas whose windows
        start from the same velocities are less independent than they
        look."""
        from fastmdxplora.simulation.seeding import _the_window_s_seed

        one = {_the_window_s_seed(1, index) for index in range(32)}
        two = {_the_window_s_seed(2, index) for index in range(32)}
        assert not (one & two)

    def test_and_the_same_seeds_every_run(self):
        from fastmdxplora.simulation.seeding import _the_window_s_seed

        assert ([_the_window_s_seed(7, i) for i in range(4)]
                == [_the_window_s_seed(7, i) for i in range(4)])


class TestWhichBlockSaysWhatRuns:
    """Which analyses a run does is the study's block and the system's laid
    over each other, so a study that excludes one is not refused for its
    settings wherever they sit."""

    def test_a_system_s_own_options_for_an_analysis_the_study_excludes(self):
        validate_config({"analysis": {"exclude": ["sasa"]}, "systems": [
            {"system": "x.pdb", "analysis": {"options": {
                "sasa": {"probe_radius": 1.4}}}}]}, require_systems=True)

    def test_a_swept_options_value_for_one_it_excludes(self):
        validate_config({
            "systems": [{"system": "x.pdb"}],
            "analysis": {"exclude": ["sasa"]},
            "sweep": {"analysis.options": [
                {"sasa": {"probe_radius": 1.4}},
                {"sasa": {"probe_radius": 0.2}}]}}, require_systems=True)

    def test_and_one_the_study_runs_is_still_read(self):
        with pytest.raises(ConfigError, match="probe_radius"):
            validate_config({"systems": [
                {"system": "x.pdb", "analysis": {"options": {
                    "sasa": {"probe_radius": 1.4}}}}]}, require_systems=True)

    def test_a_block_an_entry_replaces_is_read_by_no_run(self):
        """An entry's `options` replaces the study's for that analysis."""
        validate_config({
            "analysis": {"options": {"pair_distance": {"measure": "min"}}},
            "systems": [{"system": "x.pdb", "analysis": {"options": {
                "pair_distance": {"selection_a": "resid 1",
                                  "selection_b": "resid 2"}}}}]},
            require_systems=True)

    def test_and_a_study_block_every_run_reads_is_held_to_it(self):
        with pytest.raises(ConfigError, match="selection_a"):
            validate_config({
                "systems": [{"system": "x.pdb"}],
                "analysis": {"include": ["pair_distance"], "options": {
                    "pair_distance": {"measure": "min"}}}},
                require_systems=True)

    def test_one_run_only_where_named_is_not_asked_for_what_it_needs(self):
        """A config the form wrote in full, a block for every analysis, was
        refused for the pair of a distance it does not measure."""
        from pathlib import Path

        from fastmdxplora.config.recorded import drop_what_no_run_used

        study = {"systems": [{"system": "x.pdb"}],
                 "analysis": {"options": {"pair_distance": {"measure": "com"}}}}
        validate_config(study, require_systems=True)
        assert not drop_what_no_run_used(study, Path("."), analysing=True)

    def test_an_include_written_as_one_name(self):
        from fastmdxplora.config.loader import _it_would_run

        assert _it_would_run("sasa", {"include": "sasa"})
        assert not _it_would_run("rmsd", {"include": "sasa"})


def test_what_a_reading_kept_is_not_a_setting_to_the_orchestrator():
    from fastmdxplora.analysis.orchestrator import AnalysisOrchestrator

    AnalysisOrchestrator._reject_unknown_options(
        "sasa", {"_as_recorded": {"probe_radius": 1.4}})


def test_the_settings_list_says_the_seed_the_run_drew():
    """The Methods say the drawn seed; a list saying 0 beside it is two
    answers to one question."""
    import pathlib

    from fastmdxplora.report.document import _settings_listed

    said = "\n".join(_settings_listed({"random_seed": 0},
                                      pathlib.Path("."),
                                      {"random_seed": 1234567}))
    assert "1234567" in said
    assert "asked for 0" in said
