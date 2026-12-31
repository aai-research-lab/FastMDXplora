"""One file whose own times go back or skip was read as one even series."""

from __future__ import annotations

import json
import logging

import numpy as np
import pytest

md = pytest.importorskip("mdtraj")

from fastmdxplora.analysis.loading import (  # noqa: E402
    AS_IN_THE_FILE,
    UNEVEN_CLOCK,
    load_trajectory,
)


def _saved(folder, times, name="own.xtc"):
    top = md.Topology()
    chain = top.add_chain()
    for k in range(5):
        top.add_atom("CA", md.element.carbon, top.add_residue("GLY", chain, resSeq=k + 1))
    rng = np.random.default_rng(0)
    at = np.arange(15).reshape(5, 3) * 0.1
    traj = md.Trajectory(at + rng.normal(0, 0.02, (len(times), 5, 3)), top,
                         time=np.asarray(times, dtype=float))
    traj.save(str(folder / name))
    traj[0].save_pdb(str(folder / "own.pdb"))
    return folder / name, folder / "own.pdb"


SHORTER = "20 of the 59 steps between frames are others, the furthest off from"
EVEN = np.arange(1, 41) * 10.0


@pytest.mark.parametrize("times, said, after", [
    # The run again, or another: it goes on.
    (np.r_[EVEN, EVEN], ["do not go forward: they go from 400 ps back to 10 ps."],
     np.arange(1, 81) * 10.0),
    (EVEN[::-1], ["and back again in 38 more places"], 400.0 + np.arange(40) * 10.0),
    # The last ten frames again, then on: what follows keeps its times.
    (np.r_[EVEN, EVEN[-10:], EVEN + 400.0], ["from 400 ps back to 310 ps."], None),
    (np.r_[EVEN, EVEN + 5000.0], ["are not evenly spaced: the usual step is 10 ps, and 1 of the 79 "
                                  "steps between frames is another, from 400 ps to 5,010 ps."],
     "the file's"),
    # Half the usual interval, and a fifth of it.
    (np.r_[EVEN, 400.0 + 5.0 * np.arange(1, 21)], [SHORTER], "the file's"),
    (np.r_[EVEN, 400.0 + 2.0 * np.arange(1, 21)], [SHORTER], "the file's"),
    # Each frame twice.
    (np.repeat(EVEN, 2), ["from 10 ps back to 10 ps, and back again in 39 more"], None),
])
def test_it_is_warned_of_and_kept(tmp_path, caplog, times, said, after) -> None:
    path, top = _saved(tmp_path, times)
    with caplog.at_level(logging.WARNING):
        loaded = load_trajectory(path, top)
    text = getattr(loaded, UNEVEN_CLOCK)
    assert text in caplog.text and all(part in text for part in said), text
    assert np.all(np.diff(loaded.time) > 0) and loaded.n_frames == len(times)
    if isinstance(after, np.ndarray):
        assert np.allclose(loaded.time, after)
    elif after:
        assert np.allclose(loaded.time, times)
    else:
        assert np.allclose(loaded.time[-20::2 if times[1] == times[0] else 1][-10:],
                           times[-20::2 if times[1] == times[0] else 1][-10:])
    if "do not go forward" in text:
        assert np.allclose(getattr(loaded, AS_IN_THE_FILE), times)


@pytest.mark.parametrize("stride", [None, 7])
def test_an_even_clock_is_not(tmp_path, caplog, stride) -> None:
    def quiet(times, name="own.xtc", **more) -> None:
        path, top = _saved(tmp_path, times, name)
        assert not hasattr(load_trajectory(path, top, stride=stride, **more), UNEVEN_CLOCK), times

    # A clock far on, in single precision, and one too far on to be read.
    quiet(2.0e6 + np.arange(80) * 0.5)
    quiet(3.0e7 + np.arange(80) * 1.0)
    quiet(np.arange(80) * 1.0, "own.dcd", saving_interval_ps=10.0)
    quiet(np.cumsum(np.random.default_rng(1).uniform(8, 12, 80)))
    # One frame in some hundreds: missing, early, or there twice.
    many = np.arange(1, 401) * 10.0
    quiet(np.delete(many, 200))
    quiet(np.r_[many, many[-1] + 3.0])
    quiet(np.r_[many[:200], many[199:]])
    one, top = _saved(tmp_path, EVEN, "a1.xtc")
    two, _top = _saved(tmp_path, EVEN, "a2.xtc")
    assert not hasattr(load_trajectory([one, two], top, stride=stride), UNEVEN_CLOCK)
    assert "evenly" not in caplog.text and "go forward" not in caplog.text


def test_a_part_again_after_a_second_run_is_told_from_a_run() -> None:
    from fastmdxplora.analysis.loading import _going_forward

    # A run, it again, the last five frames of that once more, and on.
    laid = _going_forward(np.r_[EVEN, EVEN, EVEN[-5:], EVEN + 400.0])
    assert np.all(np.diff(laid) > 0)
    assert np.allclose(laid[:80], np.arange(1, 81) * 10.0)
    assert np.allclose(laid[85:], 400.0 + EVEN + 400.0) and laid[84] < laid[85]


def test_a_sound_part_of_a_file_is_sound(tmp_path) -> None:
    path, top = _saved(tmp_path, np.r_[EVEN, EVEN + 5.0])
    for first, last, times in ((0, 40, EVEN), (40, None, EVEN + 5.0)):
        part = load_trajectory(path, top, first=first, last=last)
        assert not hasattr(part, UNEVEN_CLOCK) and np.allclose(part.time, times)


def test_one_of_several_files_is_looked_into(tmp_path) -> None:
    folded, top = _saved(tmp_path, np.r_[EVEN, EVEN], "a1.xtc")
    gapped, _top = _saved(tmp_path, np.r_[EVEN, EVEN + 900.0], "a2.xtc")
    even, _top = _saved(tmp_path, EVEN, "a3.xtc")
    assert "do not go forward" in getattr(load_trajectory([folded, even], top), UNEVEN_CLOCK)
    assert "not evenly spaced" in getattr(load_trajectory([gapped, even], top), UNEVEN_CLOCK)


def test_the_weights_are_taken_at_the_file_s_own_times(tmp_path, monkeypatch) -> None:
    """The bias acted at those: a run's own frames with some of them twice
    were laid on another axis, and then found not to be the run's."""
    from fastmdxplora.analysis.orchestrator import AnalysisOrchestrator

    times = np.r_[EVEN, EVEN[-10:], EVEN + 400.0]
    path, top = _saved(tmp_path, times)
    seen = []
    monkeypatch.setattr(AnalysisOrchestrator, "_reweight_at_its_times",
                        lambda self, *_args: seen.append(np.array(self.traj.time)))
    run = AnalysisOrchestrator(trajectory=str(path), topology=str(top),
                               output_dir=str(tmp_path / "analysis"))
    run.traj = load_trajectory(path, top)
    forward = np.array(run.traj.time)
    run._reweight()
    assert np.allclose(seen[0], times) and np.allclose(run.traj.time, forward)


def test_the_report_says_it(tmp_path) -> None:
    from fastmdxplora.cli.main import main

    path, top = _saved(tmp_path, np.r_[EVEN, EVEN])
    out = tmp_path / "out"
    assert main(["analyze", "--output", str(out), "--trajectory", str(path), "--topology",
                 str(top), "--analyses", "rmsd"]) == 0
    manifest = json.loads((out / "analysis" / "analysis_manifest.json").read_text())
    assert "do not go forward" in manifest["uneven_clock"]
    from fastmdxplora.report.context import PhaseContext
    from fastmdxplora.report.document import _summary_section

    said = _summary_section(PhaseContext(analysis_present=True), out)
    assert "**The times in own.xtc do not go forward:** they go from 400 ps back to 10 ps" in said
    from fastmdxplora.report.methods import _frames_said

    assert "are mostly 10 ps apart by the trajectory file's own" in _frames_said(out, {}, None)
