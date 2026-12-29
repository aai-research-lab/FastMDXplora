"""A modified residue an earlier setup removed from a chain is said.

2.6.1 removed a phosphoserine with the crystallization additives and bonded
its neighbours to each other; the study opened, was reported, analyzed and extended,
and nothing named the residue.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from fastmdxplora.setup import left_out
from fastmdxplora.setup.left_out import left_out_said, modified_residues_left_out

BACKBONE = (("N", 0.0, 0.0), ("CA", 1.46, 0.0), ("C", 2.4, 1.1), ("O", 2.1, 2.3))


def _pdb(path: Path, residues, *, shift: float = 0.0) -> Path:
    """A straight chain, its residues 3.6 A apart: (name, number, extra
    atoms) and, where given, how far along it the residue stands."""
    lines, serial = [], 0
    for place, (name, number, *more) in enumerate(residues):
        at = more[0] if more else place
        chain = more[1] if len(more) > 1 else "A"
        away = 40.0 if chain != "A" else 0.0
        kind = "ATOM  " if name in ("LEU", "ASP", "GLU", "MET", "SER") else "HETATM"
        for atom, x, y in (*BACKBONE, ("CB", 1.9, -1.4)):
            serial += 1
            lines.append(f"{kind}{serial:5d}  {atom:<3s} {name:>3s} {chain}{number:4d}    "
                         f"{x + 3.6 * at + shift:8.3f}{y + away:8.3f}{0.0:8.3f}"
                         f"  1.00  0.00          {atom[0]:>2s}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([*lines, "END", ""]), encoding="utf-8")
    return path


GIVEN = [("LEU", 1), ("SEP", 2), ("ASP", 3), ("GLU", 4)]


def _found(tmp_path: Path, given, prepared, **kwargs) -> list[str]:
    _pdb(tmp_path / "input.pdb", given)
    _pdb(tmp_path / "prepared.pdb", prepared, **kwargs)
    return [f"{one}{' rebuilt' if one.rebuilt else ''}"
            for one in modified_residues_left_out(tmp_path)]


def test_a_hole_in_the_chain(tmp_path) -> None:
    assert _found(tmp_path, GIVEN, [("LEU", 1, 0), ("ASP", 3, 2), ("GLU", 4, 3)]) == ["SEP A:2"]


def test_the_standard_residue_in_its_own_place_is_no_loss(tmp_path) -> None:
    assert _found(tmp_path, GIVEN, [("LEU", 1), ("SER", 2), ("ASP", 3), ("GLU", 4)]) == []
    assert _found(tmp_path, GIVEN, GIVEN) == []


def test_built_again_away_from_its_coordinates(tmp_path) -> None:
    assert _found(tmp_path, GIVEN, [("LEU", 1), ("SER", 2, 1.1), ("ASP", 3), ("GLU", 4)]) == [
        "SEP A:2 rebuilt"]


def test_at_either_end_of_a_chain(tmp_path) -> None:
    given = [("MSE", 1), ("LEU", 2), ("ASP", 3), ("MSE", 4)]
    assert _found(tmp_path, given, [("LEU", 2, 1), ("ASP", 3, 2)]) == ["MSE A:1", "MSE A:4"]


def test_two_beside_each_other(tmp_path) -> None:
    given = [("LEU", 1), ("SEP", 2), ("TPO", 3), ("ASP", 4)]
    assert _found(tmp_path, given, [("LEU", 1, 0), ("ASP", 4, 3)]) == ["SEP A:2", "TPO A:3"]


def test_renamed_and_renumbered_it_is_still_told(tmp_path) -> None:
    """The places are compared, not the names."""
    assert _found(tmp_path, GIVEN, [("LEU", 7, 0), ("ASP", 8, 2), ("GLU", 9, 3)]) == ["SEP A:2"]


@pytest.mark.parametrize("given, prepared", [
    # A chain not simulated; a free ligand; one that came back as a ligand.
    ([*GIVEN, ("LEU", 1, 0, "B"), ("SEP", 2, 1, "B"), ("ASP", 3, 2, "B")],
     [("LEU", 1), ("SER", 2), ("ASP", 3), ("GLU", 4)]),
    ([("LEU", 1), ("ASP", 2), ("BEN", 9, 7)], [("LEU", 1), ("ASP", 2)]),
])
def test_what_is_removed_on_purpose_is_not_said(tmp_path, given, prepared) -> None:
    assert _found(tmp_path, given, prepared) == []


def test_a_residue_described_as_a_ligand_came_back(tmp_path) -> None:
    given = [("LEU", 1), ("CRO", 2), ("ASP", 3)]
    _pdb(tmp_path / "topology.pdb", given, shift=20.0)
    assert _found(tmp_path, given, [("LEU", 1, 0), ("ASP", 3, 2)]) == []


def test_one_described_as_the_ligand_under_another_name(tmp_path) -> None:
    (tmp_path / "setup_parameters.json").write_text(
        '{"parameters": {"ligand": "cro.sdf", "ligand_name": "LIG"}}', encoding="utf-8")
    given = [("LEU", 1), ("CRO", 2), ("ASP", 3)]
    assert _found(tmp_path, given, [("LEU", 1, 0), ("ASP", 3, 2)]) == []


def test_a_component_at_an_end_that_nothing_replaces(tmp_path) -> None:
    """An inhibitor's warhead, a label: removed as this version removes it."""
    assert _found(tmp_path, [("LEU", 1), ("ASP", 2), ("AR7", 3)], [("LEU", 1), ("ASP", 2)]) == []
    assert _found(tmp_path, [("LEU", 1), ("CRO", 2), ("ASP", 3)],
                  [("LEU", 1, 0), ("ASP", 3, 2)]) == ["CRO A:2"]


def test_one_site_given_as_two_residues_keeps_one(tmp_path) -> None:
    given = [("LEU", 1), ("SER", 2), ("SEP", 2, 1.1), ("ASP", 3, 2), ("GLU", 4, 3)]
    assert _found(tmp_path, given, [("LEU", 1), ("SER", 2), ("ASP", 3), ("GLU", 4)]) == []


def test_a_structure_given_prepared_is_the_person_s_own(tmp_path) -> None:
    (tmp_path / "setup_parameters.json").write_text('{"fixed_pdb": "mine.pdb"}', encoding="utf-8")
    assert _found(tmp_path, GIVEN, [("LEU", 1, 0), ("ASP", 3, 2), ("GLU", 4, 3)]) == []


def test_what_is_said_fits_what_was_done(tmp_path) -> None:
    from fastmdxplora.setup.left_out import LeftOut, what_it_means

    inside, end = LeftOut("SEP", "A", "2", False), LeftOut("MSE", "A", "1", False, True)
    built = LeftOut("MSE", "A", "9", True)
    assert "bonded to each other" in left_out_said([inside])
    assert "bonded" not in left_out_said([end]) and "shorter there" in left_out_said([end])
    assert "the run can stand" in what_it_means([built])
    assert "prepare the structure again" not in what_it_means([built])
    lost = LeftOut("SEP", "A", "9", True)
    assert "can stand as one of the unmodified molecule" in what_it_means([lost])
    assert "docs/studies.md" in what_it_means([inside]) and "docs" not in what_it_means([end])


def test_the_guide_s_way_to_keep_a_phosphate_is_not_refused() -> None:
    """What setup asks of a phosphoserine is answered by the Config printed."""
    import re

    import yaml

    from fastmdxplora.config import validate_config

    guide = (Path(__file__).parents[1] / "docs" / "studies.md").read_text(encoding="utf-8")
    section = guide.split("## Modified residues")[1].split("\n## ")[0]
    config = yaml.safe_load(re.search(r"```yaml\n(.*?)```", section, re.S).group(1))
    validate_config(config, require_systems=True)
    # The refusal's own words name these two together.
    assert config["setup"]["replace_nonstandard_residues"] is False
    assert config["setup"]["keep_heterogens"] is True


def test_a_structure_that_is_not_there_says_nothing(tmp_path) -> None:
    assert modified_residues_left_out(tmp_path) == [] == modified_residues_left_out(None)
    assert left_out_said([]) == ""


@pytest.fixture
def study(tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr(left_out, "_SAID_OF", set())
    setup = tmp_path / "study" / "setup"
    _found(setup, GIVEN, [("LEU", 1, 0), ("ASP", 3, 2), ("GLU", 4, 3)])
    (setup / "setup_parameters.json").write_text("{}", encoding="utf-8")
    for name in ("system.xml", "state.xml"):
        (setup / name).write_text("x", encoding="utf-8")
    _pdb(setup / "topology.pdb", [("LEU", 1), ("ASP", 3), ("GLU", 4)])
    return tmp_path / "study"


def test_it_is_warned_once_and_said_in_the_methods(study, caplog, monkeypatch) -> None:
    from fastmdxplora.report.methods import _left_out_said

    monkeypatch.setattr(logging.getLogger("fastmdxplora"), "propagate", True)
    with caplog.at_level(logging.WARNING):
        left_out.warn_of_what_was_left_out(study)
        left_out.warn_of_what_was_left_out(study)
        # An extension's piece, which simulates the study's own system.
        piece = study / "segment-001"
        piece.mkdir()
        (piece / "resolved_config.yml").write_text(
            f"simulation:\n  setup_from: {study}\n", encoding="utf-8")
        assert left_out.left_out_of(piece)
        left_out.warn_of_what_was_left_out(piece)
    said = [one.getMessage() for one in caplog.records if "SEP A:2" in one.getMessage()]
    assert len(said) == 1 and "prepare the structure again" in said[0]
    assert "is not in the system simulated" in _left_out_said(study)


def test_a_study_of_several_runs_is_told_once(study, tmp_path, caplog, monkeypatch) -> None:
    monkeypatch.setattr(logging.getLogger("fastmdxplora"), "propagate", True)
    sound = tmp_path / "sound"
    _found(sound / "setup", GIVEN, [("LEU", 1), ("SER", 2), ("ASP", 3), ("GLU", 4)])
    (sound / "setup" / "setup_parameters.json").write_text("{}", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        left_out.warn_of_what_was_left_out(tmp_path, runs=[study, study])
        left_out.warn_of_what_was_left_out(tmp_path / "other", runs=[study, sound])
    first, second = [one.getMessage() for one in caplog.records if "SEP" in one.getMessage()]
    assert first.startswith("The modified residue SEP A:2")
    assert second.startswith("study: The modified residue SEP A:2")


@pytest.mark.parametrize("phase, warned", [
    ("setup", False), ("simulation", True), ("analysis", True), ("report", True)])
def test_every_phase_after_setup_warns(study, monkeypatch, phase, warned) -> None:
    from fastmdxplora import FastMDXplora

    seen: list[Path] = []
    monkeypatch.setattr(left_out, "warn_of_what_was_left_out", lambda run: seen.append(Path(run)))
    monkeypatch.setattr(FastMDXplora, "_resolve_phase_runner",
                        staticmethod(lambda name: lambda **kwargs: []))
    FastMDXplora(system="1L2Y", output_dir=str(study))._run_phase(phase, {})
    assert seen == ([study] if warned else [])


def test_an_extension_warns_before_it_simulates(study, monkeypatch) -> None:
    from fastmdxplora.simulation import resume

    seen: list[Path] = []
    monkeypatch.setattr(left_out, "warn_of_what_was_left_out", lambda run: seen.append(Path(run)))
    monkeypatch.setattr(resume, "_a_segment_gone", lambda root: None)
    monkeypatch.setattr(resume, "_runs_what_is_refused", lambda *a, **k: None)
    monkeypatch.setattr(resume, "_prepared_for_more", lambda root: (str(root), None))
    assert resume._before_extending(study)[1] is None
    assert seen == [study]
