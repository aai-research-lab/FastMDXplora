"""The hills are summed with the kernel PLUMED laid them with.

PLUMED ends each hill where its exponent reaches 6.25 and, from version 2.8,
stretches it to reach zero there. The package summed whole Gaussians, which on
a run of 100,000 hills put its surface up to 0.28 kJ/mol from
`plumed sum_hills` within 20 kJ/mol of the minimum. Everything that evaluates
a hill is compared here with a direct evaluation, one hill and one point at a
time, that shares no code with the package.
"""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from fastmdxplora.analysis.reweight import bias_at_each_frame
from fastmdxplora.analysis.reweighted_averages import (
    c_of_t, deposited_heights, felt_bias)
from fastmdxplora.simulation.metad_surface import (
    Hills,
    bias_from_hills_nd,
    compute_surface,
    compute_surface_2d,
    cumulative_surfaces,
    cumulative_surfaces_nd,
    hill_kernel_record,
    read_hills,
    surface_from_hills,
    surface_from_hills_nd,
)

KERNELS = ("stretched-gaussian", "gaussian", None)
RT = 0.008314462618 * 300.0


def _one_hill(exponent: float, kernel: "str | None") -> float:
    if kernel is None:
        return math.exp(-exponent)
    if exponent >= 6.25:
        return 0.0
    if kernel == "gaussian":
        return math.exp(-exponent)
    end = math.exp(-6.25)
    return (math.exp(-exponent) - end) / (1.0 - end)


def _direct(hills, points, periodic, *, heights=None, laid=None) -> np.ndarray:
    """The bias, a hill and a point at a time, over the copies of the hill."""
    centres = np.reshape(hills.centre, (len(hills), -1))
    sigmas = np.reshape(hills.sigma, (len(hills), -1))
    heights = hills.height if heights is None else heights
    out = []
    for index, point in enumerate(np.reshape(points, (len(points), -1))):
        total = 0.0
        for k in range(len(hills) if laid is None else laid[index]):
            exponent = 0.0
            for x, centre, sigma, turns in zip(
                    point, centres[k], sigmas[k], periodic):
                away = min(abs(x - centre + 2.0 * math.pi * n)
                           for n in ((-1, 0, 1) if turns else (0,)))
                exponent += (away / sigma) ** 2 / 2.0
            total += heights[k] * _one_hill(exponent, hills.kernel)
        out.append(total)
    return np.array(out)


def _hills(kernel, n_dims=1, n=150, seed=3) -> Hills:
    """Hills over the whole turn, some at its very ends."""
    rng = np.random.default_rng(seed)
    centre = rng.uniform(-np.pi, np.pi, (n, n_dims))
    centre[:4] = [[3.1], [-3.1], [np.pi], [-np.pi]]
    sigma = rng.uniform(0.2, 0.4, (n, n_dims))
    return Hills(
        time_ps=np.arange(1.0, n + 1.0),
        centre=centre[:, 0] if n_dims == 1 else centre,
        sigma=sigma[:, 0] if n_dims == 1 else sigma,
        height=rng.uniform(0.2, 1.3, n), bias_factor=10.0, kernel=kernel)


def _write(path, centres, heights, *, kernel="stretched-gaussian", sigma=0.35):
    centres = np.reshape(centres, (len(heights), -1))
    names = ["cv"] if centres.shape[1] == 1 else ["cv1", "cv2"]
    lines = ["#! FIELDS time " + " ".join(names) + " "
             + " ".join(f"sigma_{name}" for name in names) + " height biasf",
             "#! SET multivariate false"]
    if kernel:
        lines.append(f"#! SET kerneltype {kernel}")
    lines += ["#! SET min_cv -pi", "#! SET max_cv pi"]
    lines += [
        " ".join(f"{v:.9f}" for v in (k + 1, *c, *([sigma] * len(names)), h, 10))
        for k, (c, h) in enumerate(zip(centres, heights))]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize("kernel", KERNELS)
@pytest.mark.parametrize("turns", [True, False])
class TestTheSurfaceIsTheDirectSum:
    def test_in_one_variable(self, kernel, turns) -> None:
        hills = _hills(kernel)
        grid = np.linspace(-np.pi, np.pi, 90)
        expected = -_direct(hills, grid, (turns,))
        got = surface_from_hills(hills, grid, periodic=turns)
        assert np.allclose(got, expected - expected.min(), atol=1e-10)

        for cut, surface in zip(*cumulative_surfaces(
                hills, grid, periodic=turns)):
            expected = -_direct(hills, grid, (turns,), laid=[cut] * 90)
            assert np.allclose(surface, expected - expected.min(), atol=1e-10)

    def test_in_two_variables(self, kernel, turns) -> None:
        """Periodic in the first, or in neither."""
        hills = _hills(kernel, n_dims=2)
        axes = (np.linspace(-np.pi, np.pi, 19), np.linspace(-3.0, 3.0, 17))
        points = np.array([(x, y) for x in axes[0] for y in axes[1]])
        wrap = (turns, False)
        expected = -_direct(hills, points, wrap).reshape(19, 17)
        got = surface_from_hills_nd(hills, axes, periodic=wrap)
        assert np.allclose(got, expected - expected.min(), atol=1e-10)

        cuts, surfaces = cumulative_surfaces_nd(hills, axes, periodic=wrap)
        expected = -_direct(
            hills, points, wrap, laid=[cuts[1]] * len(points)).reshape(19, 17)
        assert np.allclose(surfaces[1], expected - expected.min(), atol=1e-10)

    @pytest.mark.parametrize("n_dims", [1, 2])
    def test_and_so_is_what_each_frame_felt(self, kernel, turns, n_dims) -> None:
        hills = _hills(kernel, n_dims=n_dims)
        rng = np.random.default_rng(9)
        # More frames than the sum takes at once, in no order of time.
        times = rng.uniform(-3.0, 160.0, 300)
        values = rng.uniform(-np.pi, np.pi, (300, n_dims))
        heights = deposited_heights(hills)
        got = felt_bias(
            hills, heights, times=times,
            values=values[:, 0] if n_dims == 1 else values,
            periodic=turns if n_dims == 1 else (turns, turns))
        laid = [int(np.sum(hills.time_ps <= when)) for when in times]
        assert np.allclose(got, _direct(
            hills, values, (turns,) * n_dims, heights=heights, laid=laid),
            atol=1e-10)
        if n_dims == 1 and not turns:
            assert np.allclose(got, bias_at_each_frame(
                hills.time_ps, hills.centre, hills.sigma, heights, times,
                values[:, 0], kernel=kernel), atol=1e-12)


@pytest.mark.parametrize("kernel", KERNELS)
@pytest.mark.parametrize("n_dims", [1, 2])
def test_the_offset_is_integrated_over_the_same_hills(kernel, n_dims) -> None:
    hills = _hills(kernel, n_dims=n_dims, n=40)
    axis = np.linspace(-np.pi, np.pi, 320 if n_dims == 1 else 40)
    points = (axis if n_dims == 1
              else np.array([(x, y) for x in axis for y in axis]))
    # Two times, so the offset is computed at both and not interpolated; a
    # hill is not felt at the time it is laid.
    got = c_of_t(hills, np.array([20.5, 41.0]), 300.0,
                 periodic=True if n_dims == 1 else (True, True))
    for value, laid in zip(got, (20, 40)):
        bias = _direct(hills, points, (True,) * n_dims,
                       heights=deposited_heights(hills),
                       laid=[laid] * len(points))
        expected = RT * math.log(np.exp(bias * (10.0 / 9.0) / RT).sum()
                                 / np.exp(bias * (1.0 / 9.0) / RT).sum())
        assert value == pytest.approx(expected, abs=1e-9)


class TestTheCutoff:
    @pytest.mark.parametrize("kernel, inside", [
        ("stretched-gaussian", 0.0), ("gaussian", math.exp(-6.25))])
    def test_a_hill_ends_where_its_exponent_reaches_the_cutoff(
            self, kernel, inside) -> None:
        reach = math.sqrt(12.5)
        hills = Hills(np.zeros(1), np.zeros((1, 2)), np.ones((1, 2)),
                      np.ones(1), 1.0, kernel)
        # The exponent is the sum over both variables, so along the diagonal
        # the hill ends sooner in each than along either alone.
        points = np.array([[0.0, 0.0], [reach - 1e-6, 0.0], [reach + 1e-6, 0.0],
                           [2.5 - 1e-6, 2.5 - 1e-6], [2.5 + 1e-6, 2.5 + 1e-6]])
        got = bias_from_hills_nd(hills, points)
        assert got[0] == pytest.approx(1.0, abs=1e-15)
        assert got[[1, 3]] == pytest.approx([inside, inside], abs=1e-7)
        assert got[[2, 4]].tolist() == [0.0, 0.0]

    def test_a_hill_wider_than_the_turn_counts_once(self) -> None:
        """At its nearest copy, as PLUMED counts it."""
        hills = Hills(np.zeros(1), np.array([3.0]), np.array([2.0]),
                      np.ones(1), 1.0, "stretched-gaussian")
        got = felt_bias(hills, hills.height, times=np.ones(1),
                        values=np.array([-3.0]), periodic=True)
        assert got[0] == pytest.approx(_one_hill(
            ((2.0 * math.pi - 6.0) / 2.0) ** 2 / 2.0, "stretched-gaussian"))


class TestTheKernelIsReadFromTheHeader:
    @pytest.mark.parametrize("n_dims", [1, 2])
    @pytest.mark.parametrize("kernel", [*KERNELS, "triangular"])
    def test_it_is_what_the_file_names(self, tmp_path, kernel, n_dims) -> None:
        hills = read_hills(_write(
            tmp_path / "HILLS", np.zeros((3, n_dims)), np.ones(3),
            kernel=kernel))
        assert hills.kernel == kernel
        assert hills.n_dims == n_dims

    def test_a_file_with_no_header_names_none(self, tmp_path) -> None:
        path = tmp_path / "HILLS"
        path.write_text("1.0 0.1 0.35 1.2 10\n2.0 0.2 0.35 1.1 10\n",
                        encoding="utf-8")
        assert read_hills(path).kernel is None

    def test_a_restarted_run_writes_its_header_again(self, tmp_path) -> None:
        first = _write(tmp_path / "a", np.zeros(3), np.ones(3)).read_text()
        older = _write(tmp_path / "b", np.zeros(3), np.ones(3),
                       kernel="gaussian").read_text()
        path = tmp_path / "HILLS"
        path.write_text(first + first, encoding="utf-8")
        assert read_hills(path).kernel == "stretched-gaussian"
        path.write_text(older + first, encoding="utf-8")
        both = read_hills(path)
        assert both.kernel == "gaussian and stretched-gaussian"
        assert hill_kernel_record(both.kernel)["summed_as"] == "whole gaussian"


class TestTheRecordSaysWhichWasSummed:
    @pytest.mark.parametrize("kernel, summed", [
        ("stretched-gaussian", "stretched-gaussian"),
        ("gaussian", "gaussian"),
        (None, "whole gaussian"),
        ("triangular", "whole gaussian")])
    @pytest.mark.parametrize("n_dims", [1, 2])
    def test_in_the_evidence(self, tmp_path, kernel, summed, n_dims) -> None:
        rng = np.random.default_rng(5)
        path = _write(tmp_path / "HILLS", rng.uniform(-3, 3, (60, n_dims)),
                      np.full(60, 0.5), kernel=kernel)
        outcome = (compute_surface(path, periodic=True) if n_dims == 1
                   else compute_surface_2d(path, points=15,
                                           periodic=(True, True)))
        record = json.loads(json.dumps(outcome["evidence"]["hill_kernel"]))
        assert record["kerneltype"] == kernel
        assert record["summed_as"] == summed
        assert record["cutoff_exponent"] == (
            None if summed == "whole gaussian" else 6.25)
        if kernel == "triangular":
            assert "triangular" in record["note"]


@pytest.mark.parametrize("kernel", KERNELS[:2])
def test_the_edges_of_the_hills_are_not_basins(tmp_path, kernel) -> None:
    """A cut hill ends in a step or a kink, and in the floor of a flat well
    one of them makes a point lower than its two neighbours. That is not a
    second state, and crossings are counted between two states."""
    centres = np.concatenate([np.linspace(-3.0, 0.0, 300),
                              np.linspace(1.4, 2.4, 60)])
    path = _write(tmp_path / "HILLS", centres, np.full(360, 1.2),
                  kernel=kernel)
    evidence = compute_surface(path, periodic=True)["evidence"]
    assert evidence["basins"] == pytest.approx([-1.5, 1.9], abs=0.05)

    # The same along each of two variables.
    path = _write(tmp_path / "HILLS2", np.column_stack([centres, centres]),
                  np.full(360, 1.2), kernel=kernel)
    evidence = compute_surface_2d(path, periodic=(True, True))["evidence"]
    whole = compute_surface_2d(
        _write(tmp_path / "whole", np.column_stack([centres, centres]),
               np.full(360, 1.2), kernel=None),
        periodic=(True, True))["evidence"]
    for got, expected in zip(evidence["per_dimension"],
                             whole["per_dimension"]):
        assert got["basins"] == expected["basins"]
