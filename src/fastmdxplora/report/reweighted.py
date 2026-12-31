"""The averages of a biased run, said in the order they should be read.

The analyses of a metadynamics trajectory each report a mean, and every one
of those means is an average over a distribution the bias flattened on
purpose. The reweighted value is the measurement of the system; the raw one
is a property of the sampling. So the reweighted value leads here and the raw
one follows it, rather than the arrangement the rest of the report would
naturally produce, where the corrected number appears in a section of its own
and the uncorrected one sits under every analysis heading above it.

What the number rests on is printed beside it and not in a footnote: the
weight-concentration effective frames (Kish's count, which says how evenly the
weight is spread) and the independent samples (that count divided by the
statistical inefficiency, since consecutive frames are correlated). A
reweighted mean over five hundred frames whose weight sits in seven of them
is a mean over seven, and 2445 such frames correlated over 91 frames are about
27 independent samples. Neither should be readable apart from the number.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

from fastmdxplora import record_access

#: Below this the correction is reported with the caution stated in the same
#: breath as the number, rather than only in the notes underneath.
THIN_EFFECTIVE_FRAMES = 50.0

#: The same caution, on the independent samples where the record has them:
#: the count below which `statistics.summarise` withholds a mean's error.
THIN_INDEPENDENT_SAMPLES = 10.0


#: What averages over a biased run's frames are, by the method.
OF_BIASED_FRAMES = {
    "metadynamics": (
        "Production was biased by metadynamics, so averages over its frames, each counted "
        "alike, are of the biased trajectory and not of the system at equilibrium."),
    "steered": (
        "Production was a steered pull, so averages over its frames describe the pulling. No "
        "average of the structure is one of the system at equilibrium."),
    "umbrella": (
        "This run is one window of an umbrella study, so its averages are of the system as its "
        "restraint held it."),
}

#: The averages the Convergence table and the slides give of the structure; the
#: temperature and the density of a biased run are its own.
STRUCTURAL = frozenset({"rmsd", "rg", "sasa"})

#: Beside a table with that column.
A_YES_SAYS = "A yes under equilibrated says that the frames averaged show no trend, and no more."

#: Beside a yes where the potential energy's check failed.
A_YES_IS_OF_ITS_OWN = (
    "A yes under equilibrated is said of that observable alone, over the frames averaged. The "
    "potential energy's trend among the checks below is over the whole run, the frames "
    "discarded included.")


#: The reason given for a record of another file's frames made before 2.6.2.
NOT_CHECKED_WHOSE = (
    "The analyses were made from a file not known to be the one this study saved, and the version "
    "that reweighted them did not check that its frames are this run's at the times they are "
    "given, so those averages are not shown. Analyse it again with this version.")


def weighted_by(project_root: Path | str) -> str | None:
    """How another file's frames were weighted: ``"checked"`` to be the run's,
    ``"unchecked"`` by a version that did not look, None where they were not."""
    record = _as_written(Path(project_root))
    if not record or not record.get("applies", True):
        return None
    return ("checked" if (record.get("provenance") or {}).get("frames_checked")
            else "unchecked")


def weighted_unchecked(project_root: Path | str) -> str | None:
    """The file, not the one the study saved, that a version before 2.6.2
    reweighted without looking whose frames it holds; else None."""
    import os

    from fastmdxplora.analysis.analyze import own_frames
    from fastmdxplora.config.recorded import _analysis_said, is_its_own

    root = Path(project_root).absolute()
    if weighted_by(root) != "unchecked":
        return None
    said = _analysis_said(root)
    read = said.get("trajectory_read_at") or said.get("trajectory_input")
    if not isinstance(read, str):
        return None
    try:
        own = own_frames(root)[0]
        if Path(read).is_absolute() and Path(read).is_file() and own.is_file() \
                and own.samefile(read):
            return None
        # A path typed relative is from a folder 2.6.1 does not name, but the
        # analyses' own folders are written as seen from the same one.
        wrote = next((Path(one["output_dir"]).parent.parent
                      for one in (said.get("results") or {}).values()
                      if isinstance(one, dict) and isinstance(one.get("output_dir"), str)), None)
        if not Path(read).is_absolute() and wrote is not None and not wrote.is_absolute():
            its_own = os.path.normpath(read) in {
                os.path.normpath(wrote / "simulation" / "production.dcd"),
                os.path.normpath(wrote / own.relative_to(root))}
        else:
            its_own = is_its_own(read, root, phases=("analysis",))
    except (OSError, RuntimeError, ValueError, AttributeError):
        return None
    # Where it cannot be told, the report says that (`frames_not_told`).
    return read if its_own is False else None


def read_within_the_study(project_root: Path | str) -> bool:
    """Whether the file the analyses read was in the study, by its record:
    where the study was then, wherever it is now."""
    from fastmdxplora.config.recorded import _analysis_said

    root = Path(project_root)
    said = _analysis_said(root.absolute())
    read, there = said.get("trajectory_read_at"), said.get("analysed_in")
    if not isinstance(read, str):
        return False
    homes = [root.absolute(), *([Path(there).parent] if isinstance(there, str) else [])]
    # Through links, as `analyze` judges it: one in the study to another's
    # trajectory is another's.
    return any(Path(read).resolve().is_relative_to(home.resolve()) for home in homes)


def biased_by(project_root: Path | str) -> str | None:
    """The method that biased the frames the analyses read, or None: none of a
    trajectory from outside the study, whatever the study in whose folder it is
    read. One inside it is the study's own, whole or a part."""
    from fastmdxplora.analysis.reweighted_averages import biasing_method
    from fastmdxplora.simulation.sampling_ask import made_elsewhere

    root = Path(project_root)
    try:
        if (not read_within_the_study(root) and made_elsewhere(root)
                # Weighted, its frames were found to be the run's.
                and weighted_by(root) != "checked"):
            return None
        # A script of one's own leaves its hills, and no marker of a method.
        return biasing_method(root / "analysis") or (
            "metadynamics" if record_access.is_file(root / "simulation" / "HILLS") else None)
    except (OSError, ValueError):
        return None


#: Actions that lay a bias as the run goes.
_LAID = ("METAD", "PBMETAD", "OPES_METAD", "OPES_METAD_EXPLORE", "OPES_EXPANDED", "EDS",
         "LOGMFD", "PIECEWISE")


def its_run_was_biased(project_root: Path | str) -> bool:
    """Whether a force that is not the force field's acted in the study's own
    production, whose energy the report gives whatever frames were analysed."""
    from fastmdxplora.analysis.reweighted_averages import biasing_method
    from fastmdxplora.report.biasing import _BIASES, bias_of

    root = Path(project_root)
    try:
        bias = bias_of(root / "simulation")
        return bool(biasing_method(root / "analysis")
                    or bias is not None and bias.named(*_BIASES, *_LAID))
    except (OSError, ValueError):
        return False


def _record_path(project_root: Path) -> Path:
    return (Path(project_root) / "analysis" / "reweighted"
            / "reweighted_averages.json")


def load_reweighted(project_root: Path) -> dict[str, Any] | None:
    """What the analysis phase computed, or None where no bias applied. Of
    another file's frames, weighted by a version that did not look whose they
    were, the reason alone: no page then gives its averages.

    Absent for plain MD, for a steered pull and for an umbrella window, and
    that absence is not a gap: none of those has a set of weights that
    recovers an equilibrium average, which the methods text already says.
    """
    record = _as_written(project_root)
    if record is None or weighted_unchecked(project_root) is None:
        return record
    return {**record, "applies": False, "quantities": [], "populations": [], "warnings": [],
            "reason": NOT_CHECKED_WHOSE}


def _as_written(project_root: Path) -> dict[str, Any] | None:
    """The record as the analysis wrote it."""
    import json

    path = _record_path(project_root)
    if not record_access.is_file(path):
        return None
    try:
        record = json.loads(record_access.read_text(path, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(record, dict):
        return None
    # A run whose only reweightable result is a clustering has populations
    # and no means. A biased run that cannot be reweighted at all has
    # neither, and is the case that most needs saying.
    if (not record.get("quantities") and not record.get("populations")
            and not record.get("populations_refused")
            and record.get("applies", True)):
        return None
    return record


def _number(value: Any, digits: int = 4) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if number != number:  # nan
        return "—"
    return f"{number:.{digits}g}"


def _with_spread(mean: Any, spread: Any, error: Any = None) -> str:
    """A mean, its standard error where one was computed, and the standard
    deviation of what it averages, said as one.

    The spread is never put after a ``±``: a ``±`` after a mean is read as
    its error, and the spread is the width of the reweighted distribution,
    which does not shrink with sampling. The ``±`` is the paired block
    bootstrap's standard error, where the analysis computed one.
    """
    text = _number(mean)
    try:
        number, err = float(mean), float(error)
    except (TypeError, ValueError):
        number, err = float("nan"), float("nan")
    if math.isfinite(number) and math.isfinite(err) and err >= 0.0:
        from fastmdxplora.statistics import with_its_error

        text = with_its_error(number, err)
    spread_text = _number(spread, 2)
    if text == "—" or spread_text == "—":
        return text
    return f"{text} (s.d. {spread_text})"


def _count(value: Any) -> str:
    """A count of frames or samples: whole from ten up, one decimal below,
    so 2445 does not print as 2.45e+03."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = float("nan")
    if not math.isfinite(number):
        return _number(None)
    return f"{number:.0f}" if abs(number) >= 10 else f"{number:.1f}"


def still_held(project_root: Path | None, record: dict[str, Any]) -> str | None:
    """What held the system and the weights do not take away, or None: they
    undo the hills alone. The wall that no frame was past is not named."""
    made = record.get("provenance") if isinstance(record.get("provenance"), dict) else {}
    walls = made.get("walls")
    from fastmdxplora.report.biasing import _BIASES, bias_of, unit_of

    bias = None if project_root is None else bias_of(Path(project_root) / "simulation")
    # A spring, or whatever else a script of one's own put beside the hills.
    others = [] if bias is None else sorted({action.name for action in bias.named(
        *(name for name in _BIASES if not name.endswith("_WALLS")))})
    if not isinstance(walls, list) and not others:
        # Weighted by a version that did not count them: from the script.
        return ("This run had a wall" if bias is not None
                and bias.named("UPPER_WALLS", "LOWER_WALLS") else None)
    frames = record.get("n_frames")
    said = [f"the run had PLUMED's {' and '.join(others)} beside the hills"] if others else []
    for wall in walls or []:
        if not isinstance(wall, dict) or wall.get("frames_past") == 0:
            continue
        past = wall.get("frames_past")
        name = wall.get("along")
        if name == "outside":
            said.append("a funnel held the ligand")
        elif isinstance(past, int) and isinstance(wall.get("at"), (int, float)):
            side = "above" if wall.get("side") == "upper" else "below"
            of = f"{past:,} of the {frames:,} frames" if isinstance(frames, int) else (
                f"{past:,} frames")
            unit = wall.get("unit") or (None if bias is None else unit_of(str(name), bias))
            at = f"{wall['at']:g}{f' {unit}' if unit else ''}"
            said.append(f"{of} were {side} the wall at {at} on `{wall.get('variable') or name}`")
        else:
            said.append(f"the run had a wall on `{name}`" if name else "the run had a wall")
    if not said:
        return None
    text = said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]
    return text[0].upper() + text[1:]


def _rests_on(record: dict[str, Any]) -> str:
    """What a reweighted mean rests on, in the words the record allows."""
    ess = record.get("effective_sample_size")
    frames = record.get("n_frames")
    said = f"{_count(ess)} weight-concentration effective frames of {frames}"
    independent = record.get("independent_samples")
    if isinstance(independent, (int, float)) and not isinstance(independent, bool):
        from fastmdxplora.statistics import independent_samples_said

        said += ", " + independent_samples_said(independent, about=True)
    return said


def reweighted_line(record: dict[str, Any] | None, analysis: str,
                    project_root: Path | None = None) -> str | None:
    """One line for an analysis's own section, leading with the correction.

    A reader who goes straight to the RMSD heading should not have to find
    another section to learn that the number above it is an average over a
    biased ensemble.
    """
    if not record:
        return None
    for item in record.get("quantities") or []:
        if item.get("analysis") != analysis:
            continue
        withheld = item.get("not_a_measurement")
        independent = record.get("independent_samples")
        if isinstance(independent, (int, float)) and independent < 1:
            # Printed bold as the equilibrium average, on less than one sample.
            return (f"**No reweighted mean is given**: the weights carry {_rests_on(record)}. "
                    "The table of averages after reweighting has the number they give. The "
                    f"average over the biased frames themselves is {_number(item.get('raw_mean'))}.")
        return (
            f"**Reweighted mean: {_with_spread(item.get('reweighted_mean'), item.get('reweighted_std'), item.get('reweighted_standard_error'))}**"
            + (", the equilibrium average," if still_held(project_root, record) is None
               else ", the average of the system as it was held (see the table),")
            + (" from too few independent samples to rely on,"
               if isinstance(independent, (int, float))
               and independent < THIN_INDEPENDENT_SAMPLES else "")
            # The table's section gives the counts, and the refusal its own.
            + (" recovered from the deposited bias. " if withheld else
               f" recovered from the deposited bias on {_rests_on(record)}. ")
            + (f"No error is given: {withheld} " if withheld else "")
            + f"The average over the biased frames themselves is "
            f"{_number(item.get('raw_mean'))}"
            f" ({_signed(item.get('shift_percent'))})."
        )
    return None


def _fraction(value: Any) -> str:
    """A population as a percentage, which is how occupancies are read."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if number != number:
        return "—"
    return f"{100.0 * number:.1f}%"


def _percent(value: Any) -> str:
    """Signed, because the direction the bias moved a number is the point."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if number != number:
        return "—"
    return f"{number:+.1f}%"


def _signed(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "change not available"
    if number != number:
        return "change not available"
    return f"{number:+.1f}% from reweighting"


def reweighted_section(project_root: Path,
                       record: dict[str, Any] | None = None, *,
                       report_dir: Path | None = None) -> str:
    """The corrected averages as a table, with what they rest on."""
    if record is None:
        record = load_reweighted(project_root)
    if not record:
        return ""

    # A biased run whose bias cannot be undone. There is no corrected number
    # to lead with, so what leads is the fact that these are not measurements
    # of the unbiased system -- which is the more important of the two things
    # this section exists to say.
    if not record.get("applies", True):
        return "\n".join([
            "### These averages are of a biased ensemble", "",
            record.get("reason", ""), "",
            "They are reported because they describe what the run did, and "
            "they are labelled because reported plainly they would read as "
            "properties of the system.", "",
        ])

    ess = record.get("effective_sample_size")
    converged = bool(record.get("converged", record.get("settled")))

    lines = ["### Averages after reweighting", ""]
    lines.append(
        "Production was biased, so the trajectory is not a Boltzmann "
        "ensemble and an average over its frames is not an estimate for the "
        "unbiased system. Each frame is weighted by exp((V − c(t))/RT), where V is the "
        "bias it was actually sampled under and c(t) is the Tiwary-Parrinello "
        "offset, which takes the deposited bias away. **The reweighted column "
        "is the corrected one; the biased column is shown so the size of the "
        "correction is visible.**")
    lines.append("")

    caution = ""
    independent = record.get("independent_samples")
    if ((isinstance(ess, (int, float)) and ess < THIN_EFFECTIVE_FRAMES)
            or (isinstance(independent, (int, float))
                and independent < THIN_INDEPENDENT_SAMPLES)):
        caution = (
            " These averages therefore rest on very few independent frames, "
            "and they and the standard deviations beside them are "
            "correspondingly uncertain.")
    explained = ""
    if isinstance(independent, (int, float)):
        explained = (
            " The first count says how evenly the weight is spread and treats "
            "every frame as independent; consecutive frames are correlated, "
            "so the second, the first divided by the statistical inefficiency "
            "of the collective variable, is what the averages rest on.")
    lines.append(
        f"The weights carry {_rests_on(record)}." + explained + caution)
    if not converged:
        from fastmdxplora.analysis.reweighted_averages import why_averages_are_provisional

        why = why_averages_are_provisional(record)
        lines.append("")
        lines.append(
            f"_These averages are provisional: {why['short']}. What that means for "
            "them is said below the table._"
            if why["averages"] in (record.get("warnings") or []) else f"_{why['averages']}_")
    lines.append("")

    held = still_held(project_root, record)
    if held:
        lines.append(
            f"**{held}, and the weights take away the bias of the hills alone.** These are "
            "averages of the system as it was held, not of one free of it.")
        lines.append("")
    lines.append(f"| Quantity | Reweighted ({'as held' if held else 'equilibrium'}) "
                 "| Biased trajectory | Change |")
    lines.append("| --- | --- | --- | --- |")
    withheld: list[str] = []
    for item in record.get("quantities") or []:
        lines.append(
            f"| {item.get('label', item.get('analysis', '—'))} "
            f"| {_with_spread(item.get('reweighted_mean'), item.get('reweighted_std'), item.get('reweighted_standard_error'))} "
            f"| {_with_spread(item.get('raw_mean'), item.get('raw_std'))} "
            f"| {_percent(item.get('shift_percent'))} |")
        if item.get("not_a_measurement"):
            label = item.get("label") or item.get("analysis") or "a quantity"
            withheld.append(f"{label}: {item['not_a_measurement']}")
    lines.append("")
    if any(item.get("reweighted_standard_error") is not None
           for item in record.get("quantities") or []):
        lines.append(
            "The ± is the standard error of the reweighted mean from a "
            "paired block bootstrap over values and weights; the s.d. is the "
            "width of the reweighted distribution.")
        lines.append("")
    for line in withheld:
        lines.append(f"- _No error on {line}_")
    if withheld:
        lines.append("")

    figure = (Path(project_root) / "analysis" / "reweighted"
              / "reweighted_averages.png")
    if figure.is_file():
        # Relative to the page it is written into, which is report/.
        where = os.path.relpath(figure, report_dir or Path(project_root) / "report")
        lines.append(f"![Effect of reweighting]({Path(where).as_posix()})")
        lines.append("")

    warnings = record.get("warnings") or []
    if warnings:
        for warning in warnings:
            lines.append(f"- _{warning}_")
        lines.append("")

    occupancies = record.get("populations") or []
    if occupancies:
        lines.append("#### State populations after reweighting")
        lines.append("")
        lines.append(
            "How often each conformational state was really visited. A "
            "population is a weighted count, so it corrects exactly as a "
            "mean does — and it is the quantity a bias distorts most, since "
            "escaping a well is what the bias is for.")
        lines.append("")
        for entry in occupancies:
            method = entry.get("method") or ""
            heading = (f"{entry.get('analysis', 'cluster')} — {method}"
                       if method else str(entry.get("analysis", "cluster")))
            lines.append(f"**{heading}**")
            lines.append("")
            lines.append("| State | Reweighted | Biased trajectory | Change |")
            lines.append("| --- | --- | --- | --- |")
            for state in entry.get("states") or []:
                lines.append(
                    f"| {state.get('label')} "
                    f"| {_fraction(state.get('reweighted_fraction'))} "
                    f"| {_fraction(state.get('raw_fraction'))} "
                    f"| {_percent(state.get('shift_percent'))} |")
            lines.append("")
            if entry.get("said"):
                # Labels of every k-th frame, each weighted by its own frame.
                lines.append(f"_{entry['said']}_")
                lines.append("")
        caveat = record.get("populations_caveat")
        if caveat:
            lines.append(f"_{caveat}_")
            lines.append("")
    # Labels whose frames' weights could not be read: said by name, with no
    # fraction given unweighted.
    for refusal in record.get("populations_refused") or []:
        if isinstance(refusal, dict) and refusal.get("said"):
            lines.append(f"- {refusal['said']}")
            lines.append("")

    # Said plainly rather than left to be inferred from the table's absence.
    lines.append(
        "_The dimensionality reduction is not reweighted: a projection is "
        "not an average, and the embedding it produces is one of the biased "
        "ensemble._")
    lines.append("")
    return "\n".join(lines)
