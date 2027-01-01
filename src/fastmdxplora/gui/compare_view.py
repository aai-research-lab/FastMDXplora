"""Two studies, or two runs, compared on one page.

Comparison was in three places, each with its own UI: two studies chosen in
All studies drew their settings and means under the cards, a study of
several runs drew its runs' table and overlay on its Analysis page, and the
Viewer played another study beside the one open. This is what the one
Compare page reads: the settings in which the two differ and the means each
recorded, a difference marked only where it is resolved (as
:func:`fastmdxplora.gui.workspace.studies_compared` says it), each series
both recorded over time to overlay, and where each is, so a run is named by
its study and by what sets it apart. The Viewer plays the second beside the
first from it.

Each of the two is read held to itself (`server._confined`, through
`record_access`): a record linked out of it, or to a file of it that is not
one of its results, is not read, and the page says so, never taking it for
a record the study does not have.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, Callable

__all__ = ["compared"]


def compared(first: Path | str, second: Path | str, *, with_series: bool = True) -> dict[str, Any]:
    """Everything the Compare page draws for two studies or runs; without
    their series over time for the Agent, which reads the rest."""
    from fastmdxplora.gui.workspace import sides_compared

    a, b = Path(first), Path(second)
    sides = [_side(a), _side(b)]
    for side, folder in zip(sides, (a, b)):
        if not side.get("ok"):
            return {"ok": False, "reason": _refused_why(side, folder)}
    places = [_where(a), _where(b)]
    replicas = _as_replicas(a, b, places, sides)
    said = {"ok": True, **sides_compared(sides[0]["compared"], sides[1]["compared"],
                                         replicas.get("errors"))}
    from fastmdxplora.gui.exploration import lengths_said

    # A length in nanoseconds also said as every page says one, in
    # picoseconds under one nanosecond, as the Timeline says a piece's.
    said["settings"] = [lengths_said(d) for d in said.get("settings") or ()]
    if not replicas.get("among") and any(
            replicas.get(key) for key in ("errors", "alone", "unjudged")):
        _the_replicas_said(said, replicas)
    elif replicas.get("unfinished"):
        names = " and ".join(places[i]["where"]["said"] for i in replicas["unfinished"])
        also = _also_differ(said)
        said["replicas_not_used"] = (
            (f"The study ran these as runs {replicas['differ']}, and these two "
             f"also differ in {', '.join(also)}" if also
             else f"These are runs {replicas['differ']}")
            + f", but {names} did not finish: the "
            "spread of the finished runs' means is the error of a run that went its full "
            "length, not of one that ended early. Each difference is set against the errors "
            "the two runs estimated for themselves, which replicas can show too tight.")
    elif replicas.get("unknown"):
        said["replicas_unknown"] = (
            f"Whether these two runs are replicas is not known: {places[0]['study']}'s "
            "batch_manifest.json could not be read. Each difference is set against the errors "
            "the two runs estimated for themselves, which replicas can show too tight.")
    elif replicas.get("among"):
        _the_repeats_said(said, replicas)
    _numbers_said(said)
    said["first"] = {**sides[0]["head"], **places[0]["where"]}
    said["second"] = {**sides[1]["head"], **places[1]["where"]}
    series, drawn, unread = (_series_of_both(a, b, sides) if with_series
                             else ([], [{}, {}], []))
    if with_series:
        said["series"] = series
    if unread:
        said["series_not_read"] = unread
    # Two runs of one study: its records' sentence said once.
    studies = [(places[0]["study_path"], places[0]), (places[1]["study_path"], places[1])]
    if studies[0][0] and studies[0][0] == studies[1][0]:
        studies = studies[:1]
    not_read = [line for line in (
        _not_read_said(said["first"]["said"], sides[0], drawn[0]),
        _not_read_said(said["second"]["said"], sides[1], drawn[1]),
        *(_not_read_said(place["study"], place, replicas if index == 0 else {})
          for index, (_, place) in enumerate(studies)),
    ) if line]
    outside = replicas.get("outside") or []
    if outside:
        not_read.append(f"{places[0]['study']}: " + ", ".join(outside) + ": "
                        + ("its" if len(outside) == 1 else "their")
                        + " manifest places " + ("it" if len(outside) == 1 else "them")
                        + " outside the study, so " + ("it was" if len(outside) == 1 else "they were")
                        + " not read and not counted among the replicas.")
    if not_read:
        said["not_read"] = " ".join(not_read)
    return said


def _numbers_said(said: dict[str, Any]) -> None:
    """Every number the page prints, as `statistics` prints it, so no
    rounding stays in the page: each mean with the error it is set against
    (`with_its_error`; the replicas' spread where that is the error used),
    with its four figures and its own error's beside it (`four_figures`);
    each difference with its error, none where the cell calls that error
    too tight; and the factor two replicas' spread is held to, to two
    figures. The page's own printer used JavaScript's `toFixed`, with no
    grouping and ties away from zero: 1,234.5 read 1234.5 and 1.0625 read
    1.063 where every other page reads 1.062."""
    from fastmdxplora.statistics import four_figures, with_its_error

    def number(value: Any) -> float | None:
        return (float(value) if isinstance(value, (int, float))
                and not isinstance(value, bool) else None)

    def figures(value: Any) -> str | None:
        value = number(value)
        return None if value is None else four_figures(value)

    def with_error(value: Any, error: Any) -> str | None:
        value, error = number(value), number(error)
        if value is None:
            return None
        # An error of zero or none: four figures, as the page gave them.
        return with_its_error(value, error if error is not None and error > 0 else None)

    for row in said.get("measures") or ():
        versus = row.get("versus") if isinstance(row.get("versus"), dict) else None
        used = (versus or {}).get("errors") or [None, None]
        for side, error in zip((row.get("first"), row.get("second")), used):
            if isinstance(side, dict):
                side["mean_said"] = figures(side.get("mean"))
                side["error_said"] = figures(side.get("error"))
                set_against = error if error is not None else side.get("error")
                side["said"] = with_error(side.get("mean"), set_against)
                # Its own error, where another is the cell's, to the cell's places.
                side["own_error_said"] = _to_places_of(side.get("error"), set_against)
        if versus is None:
            continue
        check = versus.get("spread_against_own")
        if isinstance(check, dict) and isinstance(check.get("factor"), (int, float)):
            versus["spread_against_own"] = {**check,
                                            "factor_said": f"{check['factor']:#.2g}",
                                            "ratio_said": _two_figures(check.get("ratio"))}
        too_tight = versus.get("error_of") == "alone" and bool((check or {}).get("too_tight"))
        versus["difference_said"] = figures(versus.get("difference"))
        versus["said"] = with_error(versus.get("difference"),
                                    None if too_tight else versus.get("error"))


def _two_figures(value: Any) -> str | None:
    """A ratio to two significant figures, grouped as every page groups a
    number: 1,400 and 870,000, where the page printed 1400."""
    if not isinstance(value, (int, float)) or isinstance(value, bool) \
            or not math.isfinite(value):
        return None
    if value == 0:
        return "0"
    rounded = float(f"{value:.2g}")
    places = max(0, 1 - math.floor(math.log10(abs(rounded))))
    return f"{rounded:,.{places}f}"


def _to_places_of(value: Any, error: Any) -> str | None:
    """``value``, an error, to the decimal place `with_its_error` gives a
    mean whose error is ``error``, or to its own two figures where those
    are finer: a cell's own error, in its hover title, to the places of the
    cell beside it, never rounded to zero (1e-7 beside a spread of 0.003
    read "0.0000")."""
    from fastmdxplora.statistics import four_figures

    if not isinstance(value, (int, float)) or isinstance(value, bool) \
            or not math.isfinite(value):
        return None
    if not isinstance(error, (int, float)) or not math.isfinite(error) or error <= 0:
        return four_figures(float(value))
    places = max(0, 1 - math.floor(math.log10(error)))
    if value > 0:
        places = max(places, 1 - math.floor(math.log10(value)))
    return f"{float(value):,.{places}f}"


def _as_replicas(a: Path, b: Path, places: list[dict[str, Any]],
                 sides: list[dict[str, Any]]) -> dict[str, Any]:
    """Two runs of one study whose runs are replicas (`batch.aggregate`:
    they differ only by seed, or start from different models of an
    ensemble): the error of each one's mean, by quantity,
    as the replicas give it (`batch.aggregate.replica_error`: the spread of
    the means of the study's finished runs, or the run's own error where
    that is larger), read held to the study. Two repeats of one
    measurement differ by its error, which the spread of the repeats
    measures and each run's own estimate can understate.

    With ``errors``: ``runs``, the finished runs; ``counts``, by quantity,
    how many of them recorded the mean its spread is taken over; and
    ``kinds``, by quantity, which error each of the two has ("spread" or
    "own", where the run's own is larger). ``unfinished``: the two are
    replicas but one of them did not finish, so the spread is not used.
    ``outside``: finished runs its manifest places outside the study, left
    out unread (named by their place, never looked for). Empty for two
    studies, for two runs of a sweep of anything else, and where the
    study's records were not read."""
    study = places[0].get("study_path")
    if not study or study != places[1].get("study_path"):
        return {}
    wanted = [name for name, row in _both_measured(sides).items() if row]
    if not wanted:
        return {}

    def read(inside: Path) -> dict[str, Any]:
        from fastmdxplora.batch.aggregate import (
            batch_manifest, finished_members, how_replicas_differ, replica_error,
            spread_against_own)
        from fastmdxplora.batch.repeats import sets_of_repeats
        from fastmdxplora.gui.workspace import means_of

        try:
            members, replicas, why = finished_members(inside)
            # How many runs the study has, finished or not: "only these two
            # runs' means were read" said only where it has more. Those it
            # plans, where it says (a run not yet begun is not yet in its
            # `runs`), as the Timeline counts them (`study_timeline._runs_of`).
            manifest = batch_manifest(inside)
            every = [run for run in manifest.get("planned") or manifest.get("runs") or []
                     if isinstance(run, dict)]
            planned = len(every)
        except (OSError, ValueError):
            # Whether they are repeats of one measurement is not known.
            return {"unknown": True}
        # How they differ, as every page says it.
        axes = manifest.get("sweep") or {}
        differ = how_replicas_differ(axes)
        participle = how_replicas_differ(axes, as_participle=True)
        settings: list[list[dict[str, Any]]] = []
        if not replicas:
            settings = sets_of_repeats(every)
            of = [next((made for made in settings if any(
                str(one.get("run_id")) == run.name for one in made)), None) for run in (a, b)]
            if None in of or max(map(len, settings)) < 2:
                return {}
            if of[0] is of[1]:
                # Repeats of one measurement among the runs of a sweep.
                here = {str(one.get("run_id")) for one in of[0]}
                members = [member for member in members if member[0] in here]
                planned, settings = len(of[0]), []
                why = (f"these are runs {differ}, so they are repeats of one estimate, and the "
                       "spread of their means is its error once each run has determined its own "
                       "mean")
        # Each finished run by its place in the study, without following a
        # link or looking outside it: one its manifest places elsewhere is
        # named, and left out.
        kept: dict[str, Path] = {}
        outside: list[str] = []
        for run_id, member in members:
            try:
                kept[run_id] = Path(os.path.abspath(member)).relative_to(inside)
            except ValueError:
                outside.append(f"runs/{run_id or member.name}")
        if settings:
            places = {run_id: inside / place for run_id, place in kept.items()}
            return {**_at_two_settings((a.name, b.name), settings, wanted, sides,
                                       {**places, **_read_so_far(inside, manifest)}, participle),
                    "outside": outside}
        finished = {run_id for run_id, _ in members}
        # As far as their pieces go, where the study extends them in rounds.
        for run_id, place in _read_so_far(inside, manifest).items():
            if run_id not in finished and (replicas or run_id in here):
                finished.add(run_id)
                kept[run_id] = place.relative_to(inside)
        unfinished = [i for i, run in enumerate((a, b)) if run.name not in finished]
        if unfinished:
            # A run that stopped or failed is a shorter measurement than
            # those the spread is taken over: their spread is not its error.
            return {"unfinished": unfinished, "outside": outside, "differ": differ}
        means = [means_of(inside / place) for place in kept.values()]
        errors: dict[str, tuple[float, float]] = {}
        kinds: dict[str, tuple[str, str]] = {}
        counts: dict[str, int] = {}
        unjudged: dict[str, str] = {}
        alone: dict[str, dict[str, Any] | None] = {}
        for name in wanted:
            values = [(m.get(name) or {}).get("mean") for m in means]
            values = [v for v in values if v is not None]
            given = [row for m, place in zip(means, kept.values())
                     for row in _counted(m, inside / place, name)]
            without = sum(1 for _, error in given if error is None)
            if without and not replicas:
                # Their spread is an error only where each determined its mean.
                unjudged[name] = _without_a_mean(without, len(given), "at this setting")
                continue
            own = [sides[i]["compared"]["means"][name]["error"] for i in (0, 1)]
            if len(values) == 2:
                # Only the two compared were read: the spread of two means
                # is their difference over the square root of 2, so the
                # difference set against it equals its error whatever the
                # two are. Their spread is set against the errors the two
                # estimated for themselves instead, the check `aggregate`
                # gives replicas (`spread_against_own`): two repeats of one
                # measurement are never said to differ.
                alone[name] = spread_against_own(values, own)
                continue
            pair = [replica_error(values, own[i]) for i in (0, 1)]
            spread = replica_error(values, None)
            if None not in pair and spread is not None:
                errors[name] = (pair[0], pair[1])
                kinds[name] = tuple("own" if own[i] is not None and own[i] > spread else "spread"
                                    for i in (0, 1))
                counts[name] = len(values)
        return {"errors": errors, "kinds": kinds, "counts": counts, "alone": alone,
                "unjudged": unjudged, "runs": len(kept) + len(outside), "of": planned,
                "why": why, "outside": outside,
                "differ": differ, "differing": participle, "in_a_sweep": not replicas}

    from fastmdxplora.gui.server import _confined

    return _confined(Path(study), read)


def _at_two_settings(two: tuple[str, str], settings: list[list[dict[str, Any]]],
                     wanted: list[str], sides: list[dict[str, Any]],
                     finished: dict[str, Path], differing: str) -> dict[str, Any]:
    """The errors of two runs at different settings of a sweep that has
    several runs at some of them, or of two systems of a study that repeats
    each: for each, the spread of the runs at its setting (`batch.repeats.
    spread_of_one_run`, as the written comparison and the Analysis page's
    table), or the run's own error where that is larger."""
    from fastmdxplora.batch.aggregate import SEED_AXES, entry_of
    from fastmdxplora.batch.repeats import spread_of_one_run
    from fastmdxplora.gui.exploration import run_label
    from fastmdxplora.gui.workspace import means_of

    of = [next(i for i, made in enumerate(settings)
               if any(str(run.get("run_id")) == name for run in made)) for name in two]
    systems = [entry_of(settings[i][0]) for i in of]

    def named(i: int) -> str:
        swept = settings[i][0].get("sweep_values") or {}
        said = run_label(swept, [axis for axis in swept if axis not in SEED_AXES])
        if systems[0] != systems[1] or not said:
            said = ", ".join(part for part in (str(entry_of(settings[i][0]) or ""), said) if part)
        return "at " + said

    def runs_at(i: int) -> list[str]:
        return [str(run.get("run_id")) for run in settings[i] if str(run.get("run_id")) in finished]

    counts = [len(runs_at(i)) for i in of]
    count = (f"{counts[0]} run{'' if counts[0] == 1 else 's'} read at each"
             if counts[0] == counts[1] else f"{counts[0]} and {counts[1]} runs read")
    among = (("These two are of different systems of a study" if systems[0] != systems[1] else
              "These two are at different settings of a sweep")
             + f" that has several runs of one, {differing} ({count}). ")
    late = [name for name in two if name not in finished]
    if late:
        return {"among": among + ("Neither" if len(late) == 2 else "One of the two")
                + (" has finished" if len(late) == 2 else " did not finish")
                + ", so each difference is set against the errors that the two estimated for "
                "themselves, which the spread of repeats can show too tight."}
    means = {name: means_of(finished[name]) for i, made in enumerate(settings)
             if entry_of(made[0]) in systems for name in runs_at(i)}
    errors, kinds, unjudged = {}, {}, {}
    for quantity in wanted:
        pair: list[float] = []
        which: list[str] = []
        for side, (setting, system) in enumerate(zip(of, systems)):
            # A run alone at its setting takes the spread of its system's others.
            where = [i for i, made in enumerate(settings) if entry_of(made[0]) == system]
            sets = [[row for name in runs_at(i)
                     for row in _counted(means[name], finished[name], quantity)] for i in where]
            here = where.index(setting)
            spread = spread_of_one_run(sets)[here]
            if spread is None:
                without = sum(1 for _, error in sets[here] if error is None)
                unjudged[quantity] = _without_a_mean(without, len(sets[here]), named(setting))
                break
            own = float(sides[side]["compared"]["means"][quantity]["error"])
            pair.append(max(spread, own))
            which.append("own" if own >= spread else "spread")
        else:
            if which != ["own", "own"] or max(counts) > 1:
                errors[quantity], kinds[quantity] = (pair[0], pair[1]), (which[0], which[1])
    return {"among": among + "Each difference that is judged is set against the spread of the runs "
            "at each one's setting, or a run's own error where that is larger. The study's "
            "Analysis page reads all the runs at each setting together, which tells a smaller "
            "difference apart.",
            "errors": errors, "kinds": kinds, "unjudged": unjudged}


def _the_repeats_said(said: dict[str, Any], replicas: dict[str, Any]) -> None:
    """Each difference between two runs at different settings marked with the
    error it was set against, or left unjudged with why."""
    kinds, unjudged = replicas.get("kinds") or {}, replicas.get("unjudged") or {}
    for row in said.get("measures") or ():
        versus, name = row.get("versus"), row.get("analysis")
        if versus and name in unjudged:
            _left_unjudged(versus, unjudged[name])
        elif versus and name in kinds:
            versus["error_of"] = _which_error(kinds[name])
    said["among_repeats"] = replicas["among"]


def _left_unjudged(versus: dict[str, Any], why: str) -> None:
    versus.update(error=None, resolved=None, error_of="unjudged", why=why)


def _without_a_mean(without: int, runs: int, where: str) -> str:
    return (f"{without} of the {runs} runs {where} {'has' if without == 1 else 'have'} no "
            "determined mean")


def _counted(means: dict[str, dict[str, Any]], run: Path,
             quantity: str) -> list[tuple[float | None, float | None]]:
    """A run's mean and error among its repeats': none where it lacks the
    analysis, and no error where it did not determine the mean."""
    from fastmdxplora.batch.repeats import analysed_without_a_mean

    row = means.get(quantity) or {}
    if row.get("mean") is not None:
        return [(row["mean"], row.get("error"))]
    return [(None, None)] if analysed_without_a_mean(run, quantity) else []


def _read_so_far(study: Path, manifest: dict[str, Any]) -> dict[str, Path]:
    """The runs that a study still extends in rounds, whose pieces so far the
    table of runs reads: no result of theirs is in its manifest yet."""
    from fastmdxplora.gui.exploration import runs_of_a_study

    if len(manifest.get("runs") or []) >= len(manifest.get("planned") or []):
        return {}
    return {run["run_id"]: study / "runs" / run["run_id"]
            for run in runs_of_a_study(study) or [] if run.get("so_far")}


def _which_error(kinds: Any) -> str:
    kinds = list(kinds)
    return ("replicas" if kinds == ["spread", "spread"]
            else "own" if kinds == ["own", "own"] else "mixed")


def _the_replicas_said(said: dict[str, Any], replicas: dict[str, Any]) -> None:
    """Each difference between two replicas marked with the error it was
    set against: the replicas' spread where that is each one's error, each
    run's own where that was the larger, and how many of the runs' means
    the spread was taken over."""
    kinds, counts = replicas.get("kinds") or {}, replicas.get("counts") or {}
    alone = replicas.get("alone") or {}
    for row in said.get("measures") or ():
        versus, name = row.get("versus"), row.get("analysis")
        if versus and name in (replicas.get("unjudged") or {}):
            _left_unjudged(versus, replicas["unjudged"][name])
            continue
        if versus and name in alone:
            versus["error_kinds"] = ["own", "own"]
            versus["error_of"] = "alone"
            versus["from_runs"] = 2
            # Not resolved or within the errors: the difference test is for
            # two measurements, and these are repeats of one. Their spread
            # against their own errors says whether those are too tight.
            versus["resolved"] = None
            versus["spread_against_own"] = alone[name]
            continue
        if not versus or name not in kinds:
            continue
        mine = list(kinds[name])
        versus["error_kinds"] = mine
        versus["error_of"] = _which_error(mine)
        versus["from_runs"] = counts.get(name)
    said["replicas"] = {"runs": replicas["runs"], "of": replicas.get("of"),
                        "why": replicas["why"], "differ": replicas.get("differ"),
                        "differing": replicas.get("differing"),
                        "in_a_sweep": bool(replicas.get("in_a_sweep")),
                        "also_differ": _also_differ(said)}


def _also_differ(said: dict[str, Any]) -> list[str]:
    """The settings in which two runs the study ran as replicas differ
    besides what makes them replicas (their seed, or the model of an
    ensemble they start from), from the Settings diff the page shows: the
    page says them, never "only by random seed" beside a table that lists
    more."""
    from fastmdxplora.batch.aggregate import SEED_AXES

    # Each run of a study is analysed from its own trajectory.
    its_own = {"analysis.trajectory", "analysis.topology"}
    return [str(d.get("setting")) for d in said.get("settings") or ()
            if str(d.get("setting")) not in SEED_AXES | its_own]


def _both_measured(sides: list[dict[str, Any]]) -> dict[str, bool]:
    """Each quantity, and whether both of the two have its mean with an
    error, the only means compared."""
    def usable(side: dict[str, Any] | None) -> bool:
        return bool(side) and side.get("mean") is not None and side.get("error") is not None

    mine, theirs = (side["compared"]["means"] for side in sides)
    return {name: usable(mine.get(name)) and usable(theirs.get(name))
            for name in set(mine) | set(theirs)}


def _held(folder: Path, read: Callable[[Path], dict[str, Any]]) -> dict[str, Any]:
    """``read(folder)`` held to the folder's own records (`server._confined`)."""
    from fastmdxplora.gui.server import _confined

    return _confined(folder, read)


def _side(folder: Path) -> dict[str, Any]:
    """What the comparison reads of one of the two, held to it: what it is,
    its Config, the phases and analyses it ran, its means, and the series it
    recorded over time."""
    from fastmdxplora.gui.series import series_over_time
    from fastmdxplora.gui.workspace import compared_side, head_of
    from fastmdxplora.refusals import refusal_of

    def read(inside: Path) -> dict[str, Any]:
        try:
            side = compared_side(inside)
        except Exception as exc:  # noqa: BLE001 - said, not raised
            return {"ok": False, "reason": refusal_of(exc).message}
        try:
            series = series_over_time(inside)["series"]
        except Exception:  # noqa: BLE001 - the page stands without them
            series = []
        # Named as it was opened, not as its links resolve; the folder they
        # resolve to too, as a study opened is said (`/api/explore/switch`).
        return {"ok": True, "compared": side,
                "head": {**head_of(inside), "path": str(folder), "resolved": str(inside)},
                "series": series}

    return _held(folder, read)


def _refused_why(side: dict[str, Any], folder: Path) -> str:
    """Why one of the two could not be compared: a record of it not read is
    said so, named with the study, never as a study without it."""
    said = _not_read_said(folder.name, side)
    return said or str(side.get("reason") or "They could not be compared.")


def _not_read_said(name: str, *answers: dict[str, Any]) -> str:
    """The records the held reads of one study refused, each with why, in a
    sentence beginning with the study's name: "" where every one was read."""
    from fastmdxplora.gui.server import _refusals_said

    names: list[str] = []
    why: dict[str, str] = {}
    for answer in answers:
        for refused in answer.get("unavailable") or ():
            if refused not in names:
                names.append(refused)
        why.update(answer.get("unavailable_why") or {})
    said = _refusals_said({"unavailable": sorted(names), "unavailable_why": why})
    return f"{name}: {said}" if said else ""


def _where(folder: Path) -> dict[str, Any]:
    """A study's name as the page says it: a run by its study and by what
    sets it apart among that study's runs ("chignolin, seed 1"), read from
    its study's records held to that study."""
    from fastmdxplora.batch.explorer import campaign_of
    from fastmdxplora.gui.exploration import study_a_run_belongs_to

    alone = {"where": {"said": folder.name, "run_of": None}, "study": folder.name,
             "study_path": None}
    study = campaign_of(folder)
    if study is None:
        return alone

    def read(inside: Path) -> dict[str, Any]:
        try:
            return {"run": study_a_run_belongs_to(inside / "runs" / folder.name)}
        except Exception:  # noqa: BLE001 - named by its folder instead
            return {"run": None}

    answer = _held(study, read)
    run = answer.get("run")
    if not run:
        return {**answer, **alone, "study": study.name, "study_path": str(study)}
    said = f"{study.name}, {run['label']}"
    return {**answer, "study": study.name, "study_path": str(study),
            "where": {"said": said, "run_of": {"path": str(study), "name": study.name,
                                               "label": run["label"]}}}


def _series_of_both(a: Path, b: Path, sides: list[dict[str, Any]]
                    ) -> tuple[list[dict[str, Any]], list[dict], list[str]]:
    """Each series over time that both recorded, in the order the Analysis
    page lists them, then production's energies; the held reads of each of
    the two that drew them; and the series both recorded that were not
    drawn because a record of one was not read."""
    from fastmdxplora.gui.series import series_payload
    from fastmdxplora.gui.workspace import _label_of

    theirs = {entry["analysis"] for entry in sides[1]["series"]}
    common = [entry for entry in sides[0]["series"] if entry["analysis"] in theirs]

    def payloads(inside: Path) -> dict[str, Any]:
        return {"payloads": {entry["analysis"]: series_payload(inside, entry["analysis"])
                             for entry in common},
                "energies": _energies(inside)}

    drawn = [_held(a, payloads), _held(b, payloads)]
    both: list[dict[str, Any]] = []
    unread: list[str] = []
    for entry in common:
        name = entry["analysis"]
        one, other = (side.get("payloads", {}).get(name) or {} for side in drawn)
        # Named as the table above names it (`workspace._label_of`): the
        # chart's axis said "end_to_end" beside "End-to-end distance".
        label = _label_of(name)
        if one.get("unavailable") or other.get("unavailable"):
            unread.append(label)
            continue
        if not (one.get("ok") and other.get("ok")
                and one.get("kind") == "time" and other.get("kind") == "time"):
            continue
        both.append({"analysis": name, "label": label, "unit": entry["unit"],
                     "first": _drawn(one), "second": _drawn(other)})
    from fastmdxplora.gui.overview_view import THERMODYNAMICS

    mine, others = (side.get("energies") or {} for side in drawn)
    for key, label, unit in THERMODYNAMICS:
        if key in mine and key in others:
            both.append({"analysis": key, "label": label, "unit": unit,
                         "first": mine[key], "second": others[key]})
    return both, drawn, unread


def _energies(root: Path) -> dict[str, dict[str, Any]]:
    """Production's thermodynamic quantities over its time, from OpenMM's
    energy file as the run's Overview reads it for their means (its pieces
    joined where it was carried on); none where it was not read."""
    from fastmdxplora.gui.overview_view import THERMODYNAMICS, NotRead, _production_energies
    from fastmdxplora.gui.series import MOST_POINTS

    try:
        rows = _production_energies(root)
    except Exception:  # noqa: BLE001 - the page stands without them
        return {}
    if not rows or isinstance(rows, NotRead):
        return {}
    found: dict[str, dict[str, Any]] = {}
    for key, _, _ in THERMODYNAMICS:
        points = [(t, v) for t, v in ((_number(row.get("simulation_time_ns")),
                                       _number(row.get(key))) for row in rows)
                  if t is not None and v is not None]
        if len(points) < 2:
            continue
        every = max(1, -(-len(points) // MOST_POINTS))
        kept = points[::every]
        # Production's clock, from zero where production began (the runner
        # sets it so), named as every other series on the card names it
        # (`series.analysed_axis`), so the page says them in one unit.
        found[key] = {"x": [t for t, _ in kept], "y": [v for _, v in kept],
                      "x_label": "Time (ns)",
                      "thinned": every if every > 1 else None, "mean": None}
    return found


def _number(value: Any) -> float | None:
    import math

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _drawn(series: dict[str, Any]) -> dict[str, Any]:
    """What a line on the page needs of a series: its points, what its x
    runs over, and the mean with where its averaging starts."""
    return {"x": series["x"], "y": series["y"], "x_label": series["x_label"],
            "thinned": series.get("thinned"), "mean": series.get("mean")}
