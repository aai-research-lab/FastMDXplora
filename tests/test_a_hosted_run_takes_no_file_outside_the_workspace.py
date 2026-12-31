"""A hosted GUI opens nothing outside its workspace, and its Run does not
either: a structure, a ligand or a trajectory named outside it was handed to
a run, which reads whatever the machine holds."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fastmdxplora.gui.exploration import _file_outside
from fastmdxplora.gui.hosting import Hosting
from fastmdxplora.gui.server import DashboardRuntime


def _runtime(tmp_path: Path, monkeypatch) -> DashboardRuntime:
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "settings"))
    workspace = (tmp_path / "workspace").resolve()
    workspace.mkdir()
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "other.pdb").write_text("END\n", encoding="utf-8")
    (workspace / "link.pdb").symlink_to(tmp_path / "elsewhere" / "other.pdb")
    runtime = DashboardRuntime(workspace_root=workspace, exploration_root=workspace)
    runtime.hosting = Hosting(workspace=workspace, allowed_hosts=frozenset({"gui.example"}),
                              secret="s" * 32)
    return runtime


OUTSIDE = ["{elsewhere}/other.pdb", "../elsewhere/other.pdb", "link.pdb",
           "{elsewhere}/not-there.pdb"]


@pytest.mark.parametrize("given", OUTSIDE)
def test_run_refuses_a_structure_outside_and_leaves_no_folder(tmp_path, monkeypatch, given):
    runtime = _runtime(tmp_path, monkeypatch)
    given = given.format(elsewhere=tmp_path / "elsewhere")
    monkeypatch.setattr(runtime, "_spawn", lambda *a, **k: pytest.fail("a run was started"),
                        raising=False)
    said = runtime.launch_from_config(None, config={"systems": [{"system": given}],
                                                    "output": "study"})
    assert said["ok"] is False and said["refused_for"] == "config", said
    assert "outside it" in said["error"] and given in said["error"], said
    assert not (tmp_path / "workspace" / "study").exists()


def test_run_as_it_stands_refuses_it_too(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    given = tmp_path / "elsewhere" / "other.pdb"
    config = tmp_path / "workspace" / "study.yml"
    config.write_text(f"systems:\n  - system: {given}\noutput: study\n", encoding="utf-8")
    monkeypatch.setattr(runtime, "_spawn", lambda *a, **k: pytest.fail("a run was started"),
                        raising=False)
    said = runtime.launch_existing_config(str(config))
    assert said["ok"] is False and "outside it" in said["error"], said


@pytest.mark.parametrize("written, setting", [
    ({"systems": [{"system": "1L2Y"}], "setup": {"ligand": "{out}/a.sdf"}}, "setup.ligand"),
    ({"systems": [{"system": "1L2Y", "setup": {"ligand": ["in.sdf", "{out}/a.sdf"]}}]},
     "systems[0].setup.ligand"),
    ({"systems": ["1L2Y"], "setup": {"fixed_pdb": "{out}/a.pdb"}}, "setup.fixed_pdb"),
    ({"systems": ["1L2Y"], "sweep": {"setup.ligand": ["{out}/a.sdf"]}}, "sweep.setup.ligand"),
    ({"systems": ["1L2Y"], "analysis": {"trajectory": "{out}/a.dcd"}}, "analysis.trajectory"),
    ({"systems": ["1L2Y"], "analysis": {"topology": "~/../a.pdb"}}, "analysis.topology"),
    ({"system": "{out}/a.pdb"}, "system"),
    ({"systems": ["{out}/a.pdb"]}, "systems"),
    ({"analysis": {"options": {"order_parameters": {"reference": "{out}/a.dat"}}}},
     "analysis.options.order_parameters.reference"),
    ({"analysis": {"options": {"bfactor_comparison": {"structure": "{out}/a.pdb"}}}},
     "analysis.options.bfactor_comparison.structure"),
    ({"analysis": {"options": {"thermodynamics": {"state_csv": "{out}/a.csv"}}}},
     "analysis.options.thermodynamics.state_csv"),
    ({"analysis": {"options": {"pl_interactions": {"ligand_chemistry": "{out}/a.sdf"}}}},
     "analysis.options.pl_interactions.ligand_chemistry"),
    ({"simulation": {"umbrella": {"seed_from": "{out}/pull"}}}, "simulation.umbrella.seed_from"),
    ({"simulation": {"plumed": {"script": "{out}/a.txt"}}}, "simulation.plumed.script"),
    ({"simulation": {"plumed": {"script": "link.pdb"}}}, "simulation.plumed.script"),
    ({"sweep": {"simulation.plumed": [{"script": "{out}/a.dat"}]}}, "sweep.simulation.plumed"
     "[0].script"),
    ({"systems": ["1L2Y"], "setup": {"force_field": ["amber14-all.xml", "{out}/a.xml"]}},
     "setup.force_field"),
    ({"systems": ["1L2Y"], "simulation": {"setup_from": "{out}"}}, "simulation.setup_from"),
    ({"systems": ["1L2Y"], "simulation": {"resume_from": "{out}/a.chk"}},
     "simulation.resume_from"),
    ({"systems": ["1L2Y"], "simulation": {"plumed": {"script": "{out}/a.dat"}}},
     "simulation.plumed.script"),
])
def test_every_file_a_study_names_is_looked_at(tmp_path, monkeypatch, written, setting):
    runtime = _runtime(tmp_path, monkeypatch)
    out = str(tmp_path / "elsewhere")

    def filled(value):
        if isinstance(value, dict):
            return {key: filled(one) for key, one in value.items()}
        if isinstance(value, list):
            return [filled(one) for one in value]
        return value.format(out=out)

    said = _file_outside(filled(written), runtime.exploration_root, runtime.hosting)
    assert said and re.search(rf" {re.escape(setting)}(\[\d+\])* names", said), said


def test_a_path_from_home_is_said_in_words_that_help(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    monkeypatch.setenv("HOME", str(tmp_path / "elsewhere"))
    said = _file_outside({"systems": ["~/other.pdb"]}, runtime.exploration_root, runtime.hosting)
    assert "does not read ~ as your workspace" in said and "outside it" not in said, said


def test_an_identifier_and_a_file_in_the_workspace_are_taken(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    root = runtime.exploration_root
    written = {"systems": [{"system": "1L2Y"}, {"system": "in.pdb"},
                           {"system": str(root / "sub" / "b.cif")}],
               "setup": {"ligand": "ligands/a.sdf",
                         "force_field": ["amber14-all.xml", "charmm36/water.xml"]}, "analysis": {"trajectory": "a.dcd", "selection": "protein and name CA"},
               "output": str(root.parent / "elsewhere"),
               "decisions": {"setup.ph": {"source": str(root.parent / "elsewhere")}},
               "simulation": {"plumed": {"script": "d: DISTANCE ATOMS=1,2\nPRINT ARG=d"}}}
    assert _file_outside(written, root, runtime.hosting) is None


def test_a_study_outside_is_not_carried_on(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    study = tmp_path / "elsewhere" / "study"
    (study / "simulation").mkdir(parents=True)
    (study / "manifest.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(runtime, "_study_being_continued", lambda source: study)
    monkeypatch.setattr(runtime, "_spawn", lambda *a, **k: pytest.fail("a run was started"),
                        raising=False)
    said = runtime.launch_from_config(None, config={
        "systems": [{"system": "1L2Y"}], "simulation": {"resume_from": str(study)}})
    assert said["ok"] is False and "simulation.resume_from names" in said["error"], said


def test_check_it_says_what_run_will_say(tmp_path, monkeypatch):
    from fastmdxplora.gui.config_builder import check_config_file

    runtime = _runtime(tmp_path, monkeypatch)
    root = runtime.exploration_root
    (root / "bad.yml").write_text(f"systems:\n  - system: {tmp_path}/elsewhere/other.pdb\n",
                                  encoding="utf-8")
    said = check_config_file(str(root / "bad.yml"), to_run=True, base=root,
                             may_open=runtime.hosting.inside)
    assert said["ok"] is False and "outside it" in said["error"], said


def test_your_defaults_bring_no_file_in_from_outside(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    root = runtime.exploration_root
    (root / "fastmdx-defaults.yml").write_text(
        f"setup:\n  force_field: [{tmp_path}/elsewhere/x.xml]\n", encoding="utf-8")
    (root / "study.yml").write_text("systems:\n  - system: 1L2Y\noutput: study\n",
                                    encoding="utf-8")
    monkeypatch.setattr(runtime, "_spawn", lambda *a, **k: pytest.fail("a run was started"),
                        raising=False)
    said = runtime.launch_existing_config(str(root / "study.yml"))
    assert said["ok"] is False and "setup.force_field" in said["error"], said


def test_the_check_holds_the_output_folder_as_the_start_does(tmp_path, monkeypatch):
    """Check passed a study that the start then refused for its folder."""
    from fastmdxplora.config.before_run import refuse_what_can_be_seen
    from fastmdxplora.config.loader import ConfigError

    runtime = _runtime(tmp_path, monkeypatch)
    root, inside = runtime.exploration_root, runtime.hosting.inside
    for output in ("study", str(root / "study"), "~/study", None):
        refuse_what_can_be_seen({"system": "1L2Y", "output": output}, base=root, may_open=inside)
    for output in (str(tmp_path / "elsewhere" / "study"), "../../study"):
        with pytest.raises(ConfigError, match="output folder must be inside your workspace"):
            refuse_what_can_be_seen({"system": "1L2Y", "output": output}, base=root,
                                    may_open=inside)


def test_a_title_is_words(tmp_path, monkeypatch):
    """"/ 300 K" was refused as a file outside the workspace."""
    runtime = _runtime(tmp_path, monkeypatch)
    written = {"systems": [{"id": "/a", "system": "1L2Y"}], "report": {"title": "/ 300 K", "author": "../A"}}
    assert _file_outside(written, runtime.exploration_root, runtime.hosting) is None


def test_a_config_s_own_folder_is_not_judged_where_another_is_given(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    config = tmp_path / "workspace" / "study.yml"
    config.write_text(f"systems:\n  - system: 1L2Y\noutput: {tmp_path / 'elsewhere'}\n",
                      encoding="utf-8")
    monkeypatch.setattr(runtime, "_spawn", lambda *a, **k: {"ok": True}, raising=False)
    monkeypatch.setattr("fastmdxplora.gui.exploration.exploration_environment_error",
                        lambda *a: None)
    assert runtime.launch_existing_config(str(config), output="new")["ok"] is True
    assert runtime.launch_existing_config(str(config))["refused_for"] == "folder"


def test_a_name_of_dots_makes_no_folder_above_the_runs():
    from fastmdxplora.batch.sweep import _slug

    assert [_slug(name) for name in ("..", ".", "/a", "../../x", "1.5")] == [
        "x", "x", "a", "..-..-x", "1.5"]
