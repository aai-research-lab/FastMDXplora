"""An umbrella window carried on or extended gives all it sampled.

Each piece of a run writes a `COLVAR` of its own, and the recombination read
the first alone: a window killed a tenth of the way and resumed to its end
counted for that tenth.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from fastmdxplora.simulation.umbrella import (
    Cone, UmbrellaPlan, Window, collect_samples, compute_pmf, read_window, wall_bias_by_window)

R = 0.008314462618


def _piece(folder: Path, values, *, step_ps: float = 0.2, ended_at: float | None = None,
           begins_at: float = 0.0, names: str = "time cv restraint.bias") -> None:
    """A piece as a run leaves it: a row every ``step_ps`` from ``begins_at``,
    and the checkpoint's word for how far it got."""
    simulation = folder / "simulation"
    simulation.mkdir(parents=True, exist_ok=True)
    rows = [" ".join(f"{one:.6f}" for one in (begins_at + i * step_ps, *np.atleast_1d(value)))
            for i, value in enumerate(values)]
    (simulation / "COLVAR").write_text(
        f"#! FIELDS {names}\n" + "\n".join(rows) + "\n", encoding="utf-8")
    end = ended_at if ended_at is not None else (len(rows) - 1) * step_ps
    (simulation / "checkpoint.chk").write_bytes(b"x")
    (simulation / "checkpoint.chk.json").write_text(json.dumps(
        {"step": int(end * 500), "finished": ended_at is None, "time_ps": end}),
        encoding="utf-8")


def _coordinate(directory: Path) -> list[float]:
    return [row[1] for row in read_window(directory)[1]]


def test_a_killed_piece_ends_at_the_checkpoint_the_next_began_from(tmp_path) -> None:
    # Rows at 0 to 0.8 ps, the last checkpoint at 0.4: 0.6 and 0.8 ran again.
    _piece(tmp_path, [[0.0, 0], [0.1, 0], [0.2, 0], [9.0, 0], [9.0, 0]], ended_at=0.4)
    _piece(tmp_path / "segment-001", [[0.2, 0], [0.3, 0], [0.4, 0]])
    assert _coordinate(tmp_path) == pytest.approx([0.0, 0.1, 0.2, 0.3, 0.4])


@pytest.mark.parametrize("side", [
    {"step": 200, "timestep_fs": 2.0, "finished": False},       # 2.6.0: no time
    {"step": 200, "timestep_fs": 2.0},                          # nor its end
])
def test_a_checkpoint_from_before_its_time_was_written(tmp_path, side) -> None:
    _piece(tmp_path, [[0.0, 0], [0.1, 0], [0.2, 0], [9.0, 0]], ended_at=0.4)
    (tmp_path / "simulation" / "checkpoint.chk.json").write_text(json.dumps(side))
    _piece(tmp_path / "segment-001", [[0.2, 0], [0.3, 0]])
    assert _coordinate(tmp_path) == pytest.approx([0.0, 0.1, 0.2, 0.3])


def test_a_last_line_cut_short_is_no_value(tmp_path) -> None:
    _piece(tmp_path, [[0.5, 0], [0.6, 0]])
    with (tmp_path / "simulation" / "COLVAR").open("a", encoding="utf-8") as colvar:
        colvar.write("0.400000 0.")
    assert _coordinate(tmp_path) == [0.5, 0.6]


def test_a_window_writes_its_rows_as_it_runs() -> None:
    script = Window(0, 0.4, 1000.0).plumed_lines(["cv: DISTANCE ATOMS=1,2"])
    assert script.index("PRINT") < script.index("FLUSH STRIDE=100")


def test_pieces_are_read_in_the_order_they_ran(tmp_path) -> None:
    _piece(tmp_path, [[0, 0], [1, 0]])
    for index in (10, 2, 1):
        _piece(tmp_path / f"segment-{index:03d}", [[index - 0.5, 0], [index, 0]])
    _piece(tmp_path / "segment-003-stopped-before-its-checkpoint", [[7, 0], [7, 0]])
    assert _coordinate(tmp_path) == [0, 1, 1, 2, 10]


def test_a_run_of_one_piece_is_read_to_its_end_whatever_its_checkpoint_says(tmp_path) -> None:
    _piece(tmp_path, [[0, 0], [1, 0], [2, 0]], ended_at=0.2)
    assert _coordinate(tmp_path) == [0, 1, 2]


def test_the_start_left_out_is_a_share_of_the_whole_window(tmp_path) -> None:
    _piece(tmp_path, [[0, 0]] * 11)
    _piece(tmp_path / "segment-001", [[1, 0]] * 40)
    assert list(collect_samples({0: tmp_path}, equilibration_fraction=0.2)[0]) == [0] + [1] * 39


def test_the_cone_s_wall_is_read_from_every_piece(tmp_path) -> None:
    names = "time cv restraint.bias cone_angle cone.bias"
    _piece(tmp_path, [[0.4, 0, 3, 0.0]] * 3, names=names)
    _piece(tmp_path / "segment-001", [[0.5, 0, 3, 8.0]] * 4, names=names)
    plan = UmbrellaPlan(windows=(Window(0, 0.4, 1000.0),), collective_variable="ligand_distance",
                        cone=Cone(half_angle_deg=30.0, force_constant=1000.0))
    found = wall_bias_by_window({0: tmp_path}, plan, equilibration_fraction=0.0)[0]
    assert list(found["frame_bias_kjmol"]) == [0.0] * 3 + [8.0] * 3
    assert found["bias_kjmol"] == pytest.approx(4.0)


def test_resumed_windows_recover_a_known_free_energy(tmp_path) -> None:
    """Windows killed in a state the rest of the run left: the first piece
    alone gives another curve, the whole one the right one."""
    kt, k, slope, centres = R * 300.0, 2000.0, 20.0, [0.3, 0.35, 0.4, 0.45, 0.5]
    plan = UmbrellaPlan(windows=tuple(Window(i, c, k) for i, c in enumerate(centres)),
                        collective_variable="torsion", minimum_samples=50)
    rng = np.random.default_rng(3)
    for index, centre in enumerate(centres):
        run, wide = tmp_path / str(index), (kt / k) ** 0.5
        early = rng.normal(centre + 3 * slope / k, wide, 600)     # not there yet
        late = rng.normal(centre - slope / k, wide, 20_000)       # the free energy's own
        _piece(run, early[:, None], names="time cv", ended_at=599 * 0.2)
        _piece(run / "segment-001", late[:, None], names="time cv")
    directories = {i: tmp_path / str(i) for i in range(5)}

    def fitted() -> float:
        found = compute_pmf(collect_samples(directories, equilibration_fraction=0.2), plan,
                            temperature_K=300.0, bootstrap_resamples=0)["pmf"]
        x = np.array(found["coordinate"], float)
        y = np.array([np.nan if v is None else v for v in found["free_energy_kjmol"]], float)
        held = np.isfinite(y) & (x > 0.31) & (x < 0.49)
        return float(np.polyfit(x[held], y[held], 1)[0])

    assert fitted() == pytest.approx(slope, abs=2.0)


def test_an_extended_window_says_what_it_is_part_of(tmp_path) -> None:
    from fastmdxplora.simulation.extending import _of_several_runs
    from fastmdxplora.simulation.resume import _the_free_energy_it_is_part_of

    study = tmp_path / "study"
    window = study / "runs" / "window-01"
    (window / "simulation").mkdir(parents=True)
    (study / "batch_manifest.json").write_text(json.dumps(
        {"planned": [{"run_id": "window-01"}]}), encoding="utf-8")
    assert _the_free_energy_it_is_part_of(window) == {}         # a plain run of a study
    (window / "simulation" / "umbrella_window.json").write_text("{}", encoding="utf-8")
    assert _the_free_energy_it_is_part_of(window) == {}         # nothing recombined yet
    (study / "pmf.json").write_text("{}", encoding="utf-8")
    said = _the_free_energy_it_is_part_of(window)["free_energy_owed"]
    assert f"fastmdx resume {study}" in said and "simulates nothing more" in said
    (study / "pmf.json").write_text('{"refused": "No sampling from window 2."}')
    said = _the_free_energy_it_is_part_of(window)["free_energy_owed"]
    assert "no free energy so far" in said and "nothing more" not in said
    assert "recombines an umbrella study" in str(_of_several_runs(study))


def test_a_window_s_own_analyses_find_the_study_s_curve(tmp_path) -> None:
    from fastmdxplora.analysis.pmf import PMF

    study = tmp_path / "study"
    of_a_window = PMF(output_dir=study / "runs" / "window-01" / "analysis")
    assert of_a_window._pmf_path() is None
    study.mkdir()
    (study / "pmf.json").write_text("{}", encoding="utf-8")
    assert of_a_window._pmf_path() == study / "pmf.json"
    # A study beside another's curve does not take it.
    assert PMF(output_dir=study / "a" / "b" / "analysis")._pmf_path() is None
