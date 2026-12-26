"""What a study asks for and would not get is said before it runs.

`production_steps: 0` beside a named analysis ran, analysed nothing and ended
well; `water_sites` failed after the whole simulation, the frames having been
saved without water; and the padding warning took a solute's longest side for
the sphere OpenMM sizes the box from, so it warned of boxes setup built.
"""

from __future__ import annotations

import pytest

from fastmdxplora.advisories import advise
from fastmdxplora.config import ConfigError, refuse_what_can_be_seen


def _config(simulation=None, include=("rmsd",), entry=None, **rest):
    return {"systems": [{"system": "1L2Y", **(entry or {})}],
            "simulation": simulation or {}, "analysis": {"include": list(include)}, **rest}


@pytest.mark.parametrize("config", [
    _config({"production_steps": 0}), _config({"duration_ns": 0}),
    _config({"duration_ns": 5}, entry={"simulation": {"production_steps": 0}}),
    _config(include=["water_sites"]),
    _config({"save_selection": "not water"}, include=["rmsd", "water_sites"]),
    _config(entry={"analysis": {"include": ["water_sites"]}}),
    {**_config(), "analysis": {"include": "rmsd, water_sites"}},
    _config(include=["water_sites"], sweep={"simulation.temperature_K": [300, 310]})])
def test_an_analysis_with_nothing_to_read_is_refused(config) -> None:
    with pytest.raises(ConfigError) as caught:
        refuse_what_can_be_seen(config)
    assert caught.value.refusal.code == "config.option.conflicting"


@pytest.mark.parametrize("config", [
    # Equilibration only, asking for no analysis.
    _config({"production_steps": 0}, include=[]),
    _config({"production_steps": 0}, include_phase=["setup", "simulation"]),
    _config({"production_steps": 0}, exclude_phase=["analysis"]),
    _config({"production_steps": 0}, entry={"simulation": {"duration_ns": 1}}),
    # Another run's frames, or a run's rest.
    _config({"resume_from": "a.chk", "production_steps": 0}),
    {**_config({"production_steps": 0}),
     "analysis": {"include": ["water_sites"], "trajectory": "a.dcd"}},
    {**_config({"duration_ns": 0}), "analysis": {"trajectory": "a.dcd"}},
    _config(include=["water_sites"], include_phase=["analysis"]),
    # Water kept: every atom, or by words this does not judge.
    _config({"save_selection": None}, include=["water_sites"]),
    _config({"save_selection": "all"}, include=["water_sites"]),
    _config({"save_selection": "protein or water"}, include=["water_sites"]),
    # Varied by a sweep.
    _config({"production_steps": 0}, sweep={"simulation.duration_ns": [1, 2]}),
    _config(include=["water_sites"], sweep={"simulation.save_selection": ["all"]}),
    _config()])
def test_what_has_something_to_read_is_not(config) -> None:
    refuse_what_can_be_seen(config)


def _peptide(tmp_path, *beside, hydrogens=True):
    """Ten residues along a diagonal: the sphere wider than any side."""
    def atom(kind, serial, name, residue, chain, number, xyz, element):
        x, y, z = xyz
        return (f"{kind:<6s}{serial:5d}  {name:<3s} {residue:>3s} {chain}{number:4d}    "
                f"{x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00           {element}")

    lines = []
    for i in range(10):
        lines.append(atom("ATOM", i + 1, "CA", "ALA", "A", i + 1, (1.5 * i,) * 3, "C"))
        if hydrogens:
            lines.append(atom("ATOM", i + 1, "H", "ALA", "A", i + 1, (1.5 * i,) * 3, "H"))
    for number, (residue, xyz, element) in enumerate(beside, start=900):
        lines.append(atom("HETATM", number, element, residue, "A", number, xyz, element))
    path = tmp_path / "peptide.pdb"
    path.write_text("\n".join(lines) + "\nEND\n", encoding="utf-8")
    return path


SPHERE_NM = 1.35 * 3 ** 0.5
FAR = (60.0, 60.0, 60.0)


def _said(path, **settings):
    from fastmdxplora.structure_info import count_structure

    return [said for said in advise(count_structure(path),
                                    {"solvent_padding_nm": 1.0, **settings})
            if said.setting == "solvent_padding_nm"]


def test_the_sphere_is_the_one_openmm_sizes_the_box_from(tmp_path) -> None:
    from fastmdxplora.setup.estimate import estimate_system

    def sphere(path, **setup):
        return 2 * estimate_system(path, setup).radius_nm

    assert sphere(_peptide(tmp_path)) == pytest.approx(SPHERE_NM, abs=1e-3)
    assert sphere(_peptide(tmp_path, hydrogens=False)) == pytest.approx(
        SPHERE_NM + 0.14, abs=1e-3)
    watered = _peptide(tmp_path, ("HOH", FAR, "O"))
    assert sphere(watered) == pytest.approx(SPHERE_NM, abs=1e-3)
    assert sphere(watered, keep_water=True) == pytest.approx(6 * 3 ** 0.5, abs=1e-3)


def test_the_padding_is_judged_by_what_setup_keeps(tmp_path) -> None:
    # (2.34 + 1.0) * 0.7071 = 2.36 nm of box: over the 2.20 a 1.0 nm cutoff
    # needs, where its longest side gave 1.66, and under the 2.64 of 1.2 nm.
    alone = _peptide(tmp_path)
    assert not _said(alone, nonbonded_cutoff_nm=1.0)
    assert _said(alone, nonbonded_cutoff_nm=1.2)
    assert advise({"extents_angstrom": [13.5] * 3},
                  {"solvent_padding_nm": 1.0, "nonbonded_cutoff_nm": 1.0})
    watered = _peptide(tmp_path, ("HOH", FAR, "O"))
    assert _said(watered, nonbonded_cutoff_nm=1.2)
    assert not _said(watered, nonbonded_cutoff_nm=1.2, keep_water=True)
    bound = _peptide(tmp_path, ("LIG", FAR, "C"))
    assert not _said(bound, nonbonded_cutoff_nm=1.2)
    assert _said(bound, nonbonded_cutoff_nm=1.2, heterogens="drop")


def test_the_padding_advised_is_enough(tmp_path) -> None:
    import re

    path = _peptide(tmp_path)
    for cutoff in (1.1, 1.13, 1.2):
        (said,) = _said(path, nonbonded_cutoff_nm=cutoff)
        advised = float(re.search(r"to about ([0-9.]+) nm", said.remedy)[1])
        assert not _said(path, nonbonded_cutoff_nm=cutoff, solvent_padding_nm=advised)


@pytest.mark.parametrize("cutoff", [1.0, 1.1, 1.2])
def test_it_says_grow_and_refuse_as_setup_does(tmp_path, cutoff) -> None:
    """The smallest box for any solute is grown to however far it is."""
    from fastmdxplora.setup.estimate import estimate_system

    path = _peptide(tmp_path)
    lines = path.read_text(encoding="utf-8").splitlines()
    for residues in (3, 6, 10):
        path.write_text("\n".join(lines[:2 * residues]) + "\nEND\n", encoding="utf-8")
        for padding in (0.3, 0.5, 0.8, 1.0, 1.3):
            settings = {"nonbonded_cutoff_nm": cutoff, "solvent_padding_nm": padding}
            estimate = estimate_system(path, settings)
            said = _said(path, **settings)
            assert bool(said) is (estimate.grows or estimate.refuses)
            if said:
                assert ("Setup will refuse" in said[0].remedy) is estimate.refuses


def test_a_file_whose_atoms_were_not_read_is_not_judged() -> None:
    assert not advise({"extents_angstrom": [0.0, 0.0, 0.0]},
                      {"solvent_padding_nm": 1.0, "nonbonded_cutoff_nm": 1.0})
