"""Whether a trajectory holds enough information to be worth interpreting.

A hundred frames look like a hundred measurements. Consecutive frames of a
molecular dynamics run are almost the same structure, so they are closer to
one, and every mean and error bar computed over them inherits that. Reporting
an RMSD as mean plus or minus standard deviation over a hundred correlated
frames gives an uncertainty several times too small -- the same mistake this
software fixed for interaction occupancies, in the analysis everybody reads
first.

So this reports, for each observable:

- how many **independent** samples the trajectory holds, from the
  autocorrelation time rather than the frame count;
- whether the observable has **stopped drifting**, by comparing the first and
  last thirds of the run against the noise within them;
- and for the energy and temperature, whether the **integration was sound**:
  a drifting total energy or a temperature away from its target means the
  numbers describe an artefact rather than the system.

Where a run is too short to answer, it says so. A convergence report that
returns a number for everything launders a four-picosecond run into an
apparently validated one, which is worse than having no report: somebody
reading it would have less reason to doubt than they started with.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

__all__ = ["CHECKS", "Assessment", "assess_series", "assess_run", "autocorrelation_time"]


#: Below this many independent samples, a mean is a number without a useful
#: error bar. Two is the least that permits any spread at all; five is where
#: the interval starts to narrow enough to say something.
# One bar for one judgement. This module had its own, at five, while the
# per-analysis prose in the same report said ten -- so the Convergence
# table counted rg at 8.3 independent samples as adequately sampled while
# the section above it said it was not, and the Summary's count of "too
# few" disagreed with the table under it. The constant lives in
# statistics.py with its reasoning; this is a reference to it.
from fastmdxplora.statistics import MINIMUM_EFFECTIVE_SAMPLES as _ENOUGH_SAMPLES

#: A trend of the potential energy above this is worth a word. The limit is
#: that of an energy conserved by a run with no thermostat, and every stage
#: here has one: past it, the system is still relaxing, or is being moved.
#: In units of kJ/mol per ns per atom.
_ENERGY_DRIFT_LIMIT = 1.0

#: How far the mean temperature may sit from the thermostat's target before
#: the ensemble is not the one the settings describe.
_TEMPERATURE_LIMIT_K = 5.0

#: What a run is held to, in the order it is judged: said before a run (an
#: Agent's plan) and ticked after it (the report, the Agent), from this one
#: list, so what was promised and what was checked cannot differ. Each is
#: ``(key, what is checked, the same in a few words)``.
CHECKS: tuple[tuple[str, str, str], ...] = (
    ("equilibrated", "each observable equilibrates before it is averaged",
     "each observable equilibrated"),
    ("correlation", "each observable's correlation time is resolved by the run",
     "each correlation time resolved"),
    ("sampled", f"each mean rests on at least {_ENOUGH_SAMPLES:g} independent samples",
     f"at least {_ENOUGH_SAMPLES:g} independent samples per mean"),
    ("temperature", f"the mean temperature is within {_TEMPERATURE_LIMIT_K:g} K of the target",
     f"temperature within {_TEMPERATURE_LIMIT_K:g} K of the target"),
    ("energy", f"the potential energy's trend stays under {_ENERGY_DRIFT_LIMIT:g} kJ/mol "
               "per ns per atom",
     f"potential energy trend under {_ENERGY_DRIFT_LIMIT:g} kJ/mol per ns per atom"),
)


@dataclass(frozen=True)
class Assessment:
    """What one observable says about the run that produced it."""

    name: str
    n_frames: int
    #: Frames discarded before averaging, so that the mean describes the
    #: equilibrium rather than the approach to it. The same point the
    #: per-analysis findings use, so the two agree.
    discard: int
    mean: float
    #: Standard deviation over the frames, which is a property of the
    #: trajectory rather than an uncertainty on the mean.
    spread: float
    #: Frames per independent sample, from the autocorrelation.
    correlation_frames: float
    effective_samples: float
    #: Difference between the last third and the first third, in units of the
    #: within-third noise. Above about 2 the observable is still moving.
    drift_in_noise: float
    #: Whether the correlation time is itself measurable from this many
    #: frames. The estimate truncates at half the series, so a short run
    #: cannot see a correlation longer than that -- and reports the
    #: independence it failed to rule out, which is the wrong direction for a
    #: convergence report to err in.
    correlation_is_measurable: bool = True
    #: Whether the run was somewhere else just before the frames averaged
    #: (`statistics.ARRIVED_WITHIN`), rather than too short for its correlation.
    changed_state: bool = False
    #: Whether the series is long enough to say anything about drift at all.
    #: Two points cannot show a trend, and reporting one as equilibrated is a
    #: claim from no evidence -- the same defect as reporting independence that
    #: was never measured.
    drift_is_measurable: bool = True
    #: Why the analyses' record gives this mean no error, where it gives
    #: none (`statistics.summarise`); None where the mean is determined.
    withheld: str | None = None
    #: The error the analyses' record gives, as recorded; None where no
    #: record gives one.
    recorded_error: float | None = None
    #: The fields taken from the analyses' record as written ("mean",
    #: "standard_error", "effective_samples", "discard", "n_frames",
    #: "verdict"); the others are worked out here from the series.
    recorded: frozenset[str] = frozenset()
    #: The refusal code the mean is withheld under (``analysis.sampling.*``),
    #: from its record or its reason; empty where it carries none.
    withheld_code: str = ""
    #: For a joined run of three or four segments not called drifting, how
    #: large a drift could go unseen with that few
    #: (:func:`fastmdxplora.statistics.drift_unseen_said`); empty otherwise.
    unseen: str = ""
    #: Whether every frame averaged holds one value, so that nothing of its
    #: sampling can be judged.
    is_constant: bool = False

    @property
    def standard_error(self) -> float:
        """Uncertainty on the mean, counting independent samples, where the
        analyses' record gives one; NaN where it withholds it. The table
        printed an error for every mean, so it gave one beside a mean the
        Analysis page said was not determined.

        The recorded error as written where there is one: worked out again
        here it can differ from it (the error of a run with frames
        discarded is the whole run's scaled to the frames kept). Without a
        record, from the independent samples: dividing by the frame count
        instead would understate it by the square root of the correlation
        time -- a factor of three or four is ordinary.
        """
        if self.withheld is not None:
            return float("nan")
        if self.recorded_error is not None:
            return float(self.recorded_error)
        if "verdict" in self.recorded or self.effective_samples < 2:
            return float("nan")
        return float(self.spread / np.sqrt(self.effective_samples))

    @property
    def is_determined(self) -> bool:
        """Whether the mean is determined, as every page says it."""
        return self.withheld is None and np.isfinite(self.standard_error)

    @property
    def is_sampled_enough(self) -> bool:
        """Enough independent observation to average over.

        A correlation time that cannot be measured from this many frames
        counts as not enough, whatever the arithmetic says: the number would
        be the independence the estimate failed to disprove.
        """
        return (self.correlation_is_measurable
                and self.effective_samples >= _ENOUGH_SAMPLES)

    @property
    def has_equilibrated(self) -> bool | None:
        """Whether the observable has stopped moving in one direction.

        ``None`` where the series is too short to tell, or holds one value
        in every frame (:attr:`is_constant`). A two-point series
        reported as equilibrated is a claim from no evidence, and it appeared
        beside "too few independent samples" about the same numbers.
        """
        # Withheld for its trend, a mean has not equilibrated whatever the
        # thirds say: the trend is judged against its own error, which the
        # thirds' test is not, and the one series has one verdict. By the
        # record's code, not its words: one withheld as drifting between a
        # joined run's segments was said equilibrated, its words not being
        # "still drifting".
        from fastmdxplora.statistics import DRIFTING_CODES

        if self.withheld is not None and self.withheld_code in DRIFTING_CODES:
            return False
        # One value in every frame is not judged, here as in the run's
        # checks: the table said "yes" where the checks said "not judged".
        if self.is_constant or not self.drift_is_measurable:
            return None
        return abs(self.drift_in_noise) < 2.0

    @property
    def drifts_between_segments(self) -> bool:
        """Whether the mean is withheld as drifting between the segments of
        a joined run (``analysis.sampling.drifting``)."""
        return (self.withheld is not None
                and self.withheld_code == "analysis.sampling.drifting")

    @property
    def has_settled(self) -> bool | None:
        """The former name, kept so nothing outside has to move at once.

        The word was never the field's: `detect_equilibration` implements
        Chodera's automated equilibration detection, and the literature
        calls the discarded transient the equilibration period. "Settled"
        was a second vocabulary for one idea.
        """
        return self.has_equilibrated

    def as_record(self) -> dict[str, Any]:
        # A value the analyses recorded as recorded: rounded here and again
        # where it is said, SASA's recorded 4.759155 was saved as 4.75915 and
        # said 4.7591 where every other page says 4.7592. One worked out
        # here to six significant figures at least, not five places: an
        # error of 0.0017484 saved as 0.00175 was given as 0.0018 in the
        # report's table and 0.0017 on every other page.
        def as_saved(field: str, value: float) -> float:
            return float(value) if field in self.recorded else _six_figures(value)

        error = self.standard_error
        return {
            "observable": self.name,
            "frames": self.n_frames,
            "mean": as_saved("mean", self.mean),
            "spread": _six_figures(self.spread),
            "frames_per_independent_sample": round(self.correlation_frames, 2),
            "effective_samples": (float(self.effective_samples)
                                  if "effective_samples" in self.recorded
                                  else round(self.effective_samples, 2)),
            "discard": self.discard,
            "standard_error": None if np.isnan(error) else as_saved("standard_error", error),
            # What the record held, and so what was worked out here.
            "recorded": sorted(self.recorded),
            "determined": self.is_determined,
            "withheld": self.withheld,
            "sampled_enough": self.is_sampled_enough,
            "correlation_measurable": self.correlation_is_measurable,
            # Both spellings. `equilibrated` is the name; `settled` is what
            # runs already on disk carry, and a report regenerated from one
            # of those must not lose the field.
            "equilibrated": self.has_equilibrated,
            "settled": self.has_equilibrated,
            "drift_measurable": self.drift_is_measurable,
            "constant": self.is_constant,
            "drift_in_noise": round(self.drift_in_noise, 2),
            "drifting_between_segments": self.drifts_between_segments,
            "changed_state": self.changed_state,
        }


def autocorrelation_time(values: Any) -> float:
    """Frames until a series forgets where it was.

    Integrated autocorrelation, summed until the correlation first goes
    negative -- the standard truncation, because the tail of the estimate is
    noise and summing it adds variance rather than information.

    One implementation, in the analysis layer, because there were briefly two:
    this one and a second written for the per-frame analyses. They agreed to
    two decimal places on every correlated series tested and disagreed on a
    constant one, where this one was right -- a series that never changes is
    perfectly correlated, and no number of frames of it is more than one
    observation. Two functions computing the same statistic is how one of them
    quietly becomes wrong.
    """
    from fastmdxplora.statistics import statistical_inefficiency

    return statistical_inefficiency(values)


def _drift_in_noise(values: Any) -> float:
    """How far the series moved, against how much it wobbles: one
    implementation, the analyses' (`statistics.drift_in_spread`)."""
    from fastmdxplora.statistics import drift_in_spread

    return drift_in_spread(values)


def _replace_summary(equilibrated, **changes):
    """A copy of an Equilibrated with some fields replaced.

    Used to carry the pooled mean and error onto a record whose discard and
    inefficiency came from one segment. Dataclasses.replace rather than
    mutation because Equilibrated is frozen, and it is frozen so that a
    record cannot be edited after the thing that computed it has gone.
    """
    import dataclasses

    if equilibrated is None:
        return None
    return dataclasses.replace(equilibrated, **changes)


def assess_series(name: str, values: Any,
                  joins: "list[int] | tuple[int, ...] | None" = None,
                  record: "dict[str, Any] | None" = None) -> Assessment:
    """What one series says about how well it was sampled, by the rules the
    analyses record a mean with (`statistics.summarise`), so the report
    judges a mean as the Overview, the Analysis page and the Agent do.

    ``record`` is the analysis's own record of this series' mean, where it
    wrote one (`statistics.mean_record`): its mean, discard, independent
    samples and verdict are taken as written, so one mean has one verdict.
    """
    series = np.asarray(values, dtype=np.float64)
    series = series[np.isfinite(series)]
    n = series.size
    if n == 0:
        return Assessment(name, 0, 0, float("nan"), float("nan"), 1.0, 0.0, 0.0,
                          withheld="There is nothing to average.")

    from fastmdxplora.statistics import summarise

    reason: Any = None
    if joins:
        # A joined run read as a single series loses most of it: the
        # equilibration detector finds a join, calls it a transient, and
        # discards everything before. Measured at six of ten segments on a
        # ten-segment run, with the surviving mean eighteen standard errors
        # from the truth and a standard error saying otherwise.
        from fastmdxplora.statistics import summarise_segments

        # The series as given: the joins are its frame numbers, and
        # summarise_segments moves them past values that are not finite.
        pooled, withheld = summarise_segments(
            np.asarray(values, dtype=np.float64).ravel(), joins,
            unit=(record.get("unit") or record.get("units") or None)
            if isinstance(record, dict) else None)
        if pooled is None:
            # The joined run supports no mean -- drifting segments, or too
            # few independent samples once the joins are accounted for.
            # Falling back to the naive reading here would report the very
            # number the join-aware path just refused, which is worse than
            # having never asked.
            equilibrated, _reason = summarise(series)
            equilibrated = _replace_summary(
                equilibrated, mean=float("nan"), standard_error=float("nan"))
            reason = withheld or "The joined run supports no mean."
        else:
            equilibrated = pooled.segments[0] if pooled.segments else None
            # The pooled mean and error are what the run supports. The
            # discard and inefficiency come from the first segment, since
            # per-segment equilibration is what was actually done and there
            # is no single discard for a joined run.
            equilibrated = _replace_summary(
                equilibrated, mean=pooled.mean,
                standard_error=pooled.standard_error,
                effective_samples=pooled.effective_samples)
            reason = withheld
    else:
        equilibrated, reason = summarise(series)
    recorded: set[str] = set()
    recorded_error: float | None = None
    frames = int(n)
    if isinstance(record, dict) and _number(record.get("mean")) is not None:
        # The analysis's own record, as written: its mean, error, discard,
        # independent samples and verdict, none worked out again.
        found = _number(record.get("discard"))
        discard = int(found) if found is not None else (
            int(equilibrated.discard) if equilibrated else 0)
        effective = _number(record.get("effective_samples"))
        spread = _number(record.get("standard_deviation"))
        if equilibrated is None:
            # Withheld before any equilibration was found: the record's own
            # numbers stand in for it.
            from fastmdxplora.statistics import Equilibrated

            equilibrated = Equilibrated(
                discard=discard, inefficiency=1.0, effective_samples=1.0,
                mean=float(record["mean"]), standard_error=float("nan"),
                standard_deviation=0.0)
        equilibrated = _replace_summary(
            equilibrated, mean=float(record["mean"]), discard=discard,
            effective_samples=effective if effective is not None else (
                equilibrated.effective_samples),
            standard_deviation=spread if spread is not None else (
                equilibrated.standard_deviation))
        recorded |= {"mean", "verdict"}
        recorded |= {"discard"} if found is not None else set()
        recorded |= {"effective_samples"} if effective is not None else set()
        # The verdict every page reads (`statistics.withheld_reason`): one an
        # earlier version called determined on too few independent samples
        # was tabled with its error.
        from fastmdxplora.statistics import withheld_reason

        reason = withheld_reason(record)
        recorded_error = _number(record.get("standard_error"))
        if reason is None and recorded_error is None:
            reason = "No error was recorded."
        if reason is None:
            recorded.add("standard_error")
    elif isinstance(record, dict) and record.get("not_a_measurement"):
        # No mean recorded, and why: the verdict is the record's, the mean
        # beside it worked out here from the series.
        reason = record["not_a_measurement"]
        recorded.add("verdict")
    if isinstance(record, dict) and _number(record.get("n_frames")) is not None:
        frames = int(record["n_frames"])
        recorded.add("n_frames")
    from fastmdxplora.statistics import DRIFTING_CODES, drift_unseen_said, withheld_code

    code = str(getattr(getattr(reason, "refusal", None), "code", "") or "")
    if not code and isinstance(record, dict):
        code = withheld_code(record)
    if not code and isinstance(reason, str) and reason.startswith(
            "This run is not long against its own correlation time"):
        code = "analysis.sampling.correlation_unresolved"
    discard = int(equilibrated.discard) if equilibrated else 0
    kept = series[discard:] if discard < n else series[-1:]
    effective = (float(equilibrated.effective_samples) if equilibrated
                 else float(n / autocorrelation_time(series)))
    # One or two frames say nothing of whether it changes; and one withheld
    # as drifting (against its replicas, or between segments) has moved,
    # though the frames kept hold one value.
    constant = (kept.size >= 3 and float(np.ptp(kept)) == 0.0 and bool(reason)
                and code not in DRIFTING_CODES)
    return Assessment(
        name=name,
        n_frames=frames,
        discard=discard,
        mean=float(equilibrated.mean) if equilibrated else float(series.mean()),
        spread=(float(equilibrated.standard_deviation) if equilibrated
                else (float(series.std(ddof=1)) if n > 1 else 0.0)),
        correlation_frames=(float(kept.size / effective) if effective > 0
                            else float(kept.size)),
        effective_samples=effective,
        # Drift over the frames the mean is taken over: what was discarded
        # is the equilibration, which moves by definition.
        drift_in_noise=_drift_in_noise(kept),
        # Resolved as the analyses resolve it, after the equilibration: the
        # report asked the whole series, transient and all, and called the
        # correlation of an RMSD the Analysis page had determined
        # unresolved.
        # A joined run some of whose segments never change has no error to
        # pool by, which is not the whole run resolved.
        correlation_is_measurable=constant or code not in (
            "analysis.sampling.correlation_unresolved", "analysis.sampling.no_variance"),
        changed_state="away_in_errors" in (
            getattr(getattr(reason, "refusal", None), "details", None)
            or (record if isinstance(record, dict) else {})),
        drift_is_measurable=bool(kept.size >= 6),
        is_constant=constant,
        withheld=str(reason) if reason else None,
        recorded_error=recorded_error,
        recorded=frozenset(recorded),
        withheld_code=code if reason else "",
        unseen="" if reason else drift_unseen_said(record),
    )


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if np.isfinite(value) else None


#: An observable as a reader says it, where its record's key is not.
_SAID_AS = {"potential_energy": "potential energy", "rmsd": "RMSD", "rg": "Rg",
            "sasa": "SASA", "total_energy": "total energy",
            "kinetic_energy": "kinetic energy"}


def said_as(name: str) -> str:
    """An observable's key as a reader says it: potential_energy is
    "potential energy", rmsd "RMSD"."""
    return _SAID_AS.get(name, name.replace("_", " "))


def _named(names: "list[str]") -> str:
    return ", ".join(said_as(name) for name in sorted(names))


def assess_run(
    series: dict[str, Any],
    *,
    records: "dict[str, dict[str, Any]] | None" = None,
    joins: "list[int] | tuple[int, ...] | None" = None,
    duration_ns: float | None = None,
    n_atoms: int | None = None,
    target_temperature_K: float | None = None,
    biased: bool = False,
) -> dict[str, Any]:
    """Everything the run says about whether it can be interpreted.

    ``series`` maps an observable's name to its values over the run: the
    potential energy and temperature from ``energy.csv``, and whichever
    structural measures were computed.

    ``joins`` is where the segments of a joined run begin, in frames.
    :func:`fastmdxplora.analysis.joining.joins_beside` reads it from the
    record the joiner leaves, so a caller with a trajectory path does not
    have to carry it separately. Absent for a run that went through in one
    piece, which is most of them. ``biased``: a bias acted on the frames.
    """
    from fastmdxplora.statistics import independent_samples_said

    records = records or {}
    assessments = {name: assess_series(name, values, joins=joins, record=records.get(name))
                   for name, values in series.items() if values is not None}

    findings: list[str] = []
    # Each check's verdict: True passed, False failed, None could not be
    # judged from what the run recorded; and what decided it.
    verdicts: dict[str, tuple[bool | None, str]] = {}
    energy = assessments.get("potential_energy")
    # The range of a two-point series is the difference between two numbers,
    # which says nothing about drift: it was reported as 94 kJ/mol per ns per
    # atom from two samples of a run that had just been minimized.
    if (energy is not None and energy.n_frames >= 6
            and duration_ns and n_atoms and duration_ns > 0):
        # Drift per nanosecond per atom, which is how the conventional limit
        # is quoted and the only form comparable between systems. The
        # trend's slope, fitted over the run, not its range: the range of a
        # thermostatted energy is its fluctuation, which over 100 ps of a
        # small protein read 2.2 kJ/mol per ns per atom and failed a run
        # whose energy had no trend at all.
        energies = np.asarray(list(series["potential_energy"]), dtype=np.float64)
        energies = energies[np.isfinite(energies)]
        times = np.linspace(0.0, float(duration_ns), energies.size)
        slope, error = 0.0, 0.0
        if energies.size >= 6:
            fitted = np.polyfit(times, energies, 1)
            slope = float(fitted[0])
            residual = energies - np.polyval(fitted, times)
            spread = float(np.sum((times - times.mean()) ** 2))
            error = (float(np.sqrt(np.sum(residual ** 2) / (energies.size - 2) / spread))
                     if spread > 0 else 0.0)
        moved = slope * float(duration_ns)
        drift = abs(slope) / max(n_atoms, 1)
        # A trend only past twice its error: the noise of a short run fits
        # a slope of its own, and failed a run with none.
        trend = abs(slope) > 2.0 * error
        verdicts["energy"] = (drift <= _ENERGY_DRIFT_LIMIT,
                              f"{drift:.2g} kJ/mol per ns per atom")
        if drift > _ENERGY_DRIFT_LIMIT and not trend:
            # Over the limit and within its error: neither passed nor failed.
            verdicts["energy"] = (None, "too short to say: the energy's fluctuations "
                                  "alone could give the slope fitted, "
                                  f"{drift:.2g} kJ/mol per ns per atom")
        if trend and drift > _ENERGY_DRIFT_LIMIT:
            findings.append(
                f"The potential energy's trend moved it by {moved:,.0f} kJ/mol over "
                f"{duration_ns:.3g} ns, which is {drift:.2g} kJ/mol per ns "
                f"per atom. Under a thermostat, energy lost by "
                "the integration does not show there: a trend above about "
                f"{_ENERGY_DRIFT_LIMIT} is the system relaxing in some part of the run"
                + (", or being moved by the bias" if biased else "")
                + ". Look at the density and the structure over the same time."
            )

    temperature = assessments.get("temperature")
    if temperature is not None and target_temperature_K and temperature.n_frames < 2:
        # One reading fluctuates by several kelvin in a small system and is
        # not a mean: it failed a run of one saved row as badly thermostatted.
        verdicts["temperature"] = (None, f"one temperature was recorded, "
                                   f"{temperature.mean:.1f} K against a target of "
                                   f"{target_temperature_K:.1f} K, and one is not a mean")
    elif temperature is not None and target_temperature_K:
        away = abs(temperature.mean - target_temperature_K)
        # Said as the mean temperature, so the Report traces it to its
        # record; one no record holds is said so.
        verdicts["temperature"] = (away <= _TEMPERATURE_LIMIT_K,
                                   f"mean temperature {temperature.mean:.1f} K"
                                   + _worked_out(temperature, "mean")
                                   + f" against a target of {target_temperature_K:.1f} K")
        if away > _TEMPERATURE_LIMIT_K:
            findings.append(
                f"The mean temperature was {temperature.mean:.1f} K against a "
                f"target of {target_temperature_K:.1f} K. A thermostat that "
                "does not hold its target means the ensemble is not the one "
                "the settings describe."
            )

    still_drifting = [a.name for a in assessments.values()
                      if a.has_equilibrated is False]
    undecidable = [a.name for a in assessments.values()
                   if a.has_equilibrated is None and not a.is_constant]
    # Drifting between a joined run's segments, said with its record's own
    # refusal (its p and remedy), one line a mean: their means need not
    # move one way at every step, so "in one direction" is not said of them.
    between = sorted((a for a in assessments.values() if a.drifts_between_segments),
                     key=lambda a: said_as(a.name))
    within = [name for name in still_drifting
              if not assessments[name].drifts_between_segments]
    if within:
        findings.append(
            "Still moving in one direction: " + _named(within)
            + ". The run has not finished equilibrating, so averages over it "
            "describe the approach rather than the state."
        )
    for drifting in between:
        findings.append(
            "Not equilibrated at the scale of the whole run: "
            + said_as(drifting.name) + ". " + str(drifting.withheld).strip()
        )

    if undecidable:
        findings.append(
            "Too short to say whether it has equilibrated: "
            + _named(undecidable)
            + ". Drift is judged by comparing the start of the run against "
            "the end, and a series this short has no start and end to "
            "compare."
        )

    constant = [a.name for a in assessments.values() if a.is_constant]
    if constant:
        findings.append(
            "The same in every frame averaged: " + _named(constant)
            + ". There is no spread to estimate an error or a correlation from, so "
            "none is given, and the run's checks do not judge "
            + ("it." if len(constant) == 1 else "them.")
        )
    varying = [a for a in assessments.values() if not a.is_constant]
    still = "the same in every frame averaged: " + _named(constant)

    unmeasurable = [a.name for a in assessments.values()
                    if not a.correlation_is_measurable]
    changed = [a.name for a in assessments.values() if a.changed_state]
    if changed:
        findings.append(
            "Somewhere else until just before the frames averaged: " + _named(changed)
            + ". How often the run moves so far has not been seen, so no error is given: "
            "one read from those frames alone could be many times too small. One run cannot tell a "
            "state it is caught in from the one where it belongs, reached late; runs from "
            "different starting structures can.")
    too_short = [name for name in unmeasurable if name not in changed]
    if too_short:
        findings.append(
            "Too short to tell how correlated it is: "
            + _named(too_short)
            + ". The correlation time is estimated by summing until the "
            "series forgets itself, and a run this length cannot see a memory "
            "longer than half of it. Any independence reported here is the "
            "independence the estimate failed to rule out, not independence "
            "that was found."
        )

    thin = [a.name for a in varying
            if not a.is_sampled_enough and a.correlation_is_measurable]
    if thin:
        findings.append(
            "Too few independent samples to average: "
            + _named(thin)
            + ". Consecutive frames are nearly the same structure, so the "
            "number of independent observations is set by how fast the "
            "observable forgets, not by how often it was written out."
        )

    if still_drifting:
        verdicts["equilibrated"] = (False, "still moving: " + _named(still_drifting))
    elif undecidable:
        verdicts["equilibrated"] = (None, "too short to say: " + _named(undecidable))
    elif varying:
        verdicts["equilibrated"] = (True, "on " + _named([a.name for a in varying]))
    elif assessments:
        verdicts["equilibrated"] = (None, still)
    if unmeasurable:
        verdicts["correlation"] = (False, "; ".join(
            ([f"not resolved: {_named(too_short)}"] if too_short else [])
            + ([f"somewhere else until just before the frames averaged: {_named(changed)}"]
               if changed else [])))
    elif varying:
        verdicts["correlation"] = (True, "on " + _named([a.name for a in varying]))
    elif assessments:
        verdicts["correlation"] = (None, still)
    measurable = [a for a in varying if a.correlation_is_measurable]
    if thin:
        verdicts["sampled"] = (False, "too few: " + _named(thin))
    elif measurable:
        fewest = min(measurable, key=lambda a: a.effective_samples)
        # What the number counts said beside it, so the Report traces it to
        # the record of that mean's independent samples.
        verdicts["sampled"] = (
            None if unmeasurable else True,
            f"fewest: {said_as(fewest.name)}, "
            + independent_samples_said(fewest.effective_samples)
            + _worked_out(fewest, "effective_samples")
            + ("; the rest cannot be counted" if unmeasurable else ""))
    elif assessments and not varying:
        verdicts["sampled"] = (None, still)
    elif assessments:
        verdicts["sampled"] = (None, "no observable's correlation time could be resolved"
                               if too_short else "no observable stayed where its mean is "
                               "long enough to say how often it leaves")

    # Why a check could not be judged, where it could not.
    if "energy" not in verdicts:
        verdicts["energy"] = (None, (
            "no potential energy was recorded" if energy is None
            else f"{energy.n_frames} energy records, too few to judge" if energy.n_frames < 6
            else "the run's length or size was not recorded"))
    if "temperature" not in verdicts:
        verdicts["temperature"] = (None, (
            "no temperature was recorded" if temperature is None
            else "no target temperature was recorded"))

    checks = []
    for key, said, _short in CHECKS:
        passed, detail = verdicts.get(key, (None, "not recorded by this run"))
        checks.append({"check": key, "said": said, "passed": passed, "detail": detail})

    # Tested on three or four segments and not called drifting: how large a
    # drift that few could miss, said beside the verdicts as every page says
    # it, not as something the run cannot support.
    unseen = []
    for name, assessment in sorted(assessments.items(), key=lambda item: said_as(item[0])):
        if assessment.unseen and assessment.is_determined:
            said = said_as(name)
            unseen.append(f"{said[:1].upper()}{said[1:]}: {assessment.unseen[:1].upper()}"
                          f"{assessment.unseen[1:]}.")

    return {
        "observables": {name: a.as_record() for name, a in assessments.items()},
        "findings": findings,
        "drift_unseen": unseen,
        "checks": checks,
        # The single question somebody wants answered, and the honest answer
        # for most short runs is no.
        "interpretable": not (thin or still_drifting or unmeasurable
                              or undecidable or (assessments and not varying)),
    }


def _worked_out(assessment: Assessment, field: str) -> str:
    """Said after a number worked out here from the series, where no record
    holds it; nothing after one read from its record."""
    return "" if field in assessment.recorded else " (worked out here; no record holds it)"


def _six_figures(value: float) -> float:
    """A number kept to five places, or to six significant figures where
    that keeps more (NaN and infinities as they are)."""
    value = float(value)
    if not np.isfinite(value) or value == 0:
        return value
    return round(value, max(5, 5 - int(np.floor(np.log10(abs(value))))))
