"""A command given no study, or a flag by its other name, says what it needs.

The examples of `fastmdx --help`, run in order, ended at "explore requires a
system" said of `fastmdx simulate`; and `--setup-forcefield`, which the docs
teach for `explore`, was only "unrecognized" on `fastmdx setup`.
"""

from __future__ import annotations

import shlex

import pytest

from fastmdxplora.cli.main import _build_parser, main


@pytest.mark.parametrize(("command", "reads", "wrote"), [
    ("simulate", "the system the study's setup prepared", "setup"),
    ("analyze", "the study's trajectory", "simulate"),
    ("report", "the study's analyses", "analyze"),
])
def test_a_phase_with_no_study_says_which_it_reads(command, reads, wrote, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main([command]) == 2
    said = capsys.readouterr().err
    assert said.startswith(f"fastmdx {command}: no study to {command}. This reads {reads}")
    assert f"give --output the folder `fastmdx {wrote}` or `fastmdx explore` wrote it in." in said
    assert "explore requires" not in said
    assert ("--trajectory" in said) == (command == "analyze")

    (tmp_path / "bare").mkdir()
    assert main([command, "--output", "bare"]) == 2
    assert "The folder bare holds no study" in capsys.readouterr().err
    assert main([command, "--output", "nothere"]) == 2
    assert "There is no folder nothere." in capsys.readouterr().err


def test_setup_and_explore_ask_for_a_structure(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["setup"]) == 2
    assert "fastmdx setup: no structure to set up. Pass -s/--system" in capsys.readouterr().err
    assert main(["explore"]) == 2
    assert "fastmdx: explore requires a system. Pass -s/--system" in capsys.readouterr().err


@pytest.mark.parametrize(("typed", "said"), [
    ("setup --setup-forcefield amber-openff",
     "--setup-forcefield is explore's name for it; `fastmdx setup` calls it --forcefield."),
    ("simulate --simulate-platform=CPU",
     "--simulate-platform is explore's name for it; `fastmdx simulate` calls it --platform."),
    ("setup --simulate-platform CPU",
     "--simulate-platform is a setting of simulate: `fastmdx simulate` calls it --platform."),
    ("simulate --ph 6", "--ph is a flag of `fastmdx setup`."),
    ("setup --platform CPU", "--platform is a flag of `fastmdx simulate`."),
    ("explore --forcefield amber-openff",
     "On `fastmdx explore`, --forcefield is --setup-forcefield."),
    ("explore --temperature-K 310",
     "--temperature-K is --setup-temperature-K or --simulate-temperature-K."),
])
def test_a_flag_known_by_another_name_is_said(typed, said, capsys):
    with pytest.raises(SystemExit) as stop:
        main(shlex.split(typed))
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert "unrecognized arguments: --" in err and said in err


@pytest.mark.parametrize("typed", ["simulate --bogus 1", "setup --setup-force x",
                                   "report --report-system x", "setup --simulate-output x",
                                   "setup --setup-bogus 1", "info --bogus",
                                   "explore --bogus", "--bogus"])
def test_a_flag_known_nowhere_is_given_no_name(typed, capsys):
    with pytest.raises(SystemExit):
        main(shlex.split(typed))
    assert capsys.readouterr().err.rstrip().splitlines()[-1].startswith(
        "fastmdx: error: unrecognized arguments: ")


def test_the_help_s_examples_are_one_study_in_one_folder():
    parser = _build_parser()
    examples = [shlex.split(line)[1:] for line in parser.epilog.splitlines()
                if line.startswith("  fastmdx ")]
    parsed = [parser.parse_args(words) for words in examples]
    phases = [one for one in parsed if one.command not in ("explore", "xplore")]
    assert [one.command for one in phases] == ["setup", "simulate", "analyze", "report"]
    assert {one.output_dir for one in phases} == {"run_001"}
