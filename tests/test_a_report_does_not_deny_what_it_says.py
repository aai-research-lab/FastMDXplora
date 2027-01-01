"""Sentences of a report that its own page, or the run, contradicted."""

import json

import numpy as np

from fastmdxplora.report.context import PhaseContext


def test_a_water_model_the_methods_name_is_not_missing() -> None:
    from fastmdxplora.report.methods import missing_from_methods

    def gaps(files):
        return missing_from_methods({"n_atoms_solvated": 9000, "resolved_forcefield": {
            "xmls": files, "water_model": None}}, {"integrator": "langevin_middle",
                                                   "pressure_bar": 1.0})

    assert gaps(["charmm36_2024.xml", "charmm36_2024/water.xml"]) == []
    assert gaps(["charmm36_2024.xml"]) == ["water model"]


def test_settings_a_later_piece_recorded_are_given_and_said_to_be_its_own(tmp_path) -> None:
    from fastmdxplora.report.document import _methods_section

    (tmp_path / "simulation").mkdir()
    for number in (1, 2):
        piece = tmp_path / f"segment-{number:03d}" / "simulation"
        piece.mkdir(parents=True)
        (piece / "simulation_parameters.json").write_text(json.dumps(
            {"parameters": {"temperature_K": 310.0, "timestep_fs": 2.0, "duration_ns": 0.02,
                            "minimize": False, "nvt_steps": 0, "resume_from": "checkpoint.chk"},
             "resolved": {"npt_steps": 0}}))
    said = _methods_section(tmp_path, PhaseContext(simulation_present=True)).replace("\\", "")
    assert "parameters were not recorded" not in said
    assert "**temperature_K**: `310.0`" in said
    # Nor a piece's length as the study's, or that nothing was minimised.
    assert "0.02" not in said
    for own in ("minimize", "nvt", "npt", "resume_from"):
        assert f"**{own}" not in said, said


def test_a_trend_of_the_energy_is_not_put_down_to_the_integration() -> None:
    from fastmdxplora.report.convergence import assess_run

    energy = -30000.0 + np.linspace(0.0, 400.0, 200) + np.random.default_rng(1).normal(0, 5, 200)
    found = assess_run({"potential_energy": energy}, duration_ns=0.1, n_atoms=1500)
    [said] = [one for one in found["findings"] if "potential energy's trend" in one]
    assert "Under a thermostat, energy lost by the integration does not show there" in said and "check the timestep" not in said


def test_windows_that_all_strayed_are_not_said_to_be_some(tmp_path) -> None:
    from fastmdxplora.report.biasing import windows_method_said

    windows = []
    for index in (0, 1):
        folder = tmp_path / f"window-{index:02d}"
        (folder / "simulation").mkdir(parents=True)
        (folder / "simulation" / "umbrella.plumed").write_text("")
        (folder / "simulation" / "plumed.dat").write_text(
            "cv: DISTANCE ATOMS=1,2\n"
            f"restraint: RESTRAINT ARG=cv AT={0.5 + 0.1 * index} KAPPA=1000\n")
        (folder / "simulation" / "topology.pdb").write_text(
            "ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00  0.00           C\n"
            "ATOM      2  CA  ALA A   2       3.800   0.000   0.000  1.00  0.00           C\n")
        windows.append((folder.name, folder))
    strayed = [{"window": i, "centre": 0.5 + 0.1 * i, "sampled_at": 0.4} for i in (0, 1)]
    assert "No window stayed about its centre" in " ".join(
        windows_method_said(windows, {"drifted": strayed}))
    assert "Not every window stayed" in " ".join(
        windows_method_said(windows, {"drifted": strayed[:1]}))
