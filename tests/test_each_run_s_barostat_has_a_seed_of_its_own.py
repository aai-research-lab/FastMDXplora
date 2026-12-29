"""The volume moves of a run come from a seed of its own.

OpenMM keeps one stream of random numbers for every barostat of a process and
seeds it when a context is made with one. A run's barostat joins a context
that already exists, and the renewal put the stream back where every process
starts it: replicas with different seeds began with the same volume moves.
Each run here is a process of its own, as a study's runs are.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from fastmdxplora.report.methods import methods_paragraphs

pytest.importorskip("openmm")

_ONE_RUN = """
import json, sys
from pathlib import Path
from fastmdxplora.simulation.runner import run_simulation
from tests._the_phase import a_prepared_water_box

root, asked = Path(sys.argv[1]), json.loads(sys.argv[2])
root.mkdir(parents=True, exist_ok=True)
result = run_simulation(**a_prepared_water_box(root), output_dir=str(root / "out"),
                        minimize=False, platform="CPU", barostat_frequency=1,
                        trajectory_interval_steps=1, **asked)
import mdtraj
box = mdtraj.load(str(result.trajectory), top=str(result.topology)).unitcell_volumes
(root / "said.json").write_text(json.dumps({
    "volumes": [float(v) for v in box],
    "resolved": {k: result.resolved.get(k) for k in ("barostat_seed", "random_seed")}}))
"""

_NPT = {"nvt_steps": 5, "npt_steps": 0, "production_steps": 25, "ensemble": "npt"}


def _run(root: Path, **asked) -> dict:
    done = subprocess.run([sys.executable, "-c", _ONE_RUN, str(root),
                           json.dumps({**_NPT, **asked})],
                          capture_output=True, text=True, timeout=300,
                          cwd=Path(__file__).resolve().parents[1])
    assert done.returncode == 0, done.stderr[-3000:]
    # Not from what it printed: MDTraj's reader prints from C, which may come last.
    return json.loads((root / "said.json").read_text())


def _changes(run: dict) -> list[float]:
    return [round(b - a, 4) for a, b in zip(run["volumes"], run["volumes"][1:])]


@pytest.fixture(scope="module")
def runs(tmp_path_factory) -> dict:
    root = tmp_path_factory.mktemp("seeds")
    return {"one": _run(root / "one", random_seed=1),
            "one again": _run(root / "again", random_seed=1),
            "two": _run(root / "two", random_seed=2),
            "none": _run(root / "none"),
            "none again": _run(root / "none-again")}


def test_runs_of_two_seeds_have_volume_moves_of_their_own(runs):
    assert any(_changes(runs["one"])), "no volume move was accepted"
    assert _changes(runs["one"])[:10] != _changes(runs["two"])[:10]


def test_runs_given_no_seed_do_too(runs):
    assert _changes(runs["none"])[:10] != _changes(runs["none again"])[:10]
    assert runs["none"]["resolved"]["barostat_seed"] \
        != runs["none again"]["resolved"]["barostat_seed"]


def test_one_seed_repeats_them(runs):
    assert _changes(runs["one"])[:10] == _changes(runs["one again"])[:10]
    assert runs["one"]["resolved"] == runs["one again"]["resolved"]
    assert runs["one"]["resolved"]["barostat_seed"] is not None


def test_the_seed_is_worked_out_from_the_run_s_and_is_not_it():
    from fastmdxplora.simulation.runner import _LARGEST_SEED, the_barostat_s_seed

    seeds = [the_barostat_s_seed(n) for n in range(1, 200)]
    assert len(set(seeds)) == len(seeds)
    assert all(1 <= seed < _LARGEST_SEED for seed in seeds)
    assert all(seed != n for n, seed in enumerate(seeds, start=1))
    assert the_barostat_s_seed(11) == seeds[10]


@pytest.mark.parametrize("written_at", ["nvt", "npt"])
def test_runs_from_one_checkpoint_have_moves_of_their_own(tmp_path, written_at):
    """A checkpoint written at constant volume holds the stream every process
    starts with, and one at constant pressure gives every seed one stream."""
    first = _run(tmp_path / "first", random_seed=1, ensemble=written_at,
                 checkpoint_interval_steps=25)
    checkpoint = str(next((tmp_path / "first").rglob("*.chk")))
    on = {name: _run(tmp_path / name, random_seed=seed, nvt_steps=0,
                     resume_from=checkpoint)
          for name, seed in (("one", 1), ("one-again", 1), ("two", 2))}
    assert any(_changes(on["one"])), "no volume move was accepted"
    assert _changes(on["one"])[:10] != _changes(on["two"])[:10]
    assert _changes(on["one"])[:10] == _changes(on["one-again"])[:10]
    # Nor the first piece's moves over again.
    assert _changes(on["one"])[:10] != _changes(first)[:10]
    assert on["one"]["resolved"]["barostat_seed"] not in (
        None, first["resolved"]["barostat_seed"], on["two"]["resolved"]["barostat_seed"])


def test_a_stopped_run_s_log_has_the_seed(tmp_path):
    run = _run(tmp_path / "run")
    log = next((tmp_path / "run").rglob("simulation.log")).read_text(encoding="utf-8")
    assert f"Barostat seed: {run['resolved']['barostat_seed']}" in log


def test_only_a_run_with_a_barostat_records_one(runs, tmp_path):
    assert runs["one"]["resolved"]["barostat_seed"] is not None
    run = _run(tmp_path / "nvt", random_seed=1, ensemble="nvt")
    assert run["resolved"]["barostat_seed"] is None
    assert not any(_changes(run))


@pytest.mark.parametrize("asked, said", [
    ({"random_seed": 7}, "seed of their own, 1234, worked out from the random seed."),
    ({}, "seed of their own, 1234, chosen by the run."),
])
def test_the_methods_say_the_seed(asked, said):
    text = methods_paragraphs(Path("study"), {}, {
        "parameters": {"ensemble": "npt", **asked},
        "resolved": {"ensemble": "npt", "barostat_seed": 1234}})
    assert said in " ".join(text.split())


def test_the_methods_name_the_checkpoint_and_the_later_pieces():
    text = methods_paragraphs(Path("study"), {}, {
        "parameters": {"ensemble": "npt", "random_seed": 7, "nvt_steps": 0,
                       "npt_steps": 0, "minimize": False,
                       "resume_from": "/elsewhere/first/simulation/checkpoint.chk"},
        "resolved": {"ensemble": "npt", "barostat_seed": 1234}}, extended=(2.0, 3))
    assert ("seed of their own, 1234, worked out from the random seed and the "
            "checkpoint the run started from; each later piece had another.") in " ".join(
                text.split())


def test_no_later_piece_at_constant_volume_is_given_one():
    """Its barostat acted while it equilibrated, in the first piece alone."""
    text = methods_paragraphs(Path("study"), {}, {
        "parameters": {"ensemble": "nvt", "random_seed": 7},
        "resolved": {"ensemble": "nvt", "barostat_seed": 1234}}, extended=(2.0, 3))
    assert "1234, worked out from the random seed." in " ".join(text.split())
