"""Cross-run comparison report for a sweep / multi-system study.

After a batch of runs completes, this module reads each run's analysis
outputs and produces a single comparison report at the batch root:

    <batch_output>/comparison/
        overlay_<analysis>.png        # all runs' curves on one axes
        trend_<analysis>.png          # summary scalar vs swept parameter
        comparison_summary.csv        # one row per run, summary scalars
        comparison_report.md          # the written report tying it together
        figures.json                  # what each figure was plotted from

Two complementary views are produced:

  - **Overlays** — for per-frame analyses (RMSD, Rg, Q-value, total SASA),
    every run's time series is drawn on one set of axes, labelled by its
    swept value, so divergence across the sweep is visible at a glance.
  - **Trends** — each run is reduced to a summary scalar (e.g. mean RMSD
    over the production trajectory) and plotted against the swept
    parameter, turning a directory of runs into a structure-property
    relationship.

The report degrades gracefully: analyses that didn't run, runs that
errored, and sweeps over non-numeric axes are handled without failing —
the report simply includes what it can and notes the rest.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from fastmdxplora.analysis.plotting import new_figure, save_figure
from fastmdxplora.utils.logging import get_logger
from fastmdxplora.batch.aggregate import SEED_AXES, entry_of, member_directory, read_member_findings
from fastmdxplora.batch.repeats import sets_of_repeats, spread_of_one_run
from fastmdxplora.statistics import WITHIN_ONE_RUN, with_its_error
from fastmdxplora.analysis.plotting import closes_what_it_opens as _closes_what_it_opens

logger = get_logger("compare")


# Per-frame scalar analyses worth overlaying. For each: the column of the
# .dat file that holds the per-frame value, a human label, and how to
# reduce the series to one summary scalar per run.
#
# Each entry: name -> (label, unit, summary_fn, summary_label)
_OVERLAY_ANALYSES: dict[str, tuple[str, str, str]] = {
    "rmsd":   ("RMSD", "nm", "mean"),
    "rg":     ("Radius of gyration", "nm", "mean"),
    "qvalue": ("Fraction of native contacts (Q)", "", "mean"),
    "sasa":   ("Total SASA", "nm²", "mean"),
}

_SUMMARY_FNS = {
    "mean": (np.nanmean, "mean"),
    "final": (lambda a: a[-1] if len(a) else np.nan, "final-frame"),
    "max": (np.nanmax, "max"),
}


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------
def _load_series(dat_path: Path) -> np.ndarray | None:
    """Load a per-frame 1-D series from an analysis .dat file.

    Many analyses write a single column (rmsd, qvalue); some write a
    leading index/extra columns (rg by_chain, sasa). This takes the last
    column as the per-frame scalar of interest when 2-D, which matches
    the convention that the primary quantity is the rightmost series.
    Returns None if the file is missing or unreadable.
    """
    if not dat_path.is_file():
        return None
    try:
        arr = np.loadtxt(dat_path)
    except Exception as exc:  # noqa: BLE001
        table = _of_each_frame(dat_path)
        if table is None:
            logger.debug("Could not read %s: %s", dat_path, exc)
        return table
    arr = np.asarray(arr, dtype=float)
    if arr.ndim == 0:
        return arr.reshape(1)
    if arr.ndim == 2:
        # Take the last column as the per-frame scalar.
        arr = arr[:, -1]
    return arr.ravel()


def _of_each_frame(dat_path: Path) -> np.ndarray | None:
    """The surface of each frame, from the table `sasa` writes: a total, or a
    row for each residue, which add up to it. None where the table holds no
    frames (a residue's average over them)."""
    import pandas as pd

    try:
        table = pd.read_csv(dat_path)
        if not {"frame", "sasa_nm2"} <= set(table.columns):
            return None
        return table.groupby("frame")["sasa_nm2"].sum().to_numpy(dtype=float)
    except Exception:  # noqa: BLE001 - not a table of frames
        return None


def _run_analysis_dir(run_output_dir: Path, analysis: str) -> Path:
    """Locate <run>/analysis/<analysis>/<analysis>.dat."""
    return run_output_dir / "analysis" / analysis / f"{analysis}.dat"


# ---------------------------------------------------------------------------
# Sweep-axis handling
# ---------------------------------------------------------------------------
def _primary_sweep_axis(manifest: dict[str, Any]) -> str | None:
    """Pick the sweep axis to use as the x-axis of trend plots.

    Uses the first axis in the sweep definition that is not a random seed.
    Returns None if there is no such axis (a multi-system batch with no
    parameter axes, or replicas, which differ only by seed or by the model
    of an ensemble they start from): a "trend" of a
    mean against the seed that drew the velocities is noise read as a
    relationship, and replicas are compared in their own section instead.
    """
    sweep = manifest.get("sweep") or {}
    return next((axis for axis in sweep if axis not in SEED_AXES), None)


#: The blocks whose method is asked which settings it has.
_BIASING_BLOCKS = ("simulation.metadynamics", "simulation.steered", "simulation.umbrella")


def _leaves(block: dict[str, Any], within: str = "") -> dict[str, Any]:
    """A block's settings by their paths, `variables[1].sigma` and
    `walls.upper`: two that differ in one of a pair were named by both whole."""
    found: dict[str, Any] = {}
    for name, value in block.items():
        path = f"{within}{name}"
        if isinstance(value, dict) and value:
            found.update(_leaves(value, f"{path}."))
        elif isinstance(value, list) and value and all(isinstance(one, dict) for one in value):
            for index, one in enumerate(value):
                found.update(_leaves(one, f"{path}[{index}]."))
        else:
            found[path] = value
    return found


def _blocks_said_shortly(runs: list[dict[str, Any]]) -> None:
    """Give each run, as ``swept_said``, what its swept blocks hold that
    another run's do not, for its label. A sweep of `metadynamics` blocks had
    each whole block in the legend and the table; and a setting the method does
    not have, which releases before 2.6.2 accepted and gave to no run, named
    the runs as though they had differed by it.
    """
    from fastmdxplora.report.document import _settings_no_run_used

    held = [run["sweep_values"] for run in runs if isinstance(run.get("sweep_values"), dict)]
    axes = {axis: [one.get(axis) for one in held] for axis in dict.fromkeys(
        axis for one in held for axis, value in one.items() if isinstance(value, dict))}

    def said(value: Any) -> str:
        return json.dumps(value, sort_keys=True, default=str)

    for axis, blocks in axes.items():
        if not all(isinstance(block, dict) for block in blocks):
            continue  # beside a run with none, a block is named whole
        blocks = [_leaves(block) for block in blocks]
        names = [name for name in dict.fromkeys(k for block in blocks for k in block)
                 if not str(name).startswith("_")
                 and len({said(block.get(name)) for block in blocks}) > 1]
        parts: dict[int, list[str]] = {}
        for run in runs:
            block = (run.get("sweep_values") or {}).get(axis)
            if not isinstance(block, dict):
                continue
            unused = (_settings_no_run_used(block, _short_axis(axis))
                      if axis in _BIASING_BLOCKS else [])
            block = _leaves(block)
            parts[id(run)] = [
                f"{name}={block[name]}" + (" (not used)" if name in unused else "")
                if name in block else f"{name} not set" for name in names]
        # Blocks that differ in all they hold are named by the first of it,
        # where that is enough to tell them apart.
        whole = {tuple(one) for one in parts.values()}
        cut = len(names) > 3 and len({one[:3] for one in whole}) == len(whole)
        for run in runs:
            if (said_of := parts.get(id(run))) is not None:
                run.setdefault("swept_said", {})[axis] = (
                    ", ".join(said_of[:3]) + f" and {len(names) - 3} more" if cut
                    else ", ".join(said_of) or "the same")


def _swept_said(run: dict[str, Any], axis: str) -> str:
    """A run's value on a swept setting, as it is named by."""
    shortly = (run.get("swept_said") or {}).get(axis)
    value = (run.get("sweep_values") or {}).get(axis, "")
    return str(value) if shortly is None else shortly


def _run_label(run: dict[str, Any], axis: str | None) -> str:
    """A short label for a run in legends — its swept value, or run id."""
    sv = run.get("sweep_values") or {}
    if axis and axis in sv:
        return _named_by(run, axis)
    if sv:
        said = [_named_by(run, k) for k in sv]
        return ", ".join([one for one in said if one != "the same"] or [
            str(run.get("run_id") or said[0])])
    return run.get("run_id", "run")


def _named_by(run: dict[str, Any], axis: str) -> str:
    """`temperature_K=310`; of a block, what sets it apart by itself."""
    if axis in (run.get("swept_said") or {}):
        return _swept_said(run, axis)
    return f"{_short_axis(axis)}={(run.get('sweep_values') or {})[axis]}"


def _alike_but_for(axis: str, run: dict[str, Any]) -> tuple[str, ...]:
    """What a run has besides its value on ``axis`` and its seed: its system
    and its values on the other swept settings. A trend is read among runs
    that have these alike: read across all of them, the first system at 1 bar
    was set against the second at 2 bar, as a change with the pressure."""
    values = run.get("sweep_values") or {}
    return (str(entry_of(run) or ""), *(
        _named_by(run, name) for name in values
        if name != axis and name not in SEED_AXES))


def _group_names(axis: str, runs: list[dict[str, Any]]) -> dict[tuple[str, ...], str]:
    """Each such set of runs by what sets it apart; one alone has no name."""
    groups = list(dict.fromkeys(_alike_but_for(axis, run) for run in runs))
    if len(groups) < 2:
        return dict.fromkeys(groups, "")
    apart = [at for at in range(len(groups[0])) if len({group[at] for group in groups}) > 1]
    return {group: ", ".join(group[at] for at in apart) for group in groups}


def _short_axis(axis: str) -> str:
    """`simulation.temperature_K` -> `temperature_K` for compact labels."""
    return axis.split(".")[-1]


def _axis_numeric_value(run: dict[str, Any], axis: str) -> float | None:
    """The run's value on `axis` as a float, or None if non-numeric/missing."""
    sv = run.get("sweep_values") or {}
    if axis not in sv:
        return None
    try:
        return float(sv[axis])
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class _AtAValue:
    """The runs at one value of the axis, read as one mean."""

    x: float
    mean: float
    #: The standard error of ``mean``; None where a run did not determine its own.
    error: float | None
    runs: int
    #: How many of them did not determine their mean.
    undetermined: int
    #: Whether any carries the note of the solute's own image.
    noted: bool


#: Each run's mean and its own error, by the set of repeats that it is in.
_Sets = list[list[tuple[float, "float | None"]]]


def _sets_of_its_system(
    run: dict[str, Any],
    analysis: str,
    runs: list[dict[str, Any]],
    per_run_means: dict[str, dict[str, dict[str, Any]]],
) -> _Sets:
    """The means of the runs of a run's system, a set for each setting."""
    found = []
    for made in sets_of_repeats([one for one in runs if entry_of(one) == entry_of(run)]):
        means = [per_run_means.get(one["run_id"], {}).get(analysis) for one in made]
        found.append([(mean["mean"], mean["error"]) for mean in means if mean is not None])
    return found


def _at_each_value(
    points: list[tuple[float, float, float | None, bool]],
    among: _Sets | None = None,
) -> list[_AtAValue]:
    """The runs at each value of the axis as one mean, from each run's value on
    it, mean, standard error, and whether it carries a note.

    Runs that differ by their seed alone are repeats of one measurement. One of
    the lowest value was set against one of the highest, whichever came first
    and last, so that two equal sets of three were called a change of twelve
    times its error, and a real one could be missed.

    The error of one run is the spread of the runs' means (`repeats.
    spread_of_one_run`, which every page reads) or the error that the runs give
    themselves, whichever is larger (as `aggregate.replica_error`); that of
    their mean is it over the square root of their number. No error where a run
    did not determine its mean. ``among``: all the sets of the system's
    runs, from which a run alone at its value takes its spread."""
    at: dict[float, list[tuple[float, float, float | None, bool]]] = {}
    for point in points:
        if np.isfinite(point[1]):
            at.setdefault(point[0], []).append(point)
    ordered = sorted(at.items())
    spreads = spread_of_one_run([[(run[1], run[2]) for run in runs] for _, runs in ordered], among)
    pooled = []
    for (x, runs), spread in zip(ordered, spreads):
        n, own = len(runs), [run[2] for run in runs if run[2] is not None]
        error = None if spread is None else max(
            spread, float(np.sqrt(np.mean(np.square(own))))) / n ** 0.5
        pooled.append(_AtAValue(x, float(np.mean([run[1] for run in runs])), error, n,
                                n - len(own), any(run[3] for run in runs)))
    return pooled


# ---------------------------------------------------------------------------
# Plotting
# ---------------------------------------------------------------------------
@_closes_what_it_opens()
def _overlay_plot(
    analysis: str,
    label: str,
    unit: str,
    series_by_run: list[tuple[str, np.ndarray, np.ndarray | None]],
    out_path: Path,
) -> Path | None:
    """Overlay every run's series on one axes: against time where every run
    recorded its clock, so runs saved at different intervals line up, and
    against the frame otherwise."""
    if not series_by_run:
        return None
    timed = all(times is not None for _, _, times in series_by_run)
    ylabel = f"{label} ({unit})" if unit else label
    fig, ax = new_figure(
        title=f"{label} across runs",
        xlabel="Time (ns)" if timed else "Frame",
        ylabel=ylabel,
    )
    for run_label, series, times in series_by_run:
        ax.plot(times if timed else np.arange(len(series)), series, label=run_label, alpha=0.9)
    ax.legend(title=None, loc="best", ncol=1 if len(series_by_run) <= 6 else 2)
    return save_figure(fig, out_path)


@_closes_what_it_opens()
def _trend_plot(
    analysis: str,
    label: str,
    unit: str,
    summary_label: str,
    axis: str,
    points: list[tuple[Any, ...]],
    out_path: Path,
    its_system: dict[str, _Sets] | None = None,
) -> Path | None:
    """Plot the mean at each value of the swept parameter, with its standard
    error where there is one: a difference between two points is only a trend
    where it is larger than the bars. Several runs at one value are one point
    of the line (`_at_each_value`), each run's own mean behind it."""
    # A fourth value names the runs a point is read among (`_group_names`);
    # ``its_system``, by that name, the sets of `_sets_of_its_system`.
    lines: dict[str, list[tuple[Any, ...]]] = {}
    for point in sorted(points, key=lambda p: p[0]):
        lines.setdefault(point[3] if len(point) > 3 else "", []).append(point)
    if not any(len({point[0] for point in line}) > 1 for line in lines.values()):
        return None
    ylabel = f"{summary_label} {label} ({unit})" if unit else f"{summary_label} {label}"
    fig, ax = new_figure(
        title=f"{label} vs {_short_axis(axis)}",
        xlabel=_short_axis(axis),
        ylabel=ylabel,
    )
    several = given = False
    for name, line in lines.items():
        pooled = _at_each_value([(p[0], p[1], p[2], False) for p in line],
                                (its_system or {}).get(name))
        several = several or any(at.runs > 1 for at in pooled)
        # No bar where there is no error: one of no length read as a small one.
        errors = [np.nan if at.error is None else at.error for at in pooled]
        given = given or bool(np.isfinite(errors).any())
        bars = ax.errorbar([at.x for at in pooled], [at.mean for at in pooled],
                           yerr=errors if np.isfinite(errors).any() else None, marker="o",
                           linewidth=1.4, capsize=3, label=name or None)
        if any(at.runs > 1 for at in pooled):
            ax.plot([p[0] for p in line], [p[1] for p in line], linestyle="none", marker="o",
                    markersize=3.5, alpha=0.45, color=bars.lines[0].get_color())
    if any(lines):
        ax.legend(fontsize=8)
    if several:
        # Under the axes' name, where no legend covers a point.
        ax.set_xlabel(f"{_short_axis(axis)}\n(line: mean of the runs"
                      + (" and its standard error" if given else "") + "; pale: each run)")
    return save_figure(fig, out_path)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def build_comparison_report(batch_output_dir: str | Path) -> Path | None:
    """Build the cross-run comparison report for a completed batch.

    Parameters
    ----------
    batch_output_dir : path
        The batch root directory containing ``batch_manifest.json`` and a
        ``runs/`` directory.

    Returns
    -------
    Path or None
        The path to the comparison report directory, or None if there was
        nothing to compare (fewer than two successful runs, or no analysis
        outputs were found).
    """
    root = Path(batch_output_dir)
    manifest_path = root / "batch_manifest.json"
    if not manifest_path.is_file():
        logger.debug("No batch_manifest.json at %s — skipping comparison.", root)
        return None

    with manifest_path.open(encoding="utf-8") as fh:
        manifest = json.load(fh)

    runs = [r for r in manifest.get("runs", []) if _completed(root, r)]
    if len(runs) < 2:
        logger.info(
            "Comparison report needs ≥2 runs that ended and were analyzed "
            "(found %d): none is written.",
            len(runs),
        )
        return None

    axis = _primary_sweep_axis(manifest)
    cmp_dir = root / "comparison"

    overlay_figs: dict[str, Path] = {}
    trend_figs: dict[str, Path] = {}
    summary_scalar_keys: list[str] = []
    plotted_from: dict[str, dict[str, Any]] = {}

    # First pass: each run's mean of each analysis. The one the analysis
    # recorded, over the frames after equilibration and with its standard
    # error; the mean of the whole series only where it recorded none. This
    # took the mean of every frame, equilibration included, and compared
    # runs on it without an error, so a trend was reported wherever two
    # numbers differed.
    per_run_scalars: dict[str, dict[str, float]] = {}
    per_run_means: dict[str, dict[str, dict[str, Any]]] = {}
    for run in runs:
        rid = run["run_id"]
        per_run_scalars[rid] = {}
        per_run_means[rid] = {}
        run_out = member_directory(root, run)
        recorded = read_member_findings(run_out)
        for analysis, (_label, _unit, summary_kind) in _OVERLAY_ANALYSES.items():
            mean = _recorded_mean(recorded.get(analysis))
            if mean is None:
                series = _load_series(_run_analysis_dir(run_out, analysis))
                if series is None or not len(series):
                    continue
                fn, _flabel = _SUMMARY_FNS[summary_kind]
                try:
                    mean = {"mean": float(fn(series)), "error": None, "discard": None,
                            "qualified": None, "recorded": False, "noted": None}
                except Exception:  # noqa: BLE001
                    continue
            per_run_means[rid][analysis] = mean
            per_run_scalars[rid][analysis] = mean["mean"]

    # Which analyses actually have data in ≥2 runs?
    analyses_present = [
        a for a in _OVERLAY_ANALYSES
        if sum(1 for rid in per_run_scalars if a in per_run_scalars[rid]) >= 2
    ]
    if not analyses_present:
        logger.info("No comparable analysis outputs found — skipping comparison.")
        return None

    runs = [dict(run) for run in runs]
    _blocks_said_shortly(runs)
    # There is something to compare — now create the report directory.
    cmp_dir.mkdir(parents=True, exist_ok=True)

    # Overlays + trends per present analysis.
    for analysis in analyses_present:
        label, unit, summary_kind = _OVERLAY_ANALYSES[analysis]
        _flabel = _SUMMARY_FNS[summary_kind][1]

        # Overlay: load each run's series again (cheap; keeps memory low).
        series_by_run: list[tuple[str, np.ndarray]] = []
        trend_points: list[tuple[float, float, float | None, str]] = []
        its_system: dict[str, _Sets] = {}
        among = _group_names(axis, runs) if axis is not None else {}
        overlaid: list[dict[str, Any]] = []
        trended: list[dict[str, Any]] = []
        for run in runs:
            rid = run["run_id"]
            run_out = member_directory(root, run)
            series = _load_series(_run_analysis_dir(run_out, analysis))
            if series is None or not len(series):
                continue
            times = _times(run_out, len(series))
            series_by_run.append((_run_label(run, axis), series, times))
            who = _the_run(root, run, axis, run_out)
            overlaid.append({**who, "frames": int(len(series)), "timed": times is not None})
            if axis is not None:
                xval = _axis_numeric_value(run, axis)
                if xval is not None and analysis in per_run_means.get(rid, {}):
                    mean = per_run_means[rid][analysis]
                    trend_points.append((xval, mean["mean"], mean["error"],
                                         among[_alike_but_for(axis, run)]))
                    its_system.setdefault(among[_alike_but_for(axis, run)], _sets_of_its_system(
                        run, analysis, runs, per_run_means))
                    trended.append({**who, "x": xval, "mean": mean["mean"],
                                    "error": mean["error"], "over": _over(mean),
                                    "said": with_its_error(mean["mean"], mean["error"])})

        if len({one[0] for one in series_by_run}) < len(series_by_run):
            # Two systems at one swept value: each by its run.
            series_by_run = [(who["run_id"], *one[1:])
                             for who, one in zip(overlaid, series_by_run)]
            for who in (*overlaid, *trended):
                who["label"] = who["run_id"]
        fig = _overlay_plot(
            analysis, label, unit, series_by_run,
            cmp_dir / f"overlay_{analysis}.png",
        )
        if fig is not None:
            overlay_figs[analysis] = fig
            plotted_from[fig.stem] = {
                "kind": "overlay", "analysis": analysis, "unit": unit,
                "against": "time" if all(r["timed"] for r in overlaid) else "frame",
                "runs": overlaid}

        if axis is not None:
            tfig = _trend_plot(
                analysis, label, unit, _flabel, axis, trend_points,
                cmp_dir / f"trend_{analysis}.png", its_system,
            )
            if tfig is not None:
                trend_figs[analysis] = tfig
                plotted_from[tfig.stem] = {
                    "kind": "trend", "analysis": analysis, "unit": unit,
                    "against": axis, "runs": trended}

    # Safety net: if figure generation produced nothing (e.g. every run
    # had a single frame), don't leave an empty directory behind.
    if not overlay_figs and not trend_figs:
        logger.info("No comparable analysis outputs found — skipping comparison.")
        try:
            cmp_dir.rmdir()
        except OSError:
            pass
        return None

    # Build the summary CSV.
    summary_scalar_keys = analyses_present
    csv_path = cmp_dir / "comparison_summary.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        header = ["run_id", "system"]
        if axis is not None:
            header.append(_short_axis(axis))
        for a in summary_scalar_keys:
            # Its image note (`image_note.said_short`), as the Analysis
            # page's CSV gives it: empty where the mean has none.
            header += [f"{a}_{_SUMMARY_FNS[_OVERLAY_ANALYSES[a][2]][1]}",
                       f"{a}_standard_error", f"{a}_frames_discarded", f"{a}_over",
                       f"{a}_noted"]
        writer.writerow(header)
        for run in runs:
            rid = run["run_id"]
            row: list[Any] = [rid, run.get("system", "")]
            if axis is not None:
                sv = run.get("sweep_values") or {}
                row.append(sv.get(axis, ""))
            for a in summary_scalar_keys:
                mean = per_run_means.get(rid, {}).get(a)
                if mean is None:
                    row += ["", "", "", "", ""]
                    continue
                row += [f"{mean['mean']:.6g}",
                        "" if mean["error"] is None else f"{mean['error']:.6g}",
                        "" if mean["discard"] is None else mean["discard"],
                        _over(mean), mean.get("noted") or ""]
            writer.writerow(row)

    _write_what_was_plotted(cmp_dir, plotted_from)

    # Build the Markdown report.
    md_path = cmp_dir / "comparison_report.md"
    _write_markdown(
        md_path, manifest, runs, axis,
        overlay_figs, trend_figs, summary_scalar_keys,
        per_run_means, csv_path, root,
    )

    logger.info("Wrote cross-run comparison report: %s", cmp_dir)
    return cmp_dir


def _free_energy_record(md_path: Path) -> dict[str, Any] | None:
    """The study's `pmf.json` as it can be read today, None without one."""
    from fastmdxplora.simulation.umbrella import free_energy_as_read

    study = md_path.parent.parent
    try:
        record = json.loads((study / "pmf.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return free_energy_as_read(study, record) if isinstance(record, dict) else None


def _umbrella_result(md_path: Path) -> tuple[Path | None, str | None] | None:
    """The study's free energy, and why there is none where there is none.

    Read from `pmf.json` rather than inferred from a figure being present.
    Checking only for the file meant a study that refused -- windows too far
    apart to overlap -- kept the previous run's plot and the report showed it
    as this study's result. A refusal and a figure are different outcomes,
    and only one of them has a picture.

    Returns `None` where these runs are not an umbrella study at all.
    """
    study = md_path.parent.parent
    record = _free_energy_record(md_path)
    if record is None:
        return None

    refused = record.get("refused")
    if refused:
        return None, str(refused)
    drawn = study / "free_energy" / "pmf" / "pmf.png"
    return (drawn if drawn.is_file() else None), None


def _umbrella_is_radial(md_path: Path) -> bool:
    """Whether the study's curve is along a distance between centres, so
    that its figure is W(r) and its binding free energy reads A(r): the
    record carries W(r) exactly there."""
    record = _free_energy_record(md_path)
    pmf = (record or {}).get("pmf")
    return isinstance(pmf, dict) and pmf.get("potential_of_mean_force_kjmol") is not None


def _umbrella_barrier(md_path: Path) -> str | None:
    """The study's barrier in one line, or that it was refused and why."""
    from fastmdxplora.simulation.umbrella import the_barrier_in_a_line

    record = _free_energy_record(md_path)
    if record is None:
        return None
    return the_barrier_in_a_line(record)


def _values_said(axis: str, values: Any, runs: list[dict[str, Any]]) -> str:
    """How many values of a swept setting the runs compared hold, beside how
    many the study asked for where some have no run."""
    asked = len(values)
    held = {json.dumps((run.get("sweep_values") or {}).get(axis), sort_keys=True, default=str)
            for run in runs if axis in (run.get("sweep_values") or {})}
    if held and len(held) < asked:
        return f"{len(held)} of the {asked} values swept"
    return f"{asked} value{'' if asked == 1 else 's'}"


def _completed(root: Path, run: dict[str, Any]) -> bool:
    """Whether a run ran to its end and was analyzed: by the study's record,
    and by its own. A report written again of a study whose runs had failed,
    been killed or never begun leaves each "ok", the report having been
    written."""
    from fastmdxplora.analysis.joining import piece_finished
    from fastmdxplora.replaced import analysis_finished
    from fastmdxplora.report.methods import stopped_after_ns
    from fastmdxplora.simulation.lengths import _segments

    if run.get("status") != "ok":
        return False
    folder = member_directory(root, run)
    if analysis_finished(folder / "analysis") is None:
        # None, or killed part-way: a run that wrote its manifest writes its
        # analysis's too. One with neither is read by what it holds.
        try:
            held = any((folder / "analysis").iterdir())
        except OSError:
            held = False
        if not held or (folder / "manifest.json").is_file():
            return False
    try:
        phases = json.loads((folder / "manifest.json").read_text(encoding="utf-8")).get("phases")
    except (OSError, ValueError, AttributeError):
        phases = None
    if any(isinstance(phase, dict) and phase.get("status") == "error"
           and phase.get("name") != "report"
           for phase in (phases if isinstance(phases, list) else [])):
        return False
    try:
        record = json.loads((folder / "simulation" / "simulation_parameters.json")
                            .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # Killed before writing it, where its last checkpoint is short of its
        # end, or it has none and its live record still says it is running.
        # Trajectories the run was given, or kept alone, have neither.
        ran = [piece / "simulation" for piece in (folder, *_segments(folder))]
        saved = [piece for piece in ran if (piece / "checkpoint.chk").is_file()]
        if saved:
            return piece_finished(saved[-1])
        try:
            live = json.loads((ran[-1] / "live_status.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return True
        return not isinstance(live, dict) or live.get("status") != "running"
    return not isinstance(record, dict) or stopped_after_ns(record, folder) is None


def _not_compared(manifest: dict[str, Any], compared: list[dict[str, Any]]) -> list[str]:
    """The runs that did not complete, named: a comparison of those that did
    read as the whole study's."""
    held = {run.get("run_id") for run in compared}
    left_out = [str(run.get("run_id")) for run in manifest.get("runs", [])
                if run.get("run_id") not in held]
    if not left_out:
        return []
    named = ", ".join(f"`{run}`" for run in left_out)
    return ["", (f"**{len(left_out)} run{'' if len(left_out) == 1 else 's'} did not complete "
                 f"and {'is' if len(left_out) == 1 else 'are'} not compared:** {named}.")]


def _umbrella_methods(root: Path, runs: list[dict[str, Any]],
                      record: dict[str, Any]) -> list[str]:
    """What the windows ran and how they were joined, for a methods section."""
    from fastmdxplora.report.biasing import windows_method_said

    versions = {str(phase["produced_by"]["environment"]["plumed"])
                for run in runs for phase in run.get("phases") or []
                if isinstance(phase, dict) and phase.get("name") == "simulation"
                and ((phase.get("produced_by") or {}).get("environment") or {}).get("plumed")}
    version = versions.pop() if len(versions) == 1 else None
    return windows_method_said(
        [(str(run.get("run_id")), member_directory(root, run)) for run in runs], record,
        plumed=None if version == "loaded" else version)


def _umbrella_preamble(
    free_energy: Path | None, refused: str | None = None, *,
    radial: bool = False, barrier: str | None = None,
) -> list[str]:
    """What the study measured, ahead of what its windows happened to do."""
    lines = [
        "## Free energy",
        "",
        "These runs are the windows of an umbrella study: one experiment "
        "sampled in pieces, each piece held at a different position along "
        "the coordinate by a spring. The result is the free energy, not the "
        "comparison that follows it.",
        "",
    ]
    if refused:
        # The refusal and nothing after it. A generic remedy was added here
        # -- "move them closer or soften the restraint" -- and the refusal
        # it followed said the opposite: four of five windows had slid off
        # their restraints, so a softer one makes the gap worse. The module
        # that computed the failure knows which failure it was; a sentence
        # written without that knowledge can only guess, and a guess printed
        # beside a diagnosis reads as though it carried equal weight.
        lines += ["**No free energy was computed for this study.** " + refused, ""]
    elif free_energy is not None:
        relative = Path("..") / free_energy.relative_to(
            free_energy.parent.parent.parent)
        lines += [f"![Potential of mean force]({relative.as_posix()})", ""]
        if barrier:
            lines += [f"**Barrier:** {barrier}", ""]
        if radial:
            lines += [
                "Along this distance the figure is the potential of mean "
                "force, W(r) = A(r) + 2kT ln r, flat where the two centres no "
                "longer interact, and its barrier and minima are read off it. "
                "The binding free energy is integrated from A(r) = -kT ln "
                "P(r), the distance's distribution with the room in each "
                "shell in it, which `pmf.json` saves beside W(r).",
                ""]
    return lines + [
        "The overlays and the table below describe each window\'s own "
        "restrained trajectory. They differ from one another because the "
        "restraints differ, which is the method working rather than a "
        "disagreement between runs -- a quantity that varies with the "
        "coordinate will vary across windows by construction, and its mean "
        "over a restrained window is not a property of the system.",
        "",
    ]


def _write_markdown(
    md_path: Path,
    manifest: dict[str, Any],
    runs: list[dict[str, Any]],
    axis: str | None,
    overlay_figs: dict[str, Path],
    trend_figs: dict[str, Path],
    summary_keys: list[str],
    per_run_means: dict[str, dict[str, dict[str, Any]]],
    csv_path: Path,
    root: Path | None = None,
) -> None:
    lines: list[str] = []
    lines.append("# Cross-run comparison report")
    lines.append("")
    if root is not None:
        from fastmdxplora.simulation.stopping import round_ended

        # Its runs each ended well and its rule's round did not: said
        # before the runs are compared as if the study had completed.
        ended = round_ended(root)
        if ended is not None:
            lines += [f"**{ended.label}.** {ended.as_text()}", ""]

    if root is not None:
        from fastmdxplora.setup.left_out import left_out_of, left_out_said

        said = {text for run in runs
                if (text := left_out_said(left_out_of(member_directory(root, run))))}
        lines += [line for text in sorted(said)
                  for line in (f"**The system simulated.** {text}", "")]

    # An umbrella study is one experiment sampled in pieces, not several
    # experiments. Its windows differ because each is held at a different
    # position by a spring, so a table of their mean RMSD and radius of
    # gyration is a table of the restraint schedule: on a stretched
    # tripeptide the radius rose monotonically with window index, 0.334 to
    # 0.369, and the report presented that as five runs disagreeing. Said
    # first, because a reader who takes the table at face value has been
    # misled by the time they reach any caveat below it.
    umbrella = _umbrella_result(md_path)
    if umbrella is not None:
        lines.extend(_umbrella_preamble(*umbrella,
                                        radial=_umbrella_is_radial(md_path),
                                        barrier=_umbrella_barrier(md_path)))
        from fastmdxplora.simulation.umbrella import (
            said_of_other_systems,
            said_of_starts_not_used,
        )

        systems = said_of_other_systems(_free_energy_record(md_path), md_path.parent.parent)
        if systems:
            lines += [f"**Windows of two systems.** {systems}", ""]
        starts = said_of_starts_not_used(_free_energy_record(md_path), md_path.parent.parent)
        if starts and "did not begin from the starts" not in str(umbrella[1]):
            lines += [f"**Where the windows began.** {starts}", ""]
        if root is not None:
            lines += _umbrella_methods(root, runs, _free_energy_record(md_path) or {})

    n = len(runs)
    sweep = manifest.get("sweep") or {}
    if sweep:
        axes_desc = ", ".join(
            f"`{_short_axis(k)}` ({_values_said(k, v, runs)})" for k, v in sweep.items()
        )
        lines.append(
            f"This study compared **{n} successful runs** over {axes_desc}."
        )
    else:
        lines.append(f"This study compared **{n} successful runs**.")
    lines.extend(_not_compared(manifest, runs))
    lines.append("")

    if root is not None and umbrella is None:
        lines.extend(_settings_that_differ(root, runs, axis, sweep))

    if axis is not None:
        lines.append(
            (f"Trend plots use **`{_short_axis(axis)}`** as the independent "
             "variable. " if trend_figs else "")
            + "Overlay plots show every run's per-frame trace on common axes."
        )
        lines.append("")

    if axis is not None and any(
            at.runs > 1 for analysis in trend_figs for group in _group_names(axis, runs)
            for at in _at_each_value(_means_on(axis, analysis, [
                run for run in runs if _alike_but_for(axis, run) == group], per_run_means))):
        lines += [f"**Runs at one `{_short_axis(axis)}`** are repeats of one measurement, and "
                  "their means are averaged. The standard error of that average comes from "
                  "how far apart the runs' means lie, widened for their small number (Student's "
                  "t: 1.84 times for two runs, 1.32 for three), or from the errors the runs give "
                  "themselves where those are larger. A run alone at its value takes the "
                  "spread of its system's runs at the other settings, where each of those "
                  "determined its mean, and its own error otherwise.", ""]

    # Per-analysis sections.
    for analysis in summary_keys:
        if analysis not in overlay_figs and analysis not in trend_figs:
            # In the summary alone: a heading here had nothing under it.
            continue
        label, unit, summary_kind = _OVERLAY_ANALYSES[analysis]
        flabel = _SUMMARY_FNS[summary_kind][1]
        lines.append(f"## {label}")
        lines.append("")
        if analysis in overlay_figs:
            lines.append(f"![{label} overlay]({overlay_figs[analysis].name})")
            lines.append("")
        if analysis in trend_figs:
            lines.append(f"![{label} trend]({trend_figs[analysis].name})")
            lines.append("")
            # A one-line quantitative takeaway from the trend.
            for group, name in _group_names(axis, runs).items():
                takeaway = _trend_takeaway(
                    analysis, label, flabel, unit, axis,
                    [run for run in runs if _alike_but_for(axis, run) == group],
                    per_run_means, runs,
                )
                if takeaway:
                    lines += [(f"**{name}.** " if name else "") + takeaway, ""]
                lines += _table_of_values(analysis, unit, axis, [
                    run for run in runs if _alike_but_for(axis, run) == group], per_run_means,
                    runs)

    # Summary table (inline, plus CSV pointer).
    lines.append("## Summary")
    lines.append("")
    header = ["Run"]
    if axis is not None:
        header.append(_short_axis(axis))
    header += [f"{flabel_of(a)} {_OVERLAY_ANALYSES[a][0]}"
               + (f" ({_OVERLAY_ANALYSES[a][1]})" if _OVERLAY_ANALYSES[a][1] else "")
               for a in summary_keys]
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|" + "|".join(["---"] * len(header)) + "|")
    whole = False
    an_error = False
    # The marked means: withheld by their runs' analyses, or by this version.
    qualified: set[bool] = set()
    noted: list[str] = []
    for run in runs:
        rid = run["run_id"]
        cells = [rid]
        if axis is not None:
            sv = run.get("sweep_values") or {}
            cells.append(_swept_said(run, axis) if axis in sv else "")
        for a in summary_keys:
            mean = per_run_means.get(rid, {}).get(a)
            if mean is None:
                cells.append("")
                continue
            cell = with_its_error(mean["mean"], mean["error"])
            an_error = an_error or "\u00b1" in cell
            if not mean["recorded"]:
                cell += " (all frames)"
                whole = True
            if mean["qualified"]:
                # One mark for a mean its run withheld, another for one this
                # version withholds: one footnote served both.
                since = bool(mean.get("by_this_version"))
                cell += " \u2021" if since else " \\*"
                qualified.add(since)
            if mean.get("noted"):
                cell += " \u2020"
                noted.append(f"{rid}, {_OVERLAY_ANALYSES[a][0]}: {mean['noted']}.")
            cells.append(cell)
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("Each mean is over the frames after equilibration, with its standard "
                 "error, as its run's analysis recorded it."
                 + (" Where a run recorded none, the mean of every frame is given and "
                    "marked (all frames)." if whole else "")
                 # The sentence only where a cell of the table carries an
                 # error, set as the cells were built.
                 + (" " + WITHIN_ONE_RUN if an_error else ""))
    if qualified:
        from fastmdxplora.statistics import MINIMUM_EFFECTIVE_SAMPLES

        # Said of a mean its run called determined as this version's verdict:
        # "the run's analysis found the series too short" was said of it.
        if False in qualified:
            from fastmdxplora.statistics import NOT_DETERMINED

            lines += ["", f"\\* Not determined, as the run's analysis found: {NOT_DETERMINED}. "
                          "The run's own report says which."]
        if True in qualified:
            lines += ["", f"\u2021 Not determined: its run called it determined on fewer "
                          f"than the {MINIMUM_EFFECTIVE_SAMPLES:g} independent samples this "
                          "version determines a mean on, and this version withholds it "
                          "(Analyze again to record this version's verdict)."]
    for line in noted:
        lines += ["", f"\u2020 {line}"]
    lines.append("")
    lines.append(f"Full table: `{csv_path.name}`.")
    lines.append("")
    if root is not None:
        lines.extend(_across_the_replicas(root))
        from fastmdxplora.simulation.stopping import stopping_section

        lines.extend(stopping_section(root, ended_said_above=True))

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def flabel_of(analysis: str) -> str:
    """Summary-function label for an analysis (used in table headers)."""
    return _SUMMARY_FNS[_OVERLAY_ANALYSES[analysis][2]][1]


def _means_on(
    axis: str,
    analysis: str,
    runs: list[dict[str, Any]],
    per_run_means: dict[str, dict[str, dict[str, Any]]],
) -> list[tuple[float, float, float | None, bool]]:
    """Each run's value on the axis, mean, its error, and whether it is noted."""
    found = []
    for run in runs:
        x = _axis_numeric_value(run, axis)
        mean = per_run_means.get(run["run_id"], {}).get(analysis)
        if x is not None and mean is not None:
            found.append((x, mean["mean"], mean["error"], bool(mean.get("noted"))))
    return found


def _pooled_on(axis: str, analysis: str, runs: list[dict[str, Any]],
               per_run_means: dict[str, dict[str, dict[str, Any]]],
               every: list[dict[str, Any]] | None) -> list[_AtAValue]:
    """The runs at each value of the axis (`_at_each_value`), of the study's
    ``every`` run."""
    among = _sets_of_its_system(runs[0], analysis, every or runs, per_run_means) if runs else None
    return _at_each_value(_means_on(axis, analysis, runs, per_run_means), among)


def _table_of_values(
    analysis: str,
    unit: str,
    axis: str | None,
    runs: list[dict[str, Any]],
    per_run_means: dict[str, dict[str, dict[str, Any]]],
    every: list[dict[str, Any]] | None = None,
) -> list[str]:
    """The mean at each value, where runs are read together: the points the
    trend figure joins. The summary holds each run's."""
    pooled = _pooled_on(axis, analysis, runs, per_run_means, every) if axis else []
    if len(pooled) < 2 or not any(at.runs > 1 for at in pooled):
        return []
    return [f"| {_short_axis(axis)} | runs | mean of the runs{f' ({unit})' if unit else ''} |",
            "|---|---|---|",
            *(f"| {at.x:g} | {at.runs} | {with_its_error(at.mean, at.error)}"
              + (f" ({at.undetermined} of {at.runs} not determined)" if at.undetermined else "")
              + " |" for at in pooled), ""]


def _trend_takeaway(
    analysis: str,
    label: str,
    flabel: str,
    unit: str,
    axis: str | None,
    runs: list[dict[str, Any]],
    per_run_means: dict[str, dict[str, dict[str, Any]]],
    every: list[dict[str, Any]] | None = None,
) -> str | None:
    """How a property differs between the ends of the sweep, and whether
    the difference is larger than its error: the ends' two standard errors
    combined, twice over. A difference within that is not called a trend.
    Several runs at an end are read together (`_at_each_value`)."""
    if axis is None:
        return None
    pooled = _pooled_on(axis, analysis, runs, per_run_means, every)
    if len(pooled) < 2:
        return None
    low, high = pooled[0], pooled[-1]
    unit_str = f" {unit}" if unit else ""
    # "RMSD" and "total SASA", not "rmsd".
    named = label if label[:2].isupper() else label[:1].lower() + label[1:]
    where = (f"From `{_short_axis(axis)}` {low.x:g} to {high.x:g}, the {flabel} {named}")
    several = max(low.runs, high.runs) > 1
    if several:
        where += (f" of the {low.runs} runs at each" if low.runs == high.runs else
                  f" of the runs at each ({low.runs} and {high.runs})")
    y_lo, e_lo, y_hi, e_hi = low.mean, low.error, high.mean, high.error
    change = y_hi - y_lo
    if e_lo is None or e_hi is None:
        without = low.undetermined + high.undetermined
        why = (f"{without} of the {low.runs + high.runs} runs did not determine "
               + ("its mean" if without == 1 else "their means")
               if several else "no standard error was recorded" if without == 2 else
               f"no standard error was recorded at {(low if e_lo is None else high).x:g}")
        return (f"{where} goes from {y_lo:.3g} to {y_hi:.3g}{unit_str}; {why}"
                + (", so the change is not judged." if several else " to judge the change by."))
    combined = float(np.hypot(e_lo, e_hi))
    bound = 2.0 * combined
    ends = f"{with_its_error(y_lo, e_lo)} to {with_its_error(y_hi, e_hi)}{unit_str}"
    # The change with its own error, to the place that error allows: to two
    # figures alone it read "a change of 0.1 nm" beside ends given to six.
    by = f"{with_its_error(abs(change), combined)}{unit_str}"
    if abs(change) > bound:
        direction = "increases" if change > 0 else "decreases"
        # An end whose solute saw its own image: the change may be that.
        who = "Both ends' means" if low.noted and high.noted else "One end's mean"
        biased = (f" {who} may be biased by the solute's own image (the note in the "
                  "summary), so the change may be that bias and not the setting."
                  if low.noted or high.noted else "")
        return (f"{where} {direction} from {ends}, a change of {by}, "
                "more than twice its error." + biased)
    return (f"{where} goes from {ends}: the change, {by}, is within "
            "twice its error, so these runs do not tell the two ends apart.")


def _times(run_out: Path, n: int) -> np.ndarray | None:
    """Each analysed frame's time in ns, as the analysis phase loaded the
    trajectory (strided, then sliced from `first`), or None where the run
    recorded no saving interval."""
    try:
        manifest = json.loads((run_out / "analysis" / "analysis_manifest.json")
                              .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    loaded = manifest.get("load_kwargs") if isinstance(manifest, dict) else None
    loaded = loaded if isinstance(loaded, dict) else {}
    interval = loaded.get("saving_interval_ps")
    if isinstance(interval, bool) or not isinstance(interval, (int, float)) or interval <= 0:
        return None
    stride = loaded.get("stride") if isinstance(loaded.get("stride"), int) else 1
    first = loaded.get("first") if isinstance(loaded.get("first"), int) else 0
    frames = (first + np.arange(n)) * max(stride, 1)
    return (frames + 1) * float(interval) / 1000.0


def _recorded_mean(findings: dict[str, Any] | None) -> dict[str, Any] | None:
    """The mean an analysis recorded (`findings.mean`), or None where it
    recorded none."""
    from fastmdxplora.image_note import note_of, said_short
    from fastmdxplora.statistics import too_few_by_these_rules, withheld_reason

    record = (findings or {}).get("mean") if isinstance(findings, dict) else None
    if not isinstance(record, dict):
        return None
    value = record.get("mean")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not np.isfinite(value):
        return None
    # Withheld as every page reads it (`statistics.withheld_reason`), and
    # then with no error: a mean an earlier version called determined had
    # its error beside the mark "Not determined", in the table, the CSV and
    # the trend.
    withheld = withheld_reason(record)
    error = record.get("standard_error")
    error = (float(error) if isinstance(error, (int, float)) and not isinstance(error, bool)
             and np.isfinite(error) and not withheld else None)
    discard = record.get("discard")
    return {"mean": float(value), "error": error,
            "discard": int(discard) if isinstance(discard, (int, float)) else None,
            "qualified": withheld, "recorded": True,
            # Withheld by this version, not by its run's analysis.
            "by_this_version": too_few_by_these_rules(record) is not None,
            # Its image note (`image_note`), said beside it in the table.
            "noted": said_short(note_of(record)) or None}


#: Where a run was made and what it read of its own, not what it simulated.
_NOT_OF_THE_PHYSICS = frozenset({
    "simulation.device_index", "simulation.platform", "simulation.live_telemetry",
    "analysis.trajectory", "analysis.topology",
})


def _never_reached_the_run(config: dict[str, Any]) -> set[str]:
    """The settings of a recorded biasing block that its method does not have."""
    from fastmdxplora.report.document import _settings_no_run_used

    simulation = config.get("simulation")
    return {f"simulation.{name}.{setting}"
            for name in ("metadynamics", "steered", "umbrella")
            if isinstance(simulation, dict) and isinstance(simulation.get(name), dict)
            for setting in _settings_no_run_used(simulation[name], name)}


def _series_of_code(names: list[str]) -> str:
    quoted = [f"`{name}`" for name in names]
    return quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + " and " + quoted[-1]


def _settings_that_differ(root: Path, runs: list[dict[str, Any]], axis: str | None,
                          sweep: dict[str, Any]) -> list[str]:
    """The settings the runs were given that are not the same in all of them,
    besides those the study sweeps and their seeds, each with its values: a
    system's own block is not a sweep, and two systems run at 340 and 300 K
    were set side by side with no word of it."""
    from fastmdxplora.batch.aggregate import SEED_AXES
    from fastmdxplora.config.diff import (WORKED_OUT_BY_THE_RUN, config_of, differences,
                                         settings_of)
    from fastmdxplora.config.loader import same_setting
    from fastmdxplora.gui.exploration import value_said
    from fastmdxplora.refusals import CodedError

    held: list[tuple[str, dict[str, Any]]] = []
    for run in runs:
        try:
            config, _ = config_of(member_directory(root, run))
        except (CodedError, OSError, ValueError):
            continue  # an old run, or its record lost: nothing is said of it
        held.append((str(run.get("run_id", "")), config))
    if len(held) < 2:
        return []
    told = set(SEED_AXES).union(*(same_setting(str(name)) | {str(name)} for name in sweep))
    follows = (WORKED_OUT_BY_THE_RUN if told & {"setup.forcefield", "setup.force_field"}
               else frozenset())  # the cutoff and the switch a force field brings
    named: list[str] = []
    for _label, config in held[1:]:
        for one in differences(held[0][1], config):
            if (one.setting in named or one.setting in told or one.where_only
                    or one.unrecorded or one.setting.startswith(("systems", "execution"))
                    or one.setting in _NOT_OF_THE_PHYSICS or one.setting in follows
                    or same_setting(one.setting) & set(named)
                    or (one.setting == "simulation.prepared_from"
                        and "simulation.setup_from" in named)):
                continue
            named.append(one.setting)
    flat = [(label, settings_of(config)) for label, config in held]
    if all(one.get("setup.temperature_K") == one.get("simulation.temperature_K")
           for _label, one in flat):
        # Filled from the run's own temperature, which is said.
        named = [name for name in named if name != "setup.temperature_K"]
    if len({frozenset(map(str, one.get("analysis.include") or ())) - {"image_check"}
            for _label, one in flat}) == 1:
        # The image check joins any plan, so a run carried on may not list it.
        named = [name for name in named if name != "analysis.include"]
    # Written, and never given to PLUMED: a study before 2.6.2 whose runs were
    # to differ in a hill's height had `height: 2.0` and `3.0`, and all at 1.2.
    unused = [name for name in dict.fromkeys([*map(str, sweep), *named])
              if any(name in _never_reached_the_run(config) for _label, config in held)]
    named = [name for name in named if name not in unused]
    said_unused = ([
        f"**{_series_of_code(unused)} {'was' if len(unused) == 1 else 'were'} recorded and never "
        "used.** The method has no such setting, and the version that ran these accepted it, so "
        f"the runs do not differ in {'it' if len(unused) == 1 else 'them'}. What biased each run "
        "is in the Methods of its own report.", ""] if unused else [])
    if not named:
        return said_unused
    lines = [*said_unused, "**The runs did not have the same settings.** What differs between them below "
             "is not of " + ("the system" if axis is None else f"`{_short_axis(axis)}`")
             + " alone where one of these differs:", "", "| Setting | Values |", "|---|---|"]
    for setting in named:
        by_value: dict[str, list[str]] = {}
        for label, settings in flat:
            value = settings.get(setting)
            if isinstance(value, float):
                value = float(f"{value:.12g}")
                value = int(value) if value.is_integer() else value
            elif isinstance(value, (list, tuple)):
                value = ", ".join(map(str, value))
            said = "not set" if value is None else " ".join(value_said(setting, value).split())
            by_value.setdefault(said, []).append(label)
        lines.append(f"| `{setting}` | " + "; ".join(
            f"{said.replace('|', chr(92) + '|')} ("
            + (", ".join(labels) if len(labels) <= 4 else f"{len(labels)} runs") + ")"
            for said, labels in by_value.items()) + " |")
    lines.append("")
    return lines


def _the_run(root: Path, run: dict[str, Any], axis: str | None,
             run_out: Path) -> dict[str, Any]:
    """A run as a comparison figure names it: its label, where it is, and
    the release that analysed it, from its own Manifest."""
    import os

    analysed_by = None
    try:
        record = json.loads((run_out / "manifest.json").read_text(encoding="utf-8"))
        for phase in record.get("phases") or []:
            if isinstance(phase, dict) and phase.get("name") == "analysis":
                made = phase.get("produced_by")
                analysed_by = made.get("version") if isinstance(made, dict) else None
    except (OSError, ValueError, AttributeError):
        pass
    where = os.path.relpath(run_out.resolve(), root.resolve())
    return {"run_id": run.get("run_id"), "label": _run_label(run, axis),
            "path": Path(where).as_posix(), "analysed_by": analysed_by}


def _write_what_was_plotted(cmp_dir: Path, figures: dict[str, dict[str, Any]]) -> None:
    """Each figure's runs, the release that analysed each, and the release
    that plotted them, for the chip the GUI puts under the figure. Written
    as the figures are, so it says what they were plotted from even after a
    run is analysed again."""
    import platform
    from datetime import datetime, timezone

    from fastmdxplora import __version__

    record = {"version": __version__, "host": platform.node() or None,
              "made": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "figures": figures}
    try:
        (cmp_dir / "figures.json").write_text(json.dumps(record, indent=2, default=str),
                                              encoding="utf-8")
    except OSError as exc:
        logger.warning("Could not record what the comparison's figures were plotted "
                       "from: %s", exc)


def _over(mean: dict[str, Any]) -> str:
    """What a mean in the table is over, for the CSV."""
    return "after equilibration" if mean["recorded"] else "all frames"


def _across_the_replicas(root: Path) -> list[str]:
    """For replicas (`batch.aggregate.how_replicas_differ`): the spread of their means
    against the error each run estimated for itself, which is the only check
    a single run's error gets (`fastmdxplora.batch.aggregate`)."""
    from fastmdxplora.batch.aggregate import aggregate_members

    try:
        summary = aggregate_members(root)
    except Exception:  # noqa: BLE001 - the comparison stands without it
        return []
    if summary.get("refused") or not summary.get("replicas"):
        return []
    try:
        # The replicas' means were written again from the start they share:
        # each run's report from its records as they now are, here too, as
        # `FastMDXplora.compare()` builds this after runs are run again.
        from fastmdxplora.batch.explorer import write_the_reports_again

        write_the_reports_again(root)
    except Exception as exc:  # noqa: BLE001 - the comparison stands without it
        logger.warning("The runs' reports were not written again: %s", exc)
    lines = ["## Across the replicas", "",
             f"These runs are {str(summary.get('why')).removeprefix('the members are ')}. That "
             "spread is set here against the error each run estimated for itself.", "",
             "| Analysis | mean of the means | spread of the means | error each run estimated |",
             "|---|---|---|---|"]
    from fastmdxplora.image_note import replicas_said

    said, noted = [], []
    for name, entry in summary.get("analyses", {}).items():
        predicted = entry.get("predicted_standard_error")
        # Replicas share the box: a mean of means whose replicas' means may
        # be biased by the solute's own image is marked, and said below.
        note = replicas_said([row.get("solute_image") for row in entry.get("members") or []
                              if isinstance(row, dict)])
        mark = " \u2020" if note else ""
        lines.append(
            f"| {name} | {entry['mean_of_means']:.4g}{mark} | "
            f"{entry['spread_of_means']:.2g} | "
            + ("" if predicted is None else f"{predicted:.2g}") + " |")
        if note:
            noted.append(f"\u2020 {name}: {note}.")
        if entry.get("calibration"):
            said.append(f"**{name}.** {entry['calibration']}")
    lines.append("")
    for sentence in noted + said:
        lines += [sentence, ""]
    return lines
