"""25 for a temperature, 10 for a cutoff or a padding and 0.002 for a timestep
passed the form and `--dry-run` with no word (Design & Review, 12-29, section 4)."""

import pytest

from fastmdxplora.advisories import advise, advise_study


def _of(setting, value, **more):
    return [one for one in advise({}, {**more, setting: value}) if one.setting == setting
            and one.about == "unit"]


@pytest.mark.parametrize("setting, value, summary, remedy", [
    ("temperature_K", 25, "25 K is -248 °C.", "For 25 °C, set 298.15."),
    ("temperature_K", 37.0, "37 K is -236 °C.", "For 37 °C, set 310.15."),
    ("temperature_K", 200, "200 K is -73 °C.", "300 to 310 is usual"),
    ("nonbonded_cutoff_nm", 10, "A cutoff of 10 nm is 100 Å.", "For 10 Å, set 1."),
    ("nonbonded_cutoff_nm", 2.5, "A cutoff of 2.5 nm is 25 Å.", "Keep it if it is meant."),
    ("solvent_padding_nm", 12, "A padding of water of 12 nm is 120 Å.", "For 12 Å, set 1.2."),
    ("timestep_fs", 0.002, "A timestep of 0.002 fs is 1,000 times shorter than the usual 2 fs.",
     "For 0.002 ps, set 2."),
    ("timestep_fs", 0.05, "A timestep of 0.05 fs is 40 times shorter than the usual 2 fs.",
     "Keep it if it is meant."),
])
def test_it_is_said_with_the_value_to_set(setting, value, summary, remedy) -> None:
    (one,) = _of(setting, value)
    assert one.summary == summary and remedy in one.remedy


@pytest.mark.parametrize("setting, value", [
    ("temperature_K", 277.0), ("temperature_K", 300.0), ("temperature_K", 500.0),
    ("temperature_K", None), ("temperature_K", True), ("temperature_K", "300"),
    ("temperature_K", float("nan")), ("nonbonded_cutoff_nm", 1.2), ("nonbonded_cutoff_nm", 2.0),
    ("solvent_padding_nm", 1.0), ("solvent_padding_nm", 3.0), ("timestep_fs", 2.0),
    ("timestep_fs", 0.5)])
def test_a_usual_value_has_nothing_said_of_its_unit(setting, value) -> None:
    assert _of(setting, value) == []


def test_a_value_that_would_blow_up_is_never_the_one_to_set() -> None:
    for given in (0.002, 0.005, 0.006, 0.01, 0.05, 0.099):
        (one,) = _of("timestep_fs", given)
        assert ("set" in one.remedy) is (given <= 0.005)


def test_the_box_is_not_advised_for_a_length_in_angstrom() -> None:
    peptide = {"extents_angstrom": [20.0, 12.0, 10.0]}
    both = {"nonbonded_cutoff_nm": 1.2, "solvent_padding_nm": 0.2}
    assert any("padding" in one.as_text() for one in advise(peptide, both))
    found = advise(peptide, {**both, "nonbonded_cutoff_nm": 10})
    assert [one.setting for one in found if one.setting != "npt_steps"] == ["nonbonded_cutoff_nm"]
    assert not _of("nonbonded_cutoff_nm", 10, nonbonded_method="NoCutoff")


def test_the_form_s_preview_says_the_padding(tmp_path) -> None:
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_report_wiring import _make_traj_files

    from fastmdxplora.gui.preview import preview_of_config

    structure = _make_traj_files(tmp_path, n_frames=2) / "simulation" / "topology.pdb"
    said = preview_of_config({"systems": [{"system": str(structure)}],
                              "setup": {"solvent_padding_nm": 12}})
    assert any("12 nm is 120 Å" in one["summary"] for one in said["advisories"]), said


def test_a_swept_one_names_its_runs() -> None:
    found = advise_study({"systems": [{"system": "1UBQ"}],
                          "sweep": {"simulation.temperature_K": [25, 300]}})
    assert any("1 of the 2 runs: 25 K is -248 °C." in one.summary for one in found)
