"""An umbrella curve reads 0 at its lowest bin among the windows. Over the whole
grid, the end bin, which holds the one extreme sample, was sometimes lowest, and
the curve stood whole up to 15 kJ/mol too high (2.6.1 too; not along a distance,
whose W(r) was zeroed among the windows already)."""

import logging

import matplotlib
import numpy as np
import pytest

from fastmdxplora.simulation.umbrella import (
    KB_KJ,
    UmbrellaPlan,
    Window,
    among_the_windows,
    compute_pmf,
)

KT = KB_KJ * 300.0
GRID = np.linspace(0.6, 2.4, 36001)
TRUE = 6.0 * np.cos(2 * np.pi * (GRID - 1.0) / 0.5) + 6.0
CENTRES = np.linspace(1.0, 2.0, 11)


def _plan(variable="radius_of_gyration", centres=CENTRES, force=2000.0):
    return UmbrellaPlan(
        windows=tuple(Window(index=i, centre=float(c), force_constant=force)
                      for i, c in enumerate(centres)),
        collective_variable=variable, equilibration_fraction=0.0, minimum_overlap=0.0,
        minimum_samples=10, cone=None, bootstrap_resamples=0)


def _curve(seed, truth=TRUE, **more):
    plan = _plan()
    rng = np.random.default_rng(seed)
    drawn = {}
    for window in plan.windows:
        weight = np.exp(-(truth + 0.5 * window.force_constant * (GRID - window.centre) ** 2) / KT)
        drawn[window.index] = rng.choice(GRID, size=2400, p=weight / weight.sum())
    logging.disable(logging.WARNING)
    try:
        return compute_pmf(drawn, plan, temperature_K=300.0,
                           **{"bootstrap_resamples": 0, **more})["pmf"]
    finally:
        logging.disable(logging.NOTSET)


def test_the_whole_curve_is_not_lifted_by_an_end_bin() -> None:
    off = []
    for seed in range(40):
        curve = _curve(seed)
        x = np.array(curve["coordinate"])
        f = np.array([np.nan if v is None else v for v in curve["free_energy_kjmol"]])
        inside = (x >= 1.0) & (x <= 2.0)
        assert np.nanmin(f[inside]) == 0.0
        off.append(np.nanmedian(f[inside] - np.interp(x[inside], GRID, TRUE)))
    assert max(np.abs(off)) < 1.0, off


def test_the_band_is_zeroed_at_the_same_bin() -> None:
    curve = _curve(3, truth=np.zeros_like(GRID), bootstrap_resamples=20)
    assert 1.0 <= curve["uncertainty"]["zeroed_at"] <= 2.0


@pytest.mark.parametrize("centres, inside, outside", [
    # A turn tiled whole, an arc, and an arc across the seam at 180 degrees.
    (np.radians(np.arange(-180, 180, 30)), [-179, 0, 179], []),
    (np.radians([-60, -30, 0, 30]), [-59, 29], [-61, 31, 179, -179]),
    (np.radians([150, 170, -170, -150]), [151, 179, -179, -151], [149, 0, -149])])
def test_an_arc_is_the_way_round_that_holds_the_windows(centres, inside, outside) -> None:
    def among(degrees):
        return among_the_windows(np.radians(degrees), list(centres), periodic=True)

    assert among(inside).all()
    assert not among(outside).any()


def _read(tmp_path, record):
    import json

    from fastmdxplora.analysis.pmf import PMF

    (tmp_path / "pmf.json").write_text(json.dumps(record), encoding="utf-8")
    analysis = PMF(output_dir=tmp_path / "analysis")
    return analysis, analysis.compute(None)


def _record(curve, variable, centres, **more):
    return {"pmf": {key: curve[key] for key in ("coordinate", "free_energy_kjmol")},
            "plan": {"collective_variable": variable}, "temperature_K": 300.0,
            "covered": [float(min(centres)), float(max(centres))], "n_windows": len(centres),
            "overlaps": [{"centres": [float(a), float(b)]}
                         for a, b in zip(centres[:-1], centres[1:])], **more}


def test_a_curve_recombined_by_an_earlier_version_is_read_with_the_same_zero(tmp_path) -> None:
    curve = _curve(3)
    lifted = [None if v is None else v + 15.06 for v in curve["free_energy_kjmol"]]
    _analysis, read = _read(tmp_path, _record({**curve, "free_energy_kjmol": lifted},
                                              "radius_of_gyration", CENTRES))
    expected = np.array([np.nan if v is None else v for v in curve["free_energy_kjmol"]])
    np.testing.assert_allclose(read["free_energy_kjmol"], expected, atol=1e-9)


@pytest.mark.parametrize("variable, centres, faint", [
    ("radius_of_gyration", CENTRES, True),
    ("torsion", np.radians(np.arange(-165, 180, 30)), False),
    ("torsion", np.radians([-120, -90, -60, -30, 0]), True)])
def test_what_lies_beyond_the_windows_is_plotted_faint(tmp_path, variable, centres, faint) -> None:
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    x = (np.linspace(0.8, 2.2, 60) if variable != "torsion"
         else np.linspace(-np.pi, np.pi, 60, endpoint=False))
    analysis, read = _read(tmp_path, _record(
        {"coordinate": list(x), "free_energy_kjmol": list(3 * np.sin(x))}, variable, centres))
    _figure, ax = plt.subplots()
    analysis.plot(read, ax)
    assert any("beyond the outermost" in str(line.get_label()) for line in ax.lines) is faint
    plt.close("all")


@pytest.mark.parametrize("shift", [0, 90, 170])
def test_an_arc_s_barrier_is_of_its_windows_wherever_it_lies(shift) -> None:
    """Windows over 120 degrees, with a barrier in their middle. Across the seam,
    an 11 kJ/mol barrier was quoted 70 degrees outside them."""
    from fastmdxplora.simulation.umbrella import describe_pmf

    centres = np.radians(np.arange(-60, 61, 15) + shift)
    centres = (centres + np.pi) % (2 * np.pi) - np.pi
    x = np.linspace(-np.pi, np.pi, 72, endpoint=False) + np.pi / 72
    from_middle = (x - np.radians(shift) + np.pi) % (2 * np.pi) - np.pi
    energy = 8 * np.exp(-(from_middle / 0.4) ** 2) + 20 * np.exp(
        -((np.abs(from_middle) - 2.5) / 0.4) ** 2)
    said = describe_pmf(x, energy, (float(centres.min()), float(centres.max())), periodic=True,
                        closed=False, among=among_the_windows(x, list(centres), periodic=True))
    off = (said["barrier_at"] - np.radians(shift) + np.pi) % (2 * np.pi) - np.pi
    assert abs(off) < 0.1 and said["barrier_kjmol"] == pytest.approx(8.0, abs=0.2)
