"""Your defaults fill what a study leaves unset, from every interface alike.

A lab has its usual choices: 310 K because its assays run at body
temperature, one force field, a timestep. Written once in
`fastmdx-defaults.yml` in the folder its studies are kept in, they fill
what a new study leaves unset when it runs from the command line, the GUI's
Run, the Config Builder, the Agent or an AI app, and each value filled is
recorded in the study's `decisions` with the file as its source. They never
decide what is simulated, never override a value a config gives, and leave
a continuation alone.
"""

from __future__ import annotations

import pytest
import yaml

from fastmdxplora.config.defaults_file import (
    DEFAULTS_FILE, defaults_for, find_defaults, read_defaults, with_defaults)
from fastmdxplora.config.loader import ConfigError

LAB = {"simulation": {"temperature_K": 310, "timestep_fs": 2.0},
       "setup": {"ph": 7.0},
       "decisions": {"simulation.temperature_K": {"why": "Our assays run at 310 K."}}}


def _write(folder, data=LAB):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / DEFAULTS_FILE).write_text(yaml.safe_dump(data, sort_keys=False))
    return folder / DEFAULTS_FILE


# ---------------------------------------------------------------------------
# Found, read and checked
# ---------------------------------------------------------------------------
def test_the_nearest_file_up_is_found_and_not_one_above_home(tmp_path):
    home = tmp_path / "home"
    lab = _write(home / "lab")
    study = home / "lab" / "studies" / "trpcage"  # not made yet
    assert find_defaults(study, home=home) == lab.resolve()
    nearer = _write(home / "lab" / "studies")
    assert find_defaults(study, home=home) == nearer.resolve()
    _write(tmp_path)  # above home: never read
    assert find_defaults(home / "elsewhere", home=home) is None


def test_the_file_is_checked_as_part_of_a_config(tmp_path):
    read = read_defaults(_write(tmp_path))
    assert read.settings() == [("simulation.temperature_K", 310),
                               ("simulation.timestep_fs", 2.0), ("setup.ph", 7.0)]
    assert read.whys == {"simulation.temperature_K": "Our assays run at 310 K."}
    for wrong, code in [
        ({"systems": [{"system": "1L2Y"}]}, "config.option.not_permitted"),
        ({"output": "x"}, "config.option.not_permitted"),
        ({"simulation": {"temprature_K": 310}}, "config.option.unknown"),
        ({"setup": {"ph": 25}}, "config.option.out_of_range"),
        ({"simulation": {"temperature_K": 310},
          "decisions": {"setup.ph": {"why": "x"}}}, "config.option.unknown"),
        ({"simulation": {"temperature_K": 310},
          "decisions": {"simulation.temperature_K": {"source": "x"}}},
         "config.option.missing_companion"),
        (["not", "a", "mapping"], "config.file.not_a_mapping"),
    ]:
        with pytest.raises(ConfigError) as caught:
            read_defaults(_write(tmp_path / code.replace(".", "_") / str(id(wrong)), wrong))
        assert caught.value.code == code, wrong
        assert DEFAULTS_FILE in str(caught.value)


@pytest.mark.parametrize("setting, value", [
    ("simulation.resume_from", "runs/old"), ("simulation.resume_unsealed", True),
    ("simulation.setup_from", "runs/old"), ("simulation.prepared_from", "runs/old"),
    ("simulation.extra_ns", 5.0), ("analysis.trajectory", "/data/old/production.dcd"),
    ("analysis.topology", "/data/old/topology.pdb"), ("setup.fixed_pdb", "prepared.pdb"),
    ("setup.ligand", "ligand.sdf"), ("setup.ligand_pose", "file"),
    ("setup.mutations", ["L99A"]), ("setup.chains", ["A"]), ("setup.model", 2),
    ("setup.ligand_net_charge", -1), ("setup.ligand_name", "BEN"),
    ("setup.ligand_resname", "BEN"), ("setup.mutation_chain", "B"),
    ("setup.residue_states", {"A:57": "HIP"}), ("setup.membrane_center_z_nm", 2.0),
    ("simulation.dashboard_ligand_resname", "EPE"),
    ("simulation.umbrella", {"collective_variable": "distance", "from": 0.3, "to": 1.5,
                             "n_windows": 7, "force_constant": 5000}),
    ("simulation.steered", {"collective_variable": "distance", "to": 1.5, "steps": 1000}),
    ("simulation.metadynamics", {"collective_variable": "radius_of_gyration",
                                 "selection": "protein and name CA", "sigma": 0.02}),
    ("simulation.plumed", {"enabled": True, "script": "metad.dat"}),
    ("setup.membrane_orientation_checked", True),
    ("report.region_highlights", [{"label": "active site", "start": 57, "end": 102}]),
    ("report.title", "Lysozyme L99A"),
])
def test_a_setting_of_one_study_is_refused_in_the_file(tmp_path, setting, value):
    """A folder's defaults say how studies are run, never what is simulated
    or which study's files are read: the study one study continues or is
    prepared from, the files it analyses, its structure, ligand, mutations,
    chains and model are that study's, and so is every setting that names
    one structure's parts (a ligand's charge and name, residues by number,
    the chain mutated, the bilayer's place and its orientation checked by
    hand, a bias chosen for one system, one study's title). In the file,
    every new study made in the folder would take them (`L99A` would mutate
    every protein, `ligand_net_charge: -1` charge every ligand,
    `membrane_orientation_checked` build every bilayer unchecked across its
    own structure)."""
    from fastmdxplora.config.defaults_file import write_defaults

    block, _, key = setting.partition(".")
    data = {"simulation": {"temperature_K": 310}}
    data.setdefault(block, {})[key] = value
    with pytest.raises(ConfigError) as caught:
        read_defaults(_write(tmp_path, data))
    assert caught.value.code == "config.option.inapplicable"
    assert caught.value.refusal.details["option"] == setting
    said = str(caught.value)
    assert DEFAULTS_FILE in said and f"`{setting}`" in said
    assert "never what is simulated or which study's files are read" in said
    # Nor written into one (Settings' This folder), the file left as it was.
    where = _write(tmp_path / "written")
    before = where.read_text()
    with pytest.raises(ConfigError) as caught:
        write_defaults(where, given={setting: value})
    assert caught.value.code == "config.option.inapplicable"
    assert where.read_text() == before


@pytest.mark.parametrize("setting, value, shown, not_said", [
    ("setup.membrane_orientation_checked", False, "false", "turns off"),
    ("report.title", None, "null", "one study's title"),
    ("setup.mutations", [], "[]", "simulates"),
])
def test_a_setting_of_one_study_given_as_nothing_is_said_as_that(tmp_path, setting, value, shown,
                                                                 not_said):
    """A full config writes `membrane_orientation_checked: false`, and a
    file holding it was refused as saying one structure was oriented by
    hand and turning the membrane's stops off, the opposite of `false`;
    `report.title: null` as one study's title. Refused still, as what it is."""
    block, _, key = setting.partition(".")
    with pytest.raises(ConfigError) as caught:
        read_defaults(_write(tmp_path, {block: {key: value}}))
    said = str(caught.value)
    assert caught.value.code == "config.option.inapplicable"
    assert f"`{setting}`, which is one study's setting; given as `{shown}` it sets nothing" in said
    assert not_said not in said, said


@pytest.mark.parametrize("block, value, named", [
    ("analysis", {"options": {"pair_distance": {"selection_a": "resid 10 and name CA",
                                                "selection_b": "resid 50 and name CA"}}},
     "analysis.options.pair_distance.selection_a"),
    ("analysis", {"options": {"pair_distance": {"selection_b": "resid 50 and name CA"}}},
     "analysis.options.pair_distance.selection_b"),
    ("analysis", {"options": {"sasa": {"ligand_resname": "BEN"}}},
     "analysis.options.sasa.ligand_resname"),
    ("analysis", {"options": {"pl_interactions": {"ligand_net_charge": -1}}},
     "analysis.options.pl_interactions.ligand_net_charge"),
    ("analysis", {"options": {"pl_interactions": {"ligand_chemistry": "ben.sdf"}}},
     "analysis.options.pl_interactions.ligand_chemistry"),
    ("analysis", {"options": {"order_parameters": {"reference": "s2.txt"}}},
     "analysis.options.order_parameters.reference"),
    ("analysis", {"options": {"order_parameters": {"reference_exclude": "1,72-76"}}},
     "analysis.options.order_parameters.reference_exclude"),
    ("analysis", {"options": {"bfactor_comparison": {"structure": "1ubq.pdb"}}},
     "analysis.options.bfactor_comparison.structure"),
    ("analysis", {"options": {"thermodynamics": {"state_csv": "/data/old/energy.csv"}}},
     "analysis.options.thermodynamics.state_csv"),
    ("simulation", {"restrain": [{"kind": "position", "selection": "protein and name CA"},
                                 {"kind": "distance", "selection": "index 120 455",
                                  "force_constant": 1000, "target": 0.3}]},
     "simulation.restrain"),
    ("simulation", {"restrain": {"kind": "angle", "selection": "index 1 2 3",
                                 "force_constant": 100}}, "simulation.restrain"),
    ("simulation", {"restrain": [{"kind": "Torsion", "selection": "index 1 2 3 4",
                                  "force_constant": 100}]}, "simulation.restrain"),
])
def test_an_option_or_a_restraint_of_one_structure_s_atoms_is_refused(
        tmp_path, block, value, named):
    """An analysis's option that names one structure's atoms, its ligand,
    its residues by number or its own files, and a restraint between
    particular atoms, were filled into every new study: each new study
    measured the distance between residues 10 and 50 of its own protein.
    A selection every structure has, and position restraints on one, are a
    lab's."""
    from fastmdxplora.config.defaults_file import write_defaults

    data = {"simulation": {"temperature_K": 310}}
    data.setdefault(block, {}).update(value)
    with pytest.raises(ConfigError) as caught:
        read_defaults(_write(tmp_path, data))
    assert caught.value.code == "config.option.inapplicable"
    assert caught.value.refusal.details["option"] == named
    said = str(caught.value)
    assert f"`{named}`" in said and "never what is simulated" in said
    where = _write(tmp_path / "written")
    before = where.read_text()
    key, held = next(iter(value.items()))
    with pytest.raises(ConfigError):
        write_defaults(where, given={f"{block}.{key}": held})
    assert where.read_text() == before


def test_a_lab_s_selections_and_position_restraints_are_taken(tmp_path):
    data = {"analysis": {"options": {"rdf": {"selection_a": "protein",
                                             "selection_b": "water and name O"},
                                     "pl_contacts": {"protein_selection": "protein"},
                                     "rmsd": {"selection": "name CA"}}},
            "simulation": {"restrain": [{"kind": "position", "selection": "protein and name CA",
                                         "force_constant": 500},
                                        "backbone"]}}
    defaults = read_defaults(_write(tmp_path, data))
    assert dict(defaults.settings())["simulation.restrain"][1] == "backbone"
    assert read_defaults(_write(tmp_path / "short", {
        "simulation": {"restrain": "protein and not element H"}})).values


def test_each_refusal_of_one_study_s_setting_says_what_it_is():
    """`resume_unsealed` names no study, and `setup_from` prepares a study
    rather than continuing one: each is said as what it is."""
    from fastmdxplora.config.defaults_file import _ONE_STUDY_SAID

    assert "continues" in _ONE_STUDY_SAID["simulation.resume_from"]
    assert "names" not in _ONE_STUDY_SAID["simulation.resume_unsealed"]
    for prepared in ("simulation.setup_from", "simulation.prepared_from"):
        assert "prepared from" in _ONE_STUDY_SAID[prepared]
        assert "continue" not in _ONE_STUDY_SAID[prepared]
    assert "files" in _ONE_STUDY_SAID["analysis.trajectory"]
    assert "simulates" in _ONE_STUDY_SAID["setup.mutations"]
    # The pose says where the starting coordinates come from, not what is
    # simulated; each setting of one structure's parts says its own.
    assert "starting coordinates" in _ONE_STUDY_SAID["setup.ligand_pose"]
    assert "simulates" not in _ONE_STUDY_SAID["setup.ligand_pose"]
    assert "charge" in _ONE_STUDY_SAID["setup.ligand_net_charge"]
    assert "chain" in _ONE_STUDY_SAID["setup.mutation_chain"]
    assert "residues" in _ONE_STUDY_SAID["setup.residue_states"]
    assert "bilayer" in _ONE_STUDY_SAID["setup.membrane_center_z_nm"]
    assert "dashboard" in _ONE_STUDY_SAID["simulation.dashboard_ligand_resname"]
    # A bias is along variables chosen for one system, which may name no
    # structure's atoms (the radius of gyration of `protein and name CA`).
    for bias in ("simulation.umbrella", "simulation.steered", "simulation.metadynamics",
                 "simulation.plumed"):
        assert "variables chosen for it" in _ONE_STUDY_SAID[bias], bias
        assert "atoms" not in _ONE_STUDY_SAID[bias], bias
    assert "oriented by hand" in _ONE_STUDY_SAID["setup.membrane_orientation_checked"]
    assert "stops" in _ONE_STUDY_SAID["setup.membrane_orientation_checked"]
    assert "residues" in _ONE_STUDY_SAID["report.region_highlights"]
    assert "title" in _ONE_STUDY_SAID["report.title"]


def test_the_rule_is_said_in_the_docs():
    from pathlib import Path

    docs = Path(__file__).resolve().parent.parent / "docs"
    refusals = (docs / "refusals.md").read_text(encoding="utf-8")
    row = [line for line in refusals.splitlines() if line.startswith("| `config.option.inapplicable`")]
    assert row and "never what is simulated or which study's files are read" in row[0]
    config = (docs / "config.md").read_text(encoding="utf-8")
    assert "never what is simulated or which study's files are read" in config
    # Each setting refused is named in both.
    from fastmdxplora.config.defaults_file import (
        _ONE_STUDY_OPTIONS, _ONE_STUDY_SAID, _RESTRAINT_OF_ATOMS)

    section = config[config.index("never what is simulated"):config.index("**Which file.**")]
    for name in [*_ONE_STUDY_SAID, *_ONE_STUDY_OPTIONS]:
        key = name.partition(".")[2] or name
        assert f"`{key}`" in row[0] or f"`{name}`" in row[0], name
        assert f"`{key}`" in section or f"`{name}`" in section, name
    for kind in _RESTRAINT_OF_ATOMS:
        assert kind in row[0] and kind in section, kind
    assert "`restrain`" in row[0] and "`simulation.restrain`" in section


# ---------------------------------------------------------------------------
# What they fill
# ---------------------------------------------------------------------------
def test_only_what_is_unset_is_filled_and_each_is_said(tmp_path):
    defaults = read_defaults(_write(tmp_path))
    config = {"systems": [{"system": "1L2Y"}],
              "simulation": {"temperature_K": 300, "duration_ns": 10},
              "setup": {"ph": None},
              "decisions": {"simulation.timestep_fs": {"why": "Mine.", "source": "person"}}}
    before = yaml.safe_dump(config)
    filled, names = with_defaults(config, defaults)
    assert yaml.safe_dump(config) == before  # the config given is not changed
    assert names == ["simulation.timestep_fs"]
    assert filled["simulation"] == {"temperature_K": 300, "duration_ns": 10,
                                    "timestep_fs": 2.0}
    assert filled["setup"] == {"ph": None}  # null is FastMDXplora's default, chosen
    # The person's own reason stays theirs.
    assert filled["decisions"]["simulation.timestep_fs"]["source"] == "person"
    bare, names = with_defaults({"systems": [{"system": "1L2Y"}]}, defaults)
    assert names == ["simulation.temperature_K", "simulation.timestep_fs", "setup.ph"]
    assert bare["decisions"]["simulation.temperature_K"] == {
        "why": "Our assays run at 310 K.", "source": DEFAULTS_FILE}
    assert bare["decisions"]["setup.ph"]["source"] == DEFAULTS_FILE
    from fastmdxplora.config.loader import validate_config

    validate_config(bare, require_systems=True)


def test_a_sweep_and_a_continuation_keep_their_own(tmp_path):
    defaults = read_defaults(_write(tmp_path))
    swept, names = with_defaults({"systems": [{"system": "1L2Y"}],
                                  "sweep": {"simulation.temperature_K": [300, 320]}}, defaults)
    assert "simulation.temperature_K" not in names
    assert "temperature_K" not in swept["simulation"]
    continued, names = with_defaults({"systems": [{"system": "1L2Y"}], "simulation": {
        "resume_from": "runs/old", "duration_ns": 5}}, defaults)
    assert names == [] and continued["simulation"] == {"resume_from": "runs/old",
                                                       "duration_ns": 5}
    prepared, names = with_defaults({"systems": [{"system": "1L2Y"}], "simulation": {
        "setup_from": "runs/old"}}, defaults)
    assert "setup.ph" not in names and "simulation.temperature_K" in names


# ---------------------------------------------------------------------------
# The command line
# ---------------------------------------------------------------------------
def _explore(argv):
    from fastmdxplora.cli.main import _build_explore_config, _build_parser

    return _build_explore_config(_build_parser().parse_args(argv))


def test_a_new_study_from_the_command_line_runs_with_them(tmp_path, capsys):
    _write(tmp_path / "lab")
    config_file = tmp_path / "lab" / "configs" / "study.yml"
    config_file.parent.mkdir(parents=True)
    config_file.write_text("systems: [{system: 1L2Y}]\nsimulation: {duration_ns: 1}\n")
    config = _explore(["explore", "--config", str(config_file),
                       "--output", str(tmp_path / "lab" / "studies" / "a")])
    assert config["simulation"]["temperature_K"] == 310
    assert config["decisions"]["setup.ph"]["source"] == DEFAULTS_FILE
    out = capsys.readouterr().out
    assert "fill what the config leaves unset: simulation.temperature_K 310" in out
    assert "--no-defaults runs without them" in out
    plain = _explore(["explore", "--config", str(config_file), "--no-defaults",
                      "--output", str(tmp_path / "lab" / "studies" / "b")])
    assert "temperature_K" not in plain["simulation"] and "decisions" not in plain


def test_a_study_s_own_record_is_not_filled_again(tmp_path):
    _write(tmp_path)
    study = tmp_path / "study"
    study.mkdir()
    (study / "resolved_config.yml").write_text(yaml.safe_dump({
        "systems": [{"id": "s1", "system": "1L2Y"}], "output": str(study),
        "simulation": {"duration_ns": 1}}))
    config = _explore(["analyze", "--output", str(study)])
    assert "temperature_K" not in (config.get("simulation") or {})


def test_a_wrong_file_stops_the_run_and_names_itself(tmp_path):
    _write(tmp_path, {"simulation": {"temprature_K": 310}})
    config_file = tmp_path / "study.yml"
    config_file.write_text("systems: [{system: 1L2Y}]\n")
    with pytest.raises(ConfigError) as caught:
        _explore(["explore", "--config", str(config_file), "--output", str(tmp_path / "a")])
    assert DEFAULTS_FILE in str(caught.value)


# ---------------------------------------------------------------------------
# The Agent
# ---------------------------------------------------------------------------
def test_the_agent_is_told_them_and_its_config_has_them_filled(tmp_path):
    from fastmdxplora.agent.propose import propose_config
    from fastmdxplora.agent.turns import ToolCall, Turn, Usage

    defaults = defaults_for(_write(tmp_path).parent)
    asked = []
    study = {"systems": [{"system": "1L2Y"}], "simulation": {"duration_ns": 10}}

    def complete(prompt):  # pragma: no cover - the tool path is taken
        raise AssertionError

    def turn(system, messages, tools):
        asked.append(messages[-1]["text"])
        return Turn("", (ToolCall("c", "propose_config", {
            "config": study, "note": "310 K, your default."}),), Usage(calls=1))

    complete.turn = turn
    proposal = propose_config("trp-cage for 10 ns", complete, defaults=defaults)
    assert "## Your defaults (fastmdx-defaults.yml)\n- `simulation.temperature_K`: 310 " \
           "(Our assays run at 310 K.)" in asked[0]
    assert proposal.accepted and proposal.config["simulation"] == {
        "duration_ns": 10, "temperature_K": 310, "timestep_fs": 2.0}
    assert proposal.config["decisions"]["simulation.temperature_K"]["source"] == DEFAULTS_FILE
    # In the text protocol too, from the same message.
    from fastmdxplora.agent.propose import prompt_for

    assert "## Your defaults" in prompt_for("x", defaults=defaults)
    assert "## Your defaults" not in prompt_for("x")


def test_a_default_that_does_not_fit_the_study_is_said_not_filled(tmp_path, monkeypatch):
    from fastmdxplora.agent import propose as propose_module
    from fastmdxplora.agent.propose import Proposal, _with_your_defaults

    defaults = defaults_for(_write(tmp_path).parent)
    accepted = Proposal(config={"systems": [{"system": "1L2Y"}]}, attempts=())
    calls = []

    def refuse_filled(config, **kwargs):
        calls.append(config)
        raise ConfigError("NVT with a barostat setting.", code="config.option.not_permitted",
                          option="ensemble")

    monkeypatch.setattr(propose_module, "validate_config", refuse_filled)
    kept = _with_your_defaults(accepted, defaults)
    assert kept.config == {"systems": [{"system": "1L2Y"}]}
    assert kept.note.startswith("Your defaults (fastmdx-defaults.yml) do not fit this study")


# ---------------------------------------------------------------------------
# The GUI and an AI app
# ---------------------------------------------------------------------------
def test_the_builder_offers_them_as_yours(tmp_path):
    from fastmdxplora.gui.schema_payload import schema_payload

    payload = schema_payload(defaults_for(_write(tmp_path).parent))
    simulation = {f["name"]: f for f in payload["phases"]["simulation"]["fields"]}
    assert simulation["temperature_K"]["default"] == 310
    assert simulation["temperature_K"]["default_from"] == DEFAULTS_FILE
    assert "default_from" not in simulation["duration_ns"]
    grouped = [f for g in payload["phases"]["simulation"]["groups"] for f in g["fields"]
               if f["name"] == "temperature_K"]
    assert grouped and all(f["default"] == 310 for f in grouped)
    assert schema_payload()["phases"]["simulation"]["fields"][0].get("default_from") is None


def test_an_ai_app_saves_and_checks_what_will_run(tmp_path, monkeypatch):
    from fastmdxplora.mcp import App, Workspace
    from tests._mcp_wire import Wire
    from tests.test_an_ai_app_reads_and_checks_studies import _structure

    monkeypatch.setenv("FASTMDXPLORA_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "settings"))
    root = tmp_path / "work"
    _write(root)
    _structure(root / "ghg.pdb")
    wire = Wire(App(Workspace.at(root), complete_for=lambda: None).server())
    study = "systems:\n  - system: ghg.pdb\nsimulation:\n  duration_ns: 5\n"
    try:
        checked = wire.request("tools/call", {"name": "check_study", "arguments": {
            "config": study}})["result"]["content"][0]["text"]
        assert ("Your defaults (fastmdx-defaults.yml) fill what it leaves unset: "
                "simulation.temperature_K, simulation.timestep_fs, setup.ph.") in checked
        wire.request("tools/call", {"name": "save_study", "arguments": {
            "config": study, "name": "ghg"}})
    finally:
        wire.close()
    saved = yaml.safe_load((root / "ghg.yml").read_text())
    assert saved["simulation"]["temperature_K"] == 310
    assert saved["decisions"]["simulation.temperature_K"]["source"] == DEFAULTS_FILE


# ---------------------------------------------------------------------------
# Found in review
# ---------------------------------------------------------------------------
def test_settings_that_answer_one_question_are_not_filled_beside_each_other(tmp_path):
    # The file's `analysis.include` filled beside the study's own
    # `analysis.exclude` made a valid study fail as setting both.
    defaults = defaults_for(_write(tmp_path, {"analysis": {"include": ["rmsd", "rg"]}}).parent)
    study = {"systems": [{"system": "1L2Y"}], "analysis": {"exclude": ["sasa"]}}
    filled, names = with_defaults(study, defaults)
    assert names == [] and filled["analysis"] == {"exclude": ["sasa"]}
    alone, names = with_defaults({"systems": [{"system": "1L2Y"}]}, defaults)
    assert names == ["analysis.include"]


@pytest.mark.parametrize("name", ["setup_from", "prepared_from"])
def test_a_study_prepared_already_is_given_no_setup_of_yours(tmp_path, name):
    """By its earlier name the form's file gave it your pH, and a reason for
    a pH nothing was prepared at."""
    from fastmdxplora.gui.config_builder import build_config

    given = read_defaults(_write(tmp_path))
    form = {"systems": [{"system": "1L2Y"}], "simulation": {name: "earlier/setup"}}
    for full in (False, True):
        config = build_config(form, defaults=given, full=full)
        assert "setup.ph" not in (config.get("decisions") or {})
        assert (config.get("setup") or {}).get("ph") != LAB["setup"]["ph"]
        assert config["simulation"]["temperature_K"] == 310


@pytest.mark.parametrize("every", ["all", "ALL", "*"])
def test_every_atom_saved_is_no_selection_to_parse(every):
    from fastmdxplora.config.before_run import refuse_what_can_be_seen

    refuse_what_can_be_seen({"simulation": {"save_selection": every}})


def test_a_refusal_your_defaults_cause_names_the_file(tmp_path, monkeypatch):
    import fastmdxplora.config.loader as loader
    from fastmdxplora.config.defaults_file import refused_with

    defaults = defaults_for(_write(tmp_path).parent)
    study = {"systems": [{"system": "1L2Y"}]}
    filled, _ = with_defaults(study, defaults)
    real = loader.validate_config

    def refuse_310(config, **kw):
        if config.get("systems") and (config.get("simulation") or {}).get("temperature_K") == 310:
            raise ConfigError("310 K is refused here.", code="config.option.out_of_range",
                              option="simulation.temperature_K")
        return real(config, **kw)

    monkeypatch.setattr(loader, "validate_config", refuse_310)
    refusal = refused_with(study, filled, defaults)
    assert refusal is not None and refusal.code == "config.option.out_of_range"
    assert str(refusal).startswith(f"With your defaults ({defaults.path}) filled in")
    assert "310 K is refused here." in str(refusal)
    assert refused_with(study, study, defaults) is None
    with pytest.raises(ConfigError) as caught:
        config_file = tmp_path / "study.yml"
        config_file.write_text("systems: [{system: 1L2Y}]\n")
        _explore(["explore", "--config", str(config_file), "--output", str(tmp_path / "a")])
    assert DEFAULTS_FILE in str(caught.value) and "--no-defaults" in str(caught.value)


CONFIG = "systems: [{system: ala.pdb}]\nsimulation: {duration_ns: 1}\n"
ALA = """ATOM      1  N   ALA A   1      -0.966   0.493   1.500  1.00  0.00           N
ATOM      2  CA  ALA A   1       0.257   0.418   0.692  1.00  0.00           C
ATOM      3  C   ALA A   1      -0.094   0.017  -0.716  1.00  0.00           C
ATOM      4  O   ALA A   1      -1.056  -0.682  -0.923  1.00  0.00           O
END
"""
CHANGED = {"simulation": {"temperature_K": 320}, "setup": {"ph": 6.5}}


class _Lab:
    """A folder of studies, each run by the command line itself, but for the
    phases: each writes the settings it was given where the real one does."""

    def __init__(self, folder, monkeypatch, capsys):
        from fastmdxplora import orchestrator

        self.folder, self.capsys, self.study = folder, capsys, folder / "study"
        (folder / "ala.pdb").write_text(ALA, encoding="utf-8")
        monkeypatch.chdir(folder)

        def phase_run(run, phase, given):
            import json

            from fastmdxplora.config.schema import PHASE_SCHEMAS

            where = run.output_dir / phase
            where.mkdir(parents=True, exist_ok=True)
            (where / f"{phase}_parameters.json").write_text(json.dumps(
                {"parameters": {**PHASE_SCHEMAS[phase].defaults(), **given}}), encoding="utf-8")
            if phase == "simulation":
                (where / "live_status.json").write_text(
                    json.dumps({"total_planned_steps": 1}), encoding="utf-8")
                (where / "production.dcd").write_bytes(b"1")
            return orchestrator.PhaseResult(
                name=phase, status="ok", output_dir=where, started_at="2026-01-01T00:00:00+00:00",
                finished_at="2026-01-01T00:00:01+00:00")

        monkeypatch.setattr(orchestrator.FastMDXplora, "_run_phase", phase_run)

    def defaults(self, data):
        if data is None:
            (self.folder / DEFAULTS_FILE).unlink()
        else:
            _write(self.folder, data)

    def run(self, *argv, config=CONFIG, phase="explore"):
        from fastmdxplora.cli.main import main

        (self.folder / "s.yml").write_text(config, encoding="utf-8")
        self.capsys.readouterr()
        code = main([phase, "-c", "s.yml", "--output", "study", *argv])
        said = self.capsys.readouterr()
        assert code == 0, said.out + said.err
        return said.out

    def record(self, run="."):
        return yaml.safe_load((self.study / run / "resolved_config.yml").read_text("utf-8"))

    def recorded(self, run="."):
        """The temperature and pH the record says."""
        record = self.record(run)
        return record["simulation"]["temperature_K"], record["setup"]["ph"]

    def ran(self, run="."):
        """The temperature and pH the phases were given."""
        import json

        def given(phase, key):
            return json.loads((self.study / run / phase / f"{phase}_parameters.json").read_text(
                encoding="utf-8"))["parameters"][key]

        return given("simulation", "temperature_K"), given("setup", "ph")

    def ran_shared(self):
        """The pH the windows' one system was prepared at."""
        import json

        return json.loads((self.study / "shared_setup" / "setup" / "setup_parameters.json")
                          .read_text("utf-8"))["parameters"]["ph"]


@pytest.fixture()
def lab(tmp_path, monkeypatch, capsys):
    made = _Lab(tmp_path, monkeypatch, capsys)
    made.defaults({"simulation": {"temperature_K": 310}, "setup": {"ph": 7.0}})
    return made


@pytest.mark.parametrize("again", [["--force-overwrite"], ["--force"], ["--rerun"],
                                   ["--include-phase", "setup", "simulation", "--rerun"]])
def test_a_finished_study_s_config_run_again_runs_with_them_as_it_first_did(lab, again):
    """It ran at 300 K and pH 7.4 where the first run took 310 K and pH 7.0,
    and wrote so over the record."""
    lab.run()
    first = lab.record()
    assert lab.ran() == lab.recorded() == (310, 7.0)
    said = lab.run(*again)
    assert lab.ran() == lab.recorded() == (310, 7.0)
    assert lab.record()["decisions"] == first["decisions"]
    assert "fill what the config leaves unset: simulation.temperature_K 310" in said
    assert "ot run again" not in said and "ran before" not in said


def test_each_phase_run_alone_in_turn_runs_with_them(lab):
    """`fastmdx setup -c`, then `fastmdx simulate -c`: the setup wrote the
    study's record, and the simulation then ran at 300 K."""
    lab.run(phase="setup")
    # Prepared again with other defaults before anything is simulated.
    lab.defaults(CHANGED)
    assert "ot run again" not in lab.run("--rerun", phase="setup")
    lab.run(phase="simulate")
    for phase in ("analyze", "report"):
        said = lab.run(phase=phase)
        assert lab.ran() == lab.recorded() == (320, 6.5)
        # Neither is run again, so nothing is said to be filled for them.
        assert "fill what" not in said and "ot run again" not in said


@pytest.mark.parametrize("since", [CHANGED, None], ids=["changed", "removed"])
def test_what_it_ran_with_before_is_said_where_it_now_runs_with_another(lab, since):
    lab.run()
    lab.defaults(since)
    said = lab.run("--force-overwrite")
    assert lab.ran() == lab.recorded() == ((320, 6.5) if since else (300, 7.4))
    assert "The study ran before with simulation.temperature_K 310, setup.ph 7.0." in said


@pytest.mark.parametrize("since", ["the same", "changed", "removed", "not wanted"])
@pytest.mark.parametrize("phase", ["analyze", "report"])
def test_a_phase_not_run_again_is_recorded_as_it_ran(lab, phase, since):
    """The record of a study run at the lab's 310 K said 300 K once its
    analysis or report was run again from its Config, and the study extended
    from that record ran its next piece at 300 K."""
    lab.run()
    first = lab.record()
    if since in ("changed", "removed"):
        lab.defaults(CHANGED if since == "changed" else None)
    said = lab.run("--force", *(["--no-defaults"] if since == "not wanted" else []), phase=phase)
    record = lab.record()
    for block in ("simulation", "setup", "decisions"):
        assert record[block] == first[block]
    if since == "changed":
        assert ("Not run again, so kept as it ran: setup.ph 7.0 (your defaults now give 6.5); "
                "simulation.temperature_K 310 (your defaults now give 320).") in said
    else:
        assert "ot run again" not in said


def test_a_config_edited_since_does_not_change_what_an_analysis_says_ran(lab):
    """Edited from 330 K to 340 K, and then only its analysis run, a study
    was recorded at 340 K; stopped, and then resumed, it went on at 340 K."""
    at = CONFIG.replace("duration_ns: 1", "duration_ns: 1, temperature_K: 330")
    lab.run(config=at)
    said = lab.run("--force", config=at.replace("330", "340"), phase="analyze")
    assert lab.recorded() == lab.ran() == (330, 7.0)
    assert "simulation.temperature_K 330 (the config now gives 340)" in said
    said = lab.run("--force", phase="analyze")
    assert lab.recorded() == (330, 7.0)
    assert "simulation.temperature_K 330 (your defaults now give 310)" in said
    assert "simulation.temperature_K" not in lab.record()["decisions"]


def test_a_record_written_over_before_is_put_right(lab):
    """A study run at 310 K whose record an earlier version made say 300 K
    was said to have run at 300 K, and extended at 300 K."""
    lab.run()
    record = lab.record()
    record["simulation"]["temperature_K"], record["setup"]["ph"] = 300.0, 7.4
    del record["decisions"]
    (lab.study / "resolved_config.yml").write_text(yaml.safe_dump(record), encoding="utf-8")
    said = lab.run("--force", phase="report")
    assert lab.recorded() == lab.ran() == (310, 7.0) and "300" not in said


def test_a_study_run_before_there_were_defaults_is_not_said_to_have_taken_them(lab):
    lab.defaults(None)
    lab.run()
    lab.defaults(CHANGED)
    said = lab.run("--force", phase="analyze")
    assert lab.recorded() == (300, 7.4) and "decisions" not in lab.record()
    assert "simulation.temperature_K 300.0 (your defaults now give 320)" in said


def test_a_phase_that_is_cleared_is_not_said_to_be_kept(lab):
    """The simulation alone leaves the setup as it was; the setup alone
    clears the simulation after it, which is then run as anew."""
    lab.run()
    lab.defaults(CHANGED)
    said = lab.run("--force", phase="simulate")
    assert lab.ran() == lab.recorded() == (320, 7.0)
    assert "kept as it ran: setup.ph 7.0" in said
    said = lab.run("--rerun", phase="setup")
    assert "ot run again" not in said and lab.recorded() == (320, 6.5)


TWO = """systems:
  - {id: one, system: ala.pdb}
  - {id: two, system: ala.pdb, simulation: {temperature_K: 330}}
simulation: {duration_ns: 1}
"""


def test_each_system_of_a_study_keeps_its_own(lab):
    """One system gives its own temperature and the other took the lab's,
    recorded in that system's block: it was read as 300 K, and written so."""
    lab.run(config=TWO)
    first = lab.record()

    def told():
        return ([entry["simulation"]["temperature_K"] for entry in lab.record()["systems"]],
                [lab.recorded(f"runs/{name}")[0] for name in ("one", "two")])

    assert told() == ([310, 330], [310, 330])
    assert "300" not in lab.run("--force", config=TWO, phase="report")
    assert told() == ([310, 330], [310, 330]) and lab.record()["decisions"] == first["decisions"]
    lab.defaults(CHANGED)
    # Its own taken out of the Config: not given the lab's for a run it made.
    edited = TWO.replace(", simulation: {temperature_K: 330}", "")
    said = lab.run("--force", config=edited, phase="report")
    assert told() == ([310, 330], [310, 330]) and "330 for two (your defaults now give 320)" in said
    # Its record written over before: each run's own says what it ran at.
    record = lab.record()
    record["systems"][0].pop("simulation")
    (lab.study / "resolved_config.yml").write_text(yaml.safe_dump(record), encoding="utf-8")
    lab.run("--force", config=TWO, phase="report")
    assert told() == ([310, 330], [310, 330])
    said = lab.run("--rerun", config=TWO)
    assert told() == ([320, 330], [320, 330])
    assert "ran before with" in said and "simulation.temperature_K 310" in said


def test_what_an_earlier_study_of_several_left_is_not_read_for_one_of_one(lab):
    """The runs of another study, left in the folder a study of one was then
    run into, were read as that study's: 350 K was recorded as their 310 K,
    and extended at it."""
    lab.run(config=TWO.replace(", simulation: {temperature_K: 330}", ""))
    one = CONFIG.replace("duration_ns: 1", "duration_ns: 1, temperature_K: 350") + (
        "setup: {ph: 5.0}\n")
    lab.run(config=one)
    assert (lab.study / "runs" / "one" / "simulation").is_dir()
    said = lab.run("--force", config=one, phase="report")
    assert lab.recorded() == lab.ran() == (350, 5.0) and "ot run again" not in said


def test_a_system_whose_folder_is_named_otherwise_is_read_there(lab):
    """`My sys 1` runs in `runs/My-sys-1`, and `window_00` in `window-00`."""
    named = TWO.replace("id: one", "id: My sys 1")
    lab.run(config=named)
    record = lab.record()
    record["systems"][0].pop("simulation")
    (lab.study / "resolved_config.yml").write_text(yaml.safe_dump(record), encoding="utf-8")
    said = lab.run("--force", config=named, phase="report")
    assert [entry["simulation"]["temperature_K"] for entry in lab.record()["systems"]] == [310, 330]
    assert "300" not in said


def test_every_difference_is_said_for_each_system(lab):
    lab.run(config=TWO)
    lab.defaults(CHANGED)
    said = lab.run("--force", config=TWO.replace("330", "345"), phase="report")
    assert "simulation.temperature_K 330 for two (the config now gives 345)" in said
    assert "simulation.temperature_K 310 for one (your defaults now give 320)" in said


def test_a_record_written_over_is_not_what_a_study_is_carried_on_from(lab, capsys):
    """Extended, resumed, or its simulation run again with no Config, a study
    run at 310 K whose record said 300 K ran on at 300 K, unsaid."""
    from fastmdxplora.config.recorded import as_the_phases_ran, study_config

    lab.run()
    record = lab.record()
    assert as_the_phases_ran(record, lab.study) == record
    record["simulation"].update(temperature_K=300.0, duration_ns=5)
    (lab.study / "resolved_config.yml").write_text(yaml.safe_dump(record), encoding="utf-8")
    config = study_config(lab.study)
    assert config["simulation"]["temperature_K"] == 310
    # A study's length is what its pieces add up to.
    assert config["simulation"]["duration_ns"] == 5
    said = capsys.readouterr()
    assert "simulation.temperature_K 300.0 where it ran with 310" in said.out + said.err
    lab.run(config=TWO)
    record = lab.record()
    record["systems"][0].pop("simulation")
    carried = as_the_phases_ran(record, lab.study)
    assert [entry["simulation"]["temperature_K"] for entry in carried["systems"]] == [310, 330]


@pytest.mark.parametrize("ran, recorded, bar", [
    ({"pressure_atm": 3}, {"pressure_bar": 1.0, "pressure_atm": None}, 3.03975),
    ({"pressure_bar": 2}, {"pressure_bar": None, "pressure_atm": 5}, 2),
    ({"pressure_atm": 3}, {"pressure_bar": 3.03975, "pressure_atm": 3}, None),
    ({"pressure_bar": 2, "pressure_atm": 3}, {"pressure_bar": 2, "pressure_atm": 3}, None),
])
def test_a_study_is_carried_on_at_the_pressure_it_ran_at_in_either_unit(
        lab, capsys, ran, recorded, bar):
    """Laid name by name, a study run at 3 atm whose record was made to say 1
    bar held both, and bar, which the runner reads, was run."""
    import json

    from fastmdxplora.config.recorded import as_the_phases_ran, what_ran
    from fastmdxplora.simulation.extending import pressure_bar

    lab.run()
    file = lab.study / "simulation" / "simulation_parameters.json"
    written = json.loads(file.read_text("utf-8"))
    written["parameters"].update(ran)
    file.write_text(json.dumps(written), encoding="utf-8")
    record = lab.record()
    record["simulation"].update(recorded)
    lab.capsys.readouterr()
    carried = as_the_phases_ran(record, lab.study)["simulation"]
    held = {name: carried[name] for name in ("pressure_bar", "pressure_atm")}
    said = lab.capsys.readouterr()
    assert ("where it ran with" in said.out + said.err) is (bar is not None)
    assert pressure_bar(held) == pytest.approx(bar or pressure_bar(recorded))
    if bar is not None:
        assert held["pressure_atm"] is None
    assert pressure_bar(what_ran(lab.study)["simulation"]) == pytest.approx(pressure_bar(ran))


def test_a_system_s_pressure_in_the_other_unit_is_not_a_difference(lab):
    """The study's 1.5 bar is not that of a system given 2 atm."""
    from fastmdxplora.config.recorded import as_the_phases_ran

    config = TWO.replace("temperature_K: 330", "pressure_atm: 2").replace(
        "simulation: {duration_ns: 1}", "simulation: {duration_ns: 1, pressure_bar: 1.5}")
    lab.run(config=config)
    record = lab.record()
    lab.capsys.readouterr()
    carried = as_the_phases_ran(record, lab.study)
    said = lab.capsys.readouterr()
    assert "where it ran" not in said.out + said.err
    assert carried["simulation"]["pressure_bar"] == 1.5
    assert carried["systems"][1]["simulation"]["pressure_atm"] == 2
    assert carried["systems"][1]["simulation"].get("pressure_bar") is None
    said = lab.run("--force", config=config, phase="report")
    assert "ot run again" not in said
    said = lab.run("--force", config=config.replace("pressure_atm: 2", "pressure_atm: 4"),
                   phase="report")
    assert "simulation.pressure_atm 2 for two (the config now gives 4)" in said
    assert lab.record("runs/two")["simulation"]["pressure_atm"] == 2


def _real(tmp_path):
    """A study as the real phases wrote it, with OpenMM: a box grown from
    1.2 to 1.4001 nm to clear the cutoff, as its record says."""
    import shutil
    from pathlib import Path

    study = tmp_path / "real"
    shutil.copytree(Path(__file__).parent / "data" / "report_traced" / "tri", study)
    return study, yaml.safe_load((study / "resolved_config.yml").read_text("utf-8"))


def _phase_file(study, phase, **given):
    """The phase's own file, with ``given`` written over as the phase does."""
    import json

    file = study / phase / f"{phase}_parameters.json"
    record = json.loads(file.read_text("utf-8"))
    for block, values in given.items():
        record.setdefault(block, {}).update(values)
    file.write_text(json.dumps(record), encoding="utf-8")


def test_what_the_phases_made_of_a_setting_is_not_a_difference(tmp_path, capsys):
    """A padding grown, a checkpoint interval moved onto a frame: a healthy
    study was warned about each time it was extended, and went on with the
    value asked for in place of the one it ran with."""
    from fastmdxplora.config.defaults_file import run_in_a_study
    from fastmdxplora.config.recorded import as_the_phases_ran

    study, record = _real(tmp_path)
    _phase_file(study, "simulation", parameters={"checkpoint_interval_steps": 9000},
                resolved={"checkpoint_interval_steps": 10000})
    assert as_the_phases_ran(record, study) == record
    said = capsys.readouterr()
    assert "where it ran" not in said.out + said.err
    # Its Config, which asks for what it asked for then.
    config = {"systems": record["systems"], "setup": {"solvent_padding_nm": 1.2},
              "simulation": {"checkpoint_interval_steps": 9000}, "include_phase": ["analysis"]}
    assert run_in_a_study(config, None, study)[2] == []
    # Written over since, it is put back as it ran.
    record["setup"]["solvent_padding_nm"] = 2.0
    assert as_the_phases_ran(record, study)["setup"]["solvent_padding_nm"] == 1.4001


def test_the_ligands_setup_found_are_not_what_was_asked(tmp_path):
    """Setup writes its own ligand files over the setting: a resume gave them
    back as asked for, removed them with the setup, and could not run; two
    names were refused as no string, and the study could not be analysed."""
    from fastmdxplora.config.loader import validate_config
    from fastmdxplora.config.recorded import as_the_phases_ran, study_config

    study, record = _real(tmp_path)
    own = str(study / "setup" / "ligands" / "BEN.sdf")
    _phase_file(study, "setup", parameters={
        "ligand": [own, own], "ligand_name": ["BEN", "TOL"], "ligand_net_charge": [1, 0]})
    assert as_the_phases_ran(record, study) == record
    validate_config(as_the_phases_ran(record, study), as_record=True)
    assert study_config(study)["setup"]["ligand"] is None


def test_a_system_that_never_ran_is_not_given_what_the_others_ran_at(lab):
    lab.run(config=TWO.replace(", simulation: {temperature_K: 330}", ""))
    record = lab.record()
    record["simulation"]["temperature_K"] = 350
    record["systems"].append({"id": "three", "system": "ala.pdb"})
    from fastmdxplora.config.recorded import as_the_phases_ran

    carried = as_the_phases_ran(record, lab.study)
    assert carried["simulation"]["temperature_K"] == 350
    assert "simulation" not in carried["systems"][2]
    assert [entry["simulation"]["temperature_K"] for entry in carried["systems"][:2]] == [310, 310]


@pytest.mark.parametrize("again", ["--force-overwrite", "--rerun"])
def test_every_run_is_cleared_before_the_first_starts(lab, monkeypatch, again):
    """Stopped in its first run, a study run again at 350 K held the others'
    results at 310 K, and was carried on at 310 K."""
    from fastmdxplora import orchestrator
    from fastmdxplora.config.recorded import as_the_phases_ran

    config = TWO.replace(", simulation: {temperature_K: 330}", "")
    lab.run(config=config)
    seen, old, phase_run = [], [], orchestrator.FastMDXplora._run_phase

    def looks(run, phase, given):
        if not seen and (lab.study / "runs" / "two" / "resolved_config.yml").exists():
            old.append(run.output_dir)
        seen.append(sorted(str(file.relative_to(lab.study)) for name in ("one", "two")
                           for file in (lab.study / "runs" / name).glob("s*/*_parameters.json")))
        return phase_run(run, phase, given)

    monkeypatch.setattr(orchestrator.FastMDXplora, "_run_phase", looks)
    edited = config + "simulation: {duration_ns: 1, temperature_K: 350}\n"
    lab.run(again, config=edited.replace("simulation: {duration_ns: 1}\n", ""))
    assert seen[0] == [] and not old
    assert as_the_phases_ran(lab.record(), lab.study)["simulation"]["temperature_K"] == 350
    kept = lab.study / "runs" / "two" / "previous" / "simulation" / "simulation_parameters.json"
    assert kept.is_file() is (again == "--rerun")
    # Its simulation alone: a run not reached asks for what the study does.
    records = []
    monkeypatch.setattr(orchestrator.FastMDXplora, "_run_phase",
                        lambda *given: records.append(lab.record("runs/two")) or phase_run(*given))
    lab.run(again, "--include-phase", "simulation", "analysis", config=edited.replace(
        "simulation: {duration_ns: 1}\n", "").replace("350", "360")
        + "analysis: {include: [rmsd]}\n")
    two = records[0]
    assert (two["simulation"]["temperature_K"], two["setup"]["ph"]) == (360, 7.0)
    assert two["analysis"]["include"] == ["rmsd"]
    # Not its setup, which is kept: a resume prepared another box of water.
    assert two["include_phase"] == ["simulation", "analysis"]
    monkeypatch.setattr(orchestrator.FastMDXplora, "_run_phase", looks)
    # Its reports alone: each run's own is cleared as it is reached.
    seen.clear()
    lab.run(again, config=edited, phase="report")
    assert len(seen[0]) == 4


def test_a_study_stopped_as_it_is_cleared_asks_for_what_it_now_does(lab, monkeypatch):
    """Its record was written after its preparation: stopped in that, a study
    run again at 350 K was carried on, all its runs cleared, at 310 K."""
    from fastmdxplora.batch.explorer import BatchExplorer

    config = TWO.replace(", simulation: {temperature_K: 330}", "")
    lab.run(config=config)
    seen = []

    def stopped(self, *_):
        seen.append(lab.record()["simulation"]["temperature_K"])

    monkeypatch.setattr(BatchExplorer, "_maybe_prepare_once", stopped)
    lab.run("--force", config=config.replace("duration_ns: 1", "duration_ns: 1, temperature_K: 350"))
    assert seen == [350]


@pytest.mark.parametrize("again", ["--force-overwrite", "--rerun"])
@pytest.mark.parametrize("cleared", [0, 1])
def test_a_study_stopped_among_the_runs_it_clears_clears_the_rest(lab, monkeypatch, cleared,
                                                                  again):
    """The runs not cleared yet were taken as done, at 310 K beside 350 K."""
    from fastmdxplora import replaced
    from fastmdxplora.simulation.resume import resume_batch

    config = TWO.replace(", simulation: {temperature_K: 330}", "")
    lab.run(config=config)
    make_way, calls = replaced.make_way, []

    def stops(*given, **more):
        calls.append(1)
        if len(calls) > cleared:
            raise KeyboardInterrupt
        return make_way(*given, **more)

    monkeypatch.setattr(replaced, "make_way", stops)
    with pytest.raises((KeyboardInterrupt, SystemExit, AssertionError)):
        lab.run(again, config=config.replace("duration_ns: 1", "duration_ns: 1, temperature_K: 350"))
    monkeypatch.setattr(replaced, "make_way", make_way)
    assert resume_batch(lab.study)["ok"]
    assert [lab.ran(f"runs/{name}") for name in ("one", "two")] == [(350, 7.0)] * 2
    assert not list(lab.study.glob(".fastmdxplora-clear*"))


MARKED = '{"keep": false, "plan": ["setup", "simulation"], "runs": [], "record": ""}'
WINDOWS = """systems: [{id: a, system: ala.pdb}]
simulation:
  duration_ns: 1
  umbrella: {collective_variable: ligand_distance, ligand_resname: ALA, site_selection: "index 3",
             from: 0.3, to: 0.5, n_windows: 3, force_constant: 1000}
"""


@pytest.fixture()
def windows(lab, monkeypatch):
    """An umbrella study run once at the lab's 310 K and pH 7.0, its phases
    stood in for and its shared system where setup leaves one."""
    from fastmdxplora import orchestrator
    from fastmdxplora.batch.explorer import BatchExplorer

    run_phase = orchestrator.FastMDXplora._run_phase

    def phase_run(run, phase, given):
        result = run_phase(run, phase, given)
        if phase == "setup":
            for name, text in (("system.xml", "x"), ("state.xml", "x"), ("topology.pdb", ALA)):
                (run.output_dir / "setup" / name).write_text(text, encoding="utf-8")
        return result

    monkeypatch.setattr(orchestrator.FastMDXplora, "_run_phase", phase_run)
    for name in ("_maybe_build_pmf", "_maybe_build_comparison"):
        monkeypatch.setattr(BatchExplorer, name, lambda self: None)
    lab.run(config=WINDOWS)
    assert len(list((lab.study / "runs").glob("*/simulation/simulation_parameters.json"))) == 3
    return lab


def _files(study):
    """What a study holds, but what says when it was last written."""
    return {str(file.relative_to(study)): file.read_bytes() for file in study.rglob("*")
            if file.is_file() and file.suffix != ".log" and file.name != "resolved_config.yml"}


@pytest.mark.parametrize("why", ["named", "selection", "setup"])
def test_a_study_refused_as_it_prepares_keeps_every_window(windows, monkeypatch, why):
    """Named another's prepared system that is not there, it was refused, and
    every window it held had been deleted."""
    from fastmdxplora import orchestrator
    from fastmdxplora.cli.main import main

    before, record = _files(windows.study), windows.record()
    config = {"named": WINDOWS.replace("duration_ns: 1", "duration_ns: 1\n  setup_from: gone"),
              "selection": WINDOWS.replace("index 3", "name XX"),
              "setup": WINDOWS + "setup: {ph: 5.0}\n"}[why]
    if why == "setup":
        def fails(run, phase, given):
            raise ValueError("no such template")

        monkeypatch.setattr(orchestrator.FastMDXplora, "_run_phase", fails)
    (windows.folder / "s.yml").write_text(config, encoding="utf-8")
    try:
        assert main(["explore", "-c", "s.yml", "--output", "study", "--force-overwrite"]) != 0
    except Exception:  # noqa: BLE001 - refused either way
        pass
    after = _files(windows.study)
    assert {name for name in before if "runs" in name or "shared" in name} <= set(after)
    assert all(after[name] == before[name] for name in before if "parameters" in name)
    assert windows.record() == record
    assert not list(windows.study.glob(".fastmdxplora-[cs][lh]*"))


@pytest.mark.parametrize("stopped", ["before", "in setup", "asked"])
def test_a_study_stopped_before_its_shared_system_is_replaced_does_not_keep_it(
        windows, monkeypatch, stopped):
    """Killed before the system its windows share was replaced, it was carried
    on in that of pH 7.0, whatever pH it now asked for."""
    from fastmdxplora import orchestrator
    from fastmdxplora.batch.explorer import BatchExplorer
    from fastmdxplora.refusals import StudyError
    from fastmdxplora.simulation.resume import resume_batch
    from fastmdxplora.simulation.runner import STOPPED_CODE

    config = WINDOWS + "setup: {ph: 5.0}\n"
    with monkeypatch.context() as patched:
        def stops(*_):
            if stopped == "asked":
                raise StudyError("Stopped when asked.", code=STOPPED_CODE)
            raise KeyboardInterrupt

        patched.setattr(*((BatchExplorer, "_maybe_prepare_once") if stopped == "before"
                          else (orchestrator.FastMDXplora, "_run_phase")), stops)
        with pytest.raises((KeyboardInterrupt, SystemExit, AssertionError)):
            windows.run("--force-overwrite", config=config)
    assert windows.record()["setup"]["ph"] == 5.0
    answer = resume_batch(windows.study)
    assert answer["ok"], answer
    assert windows.ran_shared() == 5.0
    assert not list(windows.study.glob(".fastmdxplora-[cs][lh]*"))


@pytest.mark.parametrize("begun", [True, False])
@pytest.mark.parametrize("setup", ["", "setup: {ph: 5.0, ligand_resname: BEN}\n",
                                   "setup: {keep_heterogens: true, temperature_K: 305}\n"])
def test_a_stopped_umbrella_study_is_carried_on(windows, monkeypatch, setup, begun):
    """Refused, as its shared system records only what its Config stated and
    its record every setting; and its window begun was refused as a window
    set with no centres, its own record holding the one it is held at."""
    from fastmdxplora import orchestrator
    from fastmdxplora.simulation.resume import resume_batch

    run_phase = orchestrator.FastMDXplora._run_phase
    prepared = windows.study / "shared_setup" / "setup" / "setup_parameters.json"
    with monkeypatch.context() as patched:
        def stops(run, phase, given):
            if phase == "simulation":
                if not begun:
                    (run.output_dir / "resolved_config.yml").unlink()
                raise KeyboardInterrupt
            return run_phase(run, phase, given)

        patched.setattr(orchestrator.FastMDXplora, "_run_phase", stops)
        with pytest.raises((KeyboardInterrupt, SystemExit, AssertionError)):
            windows.run("--force-overwrite", config=WINDOWS + setup)
    before = prepared.read_bytes()
    ran = []
    monkeypatch.setattr(orchestrator.FastMDXplora, "_run_phase",
                        lambda run, phase, given: ran.append((run.output_dir.name, phase))
                        or run_phase(run, phase, given))
    answer = resume_batch(windows.study)
    assert answer["ok"], answer
    assert prepared.read_bytes() == before and "setup" not in [phase for _, phase in ran]
    assert [name for name, phase in ran if phase == "simulation"] == [
        "window-00", "window-01", "window-02"]
    import json

    held = [json.loads(file.read_text("utf-8"))["parameters"]["umbrella"]["centre"] for file in
            sorted((windows.study / "runs").glob("*/simulation/simulation_parameters.json"))]
    assert held == pytest.approx([0.3, 0.4, 0.5])


def test_a_shared_system_is_still_held_to_what_the_study_asks():
    from fastmdxplora.batch.explorer import _what_differs
    from fastmdxplora.config.schema import SETUP

    def differs(found, wanted, **more):
        return _what_differs({"system": "a", "setup": found, **more},
                             {"system": "a", "setup": wanted})

    record = SETUP.defaults()
    assert differs({}, record) == differs(record, {}) == []
    assert differs({"ph": 5.0}, record) == ["ph"] == differs(record, {"ph": 5.0})
    assert differs({"ligand_resname": "BEN"}, {**record, "ligand_name": "BEN",
                                                "ligand_resname": "BEN"}) == []
    assert differs({"ligand_name": "BEN"}, record) == ["ligand_name"]
    # The starting velocities' temperature, compared where both say one.
    assert differs({"temperature_K": 300}, {"temperature_K": 310}) == ["temperature_K"]
    assert differs({}, {"temperature_K": 310}) == differs({"temperature_K": 310}, {}) == []
    # Its setup record, where it holds nothing else: every setting as used.
    used = {**record, "temperature_K": 310, "ph": 5.0}
    assert differs(used, {"ph": 5}, read_from="setup record") == []
    assert differs(used, {**record, "ph": 5.0}, read_from="setup record") == []
    assert differs(used, record, read_from="setup record") == ["ph"]
    # A record resumed says a ligand under both its names, a setup record one.
    both = {**record, "ph": 5.0, "ligand_name": "LIG", "ligand_resname": "LIG"}
    assert differs(used, both, read_from="setup record") == []
    ben = {**both, "ligand_name": "BEN", "ligand_resname": "BEN"}
    assert differs({**used, "ligand_resname": "BEN"}, ben, read_from="setup record") == []
    assert differs(used, ben, read_from="setup record") == ["ligand_name"]


def test_a_centre_beside_a_window_set_is_not_one_window():
    from fastmdxplora.refusals import StudyError
    from fastmdxplora.simulation.umbrella import expand_umbrella

    block = {"collective_variable": "distance", "centre": 0.3, "force_constant": 1000}
    one = {"simulation": {"umbrella": {**block, "index": 2}}}
    assert expand_umbrella(one) is one
    with pytest.raises((StudyError, ValueError)):
        expand_umbrella({"simulation": {"umbrella": block}})


@pytest.mark.parametrize("again", ["--force-overwrite", "--rerun"])
@pytest.mark.parametrize("cleared", [0, 1])
def test_a_study_of_one_run_stopped_as_it_is_cleared_asks_for_what_it_now_does(
        lab, monkeypatch, again, cleared):
    """Its setup removed and its record of before still there, it was carried
    on at 310 K, or its simulation of before taken as done."""
    from fastmdxplora import replaced
    from fastmdxplora.simulation.resume import resume_study

    lab.run()
    make_way = replaced.make_way
    edited = CONFIG.replace("duration_ns: 1", "duration_ns: 1, temperature_K: 350")
    with monkeypatch.context() as patched:
        def stops(root, plan, **more):
            if cleared:
                make_way(root, plan, **more)
            raise KeyboardInterrupt

        patched.setattr(replaced, "make_way", stops)
        with pytest.raises((KeyboardInterrupt, SystemExit, AssertionError)):
            lab.run(again, config=edited)
    # Not to be analysed as it stands.
    from fastmdxplora.cli.main import main

    assert main(["report", "-c", "s.yml", "--output", "study", "--force"]) != 0
    answer = resume_study(lab.study)
    assert answer["ok"], answer
    assert lab.ran() == lab.recorded() == (350, 7.0)
    assert (lab.study / "previous" / "simulation").is_dir() is (again == "--rerun")
    assert not list(lab.study.glob(".fastmdxplora-clear*"))


def test_the_record_stopped_with_names_no_length_worked_out_before(lab, monkeypatch):
    """Read from the run before it, the new record asked for that one's
    steps beside its own length."""
    import json

    from fastmdxplora.batch.explorer import CLEARING
    from fastmdxplora import replaced

    lab.run()
    file = lab.study / "simulation" / "simulation_parameters.json"
    written = json.loads(file.read_text("utf-8"))
    written["resolved"] = {"production_steps": 500_000, "nvt_steps": 7}
    file.write_text(json.dumps(written), encoding="utf-8")

    def stops(*_, **__):
        raise KeyboardInterrupt

    monkeypatch.setattr(replaced, "make_way", stops)
    with pytest.raises((KeyboardInterrupt, SystemExit, AssertionError)):
        lab.run("--force")
    asked = yaml.safe_load(json.loads((lab.study / CLEARING).read_text("utf-8"))["record"])
    assert asked["simulation"]["nvt_steps"] is None


def _stops(*_, **__):
    raise KeyboardInterrupt


def _refused(lab, *argv, config):
    from fastmdxplora.cli.main import main

    (lab.folder / "s.yml").write_text(config, encoding="utf-8")
    lab.capsys.readouterr()
    code = main([*argv, "-c", "s.yml", "--output", "study"])
    said = lab.capsys.readouterr()
    assert code not in (0, None), said.out + said.err
    return said.out + said.err


def test_what_an_earlier_stop_set_aside_is_not_put_back_for_this_study_s(windows, monkeypatch):
    """The system of pH 7 left aside by a stop took the place of that of pH 5,
    under a record of pH 5, once a later run was refused."""
    from fastmdxplora.batch import explorer

    at_five = WINDOWS + "setup: {ph: 5.0}\n"
    with monkeypatch.context() as patched:
        patched.setattr(explorer, "_execute_run", _stops)
        with pytest.raises((KeyboardInterrupt, SystemExit, AssertionError)):
            windows.run("--force-overwrite", phase="setup", config=at_five)
    assert (windows.study / explorer.SHARED_BEFORE).is_dir()
    import shutil

    shutil.rmtree(windows.study / "runs")
    from fastmdxplora.cli.main import main

    main(["setup", "-c", "s.yml", "--output", "study"])  # Its stand-in writes no summary.
    assert windows.ran_shared() == 5.0
    _refused(windows, "explore", "--force-overwrite", config=at_five.replace(
        "force_constant: 1000", "force_constant: 1000, seed_from: nowhere"))
    assert windows.ran_shared() == windows.record()["setup"]["ph"] == 5.0


PULLED = WINDOWS + """  steered: {collective_variable: ligand_distance, ligand_resname: ALA, site_selection: "index 3",
             from: 0.3, to: 0.6, force_constant: 1000}
"""


@pytest.mark.parametrize("stopped", [True, False])
def test_a_stop_in_the_pull_is_no_refusal(windows, monkeypatch, stopped):
    """Stopped with Ctrl+C as it pulled, the study went back to the settings
    of before, and a resume carried those on."""
    from fastmdxplora import orchestrator
    from fastmdxplora.refusals import StudyError
    from fastmdxplora.simulation.runner import STOPPED_CODE

    run_phase = orchestrator.FastMDXplora._run_phase

    def pulls(run, phase, given):
        if run.output_dir.name == "seed_pull":
            raise StudyError("Stopped.", code=STOPPED_CODE) if stopped else ValueError("no")
        return run_phase(run, phase, given)

    monkeypatch.setattr(orchestrator.FastMDXplora, "_run_phase", pulls)
    _refused(windows, "explore", "--force-overwrite", config=PULLED + "setup: {ph: 5.0}\n")
    assert windows.record()["setup"]["ph"] == windows.ran_shared() == (5.0 if stopped else 7.0)


@pytest.mark.parametrize("ends", ["refused", "killed", "runs"])
@pytest.mark.parametrize("ph", [5.0, 7.0])
def test_a_pull_goes_with_the_system_it_was_made_in(windows, monkeypatch, ends, ph):
    """Prepared again at another pH, the study took its windows' starts from
    the pull in the system before."""
    from fastmdxplora.batch.explorer import BatchExplorer
    from fastmdxplora.simulation.resume import resume_batch

    for name in ("seed_pull", "seeds"):
        (windows.study / name).mkdir()
        (windows.study / name / "made").write_text("before", encoding="utf-8")
    config = WINDOWS + f"setup: {{ph: {ph}}}\n"

    def there():
        return [(windows.study / name / "made").is_file() for name in ("seed_pull", "seeds")]

    seen = []

    def starts(self, prepared):
        seen.append(there())
        if ends == "refused":
            raise ValueError("no start")
        if ends == "killed":
            raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(BatchExplorer, "_maybe_seed_the_windows", starts)
        if ends == "runs":
            patched.setattr(BatchExplorer, "_maybe_seed_the_windows",
                            lambda self, prepared: starts(self, prepared) or {})
            windows.run("--force-overwrite", config=config)
        else:
            with pytest.raises((KeyboardInterrupt, SystemExit, AssertionError, ValueError)):
                windows.run("--force-overwrite", config=config)
    assert seen == [[ph == 7.0] * 2]
    assert there() == [ph == 7.0 or ends == "refused"] * 2
    if ends == "killed":
        assert resume_batch(windows.study)["ok"]
        assert there() == [ph == 7.0] * 2 and windows.ran_shared() == ph


def test_a_dry_run_of_windows_named_is_not_refused_for_what_they_hold(windows):
    from fastmdxplora.cli.main import main

    assert main(["explore", "-c", "s.yml", "--output", "study", "--rerun-window", "0",
                 "--dry-run"]) == 0


@pytest.mark.parametrize("side", ["neither", "unset", "stated"])
def test_a_window_runs_again_in_the_system_its_study_prepared(windows, side):
    """`setup.temperature_K` left unset is the run's. One of the study and its
    shared system's record gave the value and the other None, and the study's
    own system was refused as another's, the window already moved."""
    import json

    for window in (windows.study / "runs").glob("window*"):
        (window / "simulation" / "COLVAR").write_text("#! FIELDS time cv\n", encoding="utf-8")
    record = windows.study / "shared_setup" / "prepared_for.json"
    held = json.loads(record.read_text("utf-8"))
    if side != "neither":
        held["setup"]["temperature_K"] = None if side == "unset" else 310.0
        record.write_text(json.dumps(held), encoding="utf-8")
    before = (windows.study / "shared_setup" / "setup" / "setup_parameters.json").read_bytes()
    windows.run("--rerun-window", "1", config=WINDOWS)
    assert len(list((windows.study / "superseded").iterdir())) == 1
    assert (windows.study / "runs" / "window-01" / "simulation"
            / "simulation_parameters.json").is_file()
    assert (windows.study / "shared_setup" / "setup"
            / "setup_parameters.json").read_bytes() == before


def test_a_shared_system_of_other_settings_is_refused_before_a_window_moves(windows):
    for window in (windows.study / "runs").glob("window*"):
        (window / "simulation" / "COLVAR").write_text("#! FIELDS time cv\n", encoding="utf-8")
    with pytest.raises((SystemExit, AssertionError)):
        windows.run("--rerun-window", "1", config=WINDOWS + "setup: {ph: 5.0}\n")
    assert not (windows.study / "superseded").exists()
    assert (windows.study / "runs" / "window-01" / "simulation" / "COLVAR").is_file()


def test_a_window_is_not_run_again_at_another_temperature_than_those_kept(windows):
    """Its own at 320 K beside neighbours at 310 K, in one free energy."""
    import json

    for window in (windows.study / "runs").glob("window*"):
        at = window / "simulation"
        (at / "COLVAR").write_text("#! FIELDS time cv\n", encoding="utf-8")
        held = json.loads((at / "simulation_parameters.json").read_text("utf-8"))
        block = held["parameters"]["umbrella"]
        (at / "umbrella_window.json").write_text(json.dumps(block), encoding="utf-8")
    with pytest.raises(AssertionError) as refused:
        windows.run("--rerun-window", "1",
                    config=WINDOWS.replace("duration_ns: 1", "duration_ns: 1\n  temperature_K: 320"))
    assert "window 0 ran at 310 K, and the config gives it 320 K" in " ".join(
        str(refused.value).split())
    assert not (windows.study / "superseded").exists()


@pytest.mark.parametrize("again", ["--force-overwrite", "--rerun"])
def test_results_kept_through_a_link_are_cleared_and_what_it_names_is_not(lab, again):
    """`shutil.rmtree` refuses a link: no run started, nor any resume."""
    config = TWO.replace(", simulation: {temperature_K: 330}", "")
    lab.run(config=config)
    kept = lab.study / "runs" / "two" / "simulation"
    away = lab.folder / "scratch"
    kept.rename(away)
    kept.symlink_to("../../../scratch")
    edited = config.replace("duration_ns: 1", "duration_ns: 1, temperature_K: 350")
    lab.run(again, config=edited)
    assert lab.ran("runs/two") == (350, 7.0) and not kept.is_symlink()
    assert "310" in (away / "simulation_parameters.json").read_text("utf-8")
    if again == "--rerun":
        saved = lab.study / "runs" / "two" / "previous" / "simulation"
        assert (saved / "simulation_parameters.json").is_file()
        # And again, over a link saved before.
        lab.run(again, config=config)
        assert "350" in (saved / "simulation_parameters.json").read_text("utf-8")
        assert (away / "simulation_parameters.json").is_file()


@pytest.mark.parametrize("killed", [True, False])
def test_a_shared_system_kept_through_a_link_is_replaced(windows, monkeypatch, killed):
    """The link stayed, hidden: a resume went back to the system of pH 7."""
    from fastmdxplora.batch.explorer import BatchExplorer
    from fastmdxplora.simulation.resume import resume_batch

    shared, away = windows.study / "shared_setup", windows.folder / "scratch"
    shared.rename(away)
    shared.symlink_to(away)
    config = WINDOWS + "setup: {ph: 5.0}\n"
    if killed:
        with monkeypatch.context() as patched:
            patched.setattr(BatchExplorer, "_move_what_is_shared", staticmethod(_stops))
            with pytest.raises((KeyboardInterrupt, SystemExit, AssertionError)):
                windows.run("--force-overwrite", config=config)
        assert resume_batch(windows.study)["ok"]
    else:
        windows.run("--force-overwrite", config=config)
    assert windows.ran_shared() == 5.0 and not shared.is_symlink()
    assert "7.0" in (away / "setup" / "setup_parameters.json").read_text("utf-8")


@pytest.mark.parametrize("study", [CONFIG, TWO], ids=["one", "two"])
def test_a_study_part_cleared_is_not_simulated_or_extended_as_it_stands(lab, monkeypatch, study):
    """Its setup part cleared, a simulation alone dropped what was still to
    be cleared, and an extension ran at the settings of before."""
    from fastmdxplora import replaced
    from fastmdxplora.batch.explorer import CLEARING
    from fastmdxplora.simulation.resume import _before_extending, extend_study

    lab.run(config=study)
    with monkeypatch.context() as patched:
        patched.setattr(replaced, "make_way", _stops)
        with pytest.raises((KeyboardInterrupt, SystemExit, AssertionError)):
            lab.run("--force", config=study + "setup: {ph: 5.0}\n")
    before = (lab.study / CLEARING).read_text("utf-8")
    said = _refused(lab, "simulate", "--force", config=study)
    assert "fastmdx resume" in said
    for why in (extend_study(lab.study, more_ns=1)["error"],
                _before_extending(lab.study)[1]["error"]):  # As its dry run asks.
        assert "was stopped as its earlier results were being cleared" in why
    assert (lab.study / CLEARING).read_text("utf-8") == before
    assert not list(lab.study.glob("segment-*"))
    # Run again from its setup, it is cleared as that run asks.
    lab.run("--force", config=study)
    assert not (lab.study / CLEARING).exists()


def test_a_study_whose_record_cannot_be_put_in_place_is_left_as_it_was(lab, monkeypatch):
    """The disk full after the marker, a resume cleared what was kept."""
    from fastmdxplora import orchestrator
    from fastmdxplora.batch.explorer import CLEARING

    lab.run(config=TWO)
    before, record = _files(lab.study), lab.record()
    put = orchestrator._put_in_place

    def full(path, text):
        if path.name != CLEARING:
            raise OSError(28, "No space left on device")
        put(path, text)

    monkeypatch.setattr(orchestrator, "_put_in_place", full)
    with pytest.raises((OSError, AssertionError)):
        lab.run("--force", config=TWO + "setup: {ph: 5.0}\n")
    assert _files(lab.study) == before and lab.record() == record
    assert not (lab.study / CLEARING).exists()


def test_a_run_whose_record_was_not_written_is_carried_on_as_asked(lab, monkeypatch):
    """The marker went whether or not the new record was written, and a stop
    after it was resumed at the settings of before."""
    from fastmdxplora import orchestrator
    from fastmdxplora.config import generate
    from fastmdxplora.simulation.resume import resume_study

    lab.run()
    with monkeypatch.context() as patched:
        def full(*_, **__):
            raise OSError(28, "No space left on device")

        patched.setattr("fastmdxplora.config.write_resolved_config", full)
        patched.setattr(generate, "write_resolved_config", full)
        patched.setattr(orchestrator.FastMDXplora, "_run_phase", _stops)
        with pytest.raises((KeyboardInterrupt, SystemExit, AssertionError)):
            lab.run("--force", config=CONFIG.replace(
                "duration_ns: 1", "duration_ns: 1, temperature_K: 350"))
    assert resume_study(lab.study)["ok"]
    assert lab.ran() == lab.recorded() == (350, 7.0)


def test_a_dry_run_says_that_the_folder_has_run(lab):
    """It planned a run that is then refused."""
    from fastmdxplora.cli.main import main

    lab.run()
    asked = ["explore", "-c", "s.yml", "--output", "study", "--dry-run"]
    lab.capsys.readouterr()
    code = main(asked)
    said = lab.capsys.readouterr()
    assert code != 0 and "already hold" in said.out + said.err
    assert main([*asked, "--rerun"]) == 0
    assert main([*asked[:-1], "--dry-run", "--include-phase", "report", "--force"]) == 0


def test_a_dry_run_that_simulates_nothing_has_no_notes_on_the_simulation(lab):
    from fastmdxplora.cli.main import _worth_knowing

    config = {"systems": [{"system": "ala.pdb"}], "simulation": {"timestep_fs": 5},
              "setup": {"forcefield": "amber14", "use_switching_function": True}}

    def named(**more):
        return "\n".join(_worth_knowing({**config, **more}))

    assert "(timestep_fs)" in named() and "(use_switching_function)" in named()
    prepares = named(include_phase=["setup"])
    assert "(timestep_fs)" not in prepares and "(use_switching_function)" in prepares
    assert named(include_phase=["analysis", "report"]) == ""


def test_what_was_to_be_cleared_is_not_done_to_a_later_run(lab):
    """Stopped as it was cleared, then its runs deleted and run again as the
    refusal says to: a resume removed the finished runs."""
    import shutil

    from fastmdxplora.batch.explorer import CLEARING

    lab.run(config=TWO)
    (lab.study / CLEARING).write_text(MARKED, encoding="utf-8")
    shutil.rmtree(lab.study / "runs")
    lab.run(config=TWO)
    assert not (lab.study / CLEARING).exists()


def test_what_is_saved_is_whole_wherever_it_was_stopped(tmp_path, monkeypatch):
    """Its simulation moved and its segment not yet, the segment then took
    the simulation's place in `previous/`."""
    from pathlib import Path

    from fastmdxplora.replaced import make_way

    rename = Path.rename
    for stops_after in range(4):
        study, moves = tmp_path / str(stops_after), []
        for place in ("simulation", "segment-001/simulation", "segment-002/simulation",
                      "previous/simulation"):
            (study / place).mkdir(parents=True)
            (study / place / "production.dcd").write_text(place, encoding="utf-8")

        def stopped(path, target, moves=moves, most=stops_after):
            moves.append(1)
            if len(moves) > most:
                raise KeyboardInterrupt
            return rename(path, target)

        monkeypatch.setattr(Path, "rename", stopped)
        if stops_after < 3:
            with pytest.raises(KeyboardInterrupt):
                make_way(study, ["simulation"], keep=True, say=lambda _: None)
        monkeypatch.setattr(Path, "rename", rename)
        make_way(study, ["simulation"], keep=True, say=lambda _: None)
        saved = study / "previous" / "simulation"
        assert (saved / "production.dcd").read_text("utf-8") == "simulation"
        assert all((saved / f"segment-00{n}" / "simulation" / "production.dcd").is_file()
                   for n in (1, 2))
        assert not list(study.glob("s*"))


@pytest.mark.parametrize("phase", ["analyze", "report"])
def test_a_study_part_cleared_is_not_analysed_as_it_stands(lab, phase):
    """The run not cleared yet was recorded at 310 K, and a resume then
    simulated it at 310 K beside the others' 350 K."""
    from fastmdxplora.batch.explorer import CLEARING
    from fastmdxplora.cli.main import main

    lab.run(config=TWO)
    record = lab.record()
    (lab.study / CLEARING).write_text(MARKED, encoding="utf-8")
    lab.capsys.readouterr()
    assert main([phase, "-c", "s.yml", "--output", "study", "--force"]) != 0
    said = lab.capsys.readouterr()
    assert "fastmdx resume" in said.out + said.err
    assert (lab.study / CLEARING).exists() and lab.record() == record


def test_a_worked_out_starting_temperature_is_left_to_be_worked_out(tmp_path):
    from fastmdxplora.config.recorded import as_the_phases_ran

    study, record = _real(tmp_path)
    record["setup"]["temperature_K"] = None
    _phase_file(study, "setup", parameters={"temperature_K": 310})
    assert as_the_phases_ran(record, study)["setup"]["temperature_K"] is None


def test_the_setup_that_runs_share_is_read(tmp_path):
    """An umbrella's windows are prepared once, beside them: a record at
    another pH was confirmed as what ran."""
    import json

    from fastmdxplora.config.recorded import what_ran

    record = {"systems": [{"id": "s1", "system": "a.pdb"}], "setup": {"ph": 7.4},
              "simulation": {"umbrella": {"cv": "distance"}, "temperature_K": 300}}
    shared = tmp_path / "shared_setup"

    def wrote(run, phase, given):
        (run / phase).mkdir(parents=True)
        (run / phase / f"{phase}_parameters.json").write_text(
            json.dumps({"parameters": given}), encoding="utf-8")

    wrote(shared, "setup", {"ph": 6.0})
    (tmp_path / "runs" / "window-01").mkdir(parents=True)  # Did not finish.
    wrote(tmp_path / "runs" / "window-00", "simulation",
          {"temperature_K": 310, "setup_from": str(shared)})
    ran = what_ran(tmp_path, record)
    assert (ran["setup"]["ph"], ran["simulation"]["temperature_K"]) == (6.0, 310)
    elsewhere = tmp_path / "runs" / "window-00" / "simulation" / "simulation_parameters.json"
    elsewhere.write_text(json.dumps({"parameters": {"setup_from": "/prepared"}}), encoding="utf-8")
    for name in ("window-01",):
        wrote(tmp_path / "runs" / name, "simulation", {"setup_from": "/prepared"})
    assert what_ran(tmp_path, record)["setup"]["ph"] == 7.4


def test_a_sweep_keeps_its_values(lab):
    swept = CONFIG + "sweep: {simulation.temperature_K: [300, 340]}\n"
    lab.run(config=swept)
    lab.defaults(CHANGED)
    lab.run("--force", config=swept, phase="report")
    assert lab.record()["sweep"] == {"simulation.temperature_K": [300, 340]}
    assert lab.record()["setup"]["ph"] == 7.0
    runs = sorted(run.name for run in (lab.study / "runs").iterdir())
    assert [lab.recorded(f"runs/{run}") for run in runs] == [(300, 7.0), (340, 7.0)]


def test_an_extended_study_keeps_its_whole_length(lab):
    """The first piece's own file says that piece's length."""
    lab.run()
    record = lab.record()
    record["simulation"]["duration_ns"] = 5
    (lab.study / "resolved_config.yml").write_text(yaml.safe_dump(record), encoding="utf-8")
    (lab.study / "segment-001").mkdir()
    (lab.study / "segment-001" / "written").write_text("", encoding="utf-8")
    lab.run("--force", phase="report")
    assert lab.record()["simulation"]["duration_ns"] == 5


def test_an_analysis_run_again_takes_the_analysis_s_own(lab):
    lab.defaults({"analysis": {"exclude": ["dimred"]}})
    lab.run()
    lab.defaults({"analysis": {"exclude": ["cluster"]}})
    lab.run("--force", phase="report")
    assert lab.record()["analysis"]["exclude"] == ["dimred"]
    lab.run("--force", phase="analyze")
    assert lab.record()["analysis"]["exclude"] == ["cluster"]


UMBRELLA = CONFIG.replace("{duration_ns: 1}", """
  duration_ns: 1
  umbrella: {collective_variable: ligand_distance, from: 0.3, to: 2.0, n_windows: 3,
             force_constant: 1000}
""")


@pytest.mark.parametrize("since", ["the same", "changed", "removed", "not wanted", "flag"])
def test_a_window_run_again_is_at_the_temperature_of_the_ones_kept(tmp_path, capsys, since):
    """`--config study.yml --rerun-window 1`, as the docs say to: the window
    ran at 300 K and was combined with neighbours run at the lab's 310 K,
    since only the centre and the spring are compared. The setup they share
    was refused as prepared at another pH, the window already moved."""
    from fastmdxplora.config.generate import write_resolved_config
    from fastmdxplora.config.loader import phase_options

    file = _write(tmp_path)
    study = tmp_path / "study"
    (tmp_path / "s.yml").write_text(UMBRELLA, encoding="utf-8")
    asked = ["explore", "--config", str(tmp_path / "s.yml"), "--output", str(study)]
    built = _explore([*asked, *(["--simulate-temperature-K", "315"] if since == "flag" else [])])
    write_resolved_config({**built, "options": phase_options(built)}, study)
    ran_at = 315 if since == "flag" else 310
    if since == "changed":
        _write(tmp_path, CHANGED)
    elif since == "removed":
        file.unlink()
    capsys.readouterr()
    again = [*asked, "--rerun-window", "1"]
    built = _explore([*again, *(["--no-defaults"] if since == "not wanted" else [])])
    assert built["simulation"]["temperature_K"] == ran_at and built["setup"]["ph"] == 7.0
    said = capsys.readouterr().out
    assert ("Run again as the windows kept ran: " in said) is (since != "the same")
    assert (f"simulation.temperature_K {ran_at}" in said) is (since != "the same")
    # What the Config gives for them is the person's own.
    (tmp_path / "s.yml").write_text(UMBRELLA.replace(
        "duration_ns: 1", "duration_ns: 1\n  temperature_K: 305"), encoding="utf-8")
    assert _explore(again)["simulation"]["temperature_K"] == 305


def test_a_record_that_cannot_be_read_stops_nothing(tmp_path):
    from fastmdxplora.config.defaults_file import run_in_a_study

    defaults = read_defaults(_write(tmp_path))
    (tmp_path / "resolved_config.yml").write_text("a: [\n", encoding="utf-8")
    config = {"systems": [{"system": "1L2Y"}]}
    laid, filling, kept, before = run_in_a_study(config, defaults, tmp_path)
    assert laid == config and filling.values == defaults.values and not kept and not before
    assert run_in_a_study(config, None, tmp_path)[:2] == (config, None)


def test_an_ai_app_is_refused_at_the_check_not_at_the_save(tmp_path, monkeypatch):
    from fastmdxplora.mcp import App, Workspace
    from tests._mcp_wire import Wire
    from tests.test_an_ai_app_reads_and_checks_studies import _structure

    monkeypatch.setenv("FASTMDXPLORA_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "settings"))
    root = tmp_path / "work"
    _write(root, {"simulation": {"temperature_K": 310}})
    _structure(root / "ghg.pdb")
    import fastmdxplora.config.loader as loader

    real = loader.validate_config

    def refuse_310(config, **kw):
        if config.get("systems") and (config.get("simulation") or {}).get("temperature_K") == 310:
            raise ConfigError("310 K is refused here.", code="config.option.out_of_range",
                              option="simulation.temperature_K")
        return real(config, **kw)

    monkeypatch.setattr(loader, "validate_config", refuse_310)
    wire = Wire(App(Workspace.at(root), complete_for=lambda: None).server())
    try:
        checked = wire.request("tools/call", {"name": "check_study", "arguments": {
            "config": "systems:\n  - system: ghg.pdb\n"}})["result"]
    finally:
        wire.close()
    assert checked["isError"]
    assert "With your defaults" in checked["content"][0]["text"]


def test_an_ai_app_s_comments_and_order_are_kept_when_they_are_filled(tmp_path, monkeypatch):
    from fastmdxplora.mcp import App, Workspace
    from tests._mcp_wire import Wire
    from tests.test_an_ai_app_reads_and_checks_studies import _structure

    monkeypatch.setenv("FASTMDXPLORA_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "settings"))
    root = tmp_path / "work"
    _write(root)
    _structure(root / "ghg.pdb")
    study = ("# my hand-written comment\nsystems:\n  - system: ghg.pdb   # the peptide\n"
             "simulation:\n    duration_ns: 5\n")
    wire = Wire(App(Workspace.at(root), complete_for=lambda: None).server())
    try:
        wire.request("tools/call", {"name": "save_study", "arguments": {
            "config": study, "name": "ghg", "by_hand": True}})
    finally:
        wire.close()
    text = (root / "ghg.yml").read_text()
    assert text.startswith("# my hand-written comment\nsystems:\n  - system: ghg.pdb   # the")
    assert "    temperature_K: 310\n" in text
    saved = yaml.safe_load(text)
    assert saved["simulation"] == {"temperature_K": 310, "timestep_fs": 2.0, "duration_ns": 5}
    assert saved["setup"] == {"ph": 7.0}
    assert saved["decisions"]["setup.ph"]["source"] == DEFAULTS_FILE


def test_a_study_stopped_with_nothing_of_a_run_to_clear_says_to_resume(tmp_path):
    from fastmdxplora.batch.explorer import CLEARING, refuse_while_part_cleared
    from fastmdxplora.refusals import OutputExistsError

    # What `setup --force-overwrite` leaves where every run uses `setup_from`.
    (tmp_path / CLEARING).write_text('{"plan": []}', encoding="utf-8")
    with pytest.raises(OutputExistsError, match="fastmdx resume"):
        refuse_while_part_cleared(tmp_path, ["analysis"])
    refuse_while_part_cleared(tmp_path, ["setup", "simulation"])


@pytest.mark.parametrize("data", [
    {"analysis": {"selection": "name CA, name CB"}},
    {"simulation": {"save_selection": "protien or"}}])
def test_a_selection_your_defaults_give_that_does_not_parse_names_the_file(
        tmp_path, monkeypatch, capsys, data):
    """`fastmdx explore` refused it of the study, which gives none."""
    from fastmdxplora.cli.main import main

    written = _write(tmp_path / "lab", data)
    with pytest.raises(ConfigError, match="is not an MDTraj selection") as refused:
        read_defaults(written)
    assert str(written) in str(refused.value)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path / "lab")
    assert main(["explore", "-s", "1L2Y", "--output", "run", "--dry-run"]) == 2
    assert str(written) in capsys.readouterr().err


@pytest.mark.parametrize("typed, yours", [("select_atoms", "selection"), ("selection", "select_atoms")])
def test_the_atoms_analysed_are_the_study_s_under_either_name(tmp_path, typed, yours):
    """`name CB` typed as Atoms analysed ran as your `selection: name CA`."""
    from fastmdxplora.config.loader import normalise_config

    given = read_defaults(_write(tmp_path, {"analysis": {yours: "name CA"}}))
    config, _ = with_defaults({"systems": [{"system": "1L2Y"}],
                               "analysis": {typed: "name CB"}}, given)
    normalise_config(config)
    assert set(config["analysis"].values()) == {"name CB"}


def test_a_run_of_a_study_part_cleared_is_not_extended(tmp_path):
    from fastmdxplora.batch.explorer import CLEARING
    from fastmdxplora.simulation.resume import extend_study, extension_said

    # Its own folder holds no word of it: the study it is a run of does.
    run = tmp_path / "study" / "runs" / "s1"
    (run / "simulation").mkdir(parents=True)
    (tmp_path / "study" / "batch_manifest.json").write_text(
        '{"planned": [{"run_id": "s1"}]}', encoding="utf-8")
    (tmp_path / "study" / CLEARING).write_text('{"plan": ["simulation"]}', encoding="utf-8")
    answer = extend_study(run, more_ns=1)
    assert not answer["ok"]
    assert f"fastmdx resume {tmp_path / 'study'}`" in answer["error"]
    assert answer["refusal"]["code"] == "environment.path.exists"
    assert extension_said(run, more_ns=1) == (False, answer["error"])

    (tmp_path / "study" / CLEARING).unlink()
    assert "being cleared" not in extend_study(run, more_ns=1)["error"]
