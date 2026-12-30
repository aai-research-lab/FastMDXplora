"""c(t) steps at each hill, and a frame has the value for the hills before it."""

from __future__ import annotations

import math

import numpy as np
import pytest

from fastmdxplora.analysis.reweighted_averages import (
    KB_KJ_PER_MOL_K, before_deposition, c_of_t, weights_for_run)
from fastmdxplora.simulation.metad_surface import Hills

RT = KB_KJ_PER_MOL_K * 300.0


def _hills(n: int, dims: int, sigma: float = 0.35) -> Hills:
    rng = np.random.default_rng(3)
    centre = rng.normal(0.0, 0.7, (n, dims))
    # Heights as HILLS holds them, falling as the landscape fills.
    height = 1.2 * 10 / 9 * np.exp(-np.arange(n) / 80.0)
    return Hills(1.0 + np.arange(n), centre[:, 0] if dims == 1 else centre,
                 np.full((n, dims) if dims > 1 else n, sigma), height, 10.0)


def _by_hand(hills: Hills, laid: int, periodic: bool, points: int) -> float:
    """The ratio of the two integrals, over a grid of its own."""
    centre = np.asarray(hills.centre).reshape(len(hills.time_ps), -1)
    sigma = np.asarray(hills.sigma).reshape(centre.shape)
    ends = [(-np.pi, np.pi) if periodic else (c.min() - 3 * s.max(), c.max() + 3 * s.max())
            for c, s in zip(centre.T, sigma.T)]
    axes = [low + (np.arange(points) + 0.5) * (high - low) / points for low, high in ends]
    at = np.column_stack([a.ravel() for a in np.meshgrid(*axes, indexing="ij")])
    bias = np.zeros(len(at))
    for one in range(laid):
        away = at - centre[one]
        if periodic:
            away = (away + np.pi) % (2 * np.pi) - np.pi
        bias += hills.height[one] * np.exp(-0.5 * np.sum((away / sigma[one]) ** 2, axis=1))
    # HILLS holds each height times g/(g-1); the bias is that times (g-1)/g.
    bias *= 0.9
    return RT * math.log(np.exp(bias * (10 / 9) / RT).sum() / np.exp(bias / 9 / RT).sum())


@pytest.mark.parametrize("dims, periodic", [(1, True), (1, False), (2, True), (2, False)])
def test_each_frame_has_the_offset_of_the_hills_before_it(dims, periodic) -> None:
    n = 600 if dims == 1 else 260
    hills = _hills(n, dims)
    # Just after a hill, half way to the next, and at the one that is not yet felt.
    laid = np.array([1, 3, 7, 40, 41, 150, n - 1])
    for later in (0.01, 0.5, 1.0):
        times = np.concatenate([laid + later, np.linspace(0.0, n, 2 * n)])
        got = c_of_t(hills, times, 300.0,
                     periodic=periodic if dims == 1 else (periodic,) * dims)[:len(laid)]
        want = [_by_hand(hills, k, periodic, 900 if dims == 1 else 90) for k in laid]
        assert got == pytest.approx(want, abs=0.01), later


def test_between_two_hills_the_offset_stays(dims=1) -> None:
    hills = _hills(600, dims)
    times = np.linspace(0.0, 600.0, 6001)
    got = c_of_t(hills, times, 300.0, periodic=True)
    before = np.searchsorted(hills.time_ps, times - 1e-6, side="left")
    for count in (0, 1, 2, 50, 599):
        assert np.ptp(got[before == count]) == 0.0
    assert got[before == 0][0] == 0.0
    # The first hill alone moves it, and at once.
    assert got[before == 1][0] > 0.05


def test_the_grid_sees_hills_narrower_than_its_spacing() -> None:
    """320 points over a circle are 0.02 apart, and 40 to a side 0.16."""
    narrow = _hills(200, 1, sigma=0.01)
    got = c_of_t(narrow, np.array([200.5]), 300.0, periodic=True)
    assert got[0] == pytest.approx(_by_hand(narrow, 200, True, 6000), abs=1e-3)
    narrow = _hills(200, 2, sigma=0.1)
    got = c_of_t(narrow, np.array([200.5]), 300.0, periodic=(True, True))
    assert got[0] == pytest.approx(_by_hand(narrow, 200, True, 250), abs=1e-3)


def test_a_frame_is_put_before_its_own_hill_whatever_its_clock_rounds_to() -> None:
    """The trajectory's times are in single precision, PLUMED's are not."""
    laid = 0.2 * np.arange(1, 200_001)
    hills = Hills(laid, np.zeros(laid.size), np.full(laid.size, 0.3), np.ones(laid.size), 10.0)
    exact = laid[499::500]
    moved = before_deposition(hills, exact.astype(np.float32))
    assert np.array_equal(np.searchsorted(laid, moved, side="right"),
                          np.arange(499, laid.size, 500))
    # Between two hills a frame is left where it is.
    between = exact[:20] + 0.1
    assert np.array_equal(before_deposition(hills, between), between)
    # Nor 50 steps after a hill at 800 ns, though the clock is coarse there.
    late = 0.2 * np.arange(4_000_000, 4_001_000)
    hills_late = Hills(late, np.zeros(late.size), np.full(late.size, 0.3), np.ones(late.size), 10.0)
    after = (late[::50] + 0.1).astype(np.float32)
    assert np.array_equal(before_deposition(hills_late, after), after.astype(float))
    at = before_deposition(hills_late, late[::50].astype(np.float32))
    assert np.array_equal(np.searchsorted(late, at, side="right"), np.arange(0, late.size, 50))
    # One hill alone, and the frame saved with it.
    one = Hills(laid[:1], np.zeros(1), np.full(1, 0.3), np.ones(1), 10.0)
    assert before_deposition(one, laid[:1])[0] < laid[0]


def test_frames_without_times_are_not_weighted(tmp_path) -> None:
    run = tmp_path / "simulation"
    run.mkdir()
    (run / "HILLS").write_text(
        "#! FIELDS time cv sigma_cv height biasf\n"
        + "".join(f"{t}.0 0.1 0.3 1.2 10\n" for t in range(1, 6)))
    (run / "COLVAR").write_text(
        "#! FIELDS time cv metad.bias\n"
        + "".join(f"{t}.0 0.1 0.0\n" for t in range(1, 6)))
    weights, said = weights_for_run(tmp_path / "analysis", np.full(5, np.nan))
    assert weights is None and "no times" in said["reason"]


def test_it_is_plumed_s_own_offset(tmp_path) -> None:
    """METAD prints its c(t) as ``rct``, worked out after each hill."""
    mm = pytest.importorskip("openmm")
    plumed = pytest.importorskip("openmmplumed")
    from fastmdxplora.simulation.metad_surface import read_hills

    system = mm.System()
    for _ in range(4):
        system.addParticle(12.0)
    bonds, angles, turn = (mm.HarmonicBondForce(), mm.HarmonicAngleForce(),
                           mm.PeriodicTorsionForce())
    for i in range(3):
        bonds.addBond(i, i + 1, 0.15, 2e5)
    for i in range(2):
        angles.addAngle(i, i + 1, i + 2, 1.95, 400.0)
    turn.addTorsion(0, 1, 2, 3, 3, 0.0, 6.0)
    for force in (bonds, angles, turn):
        system.addForce(force)
    system.addForce(plumed.PlumedForce(
        "cv: TORSION ATOMS=1,2,3,4\n"
        f"m: METAD ARG=cv PACE=100 HEIGHT=1.2 BIASFACTOR=10 TEMP=300 SIGMA=0.3 "
        f"FILE={tmp_path}/HILLS GRID_MIN=-pi GRID_MAX=pi GRID_BIN=720 "
        f"CALC_RCT RCT_USTRIDE=1\n"
        f"PRINT ARG=cv,m.rct STRIDE=37 FILE={tmp_path}/COLVAR\n"
        "FLUSH STRIDE=100\n"))
    integrator = mm.LangevinMiddleIntegrator(300, 5, 0.002)
    integrator.setRandomNumberSeed(3)
    context = mm.Context(system, integrator, mm.Platform.getPlatformByName("Reference"))
    context.setPositions(np.array([[0, 0, 0], [.15, 0, 0], [.2, .14, 0], [.35, .14, .03]]))
    context.setVelocitiesToTemperature(300, 1)
    integrator.step(8000)
    del context, integrator
    rows = np.loadtxt(tmp_path / "COLVAR")
    # At a step that lays a hill PLUMED prints the bias before it and rct
    # after; a frame's weight takes both before.
    rows = rows[np.rint(rows[:, 0] / 0.002).astype(int) % 100 != 0]
    ours = c_of_t(read_hills(tmp_path / "HILLS"), rows[:, 0], 300.0, periodic=True)
    assert rows[-1, 2] > 5
    assert ours == pytest.approx(rows[:, 2], abs=1e-3)
