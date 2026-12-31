"""Which runs of a study are repeats of one measurement, and the error that
their spread gives.

A sweep of a setting and of seeds makes several runs at each value of the
setting. The written comparison, the Analysis page's table of runs, the
Compare page and the Agent read them here, so that none calls a difference
resolved that another does not.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from fastmdxplora.batch.aggregate import SEED_AXES, entry_of

__all__ = ["analysed_without_a_mean", "sets_of_repeats", "spread_of_one_run", "widened"]


def sets_of_repeats(runs: Sequence[dict[str, Any]], *,
                    values: str = "sweep_values") -> list[list[dict[str, Any]]]:
    """The runs that differ by nothing but a seed, or the model of an ensemble
    that they start from, together; in the order in which the first of each
    comes. ``values`` is where a run holds its swept values."""
    sets: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        swept = {axis: value for axis, value in (run.get(values) or {}).items()
                 if axis not in SEED_AXES}
        # A run whose study says nothing of what it was swept over is alone.
        named = [entry_of(run), swept] if run.get(values) else [str(run.get("run_id"))]
        sets.setdefault(json.dumps(named, sort_keys=True, default=str), []).append(run)
    return list(sets.values())


def analysed_without_a_mean(run: Path, analysis: str) -> bool:
    """Whether a run has the series of an analysis whose record gives no mean:
    it counts among its repeats as one that did not determine it, as the
    written comparison, which reads the series, counts it. A run without the
    analysis is not counted."""
    from fastmdxplora import record_access
    from fastmdxplora.batch.compare import _load_series, _run_analysis_dir

    path = _run_analysis_dir(run, analysis)
    if not path.is_file() or not record_access.can_read(path):
        return False
    series = _load_series(path)
    return series is not None and len(series) > 0


def widened(dof: int) -> float:
    """Student's t at one standard error: 1.84 for a spread of two runs, 1.32 for three."""
    from scipy.stats import norm, t

    return float(t.ppf(norm.cdf(1.0), dof))


def spread_of_one_run(
    sets: Sequence[Sequence[tuple[float, float | None]]],
    among: Sequence[Sequence[tuple[float, float | None]]] | None = None,
) -> list[float | None]:
    """The error of one run's mean in each set, as the runs' spread gives it,
    from each run's mean and its own standard error (None where it did not
    determine its mean).

    The standard deviation of the set's means, widened for a few runs
    (`widened`): twice the error is then passed by chance in about one
    comparison in twenty. A run alone in its set has no spread, and takes that
    of ``among`` (``sets`` where not given), all of its system's sets, whatever
    is swept, where there are any whose runs all determined their means: told
    apart from three others in 12% of trials with nothing to tell, and in 31% on
    its own error. 0 where nothing gives a spread, and None where a run of the
    set did not determine its mean, since a spread is an error only where each
    did (`aggregate`)."""
    whole = [np.array([mean for mean, _ in runs], dtype=float)
             for runs in (sets if among is None else among)
             if len(runs) > 1 and all(error is not None for _, error in runs)]
    dof = sum(len(means) - 1 for means in whole)
    others = (widened(dof) * float(np.sqrt(sum(np.var(means) * len(means)
                                               for means in whole) / dof)) if dof else 0.0)
    found: list[float | None] = []
    for runs in sets:
        n = len(runs)
        if not n or any(error is None for _, error in runs):
            found.append(None)
        else:
            found.append(widened(n - 1) * float(np.std([mean for mean, _ in runs], ddof=1))
                         if n > 1 else others)
    return found
