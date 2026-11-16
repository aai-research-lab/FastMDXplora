"""The report names each analysis's section as the GUI's pages name it.

Its headings were the folders' names, upper-cased when short and
title-cased when long: "RG", "Hbonds", "SS", "Qvalue", "Order_Parameters",
"End_To_End", "Moments_Of_Inertia", under pages and an outline that said
"Radius of gyration" and "Hydrogen bonds".
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_each_section_is_headed_by_the_pages_name(tmp_path: Path) -> None:
    from fastmdxplora.gui.report_dashboard import ANALYSIS_THEMES
    from fastmdxplora.report.document import _results_section

    plan = ["rmsd", "rg", "hbonds", "ss", "qvalue", "order_parameters", "end_to_end",
            "moments_of_inertia", "cluster", "dimred", "thermodynamics", "image_check"]
    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "analysis_manifest.json").write_text(json.dumps({
        "plan": plan, "n_frames": 100, "n_residues": 20,
        "results": {name: {"status": "ok"} for name in plan},
    }), encoding="utf-8")
    text = _results_section(tmp_path)
    # As the document renders them: Markdown's escapes taken out.
    headings = [line[4:].replace("\\", "") for line in text.splitlines()
                if line.startswith("### ")]
    named = {key: words for _theme, pairs in ANALYSIS_THEMES for key, words in pairs}
    assert "Radius of gyration" in headings and "Hydrogen bonds" in headings, headings
    for name in plan:
        if name == "image_check":
            assert "Image check" in headings
        else:
            assert named[name] in headings, (name, headings)
    assert not [h for h in headings if "_" in h or h in ("RG", "SS", "Hbonds", "Qvalue")], headings


def test_an_analysis_the_pages_do_not_name_is_said_in_words() -> None:
    from fastmdxplora.report.document import analysis_heading

    assert analysis_heading("some_new_thing") == "Some new thing"
    assert analysis_heading("rmsd") == "RMSD"


def test_a_slide_names_an_analysis_as_the_pages_do(tmp_path: Path) -> None:
    from fastmdxplora.report.slides import _figure_title

    assert _figure_title("end_to_end", tmp_path / "end_to_end.png")[0] == "End-to-end distance"
    assert _figure_title("moments_of_inertia", tmp_path / "moments_of_inertia.png")[0] == (
        "Moments of inertia and shape")
    assert _figure_title("rg", tmp_path / "rg.png")[0] == "Radius of gyration"


@pytest.mark.parametrize(("analysis", "near"), [("pl_hbonds", "hbonds"), ("ligand_rmsd", "rmsd")])
def test_a_number_under_a_ligand_heading_is_traced_to_its_analysis(tmp_path: Path, analysis,
                                                                    near) -> None:
    """"Protein-ligand hydrogen bonds" holds the hydrogen bonds' own title,
    and "Ligand pose RMSD" the RMSD's: a section headed so named two
    analyses, and its numbers were traced to neither."""
    from fastmdxplora.gui.report_numbers import traced_html
    from fastmdxplora.report.document import analysis_heading

    for name, mean in ((analysis, 1.7), (near, 4.2)):
        folder = tmp_path / "analysis" / name
        folder.mkdir(parents=True)
        (folder / "options.json").write_text(json.dumps(
            {"findings": {"mean": {"mean": mean, "unit": "nm"}}}), encoding="utf-8")
    html = f"<h3>{analysis_heading(analysis)}</h3><p>The mean was 1.7 nm.</p>"
    _, numbers = traced_html(html, tmp_path)
    (said,) = [n for n in numbers if n["said"].startswith("1.7")]
    assert said["traced"] and said["record"]["file"] == f"analysis/{analysis}/options.json", said
