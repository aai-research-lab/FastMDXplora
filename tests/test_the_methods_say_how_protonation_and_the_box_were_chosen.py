"""The Methods say how protonation was chosen and which box constant-volume
production kept.

"PDBFixer at pH 7.0, which sets the protonation of ionizable side chains"
read as if each residue's state had been computed. OpenMM, which PDBFixer
asks, takes each from fixed per-residue thresholds and keeps hydrogens
already there; a prepared structure (`fixed_pdb`) is used as given; a ligand
found in the structure has its state from PROPKA's pKa in the complex, one
with no ionizable group none, and a supplied ligand file is used as it is.
And production at constant volume after an NPT stage keeps the box that
stage ended with (decided 11-08), which the Methods did not say.
"""

from __future__ import annotations

from pathlib import Path

from fastmdxplora.report.methods import methods_paragraphs
from fastmdxplora.setup.pipeline import holds_hydrogens, protonation_margin


def _methods(setup: dict, sim: dict | None = None) -> str:
    return methods_paragraphs(Path("/nonexistent"), {
        "parameters": setup, "input": {"system": "x.pdb", "form": "pdb_file"}},
        sim or {})


def _protocol(ensemble: str, production: int = 5000, npt: int = 1000) -> str:
    return _methods({}, {
        "parameters": {"timestep_fs": 2, "integrator": "LangevinMiddle",
                       "temperature_K": 300, "friction_per_ps": 1,
                       "pressure_bar": 1.0, "nvt_steps": 1000, "npt_steps": npt,
                       "production_steps": production},
        "resolved": {"ensemble": ensemble.lower(), "npt_steps": npt,
                     "production_steps": production}})


_FOUND = {"resname": "STI", "chain": "A", "resseq": 1, "ph": 7.4, "margin": 1.0,
          "computed": True, "groups": [{"group": "N33", "pka": 8.12}], "reason": ""}


def test_the_protein_s_states_are_said_to_come_from_fixed_thresholds():
    text = _methods({"ph": 7.0})
    assert "fixed per-residue thresholds rather than computed pKa values" in text
    assert "Asp and Glu deprotonated above pH 4.4" in text and "(CYX)" in text
    assert "Uncapped chain termini were charged (NH3+, COO-)" in text
    assert "which sets the protonation of ionizable side chains" not in text
    assert "\u2013" not in text and "\u2014" not in text


def test_states_set_by_hand_are_named_as_setup_reads_them():
    text = _methods({"ph": 7.0, "residue_states": {"A:57 ": "hip", "B:102": "ASH"}})
    assert "states of residues A:57 (HIP) and B:102 (ASH) were set by hand" in text
    assert "The other protein protonation states were assigned" in text
    assert "residue A:57 (HIP) was set by hand" in _methods(
        {"ph": 7.0, "residue_states": {"A:057": "HIP"}})


def test_hydrogens_in_the_input_are_said_to_set_their_residues(tmp_path):
    text = _methods({"ph": 7.0, "_input_hydrogens": True})
    assert "Hydrogens present in the input structure were retained" in text
    assert "except in residues that were mutated, replaced by a standard" in text
    assert "(HID, HIE, or HIP if both were present)" in text
    assert "Hydrogens present in the input" not in _methods({"ph": 7.0})
    with_h = tmp_path / "h.pdb"
    with_h.write_text("ATOM      1  N   ALA A   1       0.000   0.000   0.000  1.00  0.00           N\n"
                      "ATOM      2  H   ALA A   1       1.000   0.000   0.000  1.00  0.00           H\n")
    without = tmp_path / "x.pdb"
    without.write_text("ATOM      1  N   ALA A   1       0.000   0.000   0.000  1.00  0.00           N\n"
                       "HETATM    2  H1  HOH W   1       1.000   0.000   0.000  1.00  0.00           H\n")
    assert holds_hydrogens(with_h) and not holds_hydrogens(without)


def test_a_prepared_structure_is_said_to_be_used_as_given():
    text = _methods({"ph": 7.0, "fixed_pdb": "/w/mine.pdb", "residue_states": {"A:5": "HIP"}})
    assert "`mine.pdb` was supplied and used as given" in text
    assert "PDBFixer" not in text and "by hand" not in text


def test_a_ligand_found_in_the_structure_is_said_from_its_propka_record():
    text = _methods({"ph": 7.4, "ligand": ["a.sdf"], "ligand_name": "STI",
                     "ligand_forcefield": "openff-2.1.0", "ligand_net_charge": 1,
                     "_ligand_protonation": [_FOUND]})
    assert "The protonation of STI at pH 7.4 was assigned" in text
    assert "computed with PROPKA for the protein-bound ligand" in text
    assert "protein-bound ligand (tertiary amine, pKa 8.1)" in text
    assert "Every pKa lay at least 1 pH unit from the pH" in text and "N33" not in text


def test_each_copy_s_pka_is_said_and_a_name_once():
    second = dict(_FOUND, chain="B", resseq=2,
                  groups=[{"group": "N33", "pka": 9.87}, {"group": "OCO", "pka": 3.1}])
    text = _methods({"ph": 7.0, "ligand": ["a.sdf", "b.sdf", "c.sdf"],
                     "ligand_name": ["STI", "STI", "BEN"], "ligand_forcefield": "gaff",
                     "_ligand_protonation": [dict(_FOUND, ph=7.0), dict(second, ph=7.0),
                                             dict(_FOUND, resname="BEN", computed=False,
                                                  groups=[])]})
    assert "The ligands STI and BEN were parameterized" in text
    assert ("(chain A residue 1: tertiary amine, pKa 8.1; chain B residue 2: "
            "tertiary amine, pKa 9.9 and carboxyl, pKa 3.1)") in text
    assert text.count("Every pKa lay at least 1 pH unit") == 1


def test_a_ligand_found_before_its_pka_was_recorded_is_not_said_supplied():
    """A study prepared before setup recorded each copy's pKa: its ligand was
    found in the structure (decided "simulate") and its pKa computed, and it
    was said to be a supplied file with no pKa computed."""
    text = _methods({"ph": 7.4, "ligand": ["ligands/STI.sdf"], "ligand_name": "STI",
                     "ligand_forcefield": "gaff",
                     "_heterogen_decisions": [{"component": "STI", "action": "simulate"},
                                              {"component": "HOH", "action": "discard"}]})
    assert "supplied file" not in text
    assert "(the values were not recorded)" in text and "repaired" not in text


def test_a_ligand_with_no_ionizable_group_is_not_said_to_have_a_pka():
    text = _methods({"ph": 7.4, "ligand": ["a.sdf"], "ligand_name": "BEN",
                     "ligand_forcefield": "openff-2.1.0", "ligand_net_charge": 0,
                     "_ligand_protonation": [dict(_FOUND, resname="BEN", computed=False,
                                                  groups=[])]})
    assert "BEN has no ionizable group" in text and "PROPKA" not in text
    assert "at a net charge of 0" in text and "+0" not in text


def test_a_supplied_ligand_file_is_said_to_be_used_as_it_is():
    text = _methods({"ph": 7.4, "ligand": "/home/me/lig.sdf", "ligand_name": "LIG",
                     "ligand_forcefield": "openff-2.1.0", "ligand_net_charge": -1})
    assert "taken as given in the supplied file; no pKa was computed" in text
    assert "PROPKA" not in text
    several = _methods({"ph": 7.4, "ligand": ["a.sdf", "b.sdf"],
                        "ligand_name": ["AAA", "BBB"], "ligand_forcefield": "gaff"})
    assert "The ligands AAA and BBB were parameterized" in several
    assert "Their protonation was taken as given" in several and "['" not in several


def test_a_margin_of_0_is_run_as_0():
    """`protonation_margin: 0` ran as 1: `or` took it for unset."""
    assert protonation_margin({"protonation_margin": 0}) == 0.0
    assert protonation_margin({}) == 1.0
    assert protonation_margin({"protonation_margin": None}) == 1.0


def test_constant_volume_production_is_said_to_keep_the_npt_stage_s_last_box():
    said = "kept the box the NPT stage ended with"
    assert said in _protocol("NVT")
    assert said not in _protocol("NPT")
    assert said not in _protocol("NVT", production=0)
    assert said not in _protocol("NVT", npt=0)


def test_a_kept_ion_is_not_said_to_be_a_ligand_with_a_computed_pka():
    """Trypsin's calcium, coordinated and kept beside a supplied benzamidine
    file (decided "simulate"), was said to have its protonation from PROPKA."""
    supplied = _methods({"ph": 7.0, "ligand": "benzamidine.sdf", "ligand_name": "BEN",
                         "ligand_forcefield": "gaff",
                         "_heterogen_decisions": [{"component": "CA", "action": "simulate"}]})
    assert "taken as given in the supplied file" in supplied and "PROPKA" not in supplied
    older = _methods({"ph": 7.0, "ligand": ["ligands/STI.sdf"], "ligand_name": "STI",
                      "ligand_forcefield": "gaff",
                      "_heterogen_decisions": [{"component": "STI", "action": "simulate"},
                                               {"component": "ZN", "action": "simulate"}]})
    assert "The protonation of STI was assigned" in older and "ZN" not in older


def test_an_aromatic_nitrogen_is_not_called_an_imidazole():
    text = _methods({"ph": 7.0, "ligand": ["a.sdf"], "ligand_name": "PYR",
                     "ligand_forcefield": "gaff",
                     "_ligand_protonation": [dict(_FOUND, resname="PYR", ph=7.0,
                                                  groups=[{"group": "NAR", "pka": 2.0}])]})
    assert "aromatic nitrogen, pKa 2.0" in text and "imidazole" not in text


def test_a_margin_of_0_is_said_as_no_separation_required():
    text = _methods({"ph": 7.0, "ligand": ["a.sdf"], "ligand_name": "STI",
                     "ligand_forcefield": "gaff",
                     "_ligand_protonation": [dict(_FOUND, ph=7.0, margin=0.0)]})
    assert "No minimum separation between a pKa and the pH was required" in text
    assert "lay at least" not in text


def test_histidines_at_or_below_6_5_are_said_doubly_protonated():
    assert "doubly protonated (HIP) at or below pH 6.5" in _methods({"ph": 6.0})
