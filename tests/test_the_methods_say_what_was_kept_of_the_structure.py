"""The Methods say which of the structure's non-polymer components were kept
and which removed, from what setup decided of each, in words a reader knows.

A fixed text for the `auto` policy said crystallographic water and buffer
were removed where water was kept on request, never named a kept ion (a
metal in the simulated system), said every ligand that could be
parameterised was kept beside a supplied ligand (where only ions are
decided and PDBFixer removes the rest), described processing for a prepared
structure (`fixed_pdb`) used as given, and gave `keep_heterogens: true` (the
`keep` policy) the `auto` policy's removals.
"""

from __future__ import annotations

from pathlib import Path

from fastmdxplora.report.methods import methods_paragraphs

_OLD = "non-standard residues were decided per component"


def _methods(setup: dict, decisions: list | None = None) -> str:
    record = {"parameters": setup, "input": {"system": "x.pdb", "form": "pdb_file"}}
    if decisions is not None:
        record["heterogen_decisions"] = decisions
    return methods_paragraphs(Path("/nonexistent"), record, {})


def _decided(component, action, reason, copies=1):
    return {"component": component, "action": action, "reason": reason,
            "copies": [f"A{i}" for i in range(copies)]}


def test_kept_and_removed_components_are_named_in_words_and_counted():
    text = _methods({"ph": 7.0, "heterogens": "auto"}, [
        _decided("CA", "simulate", "coordinated by the protein (3 contacts)"),
        _decided("HOH", "simulate", "crystallographic water retained on request", 12),
        _decided("SO4", "discard", "crystallization additive", 2),
        _decided("GOL", "discard", "crystallization additive")])
    assert ("Of the non-polymer components in the structure, a calcium ion (CA) "
            "coordinated by the protein and 12 crystallographic water molecules were "
            "kept. The crystallization additives SO4 and GOL were removed.") in text
    assert "PDB Chemical Component Dictionary codes" in text
    assert _OLD not in text and "water and buffer were removed" not in text


def test_a_removed_glycan_is_said_with_where_it_was_attached():
    text = _methods({"ph": 7.0, "heterogens": "auto"}, [_decided(
        "NAG", "discard", "a glycan, attached to ASN A97. The protein is prepared without it")])
    assert "structure, the glycan residue NAG (on ASN A97) was removed." in text
    # Bonded by distance, its note was cut at the decimal point.
    by_distance = _methods({"ph": 7.0, "heterogens": "auto"}, [_decided(
        "NAG", "discard", "a glycan, attached to ASN A314 (bonded by distance, 2.45 A; "
        "no LINK record names it). The protein is prepared without it")])
    assert "structure, the glycan residue NAG (on ASN A314) was removed." in by_distance


def test_an_ion_held_by_a_ligand_is_not_said_held_by_the_protein():
    """5P21's magnesium, named in a LINK record to the nucleotide, was said
    to be coordinated by the protein."""
    found = _methods({"ph": 7.0, "heterogens": "auto"}, [
        _decided("GNP", "simulate", "treated as a ligand of interest"),
        _decided("STI", "simulate", "treated as a ligand of interest", 2),
        _decided("MG", "simulate", "coordinated (named in a LINK record to GNP)")])
    assert ("the ligands GNP and STI (two copies), and a magnesium ion (MG) "
            "coordinated by GNP were kept.") in found
    assert "by the protein" not in found
    supplied = _methods({"ph": 7.0, "heterogens": "auto", "ligand": "gnp.sdf",
                         "ligand_name": "GNP", "ligand_forcefield": "gaff"},
                        [_decided("MG", "simulate", "coordinated (named in a LINK record to GNP)")])
    assert "a magnesium ion (MG) coordinated by GNP was kept" in supplied


def test_beside_a_supplied_ligand_the_rest_is_said_removed():
    ligand = {"ph": 7.0, "heterogens": "auto", "ligand": "ben.sdf", "ligand_name": "BEN",
              "ligand_forcefield": "gaff"}
    text = _methods(ligand, [_decided("ZN", "simulate", "coordinated by the protein")])
    assert ("In addition to the supplied ligand, a zinc ion (ZN) coordinated by the protein was "
            "kept. All other non-standard residues, crystallographic water included, "
            "were removed.") in text
    assert "any ligand that could be parameterised was kept" not in text
    alone = _methods(dict(ligand, keep_water=True), [])
    assert ("In addition to the supplied ligand, all other non-standard residues were removed, "
            "crystallographic water retained on request.") in alone


def test_a_prepared_structure_gets_no_sentence_on_the_input_s_components():
    text = _methods({"ph": 7.0, "heterogens": "auto", "fixed_pdb": "/w/mine.pdb"},
                    [_decided("SO4", "discard", "crystallization additive")])
    assert "non-polymer components" not in text and _OLD not in text


def test_keep_heterogens_is_the_keep_policy():
    text = _methods({"heterogens": "auto", "keep_heterogens": True})
    assert "All non-standard residues in the structure were retained." in text
    assert "decided per component" not in text


def test_the_drop_and_keep_policies_and_an_empty_or_older_record():
    assert "All non-standard residues in the structure were removed." in _methods(
        {"heterogens": "drop"})
    assert ("were removed, crystallographic water retained on request."
            in _methods({"heterogens": "drop", "keep_water": True}))
    assert "removed other than the supplied ligand." in _methods(
        {"heterogens": "drop", "ligand": "ben.sdf", "ligand_name": "BEN",
         "ligand_forcefield": "gaff"})
    assert "retained." in _methods({"heterogens": "keep"})
    assert "The structure held no non-polymer components." in _methods(
        {"heterogens": "auto"}, [])
    older = _methods({"heterogens": "auto"})
    assert "decided per component by what each is" in older


def test_the_list_reads_as_a_methods_section_does():
    """Reviewers' points: "the ligand STI (2 copies) were kept", partners
    joined by commas and "?" said raw, glycan sites read as components, a
    sentence opening with a figure, and "X, as well as Y, were"."""
    text = _methods({"ph": 7.0, "heterogens": "auto"}, [
        _decided("STI", "simulate", "treated as a ligand of interest", 2),
        _decided("MG", "simulate", "coordinated (named in a LINK record to HIS, STI)"),
        _decided("ZN", "simulate", "coordinated (named in a LINK record to ?)"),
        _decided("NAG", "discard", "a glycan, attached to ASN A97, ASN B97. The protein"),
        _decided("BMA", "discard", "a glycan, attached to ASN A97. The protein"),
        _decided("HOH", "discard", "solvent; the system is re-solvated", 143)])
    assert ("two copies of the ligand STI; a magnesium ion (MG) coordinated by STI "
            "and protein residue HIS; and a zinc ion (ZN) coordinated in the structure "
            "were kept.") in text
    assert ("The glycan residues NAG (on ASN A97 and ASN B97) and BMA (on ASN A97), "
            "and 143 crystallographic water molecules were removed.") in text
    assert "as well as" not in text and "?" not in text
    figure = _methods({"ph": 7.0, "heterogens": "auto"}, [
        _decided("CA", "simulate", "coordinated by the protein"),
        _decided("HOH", "discard", "solvent; the system is re-solvated", 143)])
    assert ("a calcium ion (CA) coordinated by the protein was kept; 143 "
            "crystallographic water molecules were removed.") in figure


def test_a_descriptor_is_not_read_across_another_component():
    """"the ligand GNP and a sodium ion (NA) and a calcium ion (CA)
    coordinated by the protein" read as the ligand coordinated too; two ions
    beside one supplied ligand ran "by HIS and STI and a zinc ion"."""
    two = _methods({"ph": 7.0, "heterogens": "auto"}, [
        _decided("GNP", "simulate", "treated as a ligand of interest"),
        _decided("NA", "simulate", "coordinated by the protein"),
        _decided("CA", "simulate", "coordinated by the protein")])
    assert ("the ligand GNP, and a sodium ion (NA) and a calcium ion (CA) "
            "coordinated by the protein were kept.") in two
    ras = _methods({"ph": 7.0, "heterogens": "auto"}, [
        _decided("GNP", "simulate", "treated as a ligand of interest"),
        _decided("MG", "simulate", "coordinated (named in a LINK record to GNP, SER, THR)")])
    assert ("the ligand GNP, and a magnesium ion (MG) coordinated by GNP and protein "
            "residues SER and THR were kept.") in ras
    ligands = _methods({"ph": 7.0, "heterogens": "auto"}, [
        _decided("MG", "simulate", "coordinated (named in a LINK record to GNP, ATP)"),
        _decided("ZN", "simulate", "coordinated by the protein")])
    assert ("a magnesium ion (MG) coordinated by GNP and ATP, and a zinc ion (ZN) "
            "coordinated by the protein were kept.") in ligands
    supplied = _methods({"ph": 7.0, "heterogens": "auto", "ligand": "g.sdf",
                         "ligand_name": "GNP", "ligand_forcefield": "gaff"}, [
        _decided("MG", "simulate", "coordinated (named in a LINK record to HIS, GNP)"),
        _decided("ZN", "simulate", "coordinated by the protein")])
    assert ("a magnesium ion (MG) coordinated by GNP and protein residue HIS, and a "
            "zinc ion (ZN) coordinated by the protein were kept. All other") in supplied
    unnamed = _methods({"ph": 7.0, "heterogens": "auto"}, [
        _decided("ZN", "simulate", "coordinated (named in a LINK record to ?, HIS)")])
    assert "a zinc ion (ZN) coordinated in the structure was kept" in unnamed
