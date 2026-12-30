"""What a report says of the frames of a biased run: that their means are the
biased trajectory's, that a pull may not have moved the system, and no remedy
that the software refuses."""

import json

import numpy as np
import pytest

from fastmdxplora.report.document import (
    _convergence_section,
    _findings_notes,
    _what_more_sampling_needs,
    _what_the_run_supports,
)
from fastmdxplora.report.reweighted import OF_BIASED_FRAMES, biased_by, reweighted_line
from fastmdxplora.simulation.sampling_ask import sampling_asked_for

MARKER = {"metadynamics": "metadynamics.plumed", "steered": "steered.plumed",
          "umbrella": "umbrella.plumed"}
MEAN = {"mean": 0.25, "standard_error": 0.004, "effective_samples": 53.0, "discard": 12,
        "unit": "nm", "equilibrated": True, "n_frames": 400}


def _study(root, method=None, **parameters):
    simulation, rg = root / "simulation", root / "analysis" / "rg"
    simulation.mkdir(parents=True)
    rg.mkdir(parents=True)
    (simulation / "simulation_parameters.json").write_text(json.dumps({"parameters": parameters}))
    if method:
        (simulation / MARKER[method]).write_text("")
    noise = np.random.default_rng(1).normal(1.0, 0.02, 400)
    (rg / "rg.dat").write_text("".join(f"{v:.5f}\n" for v in noise))
    (rg / "options.json").write_text(json.dumps({"analysis": "rg", "findings": {"mean": {
        "shortfall": {"more_ns": 4.8, "target_independent": 10}}}}))
    return root


@pytest.mark.parametrize("method", ["metadynamics", "steered", "umbrella"])
def test_every_place_that_gives_the_means_says_whose_they_are(tmp_path, method) -> None:
    from fastmdxplora.report.slides import _findings_bullets

    root = _study(tmp_path, method)
    said = OF_BIASED_FRAMES[method]
    summary = _what_the_run_supports(root)
    # Beside the counts, not in their place.
    assert summary.startswith(said) and "assessed" in summary
    assert f"**{said}** A yes under equilibrated says" in _convergence_section(root)
    assert said in _findings_bullets(root)
    # An error of the biased frames' own mean, in no place but the window's.
    [row] = [one for one in _convergence_section(root).splitlines() if one.startswith("| Rg")
             or one.startswith("| rg") or one.startswith("| Radius")]
    [bullet] = [one for one in _findings_bullets(root) if one.startswith("rg:")]
    own = method != "umbrella"
    assert ("of the biased frames" in row) is own and ("of the biased frames" in bullet) is own
    assert ("\u00b1" in bullet) is not own, bullet


def test_an_unbiased_run_is_said_as_before(tmp_path) -> None:
    root = _study(tmp_path)
    assert "equilibrated" in _what_the_run_supports(root)
    assert "was biased" not in _convergence_section(root)


@pytest.mark.parametrize("biased, said, error", [
    ("metadynamics", "Mean over the frames of the biased run: 0.2500 nm, each counted alike", False),
    ("steered", "Mean over the frames of the pull: 0.2500 nm, each counted alike", False),
    ("umbrella", "Mean over the equilibrated part of the run: 0.2500 \u00b1 0.0040 nm", True),
    (None, "Mean over the equilibrated part of the run: 0.2500 \u00b1 0.0040 nm", True)])
def test_a_biased_mean_has_no_error_beside_the_reweighted_one(biased, said, error) -> None:
    note = _findings_notes({"mean": MEAN}, biased=biased)[0]
    assert note.startswith(said), note
    assert ("\u00b1" in note) is error


def test_less_than_one_sample_is_no_equilibrium_average() -> None:
    record = {"n_frames": 400, "effective_sample_size": 20.0, "independent_samples": 0.6,
              "quantities": [{"analysis": "rg", "reweighted_mean": 7.194, "raw_mean": 3.1}]}
    line = reweighted_line(record, "rg")
    assert "No reweighted mean is given" in line and "7.194" not in line
    line = reweighted_line({**record, "independent_samples": 3.0}, "rg")
    assert ", the equilibrium average, from too few independent samples to rely on, rec" in line
    held = {"walls": [{"side": "upper", "along": "outside", "at": None, "frames_past": None}]}
    line = reweighted_line({**record, "independent_samples": 3.0, "provenance": held}, "rg")
    assert "as it was held (see the table), from too few independent samples" in line
    line = reweighted_line({**record, "independent_samples": 12.0}, "rg")
    assert "7.194" in line and ", the equilibrium average, recovered" in line


@pytest.mark.parametrize("method", ["metadynamics", "steered"])
def test_no_extension_is_offered_of_a_run_that_cannot_be_carried_on(tmp_path, method) -> None:
    assert sampling_asked_for(_study(tmp_path / "plain")) is not None
    root = _study(tmp_path / "biased", method)
    assert sampling_asked_for(root) is None
    assert _what_more_sampling_needs(root) == ""


def test_a_script_of_one_s_own_that_lays_hills_is_biased(tmp_path) -> None:
    root = _study(tmp_path, plumed="METAD ARG=x")
    assert biased_by(root) is None
    (root / "simulation" / "HILLS").write_text("#! FIELDS time x sigma_x height biasf\n")
    assert biased_by(root) == "metadynamics"


def test_a_trajectory_from_elsewhere_is_not_biased_by_the_study_it_is_read_in(tmp_path) -> None:
    root = _study(tmp_path / "study", "metadynamics")
    (root / "simulation" / "production.dcd").write_bytes(b"0")
    (tmp_path / "theirs.dcd").write_bytes(b"1")
    assert biased_by(root) == "metadynamics"
    (root / "analysis" / "analysis_manifest.json").write_text(json.dumps({
        "trajectory_input": str(tmp_path / "theirs.dcd"),
        "trajectory_read_at": str(tmp_path / "theirs.dcd"),
        "analysed_in": str(root / "analysis")}))
    assert biased_by(root) is None and sampling_asked_for(root, ran_elsewhere=True) is not None
    from fastmdxplora.report.document import _made_from_elsewhere

    # Said on the report, not in the terminal alone.
    assert "Whether that bias acted on those frames is not known" in _made_from_elsewhere(root)
    # A copy in the study's folder, water taken out, is the study's.
    (root / "dry.dcd").write_bytes(b"2")
    (root / "analysis" / "analysis_manifest.json").write_text(json.dumps({
        "trajectory_input": "dry.dcd", "trajectory_read_at": str(root / "dry.dcd"),
        "analysed_in": str(root / "analysis")}))
    assert biased_by(root) == "metadynamics"
    said = _made_from_elsewhere(root)
    assert "another file in its folder" in said and "not known" not in said
    # Through a link to the study as well.
    (tmp_path / "link").symlink_to(root, target_is_directory=True)
    assert biased_by(tmp_path / "link") == "metadynamics"
    # One in it to another's trajectory is another's.
    (root / "linked.dcd").symlink_to(tmp_path / "theirs.dcd")
    record = root / "analysis" / "analysis_manifest.json"
    was = record.read_text()
    record.write_text(was.replace("dry.dcd", "linked.dcd"))
    assert biased_by(root) is None
    record.write_text(was)
    # And once the study is renamed, by what its record says of where it was.
    assert biased_by(root.rename(tmp_path / "renamed")) == "metadynamics"


def test_a_spring_beside_the_hills_still_holds_the_system(tmp_path) -> None:
    from fastmdxplora.report.reweighted import still_held

    simulation = tmp_path / "simulation"
    simulation.mkdir()
    (simulation / "plumed.dat").write_text(
        "d: DISTANCE ATOMS=1,2\nMETAD ARG=d SIGMA=0.1 HEIGHT=1 PACE=50\n"
        "RESTRAINT ARG=d AT=1.0 KAPPA=200\n")
    said = still_held(tmp_path, {"n_frames": 40, "provenance": {"walls": []}})
    assert said == "The run had PLUMED's RESTRAINT beside the hills"
    (simulation / "plumed.dat").write_text("d: DISTANCE ATOMS=1,2\nMETAD ARG=d SIGMA=0.1\n")
    assert still_held(tmp_path, {"n_frames": 40, "provenance": {"walls": []}}) is None


def test_a_script_of_one_s_own_is_told_that_it_starts_again(tmp_path) -> None:
    said = _what_more_sampling_needs(_study(tmp_path, plumed="PRINT ARG=x"))
    assert "4.8 ns more production" in said and "cannot be carried on" in said
    assert "resume_from" not in said


@pytest.mark.parametrize("kind, start, stop, ran_ns, began, ended, work, stored", [
    # The real one: 0.998 of the native contacts, the centre at 0.6.
    ("DISTANCE", 1.0, 0.6, 0.01, 0.99944, 0.997923, 38.235, True),
    ("DISTANCE", 1.0, 0.6, 0.01, 0.99944, 0.62, 38.235, False),
    # Half of the pull, followed exactly.
    ("DISTANCE", 1.0, 3.0, 0.005, 1.0, 2.0, 20.0, False),
    # Across the seam of a turn, where PLUMED writes 3.456 rad as -2.827.
    ("TORSION", 2.967, 3.491, 0.01, 2.967, -2.827, 10.0, False),
    ("TORSION", -2.967, -3.316, 0.01, -2.967, 2.967, 10.0, False)])
def test_where_a_pull_left_the_system_is_said(
        tmp_path, kind, start, stop, ran_ns, began, ended, work, stored) -> None:
    from fastmdxplora.report.biasing import bias_of, pull_said

    atoms = "1,2" if kind == "DISTANCE" else "1,2,3,4"
    (tmp_path / "plumed.dat").write_text(
        f"# Generated by FastMDXplora\ncv: {kind} ATOMS={atoms}\n"
        f"MOVINGRESTRAINT ARG=cv STEP0=0 AT0={start} KAPPA0=500 STEP1=5000 AT1={stop} "
        "KAPPA1=500\n")
    (tmp_path / "topology.pdb").write_text("".join(
        f"ATOM  {i:5d}  CA  ALA A{i:4d}    {3.8 * i:8.3f}   0.000   0.000  1.00  0.00           C\n"
        for i in range(1, 5)))
    record = {"from": began, "to": ended, "requested_to": stop, "work_kjmol": work}
    (tmp_path / "steered_work.json").write_text(json.dumps(record))
    said = pull_said(bias_of(tmp_path), timestep_fs=2.0, plumed="2.9.2", ran_ns=ran_ns)
    assert "The system went from" in said and f"{work:.1f} kJ/mol of work" in said
    assert ("the restraint's spring held" in said) is stored
    if stored:
        assert "spring held 39.6 kJ/mol" in said
    (tmp_path / "steered_work.json").write_text(json.dumps({**record, "to": float("nan")}))
    assert "The system went" not in pull_said(
        bias_of(tmp_path), timestep_fs=2.0, plumed="2.9.2", ran_ns=ran_ns)


def test_the_methods_say_which_states_metadynamics_empties(tmp_path) -> None:
    from pathlib import Path

    import fastmdxplora.report.methods as methods

    text = " ".join(Path(methods.__file__).read_text(encoding="utf-8").split())
    assert "a deep state is visited" in text and "filled early is visited" not in text


def test_frames_of_another_run_are_not_reweighted_with_this_one_s_bias(
        tmp_path, monkeypatch) -> None:
    """A foreign trajectory analysed in a metadynamics study's folder was given a
    "Reweighted mean, the equilibrium average" from that study's hills."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_report_wiring import _make_traj_files

    from fastmdxplora.analysis import reweighted_averages
    from fastmdxplora.orchestrator import FastMDXplora

    other = _make_traj_files(tmp_path / "other", n_frames=12) / "simulation"
    (other / "production.dcd").rename(other / "theirs.dcd")
    asked = []
    monkeypatch.setattr(reweighted_averages, "reweight_results",
                        lambda *a, **k: asked.append(k["output_dir"]))
    for name, named, times in (
            ("own", {}, 1), ("foreign", {"trajectory": str(other / "theirs.dcd"),
                                         "topology": str(other / "topology.pdb")}, 1)):
        study = _make_traj_files(tmp_path / name, n_frames=12)
        FastMDXplora(system=str(study / "simulation" / "topology.pdb"), output_dir=study).explore(
            include_phase=["analysis"], options={"analysis": {"include": ["rg"], **named}})
        assert len(asked) == times
