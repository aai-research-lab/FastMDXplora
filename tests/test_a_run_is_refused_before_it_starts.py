"""What the command line refuses before a run, the GUI refuses before it
starts one.

The Config Builder's form said "Checks pass" for a structure file that is
not there (`nothere.pdb`) or an id no source could have (`1L2YA`), and its
Run launched a study that exited 2 in its first second, leaving its folder;
`fastmdx explore`, the Agent's check and Check it on a file refused it.
"Run as it stands" launched a file whose chemistry stack was not installed,
where the form's Run refused it.
"""

from __future__ import annotations

import pytest

from fastmdxplora.gui import exploration
from fastmdxplora.gui.config_builder import config_yaml, render_config
from fastmdxplora.gui.exploration import DashboardRuntime


@pytest.fixture()
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "settings"))
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    def never(*_args, **_kwargs):
        raise AssertionError("a process was started for a study the command line refuses")

    monkeypatch.setattr(DashboardRuntime, "_spawn", never)
    return DashboardRuntime(workspace_root=workspace, exploration_root=workspace)


@pytest.mark.parametrize("system", ["nothere.pdb", "1L2YA"])
def test_the_form_s_run_refuses_what_the_command_line_refuses(runtime, system):
    before = sorted(p.name for p in runtime.exploration_root.iterdir()
                    if not p.name.startswith("."))
    answer = runtime.launch_from_config(
        None, config={"systems": [{"id": "a", "system": system}], "output": "mine"})
    assert answer["ok"] is False, answer
    assert system in answer["error"], answer["error"]
    assert (answer.get("refusal") or {}).get("code"), answer
    assert answer.get("code") == answer["refusal"]["code"] and "path" not in answer, answer
    # Nothing left behind: the same name can be given again.
    assert sorted(p.name for p in runtime.exploration_root.iterdir()
                    if not p.name.startswith(".")) == before


@pytest.mark.parametrize("system", ["nothere.pdb", "1L2YA"])
def test_the_form_says_it_before_run_is_pressed(tmp_path, system):
    """The verdict under the form, given the folder Run reads from."""
    config = {"systems": [{"id": "a", "system": system}]}
    said = render_config(config, base=tmp_path)
    assert said["ok"] is False and system in said["error"], said
    assert (said.get("refusal") or {}).get("code"), said
    built = config_yaml({"systems": [{"id": "a", "system": system}]}, base=tmp_path)
    assert built["ok"] is False and system in built["error"], built


def test_without_a_folder_to_read_from_the_form_reads_none(tmp_path):
    """Beyond loopback the form's route reads no file: given no folder, a
    structure file is not looked for."""
    said = render_config({"systems": [{"id": "a", "system": "nothere.pdb"}]})
    assert said["ok"] is True, said


def test_a_structure_that_is_there_still_runs(runtime):
    (runtime.exploration_root / "small.pdb").write_text("END\n", encoding="utf-8")
    said = render_config({"systems": [{"id": "a", "system": "small.pdb"}]},
                         base=runtime.exploration_root)
    assert said["ok"] is True, said


def test_run_as_it_stands_refuses_a_missing_chemistry_stack(runtime, monkeypatch):
    config = runtime.exploration_root / "study.yml"
    (runtime.exploration_root / "small.pdb").write_text("END\n", encoding="utf-8")
    config.write_text("systems:\n  - {id: a, system: small.pdb}\n", encoding="utf-8")
    monkeypatch.setattr(exploration, "exploration_environment_error",
                        lambda _config: "PDBFixer is not installed.")
    before = sorted(p.name for p in runtime.exploration_root.iterdir()
                    if not p.name.startswith("."))
    answer = runtime.launch_existing_config(str(config), output="ran-here")
    assert answer["ok"] is False and answer["error"] == "PDBFixer is not installed.", answer
    assert sorted(p.name for p in runtime.exploration_root.iterdir()
                    if not p.name.startswith(".")) == before


def test_a_results_folder_s_refusal_tells_no_visitor_of_a_file_above(tmp_path) -> None:
    """A wrong defaults file above a hosted workspace is the host's: named in
    the refusal, it told its path to the person served."""
    from fastmdxplora.gui.exploration import _folder_taken_said

    (tmp_path / "fastmdx-defaults.yml").write_text("simulation: {nonsense: 3}\n",
                                                   encoding="utf-8")
    folder = tmp_path / "workspace" / "run"
    assert "nonsense" in _folder_taken_said(folder)
    assert _folder_taken_said(folder, hosted=True) is None


def test_a_home_that_is_not_there_is_said(tmp_path) -> None:
    from fastmdxplora.gui.exploration import DashboardRuntime

    runtime = DashboardRuntime(workspace_root=tmp_path, exploration_root=tmp_path)
    state = {"output": "~no-such-account/run", "system": "1L2Y"}
    assert "Output folder cannot be used" in runtime.folder_refused(state)
    answer = runtime.launch_from_config(state)
    assert answer["ok"] is False and answer["refused_for"] == "folder", answer


@pytest.mark.parametrize("output", ["~no-such-account/run", "/tmp/" + "n" * 300])
def test_a_file_s_results_folder_that_cannot_be_used_is_said(tmp_path, output) -> None:
    """Run as it stands answered "Dashboard request failed.", where the check
    of the same file said why."""
    runtime = DashboardRuntime(workspace_root=tmp_path, exploration_root=tmp_path)
    (tmp_path / "small.pdb").write_text("ATOM\n", encoding="utf-8")
    config = tmp_path / "one.yml"
    config.write_text(f"systems: [{{system: small.pdb}}]\noutput: {output!r}\n", encoding="utf-8")
    answer = runtime.launch_existing_config(str(config))
    assert answer["ok"] is False and answer["refused_for"] == "folder", answer
    assert "Output folder cannot be used" in answer["error"]
