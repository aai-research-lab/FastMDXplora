"""A free energy along a coordinate, from equilibrium sampling at each point.

Steered molecular dynamics drags a system along a coordinate and reports the
work, which depends on how fast it was dragged. Umbrella sampling does the
opposite: it holds the system at a series of positions, lets each equilibrate,
and recombines the sampling into a potential of mean force. Nothing is
hurried, so nothing is dissipated, and the result is a free energy rather than
an upper bound on one.

**It works only if adjacent windows sample overlapping ranges.** The
recombination stitches histograms together, and where two neighbours never
visit the same value there is nothing to stitch: the free energy on one side
cannot be placed relative to the other, and the curve through that gap is
interpolation dressed as a measurement. Overlap is therefore checked and a
gap is reported rather than bridged.

That check is the reason this module exists rather than a call to an external
WHAM program. Every implementation computes the same PMF; few of them say
when the windows could not support one.

**Where the starting structures come from matters.** Windows started from a
single structure are strained at the far end of the range, and the strain
relaxes into the sampling as drift. The usual source is a steered run: pull
once, take a frame near each window's centre, and each window begins near
where it will sit.
"""

from __future__ import annotations

import logging
import math
import warnings
from dataclasses import dataclass
from collections.abc import Callable, Iterable
from typing import Any

import numpy as np

from fastmdxplora.uncertainty import DEFAULT_RESAMPLES, block_bootstrap
from fastmdxplora.refusals import StudyError
from fastmdxplora.refusals import MissingResultError

logger = logging.getLogger(__name__)

__all__ = [
    "Cone",
    "ConeToMeasure",
    "narrowest_cone",
    "cone_from_config",
    "cone_the_windows_ran_under",
    "Window",
    "expand_umbrella",
    "plan_from_expanded",
    "plan_from_runs",
    "UmbrellaPlan",
    "plan_windows",
    "windows_as_sweep",
    "collect_samples",
    "wall_bias_by_window",
    "wall_bias_where_the_bound_state_is",
    "overlap_between",
    "compute_pmf",
    "design_from_a_pilot",
    "as_a_config_block",
]

#: Boltzmann's constant in kJ/mol/K, so a PMF comes out in kJ/mol.
KB_KJ = 0.008314462618


@dataclass(frozen=True)
class Cone:
    """A wall on the angle, so the shell around the site stops needing to be
    sampled.

    A window on a distance holds the ligand at a radius and leaves it free on
    the sphere of that radius. The recombination's reference assumes the whole
    sphere is available and that the ligand visits all of it, because the room
    at radius r is ``4 pi r^2`` and that is where the ``-2kT ln r`` in bulk
    comes from. Neither assumption survives contact with a real site: on a
    real study the shell 1 nm from a pocket was 12% outside the protein and
    50% at 2 nm, and one window's ligand visited between a twentieth and a
    third of what was open to it in ten nanoseconds.

    A flat-bottomed wall on the angle between the site-to-ligand vector and an
    axis fixed in the protein confines the ligand to a cap of solid angle
    ``Omega = 2 pi (1 - cos theta)``. The cap's area is ``Omega r^2``, still
    exactly proportional to ``r^2``, so the reference is right again by
    construction -- and at 30 degrees the cap is a fifteenth of a sphere,
    which the ligand covers in a fraction of the time.

    **Flat-bottomed, not harmonic.** Inside the cone there is no bias at all,
    so the sampling there is the system's own. A harmonic restraint on the
    angle pulls the ligand towards the axis everywhere, including in the bound
    state where it has no business being pushed.

    **What it costs.** The bulk state under a cone is smaller than a free
    ligand's by ``4 pi / Omega``, and the bound state is not -- a bound pose
    that fits inside the cone loses nothing. So a binding free energy from a
    cone run is too negative by ``kT ln(4 pi / Omega)`` until that is added
    back. `correction_kjmol` is that number, and it is exact rather than
    nominal: the wall is soft, the ligand leaks past it, and `solid_angle`
    integrates the wall's own Boltzmann factor instead of assuming a hard
    edge.

    **What has to be checked.** The correction assumes the cone does not cut
    the bound state. That is measurable -- the wall's bias in the bound
    windows must be nothing -- and it is checked rather than assumed.
    """

    #: Half-angle of the cone, in degrees.
    half_angle_deg: float
    #: Stiffness of the wall, in kJ/mol/rad^2. PLUMED's walls have no half in
    #: them: the penalty is ``KAPPA * (theta - theta_max)^2``.
    force_constant: float = 5000.0
    #: What the axis points away from. The direction from this group's centre
    #: to the site is "straight out", so the default puts the whole protein
    #: behind the site and the cone in front of it.
    axis_selection: str = "protein"
    #: The atoms themselves, where a measurement chose them. Then
    #: `axis_selection` is documentation and this is what the restraint uses:
    #: a measured group is a set of atoms, and turning it into a selection
    #: string and back can pick up a different set -- 3PTB numbers two
    #: residues 184 and 184A, and `resSeq 184` matches both.
    axis_atoms: "tuple[int, ...] | None" = None

    def __post_init__(self) -> None:
        if not 0.0 < float(self.half_angle_deg) < 180.0:
            raise StudyError(
                "A cone's `half_angle_deg` is the angle from its axis to its "
                f"edge, so it lies between 0 and 180; {self.half_angle_deg} "
                "was given.", code="config.option.wrong_type")
        if float(self.force_constant) <= 0.0:
            raise StudyError(
                "A cone's wall needs a positive `force_constant` in "
                f"kJ/mol/rad^2; {self.force_constant} was given.", code="config.option.wrong_type")
        if self.axis_atoms is not None:
            atoms = tuple(int(i) for i in self.axis_atoms)
            if len(atoms) < 1:
                raise StudyError(
                    "A cone's `axis_atoms` names the group the angle opens "
                    "away from, so it cannot be empty.", code="simulation.cv.selection_empty")
            object.__setattr__(self, "axis_atoms", atoms)

    @property
    def half_angle_rad(self) -> float:
        return math.radians(float(self.half_angle_deg))

    def solid_angle(self, temperature_K: float = 300.0) -> float:
        """The solid angle the ligand actually has, wall softness included.

        A hard cone would give ``2 pi (1 - cos theta)``. The wall is a
        quadratic penalty rather than a cliff, so the ligand spends some of
        its time past the edge -- at 5000 kJ/mol/rad^2 about three degrees of
        it -- and the cap is that much bigger than nominal. Integrating the
        wall's Boltzmann factor over the sphere costs nothing and removes the
        approximation, which matters because this number goes into the answer
        as a logarithm.
        """
        kT = KB_KJ * float(temperature_K)
        angle = np.linspace(0.0, math.pi, 20001)
        past = np.clip(angle - self.half_angle_rad, 0.0, None)
        weight = np.exp(-float(self.force_constant) * past ** 2 / kT)
        integrand = weight * np.sin(angle)
        step = float(angle[1] - angle[0])
        return float(2.0 * math.pi * 0.5 * step
                     * np.sum(integrand[:-1] + integrand[1:]))

    def correction_kjmol(self, temperature_K: float = 300.0) -> float:
        """What to add to a binding free energy measured under this cone."""
        kT = KB_KJ * float(temperature_K)
        return float(kT * math.log(4.0 * math.pi
                                   / self.solid_angle(temperature_K)))

    def plumed_lines(self, axis_atoms: "list[int] | None" = None, *,
                     site: str = "site", ligand: str = "lig") -> list[str]:
        """The angle this restrains, defined from the atoms that fix it.

        `ANGLE` at the site between the axis group and the ligand is pi when
        the ligand is straight out, so the cone is a *lower* wall: the angle
        must stay above ``pi - theta``.
        """
        from fastmdxplora.simulation.metadynamics import _plumed_list

        atoms = list(axis_atoms if axis_atoms is not None
                     else (self.axis_atoms or ()))
        if not atoms:
            raise StudyError(
                "A cone's angle is defined against a group of atoms, and "
                f"none reached it. `axis_selection` is {self.axis_selection!r} "
                "-- resolve it against the topology and pass the result, or "
                "give the cone `axis_atoms`.", code="simulation.cv.selection_empty")
        return [
            f"cone_axis: COM ATOMS={_plumed_list(atoms)}",
            f"cone_angle: ANGLE ATOMS=cone_axis,{site},{ligand}",
        ]

    def as_record(self, temperature_K: float = 300.0) -> dict[str, Any]:
        return {
            "half_angle_deg": float(self.half_angle_deg),
            "force_constant": float(self.force_constant),
            "axis_selection": self.axis_selection,
            "axis_atoms": (list(self.axis_atoms)
                           if self.axis_atoms is not None else None),
            "solid_angle_sr": round(self.solid_angle(temperature_K), 6),
            "share_of_a_sphere": round(
                self.solid_angle(temperature_K) / (4.0 * math.pi), 6),
            "correction_kjmol": round(self.correction_kjmol(temperature_K), 4),
        }

    @classmethod
    def from_record(cls, record: "dict[str, Any] | None") -> "Cone | None":
        """The cone a record describes, or nothing where it describes none.

        The counterpart of `as_record`, so that a study's own account of what
        it ran can be read back. That matters for the correction: it is worth
        `kT ln(4 pi / Omega)` on the answer, and taking it from a config that
        may have been edited since the windows ran would be taking it from the
        wrong cone.
        """
        if not record:
            return None
        angle = record.get("half_angle_deg")
        if angle is None or isinstance(angle, str):
            return None
        atoms = record.get("axis_atoms")
        return cls(
            half_angle_deg=float(angle),
            force_constant=float(record.get("force_constant", 5000.0)),
            axis_selection=str(record.get("axis_selection") or "protein"),
            axis_atoms=tuple(int(i) for i in atoms) if atoms else None,
        )


@dataclass(frozen=True)
class ConeToMeasure:
    """A cone the study has been asked for and has not measured yet.

    The axis and the half-angle are properties of how the ligand leaves, and
    the study already runs the trajectory that shows it: the pull that seeds
    the windows is one continuous path from the site to bulk. Reading them off
    it is a measurement, so it does not belong in a config any more than a
    force constant does.

    Held as its own type rather than as a `Cone` with holes in it, so that an
    unmeasured cone cannot reach PLUMED: what a window needs is an angle and a
    group of atoms, and there is no sensible default for either.
    """

    #: The wall's stiffness, which is not measured -- it only has to be firm
    #: enough that the cap is the cap. Its effect on the answer is integrated
    #: rather than assumed either way.
    force_constant: float = 5000.0
    #: Where the cone points away from, if the study already knows. Left out,
    #: the axis is measured too.
    axis_selection: str | None = None
    #: How much of the path the cone must hold. The 98th percentile rather
    #: than all of it: a handful of frames at a turn should not set the width
    #: of a restraint that has to hold a study.
    keep: float = 98.0
    #: How much wider than that to open it. A cone sized exactly to the path
    #: it holds has its wall against the sampling everywhere, and a wall that
    #: is touched biases the run in a way the recombination cannot see.
    margin: float = 1.2

    def __post_init__(self) -> None:
        if not 0.0 < float(self.keep) <= 100.0:
            raise StudyError(
                "A cone's `keep` is the percentile of the path it must hold, "
                f"so it lies in (0, 100]; {self.keep} was given.", code="config.option.wrong_type")
        if float(self.margin) < 1.0:
            raise StudyError(
                "A cone's `margin` opens it wider than the path it holds, so "
                f"it is at least 1; {self.margin} was given.", code="config.option.wrong_type")
        if float(self.force_constant) <= 0.0:
            raise StudyError(
                "A cone's wall needs a positive `force_constant` in "
                f"kJ/mol/rad^2; {self.force_constant} was given.", code="config.option.wrong_type")

    def as_asked(self) -> dict[str, Any]:
        """The settings, as the measurement wants them."""
        return {
            "force_constant": float(self.force_constant),
            "axis_selection": self.axis_selection,
            "keep": float(self.keep),
            "margin": float(self.margin),
        }

    def as_record(self, temperature_K: float = 300.0) -> dict[str, Any]:
        return {
            "half_angle_deg": "measured from the pull",
            "force_constant": float(self.force_constant),
            "axis_selection": self.axis_selection or "measured from the pull",
            "keep": float(self.keep),
            "margin": float(self.margin),
        }


def narrowest_cone(direction: Any, keep: float = 98.0,
                   candidates: int = 4000) -> "tuple[np.ndarray, float]":
    """The axis that holds a path in the smallest cone, and how wide that is.

    The mean direction is the wrong axis for a path that turns. A ligand
    leaving a pocket sideways and then swinging into bulk has a mean somewhere
    in the middle of the bend, far from both of its ends: on the study this
    was written from, the mean gave a cone of 107 degrees where the right axis
    gives 61. What a cone has to do is contain the path, so the axis is the
    one that minimises the angle it must open to -- a search over directions
    rather than an average of them.

    Searched on a grid rather than optimised, because the objective is a
    percentile and has flat spots and kinks, and four thousand directions on a
    sphere are two degrees apart -- finer than the margin the answer is
    widened by.
    """
    direction = np.asarray(direction, dtype=float)
    if direction.ndim != 2 or direction.shape[1] != 3:
        raise StudyError(
            "A path is an array of unit vectors with shape (frames, 3); "
            f"{direction.shape} was given.", code="simulation.bias.dimension_mismatch")
    if direction.shape[0] < 3:
        raise StudyError(
            "Determining a cone needs a path to read it from; "
            f"{direction.shape[0]} frames were given.", code="analysis.sampling.too_few_frames")
    lengths = np.linalg.norm(direction, axis=1)
    direction = direction / np.where(lengths == 0.0, 1.0, lengths)[:, None]

    index = np.arange(candidates) + 0.5
    z = 1.0 - 2.0 * index / candidates
    ring = np.sqrt(np.maximum(0.0, 1.0 - z * z))
    turn = np.pi * (1.0 + 5.0 ** 0.5) * index
    axes = np.column_stack([ring * np.cos(turn), ring * np.sin(turn), z])

    angles = np.degrees(np.arccos(np.clip(direction @ axes.T, -1.0, 1.0)))
    spread = np.percentile(angles, float(keep), axis=0)
    best = int(np.argmin(spread))
    return axes[best], float(spread[best])


def cone_from_config(spec: "dict[str, Any] | None"
                     ) -> "Cone | ConeToMeasure | None":
    """A cone from what a config says, or nothing where it says nothing."""
    if not spec:
        return None
    # `cone: auto` is the usual way to ask for one: the axis and the angle are
    # measurements, and the trajectory that supplies them is the pull the
    # study already runs.
    if isinstance(spec, str):
        if spec.strip().lower() not in ("auto", "measured", "measure"):
            raise StudyError(
                f"`cone` is {spec!r}. It is either `auto` -- determined from "
                "the pull that seeds the windows -- or a block with "
                "`half_angle_deg`.", code="config.option.not_permitted")
        return ConeToMeasure()
    if not isinstance(spec, dict):
        raise StudyError(
            "`cone` takes `auto`, or a block with `half_angle_deg` and "
            f"optionally `force_constant` and `axis_selection`; {spec!r} was "
            "given.", code="config.option.not_permitted")
    unknown = set(spec) - {"half_angle_deg", "half_angle", "force_constant",
                           "axis_selection", "axis", "keep", "margin",
                           "axis_atoms"}
    if unknown:
        raise StudyError(
            f"A cone takes `half_angle_deg`, `force_constant`, "
            f"`axis_selection`, `keep` and `margin`. It was also given "
            f"{sorted(unknown)}.", code="config.option.not_permitted")
    angle = spec.get("half_angle_deg", spec.get("half_angle"))
    measure = angle is None or (isinstance(angle, str)
                                and angle.strip().lower() in
                                ("auto", "measured", "measure"))
    if measure:
        # An angle left out is an angle to be measured. There is no default
        # worth having: a cone too narrow cuts the bound state and a cone too
        # wide restrains nothing, and which is which depends on the path.
        return ConeToMeasure(
            force_constant=float(spec.get("force_constant", 5000.0)),
            axis_selection=(str(spec["axis_selection"])
                            if spec.get("axis_selection") else
                            str(spec["axis"]) if spec.get("axis") else None),
            keep=float(spec.get("keep", 98.0)),
            margin=float(spec.get("margin", 1.2)),
        )
    atoms = spec.get("axis_atoms")
    return Cone(
        half_angle_deg=float(angle),
        force_constant=float(spec.get("force_constant", 5000.0)),
        axis_selection=str(spec.get("axis_selection")
                           or spec.get("axis") or "protein"),
        # Not something a person writes. It is how a measured cone travels
        # from the pull to the window that runs under it, and the atoms are
        # the measurement -- a selection string rebuilt from them can match a
        # different set.
        axis_atoms=tuple(int(i) for i in atoms) if atoms else None,
    )


@dataclass(frozen=True)
class Window:
    """One position along the coordinate, held there by a spring."""

    index: int
    centre: float
    force_constant: float
    #: What the config runs it at, where the plan is read from one.
    temperature_K: float | None = None

    def plumed_lines(self, cv_lines: list[str], *,
                     colvar: str = "COLVAR", restart: bool = False,
                     cone: "Cone | None" = None) -> str:
        """The window's PLUMED input, writing its trace to `colvar`.

        The file is named rather than fixed because a held window runs the
        restraint through equilibration as well, and the two belong in
        different files. `COLVAR` is production and nothing else, which is
        what it has always been and what everything downstream reads; the
        equilibration goes to `COLVAR.equilibration`.

        `restart` makes PLUMED append rather than truncate. Equilibration
        needs it: adding the barostat reinitialises the context, PLUMED is
        rebuilt, and without it the reopened file loses everything NVT wrote.
        """
        held = [
            "",
            f"restraint: RESTRAINT ARG=cv AT={self.centre:g} "
            f"KAPPA={self.force_constant:g}",
        ]
        printed = "cv,restraint.bias"
        if cone is not None:
            # A lower wall, because the angle at the site between the axis
            # group and the ligand is pi when the ligand is straight out: the
            # cone is "stay above pi minus theta". The angle and the wall's
            # own bias are both printed, because the correction that follows
            # from a cone is only valid if the wall never bit in the bound
            # state, and that is read off this column rather than assumed.
            held += [
                f"cone: LOWER_WALLS ARG=cone_angle "
                f"AT={math.pi - cone.half_angle_rad:.6f} "
                f"KAPPA={cone.force_constant:g}",
            ]
            printed += ",cone_angle,cone.bias"
        return "\n".join((["RESTART", ""] if restart else []) + cv_lines
                         + held + [
                             "",
                             f"PRINT ARG={printed} STRIDE=100 FILE={colvar}",
                             # Written as it is printed, so a window killed
                             # and carried on holds its rows to its checkpoint.
                             "FLUSH STRIDE=100",
                         ]) + "\n"


@dataclass(frozen=True)
class UmbrellaPlan:
    """Where the windows are, and how hard each holds."""

    windows: tuple[Window, ...]
    collective_variable: str
    #: Steps to discard at the start of each window before it counts. A
    #: window begins away from where it will equilibrate, and counting that
    #: approach as sampling biases the histogram towards where it started.
    #: The fraction of each window's sampling discarded before its histogram
    #: is built. A window begins away from where it will equilibrate and the
    #: approach is not sampling, so some must go; how much is a judgement
    #: about how long a window takes to equilibrate, which depends on the barrier
    #: and the force constant, so it belongs to whoever is making the claim
    #: rather than to this file. A fifth is a common choice and the default.
    equilibration_fraction: float = 0.2
    #: How much two neighbours must share before their free energies can be
    #: placed relative to one another. Three per cent is enough to stitch and
    #: thin: on a real study, pairs at seven per cent passed while a reader
    #: might reasonably want fifteen. It is a judgement about how much
    #: evidence a joint needs, so it belongs to whoever is making the claim.
    minimum_overlap: float = 0.03
    #: How many values a window must have recorded before its histogram means
    #: anything. An overlap is the area two histograms share, and a histogram
    #: from tens of points is mostly noise -- so a run short enough to be a
    #: smoke test will produce overlaps, and gaps, that are arithmetic rather
    #: than evidence. Like the overlap threshold, it is a judgement, so a
    #: study can set its own.
    minimum_samples: int = 200
    #: A wall on the angle, where the study asked for one. Without it a window
    #: leaves the ligand free on the whole sphere at its radius, and the
    #: recombination's bulk reference assumes the ligand visits all of that
    #: sphere -- which a run of any affordable length does not.
    cone: "Cone | None" = None
    #: Resamples behind the free energy's interval, and a binding free
    #: energy's. The curve itself takes a fraction of a second; two hundred
    #: resamples of seventeen windows took 13.6 s, and a study of thirty-five
    #: windows minutes before any curve could be looked at. Fewer give a
    #: rougher interval; none gives the curve with no interval, and the
    #: record says so.
    bootstrap_resamples: int = DEFAULT_RESAMPLES

    def as_record(self) -> dict[str, Any]:
        forces = [w.force_constant for w in self.windows]
        # `force_constant` is the study's, where it has one. This used to be
        # `self.windows[0].force_constant` -- correct while a single value
        # was the only thing a config could express, and silently wrong the
        # moment it was not: a study holding its barrier windows four times
        # harder than its flat ones would have written the flat one here and
        # every reader downstream, including the harvest and the manuscript,
        # would have quoted it as the study's. None rather than a number
        # that is true of one window in thirty. `force_constants` always
        # carries them all.
        uniform = len(set(forces)) == 1
        return {
            "collective_variable": self.collective_variable,
            "n_windows": len(self.windows),
            "from": self.windows[0].centre if self.windows else None,
            "to": self.windows[-1].centre if self.windows else None,
            "force_constant": forces[0] if uniform else None,
            "force_constants": forces,
            "equilibration_fraction": self.equilibration_fraction,
            "minimum_overlap": self.minimum_overlap,
            "minimum_samples": self.minimum_samples,
            "cone": self.cone.as_record() if self.cone else None,
            "bootstrap_resamples": self.bootstrap_resamples,
        }


#: Every key the umbrella block reads. Declared beside the reader so the two
#: cannot drift: a setting added below without being added here is refused,
#: which is a loud failure in a test rather than a quiet one in a study.
_UMBRELLA_OWN_KEYS: frozenset[str] = frozenset({
    "force_constant", "centres", "centers", "from", "to", "n_windows",
    "equilibration_fraction",
    "minimum_overlap", "minimum_samples",
    "bootstrap_resamples",
    # A finished pull to take starting structures from, instead of running
    # another. Documented in the schema before it was accepted here, which
    # is a config error waiting for the first person to follow the
    # documentation.
    "seed_from",
    # A wall on the angle, so the shell at each radius stops needing to be
    # sampled and the bulk reference means what it says.
    "cone",
    # Kept, and read by nothing. It was accepted here while it sat in the
    # collective-variable list by mistake (it is a setup setting, and a
    # funnel's own turn-on distance is read inside `funnel`), so studies
    # recorded it. The umbrella block is checked inside `expand_umbrella`,
    # which runs while a config file is being read, before a record can
    # have it taken out: refusing it now would leave those studies
    # unreadable. Taking it out belongs with moving that check to where
    # the others are.
    "switch_distance_nm",
    # Written by the expansion onto each window, and read back from it.
    "centre", "index",
})


def _accepted_keys() -> frozenset[str]:
    """Umbrella's own settings, plus whatever names a collective variable.

    Taken from the collective-variable layer rather than copied, because the
    layer is shared -- a study biasing a ligand's depth in a bilayer names the
    bilayer the same way whichever method does the biasing, and a second copy
    of that list would go stale the next time a variable is added.
    """
    from fastmdxplora.simulation.metadynamics import COLLECTIVE_VARIABLE_KEYS

    return _UMBRELLA_OWN_KEYS | COLLECTIVE_VARIABLE_KEYS


#: The order a person reads them in: what is being biased, over what range,
#: how hard, and only then the selections that resolve the variable. An
#: alphabetical list opens with `axis_selection, bilayer_selection, centers,
#: centres` and buries the three keys every umbrella block has.
_READING_ORDER: tuple[str, ...] = (
    "collective_variable", "from", "to", "n_windows", "centres", "centers",
    "force_constant",
    "equilibration_fraction", "minimum_overlap", "minimum_samples",
    "bootstrap_resamples", "seed_from",
)


def _in_reading_order(keys: "frozenset[str] | set[str]") -> list[str]:
    """`keys` ordered by role, with anything unlisted sorted after."""
    known = [k for k in _READING_ORDER if k in keys]
    return known + sorted(set(keys) - set(known))


def settings_umbrella_does_not_have(spec: Any) -> list[tuple[Any, ...]]:
    """Where an umbrella block holds a setting umbrella does not have, each
    as the path to it. The shape :func:`check_umbrella_keys` refuses, said
    rather than raised, for a record being read back."""
    if not isinstance(spec, dict):
        return []
    accepted = _accepted_keys()
    return [(key,) for key in sorted(
        (key for key in spec if key not in accepted
         and key != "equilibration_steps"), key=str)]


def check_umbrella_keys(spec: dict[str, Any]) -> None:
    """Refuse a setting the block does not have.

    Nothing else checked this. `minimum_ovelap: 0.15` -- one letter -- was
    accepted, ignored, and the study stitched at the three per cent default
    while its author believed it had demanded fifteen. The run completes and
    produces a curve, and the guard that was supposed to stand behind that
    curve never existed.

    Every refusal this module makes can be switched off by a typo, so the
    typo is what has to be caught.
    """
    from fastmdxplora.config.loader import ConfigError, _suggest

    accepted = _accepted_keys()
    # Sorted as they read: a record is YAML, which gives `1:` as an integer,
    # and sorting a mixture of those raises where it should refuse.
    unknown = sorted((key for key in set(spec) - accepted), key=str)
    if not unknown:
        return
    if "equilibration_steps" in unknown:
        # Not a typo and not unknown: it was accepted, validated, recorded in
        # pmf.json and read by nothing. A study writing
        # `equilibration_steps: 500000` discarded no more than the default
        # fraction and had the record say otherwise. This module refuses a
        # *misspelled* key precisely so a guard cannot be silently switched
        # off; a correctly spelled inert one is the same failure with better
        # spelling, so it is named rather than listed.
        raise ConfigError(
            "'equilibration_steps' was accepted and never applied: it was "
            "recorded in pmf.json and read by nothing, so a study asking for "
            "it discarded only the default fraction. Use "
            "`equilibration_fraction` instead -- a fraction of each window's "
            "production, which is what the discard is actually expressed in."
        , code="config.option.inapplicable")
    named = ", ".join(
        f"'{key}'{_suggest(str(key), set(accepted))}" for key in unknown)
    raise ConfigError(
        f"Unknown umbrella setting{'s' if len(unknown) > 1 else ''}: {named}. "
        "Accepted: " + ", ".join(_in_reading_order(
            accepted - {"centre", "index"})) + "."
    , code="simulation.cv.unknown")


def _checked_fraction(value: Any) -> float:
    """The discard fraction, refused where it would not leave a histogram.

    At one, a window keeps nothing and the free energy has no evidence behind
    it. At zero it keeps the approach to its centre, which is not sampling of
    the restrained ensemble and pulls the histogram towards where the window
    started. Both are refused here rather than where the free energy comes
    out empty, because by then the study has already run.
    """
    try:
        fraction = float(value)
    except (TypeError, ValueError):
        raise StudyError(
            f"equilibration_fraction must be a number, got {value!r}.", code="config.option.wrong_type") from None
    if not 0.0 < fraction < 1.0:
        raise StudyError(
            f"equilibration_fraction is {fraction:g}; it must be above 0 and "
            "below 1. A window begins away from where it equilibrates, so some of "
            "it has to be discarded, and discarding all of it leaves no "
            "histogram to place.", code="config.option.wrong_type")
    return fraction


def _checked_resamples(value: Any) -> int:
    """The resample count, refused where it is not a count."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or float(value) != int(value) or int(value) < 0:
        raise StudyError(
            f"bootstrap_resamples is {value!r}; it is a whole number of "
            "resamples, 0 or more. 0 recombines without an interval; two "
            "hundred, the default, determines one to a few per cent.",
            code="config.option.wrong_type")
    return int(value)


def plan_windows(spec: dict[str, Any]) -> UmbrellaPlan:
    """Read an umbrella block into a set of windows.

    Positions may be given explicitly, or as a range and a count. The count
    is the decision that matters: too few and adjacent windows do not overlap,
    which no amount of sampling repairs.
    """
    check_umbrella_keys(spec)

    variable = str(spec.get("collective_variable", "")).lower()
    if not variable:
        raise StudyError(
            "Umbrella sampling needs a `collective_variable` -- the coordinate "
            "the free energy is a function of."
        , code="simulation.bias.parameter_missing")

    force = spec.get("force_constant")
    if force is None:
        raise StudyError(
            "Umbrella sampling needs a `force_constant`: how firmly each "
            "window is held, in kJ/mol per unit of the variable squared. It "
            "sets how far a window wanders, and therefore whether neighbours "
            "overlap -- too stiff and they do not, too soft and the system "
            "escapes towards the nearest minimum. There is no value that is "
            "right for an arbitrary coordinate."
        , code="simulation.bias.parameter_missing")

    if "centres" in spec or "centers" in spec:
        centres = [float(c) for c in (spec.get("centres") or spec.get("centers"))]
        if len(centres) < 2:
            raise StudyError("Umbrella sampling needs at least two windows.", code="simulation.windows.too_few")
    else:
        for key in ("from", "to", "n_windows"):
            if spec.get(key) is None:
                raise StudyError(
                    "Umbrella windows are given either as `centres`, or as "
                    "`from`, `to` and `n_windows`. "
                    f"`{key}` is missing."
                , code="simulation.bias.parameter_missing")
        count = int(spec["n_windows"])
        if count < 2:
            raise StudyError("Umbrella sampling needs at least two windows.", code="simulation.windows.too_few")
        # Plain floats: numpy scalars serialise as "!!python/object" in YAML
        # and are not JSON, so a config written back out would not reload.
        centres = [float(c) for c in np.linspace(
            float(spec["from"]), float(spec["to"]), count)]

    forces = _a_force_for_every_window(force, len(centres))

    return UmbrellaPlan(
        windows=tuple(Window(index=i, centre=c, force_constant=k)
                      for i, (c, k) in enumerate(zip(centres, forces))),
        collective_variable=variable,
        equilibration_fraction=_checked_fraction(
            spec.get("equilibration_fraction", 0.2)),
        minimum_overlap=float(spec.get("minimum_overlap", 0.03)),
        minimum_samples=int(spec.get("minimum_samples", 200)),
        cone=cone_from_config(spec.get("cone")),
        bootstrap_resamples=_checked_resamples(
            spec.get("bootstrap_resamples", DEFAULT_RESAMPLES)),
    )


def _a_force_for_every_window(force: Any, count: int) -> list[float]:
    """One force constant per window, from one value or a list of them.

    A single number holds every window the same, which is the usual thing to
    want and stays the usual way to write it.

    A list holds each window at its own, which is what a coordinate with a
    steep stretch needs. How stiff a window must be to stay at its centre is
    set by the free energy's slope there: a restraint holds within two sigma
    against a gradient of ``2*sqrt(k*kT)``, so on a surface whose slope
    varies by a factor of two the constant that holds the steep part is four
    times the one the flat part needs -- and using that everywhere narrows
    every window, because sigma is ``sqrt(kT/k)``, until neighbours no longer
    overlap. One value cannot do both jobs.

    Windows held at different constants recombine correctly: WHAM builds each
    window's bias from that window's own constant, and always has.
    """
    if isinstance(force, (str, bytes)):
        raise StudyError(
            f"`force_constant` is {force!r}, which is text. It is a number "
            "in kJ/mol per unit of the collective variable squared, or a "
            "list of them, one per window."
        , code="config.option.wrong_type")
    if isinstance(force, (list, tuple)):
        if len(force) != count:
            raise StudyError(
                f"`force_constant` was given as {len(force)} values for "
                f"{count} windows. A list holds each window at its own "
                "constant and has to have one for each; a single number "
                "holds them all the same."
            , code="config.option.wrong_type")
        values = [float(k) for k in force]
    else:
        values = [float(force)] * count

    for index, k in enumerate(values):
        if not k > 0:
            raise StudyError(
                f"Window {index} was given a force constant of {k:g}. A "
                "restraint has to pull towards its centre: zero holds "
                "nothing and a negative one pushes the system away from "
                "the place the window exists to sample."
            , code="config.option.wrong_type")
    return values


def windows_held_at(config: dict[str, Any], indices: "list[int]",
                    force_constant: float) -> dict[str, Any]:
    """The config with the windows named held at ``force_constant``.

    Every other window keeps the constant the config gives it, so a study
    whose windows ran is changed in the windows run again and nowhere else:
    the kept windows are still unbiased with the springs they ran with,
    which `windows_run_otherwise` checks before anything moves. A window
    that did not stay near its centre is held harder; the constant is in
    kJ/mol per unit of the collective variable squared (nm^2 for a
    distance, rad^2 for an angle). Only the config is changed; the windows
    run again with ``--rerun-window``.

    Takes a config as written (an ``umbrella`` block) or as loaded, where
    the block is already a run per window.
    """
    held = float(force_constant)
    if not math.isfinite(held):
        raise StudyError(
            f"A window's force constant has to be a finite number; {force_constant!r} "
            "was given.", code="config.option.wrong_type")
    simulation = config.get("simulation") if isinstance(config, dict) else None
    spec = simulation.get("umbrella") if isinstance(simulation, dict) else None
    expanded = plan_from_expanded(config) if isinstance(config, dict) else None
    if expanded is not None:
        count = len(expanded.windows)
        forces = [w.force_constant for w in expanded.windows]
    elif isinstance(spec, dict) and spec:
        planned = plan_windows(spec)
        count = len(planned.windows)
        forces = [w.force_constant for w in planned.windows]
    else:
        raise StudyError(
            "A force constant for windows run again needs an umbrella study, "
            "and this config has no `simulation.umbrella`.",
            code="config.option.inapplicable")
    known = {w.index for w in expanded.windows} if expanded is not None else set(range(count))
    unknown = sorted({int(i) for i in indices if int(i) not in known})
    if unknown:
        raise StudyError(
            f"This study has no window {', '.join(str(i) for i in unknown)}. "
            f"Its windows are numbered {min(known)} to {max(known)}.",
            code="config.option.not_permitted")
    named = {int(i) for i in indices}
    order = [w.index for w in expanded.windows] if expanded is not None else list(range(count))
    forces = [held if index in named else k for index, k in zip(order, forces)]
    # The same checks as a list written by hand: each pulls towards its centre.
    _a_force_for_every_window(forces, count)
    if expanded is None:
        return {**config, "simulation": {**simulation,
                                         "umbrella": {**spec, "force_constant": forces}}}
    systems = []
    for entry in config.get("systems") or []:
        block = ((entry.get("simulation") or {}).get("umbrella")
                 if isinstance(entry, dict) else None)
        if isinstance(block, dict) and block.get("centre") is not None \
                and int(block.get("index", -1)) in named:
            entry = {**entry, "simulation": {**entry["simulation"],
                                             "umbrella": {**block, "force_constant": held}}}
        systems.append(entry)
    return {**config, "systems": systems}


def _the_one_system_s_umbrella(config: dict[str, Any]) -> dict[str, Any]:
    """An umbrella study's config with its one system's own simulation
    settings read as the study's, which with one system they are.

    What is asked once for all the windows was read from the study's block
    alone. An umbrella in the system's was not expanded: the study passed
    every check as one run and stopped once setup had run, for want of a
    `centre`. A `setup_from` there was not used, and another system was
    prepared. With several systems the config is left, and refused by
    :func:`check_one_set_of_windows`.
    """
    import json

    from fastmdxplora.config.loader import over

    systems = config.get("systems")
    if not isinstance(systems, list) or len(systems) != 1 or not isinstance(systems[0], dict):
        return config
    own = systems[0].get("simulation")
    study = config.get("simulation") or {}
    if not isinstance(own, dict) or not own or not isinstance(study, dict) \
            or _window_of(own) is not None or _window_of(study) is not None:
        return config
    blocks = [block["umbrella"] for block in (study, own) if block.get("umbrella")]
    if not blocks:
        return config
    if len(blocks) == 2 and len({
            json.dumps({"centres" if key == "centers" else key: value
                        for key, value in block.items()}, sort_keys=True, default=str)
            if isinstance(block, dict) else str(block) for block in blocks}) == 2:
        raise StudyError(
            "The study's `simulation` block and its system's own both hold an "
            "`umbrella`, and they differ. Write it once, whole, in one of them.",
            code="config.option.conflicting",
            options=["simulation.umbrella", "systems[0].simulation.umbrella"])
    return {**config,
            "simulation": {**over("simulation", study, own), "umbrella": blocks[0]},
            "systems": [{k: v for k, v in systems[0].items() if k != "simulation"}]}


def _windows_named_from_their_study(config: dict[str, Any]) -> dict[str, Any]:
    """The config with no window beginning from its own seed: what a study's
    record says of windows that ran, once its report was made again.

    A seed is made for one window from the system all of them share. Read as
    that system, window 0's was seeded from again, and copied onto itself.
    The study's own name of the system stands in its place, or the one its
    other windows give, or the preparation the seed says it was taken from.
    """
    systems = config.get("systems")
    if not isinstance(systems, list):
        return config

    def named(block: Any) -> Any:
        return next((block[name] for name in _NAMES_A_SYSTEM if block.get(name)), None) \
            if isinstance(block, dict) else None

    held = [entry["simulation"] for entry in systems if isinstance(entry, dict)
            and _window_of(entry.get("simulation")) is not None]
    seeds = [named(block) for block in held if _is_a_window_s_seed(named(block))]
    if not seeds:
        return config
    shared = None
    if named(config.get("simulation")) is None:
        shared = next((one for one in map(named, held)
                       if one and not _is_a_window_s_seed(one)), None) \
            or _what_a_seed_was_taken_from(seeds)
    return {**config, "systems": [
        {**entry, "simulation": {
            **{key: value for key, value in entry["simulation"].items()
               if key not in _NAMES_A_SYSTEM},
            **({"setup_from": shared} if shared else {})}}
        if isinstance(entry, dict) and _window_of(entry.get("simulation")) is not None
        and _is_a_window_s_seed(named(entry["simulation"])) else entry
        for entry in systems]}


def _what_a_seed_was_taken_from(seeds: list[Any]) -> str | None:
    """The prepared system the seeds of windows were made from, by what each
    seed records of it. None where that is the one its study prepared itself,
    which the study finds, and a forced run prepares again; and where no seed
    is there to say.

    A `shared_setup/` beside the seeds is not enough: 2.6.1 prepared one that
    no window used where the system's own block named another.
    """
    from pathlib import Path

    from fastmdxplora.simulation.pipeline import _the_records_of

    for one in seeds:
        seed = Path(str(one)).expanduser()
        if not seed.is_dir():
            continue
        own = seed.parent.parent / "shared_setup"
        try:
            found = _the_records_of(seed)
        except Exception:  # noqa: BLE001 - a record is still read
            found = None
        if found is None or (found == seed and not own.is_dir()):
            # What it says is not there, or it does not say and the study has
            # no system of its own. The seed's name stands, as it was written:
            # another system would take its place without a word.
            return str(seed)
        if found == seed:
            return None
        return None if own.resolve() in found.resolve().parents else str(found)
    return None


#: The two names of the prepared system a run simulates.
_NAMES_A_SYSTEM = ("setup_from", "prepared_from")


def _is_a_window_s_seed(named: Any) -> bool:
    """Whether a path is a start made for one window: ``seeds/window-03``."""
    import re

    return re.search(r"(^|/)seeds/window-\d+/?$", str(named or "").replace("\\", "/")) is not None


def refuse_a_pull_that_cannot_seed(config: dict[str, Any]) -> None:
    """Refused before the pull is run, not after it: a window's start is taken
    from the pull by how far the ligand is from the site. Asked of a study
    about to simulate, not as its Config is read: one that has run is still
    reported and analyzed from the Config it was run with."""
    from .metadynamics import with_general_selection_names

    config = expand_umbrella(config)
    plan = plan_from_expanded(config)
    if plan is None:
        return
    simulation = what_the_windows_share(config)
    spec = simulation.get("umbrella") or {}
    variable = plan.collective_variable.lower()
    asked = [name for name, given in (("umbrella.seed_from", spec.get("seed_from")),
                                      ("simulation.steered", simulation.get("steered")))
             if given]
    if not asked:
        return
    without = " and ".join(f"`{name}`" for name in asked)
    remedy = f"take {without} out, and every window starts without a pull."
    if isinstance(cone_from_config(spec.get("cone")), ConeToMeasure):
        # A cone is only for a distance, and `auto` is read off the pull.
        remedy += (" A `cone` left to `auto` is read off the pull too, so give "
                   "its `half_angle_deg` and `axis_selection` then."
                   if variable in ("ligand_distance", "distance")
                   else f" Take `cone` out too: it is not for `{variable}`.")
    seeded = "Windows seeded from a pull take their starts by how far the ligand is from the site"
    if variable not in ("ligand_distance", "distance"):
        raise StudyError(f"{seeded}, which `{variable}` is not. To go on, {remedy}",
                         code="simulation.cv.inapplicable_setting")
    missing = []
    if not (spec.get("ligand_resname") or spec.get("ligand_name")):
        missing.append("`umbrella.ligand_resname`")
    # Read as the seeder reads it, `select_atoms` and all.
    if not with_general_selection_names(dict(spec), variable).get("site_selection"):
        missing.append("`umbrella.site_selection`")
    if missing:
        # Two groups that are not the ligand and the site would run the whole
        # pull and be refused by it, so `distance` is not sent that way.
        how = ("use `collective_variable: ligand_distance` with `ligand_resname` "
               "and `site_selection`, in the `umbrella` block and in the pull"
               if variable == "distance"
               else f"give {' and '.join(missing)}")
        raise StudyError(f"{seeded}. To go on, {how}, or {remedy}",
                         code="simulation.bias.parameter_missing")


def expand_umbrella(config: dict[str, Any]) -> dict[str, Any]:
    """Turn a config with an umbrella block into one with a run per window.

    An umbrella job is one system held at many positions, which is the shape
    the batch machinery already runs -- so the windows become `systems`
    entries differing in the position each holds, and the scheduling,
    parallelism and per-GPU pinning come from the code that already does
    those things.

    Returns the config unchanged where there is no umbrella block, and where
    it is one window's own, as that window's record holds it: read as a
    window set with no centres, a window begun could not be carried on.
    """
    config = _windows_named_from_their_study(_the_one_system_s_umbrella(config))
    simulation = config.get("simulation") or {}
    if not isinstance(simulation, dict):
        return config  # The validator refuses it, naming what it got.
    spec = simulation.get("umbrella")
    if not spec or (isinstance(spec, dict) and spec.get("centre") is not None
                    and spec.get("index") is not None):
        return config

    if config.get("systems") and len(config["systems"]) > 1:
        raise StudyError(
            "Umbrella sampling holds one system at many positions. This "
            f"config has {len(config['systems'])} systems, and a window set "
            "for each would be several separate free energies -- run them as "
            "separate studies so each has its own windows and its own "
            "overlap check."
        , code="config.option.conflicting")

    from fastmdxplora.config.loader import over

    plan = plan_windows(spec)
    base = dict(config.get("systems", [{}])[0]) if config.get("systems") else {}

    systems = []
    for window in plan.windows:
        entry = dict(base)
        entry["id"] = f"window_{window.index:02d}"
        # Everything the window needs to bias itself, resolved per run.
        # Every shared simulation setting, then this window's own. A
        # per-system block replaces the top-level one rather than merging, so
        # a block holding only the umbrella settings silently discarded the
        # step counts, the timestep and everything else the study asked for.
        # `steered` is excluded alongside `umbrella`: a pull beside an
        # umbrella block means "seed the windows from one pull", and copying
        # it into every window would have each of them drag the ligand out
        # again while restrained at a fixed point. The study keeps the block;
        # the windows do not.
        merged = {k: v for k, v in simulation.items()
                  if k not in ("umbrella", "steered")}
        entry["simulation"] = over("simulation", merged, entry.get("simulation"))
        entry["simulation"]["umbrella"] = dict(
            {k: v for k, v in spec.items()
             if k not in ("centres", "centers", "from", "to", "n_windows")},
            centre=window.centre,
            force_constant=window.force_constant,
            index=window.index,
        )
        systems.append(entry)

    expanded = dict(config)
    expanded["systems"] = systems
    # The block has been expanded; leaving it would have every run try to
    # expand it again.
    expanded["simulation"] = {k: v for k, v in simulation.items()
                              if k != "umbrella"}
    # The plan is deliberately not stashed in the config. It was, and
    # validation rejected the extra key -- correctly, since a config is what
    # a user wrote and not a place to hide state. Each window carries its own
    # block, so the set can be rebuilt from the runs when they finish.
    return expanded


def plan_from_expanded(config: dict[str, Any]) -> UmbrellaPlan | None:
    """Rebuild the window set from a config that has already been expanded.

    Each window at the settings its run is given: the study's, its system's
    over them, and a sweep's over both. A sweep of one temperature was not
    read, so the windows ran at it and were recombined at the study's. Where
    an axis has several values its first is read here; such a study has a
    window set for each value (:func:`windows_given_twice`).

    Returns ``None`` where this is not an umbrella study.
    """
    return plan_from_runs(_settings_of_each_system(config))


def what_the_windows_share(config: dict[str, Any]) -> dict[str, Any]:
    """The simulation settings an umbrella's windows have in common, from the
    expanded config: what is asked once for all of them (the prepared system
    named, the pull that seeds them, its temperature) reads them here.

    From the config and not the runs: each run is pointed at its own start,
    and a second reading then took the first window's for every one's.
    """
    return next(iter(_settings_of_each_system(config)),
                dict(config.get("simulation") or {}))


def _settings_of_each_system(config: dict[str, Any]) -> list[dict[str, Any]]:
    from fastmdxplora.config.loader import over

    # Not the study's own umbrella block: one still there is a window's own
    # record or a block not expanded, neither of them a set of windows.
    study = {k: v for k, v in (config.get("simulation") or {}).items() if k != "umbrella"}
    swept: dict[str, Any] = {}
    for axis, values in (config.get("sweep") or {}).items():
        phase, _, option = str(axis).partition(".")
        if phase == "simulation" and option != "umbrella":
            swept[option] = (values[0] if isinstance(values, (list, tuple)) and values
                             else values)
    return [over("simulation", over("simulation", study, entry.get("simulation")), swept)
            for entry in config.get("systems") or [] if isinstance(entry, dict)]


def _window_of(simulation: Any) -> dict[str, Any] | None:
    """The one window a run's simulation settings hold it at, or None."""
    block = simulation.get("umbrella") if isinstance(simulation, dict) else None
    if not isinstance(block, dict) or block.get("centre") is None:
        return None
    return block


def windows_given_twice(simulations: "Iterable[Any]") -> bool:
    """Whether two of a study's runs hold the same window: a sweep's values
    each ran the whole set, so the runs are several free energies."""
    held = [block["index"] for block in map(_window_of, simulations)
            if block is not None and block.get("index") is not None]
    return len(set(held)) < len(held)


def plan_from_runs(simulations: "Iterable[Any]") -> UmbrellaPlan | None:
    """The window set of runs, from the simulation settings each was given.

    From the runs rather than the config, so that a window's temperature is
    the one it runs at wherever it was written. Where several runs hold one
    window the first is read. ``None`` where the runs are not a set of
    windows.
    """
    from fastmdxplora.config.schema import SIMULATION

    windows: dict[int, Window] = {}
    variable = ""
    fraction = 0.2
    minimum = 0.03
    fewest = 200
    resamples = DEFAULT_RESAMPLES
    cone: "Cone | None" = None
    for simulation in simulations:
        block = _window_of(simulation)
        if block is None:
            continue
        index = int(block.get("index", len(windows)))
        if index in windows:
            continue
        variable = str(block.get("collective_variable", variable))
        fraction = _checked_fraction(
            block.get("equilibration_fraction", fraction))
        minimum = float(block.get("minimum_overlap", minimum))
        fewest = int(block.get("minimum_samples", fewest))
        resamples = _checked_resamples(block.get("bootstrap_resamples", resamples))
        if block.get("cone"):
            cone = cone_from_config(block["cone"])
        windows[index] = Window(
            index=index,
            centre=float(block["centre"]),
            force_constant=float(block["force_constant"]),
            temperature_K=float(simulation.get("temperature_K")
                                or SIMULATION.get("temperature_K").default),
        )
    if len(windows) < 2:
        return None
    return UmbrellaPlan(
        windows=tuple(sorted(windows.values(), key=lambda w: w.index)),
        collective_variable=variable,
        equilibration_fraction=fraction,
        minimum_overlap=minimum,
        minimum_samples=fewest,
        cone=cone,
        bootstrap_resamples=resamples,
    )


def check_one_set_of_windows(runs: "Iterable[Any]") -> None:
    """Refuse a study whose umbrella is not one set of windows, before it runs.

    ``runs`` are its runs as the batch layer expands them
    (:class:`~fastmdxplora.batch.sweep.RunSpec`). Every value of a sweep ran
    the whole set, and the free energy was made of the last value's runs
    alone, given as the study's, at the study's temperature.
    """
    runs = list(runs)
    held = [run.options.get("simulation") or {} for run in runs]
    whole = [run for run, simulation in zip(runs, held)
             if simulation.get("umbrella") and _window_of(simulation) is None]
    if whole:
        swept = "simulation.umbrella" in whole[0].sweep_values
        raise StudyError(
            ("An umbrella block is swept (`simulation.umbrella`), and each value of a "
             "sweep is one run, where an umbrella block is a run for each window. "
             "Write one block under `simulation`; another is a study of its own."
             if swept else
             "An umbrella block belongs to one system: it is held at every window, and "
             "its windows are one free energy. This study has "
             f"{len({run.system_id for run in runs})} systems. Give the system with "
             "the umbrella a study of its own."),
            code="config.option.conflicting",
            options=(["sweep.simulation.umbrella"] if swept
                     else ["systems", "simulation.umbrella"]))
    if not windows_given_twice(held):
        return
    windows = len({block.get("index") for block in map(_window_of, held)
                   if block is not None})
    axes = {axis for run in runs for axis in run.sweep_values}
    each = "value" if values_swept(runs).count(" (") < 2 else "combination of values"
    if all(axis.startswith(("analysis.", "report.")) for axis in axes):
        raise StudyError(
            f"This study sweeps {values_swept(runs)} over an umbrella of {windows} "
            f"windows, which would run every window {len(runs) // windows} times to "
            "analyze it differently. Leave the sweep out, and analyze the study again "
            "with each value.", code="config.option.conflicting",
            options=["simulation.umbrella", *sorted(f"sweep.{axis}" for axis in axes)])
    raise StudyError(
        f"This study sweeps {values_swept(runs)} over an umbrella of {windows} windows, "
        f"which is {len(runs) // windows} free energies, one for each {each}, and a "
        f"study gives one. Leave the sweep out and give each {each} a study of its own: "
        + ("the same Config with that value in its block, "
           if each == "value" else "the same Config with those values in their blocks, ")
        + "in its own output folder"
        + ("" if any(axis.startswith("setup.") for axis in axes) else
           ", the later ones with `simulation.setup_from` naming the first, so that all "
           "simulate one prepared system")
        + (". Different seeds are then replicas" if axes == {"simulation.random_seed"}
           else "") + ".",
        code="config.option.conflicting",
        options=["simulation.umbrella", *sorted(f"sweep.{axis}" for axis in axes)])


def several_window_sets(runs: "Iterable[Any]") -> str:
    """Why a study that ran its windows once for each value of a sweep gives
    no free energy, for one begun before such a study was refused."""
    return (
        "This study ran every umbrella window once for each value it sweeps: "
        f"{values_swept(runs)}. Those are several free energies and a study gives "
        "one, which an earlier version made of the last value's windows alone. Its "
        "runs are left as they are; docs/studies.md, \"One free energy for each "
        "value\", recombines each value's from those that finished.")


def free_energy_as_read(study: Any, record: Any) -> Any:
    """A study's `pmf.json`, its free energy withheld where an earlier
    version made it of other runs than it says.

    Swept, it was made of the last value's windows and given as the study's;
    at a temperature its system's block or a sweep of one value gave, it was
    recombined at the study's. Judged from the study's own record of its runs
    (`batch_manifest.json`); a study without one is read as it is.
    """
    import json
    from pathlib import Path

    from fastmdxplora import record_access

    if not isinstance(record, dict) or record.get("refused"):
        return record
    try:
        manifest = json.loads(record_access.read_text(
            Path(study) / "batch_manifest.json", encoding="utf-8"))
        runs = [run for run in manifest.get("planned") or manifest.get("runs") or []
                if isinstance(run, dict)]
        given = [(run.get("options") or {}).get("simulation") or {} for run in runs]
        # Before 2.5.7 a run was saved without its settings, under the name
        # its window and its swept values give it: `window-00__temperature-K-340`.
        named = [str(run.get("run_id")).partition("__")[0] for run in runs
                 if "options" not in run and str(run.get("run_id")).startswith("window")]
        if several := windows_given_twice(given) or len(set(named)) < len(named):
            why = several_window_sets(runs)
            if named:
                # The method there reads settings this record does not hold.
                why = why.partition(" Its runs are left")[0] + (
                    " Its runs are left as they are, and their settings were not "
                    "saved with them before 2.5.7, so each value is run again as a "
                    "study of its own.")
        else:
            plan = plan_from_runs(given)
            made_at = record.get("temperature_K")
            ran_at = plan.windows[0].temperature_K if plan is not None else None
            if made_at is None or ran_at is None or math.isclose(
                    float(made_at), ran_at, rel_tol=1e-9):
                return record
            why = (f"The windows ran at {ran_at:g} K and were recombined at "
                   f"{float(made_at):g} K by an earlier version, so the free energy "
                   "saved is not theirs. `fastmdx resume` recombines them at the "
                   "temperature they ran at, and simulates nothing again.")
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return record
    return {**{key: value for key, value in record.items() if key != "next_study"},
            "pmf": None, "binding": None, "derived": None, "summary": None,
            "refused": why, "withheld": True, "several_window_sets": bool(several)}


def windows_not_from_their_seeds(directories: "dict[int, Any]", seeds: Any) -> list[int]:
    """Windows a pull made a start for that began from another structure.

    Up to 2.6.1 a study that named its prepared system began every window
    from it, whatever its pull had made. Read from what each run recorded as
    it ended, or, for one cut short before that, from the config written as
    it began: carried on, it ends without a record of its own start.
    """
    import json
    from pathlib import Path

    import yaml

    def began_from(run: Path) -> str:
        try:
            ran = json.loads((run / "simulation" / "simulation_parameters.json")
                             .read_text(encoding="utf-8"))["parameters"]
        except (OSError, ValueError, KeyError, TypeError):
            try:
                ran = yaml.safe_load((run / "resolved_config.yml").read_text(
                    encoding="utf-8"))["simulation"]
            except (OSError, yaml.YAMLError, KeyError, TypeError):
                return ""
        named = (ran.get("setup_from") or ran.get("prepared_from")) if isinstance(
            ran, dict) else ""
        # Whichever machine it ran on: its folder's name alone is compared.
        return str(named or "").replace("\\", "/").rstrip("/").rpartition("/")[2]

    found = []
    for index, directory in sorted(directories.items()):
        start = f"window-{int(index):02d}"
        if (Path(seeds) / start).is_dir() and began_from(Path(directory)) not in ("", start):
            found.append(int(index))
    return found


def windows_of_other_systems(directories: "dict[int, Any]", shared: Any) -> dict[str, Any] | None:
    """The windows whose system has another number of atoms than the study's
    own (``shared``, the setup its windows share), or, where it has none, than
    most of them; None where all are of one. A free energy of windows of two
    systems mixes them."""
    from pathlib import Path

    def atoms(topology: Path) -> int | None:
        try:
            held = b"\n" + topology.read_bytes()
        except OSError:
            return None
        return held.count(b"\nATOM") + held.count(b"\nHETATM") or None

    counts = {int(index): number for index, where in directories.items()
              if (number := atoms(Path(where) / "simulation" / "topology.pdb")) is not None}
    if len(set(counts.values())) < 2:
        return None
    own = atoms(Path(shared) / "topology.pdb")
    of_its_own = own in counts.values()
    if not of_its_own:
        own = max(sorted(set(counts.values())), key=list(counts.values()).count)
    return {"windows": sorted(i for i, number in counts.items() if number != own),
            "atoms": {str(i): counts[i] for i in sorted(counts)}, "study_atoms": own,
            "shared_setup": of_its_own}


def said_of_other_systems(record: Any, study: Any) -> str:
    """What a free energy's record says of windows of another system than the
    rest (:func:`windows_of_other_systems`), with what mends it; "" for none."""
    found = record.get("other_systems") if isinstance(record, dict) else None
    if not isinstance(found, dict) or not found.get("windows"):
        return ""
    import shlex

    odd = [int(index) for index in found["windows"]]
    held = sorted({int(found["atoms"][str(index)]) for index in odd})
    said = (f"{'Window' if len(odd) == 1 else 'Windows'} {' '.join(map(str, odd))} simulated "
            f"another system, of {' and '.join(f'{number:,}' for number in held)} atoms, than "
            f"the rest, of {int(found['study_atoms']):,}, so the free energy mixes them. ")
    if not found.get("shared_setup"):
        return said + "Run the study again: its windows now share one system."
    again = shlex.join(["fastmdx", "explore", "-c", f"{study}/resolved_config.yml", "--output",
                        str(study), "--rerun-window", *map(str, odd)])
    return said + f"`{again}` runs {'it' if len(odd) == 1 else 'them'} again in the study's own."


def said_of_starts_not_used(record: Any, study: Any) -> str:
    """What a free energy's record says of windows that did not begin from
    the starts their pull made, with what mends it; "" where all did."""
    astray = record.get("not_from_their_seeds") if isinstance(record, dict) else None
    if not astray:
        return ""
    import shlex

    numbers = " ".join(str(index) for index in astray)
    again = shlex.join(["fastmdx", "explore", "-c", f"{study}/resolved_config.yml",
                        "--output", str(study), "--rerun-window", *numbers.split()])
    return (f"{'Window' if len(astray) == 1 else 'Windows'} {numbers} did not begin from "
            "the start the pull made there, but from the prepared structure itself (a "
            "fault of earlier versions). A window that then stayed near its centre can "
            "still have been held in the wrong state beside it. "
            f"`{again}` runs {'it' if len(astray) == 1 else 'them'} again from the pull's starts, "
            "and the pull is run again only if it was cut short.")


def values_swept(runs: "Iterable[Any]") -> str:
    """The axes that differ between runs and their values, as a sentence
    gives them: ``simulation.temperature_K (300 and 340)``."""
    values: dict[str, list[str]] = {}
    for run in runs:
        given = run.sweep_values if hasattr(run, "sweep_values") else run.get("sweep_values")
        for axis, value in (given or {}).items():
            said = _a_value_said(value)
            if said not in values.setdefault(axis, []):
                values[axis].append(said)
    varied = {axis: one for axis, one in values.items() if len(one) > 1}
    return " and ".join(f"{axis} ({', '.join(one[:-1])} and {one[-1]})"
                        for axis, one in varied.items()) or "nothing that differs"


def _a_value_said(value: Any) -> str:
    said = f"{value:g}" if isinstance(value, float) else str(value)
    return said if len(said) <= 40 else said[:37] + "..."


def windows_as_sweep(plan: UmbrellaPlan) -> list[dict[str, Any]]:
    """The windows as a sweep, which is the shape the batch machinery runs.

    An umbrella job is one system at many restraint positions, which is the
    same shape as a parameter sweep -- so the runs are expanded and scheduled
    by the machinery that already does that, rather than by a second one.
    """
    return [
        {
            "id": f"window_{w.index:02d}",
            "umbrella_centre": w.centre,
            "umbrella_force_constant": w.force_constant,
        }
        for w in plan.windows
    ]


def cone_the_windows_ran_under(directories: "dict[int, Any]") -> "Cone | None":
    """The cone the runs actually had, read back from what each window wrote.

    Not the one the config asks for. The correction is worth several kJ/mol on
    a binding free energy, and a study whose cone was measured from its pull
    never had the angle in its config at all -- while a study whose config was
    edited between running and analysing would take the correction from a cone
    that did not run.

    Every window records its own, so they are compared: windows that ran under
    different cones cannot be recombined, and saying so is more useful than
    quietly using the first one.

    The record sits beside the COLVAR, under the window's `simulation`
    directory, because that is where the runner's output directory points.
    Looking for it one level up finds nothing at all, and finding nothing is
    indistinguishable here from a study that ran without a cone -- so the
    binding free energy is refused for want of a file that is on disk. The
    bare path is still tried second, for a layout that keeps the record beside
    the window.
    """
    import json
    from pathlib import Path

    seen: dict[str, list[int]] = {}
    records: dict[str, dict[str, Any]] = {}
    for index, directory in sorted(directories.items()):
        for written in (Path(directory) / "simulation" / "umbrella_window.json",
                        Path(directory) / "umbrella_window.json"):
            if written.is_file():
                break
        else:
            continue
        try:
            record = json.loads(written.read_text(encoding="utf-8")).get("cone")
        except (OSError, ValueError):
            continue
        if not record:
            continue
        key = json.dumps({k: record.get(k) for k in
                          ("half_angle_deg", "force_constant", "axis_atoms",
                           "axis_selection")}, sort_keys=True)
        seen.setdefault(key, []).append(int(index))
        records[key] = record

    if not seen:
        return None
    if len(seen) > 1:
        described = "; ".join(
            f"windows {min(v)}-{max(v)} at "
            f"{records[k].get('half_angle_deg')} degrees"
            for k, v in sorted(seen.items(), key=lambda kv: min(kv[1])))
        raise StudyError(
            "These windows did not all run under the same cone, so they are "
            f"not sampling one system: {described}. A free energy stitched "
            "across them would be stitched across two different reference "
            "states.", code="simulation.cone.windows_outside")
    return Cone.from_record(next(iter(records.values())))


def windows_run_otherwise(directories: "dict[int, Any]",
                          plan: "UmbrellaPlan") -> list[str]:
    """Windows whose own record disagrees with the plan, described.

    The plan is rebuilt from the config, and a window is recombined with the
    centre and force constant the plan gives it. A window that ran with
    another, because the config was edited after it ran, would be unbiased
    by the wrong spring and the free energy shifted by the difference, with
    nothing on the curve to show it. One that ran at another temperature
    sampled another ensemble. A window that recorded nothing is not judged.
    """
    return [said for _, said in windows_off_the_plan(directories, plan)]


def windows_off_the_plan(directories: "dict[int, Any]",
                         plan: "UmbrellaPlan") -> list[tuple[int, str]]:
    """:func:`windows_run_otherwise` with each window's index, so what would
    fix it can name the windows to run again."""
    import json
    from pathlib import Path

    planned = {w.index: w for w in plan.windows}
    differ: list[tuple[int, str]] = []
    for index, directory in sorted(directories.items()):
        window = planned.get(int(index))
        written = Path(directory) / "simulation" / "umbrella_window.json"
        if window is None or not written.is_file():
            continue
        try:
            record = json.loads(written.read_text(encoding="utf-8"))
            centre = float(record["centre"])
            force = float(record["force_constant"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not (math.isclose(centre, window.centre, rel_tol=1e-9, abs_tol=1e-9)
                and math.isclose(force, window.force_constant, rel_tol=1e-9)):
            at = variable_unit(plan.collective_variable)
            at = f" {at}" if at else ""
            differ.append((int(index),
                f"window {index} ran at {centre:g}{at} with {force:g} "
                f"{spring_unit(plan.collective_variable)}, and the config gives "
                f"it {window.centre:g}{at} with {window.force_constant:g}"))
            continue
        ran_at = _temperature_it_ran_at(directory)
        if (ran_at is not None and window.temperature_K is not None
                and not math.isclose(ran_at, window.temperature_K, rel_tol=1e-9)):
            differ.append((int(index),
                f"window {index} ran at {ran_at:g} K, and the config gives it "
                f"{window.temperature_K:g} K"))
    return differ


def _temperature_it_ran_at(directory: Any) -> float | None:
    """The temperature a window's simulation recorded, None where it did not."""
    import json
    from pathlib import Path

    try:
        record = json.loads((Path(directory) / "simulation" / "simulation_parameters.json")
                            .read_text(encoding="utf-8"))
        return float(record["parameters"]["temperature_K"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


#: The unit each variable is measured in: lengths in nm, angles in rad, and
#: a count or a fraction in none.
_VARIABLE_UNITS = {"ligand_distance": "nm", "ligand_rmsd": "nm", "radius_of_gyration": "nm",
                   "membrane_depth": "nm", "torsion": "rad", "angle": "rad",
                   "coordination": "", "q": ""}


def variable_unit(variable: Any) -> str | None:
    """The unit a collective variable is measured in, "" for one without,
    or None for a variable not known here."""
    return _VARIABLE_UNITS.get(str(variable or "").lower())


def spring_unit(variable: Any) -> str:
    """The unit of an umbrella window's force constant on this variable:
    kJ/mol per unit of the variable squared."""
    unit = variable_unit(variable)
    if unit is None:
        return "kJ/mol per unit of the variable squared"
    return f"kJ/mol/{unit}^2" if unit else "kJ/mol"


def _pieces_of_a_window(directory: Any) -> "list[Any]":
    """The `simulation` folders a window's production was written in, in the
    order they ran: its own, then each piece that carried it on."""
    import re
    from pathlib import Path

    root = Path(directory)
    later = [(int(folder.name.split("-")[1]), folder) for folder in root.glob("segment-*")
             if re.fullmatch(r"segment-\d+", folder.name)]
    return [root / "simulation", *(folder / "simulation" for _, folder in sorted(later))]


#: Pieces already said to have no checkpoint's time: a window is read for its
#: coordinate and again for its cone's wall.
_SAID_OF_NO_CHECKPOINT: set[str] = set()


def _checkpointed_at_ps(piece: Any) -> float | None:
    """The clock of the checkpoint a killed piece was carried on from, or
    None for one that ran to its end."""
    from fastmdxplora.analysis.joining import piece_finished
    from fastmdxplora.simulation.runner import read_checkpoint_sidecar

    if piece_finished(piece):
        return None
    side = read_checkpoint_sidecar(piece / "checkpoint.chk") or {}
    # Its time was not written up to 2.6.0: its step and the step's length.
    until, step, length = side.get("time_ps"), side.get("step"), side.get("timestep_fs")
    if until is None and step is not None and length:
        until = float(step) * float(length) / 1000.0
    if until is None and str(piece) not in _SAID_OF_NO_CHECKPOINT:
        _SAID_OF_NO_CHECKPOINT.add(str(piece))
        logger.warning(
            "%s stopped before its end and does not say when its last checkpoint was, "
            "so all it wrote is read and what the next piece ran again is counted twice.",
            piece)
    return None if until is None else float(until)


def read_window(directory: Any) -> tuple[list[str], list[list[float]]]:
    """A window's whole production from its COLVAR files: the names of the
    columns and the rows, one after another, NaN where a value is no number.

    A window stopped and carried on, or extended, writes each piece in a
    folder of its own. The first alone was read: one stopped a tenth of the
    way and resumed to its end gave the free energy that tenth.

    A piece carried on is read to its last checkpoint, which the next began
    from: what it wrote after that was run again. Each piece's clock starts
    at zero, so its first row is that checkpoint's, already held.
    """
    names: list[str] = []
    rows: list[list[float]] = []
    pieces = [piece for piece in _pieces_of_a_window(directory)
              if (piece / "COLVAR").is_file()]
    for piece in pieces:
        here: list[list[float]] = []
        columns: list[str] = []
        for line in (piece / "COLVAR").read_text(encoding="utf-8").splitlines():
            if line.startswith("#"):
                if "FIELDS" in line and not columns:
                    columns = line.split("FIELDS")[1].split()
                continue
            parts = line.split()
            if len(parts) < max(2, len(columns)):
                # Cut short as the run was killed: its last number may be too.
                continue
            try:
                row = [float(parts[0]), float(parts[1])]
            except ValueError:
                continue
            for part in parts[2:]:
                try:
                    row.append(float(part))
                except ValueError:
                    row.append(float("nan"))
            here.append(row)
        here = here[production_begins_at(np.asarray([row[0] for row in here])):]
        if piece is not pieces[-1]:
            until = _checkpointed_at_ps(piece)
            if until is not None:
                here = [row for row in here if row[0] <= until + 1e-6]
        if rows and here and here[0][0] == 0.0:
            here = here[1:]
        names = names or columns
        rows += here
    return names, rows


def wall_bias_by_window(
    directories: "dict[int, Any]", plan: "UmbrellaPlan", *,
    equilibration_fraction: float | None = None,
) -> "list[dict[str, Any]] | None":
    """How hard the cone's wall pushed in each window, after equilibration.

    The correction for running inside a cone assumes the bound pose fits
    within it: the bulk state gives up ``4 pi / Omega`` of room and the bound
    state gives up nothing. A wall that bites in the bound windows has taken
    part of the population the binding integral is over, and no analytic term
    puts that back -- so the assumption is read here, from the column the
    run writes for it, rather than assumed.

    One row per window, ``{"window", "centre", "bias_kjmol", "nearest_nm",
    "coordinate_nm", "frame_bias_kjmol"}``, over the frames of production left
    after equilibration (the same frames `collect_samples` takes): the
    coordinate and the wall's bias frame by frame (NaN for a frame whose bias
    is not written, or not a number), so that `binding.binding_free_energy`
    can judge the wall over the frames in the bound range alone, in every
    window that sampled it, wherever the window was centred (one held just
    outside a steep well is pulled into it); ``nearest_nm`` the smallest
    coordinate; ``bias_kjmol`` the mean over every frame whose bias was read,
    for callers that take one number per window. The coordinate is read
    whether or not the bias column is there. A window with no COLVAR or no
    frames left has NaN and None, and empty frames, so that it is named as
    not read rather than passed over.
    Returns None where no window recorded the column, which is every study
    that ran without a cone and every study that ran before the column
    existed.
    """
    fraction = (plan.equilibration_fraction if equilibration_fraction is None
                else float(equilibration_fraction))
    centres = {w.index: float(w.centre) for w in plan.windows}
    carried: list[dict[str, Any]] = []
    recorded = False
    for index, directory in sorted(directories.items()):
        if index not in centres:
            continue
        names, every = read_window(directory)
        # The coordinate is read whether or not the bias is there, so a
        # window that sampled the bound range is known to have, and one with
        # no bias to show for it is named, not passed over.
        column = names.index("cone.bias") if "cone.bias" in names else None
        rows = [(row[0], row[1], row[column] if column is not None and len(row) > column
                 else float("nan")) for row in every]
        recorded = recorded or "cone.bias" in names
        table = np.asarray(rows, dtype=float).reshape(-1, 3)
        table = table[int(len(table) * fraction):]
        read = np.isfinite(table[:, 2])
        carried.append({
            "window": int(index), "centre": centres[index],
            "bias_kjmol": (float(np.mean(table[read, 2])) if read.any()
                           else float("nan")),
            "nearest_nm": (float(np.nanmin(table[:, 1]))
                           if len(table) and np.isfinite(table[:, 1]).any()
                           else None),
            # Frame by frame, so the wall can be judged over the frames in
            # the bound range alone: a window that touched it once is mostly
            # elsewhere, and its mean over the whole run is not the wall where
            # the bound state is.
            "coordinate_nm": table[:, 1].copy(),
            "frame_bias_kjmol": table[:, 2].copy()})
    return carried if recorded else None


def wall_bias_where_the_bound_state_is(
    directories: "dict[int, Any]", plan: "UmbrellaPlan",
    bound_below: float, *, equilibration_fraction: float | None = None,
) -> float | None:
    """The largest of `wall_bias_by_window` over windows centred at or below
    ``bound_below``, or None where none of them recorded the column.

    For callers that fix the bound range before the curve is read.
    The binding free energy is better given `wall_bias_by_window` whole: it
    then judges every window that sampled the range up to the cutoff the
    integral uses, which a range fixed beforehand (1.25 times the minimum,
    say) can fall short of. A window in that range whose bias could not be
    read is named in the log and makes the answer NaN, which
    `binding.binding_free_energy` refuses, rather than being passed over.
    """
    rows = wall_bias_by_window(directories, plan,
                               equilibration_fraction=equilibration_fraction)
    inside = [row for row in rows or () if row["centre"] <= bound_below]
    unread = [row["window"] for row in inside
              if np.isnan(row["bias_kjmol"])]
    if unread:
        logger.warning(
            "The cone's wall bias could not be read in window(s) %s, which "
            "hold the bound state.", ", ".join(str(w) for w in unread))
        return float("nan")
    return max((row["bias_kjmol"] for row in inside), default=None)


def collect_samples(
    directories: dict[int, Any],
    *,
    equilibration_fraction: float = 0.2,
) -> dict[int, np.ndarray]:
    """Read each window's sampling back from its COLVAR file.

    Takes the directories rather than working them out. The first version
    guessed -- ``<output>/window_00/simulation/COLVAR`` -- and the runs are
    actually at ``<output>/runs/window-00/simulation/COLVAR``: under a
    ``runs`` directory, with the identifier slugged. Two mistakes in one
    path, neither visible until a real study finished and found nothing.
    The caller knows where it put things.

    The first part of each window is discarded. A window begins away from
    where it will equilibrate, and counting the approach as sampling biases the
    histogram towards where the run started -- which is the one place the
    free energy is guaranteed not to be flat.

    A window held from the first step writes a COLVAR covering its
    equilibration too, and those rows are the window arriving rather than
    sampling. They are dropped before the fraction is applied, so
    `equilibration_fraction` keeps meaning a fraction of the production run.

    A held window writes its equilibration to `COLVAR.equilibration` and its
    production to `COLVAR`, so this reads `COLVAR` and gets production, which
    is what it has always got.

    The clock check below is a guard rather than the mechanism. For one patch
    the restraint wrote both phases into `COLVAR`, and because production
    resets the step counter to zero -- deliberately, so the nanoseconds a
    methods section quotes are production's alone -- those files run their
    time column forward and then jump backwards once. Runs from that patch
    are still on disk. Everything after the last such jump is production;
    a file whose clock only runs forward is read whole, which is every other
    window ever run.

    A window carried on or extended is read whole, piece by piece
    (:func:`read_window`).
    """
    from pathlib import Path

    samples: dict[int, np.ndarray] = {}
    missing: list[str] = []

    for index, directory in sorted(directories.items()):
        colvar = Path(directory) / "simulation" / "COLVAR"
        if not any((piece / "COLVAR").is_file() for piece in _pieces_of_a_window(directory)):
            missing.append(f"window {index} ({colvar})")
            continue
        values = np.asarray([row[1] for row in read_window(directory)[1]])
        if not len(values):
            missing.append(f"window {index} (empty COLVAR)")
            continue
        cut = int(len(values) * equilibration_fraction)
        samples[index] = values[cut:]

    if missing:
        raise MissingResultError(
            "These windows produced no sampling: " + "; ".join(missing) + ". "
            "A free energy cannot be computed from a partial set, because "
            "the windows either side of a missing one have nothing between "
            "them to stitch through."
        , code="simulation.windows.no_sampling")
    return samples


def production_begins_at(times: np.ndarray) -> int:
    """The first row of production in a COLVAR, from the clock alone.

    Production resets the step counter and the simulation clock to zero, so
    a window held from before equilibration writes a file whose time column
    runs forward and then jumps backwards exactly once. Everything after that
    jump is production.

    Returns 0 where the clock never goes backwards, which is a window that
    was biased only for production -- every window that ran before the
    restraint was held from the start, and the reason those files still read
    the same way.

    The last jump rather than the first, so that a file carrying more than
    one reset still yields the final run rather than something in the middle
    of it.
    """
    if times.size < 2:
        return 0
    backwards = np.flatnonzero(np.diff(times) < 0)
    return int(backwards[-1]) + 1 if backwards.size else 0


def overlap_between(a: np.ndarray, b: np.ndarray, bins: int = 50) -> float:
    """How much two windows' sampling shares ground, from 0 to 1.

    The overlap coefficient: the area shared by two normalised histograms.
    Zero means they never visited the same value, and no recombination can
    place one relative to the other.
    """
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if a.size == 0 or b.size == 0:
        return 0.0

    lo = min(a.min(), b.min())
    hi = max(a.max(), b.max())
    if hi <= lo:
        return 1.0 if abs(a.mean() - b.mean()) < 1e-12 else 0.0

    edges = np.linspace(lo, hi, bins + 1)
    pa, _ = np.histogram(a, bins=edges, density=True)
    pb, _ = np.histogram(b, bins=edges, density=True)
    width = edges[1] - edges[0]
    return float(np.minimum(pa, pb).sum() * width)


def windows_that_drifted(
    samples: dict[int, np.ndarray], plan: "UmbrellaPlan",
    temperature_K: float = 300.0,
) -> list[dict[str, Any]]:
    """Windows whose sampling is not where the restraint was told to hold it.

    A window is a restraint at a position, and the histogram it produces is
    supposed to sit around that position. When it does not, the restraint has
    lost: usually because every window started from the same structure and the
    spring never dragged it out, so the far windows relax back towards the
    bound state and pile up on each other.

    That is a different failure from a genuine gap, and it wants the opposite
    remedy. A softer force constant -- the advice for windows that do not
    reach each other -- lets a window that has already slipped slip further.

    "Not where it was told" is measured against the spacing to its neighbour,
    because that is the distance the plan intends between one window and the
    next: sampling further from its own centre than half that is sampling
    somewhere another window was supposed to be.
    """
    ordered = [w for w in plan.windows if w.index in samples]
    periodic = getattr(plan, "collective_variable", None) in PERIODIC_VARIABLES
    drifted: list[dict[str, Any]] = []
    for position, window in enumerate(ordered):
        # The spacing to a neighbour is a distance on the coordinate, and on
        # a circle the first and last windows are neighbours -- so this is
        # the short way round too, or the window at the wrap is allowed a
        # tolerance set by the whole turn.
        neighbours = [
            float(np.abs(displacement(
                np.array([other.centre]), window.centre, periodic)[0]))
            for offset in (-1, 1)
            if 0 <= position + offset < len(ordered)
            for other in [ordered[position + offset]]
        ]
        if not neighbours:
            continue
        allowed = 0.5 * min(neighbours)
        # Measured with `displacement`, which is in this module for exactly
        # this and was not used here. On a torsion, twelve windows tiling the
        # full turn -- every one drawing an exact Boltzmann distribution
        # about its own centre, so nothing had drifted -- reported the window
        # straddling +-pi as 0.488 rad away, and the refusal that follows
        # advises holding it harder with a larger force_constant. The wrong
        # remedy, aimed at the one window behaving perfectly.
        #
        # The centre of a circular sample is its circular mean, not its
        # median: a median of values either side of the wrap lands opposite
        # where they are.
        held = samples[window.index]
        if periodic:
            sat_at = float(np.arctan2(np.mean(np.sin(held)),
                                      np.mean(np.cos(held))))
        else:
            sat_at = float(np.median(held))
        away = float(np.abs(displacement(
            np.array([sat_at]), window.centre, periodic)[0]))
        if away > allowed:
            drifted.append({
                "window": window.index,
                "centre": window.centre,
                "sampled_at": sat_at,
                "away_by": away,
                "force_constant": window.force_constant,
                **_what_would_hold_it(window.force_constant, away,
                                      allowed, temperature_K),
            })
    return drifted


def _how_hard_they_needed_holding(drifted: list[dict[str, Any]]) -> str:
    """The two numbers a drifted window is asking for, said as a table.

    Every window that slid is a measurement of the surface it slid down, and
    of what it would have taken to stay. Working that out by hand -- balance
    the forces, invert the hold condition, remember that sigma moves too --
    is three steps of algebra that the run has all the inputs for. It does
    them here so the answer to "what force constant should I use, and where"
    is in the refusal rather than in the reader.
    """
    rows = [
        "  window   held at    sat at    needs k    at spacing",
    ]
    for entry in drifted:
        needed = entry.get("force_constant_that_would_hold_it")
        spacing = entry.get("spacing_it_would_need")
        if needed is None or spacing is None:
            continue
        rows.append(
            f"  {entry['window']:>6d}  {entry['centre']:8.4f}  "
            f"{entry['sampled_at']:8.4f}  {needed:9.0f}  {spacing:12.4f}"
        )
    stiffest = max(
        (d.get("force_constant_that_would_hold_it") or 0.0) for d in drifted)
    closest = min(
        (d.get("spacing_it_would_need") or float("inf")) for d in drifted)
    return "\n".join(rows) + (
        "\n\n"
        "`needs k` is a larger `force_constant` than this study used, and it "
        "comes from where each window came to rest: a window stops where the "
        "restraint's pull matches the surface's, so its displacement times "
        "its force constant is the gradient it lost to, and the constant "
        "that holds it against that gradient inside the gate above is that "
        "gradient divided by the gate. A softer one will make this worse -- "
        "it is the remedy for windows that never reach each other, and these "
        "have gone somewhere else. Both columns are upper bounds where the "
        "surface steepens inward, because the gradient is estimated where the "
        "window stopped rather than at its centre.\n\n"
        "`at spacing` is not optional. Sigma falls as sqrt(kT/k), so a "
        "stiffer window is a narrower one -- raising the constant and "
        "leaving the windows where they are trades this refusal for a gap "
        f"the stiffening opened. Holding these at {stiffest:.0f} means "
        f"putting windows {closest:.4f} apart through the stretch they are "
        "in.\n\n"
        "`force_constant` and `centres` both take a list, one entry per "
        "window, so the steep stretch can be stiff and close while the rest "
        "of the coordinate stays as it is. Windows held at different "
        "constants recombine correctly: each window's bias is built from its "
        "own."
    )


def _ideal_overlap(centre_a: float, force_a: float,
                   centre_b: float, force_b: float, kT: float) -> float:
    """The area two windows would share if each sampled its own restraint.

    The same quantity `overlap_between` measures from histograms, computed
    from the distributions a plan implies -- so a design can be checked
    against the gate that will judge it before any of it runs. A window
    under a harmonic restraint of `k` at temperature T samples a Gaussian of
    width ``sqrt(kT/k)`` about its centre, wherever the surface is flat
    enough over that width.
    """
    sigma_a = math.sqrt(kT / float(force_a))
    sigma_b = math.sqrt(kT / float(force_b))
    lo = min(centre_a - 6 * sigma_a, centre_b - 6 * sigma_b)
    hi = max(centre_a + 6 * sigma_a, centre_b + 6 * sigma_b)
    x = np.linspace(lo, hi, 4001)
    root = math.sqrt(2.0 * math.pi)
    pa = np.exp(-0.5 * ((x - centre_a) / sigma_a) ** 2) / (sigma_a * root)
    pb = np.exp(-0.5 * ((x - centre_b) / sigma_b) ** 2) / (sigma_b * root)
    return float(np.minimum(pa, pb).sum() * (x[1] - x[0]))


def design_from_a_pilot(
    samples: dict[int, np.ndarray],
    plan: "UmbrellaPlan",
    *,
    temperature_K: float = 300.0,
    coarsest: float | None = None,
    softest: float | None = None,
    gate_used: float = 0.8,
    curve: tuple[Any, Any] | None = None,
) -> dict[str, Any]:
    """The windows a study needs, from a short run of the ones it has.

    Every window is a measurement of the free energy's slope wherever it came
    to rest: it equilibrates where the restraint's pull matches the surface's, so
    ``k`` times its displacement is the gradient there. That is true of a
    window that held its centre as much as one that did not -- the drift gate
    decides whether to complain, not whether the number exists.

    From a gradient, two requirements fix the design together. A window has
    to stay within half the distance to its neighbour or it samples where
    another window belongs, which bounds the constant from below; and
    neighbours have to overlap, ``d <= 2.5 sigma``, which bounds it from
    above. Asking a window to use only `gate_used` of the room it is allowed
    and solving both at once:

        d = 3.125 f kT / G        k = 0.64 G^2 / (f^2 kT)

    At ``f = 1`` -- a window sized to come to rest exactly on the gate -- a
    gradient of 223 kJ/mol/nm gives 0.0350 nm at 12760, and the study this
    was written from arrived at 0.0344 nm at 13000 for that stretch over
    three runs and two days. The default leaves a fifth of the gate unused,
    because that study's window at 13000 was flagged for drift anyway and the
    pair beside it came back with the thinnest overlap in the study: a design
    that lands exactly on a threshold crosses it half the time. At ``f =
    0.8`` the arithmetic is also the easiest to carry: ``d = 2.5 kT / G`` and
    ``k = G^2 / kT``.

    **The gradient comes from the recombined curve where there is one.** A
    window's displacement is the median of a correlated series, and the error
    on it is set by how many *independent* samples the window took rather
    than how many rows it wrote. On a real 36-window study whose windows ran
    ten nanoseconds against a correlation time of two and a half, that is
    about three independent samples each: the median is then good to about
    0.01 nm and a window held at 13000 reports its gradient to within a
    hundred kJ/mol. Designs built from those readings alternate between stiff
    and soft on neighbouring windows -- noise, not surface. The recombination
    pools every window's sampling into one curve, and ``dA/dr`` from it is
    the same quantity measured far better, so `curve` is used when the study
    produced one and the windows' own displacements when it refused. They are
    kept either way, in `measured`, because a window that slid is direct
    evidence about the ground it slid down.

    **A pilot can be short, but not shorter than its own correlation time.**
    Fifteen hundred *independent* samples know the median to about 0.0005 nm
    and the gradient to about 6 kJ/mol/nm. What sets the length is decorrelation
    of whatever the coordinate is coupled to, not the row count.

    Two things the caller must get right, both learned the hard way. The
    pilot has to hold each window from its first step, or it measures where
    the seeds relaxed to rather than the surface. And the arrival has to be
    discarded before the median is taken, or a window still equilibrating reports
    its starting position as a gradient.

    `coarsest` and `softest` bound the answer to what was already tried, so
    a recommendation is only ever finer and stiffer than the pilot. Where a
    window sat at its centre the measured gradient is near zero, and without
    a bound that asks for infinitely wide, infinitely soft windows.

    The design checks itself before returning: `predicted` carries, for every
    window it proposes, where that window would come to rest, how much of its
    gate that uses, and the area it would share with its neighbour. Two
    rules in the placing exist to keep that last number near the 0.21 the
    design aims at, both because a window is held for whatever is steepest
    around it while a pair overlaps at the narrower of the two: the spacing
    widens by only a quarter at a time, and each step is sized by the ground
    on both sides of it rather than by what lies ahead alone.
    """
    kT = KB_KJ * float(temperature_K)
    if not 0.0 < float(gate_used) <= 1.0:
        raise StudyError(
            "`gate_used` is the fraction of the drift gate a window is "
            f"allowed to use, so it lies in (0, 1]; {gate_used} was given.", code="config.option.wrong_type")
    gate_used = float(gate_used)
    ordered = [w for w in plan.windows if w.index in samples]
    if len(ordered) < 2:
        raise StudyError(
            "Sizing a study from a pilot needs at least two windows with "
            f"sampling in them; {len(ordered)} were given."
        , code="simulation.windows.too_few")
    periodic = getattr(plan, "collective_variable", None) in PERIODIC_VARIABLES

    measured = []
    for window in ordered:
        held = samples[window.index]
        # The circular mean where the coordinate wraps, for the reason
        # `windows_that_drifted` uses it: the median of values either side of
        # the join lands opposite where they are, and here that would be read
        # as an enormous gradient.
        if periodic:
            sat_at = float(np.arctan2(np.mean(np.sin(held)),
                                      np.mean(np.cos(held))))
        else:
            sat_at = float(np.median(held))
        away = float(np.abs(displacement(
            np.array([sat_at]), window.centre, periodic)[0]))
        measured.append({
            "window": window.index,
            "centre": window.centre,
            "force_constant": window.force_constant,
            "sampled_at": sat_at,
            "away_by": away,
            "gradient_kjmol_per_unit": window.force_constant * away,
        })

    spacings = [abs(b.centre - a.centre) for a, b in zip(ordered, ordered[1:])]
    if coarsest is None:
        coarsest = max(spacings) if spacings else 0.1
    if softest is None:
        softest = min(w.force_constant for w in ordered)
    softest, coarsest = float(softest), float(coarsest)
    # Where the gradient is flat the constant falls to `softest` and the
    # spacing is whatever `coarsest` allows -- a pair the pilot need never
    # have run together. Two and a half sigma at the softest constant is the
    # widest those two can be and still overlap, so the walk cannot step
    # past it.
    coarsest = min(coarsest, 2.5 * math.sqrt(kT / softest))

    # The slope where each window measured it, read back at any position.
    # Each reading belongs where the window came to rest, not at the centre
    # it was held at: the balance of forces is struck where the window sits.
    #
    # Unless the study got as far as a curve, in which case the curve's own
    # slope is the same quantity with every window's sampling behind it
    # rather than one window's median. A restraint acting on the coordinate
    # balances the gradient of the free energy in that coordinate, which is
    # exactly what the recombination reconstructs, so the two are comparable
    # -- on the study this came from they agree where the windows are well
    # sampled (223 against 197 at the steepest point) and disagree by five
    # times where a single window happened to sit still.
    if curve is not None:
        along = np.asarray(curve[0], dtype=float)
        height = np.array([np.nan if v is None else float(v)
                           for v in curve[1]], dtype=float)
        known = ~np.isnan(height)
        if int(known.sum()) < 3:
            raise StudyError(
                "A curve to read the gradient from needs at least three "
                f"points with a free energy on them; {int(known.sum())} had "
                "one.", code="analysis.sampling.too_few_frames")
        at = along[known]
        rise = np.abs(np.diff(height[known]))
        run = np.diff(at)
        each = rise / np.where(run == 0.0, np.inf, run)
        # The steeper of the two intervals meeting at a point, rather than
        # the slope through both of them. A central difference spans two bins
        # and averages the face of a barrier with the ground beyond it: on
        # the study this came from it read 136 kJ/mol/nm where consecutive
        # bins rise at 197, and a window sized from 136 comes to rest outside
        # its share of the spacing -- which is what the window held there
        # measured, asking for 13013 where the smoothed reading would have
        # given it 7400.
        slope = np.empty(at.size)
        slope[0], slope[-1] = each[0], each[-1]
        slope[1:-1] = np.maximum(each[:-1], each[1:])
    else:
        at = np.array([m["sampled_at"] for m in measured])
        slope = np.array([m["gradient_kjmol_per_unit"] for m in measured])
    order = np.argsort(at)
    at, slope = at[order], slope[order]
    # Windows that came to rest in the same place disagree about the slope
    # there, and one of them is a window that slid to get there. The steeper
    # reading is kept, which makes the design that follows finer and stiffer
    # -- the safe direction to be wrong in.
    kept_at: list[float] = []
    kept_slope: list[float] = []
    for position, value in zip(at, slope):
        if kept_at and position - kept_at[-1] < 1e-6:
            kept_slope[-1] = max(kept_slope[-1], float(value))
        else:
            kept_at.append(float(position))
            kept_slope.append(float(value))
    at, slope = np.array(kept_at), np.array(kept_slope)

    def gradient_at(x: float) -> float:
        return float(np.interp(x, at, slope))

    # Windows in a different order than their centres have slid past each
    # other, and the profile through that stretch is two readings of the same
    # ground that cannot both be right. The design is still the conservative
    # one -- the steeper reading wins -- but the pilot was too soft to resolve
    # there, and running it again at what this recommends would resolve it.
    crossed = [
        after["window"]
        for before, after in zip(measured, measured[1:])
        if after["sampled_at"] <= before["sampled_at"]
    ]

    def steepest_over(lo: float, hi: float) -> float:
        if hi <= lo:
            return gradient_at(lo)
        return max(gradient_at(float(p)) for p in np.linspace(lo, hi, 17))

    start = min(w.centre for w in ordered)
    finish = max(w.centre for w in ordered)
    positions = [start]
    x = start
    # The ceiling is generous; reaching it means the gradient asked for
    # windows so close together that the answer is a different coordinate,
    # not a finer grid.
    last_step = None
    while positions[-1] < finish - 1e-9 and len(positions) < 2000:
        step = coarsest
        # A step has to answer the steepest ground it crosses, not the slope
        # at the point it starts from -- and shortening it changes the ground
        # it crosses, so the two are settled together.
        for _ in range(4):
            # Behind as well as ahead. Overlap is a property of a pair, and
            # the window now being placed was itself sized by the ground it
            # sits on -- so coming down off a barrier, where the slope ahead
            # is gentle and the window behind is stiff and narrow, a step
            # sized only by what is in front leaves the pair sharing the
            # narrow one's width.
            behind = last_step if last_step is not None else step
            shorter = min(coarsest, 3.125 * gate_used * kT
                          / max(steepest_over(max(x - behind, start),
                                              x + 1.5 * step), 1e-9))
            if shorter >= step - 1e-12:
                break
            step = shorter
        # The spacing widens gradually rather than in one move. A window is
        # held for the nearer of its two neighbours, so one beside a much
        # finer stretch is held much harder than its far neighbour, comes out
        # much narrower, and the pair between them overlaps at the narrow
        # one's width. Growing the spacing by a quarter at a time keeps
        # neighbours comparable; it can still tighten as fast as the surface
        # steepens, since that direction is answered at once.
        if last_step is not None:
            step = min(step, 1.25 * last_step)
        last_step = step
        x += step
        positions.append(x)
    # The last step overshoots the end of the coordinate. Everything is then
    # drawn in a little so the final window lands on it: every spacing
    # shrinks, and a grid that overlaps at a given spacing still overlaps at
    # a smaller one. Leaving the overshoot in instead, or appending the end
    # as one more window, puts a sliver of a window at the far end.
    walked = positions[-1] - start
    if walked > 0:
        squeeze = (finish - start) / walked
        positions = [start + (p - start) * squeeze for p in positions]

    def hold_them(places: list[float]
                  ) -> tuple[list[float], list[dict[str, float]]]:
        """How hard each window in a grid has to be held, and what it would do.

        The constant comes from the spacing the window actually got rather
        than from the one the walk asked for, so a grid that was drawn in --
        or split -- is still held hard enough to keep every window inside its
        share of it.
        """
        forces: list[float] = []
        predicted: list[dict[str, float]] = []
        for index, place in enumerate(places):
            neighbours = [abs(places[index + offset] - place)
                          for offset in (-1, 1)
                          if 0 <= index + offset < len(places)]
            # The same definition the drift gate uses, so the design is sized
            # against the test it will be judged by.
            allowed = 0.5 * min(neighbours) if neighbours else coarsest / 2.0
            gradient = steepest_over(max(place - allowed, start),
                                     min(place + allowed, finish))
            force = max(softest, gradient / (gate_used * allowed))
            # Rounded up rather than to nearest: a constant reported one step
            # below the one just computed is a window advertised as inside
            # its gate and held just outside it.
            forces.append(float(10 * math.ceil(force / 10.0)))
            predicted.append({
                "window": index,
                "centre": round(float(place), 4),
                "force_constant": forces[-1],
                "gradient_kjmol_per_unit": round(gradient, 1),
                "would_sit_at": round(place - gradient / forces[-1], 4),
                "gate": round(allowed, 4),
                "gate_it_would_use": round(gradient / forces[-1] / allowed, 3),
            })
        return forces, predicted

    forces, predicted = hold_them(positions)

    centres = [round(float(p), 4) for p in positions]
    for index in range(len(positions) - 1):
        predicted[index]["overlap_with_next"] = round(_ideal_overlap(
            centres[index], forces[index],
            centres[index + 1], forces[index + 1], kT), 4)

    shared = [p["overlap_with_next"] for p in predicted[:-1]]
    return {
        "measured": measured,
        "centres": centres,
        "force_constants": forces,
        "n_windows": len(centres),
        "covers": [round(start, 4), round(finish, 4)],
        # Where the evidence is. A window on a rising surface comes to rest
        # below its centre, so the readings stop short of the far end of the
        # coordinate and the stretch beyond them is held at the last slope
        # measured rather than at one of its own.
        "measured_over": [round(float(at.min()), 4), round(float(at.max()), 4)],
        # Which of the two readings the placing used, because they are not
        # equally good and a reader of the design should not have to work out
        # which one they are looking at.
        "gradient_from": "curve" if curve is not None else "windows",
        "crossed": crossed,
        "gate_used": gate_used,
        "predicted": predicted,
        "worst_predicted_overlap": round(min(shared), 4) if shared else None,
        "was": {"n_windows": len(ordered),
                "spacing": round(max(spacings), 4) if spacings else None,
                "force_constants": sorted({w.force_constant for w in ordered})},
    }


def as_a_config_block(design: dict[str, Any], width: int = 66) -> str:
    """The design as the `centres` and `force_constant` a study would carry."""
    import textwrap

    def listed(values, fmt):
        body = ", ".join(fmt.format(v) for v in values)
        return "\n".join("      " + line
                         for line in textwrap.wrap(body, width))

    return (
        "    centres: [\n"
        + listed(design["centres"], "{:.4f}") + "\n"
        + "    ]\n"
        + "    force_constant: [\n"
        + listed(design["force_constants"], "{:.0f}") + "\n"
        + "    ]\n"
    )


def _what_would_hold_it(force_constant: float, away_by: float,
                        allowed: float,
                        temperature_K: float = 300.0) -> dict[str, float]:
    """How stiff this window needed to be, and how close its neighbours.

    A window comes to rest where the restraint's pull matches the free
    energy's, so a window that stopped `away_by` from its centre is losing to
    a gradient of about ``k * away_by`` there. That is a measurement, not a
    guess: it is the only thing in an umbrella study that reports the slope
    of the surface directly.

    The constant is then sized against the test the window actually failed.
    A window is flagged for sampling further from its centre than `allowed`
    -- half the distance to its nearest neighbour, because beyond that it is
    sampling where another window was supposed to be -- so the constant that
    would have held it is ``k * away_by / allowed``, the one whose pull
    balances the same gradient at the edge of the gate rather than beyond it.

    The first version of this sized against two sigma instead, which is a
    different and looser test wherever windows sit closer together than four
    sigma. On a study whose windows were 0.06 nm apart at 3000 kJ/mol/nm^2 it
    returned 1584 -- *softer* than the constant that had just failed, printed
    under advice to hold the windows harder. Sizing against the gate gives
    13033 on the study that went on to run at 13000 and hold every window
    inside 0.3 sigma, so the number it returns is the one that worked.

    The spacing matters as much and is easier to forget. Sigma falls as
    ``sqrt(kT/k)``, so a stiffer window is a narrower one: raising the
    constant without closing the gaps trades a study that refuses for drift
    for a study that refuses for a gap the stiffening opened. Two and a half
    sigma at the new constant leaves neighbours sharing about a fifth of
    their area.

    Both numbers are upper bounds where the surface steepens inward, because
    the gradient is measured where the window came to rest rather than at its
    centre, and a window that slid inward slid towards the steeper part.
    """
    kT = KB_KJ * float(temperature_K)
    gradient = float(force_constant) * float(away_by)
    # `away_by > allowed` is what being in this list means, so this is always
    # stiffer than the constant that failed. Guarded anyway: advice to hold a
    # window harder must never carry a smaller number than the one in use.
    needed = max(float(force_constant), gradient / float(allowed))
    return {
        "gradient_kjmol_per_unit": gradient,
        "force_constant_that_would_hold_it": needed,
        "spacing_it_would_need": 2.5 * math.sqrt(kT / needed),
    }


def windows_with_too_little_sampling(
    samples: dict[int, np.ndarray], plan: "UmbrellaPlan"
) -> list[dict[str, Any]]:
    """Windows whose histograms are too sparse to mean anything.

    An overlap is the area two histograms share. From tens of points a
    histogram is mostly noise, so a run short enough to be a smoke test
    produces overlaps -- and gaps -- that are arithmetic rather than
    evidence. A free energy stitched from them would carry that noise as
    structure and look exactly like a result.
    """
    thin = [
        {"window": window.index, "samples": int(len(samples[window.index]))}
        for window in plan.windows
        if window.index in samples
        and len(samples[window.index]) < plan.minimum_samples
    ]
    return thin


#: Collective variables that come back to where they started. A window study
#: on one of these has no ends: the arc between the last centre and the first
#: is as real as any other, and leaving it bare is a gap rather than a
#: boundary.
#: Coordinates that wrap. A torsion does: -pi and +pi are the same
#: arrangement, so a window may straddle the join and the profile must meet
#: itself. A bond *angle* does not -- PLUMED's ANGLE has domain [0, pi], and
#: treating it as a full turn built surface grids over negative angles no
#: geometry can occupy, took barriers as maxima across that fabricated half,
#: and advised tiling windows onto it. `displacement()` was unaffected, since
#: it is a no-op for values already inside [0, pi], so the bias and the
#: histogramming were right and only the advice and the reported extent were
#: wrong.
PERIODIC_VARIABLES = frozenset({"torsion"})

#: Coordinates that are a distance between two centres, whose distribution
#: carries the room in a shell, 4 pi r^2. Not a distance under a funnel's
#: cylinder, where the room no longer grows with r; umbrella windows run
#: under a cone, whose cap's room still goes as r^2.
SHELL_COORDINATES = frozenset({"ligand_distance", "distance"})

#: The least a peak must stand above the curve's lowest point on each side
#: to be a barrier, where its error does not ask for more: about kT at room
#: temperature, more than a plateau's bin-to-bin noise, less than any
#: barrier worth naming.
BARRIER_PROMINENCE_KJMOL = 2.5



def warn_if_a_circle_is_left_open(plan: "UmbrellaPlan") -> str | None:
    """Say when a periodic coordinate has been tiled only part of the way.

    A real study placed nine windows from -30 to 165 degrees of a torsion and
    read as though it had measured a barrier. It had measured one of the two
    barriers between its minima; the other, through the 195 degrees nobody
    put a window on, was simply absent -- and the free energy grid spanned
    the whole circle regardless, because the coordinate goes there whether or
    not a window is holding it.
    """
    variable = getattr(plan, "collective_variable", None)
    if variable not in PERIODIC_VARIABLES or len(plan.windows) < 2:
        return None
    centres = sorted(w.centre for w in plan.windows)
    covered = centres[-1] - centres[0]
    gap = 2.0 * np.pi - covered
    if turn_is_tiled(centres[0], centres[-1], len(centres), centres):
        return None
    return (
        f"The windows cover {np.degrees(covered):.0f} degrees of a "
        f"{variable}, leaving {np.degrees(gap):.0f} degrees with no window "
        "on it. A periodic coordinate has no ends, so that arc is a gap and "
        "not a boundary: the free energy across it is not sampled, and the "
        "barrier between the minima either side of it is unknown. Tile the "
        "full turn, or read the result as the one path it covers.")


def turn_is_tiled(lowest: float, highest: float, count: int,
                  centres: "list[float] | None" = None) -> bool:
    """Whether ``count`` windows from ``lowest`` to ``highest`` (radians)
    close a full turn: the widest arc between neighbouring centres, the way
    round included, is no more than one and a half of their mean spacing.
    The windows decide it, not where their samples happened to reach.
    ``centres``, where given, are the windows' own; an arc listed across
    +-pi (centres at 150 and -150 degrees and nothing between -150 and 150)
    then reads as the arc it is, where the lowest and highest alone said it
    closed the turn."""
    if count < 2:
        return False
    if centres is not None and len(centres) >= 2:
        ordered = np.sort(np.remainder(np.asarray(centres, dtype=float) + np.pi,
                                       2.0 * np.pi) - np.pi)
        gaps = np.diff(np.concatenate([ordered, [ordered[0] + 2.0 * np.pi]]))
        return bool(np.max(gaps) <= 1.5 * (2.0 * np.pi / len(ordered)))
    covered = float(highest) - float(lowest)
    gap = 2.0 * np.pi - covered
    if gap <= 0:
        return True
    return gap <= 1.5 * covered / (count - 1)


def among_the_windows(coordinate: Any, centres: "list[float]", *, periodic: bool) -> np.ndarray:
    """Which bins lie between the outermost windows' centres; all of a turn
    the windows tile, and of an arc the way round that holds the windows.

    Beyond them a bin is read from one window's tail, and the bin at the end
    of the grid holds the extreme sample by construction, so it reads low."""
    x = np.asarray(coordinate, dtype=float)
    if not periodic:
        return (x >= min(centres)) & (x <= max(centres))
    if turn_is_tiled(min(centres), max(centres), len(centres), centres):
        return np.ones(x.shape, dtype=bool)
    turn = 2.0 * np.pi
    ordered = np.sort(np.remainder(np.asarray(centres, dtype=float), turn))
    gaps = np.diff(np.concatenate([ordered, [ordered[0] + turn]]))
    # The arc begins where the widest gap ends.
    widest = int(np.argmax(gaps))
    begins = ordered[(widest + 1) % len(ordered)]
    return np.remainder(x - begins, turn) <= turn - gaps[widest]


def closure_gap(coordinate: Any, energy: Any) -> float | None:
    """How far a periodic profile misses meeting itself, in kJ/mol.

    The two ends of a full turn are the same place, so their free energies
    must be equal. They are computed from different windows by a chain of
    joins, and nothing in the arithmetic forces them to agree -- which makes
    the difference between them a measurement rather than a defect: it is
    what the study's own statistics are worth.

    Not forced to zero. A constraint would make the number vanish and take
    the information with it. On a well-sampled synthetic profile this comes
    out at zero on its own; on a real study of 0.2 ns windows it came out at
    2 kJ/mol, which is the honest size of that study's uncertainty.
    """
    coordinate = np.asarray(coordinate, dtype=float)
    energy = np.asarray([np.nan if v is None else float(v) for v in energy],
                        dtype=float)
    finite = np.isfinite(energy)
    if finite.sum() < 2:
        return None

    where, values = coordinate[finite], energy[finite]
    # Only when the profile spans the turn: two ends a long way short of
    # meeting are not failing to close, they are simply not a circle.
    span = float(where[-1] - where[0])
    if span < 2.0 * np.pi - (where[1] - where[0]) * 2.0:
        return None
    return abs(float(values[-1] - values[0]))


#: Resamples needed, holding a free energy in both bins, before a rise's
#: error is read off their spread rather than off the two bins' errors.
BARRIER_RESAMPLES_NEEDED = 20

#: The chance, over the whole curve, that its noise alone gives a barrier.
#: One peak at a time it was the chance per peak, and the highest of sixty
#: noisy bins read above the lowest stood clear of twice its own error on
#: every one of twenty flat turns at 90 frames a window.
BARRIER_FALSE_RATE = 0.05


def _sidak_multiplier(pairs: int, rate: float = BARRIER_FALSE_RATE) -> float:
    """How many errors a rise must clear when any of ``pairs`` rises could
    have been the one chosen, each judged on its own: the normal quantile
    at Sidak's per-rise chance, 1 - (1 - rate)^(1 / pairs)."""
    from statistics import NormalDist

    each = 1.0 - (1.0 - rate) ** (1.0 / max(1, int(pairs)))
    return float(NormalDist().inv_cdf(1.0 - each))


def describe_pmf(coordinate: Any, energy: Any,
                 covered: tuple[float, float] | None = None,
                 *, periodic: bool = False,
                 errors: Any = None,
                 closed: bool | None = None,
                 resamples: Any = None,
                 unit: str | None = None,
                 among: Any = None) -> dict[str, Any]:
    """The numbers a reader wants from a curve, computed once, here.

    Reading these by hand is how the curve gets misread. The grid spans
    wherever the coordinate went; the windows covered a part of it, and the
    rest comes back as gaps. Taking a minimum across the whole grid picks a
    reference in a region no window visited -- a real study looked to have a
    164 kJ/mol barrier that way, against 11 measured where the windows
    actually were.

    **A barrier is a peak**, a bin higher than its neighbours that stands
    above the curve's lowest point on each side by at least
    :data:`BARRIER_PROMINENCE_KJMOL` and by twice the error of that rise
    (``errors``, the bins' standard errors, where the study measured them).
    Not the curve's highest point: along a distance that is the wall at the
    first window, which moves with where the window was put (22.2 kJ/mol on
    a well 20 deep, 23.4 with the windows begun 0.05 nm closer); nor a bin a
    few samples reached, whose spike a soft window leaves in a plain well.
    The highest point is still given (``highest_kjmol``), and whether it is
    an end of the curve. At the 200 samples a window must hold by default
    (``minimum_samples``) a plateau's spike still passes, because the lowest
    of many noisy bins sits below the plateau: in 2 to 4 studies in a
    hundred under stiff windows (1000 kJ/mol/nm^2), 18 to 43 under soft
    ones (200 to 300), and 0 and 2 to 4 at 500 samples. A real hump lower
    than 2.5 kJ/mol is reported or not by its noise.

    **On a full turn the ends are neighbours** (``closed``): windows tiled
    round a circle stop at their outermost centres, short of meeting, and a
    barrier at +-pi between them was lost when the turn was judged on the
    slice they covered. The caller says whether the turn is closed, from
    the windows (:func:`turn_is_tiled`) and a curve with no bin unsampled:
    judged from where the samples reached, a partial arc whose outer tails
    wrapped read as a full turn, and its minimum moved into the arc no
    window held. Left out, the turn is closed only where the slice covered
    (or the whole curve, with nothing covered named) spans it. Bins at -pi
    and at +pi, both given, are one place and are read as one bin, their
    mean; a turn's grid from :func:`compute_pmf` has its seam on the edge
    between its first and last bins instead.

    **The peaks are judged as a family.** The barrier quoted is the
    highest of the curve's peaks, so its noise is that of the largest rise
    the noise makes anywhere on the curve, not that of one rise. Each rise
    must clear its own error times a multiplier set so that a curve with no
    barrier quotes one about :data:`BARRIER_FALSE_RATE` of the time: the
    95th percentile, over the bootstrap's resampled curves (``resamples``,
    the rows `compute_pmf` saves as ``resample_curves_kjmol``), of the
    largest of every rise's departure from the curve's own over that rise's
    error (the max statistic). A rise's error is its spread over the
    resamples where at least :data:`BARRIER_RESAMPLES_NEEDED` hold both
    bins, which no zero moves; else the two bins' standard errors together,
    with Sidak's multiplier over every pair of bins; else none, and the
    2.5 kJ/mol margin is the whole test. ``barrier_judged_by`` says how
    the barrier quoted (or the highest peak refused) was judged,
    ``barrier_multiplier`` the multiplier, and ``barrier_error_kjmol`` the
    error of the barrier as reported, its rise above the lowest point.

    **A peak within its error is refused, not flagged**, since a number in
    ``barrier_kjmol`` is quoted and a flag beside it is not. It is named in
    ``within_error`` with its rise, that rise's error and what it needed;
    where no barrier is left ``barrier_refused`` says why, and where a
    refused peak is the curve's highest point ``highest_kjmol`` is null
    and ``highest_withheld`` says why, so its height is not quoted as a
    barrier either. Where a higher peak was refused and a lower one stands,
    ``barrier_note`` says so. ``unit`` is the coordinate's, for the
    positions in those sentences. ``among`` marks the bins of an arc of a
    turn that lie among the windows.
    """
    coordinate = np.asarray(coordinate, dtype=float)
    energy = np.asarray([np.nan if v is None else float(v) for v in energy],
                        dtype=float)
    try:
        error = np.asarray([np.nan if v is None else float(v)
                            for v in (errors if errors is not None else [])],
                           dtype=float)
    except TypeError:
        error = np.asarray([], dtype=float)
    if error.shape != energy.shape:
        error = np.full(energy.shape, np.nan)
    try:
        rows = np.asarray(
            [[np.nan if v is None else float(v) for v in row]
             for row in (resamples if resamples is not None else [])],
            dtype=float)
    except (TypeError, ValueError):
        rows = np.empty((0, energy.size))
    if rows.ndim != 2 or rows.shape[1] != energy.size:
        rows = np.empty((0, energy.size))
    empty = {"barrier_kjmol": None, "barrier_at": None, "covered": None,
             "minima": [], "highest_kjmol": None, "highest_at": None,
             "highest_is_an_end": None, "barrier_error_kjmol": None,
             "barrier_judged_by": None, "within_error": []}
    if coordinate.size == 0 or not np.any(np.isfinite(energy)):
        return empty

    finite = np.isfinite(energy)
    if not periodic:
        closed = False
    elif closed is None:
        judged = finite.copy()
        if covered is not None:
            judged &= (coordinate >= covered[0]) & (coordinate <= covered[1])
        closed = bool(judged.sum() > 2
                      and closure_gap(coordinate[judged], energy[judged]) is not None)
    else:
        closed = bool(closed) and bool(finite.all()) and finite.sum() > 2
    inside = finite.copy()
    if among is not None and periodic and not closed and np.shape(among) == energy.shape:
        # Of an arc, the way round that holds the windows (`among_the_windows`),
        # read along itself: across the seam at 180 degrees, the lowest and the
        # highest centre named the rest of the turn, and a barrier no window
        # held was quoted.
        held = np.asarray(among, dtype=bool)
        if held[0] and held[-1] and not held.all():
            begins = int(np.flatnonzero(~held)[-1]) + 1
            coordinate, energy, error, finite, held = (
                np.roll(one, -begins) for one in (coordinate, energy, error, finite, held))
            rows = np.roll(rows, -begins, axis=1)
        inside = finite & held
    elif covered is not None and not closed:
        inside &= (coordinate >= covered[0]) & (coordinate <= covered[1])
    if not np.any(inside):
        return empty

    where, values, spread = coordinate[inside], energy[inside], error[inside]
    resampled = rows[:, inside]
    # -pi and +pi, both on the grid, are one place: the mean of the two is
    # its free energy, and the bins beside each end are its neighbours. Read
    # as two, the place had itself for a neighbour, and a peak or a well
    # there was judged against its own copy.
    if closed and where.size > 3:
        step = float(np.median(np.diff(where)))
        if float(where[-1] - where[0]) >= 2.0 * np.pi - 0.5 * step:
            values = np.append(0.5 * (values[0] + values[-1]), values[1:-1])
            spread = np.append(np.nanmean(spread[[0, -1]])
                               if np.isfinite(spread[[0, -1]]).any() else np.nan,
                               spread[1:-1])
            resampled = np.column_stack([0.5 * (resampled[:, 0] + resampled[:, -1]),
                                     resampled[:, 1:-1]])
            where = where[:-1]
    values = values - float(np.min(values))
    top = int(np.argmax(values))
    n = values.size

    def neighbours(i: int) -> "tuple[float, float] | None":
        if 0 < i < n - 1:
            return values[i - 1], values[i + 1]
        if closed and n > 2:
            return values[(i - 1) % n], values[(i + 1) % n]
        return None

    # A minimum is a bin lower than both its neighbours. Endpoints are left
    # out where the profile does not stop there but the windows do; on a
    # closed turn they have neighbours, and the trans well of a torsion
    # sits at its ends.
    minima = [
        {"coordinate": float(where[i]), "free_energy_kjmol": float(values[i])}
        for i in range(n)
        if neighbours(i) is not None
        and values[i] < neighbours(i)[0] and values[i] <= neighbours(i)[1]
        # A flat bottom of two bins counts once; on an open curve, as before,
        # it is a bin lower than both its neighbours.
        and (closed or values[i] < neighbours(i)[1])
    ]

    # Every rise's error from the resamples, and the max statistic: for
    # each resample, the largest departure of any rise from the curve's own
    # over that rise's error. Under the bootstrap a resample stands to the
    # curve as the curve to the truth, so on a curve with no barrier the
    # curve's own largest rise over its error falls below this statistic's
    # 95th percentile 95 times in 100.
    pair_error = np.full((n, n), np.nan)
    pair_count = np.zeros((n, n), dtype=int)
    multiplier = None
    if len(resampled) >= BARRIER_RESAMPLES_NEEDED:
        largest = np.full(len(resampled), -np.inf)
        for i in range(n):
            rise = resampled[:, [i]] - resampled
            held = np.isfinite(rise)
            count = held.sum(axis=0)
            safe = np.where(held, rise, 0.0)
            with np.errstate(invalid="ignore", divide="ignore"):
                mean = safe.sum(axis=0) / count
                spread_i = np.sqrt(np.where(held, (rise - mean) ** 2, 0.0)
                                   .sum(axis=0) / (count - 1))
            usable = (count >= BARRIER_RESAMPLES_NEEDED) & (spread_i > 0)
            usable[i] = False
            pair_count[i] = count
            pair_error[i] = np.where(usable, spread_i, np.nan)
            if usable.any():
                departure = (rise[:, usable] - (values[i] - values[usable])) \
                    / spread_i[usable]
                departure = np.where(np.isfinite(departure), departure, -np.inf)
                largest = np.maximum(largest, departure.max(axis=1))
        reached = largest[np.isfinite(largest)]
        if reached.size >= BARRIER_RESAMPLES_NEEDED:
            multiplier = float(np.quantile(reached, 1.0 - BARRIER_FALSE_RATE,
                                           method="higher"))
    fallback = _sidak_multiplier(n * (n - 1))

    def rise_error(i: int, side: int) -> "tuple[float, str | None, float]":
        """The error of ``values[i] - values[side]``, what it was read from,
        and the multiplier it is judged by: the resamples' spread of that
        difference with the max statistic's multiplier, where enough hold
        both bins (it carries no zero's noise, which every bin's error
        does); else the two bins' errors together, with Sidak's; else none.
        An error not computed counts as none, not as the other's."""
        if multiplier is not None and np.isfinite(pair_error[i, side]):
            return (float(pair_error[i, side]),
                    f"the rise's spread over {int(pair_count[i, side])} "
                    "resamples", multiplier)
        if np.isfinite(spread[i]) or np.isfinite(spread[side]):
            return (float(np.hypot(np.nan_to_num(spread[i]),
                                   np.nan_to_num(spread[side]))),
                    "the two bins' standard errors", fallback)
        return 0.0, None, 0.0

    def judged(i: int) -> dict[str, Any]:
        """Peak ``i`` against the lowest point on each side (on a closed turn
        the lowest point anywhere), as it fares on the side it stands least
        above: its rise there, that rise's error, and what it needed, the
        fixed margin or the multiplier times the error, whichever is more."""
        if closed:
            sides = [int(np.argmin(values))]
        else:
            sides = [int(np.argmin(values[:i])),
                     i + 1 + int(np.argmin(values[i + 1:]))]
        worst: dict[str, Any] | None = None
        for side in sides:
            rise = float(values[i] - values[side])
            noise, source, times = rise_error(i, side)
            needed = max(BARRIER_PROMINENCE_KJMOL, times * noise)
            if worst is None or rise - needed < worst["rise_kjmol"] - worst["needed_kjmol"]:
                worst = {"at": float(where[i]), "rise_kjmol": rise,
                         "error_kjmol": noise if source else None,
                         "needed_kjmol": needed, "error_from": source,
                         "multiplier": times if source else None}
        assert worst is not None
        return worst

    candidates = {i: judged(i) for i in range(n)
                  if neighbours(i) is not None
                  and values[i] > neighbours(i)[0] and values[i] >= neighbours(i)[1]}
    peaks = [i for i, got in candidates.items()
             if got["rise_kjmol"] >= got["needed_kjmol"]]
    # Cleared the margin and not its error: said, so a hump the noise can
    # make is seen and not quoted. Below the margin a bump is a plateau's
    # bin-to-bin scatter and is not listed.
    refused_at = [i for i, got in candidates.items()
                  if BARRIER_PROMINENCE_KJMOL <= got["rise_kjmol"] < got["needed_kjmol"]]
    within = sorted((candidates[i] for i in refused_at),
                    key=lambda got: -got["rise_kjmol"])
    barrier = max(peaks, key=lambda i: values[i]) if peaks else None
    barrier_error = None
    if barrier is not None:
        noise, source, _ = rise_error(barrier, int(np.argmin(values)))
        barrier_error = noise if source else None
    place = f" {unit}" if unit else ""

    # How the barrier quoted was judged, or the highest peak refused; with
    # neither, what a peak would have been judged by.
    shown = (candidates[barrier] if barrier is not None
             else within[0] if within else None)
    source = shown["error_from"] if shown is not None else (
        "the rise's spread over the resamples" if multiplier is not None
        else "the two bins' standard errors" if np.isfinite(spread).any()
        else None)
    times = shown["multiplier"] if shown is not None else (
        multiplier if multiplier is not None
        else fallback if np.isfinite(spread).any() else None)
    if source is None or times is None:
        judged_by = (f"{BARRIER_PROMINENCE_KJMOL} kJ/mol alone: no error was "
                     "computed for the curve")
    elif source.startswith("the rise's spread"):
        judged_by = (f"{times:.2f} times its rise's error, from {source}: the "
                     "95th percentile over the bootstrap's resampled curves of "
                     "the largest rise the noise makes anywhere on the curve, "
                     f"over its error; and at least {BARRIER_PROMINENCE_KJMOL} kJ/mol")
    else:
        judged_by = (f"{times:.2f} times its rise's error, from {source}, "
                     f"Sidak's multiplier over the curve's {n * (n - 1)} "
                     f"rises; and at least {BARRIER_PROMINENCE_KJMOL} kJ/mol")
    withheld = top in refused_at
    said: dict[str, Any] = {
        "barrier_kjmol": None if barrier is None else float(values[barrier]),
        "barrier_at": None if barrier is None else float(where[barrier]),
        "barrier_error_kjmol": barrier_error,
        "barrier_judged_by": judged_by,
        "barrier_multiplier": times if source is not None else None,
        "within_error": within,
        "highest_kjmol": None if withheld else float(values[top]),
        "highest_at": None if withheld else float(where[top]),
        "highest_is_an_end": bool(not closed and top in (0, n - 1)),
        # An arc across the seam ends past 180 degrees.
        "covered": ([float(where[0]), float(where[-1]) + 2.0 * np.pi]
                    if periodic and not closed and where[-1] < where[0]
                    else [float(where.min()), float(where.max())]),
        "minima": sorted(minima, key=lambda m: m["free_energy_kjmol"]),
        # Only where the coordinate is a circle. `closure_gap` decides "is
        # this a closed turn?" from the span alone -- span >= 2*pi - 2*delta
        # -- with no reference to whether the coordinate can close. A ligand
        # unbinding along a distance in nm spanning more than 6.28 satisfies
        # that arithmetic, and got a `closure_gap_kjmol` documented as "how
        # far a periodic profile misses meeting itself" and as saying "what
        # the study's own statistics are worth": a fabricated uncertainty
        # equal to the well depth of a coordinate with two ends.
        "closure_gap_kjmol": (closure_gap(coordinate, energy)
                              if periodic else None),
    }
    if withheld:
        said["highest_withheld"] = (
            f"The highest point, {values[top]:.1f} kJ/mol at "
            f"{where[top]:.3g}{place}, is a peak refused as a barrier (see "
            "`within_error`), so its height is not given here either.")
    if barrier is None and within:
        first = within[0]
        said["barrier_refused"] = (
            f"The peak that rises most, by {first['rise_kjmol']:.1f} kJ/mol at "
            f"{first['at']:.3g}{place}, stands less than "
            f"{first['multiplier']:.2f} times its error "
            f"({first['error_kjmol']:.1f} kJ/mol) above the lowest point "
            "beside it, so it is not called a barrier: the sampling's noise "
            "alone makes a peak that size somewhere on a curve this long. "
            "Sampling longer in the windows there narrows the error.")
    elif barrier is not None and any(values[i] > values[barrier] for i in refused_at):
        higher = max(refused_at, key=lambda i: values[i])
        said["barrier_note"] = (
            f"A higher peak, {values[higher]:.1f} kJ/mol at "
            f"{where[higher]:.3g}{place}, was refused as within its error (see "
            "`within_error`); the barrier given is the highest that stands.")
    return said


def resamples_on_the_curve(rows: Any, free_energy: Any, mean_force: Any) -> Any:
    """The bootstrap's resampled curves of A(r) moved onto W(r), each by the
    same W - A as the curve, bin by bin (2kT ln r and W's zero), so a
    resample departs from W as it departs from A. ``rows`` as they are
    where there is no W."""
    if rows is None or mean_force is None:
        return rows
    a = np.asarray([np.nan if v is None else float(v) for v in free_energy], dtype=float)
    w = np.asarray([np.nan if v is None else float(v) for v in mean_force], dtype=float)
    try:
        moved = np.asarray([[np.nan if v is None else float(v) for v in row]
                            for row in rows], dtype=float)
    except (TypeError, ValueError):
        return None
    if moved.ndim != 2 or moved.shape[1] != a.size:
        return None
    return moved + (w - a)[None, :]


def the_barrier_in_a_line(record: Any) -> str | None:
    """The barrier a `pmf.json` gives, or that it was refused and why, in
    one line, for the console and the comparison report; None where the
    record has no curve described."""
    if not isinstance(record, dict) or record.get("refused"):
        return None
    summary = record.get("summary")
    if not isinstance(summary, dict) or "barrier_kjmol" not in summary:
        return None
    variable = (record.get("plan") or {}).get("collective_variable")
    unit = "nm" if variable in SHELL_COORDINATES else variable_unit(variable)
    place = f" {unit}" if unit else ""
    curve = ("W(r)" if summary.get("read_off") == "potential_of_mean_force_kjmol"
             else "the free energy")
    barrier = summary.get("barrier_kjmol")
    if isinstance(barrier, (int, float)) and not isinstance(barrier, bool):
        error = summary.get("barrier_error_kjmol")
        spread = (f" +/- {error:.1f}" if isinstance(error, (int, float))
                  and not isinstance(error, bool) else "")
        said = (f"{barrier:.1f}{spread} kJ/mol at {summary.get('barrier_at'):.3g}"
                f"{place}, on {curve}")
        if not spread:
            said += (f" (no error computed; judged by the "
                     f"{BARRIER_PROMINENCE_KJMOL} kJ/mol margin alone)")
        elif summary.get("barrier_zero"):
            # No direction claimed: the curve's zero puts a barrier high and
            # a bin's width puts a narrow one low (a 20 kJ/mol escape
            # barrier came out 19.43 +/- 0.15), each by about its error or
            # more.
            said += (", its error from sampling only (the zero and the bins' "
                     "width can each move it by about that much)")
        if summary.get("barrier_note"):
            said += "; a higher peak was refused as within its error"
        return said + "."
    refused = summary.get("barrier_refused")
    if refused:
        return "none given. " + str(refused).split(", so it is not called")[0] + "."
    return (f"none: no peak on {curve} stands {BARRIER_PROMINENCE_KJMOL} kJ/mol "
            "above its lowest point on each side.")


def displacement(values: Any, centre: float, periodic: bool) -> np.ndarray:
    """How far each value sits from a window's centre.

    On a straight coordinate that is a subtraction. On a circle it is not: a
    torsion sample at +170 degrees is ten degrees from a window held at -180,
    not three hundred and fifty, and charging it the restraint energy for
    three hundred and fifty is charging it 933 kJ/mol instead of 0.76. The
    weight that follows is wrong by a factor of 10^162, the window's free
    energy is pushed up, and every join after it inherits the error.

    A real study found this: twelve windows tiling a full turn returned a
    monotonic ramp of 180 kJ/mol with no minimum in it, while every check
    passed -- twelve runs, no unsampled bins, every overlap above the
    threshold. The nine-window study before it covered only part of the turn,
    kept its windows away from the wrap, and looked entirely reasonable.
    """
    difference = np.asarray(values, dtype=float) - float(centre)
    if not periodic:
        return difference
    # Onto (-pi, pi]: the shorter way round is the real distance.
    return np.remainder(difference + np.pi, 2.0 * np.pi) - np.pi


#: How still the window free energies must be before WHAM is done, in
#: kJ/mol. Reached in a few hundred iterations for overlapping windows and
#: not reached at all for disjoint stiff ones, which is why what the loop
#: finished at is reported rather than assumed.
WHAM_TOLERANCE_KJMOL = 1e-6

#: How many self-consistent passes the recombination may take before it
#: gives up. Direct WHAM iteration converges linearly, and how many passes
#: that needs grows with the number of windows and the range they span: a
#: thirty-six window study of a ligand leaving a pocket reaches 1e-4 in 1640
#: passes, 1e-5 in 3238, and the 1e-6 above in 4838.
#:
#: This was 2000, which stopped that study at a residual of about 1e-3 and
#: recorded `converged: false` on a free energy whose remaining movement was
#: five ten-thousandths of a kT. The whole solve takes under a second, so the
#: ceiling was buying nothing and costing the one field that says whether the
#: answer is finished. It is now high enough that reaching it means the
#: iteration is not converging rather than that it ran out of room.
WHAM_MAX_ITERATIONS = 100_000


#: Said in the record beside a PMF's band and beside a barrier read off it.
#: The figure is from `validation.pmf_coverage` on known profiles (a median
#: over the bins between the window centres, 0.68); see docs/validation.md.
#: It was 0.8 (0.81) with blocks of 2g and no widening: the offset is the
#: same, and the error it is read in is wider.
THE_CURVE_SITS_HIGH = (
    "The curve is zeroed at its lowest bin, which noise puts low, so the "
    "curve sits about 0.7 of its error high.")

#: Said in the record beside a barrier. The curve's zero puts a barrier
#: high and a bin's width puts a narrow one low: a 20 kJ/mol escape
#: barrier came out 19.43 to 19.87, each +/- 0.15 to 0.23, so no direction
#: is claimed. `validation.pmf_coverage` reads the curve, not barriers.
A_BARRIER_CLAIMS_NO_DIRECTION = (
    "The curve is zeroed at its lowest bin, which noise puts low, so the "
    "curve sits about 0.7 of its error high; a barrier read off it also "
    "carries the bins' width, which puts a narrow one low, so no direction "
    "is claimed for a barrier: its error is from sampling only, and the "
    "zero and the bins' width can each move it by about that much.")


def _split_off_the_derived(
    record: dict[str, Any],
) -> "tuple[dict[str, Any], dict[str, Any]]":
    """Separate the appended number from the curve it travelled with.

    `also` rides along as one extra element of the statistic's array so that
    one set of resamples serves both. Here the two go back to being what they
    are: a curve with an error bar per bin, and a single number with one.
    """
    curve: dict[str, Any] = {}
    one: dict[str, Any] = {}
    for key, value in record.items():
        if isinstance(value, list) and value:
            curve[key] = value[:-1]
            one[key] = value[-1]
        else:
            curve[key] = value
            one[key] = value
    # A statistic that could not be computed on the real data has no interval
    # worth reporting, however well the resamples behaved.
    if one.get("value") is None or (isinstance(one.get("value"), float)
                                    and math.isnan(one["value"])):
        return curve, {"value": None, "note": (
            "The quantity could not be computed from this curve, so the "
            "resamples have nothing to put an interval around.")}
    return curve, one


#: Points per bin at which a window's bias is evaluated before its Boltzmann
#: factor is averaged over the bin. Midpoints, so the bin's edges are not
#: counted twice; eight keeps the average within a thousandth of a kT for a
#: bin as wide as a window's own spread.
BIAS_POINTS_PER_BIN = 8

#: How many finer bins WHAM solves on for each bin it reports.
WHAM_SUBDIVISIONS = 8


def _bias_over_each_bin(windows: "list[Window]", edges: np.ndarray,
                        kT: float, periodic: bool) -> np.ndarray:
    """Each window's bias in each bin, as WHAM needs it: ``-kT ln`` of the
    bin's average of ``exp(-U / kT)``, not ``U`` at the bin's centre.

    The counts a window puts in a bin are its unbiased density times
    ``exp(-U / kT)`` integrated over the bin. Taking ``U`` at the centre
    instead is right only where the bias barely changes across a bin, and a
    stiff window's changes by several kT across one beyond its centre: with
    unlimited sampling the outer bins came out a quarter to half a kJ/mol
    low. Averaged over the bin, the error goes where the unbiased density is
    flat within the bin, which the finer grid WHAM solves on makes so.
    """
    count = BIAS_POINTS_PER_BIN
    fractions = (np.arange(count) + 0.5) / count
    widths = np.diff(edges)
    points = edges[:-1, None] + widths[:, None] * fractions[None, :]
    rows = []
    for window in windows:
        reduced = (0.5 * window.force_constant
                   * displacement(points, window.centre, periodic) ** 2 / kT)
        least = reduced.min(axis=1)
        rows.append(kT * (least - np.log(
            np.mean(np.exp(-(reduced - least[:, None])), axis=1))))
    return np.array(rows)


def _the_curves_named(radial: bool, temperature_K: float) -> dict[str, str]:
    """Each curve `pmf.json` saves, what it is and what reads it."""
    if not radial:
        return {"free_energy_kjmol": (
            "The free energy along the coordinate, -kT ln P(x), in kJ/mol, "
            "zero at its lowest bin between the outermost windows' centres; "
            "plotted, and the barrier and minima are read off it.")}
    kt = KB_KJ * temperature_K
    return {
        "free_energy_kjmol": (
            "A(r) = -kT ln P(r), the free energy of the distance's "
            "distribution, in kJ/mol against r in nm, zero at its lowest bin "
            "between the outermost windows' centres; "
            "the room in a shell, 4 pi r^2, is in it. The binding free energy "
            "and the next study's design read this one."),
        "potential_of_mean_force_kjmol": (
            f"W(r) = A(r) + 2kT ln r, kT = {kt:.4f} kJ/mol at "
            f"{temperature_K:g} K, in kJ/mol, zero at its lowest bin between "
            "the outermost windows' centres; flat "
            "where the two centres no longer interact. Plotted, and the "
            "barrier and minima are read off it."),
    }


def compute_pmf(
    samples: dict[int, np.ndarray],
    plan: UmbrellaPlan,
    *,
    temperature_K: float = 300.0,
    bins: int = 60,
    minimum_overlap: float | None = None,
    bootstrap_resamples: int = DEFAULT_RESAMPLES,
    bootstrap_seed: int = 0,
    also: "Callable[[list[float], list[Any]], float | None] | None" = None,
    _edges: np.ndarray | None = None,
    _resampling: bool = False,
) -> dict[str, Any]:
    """A potential of mean force, or a refusal saying why not.

    ``samples`` maps a window's index to the collective-variable values it
    sampled, after equilibration has been discarded.

    The overlap between neighbours is checked first. Where a pair does not
    share ground, the free energy on one side cannot be placed relative to the
    other, and a curve drawn through the gap is interpolation presented as a
    measurement.

    ``also`` is one number read off the curve -- a binding free energy, a
    barrier height -- given as a function of ``(coordinate, free_energy)``. It
    is evaluated on every resample beside the curve itself, so it comes back
    with an interval from the same draws. That is the only affordable way to
    put an error bar on it: each resample already costs a WHAM solve, and a
    second bootstrap would double the analysis to measure something the first
    pass had the material for. The result is under ``derived`` in the payload.
    """
    # The plan carries it, so a study's own threshold applies wherever the
    # recombination happens rather than only where somebody remembered to
    # pass it.
    if minimum_overlap is None:
        minimum_overlap = plan.minimum_overlap

    ordered = [w for w in plan.windows if w.index in samples]
    if len(ordered) < 2:
        raise StudyError(
            "A potential of mean force needs at least two windows with "
            f"sampling in them; {len(ordered)} were given."
        , code="simulation.windows.too_few")

    gaps = []
    overlaps = []
    for left, right in zip(ordered, ordered[1:]):
        shared = overlap_between(samples[left.index], samples[right.index])
        overlaps.append({
            "between": [left.index, right.index],
            "centres": [left.centre, right.centre],
            "overlap": shared,
        })
        if shared < minimum_overlap:
            gaps.append((left, right, shared))

    drifted = windows_that_drifted(samples, plan, temperature_K)
    thin = windows_with_too_little_sampling(samples, plan)

    if thin:
        # Said before the gap and before the drift, because both are read off
        # histograms that this run did not fill. A refusal naming a specific
        # pair would be a precise claim resting on tens of points.
        fewest = min(t["samples"] for t in thin)
        reason = (
            f"{len(thin)} of {len(ordered)} windows recorded fewer than "
            f"{plan.minimum_samples} values after equilibration was discarded "
            f"-- the thinnest has {fewest}. An overlap is the area two "
            "histograms share, and a histogram from tens of points is mostly "
            "noise, so the overlaps below are arithmetic rather than "
            "evidence. A free energy stitched from them would carry that "
            "noise as structure and look exactly like a result.\n\n"
        )
        if drifted:
            where = "; ".join(
                f"window {d['window']} was held at {d['centre']:g} and "
                f"sampled around {d['sampled_at']:.3g}"
                for d in drifted
            )
            reason += (
                f"{len(drifted)} of them are also not at their centres: "
                f"{where}. A run this short explains that on its own -- a "
                "restraint needs time to pull a system to where it is held -- "
                "so whether the windows are too softly held cannot be told "
                "apart from a run that ended before they arrived. Sample for "
                "longer first, and read this again.\n\n"
            )
        reason += (
            f"`minimum_samples` ({plan.minimum_samples}) is a judgement about "
            "how much evidence a histogram needs, and a study that wants a "
            "smoke test to reach the recombination can lower it."
        )
        return {
            "pmf": None,
            # Carried on a refusal as well. A reader asking how big the study
            # was should not have to find that out from somewhere else
            # because it did not produce a curve.
            "n_windows": len(ordered),
            "overlaps": overlaps,
            "drifted": drifted,
            "thin": thin,
            "refused": reason,
        }

    if gaps:
        described = "; ".join(
            f"windows {a.index} and {b.index} (at {a.centre:g} and "
            f"{b.centre:g}) share {s:.1%}"
            for a, b, s in gaps
        )
        reason = (
            "Adjacent windows do not overlap, so no free energy can be "
            f"computed across the gap: {described}. Recombination "
            "stitches histograms together, and where two neighbours never "
            "visit the same value there is nothing to stitch -- a curve "
            "continued across the gap would be interpolation presented as a "
            "result.\n\n"
        )
        if drifted:
            # The windows are not where they were told to be, so the gap is
            # a symptom. Saying "use a softer force constant" here would make
            # it worse, which is what the generic advice would have said.
            where = "; ".join(
                f"window {d['window']} was held at {d['centre']:g} and "
                f"sampled around {d['sampled_at']:.3g}"
                for d in drifted
            )
            reason += (
                f"{len(drifted)} of {len(ordered)} windows did not sample "
                f"where they were held: {where}. That is the gap's cause "
                "rather than a shortage of windows -- a restraint that has "
                "lost its window leaves the ground between them unvisited "
                "however many more are added.\n\n"
                "Windows started from one structure are strained at the far "
                "end of the range and relax back towards the bound state, so "
                "the first thing to check is where each window began: seed "
                "them from a steered run near their own centres. Where they "
                "did begin there and still slid, the surface is steeper than "
                "the restraint, and each window's displacement says how much:\n\n"
                + _how_hard_they_needed_holding(drifted)
            )
        else:
            reason += (
                f"Each pair must share at least {minimum_overlap:.0%} "
                "(`minimum_overlap`). More windows between them, or a softer "
                "force constant so each wanders further, will close a gap. "
                "Sampling for longer will not."
            )
        return {
            "pmf": None,
            # Carried on a refusal as well. A reader asking how big the study
            # was should not have to find that out from somewhere else
            # because it did not produce a curve.
            "n_windows": len(ordered),
            "overlaps": overlaps,
            "drifted": drifted,
            "thin": thin,
            "refused": reason,
        }

    # WHAM, iterated to self-consistency. MBAR is better where it is
    # available, and this needs no dependency for the common case.
    #
    # `WHAM_TOLERANCE_KJMOL` and the iteration ceiling are module constants so
    # a study that wants to know can read what it was held to.
    kT = KB_KJ * float(temperature_K)
    # A torsion is a circle, and the distance to a window's centre has to be
    # measured the short way round. See `displacement`.
    periodic = getattr(plan, "collective_variable", None) in PERIODIC_VARIABLES
    everything = np.concatenate([samples[w.index] for w in ordered])
    # `_edges` pins the grid when a bootstrap resample is recombined, so the
    # bin-by-bin spread measures what the free energy did rather than where
    # the bins moved.
    #
    # Along a distance between centres the grid stops at the outermost
    # window's centre, or where the data stop if that is sooner. Beyond it
    # only that window's tail reaches, in a handful of counts, and those are
    # the bins the binding free energy reads its bulk reference from: with
    # them in, exact data were refused two times in three. Restricting the
    # histogram is exact for WHAM, each window's count then being its count
    # inside the range. The inner end stays where the data begin, so a
    # first window placed at the well, or inside the wall the ligand cannot
    # enter, keeps the side of the well it reached and leaves no empty bins
    # before the first sample.
    shell = getattr(plan, "collective_variable", None) in SHELL_COORDINATES
    if _edges is not None:
        edges = np.asarray(_edges, dtype=float)
    else:
        lowest, highest = float(everything.min()), float(everything.max())
        if shell:
            highest = min(highest, max(w.centre for w in ordered))
            if highest <= lowest:
                highest = float(everything.max())
        # A turn the windows tile is the whole circle, -pi to pi, whatever
        # the samples reached: its first and last bins then meet at the
        # seam, on the edge between them, and are as wide as the rest. From
        # the samples' own extremes the two ends stopped short of +-pi by
        # however far each went, the seam fell inside neither bin and the
        # gap across it was wider than a bin.
        if periodic and turn_is_tiled(min(w.centre for w in ordered),
                                      max(w.centre for w in ordered),
                                      len(ordered), [w.centre for w in ordered]):
            lowest, highest = -np.pi, np.pi
        edges = np.linspace(lowest, highest, bins + 1)
    centres = 0.5 * (edges[:-1] + edges[1:])

    # Solved on a grid WHAM_SUBDIVISIONS times finer than the one reported,
    # and summed back onto it. A bin's probability is what the curve
    # reports, and solving for it on the bin itself treats the density as
    # flat across the bin; a well narrower than a bin (a 20 kJ/mol well at
    # 300 K is about 0.025 nm across, the default bin 0.03 nm) is not, and
    # the curve came out up to half a kJ/mol off and a binding free energy
    # 0.37 kJ/mol off with unlimited sampling. On the finer grid both fall
    # to a few hundredths. Each pass costs a few times more; the Boltzmann
    # factors are taken once, outside the loop, to keep that small.
    fine = np.concatenate(
        [np.linspace(a, b, WHAM_SUBDIVISIONS + 1)[:-1]
         for a, b in zip(edges[:-1], edges[1:])] + [edges[-1:]])

    counts = np.array([np.histogram(samples[w.index], bins=fine)[0]
                       for w in ordered], dtype=float)
    n_per_window = counts.sum(axis=1)
    bias = _bias_over_each_bin(ordered, fine, kT, periodic)

    free_energies = np.zeros(len(ordered))
    # What the loop finished at, so the caller can be told. It used to run to
    # 2000 and stop with no `else`, no flag and no field in the returned
    # dict: nine stiff windows finished at 4.2e-05 against a 1e-06 tolerance
    # and the PMF was reported as though it had equilibrated. A number produced by
    # an iteration that ran out is not the same number as one that converged,
    # and nothing said which this was.
    residual = float("inf")
    converged = False
    passes = 0
    boltzmann = np.exp(-bias / kT)
    counted = counts.sum(axis=0)
    for _ in range(WHAM_MAX_ITERATIONS):
        passes += 1
        denominator = (n_per_window * np.exp(free_energies / kT)) @ boltzmann
        with np.errstate(divide="ignore", invalid="ignore"):
            probability = counted / denominator
        probability = np.nan_to_num(probability)
        updated = -kT * np.log(np.clip(boltzmann @ probability, 1e-300, None))
        updated -= updated[0]
        residual = float(np.max(np.abs(updated - free_energies)))
        free_energies = updated
        if residual < WHAM_TOLERANCE_KJMOL:
            converged = True
            break

    # Back onto the reported bins: each one's probability is the sum of its
    # finer bins'.
    probability = probability.reshape(-1, WHAM_SUBDIVISIONS).sum(axis=1)

    # The floor belongs in the iteration, where log(0) would poison the
    # self-consistency loop, and not in what comes out of it. Carried through,
    # a bin nobody sampled left with -kT*log(1e-300) -- 1724 kJ/mol at 300 K,
    # some seven hundred times RT -- sitting in the array between neighbours
    # of eleven and thirteen, indistinguishable from a measurement. Anyone
    # plotting it saw spikes a hundred times the real barrier; anyone taking a
    # minimum or fitting a curve got a number out of a clip.
    sampled = probability > 0
    with np.errstate(divide="ignore"):
        pmf = np.where(sampled, -kT * np.log(np.clip(probability, 1e-300, None)),
                       np.nan)
    if not sampled.any():
        raise StudyError(
            "No window contributed a single sample, so there is no free "
            "energy to report. Check that the windows ran and that the "
            "coordinate they biased is the one being histogrammed."
        , code="simulation.windows.no_sampling")
    # The bin the curve reads 0 at, which each bootstrap resample is set to
    # zero at too (below): the lowest among the windows. Taken over the whole
    # grid it was sometimes the end bin, which the one extreme sample put low,
    # and the whole curve stood up to 15 kJ/mol too high.
    among = among_the_windows(centres, [w.centre for w in ordered], periodic=periodic)
    zeroed = pmf if not np.isfinite(pmf[among]).any() else np.where(among, pmf, np.nan)
    anchor = int(np.nanargmin(zeroed))
    pmf -= pmf[anchor]

    # Along a distance between two centres the curve above is the free
    # energy of the distance's distribution, in which the room in a shell,
    # 4 pi r^2, is still present: in bulk it falls as -2kT ln r with nothing
    # interacting. The binding integral wants it in that form. A reader
    # wants the potential of mean force, W(r) = A(r) + 2kT ln r, flat once
    # the two no longer interact, and a depth or barrier read off A instead
    # moves with the range the windows spanned by 2kT ln(r2 / r1).
    #
    # W is zero at its lowest bin between the outermost windows' centres.
    # Beyond them a bin is read from one window's tail, and the bin at the
    # end of the grid holds the extreme sample by construction, so it reads
    # low: a free particle's W, zeroed there, sat 2.7 kJ/mol above a dip at
    # the inner end that read as a contact well.
    mean_force = None
    if shell and bool(np.all(centres > 0.0)):
        mean_force = pmf + 2.0 * kT * np.log(centres)
        if np.any(np.isfinite(mean_force[among])):
            mean_force -= np.nanmin(mean_force[among])
        elif np.any(np.isfinite(mean_force)):
            mean_force -= np.nanmin(mean_force)

    # `null` rather than a number: the coordinate exists and the free energy
    # there is unknown, which JSON says exactly and every plotting library
    # understands. A sentinel would be read as data by anything that did not
    # know to look for it.
    free_energy = [None if np.isnan(value) else float(value) for value in pmf]
    unsampled = int(np.count_nonzero(~sampled))
    if unsampled and not _resampling:
        logger.info(
            "%d of %d bins hold no samples and are reported as unknown rather "
            "than given a value. Windows further apart than their restraints "
            "are wide leave gaps like these; the overlaps above say whether "
            "the sampled parts still join up.",
            unsampled, len(pmf),
        )

    # The range the windows actually covered, stated rather than left to be
    # worked out from the overlaps. Without it a reader takes a minimum over
    # the whole grid, which on a periodic coordinate reaches round into an
    # arc no window was placed on.
    window_centres = [w.centre for w in ordered]
    covered = (min(window_centres), max(window_centres))

    # Said on the way out even though the gates let this through. `drifted`
    # and `thin` used to appear only in a refusal, so a study that passed
    # reported nothing about whether its windows sat where they were put --
    # and windows can drift together. Three windows at 0.897, 0.952 and 1.007
    # all came to rest near 0.83 in a real study: they overlapped each other
    # beautifully, and a free energy built from them would have been a
    # confident measurement of a stretch of coordinate none of them was asked
    # to sample, with `covered` naming the centres rather than where the
    # sampling went.
    # Once, from the study -- not once per bootstrap resample. The error bar
    # recombines the study a couple of hundred times over resampled data, and
    # each of those runs found the same windows off their centres and said
    # so: a real 36-window campaign finished by printing this paragraph about
    # two hundred times, with the count flickering between four and six as
    # the marginal windows fell either side of the gate in each resample. The
    # finding is the one from the data, which is computed and reported here.
    if drifted and not _resampling:
        logger.warning(
            "%d of %d windows sampled away from their centres, and the "
            "overlaps still passed -- windows that drift together keep "
            "sharing histograms. `covered` below is where the windows were "
            "placed; %s went somewhere else. `drifted` in the record says "
            "how far each one went and what force constant would have held "
            "it.",
            len(drifted), len(ordered),
            ", ".join(f"window {d['window']}" for d in drifted),
        )

    # An error bar on the curve, from resampling each window's own samples in
    # contiguous blocks. Without it the PMF was a line with no width, and a
    # binding free energy taken from it was quoted to four figures with
    # nothing saying how many of them the sampling supports.
    #
    # `minimum_overlap=0.0` inside the loop deliberately: the overlap gate is
    # a statement about the real data and has been applied above. A resample
    # dipping below it has discovered nothing about the study, and refusing
    # there would abort the error bar rather than report it.
    uncertainty = None
    derived = None
    if bootstrap_resamples:
        # Resamples with nothing in the curve's lowest bin, counted for the
        # record.
        unzeroed = [0]
        # Every curve the statistic is called on, the real one first
        # (`block_bootstrap` calls it once on the data, then once per
        # resample), and what `also` gave on each. The binding free energy's
        # bulk check reads the tail's departures off these, since a per-bin
        # error holds the zero's noise, which cancels in a departure.
        curves: list[np.ndarray] = []
        extras: list[float] = []

        def _curve(drawn: dict[int, np.ndarray]) -> np.ndarray:
            inner = compute_pmf(
                drawn, plan, temperature_K=temperature_K, bins=bins,
                minimum_overlap=0.0, bootstrap_resamples=0, _edges=edges,
                _resampling=True)
            values = np.array(
                [np.nan if v is None else v
                 for v in inner["pmf"]["free_energy_kjmol"]], dtype=float)
            # Each resample comes back zeroed at its own lowest bin, and noise
            # puts that bin low, so every resample sat above the curve and the
            # band's middle a further half an error above it (on known
            # profiles, `validation.pmf_coverage`). Set to zero at the
            # curve's own lowest bin instead, the band is of the curve as it
            # is reported. A resample with nothing in that bin cannot be put
            # on the curve's zero and is left out of the band (NaN).
            if np.isnan(values[anchor]):
                unzeroed[0] += 1
            values = values - values[anchor]
            curves.append(values)
            if also is None:
                return values
            # Carried as one more element of the same array, because
            # `block_bootstrap` treats an array element-wise and this costs
            # nothing beyond the WHAM solve already done for the curve. Split
            # off again below. It reads the resample as it came, since what
            # it reads (a binding free energy, a barrier) is a difference
            # along the curve and does not move with the zero.
            try:
                extra = also(inner["pmf"]["coordinate"],
                             inner["pmf"]["free_energy_kjmol"])
            except (ValueError, ZeroDivisionError, KeyError, TypeError):
                extra = None
            extras.append(np.nan if extra is None else float(extra))
            return np.append(values, extras[-1])

        uncertainty = block_bootstrap(
            {w.index: samples[w.index] for w in ordered}, _curve,
            resamples=int(bootstrap_resamples), seed=bootstrap_seed,
        ).as_dict()
        if also is not None:
            uncertainty, derived = _split_off_the_derived(uncertainty)
            # Only resamples that gave a number make the interval, so they
            # are counted apart from those that did not.
            given = np.isfinite(np.asarray(extras[1:], dtype=float))
            derived["resamples_with_a_number"] = int(given.sum())
            derived["resamples_without_a_number"] = int((~given).sum())
        # One row per resample, the real curve left out; None where a
        # resample had nothing in a bin, as the curve itself writes one.
        # Widened about their mean by the factor the error was
        # (`uncertainty.spread_factor`), so a rise judged against the rows
        # is judged against the spread the error says.
        rows = np.asarray(curves[1:], dtype=float).reshape(len(curves) - 1, -1)
        widen = float(uncertainty.get("spread_factor") or 1.0)
        if widen != 1.0 and rows.size:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                middle = np.nanmean(rows, axis=0)
            rows = middle + widen * (rows - middle)
        uncertainty["resample_curves_kjmol"] = [
            [float(v) if np.isfinite(v) else None for v in row]
            for row in rows]
        if uncertainty["note"]:
            logger.info("Free-energy uncertainty: %s", uncertainty["note"])
        # Where the band is zero wide, and what the curve's own zero does.
        # The offset is said, not corrected.
        uncertainty["zeroed_at"] = float(centres[anchor])
        uncertainty["resamples_left_out"] = int(unzeroed[0])
        uncertainty["zero"] = THE_CURVE_SITS_HIGH

    # Barriers and minima are read off W(r) along a distance between centres
    # and off the free energy elsewhere. Off A(r) a radial curve's highest
    # point is the wall at the first window and its depths move with the
    # range the windows spanned, by 2kT ln(r2 / r1). The rises on W are
    # judged against W's resamples, A's rows moved onto W as the curve was:
    # judged against A's rows, every departure carried 2kT ln(r_i / r_j),
    # the family's multiplier came out at 11 to 48 in place of about 4, and
    # a real 5 kJ/mol escape barrier was refused as noise.
    summary = describe_pmf(
        centres, free_energy if mean_force is None else mean_force,
        covered, periodic=periodic,
        errors=None if uncertainty is None else uncertainty.get("standard_error"),
        resamples=(None if uncertainty is None else resamples_on_the_curve(
            uncertainty.get("resample_curves_kjmol"), free_energy, mean_force)),
        closed=periodic and turn_is_tiled(covered[0], covered[1], len(ordered),
                                          [w.centre for w in ordered]),
        unit="nm" if shell else variable_unit(getattr(plan, "collective_variable", None)),
        among=among)
    summary["read_off"] = ("potential_of_mean_force_kjmol" if mean_force is not None
                           else "free_energy_kjmol")
    # Which curve the resamples judging the rises were moved onto.
    summary["resamples_on"] = summary["read_off"]
    if uncertainty is not None and summary.get("barrier_kjmol") is not None:
        summary["barrier_zero"] = A_BARRIER_CLAIMS_NO_DIRECTION

    return {
        "pmf": {"coordinate": centres.tolist(), "free_energy_kjmol": free_energy,
                # Of `free_energy_kjmol`; W(r) differs from it by a known
                # function of r and a constant, not in its noise.
                "uncertainty": uncertainty,
                # W(r), along a distance between centres; None elsewhere.
                "potential_of_mean_force_kjmol": (
                    None if mean_force is None else
                    [None if np.isnan(v) else float(v) for v in mean_force]),
                "form": ("distribution" if mean_force is not None
                         else "coordinate"),
                # What each curve is and who reads it, said in the record so
                # a reader of the file does not take one for the other.
                "curves": _the_curves_named(mean_force is not None,
                                            float(temperature_K))},
        # The spread of whatever `also` measured, from the same resamples.
        "derived": derived,
        "covered": [float(covered[0]), float(covered[1])],
        # Read off W(r) where there is one, so a depth or barrier does not
        # carry the shell's entropy.
        "summary": summary,
        "unsampled_bins": unsampled,
        "overlaps": overlaps,
        # Both carried whether or not they refused anything. A reader asking
        # "did this study's windows do what they were told" should not have to
        # infer it from the absence of a refusal.
        "drifted": drifted,
        "thin": thin,
        "refused": None,
        "temperature_K": float(temperature_K),
        "n_windows": len(ordered),
        # Stated rather than implied. A caller reading `pmf` has no other way
        # to tell an answer that equilibrated from one that ran out of iterations.
        "converged": converged,
        "final_residual_kjmol": None if residual == float("inf") else residual,
        "wham_tolerance_kjmol": WHAM_TOLERANCE_KJMOL,
        "wham_subdivisions": WHAM_SUBDIVISIONS,
        # How many of each window's values are in the curve: after the
        # discard, and inside its range (a distance's stops at the outermost
        # centre).
        "values_per_window": {str(w.index): int(n) for w, n in zip(ordered, n_per_window)},
        # How hard it was, not only whether it finished. A study needing tens
        # of thousands of passes is saying something about its conditioning
        # that a bare `converged: true` hides.
        "wham_iterations": int(passes),
    }
