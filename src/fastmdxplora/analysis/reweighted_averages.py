"""Reporting a biased run's analyses as the unbiased averages they are not.

Sixteen analyses run on the production trajectory and each reports a mean. On
a metadynamics run every one of those means is an average over a distribution
the bias deliberately flattened, and reported without qualification it reads
as a measurement of the system. The report already says so in its methods.
This computes the correction it points at.

Only metadynamics gets weights, and the other two biased methods are left
alone deliberately rather than overlooked. An umbrella window is a separate
simulation held where it was put; what combines the windows is the potential
of mean force, not a weighted average across them. A steered pull is not an
equilibrium ensemble at all, so there is no set of weights that turns it into
one. Both are stated in the methods text and neither is fixable here.

What comes out is both numbers side by side -- the raw average over the
biased frames and the reweighted one with its standard error -- with what the
second rests on: Kish's weight-concentration effective frames, and the
independent samples, that count divided by the statistical inefficiency of
the collective variable. A reweighted mean over a thousand frames whose
weight sits in five of them is a mean over five, and quoting it without that
number is the failure mode this is built to avoid.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from fastmdxplora.analysis.plotting import new_figure, save_figure, colour
from fastmdxplora.analysis.reweight import (
    KB_KJ_PER_MOL_K,
    Weights,
    reweighted_estimate,
    weighted_mean,
    weighted_standard_deviation,
    weights_from_bias,
)
from fastmdxplora.utils.logging import get_logger
from fastmdxplora.refusals import StudyError
from fastmdxplora.statistics import MINIMUM_EFFECTIVE_SAMPLES, independent_samples_said
from fastmdxplora.analysis.plotting import closes_what_it_opens as _closes_what_it_opens

logger = get_logger("analysis.reweighted")

#: Below this many effective frames a reweighted average is reported with a
#: warning attached. The number is not a threshold for correctness -- the
#: estimate is what it is -- but for whether it carries enough frames to be
#: worth reading, and fifty is where a mean stops being dominated by a
#: handful of them.
USABLE_EFFECTIVE_FRAMES = 50.0

#: If the run reached equilibrium temperature somewhere other than 300 K and
#: nothing recorded it, the weights would be silently wrong by the ratio of
#: the temperatures. Falling back is still better than refusing, but it is
#: written into the record so it is not mistaken for a reading.
FALLBACK_TEMPERATURE_K = 300.0


# ---------------------------------------------------------------------------
# Reading what PLUMED left behind
# ---------------------------------------------------------------------------
def read_colvar(path: str | Path) -> dict[str, np.ndarray]:
    """Read a PLUMED COLVAR file by its declared field names.

    The header names the columns, and reading by name rather than position
    matters here: a metadynamics COLVAR is ``time, cv, metad.bias`` but a
    steered one is ``time, cv, pull.work, pull.bias``, and column two means
    something different in each.
    """
    text = Path(path).read_text(encoding="utf-8")
    fields: list[str] = []
    rows: list[list[float]] = []

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            # "#! FIELDS time cv metad.bias"
            parts = stripped.lstrip("#!").split()
            if parts and parts[0] == "FIELDS":
                fields = parts[1:]
            continue
        try:
            rows.append([float(value) for value in stripped.split()])
        except ValueError:
            continue

    if not rows:
        return {}

    width = min(len(row) for row in rows)
    table = np.array([row[:width] for row in rows], dtype=float)
    if not fields or len(fields) < width:
        fields = [f"column_{index}" for index in range(width)]
    return {name: table[:, index] for index, name in enumerate(fields[:width])}


def _run_directory(output_dir: Path) -> list[Path]:
    """Directories a run's simulation outputs might sit under.

    The analysis output directory is ``<run>/analysis``, so the simulation
    files are one level up and then into ``simulation/``. Both the nested and
    flat layouts are checked because the umbrella windows use the other one.
    """
    here = Path(output_dir)
    candidates: list[Path] = []
    for parent in (here, here.parent, here.parent.parent):
        candidates.extend((parent / "simulation", parent))
    return candidates


def _find(output_dir: Path, filename: str) -> Path | None:
    for directory in _run_directory(output_dir):
        candidate = directory / filename
        if candidate.is_file():
            return candidate
    return None


def run_temperature(output_dir: Path) -> float:
    """The temperature a run's analyses take it to have been at."""
    return _temperature(output_dir)[0]


def _temperature(output_dir: Path) -> tuple[float, bool]:
    """The production temperature, and whether it was actually found."""
    path = _find(output_dir, "simulation_parameters.json")
    if path is not None:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            record = {}
        for holder in (record, record.get("plan") or {},
                       record.get("parameters") or {}):
            if isinstance(holder, dict) and holder.get("temperature_K"):
                return float(holder["temperature_K"]), True
    return FALLBACK_TEMPERATURE_K, False


#: What each method leaves beside the run. The script is written under the
#: method's own name, so it says which bias was applied even where the result
#: file is missing because the run stopped early.
METHOD_MARKERS = (
    ("umbrella", "umbrella.plumed"),
    ("steered", "steered.plumed"),
    ("metadynamics", "metadynamics.plumed"),
)

#: Why no set of weights recovers an equilibrium average from these two. Both
#: are stated in the report's methods text; these are the same claims, put
#: where the numbers are.
NOT_REWEIGHTABLE = {
    "umbrella": (
        "This run is one window of an umbrella study, held at its own position "
        "on the coordinate by a harmonic restraint. Its averages describe a "
        "system held there and do not describe the unrestrained "
        "system, nor comparable between windows, which differ because the "
        "restraints differ. What combines the windows is the potential of "
        "mean force, not an average of any quantity across them."),
    "steered": (
        "Production was a steered pull, which is not an equilibrium ensemble: "
        "the system was dragged along the coordinate rather than sampling it. "
        "These averages describe the pulling, and no reweighting recovers an "
        "equilibrium average from a single non-equilibrium trajectory."),
}


def _configured_cv(output_dir: Path) -> str | None:
    """What the run was told to bias, as opposed to what PLUMED labelled it."""
    path = _find(output_dir, "simulation_parameters.json")
    if path is None:
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    for holder in (record, record.get("plan") or {},
                   record.get("parameters") or {}):
        if not isinstance(holder, dict):
            continue
        metad = holder.get("metadynamics")
        if isinstance(metad, dict) and metad.get("collective_variable"):
            return str(metad["collective_variable"])
    return None


def before_deposition(hills: Any, times_ps: Any) -> np.ndarray:
    """Frame times moved so a hill laid *at* time t is not felt at time t.

    PLUMED prints the bias for a step before depositing that step's hill, and
    HILLS and COLVAR usually share a stride, so counting a hill as felt at its
    own deposition time is wrong on every row. On a real run it put the
    reconstruction out by 1.200 kJ/mol against PLUMED's own record -- exactly
    one hill at the configured height, which is what made it identifiable.

    A trajectory's clock is in single precision, so late in a run a frame
    saved with a hill can read a little after it. A frame within that
    precision of a hill is at it, and is put just before; any other is left.
    """
    from fastmdxplora.analysis.frame_coordinate import rows_of_frames

    times = np.asarray(times_ps, dtype=float)
    deposition = np.asarray(hills.time_ps, dtype=float)
    if times.size == 0 or deposition.size == 0:
        return times
    at = rows_of_frames(times, deposition)
    return np.where(at >= 0, np.nextafter(deposition[at], -np.inf), times)


def biasing_method(output_dir: Path) -> str | None:
    """Which method biased this run, from what it left on disk."""
    for method, marker in METHOD_MARKERS:
        if _find(output_dir, marker) is not None:
            return method
    return None


def deposited_heights(hills: Any) -> np.ndarray:
    """The heights actually added to the bias, from what HILLS records.

    For a well-tempered run PLUMED does not store the height it deposited. It
    stores that height multiplied by y/(y-1), where y is the bias factor, so
    that summing the file gives the free energy directly -- which is the
    convention `metad_surface` relies on and must keep.

    Reconstructing the *bias* needs it undone. Summing the stored heights
    overstates the bias by y/(y-1): 11.1% at a bias factor of 10, which is
    what a real run showed against PLUMED's own record of the same quantity.
    That error does not cancel between V and c(t) -- both scale by the same
    factor, so their difference scales too, and since the weights go as
    exp((V - c(t))/RT) a scaled exponent is an effective-temperature error.
    It sharpens the weights, understates the effective sample size, and
    biases every average that rests on them.

    A run that was not tempered stores what it deposited, and needs nothing.
    """
    heights = np.asarray(hills.height, dtype=float)
    factor = float(getattr(hills, "bias_factor", 1.0) or 1.0)
    if factor <= 1.0:
        return heights
    return heights * (factor - 1.0) / factor


# ---------------------------------------------------------------------------
# The time-dependent offset, without which the weights measure the clock
# ---------------------------------------------------------------------------
#: Points across the collective variable for the two integrals below, at the
#: least; as many more as put four in the narrowest hill's width.
C_OF_T_GRID_POINTS = 320
C_OF_T_POINTS_PER_WIDTH = 4
#: With several variables, over them all: at the least, and at the most, where
#: two to a width are wanted.
C_OF_T_ND_POINTS = (1_600, 20_000)


def felt_bias(hills: Any, heights: np.ndarray, *, times: Any, values: Any,
              periodic: "bool | tuple[bool, ...]") -> np.ndarray:
    """The bias each frame felt, measured the short way round on a circle.

    A frame at -175 degrees is fifteen degrees from a hill at +170, not three
    hundred and forty-five, and summed straight it feels none of that hill --
    so its weight ignores the bias that was actually there.

    Each hill is counted once, at its nearest image, with the kernel HILLS
    names for it: that is the bias PLUMED applied. A hill PLUMED cuts reaches
    3.54 widths, so with a width of a fifth of a radian no other image could
    reach the frame.
    """
    from fastmdxplora.simulation.metad_surface import (
        bias_from_hills_nd, sum_of_hills)

    frames = np.asarray(values, dtype=float)
    # The hills laid at or before each frame.
    laid = np.searchsorted(
        hills.time_ps, np.asarray(times, dtype=float), side="right")
    if getattr(hills, "n_dims", 1) > 1:
        if frames.ndim != 2 or frames.shape[1] != hills.n_dims:
            raise StudyError(
                f"The hills hold {hills.n_dims} biased variables but frame "
                f"coordinates have shape {frames.shape}."
            , code="simulation.bias.dimension_mismatch")
        wrap = tuple(periodic) if not isinstance(periodic, bool) else (
            (periodic,) * hills.n_dims)
        return bias_from_hills_nd(
            hills, frames, heights=heights, periodic=wrap, laid=laid)

    return sum_of_hills(
        frames[:, None], np.asarray(hills.centre, dtype=float)[:, None],
        np.asarray(hills.sigma, dtype=float)[:, None], heights,
        periodic=(bool(periodic),), kernel=getattr(hills, "kernel", None),
        laid=laid)


def c_of_t(hills: Any, times_ps: np.ndarray, temperature_K: float,
           periodic: "bool | tuple[bool, ...]" = False) -> np.ndarray:
    """The offset that makes a running bias usable for reweighting.

    The bias grows as hills accumulate, so exp(V(s,t)/RT) grows with time
    wherever the system happens to be. Weighting by it alone therefore ranks
    frames by when they were written: on a four-nanosecond well-tempered run
    the last fifth of the frames carried the entire weight, and a reweighted
    average over five hundred frames rested on seven. That is not a bias that
    has not converged -- it happens to a fully converged run -- and no warning
    about convergence covers it.

    Tiwary and Parrinello's c(t) is the term that removes it: the free-energy
    offset of the biased ensemble at time t, so that V - c(t) measures where
    the system is on the coordinate rather than how late it is in the run.
    For a well-tempered run with bias factor y,

        c(t) = RT ln [ int ds e^{(y/(y-1)) V(s,t)/RT}
                       / int ds e^{(1/(y-1)) V(s,t)/RT} ]

    and the y -> infinity limit of that, which is the ratio to a flat
    integral, is the form for a run that was not tempered.
    """
    if getattr(hills, "n_dims", 1) > 1:
        wrap = tuple(periodic) if not isinstance(periodic, bool) else (
            (periodic,) * hills.n_dims)
        return _c_of_t_nd(hills, times_ps, temperature_K, periodic=wrap)

    from fastmdxplora.simulation.metad_surface import sum_of_hills

    kT = KB_KJ_PER_MOL_K * float(temperature_K)
    order = np.argsort(hills.time_ps)
    hill_times = np.asarray(hills.time_ps, dtype=float)[order]
    centres = np.asarray(hills.centre, dtype=float)[order]
    sigmas = np.asarray(hills.sigma, dtype=float)[order]
    heights = deposited_heights(hills)[order]

    if periodic:
        # The whole turn. c(t) integrates over the coordinate's domain, and
        # for a circle that is all of it -- a grid bounded by where hills
        # happened to land would leave out the arc they wrap around.
        low, width = -np.pi, 2.0 * np.pi
    else:
        span = 3.0 * float(np.max(sigmas))
        low = float(np.min(centres)) - span
        width = float(np.max(centres)) + span - low
    points = max(C_OF_T_GRID_POINTS, min(20_000, int(np.ceil(
        C_OF_T_POINTS_PER_WIDTH * width / float(np.min(sigmas))))))
    grid = _middles(low, low + width, points)

    def laid_on(start: int, stop: int) -> np.ndarray:
        block = slice(start, stop)
        return sum_of_hills(
            grid[:, None], centres[block, None], sigmas[block, None],
            heights[block], periodic=(bool(periodic),),
            kernel=getattr(hills, "kernel", None))

    return _offsets_felt(hills, hill_times, times_ps, kT, grid.size, laid_on)


def _middles(low: float, high: float, count: int) -> np.ndarray:
    """The middles of equal intervals: a plain sum over them is an integral
    over exactly the domain, with neither end counted twice or too much."""
    return low + (np.arange(count) + 0.5) * (high - low) / count


def _offsets_felt(hills: Any, hill_times: np.ndarray, times_ps: Any, kT: float, points: int,
                  laid_on: Any) -> np.ndarray:
    """c(t) for each frame, from the hills laid before it.

    c changes at a hill and nowhere else, by about a hill's height while the
    landscape fills. It was evaluated at 200 times and read on the line
    between them, up to 1.4 kJ/mol from what it was at a frame; here it is
    taken after every count of hills that some frame has before it.
    ``laid_on(start, stop)`` is the bias of those hills on the grid.
    """
    before = np.searchsorted(hill_times, before_deposition(hills, times_ps), side="left")
    counts, of_frame = np.unique(before, return_inverse=True)

    factor = float(hills.bias_factor)
    if factor > 1.0:
        scale_numerator = factor / (factor - 1.0)
        scale_denominator = 1.0 / (factor - 1.0)
    else:
        # Not tempered: the bias converges on -F directly, and the
        # denominator becomes the flat integral over the grid.
        scale_numerator, scale_denominator = 1.0, 0.0

    def log_integral(values: np.ndarray) -> float:
        """log sum exp, shifted so a bias of 100 kJ/mol does not overflow."""
        peak = float(np.max(values))
        return float(np.log(np.sum(np.exp(values - peak))) + peak)

    # Accumulated in place rather than as a hills-by-grid matrix: a long run
    # deposits a hundred thousand hills, and that matrix would be gigabytes.
    bias = np.zeros(points)
    offsets = np.empty(counts.size)
    laid = 0
    for index, count in enumerate(counts):
        if count > laid:
            bias += laid_on(laid, int(count))
            laid = int(count)
        offsets[index] = kT * (
            log_integral(scale_numerator * bias / kT)
            - log_integral(scale_denominator * bias / kT))
    return offsets[of_frame.reshape(-1)]


def _c_of_t_nd(
    hills: Any,
    times_ps: np.ndarray,
    temperature_K: float,
    *,
    periodic: tuple[bool, ...],
) -> np.ndarray:
    """Multidimensional c(t), integrated on one axis per biased variable."""
    from fastmdxplora.simulation.metad_surface import Hills, bias_from_hills_nd

    if len(periodic) != hills.n_dims:
        raise StudyError(
            f"The hills hold {hills.n_dims} variables but periodicity has "
            f"{len(periodic)} entries."
        , code="simulation.bias.dimension_mismatch")

    kT = KB_KJ_PER_MOL_K * float(temperature_K)
    order = np.argsort(hills.time_ps)
    ordered = Hills(
        time_ps=np.asarray(hills.time_ps, dtype=float)[order],
        centre=np.asarray(hills.centre, dtype=float)[order],
        sigma=np.asarray(hills.sigma, dtype=float)[order],
        height=np.asarray(hills.height, dtype=float)[order],
        bias_factor=float(hills.bias_factor),
        kernel=getattr(hills, "kernel", None),
    )
    heights = deposited_heights(hills)[order]

    # Each axis over the coordinate's domain.
    ends: list[tuple[float, float]] = []
    wanted: list[float] = []
    for dim in range(hills.n_dims):
        centres = ordered.column(dim)
        sigmas = ordered.sigma_column(dim)
        span = 3.0 * float(np.max(sigmas))
        ends.append((-np.pi, np.pi) if periodic[dim] else (
            float(np.min(centres)) - span, float(np.max(centres)) + span))
        wanted.append(max(8.0, 2.0 * (ends[-1][1] - ends[-1][0]) / float(np.min(sigmas))))
    # Two points to the narrowest hill's width, the whole held between bounds:
    # a grid coarser than the hills does not see them.
    least, most = C_OF_T_ND_POINTS
    whole = float(np.prod(wanted))
    scale = (min(max(whole, least), most) / whole) ** (1.0 / hills.n_dims)
    axes = [_middles(low, high, max(8, int(round(scale * count))))
            for (low, high), count in zip(ends, wanted)]
    if whole > most:
        logger.warning(
            "The offset c(t) is integrated on %d points, coarser than half a hill's width: "
            "the hills are narrow for %d variables.", int(np.prod([a.size for a in axes])),
            hills.n_dims)
    mesh = np.meshgrid(*axes, indexing="ij")
    points = np.column_stack([axis.ravel() for axis in mesh])

    def laid_on(start: int, stop: int) -> np.ndarray:
        return bias_from_hills_nd(ordered, points, heights=heights, start=start, upto=stop,
                                  periodic=periodic)

    return _offsets_felt(hills, ordered.time_ps, times_ps, kT, len(points), laid_on)


# ---------------------------------------------------------------------------
# The weights for a run
# ---------------------------------------------------------------------------
#: Said where another file of a run's frames is not at the times it is given.
TIMES_NOT_THE_RUN_S = (
    "The file analysed is not the run's own trajectory, and its frames are not those the run "
    "saved at the times they are given, so which hills each frame felt is not known. The frames "
    "of a file are timed from its first: to weight a part of a run, analyse its own trajectory "
    "with `analysis.first`, `analysis.last` or `analysis.stride`.")
#: And where the run's own frames are not there to compare, or tell nothing.
TIMES_NOT_CHECKED = (
    "The file analysed is not the run's own trajectory, and it could not be checked that its "
    "frames are the run's at the times they are given, so which hills each frame felt is not "
    "known. To weight them, analyse the run's own trajectory, or a copy with all the atoms "
    "that the run saved.")


def weights_for_run(
    output_dir: Path,
    frame_times_ps: Any,
    trajectory: Any = None,
    *,
    the_run_s_file: bool = True,
) -> tuple[Weights | None, dict[str, Any]]:
    """Per-frame weights undoing the metadynamics bias, where one was applied.

    Returns ``(None, provenance)`` for any run that was not biased by
    metadynamics -- plain MD, a steered pull, an umbrella window -- because
    none of those has a set of weights that recovers an equilibrium average.

    The bias each frame felt is rebuilt from the hills deposited before it, at
    that frame's own value of the collective variable: PLUMED's row where it
    wrote one at that step, else the value in the frame itself, computed from
    ``trajectory`` (:mod:`fastmdxplora.analysis.frame_coordinate`). Where
    neither can be had the variable is read between the rows, and not PLUMED's
    bias column: the bias is a sum of narrow Gaussians, which a straight line
    misstates far more.

    ``the_run_s_file`` is False for another file of the run's frames, whose
    times are counted from its own start: a second half was weighted with the
    hills of the first. Its frames are weighted where they are the run's at
    the times they are given, by the run's own or by PLUMED's rows.
    """
    from fastmdxplora.analysis.frame_coordinate import (
        between_rows, coordinate_of_frames, rows_of_frames)
    from fastmdxplora.simulation.metad_surface import (
        hill_kernel_record, read_hills)

    provenance: dict[str, Any] = {"applies": False, "reason": None}

    hills_path = _find(output_dir, "HILLS")
    if hills_path is None:
        provenance["reason"] = (
            "No HILLS beside this run, so no bias was deposited on the "
            "trajectory and its averages are already equilibrium averages.")
        return None, provenance

    colvar_path = _find(output_dir, "COLVAR")
    if colvar_path is None:
        provenance["reason"] = (
            "Hills were deposited but no COLVAR records where the run went, "
            "so the bias each frame felt cannot be worked out. The averages "
            "below are over the biased ensemble.")
        return None, provenance

    try:
        hills = read_hills(hills_path)
    except (OSError, ValueError) as exc:
        provenance["reason"] = f"The hills could not be read: {exc}"
        return None, provenance

    colvar = read_colvar(colvar_path)
    cv_names = [name for name in colvar
                if name != "time" and not name.endswith("bias")]
    if not cv_names or "time" not in colvar:
        provenance["reason"] = (
            "COLVAR holds no collective variable column, so the frames "
            "cannot be placed on the coordinate the bias acted along.")
        return None, provenance
    if len(cv_names) != hills.n_dims:
        provenance["reason"] = (
            f"HILLS contains {hills.n_dims} biased variable(s), but COLVAR "
            f"contains {len(cv_names)} collective-variable column(s) "
            f"({', '.join(cv_names)}). Reweighting needs exactly one COLVAR "
            "coordinate for each HILLS dimension."
        )
        return None, provenance

    times = np.asarray(frame_times_ps, dtype=float)
    if times.size == 0:
        provenance["reason"] = "The trajectory holds no frames to weight."
        return None, provenance

    # A torsion is a circle, and every Gaussian sum below has to measure the
    # separation the short way round: a frame at -175 degrees is 15 degrees
    # from a hill at +170, not 345. Decided from the configured name before
    # anything is summed, because both the felt bias and the offset need it.
    from fastmdxplora.simulation.umbrella import PERIODIC_VARIABLES

    if hills.n_dims == 1:
        variable: Any = _configured_cv(output_dir) or cv_names[0]
        periodic: Any = variable in PERIODIC_VARIABLES
    else:
        from fastmdxplora.simulation.metad_surface import periodic_dimensions

        variable = cv_names
        script = _find(output_dir, "plumed.dat")
        periodic = (periodic_dimensions(script, hills.n_dims)
                    if script is not None else (False,) * hills.n_dims)

    # The coordinate where each frame was: PLUMED's own row where one was
    # written at that step, else computed from the frame's atoms. Between two
    # rows it is a guess, and only where the variable is not one of those.
    wraps = (bool(periodic),) if hills.n_dims == 1 else tuple(map(bool, periodic))
    table = np.column_stack([colvar[name] for name in cv_names])
    rows = rows_of_frames(times, colvar["time"])
    columns = np.column_stack([
        between_rows(times, colvar["time"], table[:, i], wraps[i])
        for i in range(hills.n_dims)])
    columns[rows >= 0] = table[rows[rows >= 0]]
    missed = int(np.count_nonzero(rows < 0))
    source = "PLUMED's row at each frame"
    if missed:
        sigmas = np.asarray(hills.sigma, dtype=float).reshape(len(hills), -1)
        own, why_not = ((None, "the trajectory was not at hand") if trajectory is None
                        else coordinate_of_frames(
            trajectory, colvar_path.parent, cv_names, table, colvar["time"], rows,
            np.median(sigmas, axis=0), wraps))
        if own is not None:
            columns[rows < 0] = own
            source = "computed from the frame, where PLUMED wrote no row at it"
        else:
            source = "on the line between PLUMED's rows, where it wrote none at the frame"
    if not the_run_s_file and trajectory is not None:
        from fastmdxplora.analysis.frame_coordinate import (
            DISAGREES, NOT_ITS_FRAMES, same_frames)

        its_own = same_frames(trajectory, colvar_path.parent)
        if its_own is None and not missed:
            _none, why_not = coordinate_of_frames(
                trajectory, colvar_path.parent, cv_names, table, colvar["time"], rows,
                np.median(np.asarray(hills.sigma, dtype=float).reshape(len(hills), -1), axis=0),
                wraps)
        if its_own is None:
            its_own = True if not why_not else None
            # The run's own there and nothing told by it (places rounded, atoms
            # numbered otherwise), a coordinate that is off tells no more.
            if (why_not in (DISAGREES, NOT_ITS_FRAMES)
                    and not (colvar_path.parent / "production.dcd").is_file()):
                its_own = False
        if not its_own:
            provenance["reason"] = (TIMES_NOT_CHECKED if its_own is None
                                    else TIMES_NOT_THE_RUN_S)
            return None, provenance
        provenance["frames_checked"] = True
    provenance["frame_coordinate"] = {
        "source": source, "frames_between_rows": missed, "frames": int(times.size),
        "interpolated": bool(missed and own is None),
        **({"why": why_not} if missed and own is None else {})}
    frame_cv = columns[:, 0] if hills.n_dims == 1 else columns

    provenance["walls"] = walls_that_held(colvar_path.parent, columns, cv_names, wraps)

    heights = deposited_heights(hills)
    felt = felt_bias(
        hills, heights, times=before_deposition(hills, times),
        values=frame_cv, periodic=periodic)

    temperature, measured = _temperature(output_dir)

    # Without this the weights rank frames by when they were written rather
    # than by where the system was, and the average collapses onto the last
    # few. See `c_of_t`.
    offset = c_of_t(hills, times, temperature, periodic=periodic)
    corrected = felt - offset

    # Whether the surface converged is already judged by the simulation phase,
    # and judging it a second time here by a different rule would let a run
    # be converged in the report and provisional in the analyses.
    from fastmdxplora.simulation.metad_surface import (
        NOT_CONVERGED, NOT_JUDGED, run_surface_file, why_provisional)

    converged = False
    why = NOT_JUDGED
    surface = run_surface_file(Path(output_dir).parent, output_dir) or _find(
        output_dir, "metadynamics_surface.json")
    if surface is not None:
        try:
            record = json.loads(surface.read_text(encoding="utf-8"))
            # A record written before a refusal of more than one variable was
            # labelled provisional says it was not, beside the refusal.
            converged = not (record.get("refused") or record.get("provisional", True))
            why = why_provisional(record) or NOT_JUDGED
        except (OSError, json.JSONDecodeError):
            converged = False

    weights = weights_from_bias(
        corrected, temperature_K=temperature, converged=converged,
        why="" if why.short == NOT_CONVERGED.short else why.short)

    # The weights are a function of the collective variable, so they are
    # correlated in time as it is, and Kish's count treats every frame as
    # independent. Read on the frames, in frames; a torsion through its sine
    # and cosine, so a crossing of +-180 degrees is not read as a jump.
    cv_inefficiency = _cv_inefficiency(frame_cv, periodic)

    # PLUMED computed the same quantity as it went. Comparing against it is
    # the only independent check available on this reconstruction, and a
    # disagreement means the frames have been placed on the wrong coordinate.
    agreement: float | None = None
    bias_column = next((name for name in colvar if name.endswith("bias")), None)
    if bias_column is not None and colvar[bias_column].size > 1:
        ours = felt_bias(
            hills, heights,
            times=before_deposition(hills, colvar["time"]),
            values=(colvar[cv_names[0]] if hills.n_dims == 1 else
                    np.column_stack([colvar[name] for name in cv_names])),
            periodic=periodic)
        theirs = colvar[bias_column]
        spread = float(np.max(theirs) - np.min(theirs))
        if spread > 0:
            agreement = float(np.max(np.abs(ours - theirs)) / spread)

    provenance.update({
        "applies": True,
        "reason": None,
        "hills": len(hills),
        "hill_kernel": hill_kernel_record(hills.kernel),
        "bias_factor": hills.bias_factor,
        # PLUMED's column label is whatever the script called it -- "cv" --
        # which tells a reader nothing about what was biased. The configured
        # name is kept where it can be found, with the label beside it.
        "collective_variable": variable,
        "periodic": periodic,
        "colvar_column": (cv_names[0] if hills.n_dims == 1 else cv_names),
        "temperature_K": temperature,
        "temperature_from_record": measured,
        # A bias converges; `settled` is what runs already on disk carry.
        "converged": converged,
        "settled": converged,
        "why_provisional": None if converged else {
            "short": why.short, "averages": why.averages},
        "estimator": "Tiwary-Parrinello c(t)",
        "c_of_t_range_kjmol": [float(np.min(offset)), float(np.max(offset))],
        "effective_sample_size": weights.effective_sample_size,
        "usable_fraction": weights.usable_fraction,
        "cv_statistical_inefficiency": cv_inefficiency,
        "independent_samples": (weights.effective_sample_size
                                / max(cv_inefficiency, 1.0)),
        "note": weights.note,
        "largest_disagreement_with_plumed": agreement,
    })
    return weights, provenance


def walls_that_held(output_dir: Path, columns: Any, names: list[str],
                    wraps: tuple[bool, ...]) -> list[dict[str, Any]]:
    """The walls of the script that ran, and how many frames were past each.

    The weights take away the bias metadynamics laid, which HILLS records, and
    not a wall's: where one acted, the averages are of the system as it held
    it. ``frames_past`` is None for one along what COLVAR does not hold, as a
    funnel's is, or written in a way not read here."""
    from fastmdxplora.report.biasing import bias_of
    from fastmdxplora.simulation.umbrella import variable_unit

    script = _find(output_dir, "plumed.dat")
    bias = None if script is None else bias_of(script.parent)
    if bias is None:
        return []
    values = np.asarray(columns, dtype=float).reshape(len(columns), -1)
    variable = _configured_cv(output_dir) if len(names) == 1 else None
    found = []
    for action in bias.named("UPPER_WALLS", "LOWER_WALLS"):
        upper = action.name == "UPPER_WALLS"
        along = [one for one in action.words.get("ARG", "").split(",") if one] or [None]
        places, offsets = action.numbers("AT"), action.numbers("OFFSET")
        for index, arg in enumerate(along):
            wall: dict[str, Any] = {"side": "upper" if upper else "lower", "along": arg,
                                    "at": None, "frames_past": None}
            found.append(wall)
            if arg not in names or len(places) != len(along) or (
                    "OFFSET" in action.words and len(offsets) != len(along)):
                continue
            if variable:
                wall.update(variable=variable, unit=variable_unit(variable))
            column = names.index(arg)
            past = values[:, column] - places[index]
            if wraps[column]:
                past = np.arctan2(np.sin(past), np.cos(past))
            # PLUMED's OFFSET moves either wall inwards.
            within = offsets[index] if offsets else 0.0
            # Where it begins to act.
            wall["at"] = places[index] - within if upper else places[index] + within
            wall["frames_past"] = int(np.count_nonzero(
                past + within > 0 if upper else past - within < 0))
    return found


def _cv_inefficiency(frame_cv: Any, periodic: Any) -> float:
    """The statistical inefficiency of the biased variable(s) on the frames:
    the largest over its columns, a periodic column read through its sine and
    cosine."""
    from fastmdxplora.statistics import statistical_inefficiency

    array = np.asarray(frame_cv, dtype=float)
    columns = [array] if array.ndim == 1 else [array[:, k] for k in range(array.shape[1])]
    wraps = ((bool(periodic),) * len(columns) if isinstance(periodic, bool)
             else tuple(bool(p) for p in periodic))
    g = 1.0
    for column, wrap in zip(columns, wraps):
        for series in ((np.sin(column), np.cos(column)) if wrap else (column,)):
            series = series[np.isfinite(series)]
            if series.size >= 3 and np.ptp(series) > 0.0:
                g = max(g, statistical_inefficiency(series))
    return float(g)


# ---------------------------------------------------------------------------
# Pulling a per-frame series out of a finished analysis
# ---------------------------------------------------------------------------
def frame_series(result: Any, spec: tuple[str | None, str],
                 n_frames: int) -> np.ndarray | None:
    """The per-frame scalar an analysis reported, or ``None`` if it has none.

    The length check is the point. SASA in per-residue mode returns a row per
    residue per frame, and averaging that against per-frame weights would
    line the two up by position and produce a number that is not wrong so
    much as meaningless.
    """
    column, _ = spec
    data = getattr(result, "data", result)
    if data is None:
        return None

    if isinstance(data, pd.DataFrame):
        if column is None or column not in data.columns:
            return None
        series = data[column].to_numpy(dtype=float)
    else:
        array = np.asarray(data, dtype=float)
        if array.ndim == 2:
            # A breakdown table whose first column is the total.
            array = array[:, 0]
        elif array.ndim != 1:
            return None
        series = array

    if series.size != n_frames or not np.all(np.isfinite(series)):
        return None
    return series


def frame_labels(result: Any, n_frames: int | None) -> dict[str, np.ndarray]:
    """Per-frame categorical labels an analysis reported, keyed by method:
    one for each of ``n_frames``, or of any number where it is None (the
    frames they are of then read by :func:`labelled_frames`).

    Clustering returns a mapping of method name to labels because it runs
    several and they disagree in useful ways; a single array is accepted too
    so this does not assume that shape.
    """
    data = getattr(result, "data", result)
    if data is None:
        return {}

    candidates: dict[str, Any]
    if isinstance(data, dict):
        candidates = data
    else:
        candidates = {"": data}

    labels: dict[str, np.ndarray] = {}
    for method, values in candidates.items():
        try:
            array = np.asarray(values).ravel()
        except (TypeError, ValueError):
            continue
        if array.ndim != 1 or (n_frames is not None and array.size != n_frames):
            continue
        # Labels, not measurements: a float column would make every frame its
        # own category and produce a table with one row per frame.
        if not np.issubdtype(array.dtype, np.integer):
            continue
        labels[str(method)] = array
    return labels


def labelled_frames(result: Any, n_frames: int, n_labels: int
                    ) -> tuple["np.ndarray | None", str]:
    """The frames, of the ``n_frames`` analysed, that ``n_labels`` labels are
    of, and why where they cannot be said: from the analysis's own record
    of the frames it read (``findings.frames`` in its ``options.json``: its
    first frame and stride, as clustering at most ``max_frames`` records
    them), else every frame where there is one label for each.

    Labels of every k-th frame were left out of the reweighting where they
    were not one per frame, so a biased run of more than 5,000 frames,
    which clustering strides by default, had no reweighted populations and
    nothing said so."""
    first, stride, read = 0, 1, False
    path = getattr(result, "options_path", None)
    if path is not None:
        try:
            found = json.loads(Path(path).read_text(encoding="utf-8"))
            frames = (found.get("findings") or {}).get("frames") or {}
        except (OSError, ValueError, AttributeError):
            frames = None
        if isinstance(frames, dict) and frames:
            given_first, given_stride = frames.get("first_frame", 0), frames.get("stride", 1)
            if not all(isinstance(v, int) and not isinstance(v, bool)
                       for v in (given_first, given_stride)) or given_first < 0 \
                    or given_stride < 1:
                return None, (f"its record of the frames it read gives first frame "
                              f"{given_first!r} and stride {given_stride!r}")
            first, stride, read = given_first, given_stride, True
    expected = -(-(n_frames - first) // stride) if n_frames > first else 0
    if n_labels != expected:
        where = ("its record of the frames it read" if read
                 else "no record of the frames it read")
        every = f"every {_ordinal(stride)} frame" if stride > 1 else "every frame"
        return None, (f"{n_labels:,} labels, where {where} gives {expected:,} of the "
                      f"{n_frames:,} frames analysed ({every} from frame {first:,})")
    return first + stride * np.arange(n_labels), ""


def _ordinal(k: int) -> str:
    """2nd, 3rd, 11th."""
    if 10 <= k % 100 <= 20:
        return f"{k}th"
    return f"{k}{({1: 'st', 2: 'nd', 3: 'rd'}).get(k % 10, 'th')}"


def weights_of_frames(weights: Weights, frames: np.ndarray) -> "Weights | None":
    """The weights of ``frames`` alone, normalised to sum to their count,
    with their own weight-concentration effective frames; None where a
    frame has no weight that can be read (past the weights, or not finite
    and positive)."""
    values = np.asarray(weights.values, dtype=float)
    frames = np.asarray(frames, dtype=np.int64)
    if frames.size == 0 or frames.min() < 0 or frames.max() >= values.size:
        return None
    chosen = values[frames]
    total = float(np.sum(chosen))
    if not np.all(np.isfinite(chosen)) or np.any(chosen < 0) or total <= 0:
        return None
    chosen = chosen * (chosen.size / total)
    effective = float(np.sum(chosen) ** 2 / np.sum(chosen ** 2))
    return Weights(chosen, effective, weights.converged, weights.note)


def populations(labels: np.ndarray, weights: Weights) -> list[dict[str, Any]]:
    """How often each state was really visited, against how often it appeared.

    A population is the mean of an indicator, so it reweights exactly as any
    other average does -- and it is the quantity a bias distorts most, since
    escaping a well is what the bias is for.
    """
    rows: list[dict[str, Any]] = []
    for value in np.unique(labels):
        indicator = (labels == value).astype(float)
        raw = float(np.mean(indicator))
        corrected = weighted_mean(indicator, weights)
        rows.append({
            "label": int(value),
            "raw_fraction": raw,
            "reweighted_fraction": corrected,
            "shift_percent": (
                100.0 * (corrected - raw) / raw if raw > 0 else float("nan")),
        })
    return rows


# ---------------------------------------------------------------------------
# The pass itself
# ---------------------------------------------------------------------------
def reweight_results(
    results: dict[str, Any],
    registry: dict[str, type],
    *,
    n_frames: int,
    frame_times_ps: Any,
    output_dir: Path,
    solute_image: dict[str, Any] | None = None,
    solute_image_series: Any = None,
    trajectory: Any = None,
    the_run_s_file: bool = True,
) -> dict[str, Any] | None:
    """Recompute every reweightable average against the metadynamics bias.

    Returns the record written to disk, or ``None`` where no bias applies and
    there is nothing to correct. ``solute_image`` and ``solute_image_series``
    are the image check's finding and series over the same frames: where the
    solute met its own image in them, each reweighted average carries the
    note every mean of those frames carries
    (:func:`fastmdxplora.analysis.image_check.note_on_frames`), its error
    kept.
    """
    # Placing a frame in the deposition history compares this clock against
    # PLUMED's, and PLUMED's is real simulated time. A DCD read through
    # MDTraj used to hand over the frame index instead, so on a 100 ns run
    # every frame was matched against only the hills laid in the first 2 ns
    # -- the reweighting then under-corrected a fully biased ensemble, and
    # unlike the failure `felt_bias` documents, this one leaves the effective
    # sample size looking healthy and raises nothing. `loading` now marks an
    # unknown clock with NaN rather than a frame index, and this is where
    # that has to be refused: the comparison is the whole method.
    #
    # Gated on there being a bias at all, using this module's own detector
    # rather than a second reader of the same thing -- an ordinary unbiased
    # run has no correction to refuse and must not acquire a record saying
    # one was unavailable.
    method = biasing_method(Path(output_dir))
    times = np.asarray(frame_times_ps, dtype=float)
    if method is not None and times.size and not np.all(np.isfinite(times)):
        record = {
            "n_frames": int(n_frames),
            "applies": False,
            "biasing_method": method,
            "reason": (
                "How much simulated time separates the saved frames was not "
                "recorded, so they cannot be placed against the hills PLUMED "
                "deposited in real time -- and that placement is what undoing "
                "the bias consists of. Record the trajectory saving interval, "
                "or pass saving_interval_ps when loading, and the correction "
                "becomes available. The averages stand as averages over the "
                "biased ensemble."),
            "quantities": [],
            "populations": [],
            "warnings": [],
        }
        directory = Path(output_dir) / "reweighted"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "reweighted_averages.json").write_text(
            json.dumps(record, indent=2), encoding="utf-8")
        return record

    weights, provenance = weights_for_run(Path(output_dir), frame_times_ps, trajectory,
                                          the_run_s_file=the_run_s_file)
    if weights is None:
        method = biasing_method(Path(output_dir))
        if provenance.get("reason") in (TIMES_NOT_THE_RUN_S, TIMES_NOT_CHECKED):
            logger.warning("Not reweighted: %s", provenance["reason"])
            record = {"n_frames": int(n_frames), "applies": False,
                      "biasing_method": method or "metadynamics",
                      "reason": provenance["reason"], "quantities": [], "populations": [],
                      "warnings": []}
            directory = Path(output_dir) / "reweighted"
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "reweighted_averages.json").write_text(
                json.dumps(record, indent=2), encoding="utf-8")
            return record
        if method is None or method not in NOT_REWEIGHTABLE:
            # Either an ordinary run, whose averages are already equilibrium
            # averages, or metadynamics whose bias could not be read -- and
            # `weights_for_run` has already said why in the log.
            logger.debug("No reweighting: %s", provenance.get("reason"))
            return None

        # A biased run whose bias cannot be undone. Writing nothing left its
        # averages looking exactly like an ordinary run's in the report and
        # in the dashboard, which is the failure this whole pass exists to
        # prevent -- and worse here than for metadynamics, because there is
        # no corrected number to put beside them.
        record = {
            "n_frames": int(n_frames),
            "applies": False,
            "biasing_method": method,
            "reason": NOT_REWEIGHTABLE[method],
            "quantities": [],
            "populations": [],
            "warnings": [],
        }
        directory = Path(output_dir) / "reweighted"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "reweighted_averages.json").write_text(
            json.dumps(record, indent=2), encoding="utf-8")
        return record

    quantities: list[dict[str, Any]] = []
    for name, result in results.items():
        if getattr(result, "status", None) != "ok":
            continue
        spec = getattr(registry.get(name), "reweightable", None)
        if not spec:
            continue
        series = frame_series(result, spec, n_frames)
        if series is None:
            continue

        raw = float(np.mean(series))
        corrected = weighted_mean(series, weights)
        # The error on the reweighted mean, from a paired block bootstrap,
        # or the reason there is none: too few independent samples once
        # the frames' correlation is counted, not only the weights' spread.
        estimate = reweighted_estimate(
            series, weights,
            inefficiency=float(provenance.get("cv_statistical_inefficiency", 1.0)))
        item = {
            "analysis": name,
            "label": spec[1],
            "raw_mean": raw,
            "raw_std": float(np.std(series, ddof=1)) if series.size > 1 else float("nan"),
            "reweighted_mean": corrected,
            "reweighted_standard_error": estimate["standard_error"],
            "reweighted_std": weighted_standard_deviation(series, weights),
            "independent_samples": estimate["independent_samples"],
            "statistical_inefficiency": estimate["statistical_inefficiency"],
            # The number a reader wants: how far the bias moved this.
            "shift_percent": (
                100.0 * (corrected - raw) / raw if raw != 0 else float("nan")),
        }
        for key in ("not_a_measurement", "refusal", "is_a_floor", "note",
                    "spread_factor"):
            if key in estimate:
                item[key] = estimate[key]
        # Over every frame, as the reweighting weighs them all.
        if solute_image is not None and solute_image.get("reaches_its_image"):
            from fastmdxplora.analysis.image_check import note_on_frames

            image = note_on_frames(solute_image, solute_image_series, None,
                                   times_ps=frame_times_ps, analysis=name)
            if image:
                item["solute_image"] = image
        quantities.append(item)

    occupancies: list[dict[str, Any]] = []
    # Labels whose frames, or whose frames' weights, cannot be read: said by
    # name, never given a fraction unweighted.
    refused: list[dict[str, Any]] = []
    for name, result in results.items():
        if getattr(result, "status", None) != "ok":
            continue
        if not getattr(registry.get(name), "reweightable_populations", False):
            continue
        for method, labels in frame_labels(result, None).items():
            frames, why = labelled_frames(result, n_frames, labels.size)
            own = weights_of_frames(weights, frames) if frames is not None else None
            if own is None:
                why = why or ("a frame it labelled has no weight that can be read "
                              f"among the {len(weights.values):,} weights")
                refused.append({
                    "analysis": name, "method": method,
                    "code": "analysis.data.absent",
                    "said": (f"{name} ({method}) is not reweighted: {why}. Its "
                             "populations stand as counts over the biased frames.")})
                continue
            rows = populations(labels, own)
            if len(rows) < 2:
                # One state is not a population: nothing was distinguished,
                # and a table saying it was visited all of the time before and
                # after reweighting tells a reader nothing.
                continue
            entry: dict[str, Any] = {
                "analysis": name,
                "method": method,
                "states": rows,
            }
            if frames.size != n_frames:
                stride = int(frames[1] - frames[0]) if frames.size > 1 else 1
                entry.update(
                    first_frame=int(frames[0]), stride=stride,
                    n_frames_labelled=int(frames.size),
                    weight_concentration_effective_frames=own.effective_sample_size,
                    said=(f"Weighted by each labelled frame's own weight: "
                          f"{frames.size:,} of the {n_frames:,} frames, every "
                          + (f"{_ordinal(stride)} frame" if stride > 1 else "frame")
                          + f" from frame {int(frames[0]):,}, "
                          f"{own.effective_sample_size:.0f} weight-concentration "
                          "effective frames among them."))
            occupancies.append(entry)

    if not quantities and not occupancies and not refused:
        logger.debug("Bias found but no analysis reported a per-frame scalar.")
        return None

    warnings: list[str] = []
    independent = float(provenance.get("independent_samples",
                                       weights.effective_sample_size))
    if weights.effective_sample_size < USABLE_EFFECTIVE_FRAMES:
        warnings.append(
            f"The weights concentrate into {weights.effective_sample_size:.0f} "
            f"weight-concentration effective frames of {n_frames}, "
            f"{independent_samples_said(independent, about=True)} once their "
            "correlation in time is counted. These reweighted averages rest on so few, "
            "and they and the standard deviations beside them are "
            "correspondingly uncertain; a longer run is what fixes it.")
    elif independent < MINIMUM_EFFECTIVE_SAMPLES:
        warnings.append(
            f"{weights.effective_sample_size:.0f} weight-concentration "
            f"effective frames of {n_frames}, but the collective variable "
            f"decorrelates once every "
            f"{provenance.get('cv_statistical_inefficiency', 1.0):.0f} frames, "
            f"so they hold {independent_samples_said(independent, about=True)}. No "
            "error is given on these reweighted averages; a longer run is "
            "what fixes it.")
    why = None if weights.converged else (
        provenance.get("why_provisional") or why_averages_are_provisional({}))
    if why:
        warnings.append(why["averages"])
    if not provenance.get("temperature_from_record"):
        warnings.append(
            f"No production temperature was recorded, so the weights assume "
            f"{FALLBACK_TEMPERATURE_K:g} K. A run at another temperature "
            "would need these recomputed.")
    placed = provenance.get("frame_coordinate") or {}
    if placed.get("interpolated"):
        warnings.append(
            f"PLUMED wrote no value of the biased variable at "
            f"{placed['frames_between_rows']:,} of the {placed['frames']:,} frames, and it "
            f"was not computed from them ({placed.get('why')}), so theirs is read on the "
            "straight line between the values before and after. A variable that moves much "
            "between two of them is misplaced, and its frames' weights with it. Frames "
            "saved at multiples of `pace_steps` each have a value.")
    disagreement = provenance.get("largest_disagreement_with_plumed")
    if disagreement is not None and disagreement > 0.05:
        warnings.append(
            f"The reconstructed bias differs from the one PLUMED recorded by "
            f"up to {100 * disagreement:.0f}% of its range, which suggests "
            "the frames and the collective variable have not been lined up "
            "correctly. Treat these as provisional.")

    record = {
        "n_frames": int(n_frames),
        # Kish's count, which says how evenly the weight is spread and
        # treats the frames as independent. The key keeps its name for the
        # readers that already have it.
        "effective_sample_size": weights.effective_sample_size,
        "weight_concentration_effective_frames": weights.effective_sample_size,
        "independent_samples": independent,
        "cv_statistical_inefficiency": provenance.get(
            "cv_statistical_inefficiency"),
        "usable_fraction": weights.usable_fraction,
        "converged": weights.converged,
        "settled": weights.converged,
        "why_provisional": why,
        "provenance": provenance,
        "quantities": quantities,
        "populations": occupancies,
        "populations_refused": refused,
        "populations_caveat": (
            "The clustering was performed on the biased frames, so the "
            "states themselves are shaped by where the bias sent the system. "
            "Reweighting corrects how often each was visited, not which "
            "states were found."),
        "warnings": warnings,
        "method": (
            "Each frame is weighted by exp((V - c(t))/RT), where V is the "
            "bias from the hills deposited before that frame, evaluated at "
            "that frame's value of the collective variable, and c(t) is the "
            "Tiwary-Parrinello offset. Subtracting c(t) is what makes the "
            "weight depend on where the system was rather than on how late "
            "in the run the frame was written. This recovers the Boltzmann "
            "ensemble for both standard and well-tempered metadynamics. "
            "Independent samples are Kish's weight-concentration effective "
            "frames divided by the larger statistical inefficiency of the "
            "collective variable and the quantity; the standard error is a "
            "paired block bootstrap over values and weights, in blocks of "
            "three times that inefficiency, its spread widened for what "
            "blocks miss (`spread_factor`), and is withheld below 10 "
            "independent samples or where the run is shorter than 25 "
            "inefficiencies."),
    }

    directory = Path(output_dir) / "reweighted"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "reweighted_averages.json").write_text(
        json.dumps(record, indent=2), encoding="utf-8")
    _write_table(record, directory / "reweighted_averages.dat")
    # A figure of how far each average moved needs averages to have moved.
    # A run whose only reweightable result is a clustering has none, and an
    # empty axes reads as a plot that failed rather than one not called for.
    if quantities:
        _plot(record, directory / "reweighted_averages.png")
    return record


def why_averages_are_provisional(record: dict[str, Any]) -> dict[str, str]:
    """Why, in a few words (`short`) and as said of the averages. A record
    of an earlier version gives no reason, and said of every one that the
    bias had not converged."""
    from fastmdxplora.simulation.metad_surface import NOT_CONVERGED

    recorded = record.get("why_provisional")
    if isinstance(recorded, dict) and recorded.get("short") and recorded.get("averages"):
        return recorded
    return {"short": NOT_CONVERGED.short, "averages": NOT_CONVERGED.averages}


def _write_table(record: dict[str, Any], path: Path) -> None:
    lines = [
        "# Averages over a metadynamics trajectory, before and after "
        "reweighting.",
        f"# weight-concentration effective frames "
        f"{record['effective_sample_size']:.1f} of {record['n_frames']}, "
        f"independent samples {record.get('independent_samples', float('nan')):.1f}",
    ]
    if not record.get("converged", record.get("settled")):
        lines.append(f"# provisional: {why_averages_are_provisional(record)['short']}")
    lines.append("# analysis raw_mean raw_std reweighted_mean "
                 "reweighted_std shift_percent reweighted_standard_error")
    for item in record["quantities"]:
        error = item.get("reweighted_standard_error")
        lines.append(
            f"{item['analysis']} {item['raw_mean']:.6g} {item['raw_std']:.6g} "
            f"{item['reweighted_mean']:.6g} {item['reweighted_std']:.6g} "
            f"{item['shift_percent']:.3f} "
            f"{'nan' if error is None else f'{error:.6g}'}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@_closes_what_it_opens()
def _plot(record: dict[str, Any], path: Path) -> None:
    """How far the bias moved each reported average, as a percentage.

    Percentages rather than the values themselves because RMSD in nanometres
    and a hydrogen bond count share no axis, and normalising them onto one
    would invent a scale. The absolute numbers are in the table beside this.
    """
    quantities = record["quantities"]
    labels = [item["label"] for item in quantities]
    shifts = [item["shift_percent"] for item in quantities]

    fig, ax = new_figure(
        figsize=(7.0, 0.6 * len(labels) + 2.2),
        title="Effect of reweighting the metadynamics bias",
        xlabel="Change from the biased average (%)",
    )
    positions = np.arange(len(labels))
    ax.barh(positions, shifts,
            color=["#c0504d" if abs(s) > 5 else "#4f81bd" for s in shifts])
    ax.axvline(0.0, color=colour("ACCENT"), linewidth=1.0)
    ax.set_yticks(positions)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()

    for position, item in zip(positions, quantities):
        ax.annotate(
            f"{item['raw_mean']:.3g} → {item['reweighted_mean']:.3g}",
            xy=(item["shift_percent"], position),
            xytext=(4 if item["shift_percent"] >= 0 else -4, 0),
            textcoords="offset points", va="center",
            ha="left" if item["shift_percent"] >= 0 else "right",
            fontsize=8, color=colour("ANNOTATION"))

    ess = record["effective_sample_size"]
    caption = (f"{ess:.0f} weight-concentration effective frames of "
               f"{record['n_frames']}, "
               + independent_samples_said(record.get("independent_samples", ess),
                                          about=True))
    if not record.get("converged", record.get("settled")):
        caption += f"\nprovisional: {why_averages_are_provisional(record)['short']}"
    ax.set_xlabel(f"Change from the biased average (%)\n{caption}")

    margin = max([abs(s) for s in shifts] + [1.0]) * 0.45
    ax.set_xlim(min(shifts + [0.0]) - margin, max(shifts + [0.0]) + margin)
    save_figure(fig, path)
