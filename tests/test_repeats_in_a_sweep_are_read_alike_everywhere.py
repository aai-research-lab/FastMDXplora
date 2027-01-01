"""A sweep of a setting and of seeds has several runs at each value. The
written comparison reads them together; the table of runs, the Compare page
and the Agent set one run against another on their own errors, and called a
difference resolved that the comparison said was none."""

from __future__ import annotations

import json
import urllib.parse

import numpy as np
import pytest

from tests.test_one_compare import _browse, _mean_of
from tests.test_the_overview_of_a_study_of_runs import _a_study_of_runs

TEMPERATURE, SEED = "simulation.temperature_K", "simulation.random_seed"


def _sweep(where, rg: dict[float, list]):
    """A finished study of len(rg) temperatures, each with a run for each mean
    of its radius of gyration (None: not determined), own errors of 0.001."""
    order = [(value, seed, mean) for value, means in rg.items()
             for seed, mean in enumerate(means, 1)]
    study = _a_study_of_runs(where, SEED, list(range(1, len(order) + 1)))
    path = study / "batch_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["sweep"] = {TEMPERATURE: list(rg), SEED: [1, 2, 3]}
    runs = []
    for (value, seed, mean), planned, run in zip(order, manifest["planned"], manifest["runs"]):
        planned["sweep_values"] = run["sweep_values"] = {TEMPERATURE: value, SEED: seed}
        folder = study / "runs" / run["run_id"]
        runs.append(folder)
        (folder / "analysis" / "rmsd" / "options.json").unlink()
        _mean_of(folder, "rg", 1.2 if mean is None else mean, 0.001)
        if mean is None:
            options = folder / "analysis" / "rg" / "options.json"
            record = json.loads(options.read_text(encoding="utf-8"))
            record["findings"]["mean"].update(
                standard_error=None, not_a_measurement="too few independent samples")
            options.write_text(json.dumps(record), encoding="utf-8")
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return study, runs


def _swept(study, entries: list[str], swept: list[dict]) -> None:
    """The runs given other entries of the study and other swept values."""
    path = study / "batch_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for i, (entry, values) in enumerate(zip(entries, swept)):
        old = manifest["runs"][i]["run_id"]
        new = "__".join([entry, *(f"{axis.split('.')[-1]}-{value}" for axis, value
                                  in values.items())])
        (study / "runs" / old).rename(study / "runs" / new)
        for run in (manifest["planned"][i], manifest["runs"][i]):
            run.update(run_id=new, sweep_values=values)
        manifest["runs"][i]["output_dir"] = str(study / "runs" / new)
    manifest["sweep"] = {axis: sorted({v[axis] for v in swept}) for axis in swept[0]}
    path.write_text(json.dumps(manifest), encoding="utf-8")


def _read(study, first, second):
    """What each says of the radius of gyration: the table, the comparison's
    sentence, Compare's row, and the Agent's line."""
    from fastmdxplora.batch.compare import build_comparison_report
    from fastmdxplora.gui.compare_view import compared
    from fastmdxplora.gui.runs_compared import runs_compared
    from fastmdxplora.workspace_studies import compared as for_the_agent

    [table] = [m for m in runs_compared(study)["measures"] if m["analysis"] == "rg"]
    report = (build_comparison_report(study) / "comparison_report.md").read_text(encoding="utf-8")
    [sentence] = [line for line in report.splitlines() if line.startswith("From `temperature_K`")
                  and "gyration" in line]
    page = compared(first, second)
    [row] = [m for m in page["measures"] if m["analysis"] == "rg"]
    text, ok = for_the_agent(first, second)
    assert ok
    [line] = [part for part in text.splitlines() if part.startswith("  Radius of gyration:")]
    return table, sentence, page, row, line, text


SAME = {300: [1.200, 1.230, 1.260], 340: [1.262, 1.231, 1.202]}
MOVED = {300: [1.200, 1.210, 1.220], 340: [1.320, 1.330, 1.340]}


def test_two_equal_sets_are_not_told_apart_anywhere(tmp_path) -> None:
    """The first of each: 1.200 and 1.262, 44 times their own errors."""
    study, runs = _sweep(tmp_path, SAME)
    table, sentence, page, row, line, text = _read(study, runs[0], runs[3])
    assert "do not tell the two ends apart" in sentence
    assert not any((cell.get("versus") or {}).get("resolved") for cell in table["cells"])
    assert table["said"] == (
        "The runs at one setting are repeats of one measurement and are read together. No "
        "setting's mean differs from that of the 3 runs at temperature 300 K by more than 2 times "
        "their combined error.")
    assert row["versus"]["resolved"] is False and row["versus"]["error_of"] == "replicas"
    assert page["among_repeats"].startswith(
        "These two are at different settings of a sweep that has several runs of one, differing "
        "only by random seed (3 runs read at each).")
    assert line.endswith(", not resolved (against the spread of the repeated runs' means)")
    assert page["among_repeats"] in text


def test_a_real_change_is_resolved_everywhere(tmp_path) -> None:
    study, runs = _sweep(tmp_path, MOVED)
    table, sentence, _page, row, line, _text = _read(study, runs[0], runs[3])
    assert "more than twice its error" in sentence
    marks = [(cell.get("versus") or {}).get("resolved") for cell in table["cells"]]
    assert marks == [None] * 3 + [True] * 3
    assert table["reference_runs"] == [run.name for run in runs[:3]]
    assert "The other setting's mean differs from that of the 3 runs at" in table["said"]
    assert {round(cell["versus"]["difference"], 6) for cell in table["cells"][3:]} == {0.12}
    assert row["versus"]["resolved"] is True and ", resolved (against" in line


def test_a_mean_not_determined_leaves_its_setting_unjudged_everywhere(tmp_path) -> None:
    study, runs = _sweep(tmp_path, {300: MOVED[300], 340: [1.320, 1.330, None]})
    table, sentence, page, row, line, _text = _read(study, runs[0], runs[3])
    assert "1 of the 6 runs did not determine its mean, so the change is not judged" in sentence
    assert not any(cell.get("versus") for cell in table["cells"])
    assert "Only the 3 runs at temperature 300 K all determined their mean" in table["said"]
    assert table["said"].endswith("so nothing is compared. 1 not determined, and not compared.")
    assert row["versus"]["resolved"] is None and row["versus"]["error"] is None
    why = "1 of the 3 runs at temperature 340 K has no determined mean"
    assert row["versus"]["why"] == why
    assert line.endswith("; the difference is not assessed: " + why)


def test_two_repeats_at_one_setting_are_repeats(tmp_path) -> None:
    study, runs = _sweep(tmp_path, SAME)
    _table, _sentence, page, row, line, text = _read(study, runs[0], runs[2])
    assert page["replicas"]["runs"] == 3 and page["replicas"]["in_a_sweep"]
    # The three at 300 K, not all six.
    assert row["versus"]["errors"] == pytest.approx([np.std(SAME[300], ddof=1)] * 2)
    assert row["versus"]["resolved"] is False and ", not resolved (against" in line
    assert "two of 3 runs that differ only by random seed: repeats of one measurement." in text


def test_two_repeats_alone_at_their_setting_are_not_said_to_differ(tmp_path) -> None:
    study, runs = _sweep(tmp_path, {300: [1.20, 1.26], 340: [1.21, 1.25]})
    _table, _sentence, page, row, line, _text = _read(study, runs[0], runs[1])
    assert row["versus"]["error_of"] == "alone" and row["versus"]["resolved"] is None
    assert "two repeats of one measurement, not said to differ: their spread is 42 times" in line


def test_a_run_that_did_not_finish_is_said_to_keep_its_own_error(tmp_path) -> None:
    study, runs = _sweep(tmp_path, SAME)
    path = study / "batch_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["runs"][3]["status"] = "failed"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    _table, _sentence, page, row, _line, _text = _read(study, runs[0], runs[3])
    assert "error_of" not in row["versus"]
    assert "One of the two did not finish" in page["among_repeats"]


def test_two_entries_of_one_structure_are_not_repeats(tmp_path) -> None:
    """Prepared two ways, each has the structure's name in the manifest."""
    study, _runs = _sweep(tmp_path, {300: [1.20, 1.21, 1.50, 1.51], 340: [1.30, 1.31, 1.60, 1.61]})
    _swept(study, ["wild", "wild", "acid", "acid"] * 2,
           [{TEMPERATURE: t, SEED: s} for t in (300, 340) for s in (1, 2, 1, 2)])
    from fastmdxplora.gui.compare_view import compared
    from fastmdxplora.gui.runs_compared import runs_compared

    [table] = [m for m in runs_compared(study)["measures"] if m["analysis"] == "rg"]
    assert table["reference_said"] == "the 2 runs at wild, temperature 300 K"
    assert table["said"].startswith("The runs at one setting") and (
        "The means at 3 of the 3 other settings differ from that of the 2 runs" in table["said"])
    folder = study / "runs"
    for first, second, resolved in (
            ("wild__temperature_K-300__random_seed-1", "wild__temperature_K-340__random_seed-1", True),
            ("wild__temperature_K-300__random_seed-1", "acid__temperature_K-300__random_seed-1", True),
            ("wild__temperature_K-300__random_seed-1", "wild__temperature_K-300__random_seed-2", None)):
        page = compared(folder / first, folder / second)
        [row] = [m for m in page["measures"] if m["analysis"] == "rg"]
        assert row["versus"]["resolved"] is resolved, (first, second)
    assert "different systems of a study" in compared(
        folder / "wild__temperature_K-300__random_seed-1",
        folder / "acid__temperature_K-300__random_seed-1")["among_repeats"]


def test_two_entries_swept_over_seeds_alone_are_not_four_replicas(tmp_path) -> None:
    from fastmdxplora.batch.aggregate import finished_members

    study, _runs = _sweep(tmp_path, {300: [1.20, 1.21, 1.50, 1.51]})
    _swept(study, ["wild", "wild", "acid", "acid"], [{SEED: s} for s in (1, 2, 1, 2)])
    _members, replicas, why = finished_members(study)
    assert not replicas and why.startswith("the members cover 2 different systems")
    from fastmdxplora.gui.runs_compared import runs_compared
    from fastmdxplora.gui.workspace import card_of

    page = runs_compared(study)
    [table] = [m for m in page["measures"] if m["analysis"] == "rg"]
    assert not page["replicas"] and "ensemble" not in table
    assert "The other setting's mean differs from that of the 2 runs at wild" in table["said"]
    assert "replicas" not in card_of(study)["kind"]
    path = study / "batch_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["runs"] = manifest["runs"][:2]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert not finished_members(study)[1], "the other entry's runs are planned"


def test_a_run_without_the_analysis_is_left_out_everywhere(tmp_path) -> None:
    import shutil

    study, runs = _sweep(tmp_path, MOVED)
    shutil.rmtree(runs[1] / "analysis" / "rg")
    table, sentence, _page, row, line, _text = _read(study, runs[0], runs[3])
    assert "of the runs at each (2 and 3)" in sentence and "more than twice" in sentence
    assert table["cells"][3]["versus"]["resolved"] and row["versus"]["resolved"]
    assert ", resolved" in line


@pytest.mark.parametrize("seeds_alone", [False, True])
def test_runs_extended_in_rounds_are_read_as_far_as_they_go(tmp_path, monkeypatch,
                                                            seeds_alone) -> None:
    """No result is in the manifest until the rounds end."""
    from fastmdxplora.gui import exploration
    from fastmdxplora.gui.compare_view import compared

    study, runs = _sweep(tmp_path, {300: SAME[300]} if seeds_alone else SAME)
    path = study / "batch_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**manifest, "runs": [], "sweep": (
        {SEED: [1, 2, 3]} if seeds_alone else manifest["sweep"])}), encoding="utf-8")
    real = exploration.runs_of_a_study
    monkeypatch.setattr(exploration, "runs_of_a_study", lambda root: [
        {**run, "state": "running", "so_far": True} for run in real(root) or []] or None)
    page = compared(runs[0], runs[2] if seeds_alone else runs[3])
    [row] = [m for m in page["measures"] if m["analysis"] == "rg"]
    assert row["versus"]["resolved"] is False and row["versus"]["error_of"] == "replicas"
    assert "did not finish" not in json.dumps(page)


def test_the_trend_figure_s_bars_are_the_table_s(tmp_path, monkeypatch) -> None:
    """A run alone at its value: its bar is the others' spread, not its own error."""
    from fastmdxplora.batch import compare

    seen = []
    real = compare._at_each_value

    def noted(points, among=None):
        found = real(points, among)
        seen.append([at.error for at in found])
        return found

    monkeypatch.setattr(compare, "_at_each_value", noted)
    pressure = "simulation.pressure_bar"
    study, _runs = _sweep(tmp_path, {300: [1.20, 1.00, 1.40], 340: [1.250, 1.02, 1.42]})
    _swept(study, ["s"] * 6, [{TEMPERATURE: t, pressure: p, SEED: s} for t, p, s in (
        (300, 1, 1), (300, 1000, 1), (300, 1000, 2), (340, 1, 1), (340, 1000, 1),
        (340, 1000, 2))])
    compare.build_comparison_report(study)
    # Those of the radius of gyration: no other mean is recorded.
    seen = [errors for errors in seen if None not in errors]
    assert len(seen) > 3 and all(error > 0.1 for errors in seen for error in errors), seen


def test_a_run_alone_takes_one_spread_in_a_sweep_of_two_settings(tmp_path) -> None:
    """The comparison took that of its pressure's runs, the pages every run's."""
    pressure = "simulation.pressure_bar"
    study, runs = _sweep(tmp_path, {300: [1.20, 1.00, 1.40], 340: [1.250, 1.251, 1.02, 1.42]})
    _swept(study, ["s"] * 7, [{TEMPERATURE: t, pressure: p, SEED: s} for t, p, s in (
        (300, 1, 1), (300, 1000, 1), (300, 1000, 2), (340, 1, 1), (340, 1, 2),
        (340, 1000, 1), (340, 1000, 2))])
    names = [f"s__temperature_K-{t}__pressure_bar-1__random_seed-1" for t in (300, 340)]
    from fastmdxplora.batch.compare import build_comparison_report
    from fastmdxplora.gui.compare_view import compared
    from fastmdxplora.gui.runs_compared import runs_compared

    text = (build_comparison_report(study) / "comparison_report.md").read_text(encoding="utf-8")
    [sentence] = [line for line in text.splitlines()
                  if line.startswith("**pressure_bar=1.**") and "gyration" in line]
    assert "do not tell the two ends apart" in sentence
    [table] = [m for m in runs_compared(study)["measures"] if m["analysis"] == "rg"]
    assert not any((c.get("versus") or {}).get("resolved") for c in table["cells"])
    page = compared(*(study / "runs" / name for name in names))
    [row] = [m for m in page["measures"] if m["analysis"] == "rg"]
    assert row["versus"]["resolved"] is False


def test_the_runs_own_errors_are_used_where_they_are_larger(tmp_path) -> None:
    study, runs = _sweep(tmp_path, {300: [1.200, 1.201], 340: [1.230, 1.231]})
    for run, mean in zip(runs, (1.200, 1.201, 1.230, 1.231)):
        _mean_of(run, "rg", mean, 0.02)
    table, sentence, _page, row, line, _text = _read(study, runs[0], runs[2])
    assert "do not tell the two ends apart" in sentence
    assert table["cells"][2]["versus"]["error"] == pytest.approx(0.02)
    assert row["versus"]["errors"] == pytest.approx([0.02, 0.02])
    assert row["versus"]["error_of"] == "own" and "own errors, larger than" in line


def test_repeats_beside_one_not_determined_are_not_judged(tmp_path) -> None:
    study, runs = _sweep(tmp_path, {300: [1.200, None, 1.260], 340: SAME[340]})
    _table, _sentence, _page, row, line, _text = _read(study, runs[0], runs[2])
    assert row["versus"]["error_of"] == "unjudged"
    assert line.endswith("not assessed: 1 of the 3 runs at this setting has no determined mean")


def test_a_finished_run_with_no_mean_leaves_its_setting_unjudged(tmp_path) -> None:
    study, runs = _sweep(tmp_path, {300: MOVED[300], 340: MOVED[340], 360: MOVED[340]})
    options = runs[4] / "analysis" / "rg" / "options.json"
    options.write_text(json.dumps({"analysis": "rg", "options": {}}), encoding="utf-8")
    table, _sentence, _page, row, _line, _text = _read(study, runs[0], runs[3])
    assert row["versus"]["error_of"] == "unjudged"
    marks = [(cell.get("versus") or {}).get("resolved") for cell in table["cells"]]
    assert marks == [None] * 6 + [True] * 3
    assert "At 1 setting a run did not determine its mean, so it is not compared." in table["said"]


def test_a_sweep_of_one_run_each_is_read_as_before(tmp_path) -> None:
    study, runs = _sweep(tmp_path, {300: [1.200], 320: [1.201], 340: [1.262]})
    table, _sentence, page, row, _line, _text = _read(study, runs[0], runs[2])
    assert table["said"].startswith("1 of 2 differ from temperature 300 K")
    assert "among_repeats" not in page and "error_of" not in row["versus"]
    assert row["versus"]["error"] == pytest.approx(0.001 * 2 ** 0.5)


def test_the_table_gives_each_setting_the_comparison_s_error() -> None:
    from fastmdxplora.batch.compare import _at_each_value
    from fastmdxplora.gui.runs_compared import _set_against_the_first

    rng = np.random.default_rng(5)
    for _ in range(300):
        counts = rng.integers(1, 5, size=int(rng.integers(2, 5)))
        points, settings, cells = [], [], []
        for x, n in enumerate(counts):
            settings.append({"said": str(x), "system": "s", "runs": []})
            for _k in range(n):
                run, mean, own = str(len(cells)), float(rng.normal()), float(rng.uniform(0.1, 1.5))
                settings[-1]["runs"].append(run)
                cells.append({"run_id": run, "mean": mean, "error": own})
                points.append((float(x), mean, own, False))
        pooled = _at_each_value(points)
        _set_against_the_first(cells, settings)
        for at, one in list(zip(pooled, settings))[1:]:
            versus = next(c for c in cells if c["run_id"] == one["runs"][0])["versus"]
            assert versus["difference"] == pytest.approx(at.mean - pooled[0].mean)
            assert versus["error"] == pytest.approx(np.hypot(at.error, pooled[0].error))


def test_the_pages_say_so(tmp_path) -> None:
    study, runs = _sweep(tmp_path, {**MOVED, 360: [1.32, 1.33, None]})

    def look(page, url):
        page.goto(url + "#analysis", wait_until="domcontentloaded")
        page.wait_for_selector("#runs-compared-table .is-reference", state="attached")
        table = page.evaluate("""() => ({
            marks: [...document.querySelectorAll('#runs-compared-table tbody tr')].map((row) =>
                [...row.querySelectorAll('.runs-compared-mark')].map((n) => n.textContent).join()),
            title: document.querySelector('#runs-compared-table .is-resolved .runs-compared-mark')
                .title})""")
        said = {}
        for name, other in (("moved", runs[3]), ("unjudged", runs[6])):
            page.goto("about:blank")
            page.goto(url + "#compare/" + "|".join(
                urllib.parse.quote(str(run), safe="") for run in (runs[0], other)),
                wait_until="domcontentloaded")
            page.wait_for_selector('.page[data-page="compare"][data-compared="yes"]')
            said[name] = page.evaluate("""() => [
                document.querySelector('.compare-means-table tr[data-analysis="rg"]').innerText,
                document.querySelector('.compare-replicas').textContent]""")
        return table, said

    table, said = _browse(study, look)
    assert table["marks"] == ["reference"] * 3 + ["differs"] * 3 + [""] * 3
    assert table["title"].startswith("The mean of the 3 runs at this setting differs from that of "
                                     "the 3 runs at temperature 300 K by +0.120")
    assert ", resolved (replicas' spread)" in said["moved"][0]
    assert ", not judged: 1 of the 3 runs at temperature 360 K" in said["unjudged"][0]
    assert said["moved"][1].startswith("These two are at different settings of a sweep")


@pytest.mark.parametrize("means, said", [
    ({300: [1.2], 340: [None]}, "no standard error was recorded at 340 to judge the change by."),
    ({300: [None], 340: [1.2]}, "no standard error was recorded at 300 to judge the change by."),
    ({300: [None], 340: [None]}, "no standard error was recorded to judge the change by.")])
def test_the_end_without_an_error_is_named(tmp_path, means, said) -> None:
    from fastmdxplora.batch.compare import build_comparison_report

    study, _runs = _sweep(tmp_path, means)
    text = (build_comparison_report(study) / "comparison_report.md").read_text(encoding="utf-8")
    [line] = [one for one in text.splitlines()
              if one.startswith("From `temperature_K`") and "gyration" in one]
    assert line.endswith(said), line
