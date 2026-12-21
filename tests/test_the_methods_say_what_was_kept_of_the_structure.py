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
            "coordinated by the protein, as well as 12 crystallographic water molecules, "
            "were kept. The crystallization additives SO4 and GOL were removed.") in text
    assert "PDB Chemical Component Dictionary codes" in text
    assert _OLD not in text and "water and buffer were removed" not in text


def test_a_removed_glycan_is_said_with_where_it_was_attached():
    text = _methods({"ph": 7.0, "heterogens": "auto"}, [_decided(
        "NAG", "discard", "a glycan, attached to ASN A97. The protein is prepared without it")])
    assert "structure, the glycan NAG attached to ASN A97 was removed." in text
    # Bonded by distance, its note was cut at the decimal point.
    by_distance = _methods({"ph": 7.0, "heterogens": "auto"}, [_decided(
        "NAG", "discard", "a glycan, attached to ASN A314 (bonded by distance, 2.45 A; "
        "no LINK record names it). The protein is prepared without it")])
    assert "structure, the glycan NAG attached to ASN A314 was removed." in by_distance


def test_an_ion_held_by_a_ligand_is_not_said_held_by_the_protein():
    """5P21's magnesium, named in a LINK record to the nucleotide, was said
    to be coordinated by the protein."""
    found = _methods({"ph": 7.0, "heterogens": "auto"}, [
        _decided("GNP", "simulate", "treated as a ligand of interest"),
        _decided("STI", "simulate", "treated as a ligand of interest", 2),
        _decided("MG", "simulate", "coordinated (named in a LINK record to GNP)")])
    assert ("the ligands GNP and STI (2 copies), as well as a magnesium ion (MG) "
            "coordinated by GNP, were kept.") in found
    assert "by the protein" not in found
    supplied = _methods({"ph": 7.0, "heterogens": "auto", "ligand": "gnp.sdf",
                         "ligand_name": "GNP", "ligand_forcefield": "gaff"},
                        [_decided("MG", "simulate", "coordinated (named in a LINK record to GNP)")])
    assert "a magnesium ion (MG) coordinated by GNP was kept" in supplied


def test_beside_a_supplied_ligand_the_rest_is_said_removed():
    ligand = {"ph": 7.0, "heterogens": "auto", "ligand": "ben.sdf", "ligand_name": "BEN",
              "ligand_forcefield": "gaff"}
    text = _methods(ligand, [_decided("ZN", "simulate", "coordinated by the protein")])
    assert ("Beside the supplied ligand, a zinc ion (ZN) coordinated by the protein was "
            "kept; all other non-standard residues, crystallographic water included, "
            "were removed.") in text
    assert "any ligand that could be parameterised was kept" not in text
    alone = _methods(dict(ligand, keep_water=True), [])
    assert ("Beside the supplied ligand, all other non-standard residues were removed, "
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
