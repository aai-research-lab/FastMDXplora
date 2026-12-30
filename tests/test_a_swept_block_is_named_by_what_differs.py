"""Runs of a study that swept whole blocks are named, in the comparison's
legends and table, by what differs between the blocks."""

from __future__ import annotations

from fastmdxplora.batch.compare import _blocks_said_shortly, _run_label, _swept_said

TORSION = {"collective_variable": "phi", "selection": "resid 1", "sigma": 0.35}
AXIS = "simulation.metadynamics"


def _named(*blocks, axis=AXIS, **others):
    runs = [{"run_id": f"s__{i}", "sweep_values": {axis: block, **others}}
            for i, block in enumerate(blocks)]
    _blocks_said_shortly(runs)
    return runs


def test_a_legend_holds_what_differs_and_not_the_block() -> None:
    runs = _named({**TORSION, "height_kjmol": 1.0}, {**TORSION, "height_kjmol": 2.0})
    assert [_run_label(run, AXIS) for run in runs] == ["height_kjmol=1.0", "height_kjmol=2.0"]
    assert _swept_said(runs[1], AXIS) == "height_kjmol=2.0"


def test_a_setting_no_run_used_is_marked() -> None:
    """2.6.1 accepted `height`, and both ran at `height_kjmol` 1.2."""
    runs = _named({**TORSION, "height": 2.0}, {**TORSION, "height": 3.0})
    assert [_run_label(run, AXIS) for run in runs] == [
        "height=2.0 (not used)", "height=3.0 (not used)"]


def test_one_given_in_some_runs_alone() -> None:
    runs = _named({**TORSION, "height_kjmol": 1.0}, TORSION)
    assert _run_label(runs[1], AXIS) == "height_kjmol not set"


def test_a_plain_value_and_a_second_axis_are_named_as_before() -> None:
    runs = _named({**TORSION, "sigma": 0.2}, TORSION, **{"simulation.temperature_K": 310})
    assert _run_label(runs[0], None) == "sigma=0.2, temperature_K=310"
    plain = [{"run_id": "a", "sweep_values": {"simulation.temperature_K": 300}},
             {"run_id": "b", "sweep_values": None}]
    _blocks_said_shortly(plain)
    assert _run_label(plain[0], "simulation.temperature_K") == "temperature_K=300"
    assert _run_label(plain[1], None) == "b"


def test_a_block_that_is_no_bias_is_not_asked_of_a_method() -> None:
    runs = _named({"A:35": "ASH"}, {"A:35": "ASP"}, axis="setup.residue_states")
    assert [_run_label(run, "setup.residue_states") for run in runs] == ["A:35=ASH", "A:35=ASP"]


def test_a_biased_run_beside_an_unbiased_one_is_named_whole() -> None:
    runs = _named(None, TORSION)
    assert _run_label(runs[0], AXIS) == "metadynamics=None"
    assert "'sigma': 0.35" in _run_label(runs[1], AXIS)


def test_blocks_that_are_the_same_leave_the_name_to_what_differs() -> None:
    runs = _named(TORSION, TORSION, **{"simulation.temperature_K": 310})
    assert _run_label(runs[0], None) == "temperature_K=310"
    assert _run_label(_named(TORSION, TORSION)[1], None) == "s__1"


def test_a_pair_is_named_by_the_setting_of_the_one_that_differs() -> None:
    def pair(sigma, height):
        return {"variables": [{**TORSION, "height_kjmol": 1.0},
                              {**TORSION, "collective_variable": "psi", "sigma": sigma,
                               "height": height}]}

    runs = _named(pair(0.2, 2.0), pair(0.3, 2.0))
    assert [_run_label(run, AXIS) for run in runs] == [
        "variables[1].sigma=0.2", "variables[1].sigma=0.3"]
    runs = _named(pair(0.2, 2.0), pair(0.2, 3.0))
    assert _run_label(runs[1], AXIS) == "variables[1].height=3.0 (not used)"


def test_a_wall_is_named_by_its_place() -> None:
    runs = _named({**TORSION, "walls": {"upper": 2.0}}, {**TORSION, "walls": {"upper": 2.5}},
                  TORSION)
    assert [_run_label(run, AXIS) for run in runs] == [
        "walls.upper=2.0", "walls.upper=2.5", "walls.upper not set"]


def test_blocks_that_differ_in_all_they_hold_are_named_by_the_first_of_it() -> None:
    other = {"collective_variable": "distance", "selection_a": "resid 1",
             "selection_b": "resid 5", "sigma": 0.05, "height_kjmol": 2.0}
    runs = _named(TORSION, other)
    assert _run_label(runs[0], AXIS) == (
        "collective_variable=phi, selection=resid 1, sigma=0.35 and 3 more")
    # Each block twice, beside a second swept setting.
    runs = _named(TORSION, other, TORSION, other)
    assert _run_label(runs[2], AXIS).endswith("and 3 more")
    # Not where the first of it does not tell them apart.
    runs = _named(TORSION, other, {**other, "height_kjmol": 3.0})
    assert _run_label(runs[2], AXIS).endswith("height_kjmol=3.0")
