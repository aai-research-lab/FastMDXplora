"""A stopping rule is refused with all it lacks at once, and where nothing
would measure what it judges.

Design & Review, 12-24, row 11: a rule took four runs to write, `measures`,
then `max_duration_ns`, then replicas, and the first message's example was
refused as it stood.
"""

import pytest
import yaml

from fastmdxplora.refusals import StudyError
from fastmdxplora.simulation.stopping import check_study


def _study(rule, **more):
    return {"systems": [{"system": "1UBQ"}], "simulation": {"stop_when": rule, **more}}


def _merged(study, example):
    return {**study, **example, "simulation": {**study["simulation"], **example["simulation"]}}


@pytest.mark.parametrize("rule, more", [
    ({"max_rounds": 3}, {}),
    ({"measures": [{"analysis": "rg", "relative_error": 0.05}]}, {}),
    ({"max_duration_ns": 50}, {}),
    ({"max_rounds": 3, "independent_starts": "not_required"}, {}),
    ({"max_rounds": 3}, {"duration_ns": 300}),
])
def test_all_it_lacks_is_said_at_once_and_the_example_is_accepted(rule, more) -> None:
    study = _study(rule, **more)
    with pytest.raises(StudyError) as raised:
        check_study(study)
    said = str(raised.value)
    assert ("`measures`" in said) is ("measures" not in rule)
    assert ("`max_duration_ns`" in said) is ("max_duration_ns" not in rule)
    assert ("simulation.random_seed" in said) is ("independent_starts" not in rule)

    example = yaml.safe_load(said.split("For example:", 1)[1])
    if "independent_starts" in rule:
        example["simulation"]["stop_when"]["independent_starts"] = rule["independent_starts"]
    assert check_study(_merged(study, example))
    for key in set(rule) & {"measures", "max_duration_ns"}:
        assert example["simulation"]["stop_when"][key] == rule[key]


def _example_of(study):
    with pytest.raises(StudyError) as raised:
        check_study(study)
    said = str(raised.value)
    example, _, more = said.split("For example:", 1)[1].partition("\nThis study has more")
    return said, yaml.safe_load(example), more


@pytest.mark.parametrize("measures, first", [
    ("rmsd", {"analysis": "rmsd", "standard_error": 0.01}),
    (["rmsd"], {"analysis": "rmsd", "standard_error": 0.01}),
    (["sasa", {"analysis": "rg", "standard_error": 0.02}],
     {"analysis": "sasa", "relative_error": 0.05})])
@pytest.mark.parametrize("rest", [{}, {"max_duration_ns": 50,
                                       "independent_starts": "not_required"}])
def test_an_analysis_named_alone_is_written_out(measures, first, rest) -> None:
    study = _study({"measures": measures, **rest})
    said, example, more = _example_of(study)
    assert "how well each analysis must be known, not its name alone" in said and not more
    assert example["simulation"]["stop_when"]["measures"][0] == first
    merged = _merged(study, example)
    merged["simulation"]["stop_when"] = {**rest, **merged["simulation"]["stop_when"]}
    assert check_study(merged)


def test_an_empty_rule_is_refused_and_one_not_given_is_not() -> None:
    assert check_study(_study(None)) is None
    said, example, more = _example_of(_study({}))
    assert not more and check_study(_merged(_study({}), example))
    assert check_study(_study({}), carried_on=True) is None


@pytest.mark.parametrize("more, words", [
    ({"systems": [{"system": "1UBQ"}, {"system": "1L2Y"}]}, "judges the replicas of one"),
    ({"simulation": {"stop_when": {}, "umbrella": {
        "collective_variable": "distance", "selection_a": "resSeq 1", "selection_b": "resSeq 5",
        "centers": [0.5, 0.6], "force_constant": 1000.0}}}, "umbrella"),
    ({"simulation": {"stop_when": {}, "duration_ns": 0}}, "runs none"),
    ({"simulation": {"stop_when": {"max_duration_ns": 1}, "duration_ns": 2}}, "below the 2 ns"),
    ({"simulation": {"stop_when": {"measures": ["rmsdd"]}}}, "Did you mean rmsd"),
])
def test_what_else_stands_in_the_way_is_said_with_it(more, words) -> None:
    said, _example, more = _example_of({**_study({}), **more})
    assert words in more


@pytest.mark.parametrize("analysis, wanted", [
    ({"include": ["sasa"]}, "sasa"), ({"exclude": ["rmsd"]}, "rg")])
def test_the_example_judges_what_the_study_runs(analysis, wanted) -> None:
    study = {**_study({}), "analysis": analysis}
    _said, example, more = _example_of(study)
    assert example["simulation"]["stop_when"]["measures"][0]["analysis"] == wanted and not more
    assert check_study(_merged(study, example))


def test_one_part_left_out_has_its_own_words() -> None:
    with pytest.raises(StudyError, match="stops when replicas agree, and this study has none"):
        check_study(_study({"measures": [{"analysis": "rmsd", "standard_error": 0.01}],
                            "max_duration_ns": 50}))


@pytest.mark.parametrize("analysis", ["pair_distance", "coordination_number"])
@pytest.mark.parametrize("block, refused", [
    ({}, True), ({"exclude": ["sasa"]}, True), ({"include": ["LISTED", "rmsd"]}, False)])
def test_one_that_is_run_only_where_listed_has_to_be_listed(analysis, block, refused) -> None:
    study = _study({"measures": [{"analysis": analysis, "relative_error": 0.05}],
                    "max_duration_ns": 50, "independent_starts": "not_required"})
    study["analysis"] = {key: [analysis if one == "LISTED" else one for one in names]
                         for key, names in block.items()}
    if not refused:
        study["analysis"]["options"] = {analysis: {"selection_a": "resSeq 1", "selection_b":
                                                   "resSeq 5"}}
        assert check_study(study)
        if analysis == "pair_distance":
            del study["analysis"]["options"]
            with pytest.raises(StudyError, match="`selection_a` is required"):
                check_study(study)
        return
    with pytest.raises(StudyError, match="`analysis.include` lists it, and there is none"):
        check_study(study)


def test_the_run_with_no_list_is_named() -> None:
    study = _study({"measures": [{"analysis": "pair_distance", "relative_error": 0.05}],
                    "max_duration_ns": 50, "independent_starts": "not_required"})
    study["systems"] = [{"id": "a", "system": "1UBQ", "analysis": {"include": ["pair_distance"]}},
                        {"id": "b", "system": "1UBQ"}]
    with pytest.raises(StudyError, match="there is none for "):
        check_study(study)
