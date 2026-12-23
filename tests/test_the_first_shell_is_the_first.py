"""The first shell is the first one g(r) resolves, read from enough pairs.

- `rdf`'s first peak and `coordination_number`'s `cutoff: rdf` took the
  tallest point past 0.15 nm as the first peak: water O-H's hydrogen-bond
  peak (0.183 nm, g 1.24) gave way to its 0.32 nm peak (g 1.43), and a
  simple cubic lattice, whose first two shells (6 at a and 12 at a times
  root two) stand equally tall, read 18 neighbours in 12 of 18 runs.
- Every run drew the same number of pairs, so a short run of a large box
  put under one pair a frame in each bin of its first shell.
- The counts were held for every frame: 20,000 frames of 1,000 bins took
  1.1 GB at the peak.
"""

from __future__ import annotations

import numpy as np
import pytest

md = pytest.importorskip("mdtraj")

from fastmdxplora.analysis import rdf as rdf_module  # noqa: E402
from fastmdxplora.analysis.coordination_number import CoordinationNumber  # noqa: E402
from fastmdxplora.analysis.rdf import (  # noqa: E402
    PairHistogram,
    RadialDistribution,
    _pairs_between,
    WHAT_WOULD_CHANGE_IT,
    first_peak,
    pairs_for,
    why_no_first_peak,
)


def _cell(xyz, names, length):
    top = md.Topology()
    chain = top.add_chain()
    for name in names:
        top.add_atom(name, md.element.argon, top.add_residue(name, chain))
    traj = md.Trajectory((xyz % length).astype(np.float32), top)
    traj.unitcell_vectors = np.repeat((np.eye(3) * length)[None], len(xyz),
                                      axis=0).astype(np.float32)
    return traj


def _simple_cubic(sigma, frames, n=8, a=0.282, seed=0):
    points = np.array(list(np.ndindex(n, n, n)), dtype=float) * a
    rng = np.random.default_rng(seed)
    xyz = points[None] + rng.normal(0.0, sigma, (frames, len(points), 3))
    return _cell(xyz, ["AR"] * len(points), n * a)


class TestTheFirstPeakIsTheFirst:

    @pytest.mark.parametrize("sigma", [0.005, 0.01, 0.02])
    def test_a_simple_cubic_lattice_has_six_first_neighbours(self, tmp_path, sigma):
        """Before, over seeds 0 to 2, 18 or 26.7 neighbours (shells merged)
        or a refusal in at least one at each spread."""
        for seed in range(3):
            analysis = CoordinationNumber(selection_a="all", selection_b="all",
                                          output_dir=str(tmp_path / str(seed)))
            counts = analysis.compute(_simple_cubic(sigma, 10, seed=seed))
            assert 0.282 < analysis.findings["shell"]["cutoff_nm"] < 0.282 * np.sqrt(2)
            assert float(np.mean(counts)) == pytest.approx(6.0, abs=0.05)

    def test_a_low_first_peak_before_a_taller_one(self):
        """A hydrogen bond's peak, lower than the shell after it: the first
        resolved, not the tallest."""
        r = np.arange(0.0, 1.5, 0.005) + 0.0025
        g = (1.0 + 0.6 * np.exp(-((r - 0.18) / 0.015) ** 2)
             - 0.9 * np.exp(-((r - 0.24) / 0.02) ** 2)
             + 0.9 * np.exp(-((r - 0.32) / 0.03) ** 2))
        g[r < 0.15] = 0.0
        noise = np.full_like(g, 0.02)
        peak, _bar, _searched, resolved, _shell = first_peak(r, g, noise)
        assert resolved and r[peak] == pytest.approx(0.18, abs=0.005)
        # Short of the bar, it is not passed over for the next one: a hill
        # the curve falls well away from is a shell, so none is named.
        noise[r < 0.22] = 0.3
        peak, _bar, _searched, resolved, _shell = first_peak(r, g, noise)
        assert not resolved and r[peak] == pytest.approx(0.18, abs=0.005)
        # A wiggle of noise before the shell is passed over.
        wiggle = 1.0 + 0.04 * np.exp(-((r - 0.17) / 0.01) ** 2) + 0.9 * np.exp(
            -((r - 0.32) / 0.03) ** 2)
        wiggle[r < 0.15] = 0.0
        peak, _bar, _searched, resolved, _shell = first_peak(r, wiggle, np.full_like(r, 0.02))
        assert resolved and r[peak] == pytest.approx(0.32, abs=0.005)

    def test_nothing_resolved_gives_the_tallest_hill_tested(self):
        """With no shell, the index is the tallest hill the search tested,
        and with no hill falling by half what a shell needs, the reason says
        so rather than naming one."""
        from fastmdxplora.analysis.coordination_number import _smoothed, _smoothing_bins
        from fastmdxplora.analysis.rdf import _ShellSearch, why_no_first_peak

        r = np.arange(0.0, 1.5, 0.005) + 0.0025
        g = 1.0 + 0.01 * np.sin(np.arange(r.size))
        g[r < 0.15] = 0.0
        g[150] = 1.2   # the tallest bin, not on the tallest smoothed hill
        noise = np.full_like(g, 0.05)
        found = first_peak(r, g, noise)
        peak, bar, searched, resolved, shell = found
        assert not resolved and not shell
        curve = _ShellSearch(r, g, noise, None)
        smooth = _smoothed(g, _smoothing_bins(r))
        assert peak == max(curve.hills, key=lambda k: smooth[k])
        assert bar > 3.0 and searched == int(np.count_nonzero(r > 0.15))
        said, kind = why_no_first_peak(r, g, noise, found)
        assert "falls away by even half what a shell needs" in said
        assert kind == "noise"

    def test_a_hill_that_comes_near_a_shell_is_named(self):
        """A hill that falls by more than half what a shell needs is named,
        with the fall it tested against the fall needed."""
        from fastmdxplora.analysis.coordination_number import _smoothed, _smoothing_bins
        from fastmdxplora.analysis.rdf import _fall, _ShellSearch, why_no_first_peak

        r = np.arange(0.0, 1.5, 0.005) + 0.0025
        g = 1.0 + 0.01 * np.sin(np.arange(r.size))
        g[r < 0.15] = 0.0
        g += 0.08 * np.exp(-((r - 0.5) / 0.03) ** 2)
        noise = np.full_like(g, 0.05)
        found = first_peak(r, g, noise)
        assert not found[3] and not found[4]
        curve = _ShellSearch(r, g, noise, None)
        smooth = _smoothed(g, _smoothing_bins(r))
        said, kind = why_no_first_peak(r, g, noise, found)
        ratios = [_fall(smooth, k)[0] / curve.needed(k) for k in curve.hills]
        assert 0.5 <= max(ratios) < 1.0
        near = next(k for k, ratio in zip(curve.hills, ratios) if ratio >= 0.5 * max(ratios))
        fall, _climbs = _fall(smooth, near)
        window = np.arange(max(0, near - 3), near + 4)
        at = window[np.argmax(g[window])]
        assert f"at {r[at]:.3f} nm" in said
        assert f"falls by {fall:.3f}" in said and f"{curve.needed(near):.3f} is needed" in said
        assert kind == "noise"

    def test_rdf_reports_the_first_peak(self, tmp_path):
        """Two shells around each A, of 4 at 0.2 nm and 30 at 0.35 nm: the
        second stands taller (g goes as the count over r squared)."""
        rng = np.random.default_rng(3)
        frames, centres, length = 20, 30, 4.0
        xyz = []
        for _ in range(frames):
            a = rng.random((centres, 3)) * length
            shells = []
            for count, radius in ((4, 0.2), (30, 0.35)):
                way = rng.normal(size=(centres, count, 3))
                way /= np.linalg.norm(way, axis=2)[..., None]
                shells.append((a[:, None, :] + radius * way).reshape(-1, 3))
            xyz.append(np.vstack([a, *shells]))
        names = ["A"] * centres + ["B"] * (centres * 34)
        traj = _cell(np.asarray(xyz), names, length)
        analysis = RadialDistribution(selection_a="name A", selection_b="name B",
                                      bin_width=0.01, output_dir=str(tmp_path))
        table = analysis.compute(traj)
        g = np.asarray(table[:, 1])
        inside = table[:, 0] < 0.27
        assert g[~inside].max() > 1.5 * g[inside].max()
        assert analysis.findings["rdf"]["first_peak_nm"] == pytest.approx(0.2, abs=0.01)


class TestAShortRunTakesMorePairs:

    def test_the_pairs_follow_the_run_s_length(self):
        assert pairs_for(1, 200_000) == rdf_module.MOST_PAIRS
        assert pairs_for(60, 200_000) == rdf_module.PAIR_FRAMES // 60
        assert pairs_for(5_000, 200_000) == 200_000
        assert pairs_for(10_000, 400_000) == 400_000

    def test_the_coordination_number_draws_them(self, tmp_path, monkeypatch):
        drawn = []
        real = rdf_module._pairs_between

        def counted(a, b, rng, limit=None):
            drawn.append(limit)
            return real(a, b, rng, limit)

        monkeypatch.setattr(rdf_module, "_pairs_between", counted)
        traj = _simple_cubic(0.01, frames=4)
        CoordinationNumber(selection_a="all", selection_b="all",
                           output_dir=str(tmp_path)).compute(traj)
        assert drawn == [pairs_for(4, 200_000)]


def _gas(frames, seed, kind, n=80, length=2.2):
    rng = np.random.default_rng(seed)
    if kind == "independent":
        xyz = rng.random((frames, n, 3)) * length
    elif kind == "frozen":
        xyz = np.repeat(rng.random((1, n, 3)) * length, frames, axis=0)
    else:
        xyz = (rng.random((1, n, 3)) * length
               + np.cumsum(rng.normal(0.0, 0.01, (frames, n, 3)), axis=0))
    return _cell(xyz, ["AR"] * n, length)


class TestALongRunIsHeldInBlocks:

    @pytest.mark.parametrize("kind,frames,blocks", [
        ("independent", 3_000, 300), ("frozen", 3_000, 300), ("diffusing", 3_000, 300),
        ("independent", 2_999, 2_000)])
    def test_blocks_give_the_frames_scatter(self, monkeypatch, kind, frames, blocks):
        """3,000 frames in 300 blocks and in 3,000: the same g, and the same
        scatter to a few percent (the frozen run one frame's). 2,999 frames
        in 2,000 blocks are blocks of 1 and 2 frames, which weighted alike
        read the spread a quarter high."""
        traj = _gas(frames, seed=1, kind=kind)
        pairs, _ = _pairs_between(np.arange(80), np.arange(80), np.random.default_rng(0))
        monkeypatch.setattr(rdf_module, "MOST_BLOCKS", 10_000)
        whole = PairHistogram(traj, pairs, 1.0, 0.05)
        monkeypatch.setattr(rdf_module, "MOST_BLOCKS", blocks)
        blocked = PairHistogram(traj, pairs, 1.0, 0.05)
        assert blocked.counts.shape[0] == blocks and whole.counts.shape[0] == frames
        assert np.allclose(blocked.g(), whole.g(), rtol=1e-12)
        outer = whole.radii > 0.3
        ratio = blocked.scatter()[outer] / whole.scatter()[outer]
        assert np.median(ratio) == pytest.approx(1.0, abs=0.05)
        if kind == "frozen":
            one = PairHistogram(traj[:1], pairs, 1.0, 0.05).scatter()[outer]
            assert np.allclose(blocked.scatter()[outer], one, rtol=1e-6)

    def test_the_halves_are_halves_of_the_blocks(self, monkeypatch):
        monkeypatch.setattr(rdf_module, "MOST_BLOCKS", 100)
        traj = _gas(1_000, seed=2, kind="independent")
        pairs, _ = _pairs_between(np.arange(80), np.arange(80), np.random.default_rng(0))
        histogram = PairHistogram(traj, pairs, 1.0, 0.05)
        first, second = histogram.halves()
        assert np.allclose(histogram.g(first),
                           PairHistogram(traj[:500], pairs, 1.0, 0.05).g(), rtol=1e-12)
        assert np.allclose(histogram.g(second),
                           PairHistogram(traj[500:], pairs, 1.0, 0.05).g(), rtol=1e-12)


def test_a_half_of_one_configuration_repeated_is_one_frame():
    """Frames A, A, B, B: each half is one configuration twice, whatever the
    other half holds."""
    rng = np.random.default_rng(5)
    a, b = rng.random((60, 3)) * 2.0, rng.random((60, 3)) * 2.0
    traj = _cell(np.array([a, a, b, b]), ["AR"] * 60, 2.0)
    pairs, _ = _pairs_between(np.arange(60), np.arange(60), np.random.default_rng(0))
    histogram = PairHistogram(traj, pairs, 0.95, 0.01)
    one = PairHistogram(traj[:1], pairs, 0.95, 0.01).scatter()
    assert np.allclose(histogram.scatter(histogram.halves()[0]), one)


class TestAShellIsAHillTheCurveFallsFrom:

    @staticmethod
    def _r():
        return np.arange(0.0, 2.2, 0.005) + 0.0025

    def test_a_curve_still_climbing_has_no_first_peak(self):
        """A protein against its water: g(r) climbs from 0.3 to just over 1
        at 2 nm, the protein's volume taken from the box, and a wiggle on
        that climb was named the first peak (villin, 1.88 nm, 1.019)."""
        r = self._r()
        g = 1.04 - 0.74 * np.exp(-r / 0.6) + 0.004 * np.exp(-((r - 1.88) / 0.02) ** 2)
        g[r < 0.15] = 0.0
        noise = np.full_like(g, 0.001)
        peak, _bar, _searched, resolved, _shell = first_peak(r, g, noise)
        assert not resolved

    def test_a_hydration_hill_under_bulk_is_the_first_shell(self):
        """Protein N and O against water: a hill at 0.283 nm (g 0.65) the
        curve falls from to 0.3 is the first shell, under bulk as it is, so
        a later wiggle is not named in its place."""
        r = self._r()
        g = (1.04 - 0.74 * np.exp(-r / 0.6)
             + 0.1 * np.exp(-((r - 0.283) / 0.02) ** 2)
             - 0.2 * np.exp(-((r - 0.33) / 0.02) ** 2)
             + 0.03 * np.exp(-((r - 1.9) / 0.03) ** 2))
        g[r < 0.2] = 0.0
        peak, _bar, _searched, resolved, _shell = first_peak(r, g, np.full_like(g, 0.01))
        assert not resolved and r[peak] == pytest.approx(0.283, abs=0.006)

    def test_a_curve_falling_across_the_excluded_volume_is_not_a_hill(self):
        """Falling across 0.15 nm from a closer peak, then a shell at 0.30."""
        r = self._r()
        g = 1.0 + 2.0 * np.exp(-((r - 0.12) / 0.02) ** 2) + np.exp(-((r - 0.30) / 0.03) ** 2)
        peak, _bar, _searched, resolved, _shell = first_peak(r, g, np.full_like(g, 0.03))
        assert resolved and r[peak] == pytest.approx(0.30, abs=0.006)

    def test_a_shell_in_one_bin_stands_alone(self, tmp_path):
        """A cold crystal's shell fills one bin, fifty times bulk."""
        traj = _simple_cubic(0.0, frames=1)
        analysis = RadialDistribution(selection_a="all", selection_b="all",
                                      output_dir=str(tmp_path))
        analysis.compute(traj)
        assert analysis.findings["rdf"]["first_peak_nm"] == pytest.approx(0.282, abs=0.005)

    @pytest.mark.parametrize("seed", [1, 3])
    def test_a_trough_above_bulk_between_two_shells_ends_the_first(self, tmp_path, seed):
        """Simple cubic at 0.03 nm: the trough at 0.36 nm falls only to about
        0.96, and the minimum past the second shell gave 25 to 81 neighbours.
        The shells overlap at this spread, so the count is near 6, not 6."""
        analysis = CoordinationNumber(selection_a="all", selection_b="all",
                                      output_dir=str(tmp_path))
        counts = analysis.compute(_simple_cubic(0.03, 10, n=10, seed=seed))
        assert analysis.findings["shell"]["cutoff_nm"] < 0.282 * np.sqrt(2)
        assert float(np.mean(counts)) == pytest.approx(6.0, abs=0.7)


class TestTheRefusalSaysWhy:

    def test_a_climbing_curve_is_said_to_have_no_shell(self):
        from fastmdxplora.analysis.rdf import why_no_first_peak

        r = np.arange(0.0, 2.2, 0.005) + 0.0025
        g = 1.05 - 0.75 * np.exp(-r / 0.6)
        g[r < 0.15] = 0.0
        noise = np.full_like(g, 0.001)
        found = first_peak(r, g, noise)
        assert not found[3] and not found[4]
        said, kind = why_no_first_peak(r, g, noise, found)
        assert "still climbing at the end of the range" in said and kind == "climbing"
        assert "If a longer run shows none either" in said

    def test_a_hill_too_noisy_to_fall_is_put_down_to_its_noise(self):
        """Ten Na+ and ten Cl-: g(r) falls from 15.6 to 0 after 0.27 nm, on
        one to three pairs, too few to tell its fall from noise."""
        from fastmdxplora.analysis.rdf import why_no_first_peak

        r = np.arange(0.0, 1.5, 0.005) + 0.0025
        g = 1.0 + 14.6 * np.exp(-((r - 0.273) / 0.02) ** 2)
        g[(r > 0.34) & (r < 0.4)] = 0.0
        g[r < 0.2] = 0.0
        noise = np.full_like(g, 8.0)
        found = first_peak(r, g, noise)
        said, kind = why_no_first_peak(r, g, noise, found)
        assert not found[3] and kind == "noise"
        assert "is needed to tell it from the noise there" in said and "no hill" not in said

    def test_a_shell_under_bulk_is_not_blamed_on_noise(self):
        from fastmdxplora.analysis.rdf import why_no_first_peak

        r = np.arange(0.0, 2.2, 0.005) + 0.0025
        g = (1.04 - 0.74 * np.exp(-r / 0.6) + 0.1 * np.exp(-((r - 0.283) / 0.02) ** 2)
             - 0.2 * np.exp(-((r - 0.33) / 0.02) ** 2))
        g[r < 0.2] = 0.0
        noise = np.full_like(g, 0.01)
        said = why_no_first_peak(r, g, noise, first_peak(r, g, noise))
        assert "under bulk" in said[0] and "a longer run will not change that" in said[0]
        assert "noise" not in said[0] and said[1] == "under bulk"
        assert "falls from it to" in said[0]

    def test_the_coordination_number_says_it_too(self, tmp_path):
        """The default pairing on a solvated protein said its first shell was
        at half the box, clear in one bin only."""
        rng = np.random.default_rng(2)
        length, frames = 3.0, 6
        centre = np.full(3, 1.5)
        xyz = []
        for _ in range(frames):
            water = rng.random((2600, 3)) * length
            apart = water - centre
            apart -= length * np.round(apart / length)
            water = water[np.linalg.norm(apart, axis=1) > 0.8][:2000]
            core = centre + rng.normal(0.0, 0.25, (60, 3))
            xyz.append(np.vstack([core, water]))
        traj = _cell(np.asarray(xyz), ["P"] * 60 + ["O"] * 2000, length)
        with pytest.raises(ValueError) as refused:
            CoordinationNumber(selection_a="name P", selection_b="name O",
                               output_dir=str(tmp_path)).compute(traj)
        assert "in one bin" not in str(refused.value)
        assert "is needed to tell it from the noise there" in str(refused.value)


class TestTheRemedyFitsTheCase:

    def test_a_frozen_run_is_not_told_to_run_longer(self, tmp_path):
        traj = _gas(20, seed=3, kind="frozen", n=300, length=3.0)
        analysis = RadialDistribution(selection_a="all", selection_b="all",
                                      output_dir=str(tmp_path))
        analysis.compute(traj)
        said = analysis.findings["rdf"]["not_a_measurement"]
        assert "all one configuration" in said and "Frames that move" in said
        assert "A longer run would tell" not in said

    def test_the_trough_after_a_shell_under_bulk_is_said(self):
        from fastmdxplora.analysis.coordination_number import _smoothed, _smoothing_bins
        from fastmdxplora.analysis.rdf import why_no_first_peak

        r = np.arange(0.0, 2.2, 0.005) + 0.0025
        g = (1.04 - 0.74 * np.exp(-r / 0.6) + 0.1 * np.exp(-((r - 0.283) / 0.02) ** 2)
             - 0.2 * np.exp(-((r - 0.33) / 0.02) ** 2))
        g[r < 0.2] = 0.0
        noise = np.full_like(g, 0.01)
        said, _kind = why_no_first_peak(r, g, noise, first_peak(r, g, noise))
        smooth = _smoothed(g, _smoothing_bins(r))
        window = (r > 0.29) & (r < 0.45)
        low = int(np.flatnonzero(window)[np.argmin(smooth[window])])
        assert f"falls from it to {smooth[low]:.3f} at {r[low]:.3f} nm" in said


def _solute_in_a_gap(frames, seed, shell=6, r_shell=0.3, gap=0.4, n_bulk=600, length=2.4):
    """One solute with ``shell`` neighbours at ``r_shell`` and no other atom
    within ``gap`` of it: g(r) is exactly 0 between the shell and the gap."""
    rng = np.random.default_rng(seed)
    xyz = []
    for _ in range(frames):
        centre = rng.random(3) * length
        way = rng.normal(size=(shell, 3))
        way /= np.linalg.norm(way, axis=1)[:, None]
        near = centre + way * (r_shell + 0.01 * rng.normal(size=(shell, 1)))
        bulk = np.empty((0, 3))
        while len(bulk) < n_bulk:
            trial = rng.random((n_bulk, 3)) * length
            apart = trial - centre
            apart -= length * np.round(apart / length)
            bulk = np.vstack([bulk, trial[np.linalg.norm(apart, axis=1) > gap]])
        xyz.append(np.vstack([centre, near, bulk[:n_bulk]]))
    return _cell(np.array(xyz), ["C"] + ["O"] * (shell + n_bulk), length)


_R = np.arange(0.0, 1.5, 0.005) + 0.0025


def _curve(g):
    g = np.array(g, dtype=np.float64)
    g[_R < 0.15] = 0.0
    return g


class TestAnEmptyTroughHasAMinimum:
    """A gap where g(r) is exactly 0 between two shells read as too noisy to
    have a minimum at any length: its bins never changed, and a count that
    never changes read as one observation, so the gap's scatter was 1.5 where
    its sides had 0.1. It takes the correlation of the nearest bin that
    changed."""

    @pytest.mark.parametrize("seed", [0, 1])
    def test_six_neighbours_and_a_gap_read_six(self, tmp_path, seed):
        traj = _solute_in_a_gap(200, seed)
        analysis = CoordinationNumber(selection_a="name C", selection_b="name O",
                                      output_dir=str(tmp_path))
        counts = analysis.compute(traj)
        assert float(np.mean(counts)) == pytest.approx(6.0)
        assert 0.32 < analysis.findings["shell"]["cutoff_from_rdf_nm"] < 0.41

    def test_the_gap_s_scatter_is_its_sides(self):
        traj = _solute_in_a_gap(200, 0)
        a = traj.topology.select("name C")
        b = traj.topology.select("name O")
        pairs, _ = _pairs_between(a, b, np.random.default_rng(0), 10 ** 6)
        histogram = PairHistogram(traj, pairs, 1.2, 0.005)
        scatter = histogram.scatter()
        r = histogram.radii
        gap = (r > 0.345) & (r < 0.385)
        sides = ((r > 0.33) & (r < 0.34)) | ((r > 0.39) & (r < 0.40))
        assert np.max(scatter[gap]) < 2.0 * np.max(scatter[sides])
        # Frames of one configuration still count as one, gap and all.
        frozen = md.join([traj[0]] * 20)
        one = PairHistogram(traj[0], pairs, 1.2, 0.005).scatter()
        many = PairHistogram(frozen, pairs, 1.2, 0.005).scatter()
        np.testing.assert_allclose(many, one, rtol=0.01)


class TestTheReasonFitsTheCurve:

    def test_a_frozen_run_still_climbing_is_not_told_to_run_longer(self):
        g = _curve(1.05 - 0.75 * np.exp(-_R / 0.6))
        noise = np.full_like(g, 0.05)
        said, kind = why_no_first_peak(_R, g, noise, first_peak(_R, g, noise),
                                       frozen=True)
        assert kind == "frozen, climbing"
        assert "longer run" not in said
        assert "longer run" not in WHAT_WOULD_CHANGE_IT[kind]

    def test_a_frozen_shell_under_bulk_within_noise_is_not_told_to_run_longer(self):
        g = _curve(np.minimum(1.0, 0.75 + 0.2 * np.exp(-((_R - 0.3) / 0.02) ** 2)
                              + 0.25 * (_R > 0.36)))
        noise = np.where(_R < 0.36, 0.06, 0.02)
        found = first_peak(_R, g, noise)
        said, kind = why_no_first_peak(_R, g, noise, found, frozen=True)
        assert said and kind == "frozen, under bulk"
        assert "longer run" not in WHAT_WOULD_CHANGE_IT[kind]
        assert "stands clear of its noise" in WHAT_WOULD_CHANGE_IT[kind]

    def test_a_shell_under_bulk_names_its_cause_as_the_likeliest(self):
        g = _curve(np.minimum(1.0, 0.55 + 0.3 * np.exp(-((_R - 0.3) / 0.02) ** 2)
                              + 0.45 * (_R > 0.36)))
        noise = np.full_like(g, 0.01)
        said, kind = why_no_first_peak(_R, g, noise, first_peak(_R, g, noise))
        assert kind == "under bulk"
        assert "Most often" in said and "vacuum" in said

    def test_one_bin_over_the_bar_is_not_called_noise(self):
        """A hill the curve falls from, its peak bin over the bar alone:
        unresolved, and said so without calling the shell noise."""
        g = _curve(np.ones_like(_R))
        g[57:64] += 0.14
        g[60] = 1.35
        noise = np.full_like(g, 0.05)
        found = first_peak(_R, g, noise)
        said, _kind = why_no_first_peak(_R, g, noise, found)
        assert "in one bin" in said
        assert "not resolved as a shell" in said

    def test_a_cutoff_where_the_curve_is_back_at_bulk_says_it_counts_bulk(self, tmp_path):
        traj = _solute_in_a_gap(200, 0, gap=0.0)
        analysis = CoordinationNumber(selection_a="name C", selection_b="name O",
                                      output_dir=str(tmp_path))
        with pytest.raises(Exception, match="also counts the bulk atoms inside it"):
            analysis.compute(traj)

    def test_frozen_halves_are_not_shown_agreeing(self, tmp_path):
        traj = md.join([_simple_cubic(0.01, 1)] * 5)
        analysis = CoordinationNumber(selection_a="all", selection_b="all",
                                      output_dir=str(tmp_path))
        analysis.compute(traj)
        shell = analysis.findings["shell"]
        assert "halves are not read apart" in shell["said"]
        assert "cutoff_from_each_half_nm" not in shell


class TestAFrozenRunIsNotToldToRunLonger:

    def test_a_frozen_trough_refusal_asks_for_frames_that_move(self):
        """Eight solutes in gaps, one configuration repeated: the trough's
        refusal said to run for longer."""
        from fastmdxplora.analysis.coordination_number import _first_minimum

        r = _R
        g = _curve(np.where((r > 0.33) & (r < 0.4), 0.0,
                            1.0 + 4.0 * np.exp(-((r - 0.3) / 0.01) ** 2)))
        noise = np.where((r > 0.33) & (r < 0.4), 2.0, 0.05)
        _cut, said = _first_minimum(r, g, noise, frozen=True)
        assert said and "run for longer" not in said
        assert "frames that move" in said
        _cut, said = _first_minimum(r, g, noise, frozen=False)
        assert said and "run for longer" in said

    def test_a_frozen_climb_keeps_its_remedy(self):
        g = _curve(np.clip((_R - 0.25) / 1.3, 0.0, None))
        noise = np.full_like(g, 0.005)
        said, kind = why_no_first_peak(_R, g, noise, first_peak(_R, g, noise), frozen=True)
        assert kind == "frozen, climbing"
        remedy = WHAT_WOULD_CHANGE_IT[kind]
        assert "r_max" in remedy and "longer run" not in remedy


class TestAFlatShellUnderBulk:

    @pytest.mark.parametrize("seed", [1, 9])
    def test_its_cutoff_is_its_trough_not_a_wobble(self, seed):
        """g about 0.85, level from 0.28 nm, its trough 0.6 at 0.45 nm: the
        cutoff said sat on a wobble on the level shell (0.357 and 0.328 nm)."""
        rng = np.random.default_rng(seed)
        r = np.arange(0.0, 1.5, 0.005) + 0.0025
        g = np.where(r < 0.28, 0.0, np.where(r < 0.47, 0.85, 1.0))
        g = g - 0.25 * np.exp(-((r - 0.45) / 0.02) ** 2)
        g = g + np.where(g > 0, rng.normal(0.0, 0.03, r.size), 0.0)
        noise = np.where(r < 0.28, 0.01, 0.03)
        said, kind = why_no_first_peak(r, g, noise, first_peak(r, g, noise))
        assert kind.startswith("under bulk"), said
        cut = float(said.split("a `cutoff` of ")[1].split(" nm")[0])
        assert 0.42 < cut < 0.48
        # A shell held just under bulk within its noise: its cutoff is its
        # trough, not its own start.
        for level, quiet in ((0.97, 0.03), (0.98, 0.02), (0.95, 0.04)):
            g = np.where(r < 0.25, 0.0, np.where(r < 0.47, level, 1.0))
            g = g - 0.3 * np.exp(-((r - 0.45) / 0.02) ** 2)
            noise = np.where(r < 0.25, 0.01, quiet)
            said, kind = why_no_first_peak(r, g, noise, first_peak(r, g, noise))
            assert "a `cutoff` of " in said, said
            cut = float(said.split("a `cutoff` of ")[1].split(" nm")[0])
            assert 0.42 < cut < 0.48, (level, said)
        # A shallow trough after a shell just under bulk, then a dip far out:
        # the cutoff is the near trough.
        for level, depth in ((0.98, 0.07), (0.98, 0.09), (0.97, 0.09)):
            g = np.where(r < 0.25, 0.0, np.where(r < 0.47, level, 1.0))
            g = g - depth * np.exp(-((r - 0.45) / 0.02) ** 2)
            g = g - 0.4 * np.exp(-((r - 1.2) / 0.03) ** 2)
            noise = np.where(r < 0.25, 0.01, 1.0 - level)
            said, kind = why_no_first_peak(r, g, noise, first_peak(r, g, noise))
            assert "a `cutoff` of " in said, said
            cut = float(said.split("a `cutoff` of ")[1].split(" nm")[0])
            assert 0.42 < cut < 0.48, (level, said)
        # Nor does the cutoff run past a second hill, or on to a deeper dip
        # far beyond.
        for dip_at, hill in ((0.62, True), (1.30, False)):
            g = np.where(r < 0.25, 0.0, 1.0)
            g = g - 0.15 * ((r >= 0.25) & (r < 0.36))
            g = g - 0.45 * np.exp(-((r - 0.40) / 0.025) ** 2)
            g = g - 0.70 * np.exp(-((r - dip_at) / 0.025) ** 2)
            noise = np.where(r < 0.25, 0.01, 0.01 if hill else 0.05)
            said, kind = why_no_first_peak(r, g, noise, first_peak(r, g, noise))
            cut = float(said.split("a `cutoff` of ")[1].split(" nm")[0])
            assert 0.37 < cut < 0.43, (dip_at, said)


class TestNoPairInRange:
    """A range ending before the first neighbours, frozen or not, was told
    its frames were all alike, or to run longer: only a range reaching
    further shows anything."""

    @pytest.mark.parametrize("frozen", [False, True])
    def test_a_range_with_no_pair_asks_for_more_range(self, frozen):
        r = np.arange(0.0, 0.2, 0.005) + 0.0025
        g = np.zeros_like(r)
        noise = np.full_like(g, 0.05)
        said, kind = why_no_first_peak(r, g, noise, first_peak(r, g, noise), frozen=frozen)
        assert kind == "none in range"
        assert "configuration" not in said
        assert "r_max" in WHAT_WOULD_CHANGE_IT[kind]

    def test_a_range_inside_the_excluded_volume_says_so(self, tmp_path):
        traj = _solute_in_a_gap(5, 0)
        analysis = RadialDistribution(selection_a="name C", selection_b="name O",
                                      r_max=0.1, output_dir=str(tmp_path))
        analysis.compute(traj)
        assert "no bin past 0.15 nm" in analysis.findings["rdf"]["not_a_measurement"]


class TestAPeakStandsAboveTheFarLevel:
    """Eight solutes depleting their water to 0.8 nm in a 3 nm box leave the
    far curve at 1.026; a wiggle 0.007 above that level, at 0.93 nm, was
    named a first peak, its height read from 1. The level is the one the
    pairs' count makes the curve hold past its range in a cell of that
    volume, where the curve's own far stretch agrees."""

    r = np.arange(0.0, 1.5, 0.005) + 0.0025

    def _cell_holding(self, g, level):
        """The cell volume, in nm^3, in which ``g`` holds ``level`` past its
        range: g - 1 integrates to 0 over the cell."""
        edges = np.concatenate([[0.0], self.r + 0.0025])
        shells = (4.0 / 3.0) * np.pi * (edges[1:] ** 3 - edges[:-1] ** 3)
        inside = (4.0 / 3.0) * np.pi * edges[-1] ** 3
        return inside + float(np.sum((1.0 - g) * shells)) / (level - 1.0)

    def test_a_wiggle_on_a_level_above_bulk_is_not_a_peak(self):
        r = self.r
        g = 1.026 * np.clip((r - 0.25) / 0.55, 0.0, 1.0)
        volume = self._cell_holding(g, 1.026)
        g = g + 0.010 * np.exp(-((r - 0.93) / 0.04) ** 2)
        noise = np.full_like(g, 0.003)
        found = first_peak(r, g, noise, volume=volume)
        assert not found[3]
        said, _kind = why_no_first_peak(r, g, noise, found, volume=volume)
        assert "the level the curve holds far out (1.02" in said
        # Without the cell's volume no level is taken: the wiggle stands
        # from 1, as before.
        assert first_peak(r, g, noise)[3]

    def test_a_level_the_pairs_do_not_make_is_not_taken(self):
        """A far curve at 1.06 that the cell's pairs do not make (a bead
        liquid's crest, a level of 1.0014 predicted): a weak first shell is
        measured from 1, and still read."""
        r = self.r
        g = np.where(r < 0.25, 0.0, 1.0) + 0.05 * np.exp(-((r - 0.3) / 0.02) ** 2)
        g[r > 1.0] += 0.06
        noise = np.full_like(g, 0.003)
        found = first_peak(r, g, noise, volume=125.0)
        assert found[3] and abs(r[found[0]] - 0.3) < 0.01

    def test_a_shell_above_the_level_is_still_named(self):
        r = self.r
        base = 1.026 * np.clip((r - 0.25) / 0.55, 0.0, 1.0)
        volume = self._cell_holding(base, 1.026)
        noise = np.full_like(base, 0.003)
        shell = base + 0.4 * np.exp(-((r - 0.85) / 0.02) ** 2)
        found = first_peak(r, shell, noise, volume=volume)
        assert found[3] and abs(r[found[0]] - 0.85) < 0.01


class TestTheFarLevelIsReadPastTheLiquidsStructure:
    """For beads of 0.5 nm a second shell's crest near 1 nm, a few per cent
    high and hidden by noise, passed as a flat far level past 0.8 nm, and a
    real first peak measured from it was refused. A level is now one the
    pairs' count predicts in the cell, which a liquid of beads does not."""

    @pytest.mark.parametrize("seed", [4, 11, 13, 14, 18, 19])
    def test_a_bead_liquid_keeps_its_first_peak(self, seed):
        rng = np.random.default_rng(seed)
        sigma, height, noise = 0.5, 0.14, 0.05
        r = np.arange(0.0, 1.2, 0.005) + 0.0025
        d = r / sigma
        g = np.where(d < 0.85, 0.0,
                     1.0 + height * np.exp(-(d - 1.0) / 1.5) * np.cos(2.0 * np.pi * (d - 1.0)))
        g[r < 0.15] = 0.0
        g = g + rng.normal(0.0, noise, g.size) * (g > 0)
        found = first_peak(r, g, np.full_like(g, noise), volume=125.0)
        assert found[3] and abs(r[found[0]] - sigma) < 0.05


class TestAStretchOfNoiseIsNotCalledAShell:
    """A hill's fall is the widest gap over the stretch it covers, which noise
    widens the longer the stretch: a level stretch of noise under bulk was
    told, in half of such curves, that it was a shell under bulk a longer run
    would not change, and given a `cutoff` at a dip of its noise."""

    def test_a_level_stretch_under_bulk_is_not_given_a_cutoff(self):
        rng = np.random.default_rng(7)
        r = np.arange(0.0, 1.5, 0.005) + 0.0025
        base = np.where(r < 0.3, 0.0, 0.85)
        told = 0
        for _ in range(200):
            spread = 0.01 * np.sqrt(np.maximum(base, 0.02))
            g = np.maximum(0.0, base + np.where(base > 0, rng.normal(0.0, 1.0, r.size) * spread, 0.0))
            noise = np.where(base > 0, spread, 0.01)
            said, kind = why_no_first_peak(r, g, noise, first_peak(r, g, noise))
            told += kind.startswith("under bulk") or "a `cutoff` of" in said
        assert told <= 8

    def test_a_trough_within_the_noise_of_its_stretch_is_not_a_shell(self):
        """A shell just under bulk whose trough, 0.04 deep smoothed, is more
        than two values differ by noise but not more than noise makes over
        the 0.2 nm it covers."""
        r = _R
        g = np.where(r < 0.25, 0.0, np.where(r < 0.47, 0.98, 1.0))
        g = g - 0.05 * np.exp(-((r - 0.45) / 0.02) ** 2)
        g = g - 0.4 * np.exp(-((r - 1.2) / 0.03) ** 2)
        noise = np.where(r < 0.25, 0.01, 0.02)
        found = first_peak(r, g, noise)
        assert found[4]
        said, kind = why_no_first_peak(r, g, noise, found)
        assert kind == "noise" and "a `cutoff` of" not in said, said
        # Said of the hill first_peak stopped at, not of the bulk past it
        # falling into the dip at 1.2 nm.
        at = float(said.split("comes near a shell, at ")[1].split(" nm")[0])
        fall = float(said.split("falls by ")[1].split(",")[0])
        most = float(said.split("rarely makes one over ")[1].split(",")[0])
        assert at < 0.47 and fall <= most, said

    def test_a_lattice_s_first_hill_is_the_one_said(self, tmp_path):
        """One frame of a simple cubic lattice: its first hill, at 0.28 nm,
        falls by less than noise makes over its stretch; the reason was told
        of a hill at 0.634 nm falling 0.990, where 0.172 was needed."""
        analysis = RadialDistribution(selection_a="all", selection_b="all",
                                      output_dir=str(tmp_path))
        analysis.compute(_simple_cubic(0.03, 1))
        said = analysis.findings["rdf"]["not_a_measurement"]
        at = float(said.split("comes near a shell, at ")[1].split(" nm")[0])
        assert at < 0.33, said

    def test_the_bar_grows_with_the_stretch_and_never_falls_under_a_pairs(self):
        from fastmdxplora.analysis.rdf import _ShellSearch

        r = _R
        g = _curve(np.ones_like(r))
        g[r > 0.15] += 0.1 * np.exp(-((r[r > 0.15] - 0.3) / 0.02) ** 2)
        g[r > 0.15] += 0.2 * np.exp(-((r[r > 0.15] - 0.6) / 0.02) ** 2)
        curve = _ShellSearch(r, g, np.full_like(g, 0.02), None)
        near = int(np.argmin(np.abs(r - 0.3)))
        far = int(np.argmin(np.abs(r - 0.6)))
        near = max((k for k in curve.hills if abs(k - near) <= 3), key=lambda k: curve.smooth[k])
        far = max((k for k in curve.hills if abs(k - far) <= 3), key=lambda k: curve.smooth[k])
        assert curve.fall_needed(near) >= curve.needed(near)
        # The near hill's stretch ends at the taller one; the far one's runs
        # to the end of the range.
        assert curve.fall_needed(far) > curve.fall_needed(near)


class TestANoShellReasonSaysWhatIsMeasured:
    """Where no first shell is read, the reason gives the curve's own
    numbers: where it leaves 0, what it averages far out and from where it
    stays above 90% of that, so a cutoff can be chosen from them, and only
    where each can be read."""

    @staticmethod
    def _said(r, g, noise):
        return why_no_first_peak(r, g, noise, first_peak(r, g, noise))[0]

    def test_a_depleted_curve_is_given_its_numbers(self):
        r = _R
        g = np.clip((r - 0.3) / 0.4, 0.0, 1.0) * 0.95
        said = self._said(r, g, np.where(g > 0, 0.004, 0.01))
        assert "it first leaves 0 at 0.300 nm" in said, said
        held = float(said.split("it averages ")[1].split(" ")[0])
        assert abs(held - 0.95) < 0.005, said
        stays = float(said.split("stays above 90% of that from ")[1].split(" nm")[0])
        assert abs(stays - (0.3 + 0.9 * 0.4)) < 0.02, said

    def test_a_curve_still_climbing_is_given_only_where_it_leaves_0(self):
        r = np.arange(0.0, 0.9, 0.005) + 0.0025
        g = np.clip((r - 0.3) / 1.0, 0.0, 1.0)
        said = self._said(r, g, np.where(g > 0, 0.07, 0.01))
        assert "still climbing" in said and "it first leaves 0 at 0.300 nm." in said, said
        assert "it averages" not in said

    def test_a_range_ending_before_0_8_nm_gives_no_far_value(self):
        """Read short of 0.8 nm, the value followed the range into the
        curve's rise (0.22 at r_max 0.5, 0.48 at 0.7, 1.09 at 1.5)."""
        r = np.arange(0.0, 0.79, 0.005) + 0.0025
        g = np.where(r < 0.2, 0.0, 0.6)
        said = self._said(r, g, np.where(g > 0, 0.01, 0.01))
        assert "it first leaves 0 at 0.200 nm." in said, said
        assert "it averages" not in said

    def test_a_drift_or_a_hump_in_the_last_widths_gives_no_far_value(self):
        r = _R
        drifting = np.clip((r - 0.3) / 1.2, 0.0, 1.0) * 0.95
        said = self._said(r, drifting, np.where(drifting > 0, 0.004, 0.01))
        assert "it averages" not in said, said
        hump = (0.9 * np.clip((r - 0.3) / 0.3, 0.0, 1.0)
                + 0.04 * np.exp(-((r - 1.445) / 0.02) ** 2))
        said = self._said(r, hump, np.where(hump > 0, 0.02, 0.01))
        assert "it averages" not in said, said
        # A slow climb toward 1, rising across its last widths by four of
        # their errors, averaged 0.80 at r_max 1.0, 0.94 at 1.5.
        slow = np.where(r < 0.3, 0.0, 1.0 - np.exp(-(r - 0.3) / 0.4))
        said = self._said(r, slow, np.where(slow > 0, 0.004, 0.01))
        assert "it averages" not in said, said
        # Level there, it is given.
        level = np.clip((r - 0.3) / 0.4, 0.0, 1.0) * 0.95
        said = self._said(r, level, np.where(level > 0, 0.004, 0.01))
        assert "it averages 0.950" in said, said

    def test_a_sparse_curve_is_not_said_to_stay_up_where_its_noise_dips(self):
        """Pairs scattered thinly: 10% of the far value is within the noise,
        and the last dip of that noise was given as where the curve stays
        above 90% (an ideal gas of 20 atoms over 5 frames: 1.351 nm)."""
        rng = np.random.default_rng(3)
        r = _R
        g = np.where(r < 0.15, 0.0, rng.poisson(3.0, r.size) / 3.0)
        noise = np.where(r < 0.15, 0.01, np.sqrt(3.0) / 3.0)
        said = self._said(r, g, noise)
        assert "it averages" in said and "stays above 90%" not in said, said

    def test_a_lone_pair_near_in_does_not_set_where_it_stays_up(self):
        r = _R
        g = np.clip((r - 0.3) / 0.2, 0.0, 1.0)
        g[10] = 3.4
        said = self._said(r, g, np.where(g > 0, 0.004, 0.01))
        assert "it first leaves 0 at 0.050 nm" in said, said
        assert "smoothed, stays above 90% of that from" in said, said
        stays = float(said.split("stays above 90% of that from ")[1].split(" nm")[0])
        assert stays > 0.45, said

    def test_the_smoothing_width_said_is_the_one_used(self):
        r = np.arange(0.0, 0.8, 0.01) + 0.005
        g = np.clip((r - 0.3) / 0.6, 0.0, 1.0) * 0.95
        noise = np.where(g > 0, 0.004, 0.01)
        said, _kind = why_no_first_peak(r, g, noise, first_peak(r, g, noise))
        assert "smoothed over 0.050 nm" in said, said

    def test_a_curve_above_0_from_its_first_bin_is_not_said_to_leave_0(self):
        r = _R
        g = np.full_like(r, 0.5)
        g[r > 0.15] = 0.5 + np.clip((r[r > 0.15] - 0.3) / 1.2, 0.0, 1.0) * 0.4
        said = self._said(r, g, np.full_like(g, 0.004))
        assert "it is above 0 from its first bin" in said and "leaves 0" not in said, said


class TestEachHalfIsReadInItsOwnCell:

    def test_a_half_of_a_run_whose_box_changed_has_its_own_volume(self, tmp_path, monkeypatch):
        """Each half's g(r) is normalised by its own frames' cells, and the
        level its pairs predict was taken from the whole run's volume."""
        from fastmdxplora.analysis import coordination_number as module

        traj = md.join([_simple_cubic(0.01, 4)] * 2)
        lengths = np.array([0.278, 0.286, 0.278, 0.286, 0.286, 0.294, 0.286, 0.294]) * 8
        traj.unitcell_vectors = (np.eye(3)[None] * lengths[:, None, None]).astype(np.float32)
        told = []
        real = module._first_minimum

        def spy(*args, **kwargs):
            told.append(kwargs.get("volume"))
            return real(*args, **kwargs)

        monkeypatch.setattr(module, "_first_minimum", spy)
        CoordinationNumber(selection_a="all", selection_b="all",
                           output_dir=str(tmp_path)).compute(traj)
        whole, first, second = told[0], told[1], told[2]
        volumes = lengths ** 3
        # The harmonic mean of each half's cells, as its g(r) is normalised.
        assert first == pytest.approx(4 / np.sum(1 / volumes[:4]), rel=1e-5)
        assert second == pytest.approx(4 / np.sum(1 / volumes[4:]), rel=1e-5)
        assert first != pytest.approx(float(np.mean(volumes[:4])), rel=1e-5)
        assert first < whole < second


class TestTheHighestPointSaidHoldsAPair:

    @pytest.mark.parametrize("seed", range(4))
    def test_a_sparse_curve_s_highest_point_is_its_highest_bin(self, seed):
        """Five atoms over ten frames: the highest point was said to be
        0.000 at 0.243 nm, a bin with no pair in it, beside where the curve
        first leaves 0 at 0.260 nm (seed 0)."""
        from fastmdxplora.analysis.coordination_number import _smoothing_bins

        xyz = np.random.default_rng(seed).uniform(0.0, 3.0, (10, 5, 3))
        traj = _cell(xyz, ["AR"] * 5, 3.0)
        pairs = np.array([(i, j) for i in range(5) for j in range(i + 1, 5)])
        histogram = PairHistogram(traj, pairs, 1.5, 0.002)
        r, g = histogram.radii, histogram.g()
        noise = histogram.scatter()
        smooth = histogram.scatter(window=_smoothing_bins(r))
        said, _kind = why_no_first_peak(r, g, noise, first_peak(r, g, noise, smooth), smooth)
        assert "its highest point is " in said, said
        top = float(said.split("its highest point is ")[1].split(",")[0])
        assert top == pytest.approx(float(np.nanmax(g[r > 0.15])), abs=1e-3), said
