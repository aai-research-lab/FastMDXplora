"""A stopping rule over a misspelt analysis is refused as that.

`rmsdd` was refused as recording "no single mean to judge", which reads as
if it were an analysis, with nothing said of `rmsd`.
"""

from __future__ import annotations

import pytest

from fastmdxplora.refusals import refusal_of


def _refused(name: str, **analysis):
    from fastmdxplora.config.loader import ConfigError, validate_config

    with pytest.raises(ConfigError) as caught:
        validate_config({
            "systems": [{"system": "1L2Y"}],
            **({"analysis": analysis} if analysis else {}),
            "simulation": {"duration_ns": 1, "stop_when": {
                "measures": [{"analysis": name, "standard_error": 0.01}],
                "max_duration_ns": 5, "independent_starts": "not_required"}}},
            require_systems=True)
    return refusal_of(caught.value)


@pytest.mark.parametrize("name, meant", [
    ("rmsdd", "rmsd"), ("hbond", "hbonds"), ("RMSD", "rmsd"), ("zzz", None)])
def test_an_unknown_name_is_said_to_be_one(name, meant) -> None:
    refusal = _refused(name)
    assert refusal.code == "analysis.unknown"
    assert f"No analysis is called {name!r}" in refusal.message
    assert (f"Did you mean {meant}?" in refusal.message) if meant else (
        "Did you mean" not in refusal.message)
    assert refusal.details.get("suggestion") == meant


@pytest.mark.parametrize("name, near", [
    ("RMSF", "rmsf"), ("rmsff", "rmsf"), ("ligand_rmsff", "ligand_rmsf"),
    ("pl-hbonds", "pl_hbonds")])
def test_one_near_an_analysis_with_no_mean_is_not_sent_to_another(name, near) -> None:
    refusal = _refused(name)
    assert refusal.code == "analysis.unknown"
    assert f"The nearest is {near}, which records no single mean" in refusal.message
    assert refusal.details.get("suggestion") is None


@pytest.mark.parametrize("analysis, said", [
    ({"exclude": ["rmsd"]}, "analysis.exclude leaves out"),
    ({"include": ["rg"]}, "analysis.include does not run. Add it to `include` there")])
def test_one_the_study_does_not_run_is_refused(analysis, said) -> None:
    assert said in _refused("rmsd", **analysis).message


def test_a_system_that_runs_it_after_all_is_not_refused() -> None:
    from fastmdxplora.config.loader import validate_config

    validate_config({
        "systems": [{"system": "1L2Y", "analysis": {"exclude": ["rg"]}}],
        "analysis": {"exclude": ["rmsd"]},
        "simulation": {"duration_ns": 1, "stop_when": {
            "measures": [{"analysis": "rmsd", "standard_error": 0.01}],
            "max_duration_ns": 5, "independent_starts": "not_required"}}},
        require_systems=True)


def test_an_analysis_with_no_mean_is_still_said_to_have_none() -> None:
    refusal = _refused("rmsf")
    assert refusal.code == "config.option.not_permitted"
    assert "records no single mean" in refusal.message
