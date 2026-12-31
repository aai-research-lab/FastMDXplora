"""Words of the reports that a referee stumbled on: one contradicts the line
beside it, says a thing twice, or speaks of what this run did not have."""

from __future__ import annotations

import numpy as np
import pytest


def _energy(moving: float) -> np.ndarray:
    return (-30000.0 + np.linspace(0.0, moving, 200)
            + np.random.default_rng(1).normal(0, 5, 200))


@pytest.mark.parametrize("biased", [False, True])
def test_a_bias_is_named_only_where_there_was_one(biased) -> None:
    from fastmdxplora.report.convergence import assess_run

    found = assess_run({"potential_energy": _energy(400.0)}, duration_ns=0.1, n_atoms=1500,
                       biased=biased)
    [said] = [one for one in found["findings"] if "potential energy's trend" in one]
    assert ("bias" in said) is biased
    assert "is the system relaxing in some part of the run" in said


@pytest.mark.parametrize("case", [
    "a trend", "none", "not judged", "a biased run", "another file's frames", "no other yes"])
def test_a_yes_beside_a_trend_of_the_energy_says_what_it_is_of(tmp_path, case, monkeypatch) -> None:
    from fastmdxplora.report import document
    from fastmdxplora.report.convergence import assess_run
    from fastmdxplora.simulation import sampling_ask

    rmsd = (np.linspace(0.1, 0.9, 200) if case == "no other yes"
            else np.random.default_rng(2).normal(0.2, 0.01, 200))
    monkeypatch.setattr(document, "_assess_this_run", lambda root: assess_run(
        {"rmsd": rmsd, "potential_energy": _energy(0.0 if case == "none" else 400.0)},
        duration_ns=None if case == "not judged" else 0.1, n_atoms=1500))
    if case == "a biased run":
        monkeypatch.setattr(document, "biased_by", lambda root: "metadynamics")
    if case == "another file's frames":
        monkeypatch.setattr(sampling_ask, "made_elsewhere", lambda root: True)
    section = document._convergence_section(tmp_path)
    assert ("| yes |" in section) is (case != "no other yes")
    assert ("said of that observable alone" in section) is (case == "a trend")


@pytest.mark.parametrize("script, biased", [
    ("cv: DISTANCE ATOMS=1,2\nPRINT ARG=cv\n", False),
    ("cv: DISTANCE ATOMS=1,2\nr: RESTRAINT ARG=cv AT=1 KAPPA=100\n", True),
    ("cv: DISTANCE ATOMS=1,2\no: OPES_METAD ARG=cv BARRIER=30\n", True)])
def test_the_energy_s_words_ask_whether_the_study_s_own_run_was_biased(
        tmp_path, script, biased, monkeypatch) -> None:
    """The energy is the study's own, whatever frames were analysed."""
    from fastmdxplora.report import convergence, document
    from fastmdxplora.report.reweighted import its_run_was_biased

    (tmp_path / "simulation").mkdir()
    (tmp_path / "simulation" / "plumed.dat").write_text(script)
    assert its_run_was_biased(tmp_path) is biased
    asked = {}
    monkeypatch.setattr(convergence, "assess_run", lambda series, **given: asked.update(given) or {
        "observables": {}, "findings": [], "checks": []})
    (tmp_path / "simulation" / "energy.csv").write_text(
        '#"Step","Time (ps)","Potential Energy (kJ/mole)","Temperature (K)"\n'
        + "".join(f"{i},{i}.0,{-30000.0 - i},300.0\n" for i in range(50)))
    document._assess_this_run(tmp_path)
    assert asked["biased"] is biased


@pytest.mark.parametrize("yes, thin, said", [
    (1, 1, "1 had equilibrated (its mean not determined)"),
    (2, 2, "2 had equilibrated (their means not determined)"),
    (3, 1, "3 had equilibrated (the mean of 1 of them not determined)"),
    (3, 2, "3 had equilibrated (the means of 2 of them not determined)")])
def test_how_many_means_are_not_determined(tmp_path, monkeypatch, yes, thin, said) -> None:
    from fastmdxplora.report import document

    rows = [{"equilibrated": True, "determined": i >= thin} for i in range(yes)]
    rows.append({"equilibrated": False, "determined": False})
    monkeypatch.setattr(document, "_assess_this_run", lambda root: {
        "observables": dict(enumerate(rows))})
    assert said in document._how_many_equilibrated(tmp_path)


LONGER = ("The hills and the trajectory are on disk, so the check can be made again on a longer "
          "run without repeating this one.")
COLVAR = ("Whether it crossed is told from the COLVAR file that PLUMED writes beside the hills: "
          "with that file in place, the check can be made again.")


@pytest.mark.parametrize("reasons, no_trajectory, said", [
    (1, False, "Sampling for longer is the remedy. " + LONGER),
    (2, False, "Sampling for longer is the remedy for both. " + LONGER),
    (3, False, "Sampling for longer is the remedy for all three. " + LONGER),
    (1, True, COLVAR),
    (2, True, "Sampling for longer is the remedy for the first. " + COLVAR),
    (3, True, "Sampling for longer is the remedy for the first two. " + COLVAR)])
def test_the_remedy_is_for_as_many_reasons_as_there_are(reasons, no_trajectory, said) -> None:
    from fastmdxplora.simulation.metad_surface import _what_mends

    assert _what_mends(reasons, no_trajectory=no_trajectory, one_state=False) == said


def test_a_whole_refusal_offers_what_mends_it(tmp_path) -> None:
    from fastmdxplora.simulation.metad_surface import compute_surface
    from tests.test_metad_surface import _grid, _hills_reaching, _hills_that_settle, _written

    settled, _visited = _hills_that_settle(tmp_path / "settled")
    refused = compute_surface(settled, None)["refused"]
    assert refused.endswith("\n\n" + COLVAR) and "longer" not in refused
    once = np.r_[np.full(50, -1.0), np.full(50, 1.0)]
    assert compute_surface(settled, once)["refused"].endswith(
        "\n\nSampling for longer is the remedy. " + LONGER)
    grid = _grid()
    one_well = _written(tmp_path, _hills_reaching(20.0 * (grid - grid.mean()) ** 2, grid), "ONE")
    single = compute_surface(one_well, np.random.default_rng(0).uniform(
        grid[0], grid[-1], 4000))["refused"]
    assert "single minimum" in single
    assert "Where the system has one state alone along this coordinate, no length" in single


@pytest.mark.parametrize("script, unit", [
    ("cv: DISTANCE ATOMS=1,2\n", "nm"), ("cv: TORSION ATOMS=1,2,3,4\n", "rad"),
    ("cv: COORDINATION GROUPA=1 GROUPB=2 R_0=0.5\n", None),
    ("cv: GYRATION ATOMS=1-4\n", "nm"), ("cv: GYRATION ATOMS=1-4 TYPE=KAPPA2\n", None),
    ("cv: RMSD REFERENCE=a.pdb TYPE=OPTIMAL\n", "nm"),
    ("cv: RMSD REFERENCE=a.pdb TYPE=OPTIMAL SQUARED\n", None),
    ("cv: TORSION ATOMS=1,2,3,4 COSINE\n", None),
    ("UNITS LENGTH=A\ncv: DISTANCE ATOMS=1,2\n", None)])
def test_a_wall_s_unit_is_that_of_what_plumed_computes(tmp_path, script, unit) -> None:
    from fastmdxplora.report.biasing import bias_of, unit_of

    (tmp_path / "plumed.dat").write_text(script)
    assert unit_of("cv", bias_of(tmp_path)) == unit


def test_what_the_weights_hold_is_said_once_in_an_analysis_s_line(tmp_path) -> None:
    from fastmdxplora.report.reweighted import reweighted_line

    item = {"analysis": "rg", "raw_mean": 1.0, "reweighted_mean": 1.1, "shift_percent": 10.0,
            "not_a_measurement": "30 weight-concentration effective frames, correlated over 10 "
                                 "frames, hold about 3 independent samples."}
    record = {"applies": True, "n_frames": 200, "effective_sample_size": 30.0,
              "independent_samples": 3.0, "quantities": [item]}
    assert reweighted_line(record, "rg", tmp_path).count("independent samples.") == 1
    assert reweighted_line(record, "rg", tmp_path).count("30 weight-concentration") == 1
    del item["not_a_measurement"]
    assert "30 weight-concentration effective frames of 200" in reweighted_line(
        record, "rg", tmp_path)


def test_replicas_are_said_to_be_so_once_and_their_errors_not_mended_by_a_spread(tmp_path) -> None:
    from fastmdxplora.batch.compare import _across_the_replicas
    from tests.test_aggregate import _campaign, _member

    axis = "simulation.random_seed"
    members = [_member(tmp_path, f"r{i}", mean, error, sweep={axis: i})
               for i, (mean, error) in enumerate([(0.10, 0.0005), (0.12, 0.0005), (0.14, None)])]
    text = "\n".join(_across_the_replicas(_campaign(tmp_path, members, {axis: []})))
    assert "These runs are replicas that differ only by random seed, so they are repeats" in text
    assert "the members" not in text
    assert "are too tight. Nor does the spread take their place. 1 of the 3" in text


def test_a_bias_that_could_not_be_undone_is_not_ok() -> None:
    """"Not reweighted", and beneath it "reweighted ok"."""
    from fastmdxplora.analysis import analyze as phase
    from fastmdxplora.analysis.base import AnalysisResult

    for applies, status in ((False, "skipped"), (True, "ok")):
        row = phase._row_status(AnalysisResult(name="reweighted", status="ok",
                                               data={"applies": applies}))
        assert row == status
    assert phase._row_status(AnalysisResult(name="rmsd", status="error")) == "error"
