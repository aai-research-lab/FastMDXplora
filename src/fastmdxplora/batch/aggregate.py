"""One table from a campaign's members, and what their spread means.

A campaign leaves each member in its own directory with its own analyses.
Reading them is arithmetic; knowing what the spread across them measures is
not, and it is the whole of why this exists.

**Replicas and variants are opposites, and they look identical on disk.**
Members that differ only by random seed, or that start from different
models of one ensemble, are repeats of one measurement, so
the spread of their means is the error on it. Members that differ by
system, mutation or parameter are different measurements, so the spread
between them is the result. Averaging the second kind reports a mutant
series' biology as noise; quoting the first kind as a finding reports noise
as biology. This tells them apart from the campaign's own sweep record
rather than from the shape of the numbers, and says which it decided.

**Replicas are what makes a reported uncertainty checkable.** Every recorded
mean carries a standard error estimated from one trajectory's
autocorrelation. Ten trajectories give the same quantity a second way, as
the spread of ten means, and the two should agree. Where the single-run
estimate is much the smaller, the run was too short to see its own
correlation time and the error bars it printed were too tight. That
comparison is only available to a seed sweep, which is why it is reported
only there.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

import numpy as np

__all__ = [
    "SEED_AXES",
    "aggregate_members",
    "batch_manifest",
    "entry_of",
    "runs_are_replicas",
    "finished_members",
    "how_replicas_differ",
    "member_directory",
    "read_member_findings",
    "replica_error",
    "spread_against_own",
]

#: Sweep axes that make members repeats rather than different studies.
#: Written out rather than matched on the word "seed", because a study
#: sweeping something merely named seed-like is not replicating anything.
SEED_AXES = frozenset({
    "simulation.random_seed",
    "random_seed",
    # Prepared from different random placements of hydrogens and ions,
    # and otherwise the same study: repeats of one measurement.
    "setup.random_seed",
    # Prepared from different models of one ensemble: the same molecule
    # started from different structures, which is what independent starts
    # are.
    "setup.model",
})

#: The confidence at which the replicas' spread is set against the error
#: the runs predicted (`calibration_factor`).
CALIBRATION_CONFIDENCE = 0.95


def calibration_factor(replicas: int) -> float:
    """How far past the predicted error the sample standard deviation of
    ``replicas`` means passes by chance in 2.5% of studies: the upper end
    of its 95% interval, as a multiple of the true one, rounded up to two
    figures.

    For n values sampled from a normal distribution of standard deviation
    sigma, (n - 1) s^2 / sigma^2 follows a chi-squared distribution with
    n - 1 degrees of freedom (Cochran's theorem; the usual interval for a
    standard deviation, e.g. NIST/SEMATECH e-Handbook of Statistical
    Methods, section 7.2.3), so s / sigma passes
    sqrt(chi2_0.975(n - 1) / (n - 1)) in 2.5% of studies: 2.3 for 2
    replicas, 2.0 for 3, 1.7 for 5, 1.5 for 10. The prediction is taken as
    sigma; it is itself an estimate, so a spread past the factor is the
    most this rule can say. Rounded up, so the words and the verdict use
    one number and a false alarm stays at 2.5% or less."""
    from scipy.stats import chi2

    dof = max(int(replicas) - 1, 1)
    upper = (1.0 + CALIBRATION_CONFIDENCE) / 2.0
    exact = (chi2.ppf(upper, dof) / dof) ** 0.5
    places = 1 - math.floor(math.log10(exact))
    return math.ceil(exact * 10 ** places - 1e-9) / 10 ** places


def member_directory(batch_dir: str | Path, run: dict[str, Any]) -> Path:
    """Where a member's results are: relative to the batch where the
    manifest says so and the folder is there, so a campaign that was moved
    or copied reads its own members; otherwise the path recorded. A
    campaign moved without that record found every member missing, or, with
    another campaign at the old path, read that one's."""
    from fastmdxplora import record_access

    # Through `record_access`: held to the study where the read is (the
    # Compare page), a folder linked out of it is not looked into.
    root = Path(batch_dir)
    relative = run.get("output_dir_relative")
    run_id = run.get("run_id")
    for inside in ((root / str(relative)) if relative else None,
                   (root / "runs" / str(run_id)) if run_id else None):
        if inside is None:
            continue
        if record_access.is_dir(inside):
            return inside
        if os.path.lexists(inside):
            # There, and its read refused (a link out of the study): the
            # member is this one, not read and named so, rather than the
            # path recorded when it ran, which is outside the study too
            # and could only be said "an unavailable record".
            return inside
    return Path(str(run.get("output_dir", "")))


def read_member_findings(run_dir: str | Path) -> dict[str, dict[str, Any]]:
    """Every analysis's findings in one member, keyed by analysis name."""
    from fastmdxplora import record_access

    root = Path(run_dir)
    out: dict[str, dict[str, Any]] = {}
    # Through `record_access`: held to the study where the read is (the
    # Compare page), as pathlib elsewhere.
    for options in sorted(record_access.glob(root, "analysis/*/options.json")):
        try:
            record = json.loads(record_access.read_text(options, encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        name = record.get("analysis") or options.parent.name
        findings = record.get("findings")
        if isinstance(findings, dict):
            out[str(name)] = findings
    return out


def batch_manifest(batch_dir: str | Path) -> dict[str, Any]:
    """A campaign's manifest, read through `record_access`: held to the
    study where the read is (the Compare page), as pathlib elsewhere.
    Raises OSError or ValueError where it cannot be read."""
    from fastmdxplora import record_access

    manifest = json.loads(record_access.read_text(Path(batch_dir) / "batch_manifest.json",
                                                  encoding="utf-8"))
    if not isinstance(manifest, dict):
        from fastmdxplora.refusals import StudyError

        raise StudyError("The campaign's batch_manifest.json is not an object.",
                         code="batch.manifest.invalid")
    return manifest


def _finished(root: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The campaign's manifest and its members that finished."""
    manifest = batch_manifest(root)
    return manifest, [r for r in manifest.get("runs", []) if r.get("status") == "ok"]


def finished_members(batch_dir: str | Path) -> tuple[list[tuple[str, Path]], bool, str]:
    """The members of a campaign that finished, each its run's id and its
    folder; whether they are replicas, and why that was decided, from its
    manifest as :func:`aggregate_members` reads it. Raises OSError or
    ValueError where the manifest cannot be read."""
    root = Path(batch_dir)
    manifest, runs = _finished(root)
    replicas, why = _members_are_replicas(manifest)
    return ([(str(run.get("run_id") or ""), member_directory(root, run)) for run in runs],
            replicas, why)


def replica_error(means: Any, own: float | None) -> float | None:
    """The standard error of one replica's mean: the spread of the
    replicas' means (sample standard deviation, ``spread_of_means``), since
    replicas are repeats of one measurement and
    their spread is its error; or the run's own error where that is the
    larger, since a spread of few replicas can fall short of it by chance
    and a run's error is never narrowed by its repeats. None where fewer
    than two means give a spread. The one error a difference between two
    replicas is set against (the Compare page) as here."""
    values = np.asarray([m for m in means], dtype=float)
    values = values[np.isfinite(values)]
    if values.size < 2:
        return None
    spread = float(np.std(values, ddof=1))
    mine = _finite_or_none(own)
    return max(spread, mine) if mine is not None and mine > 0 else spread


def spread_against_own(means: Any, errors: Any) -> dict[str, Any] | None:
    """Replicas' spread set against the errors the runs estimated for
    themselves, the one check a single run's error gets: ``observed``, the
    spread of their means (sample standard deviation); ``predicted``, the
    mean of the errors given (each above zero); their ``ratio``; and
    ``too_tight``, the spread past ``factor`` times the prediction
    (`calibration_factor` of the number of means), so the errors the runs
    printed are too tight. Of two
    replicas whose own errors are all there is to set them against (the
    Compare page) as of all of a study's (`aggregate_members`). None where
    there are fewer than two means or no error of their own."""
    values = np.asarray([m for m in means], dtype=float)
    given = [float(e) for e in errors if e is not None and np.isfinite(e) and e > 0]
    if values.size < 2 or not given:
        return None
    observed = float(np.std(values, ddof=1))
    predicted = float(np.mean(given))
    factor = calibration_factor(values.size)
    return {"observed": observed, "predicted": predicted, "ratio": float(observed / predicted),
            "too_tight": observed > factor * predicted,
            "factor": factor, "replicas": int(values.size)}


def how_replicas_differ(axes: Any, *, models: Any = None,
                        as_participle: bool = False) -> str:
    """How a study's replicas differ, as every page and record says it,
    from the axes they were swept over: "that differ only by random seed"
    ("differing only by random seed" as a participle), or, where they were
    prepared from different models of an ensemble (`setup.model`),
    "started from different models of the ensemble" (the models named where
    ``models`` gives them), with a seed of its own each where a seed was
    swept too. Read after "runs" or "replicas"."""
    axes = {str(axis) for axis in axes or ()}
    if "setup.model" in axes:
        said = "started from " + (
            "models " + ", ".join(str(m) for m in models) + " of the ensemble" if models
            else "different models of the ensemble")
        if axes & (SEED_AXES - {"setup.model"}):
            said += ", each with a seed of its own"
        return said
    return "differing only by random seed" if as_participle else "that differ only by random seed"


def entry_of(run: dict[str, Any]) -> str | None:
    """The system a run is of, by its entry in the study: two entries may give
    one structure, prepared two ways. Its run is named by it (`acid__seed-1`)."""
    entry, named, _swept = str(run.get("run_id") or "").partition("__")
    return entry if named else run.get("system") or run.get("structure")


def runs_are_replicas(runs: list[dict[str, Any]], axes: Any) -> bool:
    """Whether a study's runs repeat one estimate: swept over nothing but
    seeds, or the models of an ensemble, and all of one system."""
    return (bool(axes) and set(axes) <= SEED_AXES
            and len({entry_of(run) for run in runs if isinstance(run, dict)} - {None}) <= 1)


def _members_are_replicas(manifest: dict[str, Any]) -> tuple[bool, str]:
    """Whether the campaign repeated one study or compared several."""
    sweep = manifest.get("sweep") or {}
    axes = set(sweep)
    # Those it plans, where it says: a run not yet made is not in its `runs`.
    systems = {entry_of(run) for run in manifest.get("planned") or manifest.get("runs") or []}
    systems.discard(None)

    if len(systems) > 1:
        return False, (
            f"the members cover {len(systems)} different systems, so the "
            "spread between them is what the campaign set out to compare"
        )
    if not axes:
        return False, (
            "the campaign has no sweep axis, so there is nothing saying the "
            "members are repeats of one another"
        )
    if axes <= SEED_AXES:
        return True, (
            f"the members are replicas {how_replicas_differ(axes)}, so they are "
            "repeats of one estimate, and the spread of their means is its error once each "
            "run has determined its own mean"
        )
    return False, (
        "the members differ by "
        + ", ".join(sorted(axes))
        + ", so the spread between them is a result rather than an error"
    )


def _spread_not_an_error(unbacked: int, runs: int, said_so: int = 0, *,
                         withheld: int = 0, one_structure: bool = True,
                         changed: int = 0) -> str:
    """Why replicas' spread is not yet their error: ``unbacked`` of the
    ``runs`` did not determine their own mean, ``said_so`` of them by saying
    their mean is not a measurement (an error of their own given or not),
    ``withheld`` by a mean this version withholds that the run called
    determined on too few independent samples
    (`statistics.too_few_by_these_rules`), the rest by giving no error of
    their own. "It said its mean is not determined" was said of a run that
    called its mean determined. ``changed`` of those that said so were somewhere
    else until just before the frames averaged."""
    from fastmdxplora.statistics import MINIMUM_EFFECTIVE_SAMPLES

    which = (f"None of the {runs} replicas determined its own mean" if unbacked == runs
             else f"{unbacked} of the {runs} replicas did not determine "
                  f"{'its' if unbacked == 1 else 'their'} own mean")
    plain = unbacked - said_so - withheld
    rule = f"on fewer than {MINIMUM_EFFECTIVE_SAMPLES:g} independent samples"
    if withheld:
        # Its run called it determined: not a replica that did not determine
        # its mean, which the lead said beside "it called determined".
        which = (f"None of the {runs} replicas' means is determined" if unbacked == runs
                 else f"{unbacked} of the {runs} replicas' means "
                      f"{'is' if unbacked == 1 else 'are'} not determined")
    if withheld and withheld == unbacked:
        whose = (f"The {runs} replicas' means" if unbacked == runs
                 else f"{unbacked} of the {runs} replicas' means")
        how = (f"{whose}, which {'its run' if unbacked == 1 else 'their runs'} called "
               f"determined, this version withholds {rule}")
        which = ""
    elif not said_so and not withheld:
        how = " with an error of its own"
    else:
        parts = []
        if said_so:
            parts.append("it said its mean is not determined" if unbacked == 1
                         else "each said its mean is not determined" if said_so == unbacked
                         else f"{said_so} said {'its' if said_so == 1 else 'their'} mean is "
                              "not determined")
        if withheld:
            parts.append(f"this version withholds the {'mean' if withheld == 1 else 'means'} "
                         f"{withheld} of them called determined {rule}")
        if plain:
            parts.append(f"{plain} gave no error of {'its' if plain == 1 else 'their'} own")
        how = ": " + (parts[0] if len(parts) == 1
                      else ", ".join(parts[:-1]) + ", and " + parts[-1])
    begun = "begun from one structure, " if one_structure else ""
    because = []
    if unbacked > changed:
        because.append(f"{begun}runs too short to resolve their correlation time are not yet "
                       "independent samples")
    if changed:
        because.append(("a run that was" if changed == 1 else "runs that were")
                       + " somewhere else until just before the frames averaged can "
                       + ("" if changed == 1 else "each ") + "be caught in one state")
    return (f"{which}{how}, so their spread is not yet an "
            f"error: {'; and '.join(because)}.")


def _finite_or_none(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def _share_the_start(root: Path, runs: list[dict[str, Any]]) -> None:
    """Replicas' means from the start they share, as the stopping rule takes
    them (:func:`fastmdxplora.simulation.stopping.share_the_start`): each
    run's own equilibration detection keeps a little of the relaxation they
    share from their one structure, and the replicas' spread and pooled
    mean then carry it. Written into each member's record, which says so."""
    from fastmdxplora.simulation.stopping import share_the_start

    members = [member_directory(root, run) for run in runs]
    names = set.intersection(*[
        {p.parent.name for p in member.glob("analysis/*/options.json")} for member in members])
    for name in sorted(names):
        share_the_start(members, name)


def aggregate_members(batch_dir: str | Path, *, share: bool = True) -> dict[str, Any]:
    """Collect a campaign's members into one comparison.

    Returns the per-member values for every analysis that reported a
    recorded mean, and, where the members are replicas, the comparison
    between the error each run estimated for itself and the spread the
    replicas actually show. Replicas are given the start they share first
    (written into their records); with ``share`` False their records are
    read as they stand and nothing is written (All studies' rows).

    The spread of replicas' means is their error only where each run
    determined its own mean, with an error of its own: begun from one
    structure, runs each too short to resolve their correlation time are
    not yet independent samples, however close their means fall. Where any
    run did not, the entry names those runs (``qualified_by_their_own_runs``)
    and says why the spread is not yet an error (``spread_not_an_error``).
    """
    from fastmdxplora import record_access
    from fastmdxplora.image_note import note_of
    from fastmdxplora.statistics import too_few_by_these_rules, withheld_reason

    root = Path(batch_dir)
    manifest_path = root / "batch_manifest.json"
    if not record_access.is_file(manifest_path):
        return {"members": [], "refused": (
            f"No batch_manifest.json in {root}, so there is no campaign here "
            "to aggregate. A single run is not a campaign."
        )}

    manifest, runs = _finished(root)
    if len(runs) < 2:
        return {"members": [], "refused": (
            f"{len(runs)} member(s) finished, and a comparison across "
            "members needs at least two."
        )}

    replicas, why = _members_are_replicas(manifest)
    if replicas and share:
        _share_the_start(root, runs)

    per_analysis: dict[str, list[dict[str, Any]]] = {}
    # The (analysis, member) means withheld by this version, not their runs.
    by_this_version: set[tuple[str, Any]] = set()
    for run in runs:
        findings = read_member_findings(member_directory(root, run))
        for analysis, record in findings.items():
            mean = record.get("mean") or {}
            if "mean" not in mean:
                continue
            withheld = withheld_reason(mean)
            if withheld and too_few_by_these_rules(mean):
                by_this_version.add((analysis, run.get("run_id")))
            per_analysis.setdefault(analysis, []).append({
                "member": run.get("run_id"),
                "sweep_values": run.get("sweep_values") or {},
                "mean": float(mean["mean"]),
                # NaN where the run could not estimate one: None, as for a
                # run that recorded none (NaN is not JSON a page can read).
                # None too where the mean is withheld: an earlier version's
                # error given beside it entered the replicas' prediction.
                "standard_error": None if withheld
                else _finite_or_none(mean.get("standard_error")),
                "effective_samples": mean.get("effective_samples"),
                # Carried through rather than summarised away: a member that
                # said its own number was not a measurement must not be
                # averaged into one silently.
                # Withheld as every page reads it (`statistics.withheld_reason`):
                # a mean an earlier version called determined on too few
                # independent samples was counted as backing the spread.
                "not_a_measurement": withheld,
                "changed_state": bool(withheld and mean.get("away_in_errors") is not None),
                # Its image note (`image_note`), for the mean of the means
                # to say how many of the replicas' means carry one.
                "solute_image": note_of(mean),
            })

    table: dict[str, Any] = {}
    for analysis, rows in sorted(per_analysis.items()):
        if len(rows) < 2:
            continue
        means = np.array([r["mean"] for r in rows], dtype=float)
        if replicas:
            for r in rows:
                # No error for a mean withheld, as its own (`standard_error`).
                r["error_as_a_replica"] = (None if r["not_a_measurement"]
                                           else replica_error(means, r["standard_error"]))
        entry: dict[str, Any] = {
            "members": rows,
            "mean_of_means": float(np.mean(means)),
            "spread_of_means": float(np.std(means, ddof=1)),
            "spread_is": (
                "the error on one estimate" if replicas
                else "the difference between the studies compared"),
        }

        # Only an error a run could estimate is a prediction: a run too short
        # to give one records NaN (read as None above), and NaN compared
        # with anything is false, so the spread was said to be "within the
        # factor" of "nan" and the error "supported by repeating it".
        errors = [r["standard_error"] for r in rows
                  if r["standard_error"] is not None and r["standard_error"] > 0]
        # The runs whose own errors do not back the spread: one that said
        # its mean is not a measurement, or gave no error of its own.
        unbacked = [r["member"] for r in rows if r["not_a_measurement"]
                    or r["standard_error"] is None or r["standard_error"] <= 0]
        # Those of them that said so themselves, and those this version withholds.
        withheld = [r["member"] for r in rows if (analysis, r["member"]) in by_this_version]
        said_so = [r["member"] for r in rows if r["not_a_measurement"]
                   and r["member"] not in withheld]
        if replicas and unbacked:
            entry["qualified_by_their_own_runs"] = unbacked
            entry["spread_not_an_error"] = _spread_not_an_error(
                len(unbacked), len(rows), len(said_so), withheld=len(withheld),
                changed=sum(1 for r in rows if r["changed_state"]),
                one_structure="setup.model" not in (manifest.get("sweep") or {}))
        if replicas and not errors:
            observed = float(np.std(means, ddof=1))
            entry["predicted_standard_error"] = None
            entry["observed_standard_error"] = observed
            entry["ratio_observed_to_predicted"] = None
            entry["calibration"] = (
                f"The replicas spread {observed:.3g}. No run gave an error "
                "of its own for this observable, so there is nothing to "
                "check the spread against. " + entry["spread_not_an_error"]
            )
        elif replicas and errors:
            # Two means or more (`rows`), and an error of their own (`errors`).
            check = spread_against_own(means, errors)
            predicted, observed = check["predicted"], check["observed"]
            entry["predicted_standard_error"] = predicted
            entry["observed_standard_error"] = observed
            entry["ratio_observed_to_predicted"] = check["ratio"]
            qualified = entry.get("qualified_by_their_own_runs") or []
            # A prediction from some of the runs is said as such.
            some = ("" if len(errors) == len(rows) else
                    f" (from the {len(errors)} of {len(rows)} runs that "
                    "gave an error of their own)")
            # How far the spread of this many means passes by chance.
            reach = (f"the factor of {check['factor']:#.2g} that the spread of "
                     f"{check['replicas']} replicas passes by chance in 2.5% "
                     "of studies")
            if check["too_tight"]:
                entry["calibration"] = (
                    f"The replicas spread {observed:.3g} where a single run "
                    f"predicted {predicted:.3g}{some}, more than {reach}. "
                    "The single-run estimate reads the correlation time off "
                    "a trajectory too short to contain it, so the error bars "
                    "printed for this observable are too tight"
                    + (". Nor does the spread take their place. "
                       + entry["spread_not_an_error"]
                       if qualified else " and the replicas are the honest figure.")
                )
            else:
                entry["calibration"] = (
                    f"The replicas spread {observed:.3g} against a predicted "
                    f"{predicted:.3g}{some}, within {reach}"
                    + (". " + entry["spread_not_an_error"] if qualified else
                       ": the error this observable reports for itself "
                       "is supported by repeating it.")
                )
        table[analysis] = entry

    return {
        "members": [r.get("run_id") for r in runs],
        "replicas": replicas,
        "why": why,
        "analyses": table,
        "refused": None if table else (
            "No analysis recorded a mean in two or more members, so "
            "there is nothing to compare across them."
        ),
    }
