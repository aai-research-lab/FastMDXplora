"""The Methods give the definition behind each number, and what to cite."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fastmdxplora.report.definitions import definitions_said, ions_said, references_said
from fastmdxplora.report.methods import methods_paragraphs


def _recorded(root: Path, name: str, options: dict, selection="protein", **findings) -> Path:
    folder = root / "analysis" / name
    folder.mkdir(parents=True)
    (folder / "options.json").write_text(json.dumps(
        {"selection": selection, "options": options, "findings": findings}))
    return root


@pytest.mark.parametrize("name, options, said", [
    ("rmsd", {"ref": 0, "align": True}, "RMSD was taken over `protein` from the first frame "
     "analysed, after fitting each frame onto it by the same atoms."),
    ("rmsd", {"ref": 9, "align": False}, "from frame 10 of those analysed, with "
     "no fit."),
    ("rmsd", {"ref": -1, "align": True}, "from the last frame analysed"),
    ("rg", {"mass_weighted": False, "by_chain": True},
     "each atom counted alike, and for each chain by itself."),
    ("sasa", {"probe_radius": 0.12, "n_sphere_points": 480},
     "by the Shrake-Rupley method, with MDTraj's atomic radii, a probe of 0.12 nm and 480 points to an atom's sphere."),
    ("sasa", {"probe_radius": 0.14, "n_sphere_points": 960, "with_ligand": True,
              "ligand_resname": "BNZ"}, "over `protein`, with the ligand BNZ there to cover it, by"),
    ("hbonds", {"criterion": "Baker-Hubbard: H...A < 2.5 A, D-H...A > 120 deg"},
     "by the criterion Baker-Hubbard: H...A < 2.5 Å, D-H...A > 120°."),
    ("hbonds", {"criterion": "Baker-Hubbard: H...A < 2.5 A, D-H...A > 120 deg",
                "sidechain_only": True, "candidate_freq": 0.5, "count_multiplier": 2},
     "> 120°, only those whose donor or acceptor is a side-chain atom, only those present in more "
     "than 50% of the frames, the count multiplied by 2."),
    ("rmsd", {"ref": -2, "align": True}, "from the second-to-last frame analysed"),
    ("rmsd", {"ref": -23, "align": True}, "from the 23rd frame from the end of those analysed"),
    ("qvalue", {"ref": 0, "cutoff": 0.45, "beta": 50.0, "lambda_factor": 1.8,
                "min_seq_separation": 4, "scheme": "heavy-atom-pairs"},
     "a native contact being two heavy atoms within 0.45 nm in the first frame analysed and at "
     "least 4 residues apart in the structure's order, with β = 50 nm⁻¹ and λ = 1.8."),
    ("ligand_rmsd", {"ref": 0, "ligand_resname": "BNZ", "align_selection": "protein and name CA",
                     "symmetry_corrected": True, "include_hydrogens": False},
     "The RMSD of the ligand BNZ was taken over its heavy atoms from the first frame analysed, "
     "after fitting `protein and name CA`, its atoms as labelled."),
])
def test_a_definition_is_the_one_recorded(tmp_path, name, options, said):
    assert said in definitions_said(_recorded(tmp_path, name, options))


def test_a_ligand_s_rmsd_says_what_was_done_not_what_was_asked(tmp_path):
    """The correction is on by default, and not made where no bonds are known;
    and versions before 2.6.0 measured every atom, hydrogens too."""
    asked = {"ref": 0, "ligand_resname": "BNZ", "align_selection": "protein and name CA",
             "symmetry_corrected": True, "include_hydrogens": False}
    made = definitions_said(_recorded(tmp_path / "a", "ligand_rmsd", asked,
                                      symmetry={"applied": True}))
    assert "at the relabelling of a symmetric ligand that fits best." in made
    capped = definitions_said(_recorded(tmp_path / "b", "ligand_rmsd", asked,
                                        symmetry={"applied": True, "capped": True}))
    assert "that fits best of those tried." in capped
    assert "across the periodic box" not in made
    assert "`protein and name CA`, the ligand followed across the periodic box" in (
        definitions_said(_recorded(tmp_path / "e", "ligand_rmsd", asked, site={"left": False})))
    not_made = definitions_said(_recorded(tmp_path / "c", "ligand_rmsd", asked,
                                          symmetry={"applied": False}))
    assert "its atoms as labelled" in not_made
    old = {key: asked[key] for key in ("ref", "ligand_resname", "align_selection")}
    assert "was taken over its atoms from" in definitions_said(
        _recorded(tmp_path / "d", "ligand_rmsd", old))


def test_the_frames_a_fluctuation_is_taken_over_are_said(tmp_path):
    """RMSF leaves its equilibration out by default."""
    frames = {"n_frames_analysed": 35, "n_frames_given": 44, "first_frame": 20,
              "start": "equilibrated"}
    said = definitions_said(_recorded(tmp_path / "a", "rmsf", {"ref": 0}, frames=frames))
    assert ("over the 35 of the 44 frames analysed from the 21st on, where the RMSD "
            "equilibrates, each frame fitted onto") in said
    every = {**frames, "n_frames_analysed": 44, "first_frame": 0}
    assert "over the 44" not in definitions_said(
        _recorded(tmp_path / "b", "rmsf", {"ref": 0}, frames=every))


def test_an_option_an_earlier_version_did_not_record_is_read_from_the_config(tmp_path):
    criterion = {"criterion": "Baker-Hubbard: H...A < 2.5 A, D-H...A > 120 deg"}
    _recorded(tmp_path, "hbonds", criterion)
    assert "side-chain" not in definitions_said(tmp_path)
    (tmp_path / "resolved_config.yml").write_text(
        "analysis: {options: {hbonds: {sidechain_only: true}}}\n")
    assert "whose donor or acceptor is a side-chain atom" in definitions_said(tmp_path)


def test_a_multiplied_count_is_said_only_where_it_was_multiplied(tmp_path):
    """Under Wernet-Nilsson `count_multiplier` was recorded and not applied."""
    import mdtraj as md

    from fastmdxplora.analysis.hbonds import HBonds

    top = md.Topology()
    water = top.add_chain()
    for _ in range(2):
        residue = top.add_residue("HOH", water)
        oxygen = top.add_atom("O", md.element.oxygen, residue)
        for name in ("H1", "H2"):
            top.add_bond(oxygen, top.add_atom(name, md.element.hydrogen, residue))
    traj = md.Trajectory([[[0, 0, 0], [0.096, 0, 0], [-0.024, 0.093, 0], [0.28, 0, 0],
                           [0.304, 0.093, 0], [0.304, -0.093, 0]]], top)
    counts = {}
    for times in (1, 3):
        made = HBonds(method="wernet_nilsson", selection="all", exclude_water=False,
                      count_multiplier=times)
        counts[times] = int(made.compute(traj)["n_hbonds"][0])
        _recorded(tmp_path / str(times), "hbonds", dict(made.options), selection="all")
    assert counts[1] > 0 and counts[3] == 3 * counts[1]
    said = definitions_said(tmp_path / "3")
    assert "bonds with water included, the count multiplied by 3." in said
    old = {"criterion": "Wernet-Nilsson (angle-dependent D...A distance)", "count_multiplier": 3}
    assert "multiplied" not in definitions_said(_recorded(tmp_path / "old", "hbonds", old))
    left_out = dict(HBonds(selection="all").options)
    assert "bonds with water left out" in definitions_said(
        _recorded(tmp_path / "out", "hbonds", left_out, selection="all"))
    assert "bonds with water" not in definitions_said(
        _recorded(tmp_path / "dry", "hbonds", left_out, selection="not water"))


def test_a_ligand_is_said_and_cited_by_the_force_field_that_built_it(tmp_path):
    def text(**resolved):
        return methods_paragraphs(tmp_path, {
            "parameters": {"ligand": "lig.sdf", "ligand_name": "LIG"},
            "resolved_forcefield": {"xmls": ["amber14-all.xml"],
                                    "small_molecule_forcefield": "openff-2.2.1", **resolved},
            "input": {"system": "x.pdb", "form": "pdb_file"}}, {
            "parameters": {"timestep_fs": 2, "integrator": "langevin_middle",
                           "temperature_K": 300, "nvt_steps": 10, "npt_steps": 10,
                           "production_steps": 100}, "resolved": {"ensemble": "npt"}})

    gaff = text(ligand={"small_molecule_forcefield": "gaff-2.11"})
    assert "LIG was parameterized with gaff-2.11" in gaff
    assert "openff" not in gaff.lower() and "Boothroyd" not in gaff
    assert "parameterized with openff-2.2.1" in text() and "Boothroyd" in text()


def test_what_a_record_does_not_say_is_not_said(tmp_path):
    """An earlier version's record, or a damaged one."""
    root = _recorded(tmp_path, "rmsf", {"ref": 0, "per_residue": True})
    _recorded(root, "rg", {})
    _recorded(root, "sasa", {"probe_radius": 0.14})
    _recorded(root, "qvalue", {"ref": 0})
    (root / "analysis" / "hbonds").mkdir()
    (root / "analysis" / "hbonds" / "options.json").write_text("[]")
    said = definitions_said(root)
    assert "RMSF was taken" in said and "mass" not in said
    assert "Shrake" not in said and "native" not in said and "hydrogen bond" not in said
    assert definitions_said(tmp_path / "none") == ""


def test_the_definitions_match_what_the_analyses_record():
    """Each is read by the names its analysis writes."""
    from fastmdxplora.analysis.hbonds import HBonds
    from fastmdxplora.analysis.ligand_rmsd import LigandRMSD
    from fastmdxplora.analysis.qvalue import QValue
    from fastmdxplora.analysis.rg import Rg
    from fastmdxplora.analysis.rmsd import RMSD
    from fastmdxplora.analysis.rmsf import RMSF
    from fastmdxplora.analysis.sasa import SASA
    from fastmdxplora.report.definitions import _SAID

    for name, made in (("rmsd", RMSD()), ("rmsf", RMSF()), ("rg", Rg()),
                       ("sasa", SASA()), ("hbonds", HBonds()), ("qvalue", QValue()),
                       ("ligand_rmsd", LigandRMSD(ligand_resname="LIG"))):
        assert _SAID[name]("`protein`", dict(made.options), {})
    assert "mass-weighted root mean square" in _SAID["rmsf"]("x", dict(RMSF().options), {})
    assert {"sidechain_only", "exclude_water"} <= set(HBonds().options)


def test_the_ions_are_counted_in_the_system_simulated(tmp_path):
    rows = ["ATOM      1  CA  CA2 A   1", "HETATM    2 CA    CA B   1", "HETATM    3 NA    NA C   1",
            "HETATM    4 NA    NA C   2", "HETATM    5 CL    CL C   3", "HETATM    6  O   HOH D   1"]
    (tmp_path / "topology.pdb").write_text("\n".join(rows) + "\n")
    assert ions_said(tmp_path, "Na+", "Cl-") == "2 Na+ and 1 Cl- ions"
    assert ions_said(tmp_path, "K+", "Cl-") == "1 Cl- ion"
    assert ions_said(tmp_path, "K+", "Br-") == "" == ions_said(tmp_path / "none", "Na+", "Cl-")
    assert ions_said(None, "Na+", "Cl-") == ""
    # A supplied structure's own, under CHARMM's names.
    rows += ["HETATM    7 SOD  SOD E   1", "HETATM    8 CLA  CLA E   2"]
    (tmp_path / "topology.pdb").write_text("\n".join(rows) + "\n")
    assert ions_said(tmp_path, "Na+", "Cl-") == "3 Na+ and 2 Cl- ions"


def test_what_is_cited_is_what_was_used():
    amber = references_said(["amber14-all.xml", "amber14/tip3p.xml"], None, "PME",
                            "langevin_middle", {"OpenMM": "8.4", "MDTraj": "1.11"})
    for paper in ("Maier", "Jorgensen", "Essmann", "Zhang", "Eastman", "McGibbon"):
        assert paper in amber
    assert "Boothroyd" not in amber
    assert "Boothroyd" in references_said([], "openff-2.2.1", None, None, {})
    # The water file of one family beside a protein of the study's own.
    assert references_said(["mine.xml", "amber14/opc.xml"], None, "NoCutoff", "brownian", {}) == ""
    charmm = references_said(["charmm36_2024.xml", "charmm36_2024/water.xml"], None, "PME",
                             "langevin", {"OpenMM": "7.7"})
    assert "CHARMM36m (Huang" in charmm and "Best" not in charmm and "Jorgensen" not in charmm
    assert "OpenMM" not in charmm and "middle" not in charmm


@pytest.mark.parametrize("files, water, cited", [
    (["amber14-all.xml", "amber14/tip3pfb.xml"], "TIP3P-FB", "J. Phys. Chem. Lett. 2014"),
    (["amber19-all.xml", "amber19/opc3.xml"], "OPC3", "ff19SB"),
    (["charmm36_2024.xml", "charmm36_2024/water.xml"], "CHARMM-modified TIP3P", "Huang"),
])
def test_the_water_is_the_file_s_and_not_the_box_s(tmp_path, files, water, cited):
    """`water_model: tip3p` beside them is the geometry the box was filled with."""
    text = methods_paragraphs(tmp_path, {
        "parameters": {"water_model": "tip3p"},
        "resolved_forcefield": {"xmls": files, "water_model": "tip3p"},
        "input": {"system": "x.pdb", "form": "pdb_file"}}, {
        "parameters": {"timestep_fs": 2, "integrator": "langevin_middle", "temperature_K": 300,
                       "nvt_steps": 10, "npt_steps": 10, "production_steps": 100},
        "resolved": {"ensemble": "npt"}})
    assert f"with the {water}" in text and cited in text
    assert "Jorgensen" not in text and "the tip3p water" not in text


def test_the_paragraphs_carry_them(tmp_path):
    def text(shape="octahedron", **sim):
        return methods_paragraphs(tmp_path, {
            "parameters": {"solvent_padding_nm": 1.0, "box_shape": shape,
                           "nonbonded_method": "PME", "nonbonded_cutoff_nm": 1.2},
            "resolved_forcefield": {"xmls": ["charmm36.xml", "charmm36/water.xml"],
                                    "water_model": None},
            "input": {"system": "x.pdb", "form": "pdb_file"}}, {
            "parameters": {"timestep_fs": 2, "integrator": "langevin_middle",
                           "temperature_K": 310, "friction_per_ps": 1, "nvt_steps": 10,
                           "npt_steps": 10, "production_steps": 100, **sim},
            "resolved": {"ensemble": "npt"}}, versions={"OpenMM": "8.4"})

    said = text()
    assert ("with the CHARMM-modified TIP3P (Lennard-Jones terms on its hydrogens too) water "
            "model.") in said
    assert "in an octahedron box" in said and "in a cubic box" in text("cubic")
    assert "Velocities were then assigned at random for 310 K." in said
    assert "Velocities were" not in text(minimize=False)
    assert "Velocities were" not in text(friction_per_ps=0)
    assert "CHARMM36 (Best et al., J. Chem. Theory Comput. 2012, 8, 3257)" in said


def test_charmm36_s_water_has_what_is_said_of_it():
    """Lennard-Jones terms on the hydrogens, in the file itself."""
    import re

    openmm = pytest.importorskip("openmm.app")
    for file in ("charmm36", "charmm36_2024"):
        path = Path(openmm.__file__).parent / "data" / file / "water.xml"
        if not path.is_file():
            continue
        found = [float(e) for line in path.read_text().splitlines()
                 if re.search(r'(type|class)="HT"', line)
                 for e in re.findall(r'epsilon="([^"]+)"', line)]
        assert max(found) > 0.1
