"""Structured study report (Markdown).

Produces a publication-style report from the project state:

  - Header (title, authors, date)
  - Methods (auto-populated from setup + simulation parameter manifests)
  - Results (figures + summary tables from the analysis manifest)
  - Discussion (stub for the user to fill in)
  - Citation (FastMDXplora + JCC paper)
  - Reproducibility appendix (command-line invocation, software versions,
    parameter manifests, input hashes)

PDF rendering of this report is an optional add-on (requires extra
dependencies); the Markdown source is always produced.
"""

from __future__ import annotations

import contextlib
import json
import os
from fastmdxplora.utils.logging import get_logger
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from typing import TYPE_CHECKING
from urllib.parse import quote

from fastmdxplora.report.context import PhaseContext, load_phase_context
from fastmdxplora.report.reweighted import (
    biased_by,
    its_run_was_biased,
    load_reweighted,
    reweighted_line,
    reweighted_section,
)

if TYPE_CHECKING:
    from fastmdxplora.orchestrator import FastMDXplora

logger = get_logger("report.document")


def _one_line(value: object, *, limit: int = 1000) -> str:
    text = str(value)
    text = " ".join(text.replace("\t", " ").splitlines())
    text = " ".join(text.split())
    if len(text) > limit:
        return text[: limit - 1].rstrip() + "..."
    return text


def _md_text(value: object, *, limit: int = 1000) -> str:
    text = _one_line(value, limit=limit)
    for char in "\\`*_{}[]()#+-.!|<>":
        text = text.replace(char, f"\\{char}")
    return text


def _code_text(value: object, *, limit: int = 1000) -> str:
    return _one_line(value, limit=limit).replace("`", "'")


def _md_with_code(value: object, *, limit: int = 1000) -> str:
    """``value`` as Markdown text whose code spans stay code: the rest
    escaped as :func:`_md_text` escapes it. A setting named in backticks
    read "\\`exclude: \\[image\\_check\\]\\`"."""
    import re

    parts = re.split(r"(`[^`]+`)", _one_line(value, limit=limit))
    def text(part: str) -> str:
        # `_md_text` strips, and the words ran into the code beside them.
        before, after = part[:len(part) - len(part.lstrip())], part[len(part.rstrip()):]
        return before + _md_text(part) + after if part.strip() else part

    return "".join(f"`{_code_text(part[1:-1])}`" if part.startswith("`") and part.endswith("`")
                   and len(part) > 1 else text(part) for part in parts)


def _link_target(path: str) -> str:
    return quote(path, safe="/._-")


def _link_from(report_dir: Path, target: Path) -> str:
    """A link to `target` that works from the page written in `report_dir`.

    Markdown resolves a relative link against the file's own folder, and so
    does every reader of it: a viewer, the PDF renderer, the GUI. The report
    is written in report/ and the analyses in analysis/, so a figure is
    `../analysis/...` from there, not the `analysis/...` it is from the
    study's root.
    """
    return _link_target(Path(os.path.relpath(target, report_dir)).as_posix())


def _caption_of(analysis: str, stem: str) -> str:
    """`rmsd` for rmsd.png, `cluster: kmeans counts` for cluster_kmeans_counts.png."""
    rest = stem[len(analysis):] if stem.startswith(analysis) else stem
    rest = rest.strip("_").replace("_", " ")
    return f"{analysis}: {rest}" if rest else analysis


def _caption_of_figure(folder: Path, analysis: str, stem: str) -> str:
    """The caption, with what the figure's numbers are where the analysis
    recorded it beside the figure: the clustering's map of time against time
    is of means over blocks of frames on a long run."""
    caption = _caption_of(analysis, stem)
    if analysis == "cluster" and stem == "cluster_rmsd_matrix":
        found = (_load_json_safely(folder / "options.json") or {}).get("findings") or {}
        block = (found.get("matrix") or {}).get("block") if isinstance(found, dict) else None
        if isinstance(block, int) and not isinstance(block, bool) and block > 1:
            caption += f", rows and columns averaged in blocks of {block} frames"
    return caption


def _plotted_since(project_root: Path) -> dict[str, str]:
    """The figures an earlier version plotted with the error of a mean this
    version withholds, with what is said under each
    (:func:`fastmdxplora.gui.analysis_overview.plotted_since`); none where
    they cannot be read."""
    from fastmdxplora.gui.analysis_overview import plotted_since

    try:
        return plotted_since(project_root)
    except Exception:  # noqa: BLE001 - the report stands without the notes
        logger.warning("Could not read which figures an earlier version plotted",
                       exc_info=True)
        return {}


def _load_json_safely(path: Path) -> dict | None:
    from fastmdxplora import record_access

    # Through `record_access`: in a read held to the study (the GUI's), a
    # record linked out of it is refused, not read; elsewhere, as before.
    try:
        with record_access.open_text(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None
    except json.JSONDecodeError:
        logger.warning("Could not parse JSON manifest at %s", path)
        return None


def _setup_record(project_root: Path) -> dict:
    """The setup record of the system this run simulated.

    Its own, or, for a run given `setup_from`, the named system's: that run
    prepared nothing, and the system it simulated is described there.
    """
    from fastmdxplora.simulation.pipeline import setup_records_of

    records = setup_records_of(project_root)
    if records is None:
        return {}
    return _load_json_safely(records / "setup_parameters.json") or {}


def _frames_missing_from(project_root: Path, *, joined: bool) -> int:
    """Frames the study ran and the trajectory analysed does not hold; 0
    where the analysis read another file."""
    from fastmdxplora.analysis.joining import frames_cut, frames_held, missing_at_the_end
    from fastmdxplora.simulation.resume import _another_trajectory_named

    try:
        if joined:
            return missing_at_the_end(project_root)
        if _another_trajectory_named(project_root):
            return 0
        cut = frames_cut(project_root)
        read = (_load_json_safely(
            project_root / "analysis" / "analysis_manifest.json") or {}).get("n_frames")
        # Cut since it was analysed whole, the analyses cover all of it.
        held = frames_held(project_root) if cut else 0
        return 0 if cut and isinstance(read, int) and read > held else cut
    except Exception:  # noqa: BLE001 - a note beside the length, never the report
        return 0


def _simulated_with(project_root: Path) -> dict:
    """What the study's simulation says of itself: its record, or, where its
    first piece was killed before writing one and was carried on, the next
    piece's, which ran at the same settings; without that piece's length,
    which is not the study's."""
    record = _load_json_safely(project_root / "simulation" / "simulation_parameters.json")
    if record:
        return record
    for piece in sorted(project_root.glob("segment-*")):
        if piece.is_symlink() or not piece.is_dir():
            # Out of the study, or another piece again: not what this one
            # says. Nor is a piece's Config (`segment-001.yml`) a piece: read
            # as one, a study killed twice could not write its report.
            continue
        record = _load_json_safely(piece / "simulation" / "simulation_parameters.json")
        if isinstance(record, dict) and isinstance(record.get("parameters"), dict):
            lengths = ("duration_ns", "duration_ns_actual", "production_steps")
            return {**{key: value for key, value in record.items() if key not in lengths},
                    "parameters": {key: value for key, value in record["parameters"].items()
                                   if key not in lengths}}
    return {}


def _simulation_asked_for(project_root: Path) -> dict:
    """The simulation settings that the study's Config gives, those with a
    value: what is known of a run killed before it recorded its own."""
    import yaml

    try:
        config = yaml.safe_load((project_root / "resolved_config.yml").read_text(
            encoding="utf-8"))
        given = config.get("simulation")
    except (OSError, yaml.YAMLError, AttributeError):
        return {}
    return ({key: value for key, value in given.items() if value is not None}
            if isinstance(given, dict) else {})


def _with_what_the_run_takes(asked: dict, project_root: Path) -> tuple[dict, Path, dict]:
    """``asked`` with the ensemble and the pressure where the Config leaves
    them unset, as :func:`_settings_listed` takes a value worked out."""
    from fastmdxplora.simulation.ensembles import NPT, resolve_ensemble
    from fastmdxplora.simulation.runner import DEFAULT_PRESSURE_BAR

    ensemble = resolve_ensemble(asked)
    worked_out: dict[str, Any] = {} if "ensemble" in asked else {"ensemble": ensemble}
    if ensemble == NPT and not {"pressure_bar", "pressure_atm"} & set(asked):
        worked_out["pressure_bar"] = DEFAULT_PRESSURE_BAR
    return {**asked, **dict.fromkeys(worked_out)}, project_root, worked_out


#: What a piece that carries a study on has of its own: it does not minimise or
#: equilibrate again, and names what it carries on.
_A_PIECE_S_OWN = frozenset({
    "minimize", "nvt_steps", "npt_steps", "nvt_duration_ns", "npt_duration_ns", "setup_from",
    "prepared_from", "resume_from", "resume_unsealed", "extra_ns", "checkpoint_interval_steps"})


def _shared_by_the_pieces(record: dict) -> dict:
    """A later piece's record without what is that piece's own: listed as the
    study's, it said that a study was neither minimised nor equilibrated."""
    return {key: ({name: held for name, held in value.items() if name not in _A_PIECE_S_OWN}
                  if key in ("parameters", "resolved") and isinstance(value, dict) else value)
            for key, value in record.items()}


def _study_in_one_paragraph(project_root: Path) -> str | None:
    """What was simulated, for how long, and what came of it.

    The summary said "This report was generated automatically by FastMDXplora
    from the outputs of an end-to-end molecular dynamics study" -- a statement
    about the software, in the first section a reader reads, of a document
    about their system. Everything needed to say something is recorded by the
    time this runs.

    Returns None where too little was recorded to say anything, because a
    sentence assembled from three absent values is worse than the generic one
    it replaces.
    """
    def flattened(record: dict) -> dict:
        """A manifest with its nested `parameters` lifted to the top.

        Values live at either level depending on whether they were requested
        or measured, and reading only the top missed the duration on manifests
        that record it under `parameters` -- so the summary fell back to the
        generic sentence for a run that had one.
        """
        merged = dict(record)
        nested = record.get("parameters")
        if isinstance(nested, dict):
            for key, value in nested.items():
                if merged.get(key) is None:
                    merged[key] = value
        return merged

    setup = flattened(_setup_record(project_root))
    sim = flattened(_simulated_with(project_root))

    said: list[str] = []

    atoms = (setup or {}).get("n_atoms_solvated")
    if isinstance(atoms, int):
        said.append(f"The prepared system contained {atoms:,} atoms")

    duration = (sim or {}).get("duration_ns_actual") or (sim or {}).get("duration_ns")
    # A study carried on in pieces ran for all of them, as the protocol
    # paragraph says: the first piece's record alone said "20 ps" of 120.
    from fastmdxplora.refusals import OutsideWorkspace

    outside = False
    try:
        from fastmdxplora.simulation.resume import extended_production

        extended = extended_production(project_root)
    except OutsideWorkspace:
        # A piece linked out of the study is not read: how long the study
        # ran is not known here, and the first piece's length is not it.
        extended, outside = None, True
    except Exception:  # noqa: BLE001 - the first piece's record stands
        extended = None
    pieces = ""
    # Recorded under `parameters`, with the top level read as a fallback
    # for manifests written before that nesting.
    temperature = sim.get("temperature_K")
    at = f" at {temperature:g} K" if isinstance(temperature, (int, float)) else ""
    from fastmdxplora.simulation.ensembles import holds_no_temperature

    if holds_no_temperature(sim.get("integrator"), sim.get("friction_per_ps")):
        # It was asked for that temperature and held at none.
        at = " with no thermostat"
    if outside:
        duration = None
        said.append(("and was simulated" if said else "The system was simulated")
                    + f"{at} in pieces, one of them outside the study's folder, so how "
                    "long is not said here")
    from fastmdxplora.report.methods import stopped_after_ns

    # One stopped and left: what it kept, not the length it was asked for.
    stopped_after = stopped_after_ns(sim or {}, project_root)
    if stopped_after is not None:
        duration = stopped_after  # Said below only where it is above 0.
        if not stopped_after > 0 and not outside:
            said.append(("and its simulation stopped" if said else "The simulation stopped")
                        + " before its end with no production kept"
                        if stopped_after == 0 else
                        ("and how" if said else "How")
                        + " long it was simulated is not known, a record not being read")
    if extended is not None and extended[0] > 0:
        duration, pieces = extended[0], f" in {extended[1]} pieces"
    if isinstance(duration, (int, float)) and duration > 0:
        from fastmdxplora.simulation.sampling_ask import length_said

        # Under 1 ns as every page says it (`length_said`): "1 ps" was said
        # of a 1.2 ps run beside "its 1.2 ps".
        length = (length_said(duration) if duration < 1
                  else f"{duration:.3g} ns") + pieces
        cut = _frames_missing_from(project_root, joined=bool(extended))
        said.append(("and was simulated" if said else "The system was simulated")
                    + f" for {length}{at}"
                    + (" before it was stopped" if stopped_after is not None else "")
                    + (("" if not cut else ". The last frame of it is missing"
                        if cut == 1 else f". The last {cut:,} frames of it are missing")
                       + (" from its trajectory, so the analyses cover less" if cut else "")))

    if not said:
        return None

    paragraph = " ".join(said).rstrip(".") + "."

    analyses = _load_json_safely(
        project_root / "analysis" / "analysis_manifest.json") or {}
    records = analyses.get("analyses") or analyses.get("results") or []
    if isinstance(records, list) and records:
        ran = sum(1 for r in records
                  if isinstance(r, dict) and r.get("status") == "ok")
        if ran:
            paragraph += f" {ran} analys{'is' if ran == 1 else 'es'} completed."

    return paragraph


def _what_the_run_supports(project_root: Path) -> str | None:
    """How much of the run can be interpreted, and first, where production was
    biased, whose the averages over its frames are."""
    from fastmdxplora.report.reweighted import OF_BIASED_FRAMES

    said = _how_many_equilibrated(project_root)
    biased = OF_BIASED_FRAMES.get(biased_by(project_root) or "")
    return f"{biased} {said}" if said and biased else said


def _how_many_equilibrated(project_root: Path) -> str | None:
    """One line on how much of the run can be interpreted.

    The convergence section reports this per observable. Saying it once at the
    top is what stops a reader taking the results at face value and meeting
    the caveat six pages later.
    """
    assessed = _assess_this_run(project_root)
    if not assessed:
        return None

    records = list(assessed["observables"].values())
    if not records:
        return None

    # The four states are exclusive, so the counts add up. A first version
    # counted "equilibrated" and "could not be judged" from overlapping
    # conditions and reported three and six out of six.
    total = len(records)
    equilibrated = sum(
        1 for r in records
        if r.get("equilibrated", r.get("settled")) is True)
    drifting = sum(
        1 for r in records
        if r.get("equilibrated", r.get("settled")) is False)
    constant = sum(1 for r in records if r.get("constant"))
    unjudged = total - equilibrated - drifting - constant
    # Equilibrated and adequately sampled are different questions. A real
    # study reported all five observables equilibrated while two held six
    # and ten
    # independent samples -- at or under the point where a mean stops
    # describing the system -- and the summary said only the first.
    # A mean not determined, as every page says it: too few independent
    # samples, or a correlation time the run does not resolve. The summary
    # said "too few independent samples" of means its own table gave 18 of.
    # Of those that equilibrated only: one not judged, or not equilibrated,
    # has no mean already, and counting it again said "3 could not be
    # judged, the mean of 6 more is not determined" of six in all.
    thinned = [r for r in records
               if r.get("equilibrated", r.get("settled")) is True
               and not r.get("determined", r.get("sampled_enough", True))]
    thin = len(thinned)
    # Nor of one that has its samples, and was somewhere else before them.
    changed = sum(1 for r in thinned if r.get("changed_state"))

    what = "observable" if total == 1 else "observables"
    if equilibrated == total and not thin:
        return (f"All {total} {what} assessed had equilibrated, and each mean is "
                "determined.")
    if equilibrated == total:
        whose = ("its mean" if total == 1 else "their means" if thin == total else
                 f"the {'mean' if thin == 1 else 'means'} of {thin}")
        of = "it" if thin == 1 else "them"
        because = []
        if thin > changed:
            if changed:
                of = f"{thin - changed} of them"
            because.append(f"the run holds too few independent samples of {of}, or does not resolve "
                           + ("its correlation time" if thin - changed == 1 else
                              "their correlation times"))
        if changed:
            because.append(("it" if thin == 1 else "they" if changed == thin else
                            f"{changed}")
                           + (" was" if changed == 1 else " were")
                           + " somewhere else until just before the frames averaged")
        return (f"All {total} {what} assessed had equilibrated, but {whose} "
                f"{'is' if thin == 1 else 'are'} not determined: {', and '.join(because)}; see "
                "[Convergence](#convergence).")

    parts = []
    if equilibrated:
        parts.append(f"{equilibrated} had equilibrated"
                     + ((f" ({'its mean' if equilibrated == 1 else 'their means'} not determined)"
                         if thin == equilibrated else
                         f" (the {'mean' if thin == 1 else 'means'} of {thin} of them not "
                         "determined)") if thin else ""))
    if drifting:
        parts.append(f"{drifting} had not")
    if constant:
        parts.append(f"{constant} {'was' if constant == 1 else 'were'} the same in "
                     "every frame averaged and not judged")
    if unjudged:
        parts.append(f"{unjudged} could not be judged from a run this length")
    return (f"Of {total} {what} assessed, " + ", ".join(parts)
            + "; see [Convergence](#convergence) before using any average from this run.")


def _cut_short_said(project_root: Path) -> str:
    """That production was cut short, by how much, and what carries it on: a
    run killed writes no record of its own, and the Summary read as if it had
    ended."""
    import shlex

    from fastmdxplora.simulation.resume import cut_short
    from fastmdxplora.simulation.sampling_ask import length_said

    try:
        cut = cut_short(project_root)
    except Exception:  # noqa: BLE001 - a report section must never fail a report
        return ""
    if cut is None:
        return ""
    began = "**Production was cut short:**"
    if cut["done_ns"] == 0:
        began = "**No production was kept:**"
    kept = ("it was stopped before the end asked for, and is kept to its last checkpoint."
            if cut["done_ns"] is None else
            f"the run was stopped before the first checkpoint of the "
            f"{length_said(cut['planned_ns'])} asked for." if cut["done_ns"] == 0 else
            f"{length_said(cut['done_ns'])} of the {length_said(cut['planned_ns'])} asked for "
            "was kept, to its last checkpoint.")
    if cut["resume"] is None:
        return f"{began} {kept}"
    study = shlex.quote(str(Path(cut["resume"]).absolute()))
    return (f"{began} {kept} `fastmdx resume {study}` carries it on to "
            "its end.")


def _summary_section(phase_context: PhaseContext, project_root: Path) -> str:
    """What this study was, before what the software is."""
    said: list[str] = []

    study = _study_in_one_paragraph(project_root)
    if study:
        said.append(study)
        supports = _what_the_run_supports(project_root)
        if supports:
            said.append(supports)

    if phase_context.is_analysis_from_existing_trajectory:
        # Kept as it was: this one is about the study rather than the
        # software, and a reader needs to know the trajectory was not produced
        # here before reading anything measured from it.
        said.append(
            "This report was generated from an existing trajectory. Setup and "
            "simulation were not run in this workflow.")
    elif not said:
        said.append(
            "This report summarizes the FastMDXplora outputs recorded for "
            "this workflow.")

    cut = _cut_short_said(project_root)
    if cut:
        said.insert(1 if study else 0, cut)

    elsewhere = _made_from_elsewhere(project_root)
    if elsewhere:
        said.append(elsewhere)
    analysed = _load_json_safely(project_root / "analysis" / "analysis_manifest.json")
    if isinstance(analysed, dict) and isinstance(analysed.get("may_be_fitted"), str):
        said.append(f"**{analysed['may_be_fitted'].split(': ', 1)[0]}:** "
                    + analysed["may_be_fitted"].split(": ", 1)[-1])
    if isinstance(analysed, dict) and isinstance(analysed.get("uneven_clock"), str):
        said.append(f"**{analysed['uneven_clock'].split(': ', 1)[0]}:** "
                    + analysed["uneven_clock"].split(": ", 1)[-1])
    if isinstance(analysed, dict) and analysed.get("fitted_before"):
        said.append(
            "The frames look fitted onto a reference before they were analysed (or centred, of a "
            "molecule held as it was). A fit does not "
            "turn the periodic box, so the box was not used, and what needs one (the image "
            "check, radial distributions, coordination numbers, water sites, a bilayer's area) "
            "was not computed.")

    return "## Summary\n\n" + " ".join(said)


def _made_from_elsewhere(project_root: Path) -> str:
    """That the analyses are of another trajectory than the one the study
    simulated, where they are: a report read as this study's own had another
    run's numbers under this one's settings."""
    import shlex

    from fastmdxplora.analysis.analyze import frames_from_elsewhere, frames_not_told

    from fastmdxplora.report.reweighted import weighted_unchecked

    if named := weighted_unchecked(project_root):
        return (f"**The averages after reweighting are not to be used:** the analyses were made "
                f"from `{named}`, not known to be the file this study saved, and the version that reweighted "
                "them did not check that its frames are this run's at the times they are given. "
                "A file from outside the study is reweighted only where its frames are found to "
                "be this run's. Analyse it again: "
                f"`fastmdx analyze --output {shlex.quote(str(Path(project_root).absolute()))} "
                "--rerun`.")
    unsure = frames_not_told(project_root)
    if unsure:
        return (f"**It cannot be told whether the analyses are of the trajectory this study "
                f"simulated:** they were made from `{unsure}`, and the file there now is not what "
                "this study simulated. To make them from this study's own: "
                f"`fastmdx analyze --output {shlex.quote(str(project_root))} --rerun`.")
    read = frames_from_elsewhere(project_root)
    if not read:
        return ""
    from fastmdxplora import record_access
    from fastmdxplora.analysis.reweighted_averages import biasing_method
    from fastmdxplora.report.reweighted import read_within_the_study, weighted_by

    if read_within_the_study(project_root):
        return (f"**The analyses are not of the study's whole trajectory as it was saved:** they "
                f"were made from another file in its folder, `{read}`.")
    if weighted_by(project_root) == "checked":
        return (f"**The analyses are not of the file this study saved:** they were made from "
                f"`{read}`, whose frames agree with what this study's run recorded, so the "
                "averages after reweighting are given as well.")
    biased = (biasing_method(project_root / "analysis")
              or record_access.is_file(project_root / "simulation" / "HILLS"))
    return (f"**The analyses are not of the trajectory this study simulated:** they were made "
            f"from `{read}`." + (
                " This study's run was biased. Whether that bias acted on those frames is not "
                "known, so the averages are of the frames as they are, and nothing is reweighted."
                if biased else ""))


def _recorded_means(project_root: Path) -> dict[str, dict[str, Any]]:
    """Each analysis's mean record, by name, as the analysis wrote it, its
    verdict as this version reads it."""
    from fastmdxplora import record_access
    from fastmdxplora.statistics import withheld_reason

    means: dict[str, dict[str, Any]] = {}
    for path in sorted(record_access.glob(project_root / "analysis", "*/options.json")):
        document = _load_json_safely(path)
        found = document.get("findings") if isinstance(document, dict) else None
        record = found.get("mean") if isinstance(found, dict) else None
        if isinstance(record, dict):
            # With the verdict every page reads (`statistics.withheld_reason`):
            # a mean an earlier version called determined on fewer independent
            # samples than this one determines a mean on is withheld here too,
            # so the Methods name it among those given no error.
            withheld = withheld_reason(record)
            if withheld and not record.get("not_a_measurement"):
                record = {**record, "not_a_measurement": withheld}
            means[path.parent.name] = record
    return means


def _conversations_kept(project_root: Path) -> int:
    """How many of the Agent's conversations about this study it keeps, of
    those that say anything: a conversation opened and left empty is not
    one in which the study was written."""
    from fastmdxplora import record_access
    from fastmdxplora.gui.agent_panel import CONVERSATIONS_SUBDIR

    held = not record_access.can_read(Path(os.path.abspath(os.sep)))
    inside = os.path.realpath(project_root)
    store = project_root / CONVERSATIONS_SUBDIR
    if held and not os.path.realpath(store).startswith(inside + os.sep):
        return 0
    kept = 0
    for path in sorted(store.glob("conv-*.json")):
        if held:
            # In a read held to the study the conversations are not one of
            # its results, so not read through it; only counted, and only
            # those in the study itself, never through a link.
            if path.is_symlink() or not os.path.realpath(path).startswith(inside + os.sep):
                continue
            try:
                with path.open(encoding="utf-8") as fh:
                    document = json.load(fh)
            except (OSError, ValueError):
                continue
        else:
            document = _load_json_safely(path)
        if isinstance(document, dict) and document.get("entries"):
            kept += 1
    return kept


def _stopping_record_of(project_root: Path, may_read: Any = None) -> dict[str, Any] | None:
    """The record of the rule this study ran under: its own, or, for one of a
    campaign's runs, the campaign's where it names this run."""
    own = _load_json_safely(project_root / "stopping.json")
    if isinstance(own, dict):
        return own
    from fastmdxplora.batch.explorer import campaign_of

    study = campaign_of(project_root)
    if study is None or (may_read is not None and not may_read(study)):
        return None
    campaign = _load_json_safely(study / "stopping.json")
    if isinstance(campaign, dict) and project_root.name in (campaign.get("runs") or []):
        return campaign
    return None


def methods_prose(project_root: Path, orchestrator: Any = None, *,
                  may_read: Any = None) -> str:
    """The methods paragraphs of a study, as its report gives them and the
    GUI shows them to copy.

    ``may_read(path)`` holds what is read outside the study to a rule (an
    AI app's workspace, a hosted GUI's): the folder a system was prepared
    in when the study names another's (`simulation.setup_from`), and a
    campaign's record of its rule. A preparation outside it is refused with
    a ``PermissionError`` rather than left out, since a methods text without
    its preparation would say it was not recorded (``OutsideWorkspace``, a
    ``PermissionError``).

    The paragraph a journal asks for, before the list of every setting. The
    list is what the software knows; this is what a reader needs, and they
    are not the same document. Written against the checklists published by
    JCIM (Soares et al. 2023) and Communications Biology (2023), from values
    already recorded -- nothing here is invented, and anything missing is
    named rather than filled in with what is usual.
    """
    from fastmdxplora.report.methods import methods_paragraphs
    from fastmdxplora.simulation.pipeline import setup_records_of
    from fastmdxplora.simulation.resume import extended_production

    prepared_in = setup_records_of(project_root)
    if prepared_in is not None and may_read is not None and not may_read(prepared_in):
        from fastmdxplora.refusals import OutsideWorkspace

        raise OutsideWorkspace(f"its system was prepared in {prepared_in}, which is outside "
                               "what may be read here", path=str(prepared_in))
    setup = (_load_json_safely(prepared_in / "setup_parameters.json") or {}
             if prepared_in is not None else {})
    sim = _load_json_safely(project_root / "simulation" / "simulation_parameters.json") or {}
    # The whole manifests, not just their `parameters`: the system is under
    # `input`, and the force field the run resolved to sits beside them. The
    # first version passed `parameters` alone and produced a methods section
    # saying the coordinates came from "the input structure".
    if orchestrator is None:
        from types import SimpleNamespace

        orchestrator = SimpleNamespace(output_dir=project_root, results=[])
    made_with, tools, recorded = _recorded_software(orchestrator)
    study_manifest = _load_json_safely(project_root / "manifest.json")
    return methods_paragraphs(
        project_root, setup, sim,
        system_name=(setup.get("input") or {}).get("system"),
        versions=tools, made_with=made_with, tools_recorded=recorded,
        extended=extended_production(project_root), means=_recorded_means(project_root),
        stopping=_stopping_record_of(project_root, may_read),
        written=study_manifest.get("agent") if isinstance(study_manifest, dict) else None,
        conversations=_conversations_kept(project_root),
    )


def _of_the_bilayer(setup: dict[str, Any], sim: dict[str, Any]) -> list[str]:
    from fastmdxplora.advisories import of_a_bilayer_that_ran
    from fastmdxplora.simulation.lengths import stage_lengths

    asked = sim.get("parameters") or {}
    if asked.get("resume_from"):
        npt = None  # its equilibration is that of the study it carries on
    else:
        npt = (stage_lengths(sim).get("npt") or {}).get("ns") if sim else None
    resolved = sim.get("resolved") if isinstance(sim.get("resolved"), dict) else {}
    temperature = resolved.get("temperature_K") or asked.get("temperature_K")
    steps = resolved.get("production_steps", asked.get("production_steps"))
    return of_a_bilayer_that_ran(setup.get("membrane"), temperature, npt, produced=steps != 0)


def _methods_section(project_root: Path, phase_context: PhaseContext,
                     orchestrator: Any = None) -> str:
    from fastmdxplora.simulation.pipeline import setup_records_of
    from fastmdxplora.simulation.resume import extended_production

    prepared_in = setup_records_of(project_root)
    setup = (_load_json_safely(prepared_in / "setup_parameters.json") or {}
             if prepared_in is not None else {})
    own = _load_json_safely(project_root / "simulation" / "simulation_parameters.json")
    # Of a first piece stopped before its record, what a later one says.
    sim = own or _shared_by_the_pieces(_simulated_with(project_root))
    setup_params = setup.get("parameters", {})
    sim_params = sim.get("parameters", {})
    extended = extended_production(project_root)

    lines = ["## Methods", ""]
    prose = methods_prose(project_root, orchestrator)
    if prose:
        lines.append(prose)
        lines.append("")
        # Advice, so not in the paragraphs a methods section copies.
        check = [(setup.get("metal_sites") or {}).get("said")] \
            if isinstance(setup.get("metal_sites"), dict) else []
        poses = setup.get("ligand_poses")
        check += [f"{pose.get('name')}: {pose['warning']}."
                  for pose in (poses if isinstance(poses, list) else [])
                  if isinstance(pose, dict) and pose.get("warning")]
        try:
            if setup_params.get("membrane"):
                check += _of_the_bilayer(setup_params, sim)
        except (AttributeError, TypeError, ValueError, OverflowError):
            pass  # a record shaped any way
        check = [_md_with_code(said, limit=2000) for said in check if isinstance(said, str)]
        if check:
            lines.extend(["### To check in this study", "",
                          *([check[0]] if len(check) == 1 else [f"- {c}" for c in check]), ""])
        decided = _decisions_said(project_root)
        if decided:
            lines.append("### Why these settings")
            lines.append("")
            lines.extend(decided)
            lines.append("")
        lines.append("### Every setting used")
        lines.append("")
        lines.append(
            "The paragraphs above say what a methods section says; this is "
            "the complete record, for anyone repeating the run exactly."
        )
        lines.append("")

    lines.append("### System preparation")
    if setup_params:
        lines.append("")
        if prepared_in not in (None, project_root / "setup"):
            # Said, because the settings below are not this run's: it
            # simulated a system prepared elsewhere, and a reader repeating
            # it needs that system rather than these settings run again.
            lines.append(
                "This run simulated the system prepared in "
                f"`{_code_text(prepared_in)}`, named by "
                "`simulation.setup_from`, rather than preparing its own. "
                "That system was prepared using FastMDXplora's automated "
                "setup pipeline with the following parameters:"
            )
        else:
            lines.append(
                "The input system was prepared using FastMDXplora's automated "
                "setup pipeline with the following parameters:"
            )
        lines.append("")
        lines.extend(_settings_listed(setup_params, project_root, _setup_settled(setup), by="setup"))
        kept = _inputs_kept(project_root, prepared_in, setup)
        if kept:
            lines.extend(["", kept])
    else:
        lines.append("")
        if phase_context.setup_present:
            lines.append("Setup ran in this workflow, but parameters were not recorded.")
        else:
            lines.append("Setup was not run in this workflow.")

    lines.append("")
    lines.append("### Molecular dynamics simulation")
    if sim_params:
        lines.append("")
        # Said of a run that ran none it was false: `duration_ns: 0`
        # equilibrates and stops.
        production = (sim.get("resolved") or {}).get("production_steps")
        from fastmdxplora.report.methods import stopped_after_ns

        stopped_after = stopped_after_ns(sim, project_root)
        lines.append(
            # How far it ran is known, or is not where a record is not read.
            ("The simulation did not run to its end. It was" if stopped_after >= 0
             else "The simulation was") + " asked for with the following parameters:"
            if stopped_after is not None else
            "No production was run; the simulation phase equilibrated with "
            "the following parameters:" if production == 0 else
            "Production MD was performed with the following simulation parameters:"
        )
        if extended and production != 0:
            # The list is the first piece's record; the study is its pieces.
            lines.append("")
            more = extended[1] - 1
            # Under 1 ns in ps, as every page gives a length: "0.0006 ns".
            from fastmdxplora.simulation.sampling_ask import length_said

            lines.append(
                (f"These settings are the first piece's. {more} more piece" if own else
                 "The first piece was stopped before it wrote its settings, so these are the "
                 f"ones it shared with a later piece, as that recorded them. {more} more piece")
                + ("s" if more != 1 else "")
                + f" continued the study, each from the checkpoint of the one "
                f"before, to {length_said(extended[0])} of production in all; each "
                "piece's own record, where it wrote one, is in its `segment-NNN/simulation` "
                "folder.")
        lines.append("")
        lines.extend(_settings_listed(
            _resolve_derived(dict(sim_params), record=sim), project_root,
            # The pressures are `_resolve_derived`'s to say: where nothing held
            # one, the record's value was used by no stage.
            {name: value for name, value in sim["resolved"].items()
             if not name.startswith("pressure")}
            if isinstance(sim.get("resolved"), dict) else None,
            platform_used=sim.get("platform_used")))
    else:
        lines.append("")
        asked = _simulation_asked_for(project_root)
        if phase_context.simulation_present and asked:
            lines += ["The simulation was stopped before it recorded what it ran with. Its Config "
                      "gave:", "",
                      *_settings_listed(*_with_what_the_run_takes(asked, project_root))]
        elif phase_context.simulation_present:
            lines.append(
                "Simulation ran in this workflow, but parameters were not recorded."
            )
        elif phase_context.analysis_present:
            lines.append(
                "Simulation was not run in this workflow. Analysis was performed "
                "on externally provided or previously generated trajectory/topology "
                "files."
            )
        else:
            lines.append("Simulation was not run in this workflow.")

    return "\n".join(lines)


def _setup_settled(setup: dict[str, Any]) -> dict[str, Any]:
    """The settings setup worked out where the study left them unset, under
    the names the study uses: the list of every setting used gave the force
    field files, the cutoff and the ligand's charge as `None`."""
    settled = dict(setup.get("resolved") or {}) if isinstance(setup.get("resolved"), dict) else {}
    if not (setup.get("parameters") or {}).get("ligand"):
        # Part of the force field's choice, used by no study without a ligand.
        settled.pop("ligand_forcefield", None)
    poses = setup.get("ligand_poses")
    charges = [p.get("net_charge") for p in poses if isinstance(p, dict)] \
        if isinstance(poses, list) else []
    if charges and all(isinstance(c, int) for c in charges):
        settled.setdefault("ligand_net_charge", charges[0] if len(charges) == 1 else charges)
    return settled


def _settings_listed(params: dict[str, Any], project_root: Path,
                     settled: dict[str, Any] | None = None,
                     platform_used: Any = None, by: str = "the simulation") -> list[str]:
    """A phase's settings, one line each, as the person set them.

    The record also keeps what the phase worked out for itself under names
    beginning with an underscore (the repair's arguments, the file the
    retained ions went to), and listing them printed the folder the study
    ran in, the person's home folder among it, into every report and every
    copy of it shared. They are left out; the seed a phase drew is said on
    its setting, since it is what repeats the run. A file inside the study
    is named from the study's folder. ``settled`` holds what the phase
    worked out for a setting left unset, and is given in its place, said.
    """
    drawn = params.get("_random_seed")
    lines = []
    for key, value in params.items():
        if str(key).startswith("_") or (key == "stop_when" and value is None):
            # A stopping rule is the study's and never a run's setting, so a
            # run records none: "stop_when: None" stood beside "Stopped early".
            continue
        if key in ("metadynamics", "steered", "plumed", "umbrella") \
                and isinstance(value, dict):
            # What a reading of the record kept is the pipeline's own, like
            # every other name beginning with an underscore: not a setting
            # the person gave, and not printed as one.
            value = {name: held for name, held in value.items()
                     if not str(name).startswith("_")}
        said = _code_text(_from_the_study(value, project_root))
        if key == "random_seed" and value is None and drawn is not None:
            lines.append(f"- **{_md_text(key)}**: `{_code_text(drawn)}`, drawn for this study")
            continue
        if key == "random_seed" and value == 0 \
                and (settled or {}).get("random_seed") is not None:
            # 0 is not a seed but a request for one, so the seed the run
            # drew is the seed to print: the Methods say that number, and
            # a list saying 0 beside it is two answers to one question.
            lines.append(
                f"- **{_md_text(key)}**: `{_code_text(settled['random_seed'])}`"
                ", drawn for this run, which asked for 0")
            continue
        if value is None and (settled or {}).get(key) is not None:
            worked_out = _code_text(_from_the_study(settled[key], project_root))
            lines.append(f"- **{_md_text(key)}**: `{worked_out}`, worked out by {by}")
            continue
        if key in ("metadynamics", "steered", "umbrella") and isinstance(value, dict):
            read_as = _values_read_as_the_run_read_them(value, str(key))
            not_used = _settings_no_run_used(value, str(key))
            if read_as or not_used:
                aside = []
                if not_used:
                    aside.append(
                        ", ".join(f"`{_code_text(name)}`" for name in not_used)
                        + (" was recorded and used by no run"
                           if len(not_used) == 1 else
                           " were recorded and used by no run")
                        + ": a release that accepted the setting wrote it "
                          "into the record as though something had read it."
                        + _what_the_run_used_instead(value, not_used,
                                                     str(key)))
                if read_as:
                    aside.append(
                        ", ".join(read_as)
                        + ". A number of steps is whole, and the run used "
                          "the whole number.")
                lines.append(f"- **{_md_text(key)}**: `{said}`, of which "
                             + " ".join(aside))
                continue
        if key == "precision" and _no_precision_on(platform_used):
            lines.append(f"- **{_md_text(key)}**: `{said}`, not applied: the "
                         f"{_md_text(platform_used)} platform has no such setting")
            continue
        lines.append(f"- **{_md_text(key)}**: `{said}`")
    return lines


def _values_read_as_the_run_read_them(block: dict[str, Any],
                                      name: str) -> list[str]:
    """Recorded values the run read differently: `pace_steps: 2.7` laid
    hills every 2 steps, and the record kept 2.7."""
    from fastmdxplora.config.recorded import _said_path
    from fastmdxplora.simulation.metadynamics import (
        values_no_run_can_use,
        what_the_run_made_of_it,
    )

    if name == "umbrella":
        return []
    said = []
    try:
        paths = values_no_run_can_use(block, name)
    except Exception:  # a block read from a record, shaped any way
        return []
    for path in paths:
        here: Any = block
        for step in path[:-1]:
            here = here[step] if isinstance(here, (dict, list)) else {}
        held = here.get(path[-1]) if isinstance(here, dict) else None
        ran = what_the_run_made_of_it(path[-1], held)
        if ran is not None:
            name_said = _said_path(path).lstrip(".")
            said.append(f"`{_code_text(name_said)}`: {_code_text(held)} "
                        f"was recorded and {_code_text(ran)} ran")
    return said


def _settings_no_run_used(block: dict[str, Any], name: str) -> list[str]:
    """Settings in a recorded biasing block that the method does not have.

    Before 2.6.2 one of these was accepted, never passed to PLUMED, and then
    recorded. A report that lists it without saying so states a number the
    run did not use, which is what a reader of the report takes away.
    """
    from fastmdxplora.config.recorded import _said_path
    from fastmdxplora.simulation.metadynamics import settings_no_method_has
    from fastmdxplora.simulation.umbrella import settings_umbrella_does_not_have

    try:
        paths = (settings_umbrella_does_not_have(block) if name == "umbrella"
                 else settings_no_method_has(block, name))
    except Exception:  # a block read from a record, shaped any way
        return []
    return [_said_path(path).lstrip(".") for path in paths]


#: What a run used where one of these was written instead, so the report
#: states the number that was simulated rather than only the one that was
#: not. The value in the block wins where it is there; otherwise the
#: method's own default, which is what the run was given.
_INSTEAD_OF: dict[str, str] = {
    "height": "height_kjmol", "hill_height": "height_kjmol",
    "pace": "pace_steps", "stride": "pace_steps",
    "biasfactor": "bias_factor", "gamma": "bias_factor",
    "width": "sigma",
}


def _what_the_run_used_instead(block: dict[str, Any], not_used: list[str],
                               name: str) -> str:
    """A sentence naming what the run was given, for each recorded setting
    that has a counterpart. Said only where it is known: a wall written into
    a block that applies none had no value standing in for it."""
    if name != "metadynamics":
        return ""
    from fastmdxplora.simulation.metadynamics import (
        DEFAULT_BIAS_FACTOR,
        DEFAULT_HEIGHT_KJMOL,
        DEFAULT_PACE_STEPS,
    )

    defaults: dict[str, Any] = {"height_kjmol": DEFAULT_HEIGHT_KJMOL,
                                "pace_steps": DEFAULT_PACE_STEPS,
                                "bias_factor": DEFAULT_BIAS_FACTOR}
    # One deposition is written for both variables of a pair, from the first
    # entry, so that entry is where the number the run used is.
    entries = block.get("variables")
    first = entries[0] if isinstance(entries, list) and entries else None
    first = first if isinstance(first, dict) else {}
    said = []
    for written in not_used:
        where, _, name = str(written).rpartition(".")
        # A setting under another name, or the same one given twice: in a
        # two-variable block the first variable's is what was written.
        real = _INSTEAD_OF.get(name) or (name if name in defaults else None)
        if real is None:
            continue
        if real in defaults:
            # The deposition is written once for the block, from the first
            # variable where there are two: where the setting sits in the
            # record says nothing about which number PLUMED was given.
            used = first.get(real, block.get(real, defaults[real]))
        elif where.startswith("variables["):
            # A width belongs to its own variable.
            try:
                index = int(where[len("variables["):-1])
                inside = entries[index]
            except (ValueError, IndexError, TypeError):
                continue
            used = inside.get(real) if isinstance(inside, dict) else None
        else:
            used = block.get(real)
        if used is None:
            continue
        one = f"`{_code_text(real)}`: {_code_text(used)}"
        if one not in said:
            said.append(one)
    if not said:
        return ""
    return " The run used " + ", ".join(said) + "."


def _no_precision_on(platform_used: Any) -> bool:
    from fastmdxplora.simulation.runner import PRECISION_PLATFORMS

    return bool(platform_used) and str(platform_used).lower() not in {
        name.lower() for name in PRECISION_PLATFORMS} | {"auto"}


def _inputs_kept(project_root: Path, prepared_in: Path, setup: dict[str, Any]) -> str:
    """Which files of the study hold what it was prepared from: they were in
    the folder, and the report named only the path they came from."""
    from fastmdxplora import record_access

    try:
        root, folder = project_root.resolve(), prepared_in.resolve()
    except (OSError, ValueError):
        return ""
    if not folder.is_relative_to(root):
        return ""  # another study's, named above
    here = []
    if record_access.is_file(prepared_in / "input.pdb"):
        here.append(("the input structure", prepared_in / "input.pdb"))
    if (setup.get("parameters") or {}).get("fixed_pdb") \
            and record_access.is_file(prepared_in / "prepared.pdb"):
        here.append(("the prepared structure supplied", prepared_in / "prepared.pdb"))
    poses = setup.get("ligand_poses")
    seen = set()
    for pose in poses if isinstance(poses, list) else []:
        name = pose.get("file") if isinstance(pose, dict) else None
        if (isinstance(name, str) and name and name not in seen
                and "\0" not in name and not Path(name).is_absolute()
                and (folder / name).resolve().is_relative_to(root)
                and record_access.is_file(prepared_in / name)):
            seen.add(name)
            here.append((f"the ligand file of {pose.get('name')}", prepared_in / str(name)))
    if not here:
        return ""
    listed = [f"{what} (`{_code_text(_from_the_study(str(path), project_root))}`)"
              for what, path in here]
    return ("The inputs are kept with the study: "
            + (", ".join(listed[:-1]) + " and " + listed[-1] if len(listed) > 1 else listed[0])
            + ".")


def _from_the_study(value: Any, project_root: Path) -> Any:
    """``value`` with each path inside the study named from its folder."""
    roots = {str(project_root)}
    try:
        roots.add(str(project_root.resolve()))
    except OSError:
        pass
    if isinstance(value, str):
        for root in sorted(roots, key=len, reverse=True):
            if value == root:
                return "."
            if value.startswith(root.rstrip("/") + "/"):
                return value[len(root.rstrip("/")) + 1:]
        return value
    if isinstance(value, (list, tuple)):
        return type(value)(_from_the_study(item, project_root) for item in value)
    if isinstance(value, dict):
        return {k: _from_the_study(v, project_root) for k, v in value.items()}
    return value


def _decisions_said(project_root: Path) -> list[str]:
    """The study's recorded decisions (the `decisions` block), one line
    each: the setting, the value it took, why, who or what decided it, and
    what was set aside. Read from the config the study ran, so a reason is
    given beside the value it explains."""
    import yaml

    resolved = project_root / "resolved_config.yml"
    try:
        data = yaml.safe_load(resolved.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return []
    decisions = data.get("decisions") if isinstance(data, dict) else None
    if not isinstance(decisions, dict) or not decisions:
        return []
    lines = []
    for name, said in decisions.items():
        if not isinstance(said, dict) or not said.get("why"):
            continue
        block, _, key = str(name).partition(".")
        value = ((data.get(block) or {}).get(key) if key and isinstance(data.get(block), dict)
                 else data.get(str(name)))
        line = f"- `{_code_text(name)}`"
        if value is not None:
            line += f" = `{_code_text(value)}`"
        line += f": {_md_text(str(said['why']).strip())}"
        extra = []
        if said.get("source"):
            extra.append(f"decided by {_md_text(said['source'])}")
        if said.get("alternatives"):
            extra.append("set aside: " + ", ".join(
                f"`{_code_text(v)}`" for v in said["alternatives"]))
        if extra:
            line += " (" + "; ".join(extra) + ")"
        lines.append(line)
    return lines


def _results_section(project_root: Path, report_dir: Path | None = None) -> str:
    report_dir = report_dir or project_root / "report"
    analysis_manifest = _load_json_safely(
        project_root / "analysis" / "analysis_manifest.json"
    ) or {}
    plan: list[str] = analysis_manifest.get("plan", [])
    results = analysis_manifest.get("results", {})

    lines = ["## Results", ""]
    if not plan:
        lines.append("No analyses were executed in this session.")
        return "\n".join(lines)

    n_frames = analysis_manifest.get("n_frames")
    n_residues = analysis_manifest.get("n_residues")
    n_protein = analysis_manifest.get("n_protein_residues")
    if n_frames is not None and n_protein is not None:
        # Ions are residues to MDTraj, and "not water" keeps them, so a
        # 20-residue peptide reads as 27. Say what the trajectory holds.
        others = int(n_residues) - int(n_protein) if n_residues is not None else 0
        tail = (f" and {others} other residue{'s' if others != 1 else ''} "
                f"(a ligand, ions, cofactors or water)") if others else ""
        lines.append(
            f"Analysis was performed on a trajectory of {n_frames} frames: "
            f"{n_protein} protein residues{tail}.")
        lines.append("")
    elif n_frames is not None and n_residues is not None:
        lines.append(
            f"Analysis was performed on a trajectory of {n_frames} frames "
            f"and {n_residues} residues."
        )
    lines.append(f"Analyses performed: {', '.join(_md_text(a) for a in plan)}.")
    lines.append("")
    if analysis_manifest.get("image_check_left_out"):
        # What is then not known of every mean below.
        lines.append(_md_with_code(analysis_manifest["image_check_left_out"]))
        lines.append("")
    if analysis_manifest.get("hydrogens_left_out"):
        lines.append(_md_text(analysis_manifest["hydrogens_left_out"]))
        lines.append("")

    elsewhere = _made_from_elsewhere(project_root)
    if elsewhere:
        lines.extend([elsewhere, ""])

    # The corrected averages come before the analyses they correct. A reader
    # who meets the RMSD heading first has already read the raw number by the
    # time they reach a section saying it was not a measurement.
    reweighted_record = load_reweighted(project_root)
    if reweighted_record:
        lines.append(reweighted_section(project_root, reweighted_record,
                                        report_dir=report_dir))
        lines.append("")

    # The figures an earlier version plotted with the error of a mean this
    # version withholds, said so under each: the report embedded them with
    # that error in their legend beside its own "not determined".
    since = _plotted_since(project_root)
    summary_fig = report_dir / "analysis_summary.png"
    summary_manifest = report_dir / "analysis_summary_manifest.json"
    if summary_fig.is_file():
        lines.append("### Analysis Summary Figure")
        lines.append("")
        lines.append(f"![Analysis summary]({_link_from(report_dir, summary_fig)})")
        lines.append("")
        if report_dir == project_root / "report" and since.get("report/analysis_summary.png"):
            lines.append(f"_{_md_text(since['report/analysis_summary.png'])}_")
            lines.append("")
        if summary_manifest.is_file():
            lines.append(
                "_Panel inclusion and skipped optional source figures are recorded "
                "in `analysis_summary_manifest.json`._"
            )
            lines.append("")

    region_fig = report_dir / "region_highlight_summary.png"
    region_manifest = report_dir / "region_highlight_manifest.json"
    if region_fig.is_file():
        lines.append("### Region Highlight Figure")
        lines.append("")
        lines.append(
            "User-configured residue regions are highlighted on the RMSF "
            "profile. These labels are user-provided annotations."
        )
        lines.append("")
        lines.append(f"![Region highlights]({_link_from(report_dir, region_fig)})")
        lines.append("")
        if region_manifest.is_file():
            lines.append(
                "_Generation details and any skipped optional structure panel "
                "are recorded in `region_highlight_manifest.json`._"
            )
            lines.append("")
            region_meta = _load_json_safely(region_manifest) or {}
            skipped = region_meta.get("skipped") or []
            for item in skipped:
                reason = item.get("reason")
                if reason:
                    lines.append(f"_Structure note: {_md_text(reason)}_")
                    lines.append("")
                    break

    for analysis in plan:
        # The reweighting pass is not an analysis of the trajectory and has
        # already been rendered as its own section above, with a table the
        # generic heading-and-figure treatment here could not produce.
        if analysis == "reweighted" and reweighted_record:
            continue
        # Pretty heading: uppercase short names, title-case longer ones
        heading = _HEADINGS.get(analysis) or (
            analysis.upper() if len(analysis) <= 4 else analysis.title())
        heading = _md_text(heading)
        lines.append(f"### {heading}")
        # What this analysis measures, in a sentence, before its parameters.
        # RMSF, secondary structure, dihedrals, thermodynamics and the
        # moments of inertia had a heading, a parameter list and a figure,
        # and nothing that said what the figure was of.
        try:
            from fastmdxplora.analysis.describe import explain_analysis

            about = explain_analysis(str(analysis)).get("summary") or ""
        except Exception:  # noqa: BLE001 - a missing description is no description
            about = ""
        if about:
            lines.append("")
            lines.append(about.strip())
        lines.append("")

        if analysis == "metad_surface":
            from fastmdxplora.simulation.metad_surface import surface_note

            if note := surface_note(project_root):
                lines.append(f"**{note}**")
                lines.append("")

        # Per-analysis result row from the analysis manifest
        result_meta = results.get(analysis, {})
        status = result_meta.get("status", "unknown")
        if status != "ok":
            lines.append(
                f"_This analysis did not complete successfully (status: "
                f"`{status}`)._"
            )
            if result_meta.get("message"):
                lines.append(f"Reason: {_md_text(result_meta['message'])}")
            lines.append("")
            continue

        if analysis == "metad_surface":
            from fastmdxplora.simulation.metad_surface import (
                run_surface_file, why_provisional)

            # Where the analysis itself looks for it.
            held = run_surface_file(project_root)
            why = why_provisional(_load_json_safely(held)) if held else None
            if why:
                # Only the figure's title said so.
                lines.append(f"**This surface is provisional:** "
                             f"{_md_text(why.reasons, limit=3000)}. {why.quoting}")
                lines.append("")

        # Where this analysis reports a per-frame quantity on a biased run,
        # its corrected value goes first: the section heading is where a
        # reader looking for that number actually goes.
        corrected = reweighted_line(reweighted_record, analysis, project_root)
        if corrected:
            lines.append(corrected)
            lines.append("")

        # Options come from each analysis's own options.json (more reliable
        # than the manifest because the per-analysis file records the
        # actual fully-resolved options after defaults are applied).
        opts_file = project_root / "analysis" / analysis / "options.json"
        per_analysis = _load_json_safely(opts_file) or {}
        opts = per_analysis.get("options", {})
        selection = per_analysis.get("selection")

        # A parameter left at its default reads as None, and "state_csv:
        # None" in the report says a file was not given, which is noise, not
        # a setting. Drop the empty ones; if nothing is left, drop the block.
        shown = [(k, v) for k, v in opts.items() if v is not None and v != ""]
        if selection or shown:
            lines.append("**Parameters:**")
            # A list straight after a line of text runs into it as one
            # paragraph in Python-Markdown, which the Report is rendered with.
            lines.append("")
            if selection:
                lines.append(f"- `selection`: `{_code_text(selection)}`")
            # The stride the frames were taken at where it is not the one
            # set (`max_frames` raised it): "`stride`: `1`" stood beside
            # "counted on every 3rd frame".
            frames_read = (per_analysis.get("findings") or {}).get("frames") or {}
            used = frames_read.get("stride") if isinstance(frames_read, dict) else None
            for k, v in shown:
                line = f"- `{_code_text(k)}`: `{_code_text(v)}`"
                if (k == "stride" and isinstance(used, int) and not isinstance(used, bool)
                        and used != v):
                    ending = ("th" if 10 <= used % 100 <= 20
                              else {1: "st", 2: "nd", 3: "rd"}.get(used % 10, "th"))
                    line += (f": every {used}{ending} frame was used, the least stride "
                             f"`max_frames: {_code_text(frames_read.get('max_frames'))}` "
                             "allows")
                lines.append(line)

        # What the analysis worked out, said in a sentence rather than
        # printed. The structures behind these run to pages of atom indices,
        # and a reader needs to know that the chemistry was resolved, not to
        # read the tuples.
        findings = per_analysis.get("findings") or {}
        notes = _findings_notes(findings, biased=biased_by(project_root))
        if notes:
            # A list of its own: straight after the parameters, the findings
            # read as more of them.
            if selection or shown:
                lines.append("")
            lines.append("**Findings:**")
            lines.append("")
        for note in notes:
            lines.append(f"- {note}")
        # A `for ... else` runs its else when the loop finishes without a
        # break, which is every time: the report listed an analysis's
        # parameters and then said it had run with the defaults.
        if not (opts or selection or notes):
            lines.append("_Ran with default options._")
        lines.append("")

        # Embed all figures in the analysis directory. Multi-method
        # analyses (cluster, dimred) emit several PNGs; sort them so the
        # report renders deterministically.
        figs_dir = project_root / "analysis" / analysis
        figures = sorted(figs_dir.glob("*.png")) if figs_dir.exists() else []
        if figures:
            for fig in figures:
                lines.append(f"![{_md_text(_caption_of_figure(figs_dir, analysis, fig.stem))}]"
                             f"({_link_from(report_dir, fig)})")
                lines.append("")
                note = since.get(f"analysis/{analysis}/{fig.name}")
                if note:
                    lines.append(f"_{_md_text(note)}_")
                    lines.append("")
        else:
            lines.append("_No figure was produced for this analysis._")
            lines.append("")

    return "\n".join(lines)



def _bundle_section(project_root: Path) -> str:
    """What the project bundle leaves out and where each file is, from the
    list the bundle itself is built by; nothing where it leaves nothing out."""
    from fastmdxplora.report.bundle import LEFT_OUT_LIST, left_out_of_bundle, size_said

    left = left_out_of_bundle(project_root)
    if not left:
        return ""
    total = sum(size for _, size, _ in left)
    lines = ["## The project bundle", "",
             "The project bundle (`project_bundle.zip`, beside this report where one "
             "is written) holds the study's results and records. It leaves out "
             f"{len(left)} working {'file' if len(left) == 1 else 'files'}, "
             f"{size_said(total)} in all, which stay in the study's folder at the "
             f"paths below; `{LEFT_OUT_LIST}` inside the bundle lists them too.", ""]
    lines += [f"- `{_code_text(rel)}` ({size_said(size)}): {_md_text(why)}"
              for rel, size, why in left]
    return "\n".join(lines)


def _scene_said(view: dict[str, Any], frame: Any) -> str:
    """What a scene shows, from the view it keeps for FastMDXplora."""
    said = [f"frame {frame}" if isinstance(frame, int) else "the structure"]
    if view.get("representation"):
        said.append(str(view["representation"]).replace("ballAndStick", "ball and stick"))
    colour = str(view.get("colour") or "")
    if colour.startswith("result:"):
        said.append(f"coloured by {colour.removeprefix('result:')}")
    elif colour:
        said.append(f"coloured by {colour.replace('_', ' ')}")
    if view.get("superposed") in ("backbone", "pocket"):
        said.append(f"superposed on the {view['superposed']}")
    return ", ".join(_md_text(s, limit=100) for s in said)


def _scenes_section(project_root: Path, report_dir: Path | None = None) -> str:
    """The scenes written with the study, each linked: a view kept as a
    MolViewSpec file, which opens as it was shown in any viewer built on
    Mol*. Linked rather than embedded, so the report stays a document and
    the scene a file that can be opened anywhere."""
    from fastmdxplora.scenes import SCENES_DIR, read_scene, scenes_of

    report_dir = report_dir or project_root / "report"
    found = sorted(scene["name"] for scene in scenes_of(project_root)["scenes"])
    if not found:
        return ""
    lines = ["## Scenes", "",
             "Views of this study kept as MolViewSpec scene files (`.mvsx`). Each opens "
             "as it was shown in any viewer built on Mol\\*: drop the file on "
             "[molstar.org/viewer](https://molstar.org/viewer/), or open it in the "
             "FastMDXplora GUI (Viewer, Saved views, Scenes).", ""]
    for name in found:
        try:
            state = json.loads(read_scene(project_root, name) or b"{}")
        except ValueError:
            state = {}
        ours = ((state.get("root") or {}).get("custom") or {}).get("fastmdxplora") or {}
        view = ours.get("view") if isinstance(ours.get("view"), dict) else {}
        frame = ours.get("frame") if ours.get("of") == "frames" else None
        link = _link_from(report_dir, project_root / SCENES_DIR / f"{name}.mvsx")
        lines.append(f"- [{_md_text(name, limit=60)}]({link}): {_scene_said(view, frame)}.")
    return "\n".join(lines)


def _last_numeric_column(path: Path) -> list[float]:
    """The numbers in a data file, whatever shape the analysis wrote.

    An analysis returning an array writes bare numbers; one returning a table
    writes a header and several columns, of which the measurement is the last
    -- the earlier ones being the frame or residue it belongs to.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []

    values: list[float] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        fields = line.replace(",", " ").split()
        try:
            values.append(float(fields[-1]))
        except (ValueError, IndexError):
            # A header line, which says the file has one and that the
            # numbers start below it.
            continue
    return values


def _assess_this_run(project_root: Path) -> dict[str, Any] | None:
    """Everything this run says about whether it can be interpreted.

    Gathered in one place because two sections need it: the summary states in
    one line how much of the run can be interpreted, and the convergence
    section reports it per observable. Two gatherings would be two answers
    the moment one of them learned to read a new file.
    """
    import csv

    from fastmdxplora.report.convergence import assess_run

    series: dict[str, Any] = {}

    from fastmdxplora.analysis.thermodynamics import (
        read_pieces_state_table, state_record_pieces)

    # A study carried on in pieces is judged over all of them, as its
    # trajectory and its thermodynamics are: the first piece's energy alone
    # was fitted for drift across the whole run's length.
    try:
        pieces = state_record_pieces(project_root)
        unreadable = False
    except Exception:  # noqa: BLE001 - the thermodynamics says why
        pieces, unreadable = None, True
    energy_csv = project_root / "simulation" / "energy.csv"
    clock: list[float] = []
    if pieces:
        try:
            table = read_pieces_state_table(pieces)
        except (OSError, ValueError):
            table, pieces = {}, None
        for column, name in (("Potential Energy (kJ/mole)", "potential_energy"),
                             ("Temperature (K)", "temperature"),
                             ("Density (g/mL)", "density")):
            values = table.get(column)
            if values is not None and values.size:
                series[name] = [float(value) for value in values]
    elif energy_csv.is_file() and not unreadable:
        wanted = {
            "Potential Energy (kJ/mole)": "potential_energy",
            "Temperature (K)": "temperature",
            "Density (g/mL)": "density",
        }
        collected: dict[str, list[float]] = {name: [] for name in wanted.values()}
        try:
            with energy_csv.open(encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    with contextlib.suppress(TypeError, ValueError):
                        clock.append(float(row.get("Time (ps)")))
                    for column, name in wanted.items():
                        value = row.get(column) or row.get(f"#\"{column}\"")
                        if value:
                            try:
                                collected[name].append(float(value))
                            except ValueError:
                                pass
        except OSError:
            collected = {}
        series.update({k: v for k, v in collected.items() if v})

    # The structural measures, from the analyses that computed them. An
    # analysis returning an array writes plain numbers and one returning a
    # frame writes a header, so both shapes are read rather than one assumed.
    for name in ("rmsd", "rg", "sasa"):
        data = project_root / "analysis" / name / f"{name}.dat"
        if not data.is_file():
            continue
        values = _last_numeric_column(data)
        if values:
            series[name] = values

    if not series:
        return None

    # The analyses' own records of these means, so the report judges each as
    # every page does: the convergence table gave an error the Analysis page
    # withheld, and called unresolved a correlation the analyses resolved.
    records: dict[str, dict[str, Any]] = {}
    for name in ("rmsd", "rg", "sasa"):
        found = (_load_json_safely(project_root / "analysis" / name / "options.json")
                 or {}).get("findings")
        if isinstance(found, dict) and isinstance(found.get("mean"), dict):
            records[name] = found["mean"]
    thermo = ((_load_json_safely(project_root / "analysis" / "thermodynamics" / "options.json")
               or {}).get("findings") or {}).get("thermodynamics")
    if isinstance(thermo, dict):
        # Its quantities' frame count is the thermodynamics' own
        # (`samples`, the rows of the energy log it read), not the
        # trajectory's: the two coincide only where the state and the
        # trajectory are written at one interval.
        samples = thermo.get("samples")
        counted = (isinstance(samples, int) and not isinstance(samples, bool)
                   and samples > 0)
        for name in ("potential_energy", "temperature", "density"):
            if isinstance(thermo.get(name), dict):
                records[name] = ({"n_frames": samples, **thermo[name]} if counted
                                 else thermo[name])

    setup = _setup_record(project_root)
    sim = _simulated_with(project_root)
    duration_ns = sim.get("duration_ns_actual")
    if pieces:
        # The length of the series read: its clock runs on through the
        # pieces from production's start. Summed over the segments on disk,
        # a piece not joined (an extension stopped or still going) counted.
        times = table.get("Time (ps)")
        if times is not None and times.size:
            duration_ns = float(times[-1]) / 1000.0
    target = (sim.get("parameters") or {}).get("temperature_K")
    if not sim:
        # Killed in production: its record is written as it ends. The rows it
        # wrote have its length, and its Config the temperature asked for.
        if not pieces and len(clock) > 1:
            duration_ns = (clock[-1] - clock[0]) / 1000.0
        target = _simulation_asked_for(project_root).get("temperature_K")
    return assess_run(
        series,
        records=records,
        duration_ns=duration_ns,
        n_atoms=setup.get("n_atoms_solvated"),
        biased=its_run_was_biased(project_root),
        target_temperature_K=target,
    )


def _of_the_first_piece_alone(project_root: Path) -> str:
    """Said where a study ran in pieces that are not joined: the energies are
    the first one's, beside a length that is all of theirs."""
    from fastmdxplora.analysis.thermodynamics import state_record_pieces
    from fastmdxplora.simulation.resume import extended_production

    try:
        extended = extended_production(project_root)
        if extended is None or extended[1] < 2 or state_record_pieces(project_root):
            return ""
    except Exception:  # noqa: BLE001 - said where the pieces are read
        return ""
    return (f"The study ran in {extended[1]} pieces, which are joined once it is carried on to "
            "its end. Until then what follows is of the first piece alone.")


def _convergence_section(project_root: Path) -> str:
    """How much independent information the trajectory holds.

    Placed after the results because it is about them: every mean and error
    bar above rests on how many independent observations the run contains,
    and that is usually far fewer than the frame count suggests.
    """
    assessed = _assess_this_run(project_root)
    if assessed is None:
        return ""


    lines = ["## Convergence", ""]
    lines.append(
        "A frame is not an observation. Consecutive frames of a trajectory "
        "are nearly the same structure, so the number of independent "
        "observations is set by how quickly each observable forgets where it "
        "was, not by how often frames were written. The uncertainties below "
        "count the former."
    )
    lines.append("")
    if said := _of_the_first_piece_alone(project_root):
        lines.extend([said, ""])
    from fastmdxplora.report.reweighted import (A_YES_IS_OF_ITS_OWN, A_YES_SAYS, OF_BIASED_FRAMES,
                                                STRUCTURAL)

    of_a_bias = biased_by(project_root) in ("metadynamics", "steered")
    if said := OF_BIASED_FRAMES.get(biased_by(project_root) or ""):
        lines.extend([f"**{said}** {A_YES_SAYS}", ""])
    said_of_a_bias = bool(said)
    lines.append(
        "| observable | frames | discarded | independent | mean | uncertainty "
        "| equilibrated |"
    )
    lines.append("|---|---|---|---|---|---|---|")
    from fastmdxplora.image_note import share_said
    from fastmdxplora.report.convergence import said_as
    from fastmdxplora.simulation.sampling_ask import made_elsewhere
    from fastmdxplora.statistics import four_figures, with_its_error

    # Read from the analyses' records, as written, where they hold it: the
    # table worked each mean out again, and gave SASA's recorded 4.7592 as
    # 4.7591. What no record holds is worked out here, and said so.
    worked_out: dict[str, list[str]] = {}
    for record in assessed["observables"].values():
        recorded = set(record.get("recorded") or ())
        missing = worked_out.setdefault(said_as(record["observable"]), [])
        missing += [said for field, said in (("n_frames", "frame count"), ("mean", "mean"),
                                             ("discard", "frames discarded"),
                                             ("effective_samples", "independent samples"))
                    if field not in recorded]
        error = record["standard_error"]
        determined = record.get("determined", error is not None) and error is not None
        of_biased = of_a_bias and record["observable"] in STRUCTURAL
        if of_biased:
            determined = False
        # The mean to the place its error allows, as every page gives it,
        # and no error where the analyses withheld one.
        said = with_its_error(record["mean"], error if determined else None)
        mean, _, uncertainty = said.partition(" \u00b1 ")
        if not determined:
            mean, uncertainty = four_figures(record["mean"]), (
                "of the biased frames" if of_biased else "not determined")
        elif "standard_error" not in recorded:
            missing.append("error")
        lines.append(
            f"| {said_as(record['observable'])} | {record['frames']:,} | "
            f"{record.get('discard', 0):,} | "
            f"{record['effective_samples']:.1f} | {mean} | "
            + (uncertainty or "not determined")
            + " | "
            + ("not judged, the same in every frame averaged" if record.get("constant") else
               {True: "yes", False: "no", None: "too short to say"}[
                   record.get("equilibrated", record.get("settled"))])
            + " |"
        )
    lines.append("")
    lines.append(_what_was_worked_out(worked_out, any(
        record.get("recorded") for record in assessed["observables"].values())))
    lines.append("")
    # Beside every error here: what an error read from one run does not see.
    # The Methods say it too, of the estimator; each section is read on its
    # own (the slides and `fastmdx methods` print one without the other).
    if any(record.get("determined") for record in assessed["observables"].values()):
        from fastmdxplora.statistics import WITHIN_ONE_RUN

        lines += [WITHIN_ONE_RUN, ""]
    energy = next((check["passed"] for check in assessed.get("checks") or ()
                   if check.get("check") == "energy"), None)
    if energy is False and not said_of_a_bias and not made_elsewhere(project_root) and any(
            record.get("equilibrated", record.get("settled")) is True
            and record["observable"] != "potential_energy"
            for record in assessed["observables"].values()):
        lines += [A_YES_IS_OF_ITS_OWN, ""]
    # Beside the verdicts: on three or four segments, how large a drift
    # could go unseen.
    if assessed.get("drift_unseen"):
        lines.append(" ".join(assessed["drift_unseen"]))
        lines.append("")

    checks = assessed.get("checks") or []
    if checks:
        lines.append("### The checks this run was held to")
        lines.append("")
        lines.append("| check | result | on what |")
        lines.append("|---|---|---|")
        for check in checks:
            result = {True: "passed", False: "**failed**", None: "not judged"}[check["passed"]]
            lines.append(f"| {check['said'][0].upper()}{check['said'][1:]} | {result} "
                         f"| {check['detail']} |")
        lines.append("")

    # How close the solute came to its own images: the means above over the
    # frames where it did may be biased, and a run in contact with its image
    # in every frame supports no claim about its shape, however long it runs.
    image = _image_finding(project_root)
    cannot = list(assessed["findings"])
    if image:
        under, close, n = image["under"], image["close"], image["frames"]
        lines.append(
            f"The solute came within the {image['cutoff']:g} nm cutoff of its own "
            f"periodic image in {under:,} of {n:,} frames ({share_said(under, n)}), in "
            f"contact with it (under 0.5 nm) in {close:,}: a mean above over those "
            "frames may be biased by it (see Image check).")
        lines.append("")
        if close == n:
            cannot.append(
                "Any claim about the solute's shape: it was in contact with its own "
                f"periodic image (under 0.5 nm) in every one of the {n:,} frames, so its "
                "shape describes the box as much as the molecule, and a longer run in "
                "the same box samples the same contact. A larger box, in a new study "
                "(a box cannot grow mid-run), is what would support one.")
    asked = _what_more_sampling_needs(project_root)
    # The means drifting between a joined run's segments, by name, with their
    # remedy: the paragraph named only those withheld for want of sampling.
    drifting = [said_as(record["observable"]) for record in
                sorted(assessed["observables"].values(), key=lambda r: said_as(r["observable"]))
                if record.get("drifting_between_segments")]
    if drifting:
        listed = (drifting[0] if len(drifting) == 1
                  else ", ".join(drifting[:-1]) + " and " + drifting[-1])
        between = (f"{listed[:1].upper()}{listed[1:]} "
                   f"{'is' if len(drifting) == 1 else 'are'} drifting between the joined "
                   "run's segments, so the remedy is a longer run; no record says how "
                   "much longer.")
        asked = (asked + "\n\n" + between if asked
                 else f"**What would support it.** {between}")
    if asked and image:
        from fastmdxplora.image_note import longer_run_said, recorded_finding

        # One sentence for the report, the Overview and the Agent.
        lifted = longer_run_said(recorded_finding(project_root))
        if lifted:
            asked += "\n\n" + lifted
    if cannot:
        lines.append("### What this run cannot support")
        lines.append("")
        for finding in cannot:
            lines.append(f"- {finding}")
        lines.append("")
        if asked:
            lines += [asked, ""]
    elif asked:
        lines += [asked, ""]
    else:
        lines.append(
            "Every observable equilibrated and carries enough independent observation "
            "to average. That is a statement about sampling, not about whether "
            "the force field describes the system."
            + (" It takes each frame for one of its own time: the Summary says where this "
               "trajectory's times go back or skip."
               if (_load_json_safely(project_root / "analysis" / "analysis_manifest.json")
                   or {}).get("uneven_clock") else "")
        )
        lines.append("")
    return "\n".join(lines)


def _what_was_worked_out(worked_out: dict[str, list[str]], any_recorded: bool) -> str:
    """What the Convergence table read from the analyses' records and what
    it worked out here from the series, where no record holds it (each
    observable's fields not recorded, by its name). The records are named
    only where some observable has one: with none, the sentence said them
    the analyses' records and then that no record held them."""
    said = []
    if any_recorded:
        said.append("Where an analysis recorded them, the frame counts, the frames "
                    "discarded, the independent samples, the means and their errors are its "
                    "record, as written.")
    said.append("Whether each observable equilibrated is judged here, over the frames its "
                "mean is taken over, unless its record withheld the mean as drifting, within "
                "those frames or between the segments of a joined run.")
    counted = sorted(name for name, missing in worked_out.items() if "frame count" in missing)
    if counted:
        said.append(f"No record holds the frame count of {_and(counted)}: the table counts "
                    + ("it" if len(counted) == 1 else "them") + " from the series.")
    alike: dict[tuple[str, ...], list[str]] = {}
    for name, missing in worked_out.items():
        rest = tuple(field for field in missing if field != "frame count")
        if rest:
            alike.setdefault(rest, []).append(name)
    if alike:
        parts = [f"the {_and(list(missing))} of {_and(sorted(names))}"
                 for missing, names in alike.items()]
        said.append("No record holds " + "; nor ".join(parts)
                    + ": the table works these out here from the series, by the same rules.")
    return " ".join(said)


def _image_finding(project_root: Path) -> dict[str, Any] | None:
    """The image check's finding where the solute came within the cutoff of
    its own image in some frame: its frames under the cutoff and under
    0.5 nm, of how many, and the cutoff; None otherwise (read through
    `record_access`, as every record of the report is)."""
    record = _load_json_safely(project_root / "analysis" / "image_check" / "options.json")
    found = ((record or {}).get("findings") or {}).get("solute_image")
    if not isinstance(found, dict) or not found.get("reaches_its_image"):
        return None
    counts = [found.get(key) for key in ("frames_under_cutoff", "frames_under_close", "frames")]
    if not all(isinstance(c, int) and not isinstance(c, bool) for c in counts) or not counts[2]:
        return None
    cutoff = found.get("cutoff_nm")
    return {"under": counts[0], "close": counts[1], "frames": counts[2],
            "cutoff": float(cutoff) if isinstance(cutoff, (int, float)) else 1.0}


def _stopping_section(project_root: Path) -> str:
    """How long a study run until it knew ran, and why it stopped there."""
    try:
        from fastmdxplora.simulation.stopping import stopping_section

        return "\n".join(stopping_section(project_root)).rstrip()
    except Exception:  # noqa: BLE001 - a report section must never fail a report
        return ""


def _what_more_sampling_needs(project_root: Path) -> str:
    """The production the withheld means ask for, what it takes at this
    run's speed, and the config that runs it. The analyses said "the remedy
    is a longer run" and left the length to guess."""
    try:
        from dataclasses import replace

        import yaml

        from fastmdxplora.simulation.sampling_ask import made_elsewhere, sampling_asked_for

        ask = sampling_asked_for(project_root, ran_elsewhere=True)
        elsewhere = made_elsewhere(project_root)
    except Exception:  # noqa: BLE001 - a report section must never fail a report
        return ""
    if ask is None:
        return ""
    if elsewhere:
        ask = replace(ask, seconds=None)  # This study's speed is not that one's.
    text = ask.as_text()
    if elsewhere:
        return (f"**What would support it.** {text[0].upper()}{text[1:]} The trajectory was made "
                "elsewhere, so it is extended there.")
    from fastmdxplora.simulation.resume import segmentability

    ran = (_load_json_safely(Path(project_root) / "simulation" / "simulation_parameters.json")
           or {}).get("parameters")
    split = segmentability({"simulation": ran if isinstance(ran, dict) else {}})
    if not split.allowed:
        # The block below was printed all the same, and refused when it was run.
        return (f"**What would support it.** {text[0].upper()}{text[1:]} This run cannot be "
                f"carried on, so that is a new one, longer by as much. {split.reason}")
    cut = _cut_short_said(project_root)
    if "fastmdx resume" in cut:
        # The rest of what it asked for comes first: an extension would count
        # from where it was cut.
        return (f"**What would support it.** {text[0].upper()}{text[1:]} This run has not ended: "
                f"{cut.split('**')[-1].strip()} Ask again then.")
    config = yaml.safe_dump(ask.config(project_root), sort_keys=False,
                            default_flow_style=False).strip()
    return (f"**What would support it.** {text[0].upper()}{text[1:]} This extends "
            f"the study in place, joins the segments and reruns the analyses:\n\n"
            f"```yaml\n{config}\n```")


#: Headings said otherwise than the analysis's name.
_HEADINGS = {"image_check": "Image check"}


def image_note_said(image: Any) -> str | None:
    """What the report says of how close the solute came to its own
    periodic images: the image check's finding in full, in its own section,
    and on another analysis whose frames it met its image in, one line
    pointing there, from that analysis's note (its frames, not the run's)."""
    if not isinstance(image, dict):
        return None
    if "frames_used" not in image:
        # The image check's own finding.
        return str(image["said"]) if image.get("said") else None
    from fastmdxplora.image_note import COUNTED_OVER, note_of, share_said

    if note_of({"solute_image": image}) is None:
        return None
    used, under = int(image["frames_used"]), int(image["frames_under_cutoff"])

    noun = COUNTED_OVER.get(str(image.get("counted_over") or "frames"), "frames used")
    cutoff = image.get("cutoff_nm")
    within = (f"within the {float(cutoff):g} nm cutoff of"
              if isinstance(cutoff, (int, float)) else "within the cutoff of")
    what = ("its shape over them, and a mean of it, may be biased"
            if image.get("may_bias") == "shape" else "a mean over them may be biased")
    # Where the image check ran, its section has the paragraph; the
    # end-to-end distance's own check of its chain has no section to point to.
    where = (" (see Image check)" if str(image.get("read_from") or "image_check")
             == "image_check" else ", as the end-to-end distance's own check of its "
             "chain found, the image check not having run")
    return (f"The solute came {within} its own periodic image in {under:,} of the "
            f"{used:,} {noun} ({share_said(under, used)}), so {what}{where}.")


def _findings_notes(findings: dict[str, Any], *, biased: str | None = None) -> list[str]:
    """What an analysis worked out, in sentences. ``biased`` is the method that
    biased the run: its frames' mean is said to be theirs, and with no error of
    its own beside the reweighted one.

    The findings themselves are structures -- lists of binding modes, matrices
    of transitions -- kept in ``options.json`` for anyone who wants them. What
    belongs in a document is what they amount to.
    """
    from fastmdxplora.image_note import note_of, share_said
    from fastmdxplora.statistics import withheld_reason

    notes: list[str] = []

    # What the analysis found. Recorded for every per-frame analysis and
    # shown nowhere: a results section carried a figure and the settings that
    # produced it, and no number.
    measured = findings.get("mean")
    # Withheld as every page reads it: by its record, or by this version's
    # count of a mean an earlier version called determined on too few
    # independent samples, which was given here with its error.
    withheld = withheld_reason(measured)
    if isinstance(measured, dict) and measured.get("mean") is not None:
        from fastmdxplora.statistics import with_its_error

        error = measured.get("standard_error")
        error = error if isinstance(error, (int, float)) and error > 0 else None
        if withheld:
            # Its record says the mean is not a measurement: no error beside
            # it, as every page says it (an error was given with "from 9
            # independent samples" beside a mean withheld for them).
            error = None
        of_a_bias = biased in ("metadynamics", "steered")
        value = with_its_error(measured["mean"], None if of_a_bias else error)
        if measured.get("unit"):
            value += f" {measured['unit']}"
        independent = measured.get("effective_samples")
        said = ("Mean over the frames of the "
                + ("pull" if biased == "steered" else "biased run") if of_a_bias
                else "Mean over the equilibrated part of the run") + f": {value}"
        if of_a_bias:
            said += ", each counted alike"
        elif isinstance(independent, (int, float)) and not isinstance(independent, bool):
            from fastmdxplora.statistics import independent_samples_said

            said += ", from " + independent_samples_said(independent)
        discarded = measured.get("discard")
        if isinstance(discarded, int) and discarded:
            said += f"{',' if of_a_bias else ''} after discarding {discarded:,} " + (
                "frame" if discarded == 1 else "frames")
        notes.append(said + "." + (" It is not the system's, and a longer run would not make "
                                   "it so." if of_a_bias else ""))
        if of_a_bias:
            withheld = None  # Its remedy is a longer run.
        from fastmdxplora.statistics import drift_unseen_said

        # A joined run of three or four segments not called drifting: how
        # large a drift that few could miss, as every page says it.
        unseen = "" if withheld or of_a_bias else drift_unseen_said(measured)
        if unseen:
            notes.append(f"{unseen[:1].upper()}{unseen[1:]}.")
    if withheld:
        from fastmdxplora.statistics import too_few_by_these_rules

        # A mean this version withholds that its run called determined: "not
        # determined" in words, its count said once (the line above gives it).
        this_version = too_few_by_these_rules(measured, counted=False)
        reason = (f"Not determined: {this_version[:1].lower()}{this_version[1:]}"
                  if this_version else withheld)
        # "The remedy is a longer run" (", or better, replicas" in some):
        # neither lifts the bias of a solute in contact with its image in
        # every frame the mean uses, as the Convergence part says of the run.
        note = note_of(measured)
        if ("remedy is a longer run" in reason and note is not None
                and note.get("frames_under_close") == note.get("frames_used")):
            remedies = ("Neither a longer run nor replicas lift" if "replicas" in reason
                        else "A longer run does not lift")
            reason += (f" {remedies} the bias of the solute's own image, in contact with "
                       "it in every frame this mean uses: a larger box, in a new study, does.")
        notes.append(reason)
    if findings.get("made_whole"):
        notes.append(str(findings["made_whole"]))
    if findings.get("ligand_without_hydrogens"):
        notes.append(str(findings["ligand_without_hydrogens"]))
    # A clustering's populations counted at a stride (`max_frames`, or a
    # stride of its own): a fraction is of the frames clustered.
    counted = findings.get("populations")
    if isinstance(counted, dict) and counted.get("said"):
        notes.append(str(counted["said"]))
    # How close the solute came to its own images: the image check's own
    # paragraph, said once, in its section; on each other analysis whose
    # frames it met its image in, a line pointing there.
    image = findings.get("solute_image")
    if image is None and note_of(measured) is not None:
        # A record whose note is on its mean alone (`mean.solute_image`)
        # gets the line from that note.
        image = measured["solute_image"]
    pointer = image_note_said(image)
    # Once: the end-to-end distance's reason holds the note's own sentence.
    said = image.get("said") if isinstance(image, dict) and "frames_used" in image else None
    if pointer and not any(pointer in note or (said and said in note) for note in notes):
        notes.append(pointer)
    shell = findings.get("shell")
    if isinstance(shell, dict) and shell.get("said"):
        notes.append(str(shell["said"]))
    # MDS refused for memory, the projections asked for beside it run.
    mds = findings.get("mds_refused")
    if isinstance(mds, dict) and mds.get("said"):
        named = {"pca": "PCA", "tsne": "t-SNE", "umap": "UMAP"}
        run = [named.get(str(m).lower(), str(m)) for m in mds.get("kept") or []]
        ran = (" and ".join([", ".join(run[:-1]), run[-1]]) if len(run) > 1
               else run[0] if run else "")
        notes.append(f"MDS was not run: {mds['said']}" + (
            f" {ran} {'were' if len(run) > 1 else 'was'} run and "
            f"{'their projections' if len(run) > 1 else 'its projection'} saved."
            if ran else ""))

    chemistry = findings.get("ligand_chemistry")
    if isinstance(chemistry, dict):
        source = chemistry.get("source")
        where = {
            # An older record of this route claimed the pH of any file there,
            # one given to setup included, so its own words are not repeated.
            "run": (chemistry.get("confidence") if chemistry.get("protonation")
                    else "read from the ligand file in the study's setup folder"),
            "supplied": "read from the file you supplied",
            "ccd": "taken from the Chemical Component Dictionary",
            "perceived": "inferred from the coordinates, which is a guess",
        }.get(source, source)
        charge = chemistry.get("formal_charge")
        # Not of a guess: one that was ambiguous was used for nothing.
        known = (f"; its net charge is {charge:+d}" if charge else "; its net charge is 0") \
            if isinstance(charge, int) and source != "perceived" else ""
        notes.append(f"Ligand chemistry: {where}{known}.")
        if chemistry.get("supplied_not_used"):
            notes.append("The ligand file you gave was not used: "
                         f"{chemistry['supplied_not_used']}.")
        if chemistry.get("not_used"):
            notes.append("No chemistry was read from setup's files: "
                         f"{chemistry['not_used']}. To have it read, give the ligand's "
                         "chemistry, every hydrogen in it, as an SDF (`ligand_chemistry` of `pl_interactions`) "
                         "and analyze again.")
        if chemistry.get("charge_was_ambiguous"):
            notes.append(
                "The ligand's charge was ambiguous, so the analyses that "
                "depend on it were not run."
            )

    refused = findings.get("not_measured")
    if isinstance(refused, dict) and refused:
        notes.append(
            "Not computed: " + ", ".join(sorted(refused))
            + " — see `options.json` for why."
        )

    site = findings.get("site")
    if isinstance(site, dict) and isinstance(site.get("not_measured"), str):
        # A ligand that starts unbound: every other line reads as a pose.
        notes.append(site["not_measured"])

    modes = findings.get("binding_modes")
    # A mode of no interactions is not binding; records of 2.6.1 and before
    # hold it among the others.
    bound = [m for m in modes if isinstance(m, dict)
             and m.get("interactions", True)] if isinstance(modes, list) else []
    none = None
    if isinstance(modes, list) and not bound:
        if findings.get("interactions_found") == 0:
            notes.append("None of the interactions computed was found in any "
                         "frame, so there is no binding mode.")
        elif modes or "binding_modes_seen" in findings:
            notes.append(
                "No binding mode was seen: none of the interactions computed was "
                "present in enough frames to count towards one.")
    elif bound:
        seen_modes = findings.get("binding_modes_seen", len(bound))
        notes.append(
            f"{seen_modes} binding mode(s) seen; the most common held "
            f"{bound[0].get('fraction', 0):.0%} of frames."
        )
        none = findings.get("share_in_no_binding_mode")
        if none is None:
            none = sum(m.get("fraction", 0) for m in modes
                       if isinstance(m, dict) and not m.get("interactions", True))
        if none:
            notes.append(
                f"In {share_said(none, 1)} of frames none of the interactions that "
                "make up those modes was present.")

    transitions = findings.get("mode_transitions")
    if isinstance(transitions, dict) and (bound or not isinstance(modes, list)):
        seen = transitions.get("observed_transitions")
        # The state with none of the interactions is one of those the changes
        # are counted between, though it is not a binding mode.
        counted = " (the loss and the return of every interaction counted)" if none else ""
        if transitions.get("supported"):
            notes.append(
                f"{seen} changes of binding mode were seen{counted}, enough to give "
                "transition probabilities" + (
                    f" out of {transitions['modes_with_probabilities']} of the "
                    f"{transitions['modes_seen']} mode{'' if transitions['modes_seen'] == 1 else 's'}"
                    ", from one saved frame to the next"
                    if transitions.get("modes_seen") else "") + " (in `options.json`)."
            )
        elif seen is not None:
            notes.append(
                f"{seen} change(s) of binding mode were seen{counted}, too few "
                + ("out of any one mode " if seen >= 10 else "") + "for a rate."
            )
    return notes


def _citation_section() -> str:
    from fastmdxplora import __bibtex__, __citation__

    return "\n".join(
        [
            "## Citation",
            "",
            "If you use FastMDXplora in your work, please cite:",
            "",
            f"> {__citation__}",
            "",
            "BibTeX:",
            "",
            "```bibtex",
            __bibtex__,
            "```",
        ]
    )


def _reproducibility_section(
    orchestrator: "FastMDXplora",
    phase_context: PhaseContext,
) -> str:
    from fastmdxplora import __version__

    lines = ["## Reproducibility", ""]
    from fastmdxplora.provenance import described, source_provenance

    # By phase where they differ: a study simulated under one release, or on
    # another machine, and reported under this one printed this one alone.
    producers = _phase_producers(orchestrator)
    made_by = {phase: (str(produced.get("version") or "")
                       + (" or earlier" if produced.get("inferred") else ""))
               for phase, produced in producers.items()}
    ran_on = {phase: str((produced.get("environment") or {}).get("python") or "")
              for phase, produced in producers.items()
              if isinstance(produced.get("environment"), dict)}
    lines.append(_by_phase("FastMDXplora version", made_by, str(__version__)))
    # A version string is written at install time, so from a source checkout
    # it can name a release the run could not have been made with. The commit
    # says what the version cannot, and the dirty flag says when the commit
    # does not describe the code either.
    from_source = described(source_provenance())
    if from_source:
        lines.append(f"- **Source commit**: `{from_source}`")
    lines.append(_by_phase("Python", ran_on, sys.version.split()[0]))
    lines.append(f"- **Platform**: `{platform.platform()}`")
    lines.append(f"- **System input**: `{_code_text(orchestrator.system)}`")
    lines.append(f"- **Output directory**: `{_code_text(orchestrator.output_dir)}`")
    lines.append("")
    manifests: list[str] = []
    if phase_context.setup_present:
        manifests.append("`setup/setup_parameters.json`")
    root = Path(orchestrator.output_dir)
    if phase_context.simulation_present and (
            root / "simulation" / "simulation_parameters.json").is_file():
        manifests.append("`simulation/simulation_parameters.json`")
    if phase_context.analysis_present:
        manifests.append("`analysis/analysis_manifest.json`")
    if manifests:
        lines.append(
            "Per-phase parameter manifests for phases in this workflow are "
            f"preserved at {', '.join(manifests)}. The complete session manifest "
            "is at `manifest.json` at the project root."
        )

    if phase_context.setup_present:
        lines.append("")
        lines.append(_what_a_rerun_repeats(Path(orchestrator.output_dir)))
    elif not manifests:  # Else said above.
        lines.append(
            "The complete session manifest is at `manifest.json` at the project root."
        )
    return "\n".join(lines)


def _what_a_rerun_repeats(root: Path) -> str:
    """What running the study's configuration again gives, from its records.

    Setup places hydrogens and ions at random and records the seed it used
    (`setup.random_seed`, drawn where none was given), and minimises on one
    CPU thread, so the same structure and settings prepare the same atoms
    again, a bilayer included where its packing seed is recorded (studies
    prepared before the packing was seeded have none). This said once that solvation could not be seeded at all, which was the
    unseeded hydrogens and ions, and stayed wrong after they were seeded.
    The dynamics repeat their start only where `simulation.random_seed` was
    given, and step for step only as far as the platform's arithmetic does.
    """
    import yaml

    try:
        record = json.loads((root / "setup" / "setup_parameters.json")
                            .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    try:
        config = yaml.safe_load((root / "resolved_config.yml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        config = {}
    seeded = (record.get("random_seed") or {}) if isinstance(record, dict) else {}
    setup = config.get("setup") if isinstance(config.get("setup"), dict) else {}
    from fastmdxplora.simulation.ensembles import started_from_its_checkpoint_s_velocities

    simulation = (config.get("simulation")
                  if isinstance(config.get("simulation"), dict) else {})
    try:
        ran = json.loads((root / "simulation" / "simulation_parameters.json")
                         .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ran = {}
    ran = ran if isinstance(ran, dict) else {}
    bilayer = bool(setup.get("membrane")) or bool(
        isinstance(record, dict) and (record.get("membrane") or record.get("bilayer")))
    packing = (record.get("bilayer") if isinstance(record, dict) else None) or {}
    unseeded_bilayer = bilayer and not (
        isinstance(packing, dict) and packing.get("packing_seed") is not None)

    if isinstance(seeded, dict) and seeded.get("seed") is not None:
        text = (
            "**What rerunning the configuration repeats.** Running "
            "`resolved_config.yml` again prepares the same system: it records "
            f"the random seed setup placed hydrogens and ions with "
            f"({int(seeded['seed'])}{', drawn for this study' if seeded.get('drawn') else ''}), "
            "and setup minimises on one CPU thread, so the same structure and "
            "settings give the same atoms in the same places"
            + (", except the bilayer, which OpenMM packed with a random stream of "
               "its own" if unseeded_bilayer else "")
            + ".")
    else:
        text = (
            "**What rerunning the configuration does and does not repeat.** This "
            "study was prepared without a recorded random seed, so running "
            "`resolved_config.yml` again places hydrogens, ions and water afresh "
            "and can give a slightly different atom count.")
    seed = simulation.get("random_seed")
    drawn_for_zero = False
    resolved_ran = ran.get("resolved") if isinstance(ran.get("resolved"), dict) else {}
    if seed in (0, None) and resolved_ran.get("random_seed") is not None:
        # 0 is OpenMM's request for a seed rather than a seed: the run drew
        # one and recorded it, and that is the one a rerun would use.
        drawn_for_zero = seed == 0
        seed = resolved_ran["random_seed"]
    if seed is not None and not isinstance(seed, list):
        text += (
            f" Its dynamics start from `simulation.random_seed` {seed}"
            + (", which the run drew because the study asked for 0, a request "
               "for a seed rather than a seed" if drawn_for_zero else "")
            + ", so a rerun starts from the same velocities"
            + ". Whether the trajectory then repeats "
            "step for step depends on the platform: OpenMM's GPU platforms can "
            "differ in the last bit of a force from one run to the next unless "
            "asked for deterministic forces, as its CPU platform can on more than "
            "one thread, and dynamics this chaotic grow such a "
            "difference, so it is the statistics rather than the frames that a "
            "rerun is expected to reproduce.")
    else:
        text += (
            " No `simulation.random_seed` was given. A rerun starts its "
            "dynamics from the positions and velocities of the checkpoint this "
            "one started from, and its random numbers may differ."
            if started_from_its_checkpoint_s_velocities(simulation) else
            " No `simulation.random_seed` was given, so a rerun starts its "
            "dynamics from velocities drawn afresh: a new trajectory of the same "
            "system.")
    return text + (" To simulate this very system without preparing it again, "
                   "point `simulation.setup_from` at its `setup/` directory.")


def _by_phase(label: str, recorded: dict[str, str], here: str) -> str:
    """One line of the Reproducibility section, split by phase if it must be."""
    values = {value for value in recorded.values() if value}
    if not values or values == {here}:
        return f"- **{label}**: `{here}`"
    grouped: dict[str, list[str]] = {}
    for phase, value in recorded.items():
        if value:
            grouped.setdefault(value, []).append(phase)
    grouped.setdefault(here, []).append("this report")
    return f"- **{label}**: " + "; ".join(
        f"`{value}` ({', '.join(phases)})" for value, phases in grouped.items())


def build_document(
    *,
    orchestrator: "FastMDXplora",
    output_dir: Path,
    title: str,
    author: str | None,
    include_methods: bool,
    include_reproducibility: bool,
) -> list[str]:
    """Render the Markdown study report.

    Returns
    -------
    list of str
        Artifact paths relative to ``output_dir``.
    """
    project_root = orchestrator.output_dir
    phase_context = load_phase_context(project_root)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    sections: list[str] = []
    header = [f"# {_md_text(title, limit=200)}", ""]
    if author:
        header.append(f"_Author: {_md_text(author, limit=200)}_  ")
    header.append(f"_Generated: {now} (UTC)_  ")
    header.append("_Software: FastMDXplora_  ")
    header.append("_Dashboard: [dashboard.html](dashboard.html)_")
    sections.append("\n".join(header))

    sections.append(_summary_section(phase_context, project_root))

    if include_methods:
        sections.append(_methods_section(project_root, phase_context, orchestrator))

    sections.append(_results_section(project_root, output_dir))
    scenes = _scenes_section(project_root, output_dir)
    if scenes:
        sections.append(scenes)
    convergence = _convergence_section(project_root)
    if convergence:
        sections.append(convergence)
    stopping = _stopping_section(project_root)
    if stopping:
        sections.append(stopping)
    bundle = _bundle_section(project_root)
    if bundle:
        sections.append(bundle)

    sections.append(
        "## Discussion\n\n"
        "_Everything above is a record: what was built, what was run, what "
        "was computed from it, and how much of it the run supports. What none "
        "of it says is what the system was doing, or whether that answers the "
        "question the study was for. That judgement is yours, and this "
        "section is where it goes._\n\n"
        "_Software can report that a mean rests on eight independent samples. "
        "It cannot tell you whether eight is enough for the claim you intend "
        "to make._"
    )

    sections.append(_citation_section())

    if include_reproducibility:
        sections.append(_reproducibility_section(orchestrator, phase_context))

    doc = "\n\n".join(sections) + "\n"
    md_path = output_dir / "report.md"
    md_path.write_text(doc, encoding="utf-8")
    _save_the_starts_read(project_root, output_dir)

    return ["report.md"]


#: Beside ``report.md``: the start shared with its replicas that each mean
#: the report read was taken from, by analysis (None where its record held
#: none). A study compares it with each record as it ends
#: (`batch.explorer.reported_before_the_shared_start`), and writes the
#: report again where they differ. With ``mean_rules``, the rules its means
#: were judged by (`gui.report_page`).
RECORDS_READ = "records_read.json"


def _save_the_starts_read(project_root: Path, output_dir: Path) -> None:
    """Save which shared start each mean the report read was taken from, and
    the rules it judged them by."""
    from fastmdxplora import record_access

    starts: dict[str, Any] = {}
    try:
        for path in sorted(record_access.glob(project_root / "analysis", "*/options.json")):
            found = (_load_json_safely(path) or {}).get("findings")
            mean = found.get("mean") if isinstance(found, dict) else None
            if isinstance(mean, dict):
                starts[path.parent.name] = mean.get("start_shared_with_replicas")
        # And the rules its means were judged by (`statistics.MEAN_RULES`):
        # the Report page says of a report written by an earlier version
        # which of its means this version withholds.
        from fastmdxplora.statistics import MEAN_RULES

        (output_dir / RECORDS_READ).write_text(json.dumps(
            {"start_shared_with_replicas": starts, "mean_rules": MEAN_RULES},
            indent=2), encoding="utf-8")
    except OSError as exc:
        logger.warning("Could not save which records the report read: %s", exc)


def _software_versions() -> dict[str, str]:
    """What did the work, and at what version.

    A methods section naming a tool without its version is naming a moving
    target: the defaults change, and a reader repeating the run gets different
    numbers with no way to know why.
    """
    from fastmdxplora.provenance import version_of

    versions: dict[str, str] = {}
    try:
        from fastmdxplora import __version__

        versions["FastMDXplora"] = str(__version__)
    except Exception:  # noqa: BLE001
        pass
    # The engine and the structure tools first; then the numerical and
    # plotting libraries every phase stands on. The list named five and
    # left out NumPy, SciPy, matplotlib, pandas and scikit-learn, which
    # do the arithmetic, the fitting, the figures, the tables and the
    # clustering respectively. A version of any of them can change a
    # number in this report.
    for label, module in (("OpenMM", "openmm"), ("MDTraj", "mdtraj"),
                          ("OpenFF Toolkit", "openff.toolkit"),
                          ("OpenMM force fields", "openmmforcefields"),
                          ("PDBFixer", "pdbfixer"), ("RDKit", "rdkit"),
                          ("NumPy", "numpy"), ("SciPy", "scipy"),
                          ("matplotlib", "matplotlib"), ("pandas", "pandas"),
                          ("scikit-learn", "sklearn")):
        try:
            import importlib

            found = importlib.import_module(module)
            version = version_of(module, found)
            if version:
                versions[label] = version
        except Exception:  # noqa: BLE001 - a tool not installed did no work
            continue
    return versions


#: How a Methods section names each package a phase records, in the order a
#: study reaches for them.
RECORDED_TOOLS: tuple[tuple[str, str], ...] = (
    ("openmm", "OpenMM"), ("pdbfixer", "PDBFixer"), ("propka", "PROPKA"),
    ("openff.toolkit", "OpenFF Toolkit"),
    ("openmmforcefields", "OpenMM force fields"), ("ambertools", "AmberTools"),
    ("rdkit", "RDKit"), ("openmmplumed", "OpenMM-PLUMED"), ("plumed", "PLUMED"),
    ("mdtraj", "MDTraj"), ("numpy", "NumPy"), ("scipy", "SciPy"),
    ("sklearn", "scikit-learn"), ("pandas", "pandas"),
    ("matplotlib", "matplotlib"),
)

#: The phases whose software a Methods section names.
WORK_PHASES = ("setup", "simulation", "analysis")


def _producers_in(manifest: Path) -> dict[str, dict[str, Any]]:
    """Each finished phase a manifest records, with what produced it."""
    found: dict[str, dict[str, Any]] = {}
    record = _load_json_safely(manifest) or {}
    phases = record.get("phases")
    for phase in phases if isinstance(phases, list) else []:
        if (isinstance(phase, dict) and phase.get("status") == "ok"
                and isinstance(phase.get("produced_by"), dict)):
            found[str(phase.get("name"))] = phase["produced_by"]
    return found


def _phase_producers(orchestrator: Any) -> dict[str, dict[str, Any]]:
    """What produced each phase whose outputs this report describes.

    The manifest on disk holds the phases of earlier sessions; this
    session's are on the orchestrator, since the manifest is written after
    the last phase. A system prepared by another study (`setup_from`) was
    produced by what that study's manifest says.
    """
    from fastmdxplora.simulation.pipeline import setup_records_of

    root = Path(orchestrator.output_dir)
    producers = _producers_in(root / "manifest.json")
    for result in getattr(orchestrator, "results", None) or []:
        if getattr(result, "status", None) == "ok" and getattr(result, "produced_by", None):
            producers[str(result.name)] = dict(result.produced_by)
    if "setup" not in producers:
        prepared_in = setup_records_of(root)
        if prepared_in is not None and prepared_in != root / "setup":
            elsewhere = _producers_in(prepared_in.parent / "manifest.json")
            if "setup" in elsewhere:
                producers["setup"] = elsewhere["setup"]
    return {phase: producers[phase] for phase in WORK_PHASES if phase in producers}


def _and(items: list[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _recorded_software(orchestrator: Any) -> tuple[list[tuple[str, list[str]]], dict[str, str], bool]:
    """What produced each phase, as a Methods section names it.

    Returns the FastMDXplora version with the phases it produced, the
    libraries by name with their versions, and whether those were recorded
    by the run. A report made on another machine, or by a later release,
    named its own installation: a study simulated under 2.5.4 and analysed
    again under 2.5.8 was said to have been set up and simulated with 2.5.8
    and whatever OpenMM the analysing machine had.
    """
    producers = _phase_producers(orchestrator)
    made_with: list[tuple[str, list[str]]] = []
    for phase, produced in producers.items():
        version = produced.get("version")
        if not version:
            continue
        shown = f"{version} or earlier" if produced.get("inferred") else str(version)
        for entry in made_with:
            if entry[0] == shown:
                entry[1].append(phase)
                break
        else:
            made_with.append((shown, [phase]))

    environments = {phase: produced["environment"] for phase, produced in producers.items()
                    if isinstance(produced.get("environment"), dict)}
    if not environments:
        return made_with, _software_versions(), False
    tools: dict[str, str] = {}
    for key, label in RECORDED_TOOLS:
        by_version: dict[str, list[str]] = {}
        for phase, environment in environments.items():
            version = environment.get(key)
            if version:
                by_version.setdefault(str(version), []).append(phase)
        if not by_version:
            continue
        named = {("" if version == "loaded" else version): phases
                 for version, phases in by_version.items()}
        if len(named) == 1:
            version = next(iter(named))
            tools[label] = version or "(version not recorded)"
        else:
            tools[label] = " and ".join(
                f"{version or 'unrecorded'} ({_and(phases)})"
                for version, phases in named.items())
    return made_with, tools, True


def _resolve_derived(params: dict[str, Any], *,
                     record: dict[str, Any] | None = None) -> dict[str, Any]:
    """Fill in what the given settings determine.

    A run given `duration_ns` has a production step count; a run given
    `nvt_steps` has an NVT duration; a pressure in bar is a pressure in
    atm. The dump printed None for whichever form was not typed, and a
    reader of "every setting used" was left to do the arithmetic. These
    are the record of what the run used, so they are filled from the
    timestep and each other. Values already set are left as they are.

    ``record`` is the whole simulation record, which says what the
    parameters cannot: the ensemble production ran in, and the pressure
    the barostat held.
    """
    out = dict(params)
    dt_fs = out.get("timestep_fs")
    try:
        dt_ns = float(dt_fs) * 1e-6 if dt_fs is not None else None
    except (TypeError, ValueError):
        dt_ns = None

    def steps_from(ns: Any) -> int | None:
        try:
            return int(round(float(ns) / dt_ns)) if dt_ns else None
        except (TypeError, ValueError):
            return None

    def ns_from(steps: Any) -> float | None:
        try:
            return round(int(steps) * dt_ns, 6) if dt_ns else None
        except (TypeError, ValueError):
            return None

    for ns_key, steps_key in (("duration_ns", "production_steps"),
                              ("nvt_duration_ns", "nvt_steps"),
                              ("npt_duration_ns", "npt_steps")):
        if out.get(steps_key) is None and out.get(ns_key) is not None:
            out[steps_key] = steps_from(out[ns_key])
        elif out.get(ns_key) is None and out.get(steps_key) is not None:
            out[ns_key] = ns_from(out[steps_key])

    # The ensemble production ran in, as the run recorded it. Asked of
    # `npt_steps` here, a study leaving the stage to its default -- unset in
    # the parameters, a positive stage in the runner -- would be listed as
    # NVT when it ran at constant pressure.
    from fastmdxplora.simulation.ensembles import NPT, recorded_ensemble

    record = dict(record or {})
    record.setdefault("parameters", params)
    out["ensemble"] = recorded_ensemble(record)
    ran = record.get("resolved") if isinstance(record.get("resolved"), dict) else {}

    bar, atm = out.get("pressure_bar"), out.get("pressure_atm")
    stage = ran.get("npt_steps", out.get("npt_steps"))
    barostat = out["ensemble"] == NPT or stage is None or bool(stage)
    if bar is None and atm is None:
        # What the barostat ran at, as the runner recorded it; one bar
        # where the record predates that. Where nothing held a pressure --
        # no NPT stage and constant-volume production -- none is filled in,
        # because one listed here would read as production's.
        if barostat:
            used = (record.get("pressure_bar_used") or ran.get("pressure_bar")
                    or 1.0)
            out["pressure_bar"] = used
            out["pressure_atm"] = round(float(used) / 1.01325, 5)
    elif bar is None:
        try:
            out["pressure_bar"] = round(float(atm) * 1.01325, 5)
        except (TypeError, ValueError):
            pass
    elif atm is None:
        try:
            out["pressure_atm"] = round(float(bar) / 1.01325, 5)
        except (TypeError, ValueError):
            pass
    return out
