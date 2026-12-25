"""A study saved as `runs/<name>`, the layout `docs/first_study.md` teaches,
is a study of its own.

Its parent's name alone made the GUI read it as a run of a study of several:
it asked for that study's records, which are outside the folder opened, and
the Overview opened with "a link to a file outside the study" of a folder
that holds no link.
"""

from __future__ import annotations

import json
import urllib.request

import pytest

from tests.test_the_workspace_says_its_studies import _study

ASKED = ("/api/app-state", "/api/status", "/api/overview", "/api/stopping", "/api/methods",
         "/api/report", "/api/timeline", "/api/runs-compared", "/api/analysis-overview")


@pytest.fixture
def answers(monkeypatch):
    from fastmdxplora.gui.server import start_dashboard_session

    def of(study):
        session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
        try:
            out = {}
            for path in ASKED:
                with urllib.request.urlopen(session.url.rstrip("/") + path) as answer:
                    out[path] = json.load(answer)
            return out
        finally:
            session.stop()
    return of


def _not_read(answer) -> list[str]:
    found = []
    if isinstance(answer, dict):
        for key, value in answer.items():
            if key in ("not_read", "unavailable") and value:
                found.append(f"{key}: {value}")
            found += _not_read(value)
    elif isinstance(answer, list):
        for value in answer:
            found += _not_read(value)
    return found


def test_it_is_opened_as_any_other_study_is(tmp_path, monkeypatch, answers) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    _study(tmp_path / "lab" / "runs" / "other")
    here = answers(_study(tmp_path / "lab" / "runs" / "trpcage"))
    assert {path: _not_read(answer) for path, answer in here.items()} == {path: [] for path in ASKED}
    assert here["/api/app-state"]["run_of"] is None


def test_a_real_link_is_still_said(tmp_path, monkeypatch, answers) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    study = _study(tmp_path / "lab" / "runs" / "trpcage")
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"runs": [{"run_id": "trpcage"}]}), encoding="utf-8")
    # A record of runs beside it, linked out of the folder.
    (tmp_path / "lab" / "batch_manifest.json").symlink_to(outside)
    here = answers(study)
    assert _not_read(here["/api/app-state"]), here["/api/app-state"]
    (tmp_path / "lab" / "batch_manifest.json").unlink()
    # And one of its own.
    (tmp_path / "rule.json").write_text("{}", encoding="utf-8")
    (study / "stopping.json").symlink_to(tmp_path / "rule.json")
    assert any("stopping.json" in said for said in _not_read(answers(study)["/api/stopping"]))


def test_no_rule_is_read_of_another_study_in_the_folder_above(tmp_path) -> None:
    """A rule recorded two folders up is of another study."""
    from fastmdxplora.gui import stopping_view

    study = _study(tmp_path / "lab" / "runs" / "trpcage")
    (tmp_path / "lab" / "stopping.json").write_text(json.dumps(
        {"targets": [], "runs": ["another"]}), encoding="utf-8")
    assert stopping_view._record_of(study) is None
    (tmp_path / "lab" / "stopping.json").write_text(json.dumps(
        {"targets": [], "runs": ["trpcage"]}), encoding="utf-8")
    assert stopping_view._record_of(study)["where"] == tmp_path / "lab"


def test_nor_through_a_linked_folder_or_beside_a_record_that_holds_no_list(tmp_path) -> None:
    from fastmdxplora.batch.explorer import campaign_of

    study = _study(tmp_path / "real" / "lab" / "runs" / "trpcage")
    (tmp_path / "link").symlink_to(tmp_path / "real", target_is_directory=True)
    through = tmp_path / "link" / "lab" / "runs" / "trpcage"
    record = study.parent.parent / "stopping.json"
    assert campaign_of(through) is None
    record.write_text(json.dumps({"runs": 7}), encoding="utf-8")
    assert campaign_of(through) is None and campaign_of(study) is None
    record.write_text(json.dumps({"runs": ["trpcage"]}), encoding="utf-8")
    assert campaign_of(through) == through.parent.parent


def test_it_is_listed_among_all_studies_and_found_by_its_key(tmp_path) -> None:
    """Saved where the page teaches, it was not on All studies."""
    from fastmdxplora.gui.workspace import studies_in, study_key, study_keyed

    study = _study(tmp_path / "lab" / "runs" / "trpcage")
    _study(tmp_path / "lab" / "alone")
    listed = {card["name"]: card for card in studies_in(tmp_path / "lab")["studies"]}
    assert set(listed) == {"alone", "trpcage"}
    assert not listed["trpcage"].get("not_read")
    assert study_keyed(study_key(study), [], [tmp_path / "lab"]) == study.resolve()


def test_a_run_only_the_record_of_rounds_names_is_a_run(tmp_path) -> None:
    """It was read as a study of its own, and said "Completed" while its
    study extended the run before it."""
    from fastmdxplora.batch.explorer import campaign_of

    study = tmp_path / "study"
    (study / "runs" / "b").mkdir(parents=True)
    (study / "batch_manifest.json").write_text('{"runs": [{"run_id": "a"}]}', encoding="utf-8")
    assert campaign_of(study / "runs" / "b") is None
    (study / "stopping.json").write_text('{"runs": ["a", "b"]}', encoding="utf-8")
    assert campaign_of(study / "runs" / "b") == study
