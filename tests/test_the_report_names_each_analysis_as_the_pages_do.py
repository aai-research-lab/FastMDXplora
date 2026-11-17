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
    # Beside an Analysis list that names them so, not "SASA", "Fraction of
    # native contacts" and "PCA / dimensionality reduction".
    assert _figure_title("sasa", tmp_path / "sasa.png")[0] == "Solvent accessible surface area"
    assert _figure_title("qvalue", tmp_path / "qvalue.png")[0] == "Q-value"
    assert _figure_title("dimred", tmp_path / "dimred_pca.png") == (
        "Dimensionality reduction", "method: pca")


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


def test_the_slides_name_analyses_and_means_as_the_report_does(tmp_path: Path, monkeypatch) -> None:
    """The Analysis slide listed "rg (ok)", "end_to_end (ok)", and What the
    run supports "potential_energy: ..."; the report's sections and its
    convergence table say "Radius of gyration" and "potential energy"."""
    pptx = pytest.importorskip("pptx")
    from types import SimpleNamespace

    from fastmdxplora.report import document
    from fastmdxplora.report.slides import _build_pptx

    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "analysis_manifest.json").write_text(json.dumps({
        "plan": ["rg", "end_to_end"], "n_frames": 100,
        "results": {"rg": {"status": "ok"}, "end_to_end": {"status": "ok"}}}), encoding="utf-8")
    monkeypatch.setattr(document, "_assess_this_run", lambda root: {"observables": {
        "potential_energy": {"observable": "potential_energy", "mean": -78827.0,
                             "standard_error": float("nan"), "effective_samples": 7.0,
                             "equilibrated": True}}, "findings": []})
    out = tmp_path / "slides.pptx"
    _build_pptx(SimpleNamespace(output_dir=tmp_path, system="a.pdb"), "A run", out)
    said = "\n".join(shape.text_frame.text for slide in pptx.Presentation(str(out)).slides
                     for shape in slide.shapes if shape.has_text_frame)
    assert "Radius of gyration (ok)" in said and "End-to-end distance (ok)" in said, said
    assert "rg (ok)" not in said and "end_to_end" not in said
    assert "potential energy: " in said and "potential_energy" not in said


def test_the_summary_figure_s_heading_is_in_sentence_case(tmp_path: Path) -> None:
    """"Analysis Summary Figure" was in title case."""
    from fastmdxplora.report.document import _results_section

    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "analysis_manifest.json").write_text(json.dumps({
        "plan": ["rmsd"], "results": {"rmsd": {"status": "ok"}}}), encoding="utf-8")
    (tmp_path / "report").mkdir()
    (tmp_path / "report" / "analysis_summary.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    text = _results_section(tmp_path)
    assert "### Analysis summary figure" in text and "Summary Figure" not in text


def test_the_analyses_performed_and_the_region_figure_are_named_as_the_sections(
        tmp_path: Path) -> None:
    """"Analyses performed: image_check, rmsd, rg, hbonds" sat above sections
    headed "Image check", "Radius of gyration", "Hydrogen bonds", and
    "Region Highlight Figure" below "Analysis summary figure"."""
    from fastmdxplora.report.document import _results_section

    plan = ["image_check", "rmsd", "rg", "hbonds", "thermodynamics", "end_to_end"]
    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "analysis_manifest.json").write_text(json.dumps({
        "plan": plan, "results": {name: {"status": "ok"} for name in plan}}), encoding="utf-8")
    (tmp_path / "report").mkdir()
    (tmp_path / "report" / "region_highlight_summary.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    text = _results_section(tmp_path).replace("\\", "")
    assert ("Analyses performed: Image check; RMSD; Radius of gyration; Hydrogen bonds; "
            "Energy, temperature and density; End-to-end distance.") in text, text
    assert "### Region highlight figure" in text and "Highlight Figure" not in text


def test_the_methods_name_each_mean_as_the_sections_do() -> None:
    """The Analysis paragraph, there to copy into a paper's methods, said
    "Each per-frame quantity (`end_to_end`, `hbonds`, `qvalue`, `rg` ...)"."""
    from fastmdxplora.report.methods import _analysis_paragraph

    means = {name: {"mean": 1.0, "not_a_measurement": "too few"}
             for name in ("end_to_end", "hbonds", "qvalue", "rg", "rmsd", "sasa")}
    said = _analysis_paragraph(means, None)
    named = ("end-to-end distance, hydrogen bonds, Q-value, radius of gyration, RMSD "
             "and solvent accessible surface area")
    assert f"Each per-frame quantity ({named}) was averaged" in said, said
    assert f"No error is given for {named}; the report says why for each." in said
    assert "`" not in said and "end_to_end" not in said
    # One mean alone, as the list says it: "The hydrogen bonds was averaged"
    # was said of a plural heading.
    assert "The per-frame quantity (hydrogen bonds) was averaged" in _analysis_paragraph(
        {"hbonds": {"mean": 12.0}}, None)
    assert "The per-frame quantity (Q-value) was averaged" in _analysis_paragraph(
        {"qvalue": {"mean": 0.9}}, None)


@pytest.mark.parametrize(("thin", "said"), [
    (6, "All 6 observables assessed had equilibrated, but no mean is determined: the run "
        "holds too few independent samples of them, or does not resolve their correlation "
        "times;"),
    (2, "All 6 observables assessed had equilibrated, but the means of 2 are not "
        "determined: the run holds too few independent samples of them,"),
    (1, "All 6 observables assessed had equilibrated, but the mean of 1 is not "
        "determined: the run holds too few independent samples of it, or does not "
        "resolve its correlation time;"),
])
def test_the_summary_says_how_many_means_are_not_determined(monkeypatch, thin, said) -> None:
    """"All 6 observables assessed had equilibrated, but the mean of 6 is not
    determined: the run holds too few independent samples of it" was said
    of a villin run none of whose six means was determined."""
    from fastmdxplora.report import document

    records = {"observables": {str(n): {"equilibrated": True, "determined": n >= thin}
                               for n in range(6)}}
    monkeypatch.setattr(document, "_assess_this_run", lambda root: records)
    assert document._what_the_run_supports(Path("/nowhere")).startswith(said)


@pytest.mark.parametrize(("records", "said"), [
    ({"a": {"equilibrated": True, "determined": False}},
     "All 1 observable assessed had equilibrated, but its mean is not determined: the run "
     "holds too few independent samples of it, or does not resolve its correlation time;"),
    ({"a": {"equilibrated": True, "determined": False},
      "b": {"equilibrated": False, "determined": False}},
     "Of 2 observables assessed, 1 had equilibrated (its mean not determined), 1 had not;"),
])
def test_the_summary_says_one_mean_as_its_own(monkeypatch, records, said) -> None:
    """Of one, "the mean of 1 is not determined" and "the mean of 1 of it
    not determined"."""
    from fastmdxplora.report import document

    monkeypatch.setattr(document, "_assess_this_run", lambda root: {"observables": records})
    assert document._what_the_run_supports(Path("/nowhere")).startswith(said)


def test_the_summary_says_the_means_of_two_not_determined(monkeypatch) -> None:
    from fastmdxplora.report import document

    records = {"observables": {"a": {"equilibrated": True, "determined": False},
                               "b": {"equilibrated": True, "determined": False},
                               "c": {"equilibrated": None, "determined": False}}}
    monkeypatch.setattr(document, "_assess_this_run", lambda root: records)
    said = document._what_the_run_supports(Path("/nowhere"))
    assert said.startswith("Of 3 observables assessed, 2 had equilibrated (the means of 2 "
                           "of them not determined)"), said
