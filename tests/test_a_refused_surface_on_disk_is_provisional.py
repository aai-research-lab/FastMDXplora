"""A refused surface recorded as not provisional is read as provisional.

2.6.1 wrote a surface of two variables that was refused with
`provisional: false`. Its figure and data file then said nothing of it, and
the averages reweighted beside it were given as from a converged bias.
"""

from __future__ import annotations

import json

import numpy as np
import pytest

pytest.importorskip("mdtraj")

REFUSED = "This run does not support a free energy surface: it had not settled."


def _surface(simulation, *, refused, provisional=False) -> None:
    simulation.mkdir(parents=True, exist_ok=True)
    axis = [0.0, 0.5, 1.0]
    (simulation / "metadynamics_surface.json").write_text(json.dumps({
        "refused": refused, "provisional": provisional, "dimensions": 2,
        "evidence": {"per_dimension": [{"name": "phi"}, {"name": "psi"}]},
        "axes": [axis, axis], "free_energy_kjmol": np.arange(9.0).reshape(3, 3).tolist()}),
        encoding="utf-8")


@pytest.mark.parametrize("refused, provisional, said", [
    (REFUSED, False, True), (REFUSED, True, True), (None, False, False)])
def test_its_figure_and_data_say_so(tmp_path, refused, provisional, said) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from fastmdxplora.analysis.metad_surface import MetadynamicsSurface

    _surface(tmp_path / "simulation", refused=refused, provisional=provisional)
    analysis = MetadynamicsSurface(output_dir=tmp_path / "analysis")
    result = analysis.compute(None)
    fig, ax = plt.subplots()
    analysis.plot(result, ax)
    assert ("(provisional)" in ax.get_title()) is said
    plt.close(fig)
    text = analysis.save_data(result, tmp_path / "s.dat").read_text(encoding="utf-8")
    assert ("# provisional" in text) is said


@pytest.mark.parametrize("refused, settled", [(REFUSED, False), (None, True)])
def test_the_averages_beside_it_are_not_of_a_settled_bias(tmp_path, refused, settled) -> None:
    from fastmdxplora.analysis.reweighted_averages import reweight_results
    from tests.test_reweighted_averages import _Cls, _Result, _write_run

    analysis = _write_run(tmp_path, settled=True)
    (analysis.parent / "simulation" / "metadynamics_surface.json").write_text(
        json.dumps({"provisional": False, "refused": refused}), encoding="utf-8")
    times = np.linspace(1.0, 200.0, 60)
    record = reweight_results(
        {"rmsd": _Result(np.sin(times / 7.0) + 2.0)}, {"rmsd": _Cls((None, "RMSD (nm)"))},
        n_frames=60, frame_times_ps=times, output_dir=analysis)
    assert record["settled"] is settled
