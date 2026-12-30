"""What a residue is bonded to says whether it is the chain's or a molecule of
its own, where its name does not."""

from __future__ import annotations

from pathlib import Path

import pytest

from fastmdxplora.advisories import advise
from fastmdxplora.setup.heterogens import Action, decide, parse_structure
from fastmdxplora.structure_info import count_structure, ligand_atom_counts


def _residue(name: str, number: int, x: float, chain: str = "A", extra: tuple = ()) -> str:
    """N, CA, C and O along x: the next residue's N is 1.3 A on where its x is
    3.8 A on, and any other is further than a bond."""
    record = "ATOM  " if name in ("GLY", "ALA", "SER", "DA", "DG", "DC") else "HETATM"
    rows = [("N", 0.0, 0.0, "N"), ("CA", 1.2, 0.8, "C"), ("C", 2.5, 0.0, "C"),
            ("O", 2.0, -1.2, "O"), *extra]
    return "".join(
        f"{record}{number * 10 + i:5d}  {atom:<3s} {name:>3s} {chain}{number:4d}    "
        f"{x + dx:8.3f}{dy:8.3f}{0.0:8.3f}  1.00  0.00          {element:>2s}\n"
        for i, (atom, dx, dy, element) in enumerate(rows))


def _write(tmp_path: Path, *parts: str) -> Path:
    path = tmp_path / "given.pdb"
    path.write_text("".join(parts) + "END\n", encoding="utf-8")
    return path


def _decided(path: Path) -> dict:
    return {d.resname: d for d in decide(path)}


PHOSPHATE = (("CB", 1.2, 2.3, "C"), ("OG", 1.2, 3.7, "O"), ("P", 1.2, 5.2, "P"))
TER = "TER\n"


def test_a_phosphoserine_of_the_chain_is_no_ligand_anywhere(tmp_path) -> None:
    path = _write(tmp_path, _residue("GLY", 1, 0.0), _residue("SEP", 2, 3.8, extra=PHOSPHATE),
                  _residue("GLY", 3, 7.6), TER)
    counted = count_structure(path)
    assert counted["ligand_resnames"] == [] and counted["ligand_residues_total"] == 0
    assert counted["protein_residues"] == 3 and counted["protein_atoms"] == 15
    assert ligand_atom_counts(path) == {}
    assert decide(path) == []
    assert not [a for a in advise(counted, {}) if a.setting == "ligand"]


def test_a_chromophore_is_not_simulated_as_a_free_ligand(tmp_path) -> None:
    """No LINK record says that it is bonded, and nobody lists its name."""
    path = _write(tmp_path, _residue("GLY", 65, 0.0), _residue("CRO", 66, 3.8),
                  _residue("GLY", 67, 7.6), TER)
    decision = _decided(path)["CRO"]
    assert decision.action is Action.STOP
    assert "CRO A66 is part of the chain, bonded to the residues before and" in decision.reason
    assert "not a ligand" in decision.reason and "keep_heterogens" in decision.reason
    assert count_structure(path)["ligand_resnames"] == []


def test_two_side_by_side_are_both_the_chain_s(tmp_path) -> None:
    path = _write(tmp_path, _residue("GLY", 1, 0.0), _residue("XA1", 2, 3.8),
                  _residue("XB2", 3, 7.6), _residue("GLY", 4, 11.4))
    assert {name: d.action for name, d in _decided(path).items()} == {
        "XA1": Action.STOP, "XB2": Action.STOP}


def test_one_bonded_to_an_end_is_covalent(tmp_path) -> None:
    path = _write(tmp_path, _residue("GLY", 1, 0.0), _residue("GLY", 2, 3.8),
                  _residue("WAR", 3, 7.6))
    decision = _decided(path)["WAR"]
    assert decision.action is Action.STOP and "bonded to an end of chain A" in decision.reason


ACID = (("OXT", 3.7, 0.6, "O"),)
CHAIN = _residue("GLY", 1, 0.0) + _residue("GLY", 2, 3.8)


@pytest.mark.parametrize("parts", [
    (CHAIN, TER, _residue("SAH", 301, 40.0)),
    (CHAIN, TER, _residue("SAH", 301, 40.0), TER),
    (CHAIN, _residue("DAL", 301, 40.0, extra=ACID)),
    (CHAIN, _residue("DAL", 301, 40.0, extra=ACID), TER),
    (CHAIN, TER, _residue("SAH", 1, 40.0, "B"), TER),
    (_residue("DAL", 301, 40.0, extra=ACID), CHAIN, TER),
    (_residue("SAH", 1, 40.0, "B"), TER, CHAIN, TER),
    (CHAIN, _residue("SAH", 301, 40.0)),
], ids=["after TER", "TER after both", "no TER", "one TER", "own chain", "written first",
        "own chain first", "no TER, SAH"])
def test_a_free_molecule_with_a_residue_s_name_is_a_ligand(tmp_path, parts) -> None:
    """SAH is what a methyltransferase leaves of its cofactor. It and a free
    D-alanine were read as part of the protein: the repair removed them with
    nothing asked."""
    path = _write(tmp_path, *parts)
    (name, decision), = _decided(path).items()
    assert name in ("SAH", "DAL")
    assert decision.action is Action.SIMULATE and decision.count == 1
    assert count_structure(path)["ligand_resnames"] == [name]


@pytest.mark.parametrize("parts", [
    # Loops not seen on both sides; the chain goes on after it, or ends there.
    (_residue("GLY", 1, 0.0), _residue("SEP", 9, 40.0), _residue("GLY", 20, 80.0)),
    (_residue("GLY", 1, 0.0), _residue("SEP", 9, 40.0), TER),
    (_residue("SEP", 9, 40.0), _residue("GLY", 20, 80.0), TER),
])
def test_a_modified_residue_between_gaps_is_still_the_chain_s(tmp_path, parts) -> None:
    assert decide(_write(tmp_path, *parts)) == []


def test_a_residue_the_file_declares_modified_is_the_chain_s(tmp_path) -> None:
    modres = "MODRES 1ABC XYM A    2  MET  A METHIONINE NOBODY LISTS\n"
    path = _write(tmp_path, modres, _residue("GLY", 1, 0.0), _residue("XYM", 2, 3.8),
                  _residue("GLY", 3, 7.6))
    assert decide(path) == []
    assert {a.resname for a in parse_structure(path)[0]} == {"GLY", "XYM"}


def test_a_chromophore_declared_modified_is_still_refused(tmp_path) -> None:
    """Made of three residues, it has N1, CA1 and C3, and no backbone; its
    parent put in its place would be another protein."""
    modres = "MODRES 1EMA CRO A   66  GLY\n"
    cro = _residue("CRO", 66, 3.8).replace(" N  ", " N1 ").replace(" CA ", " CA1").replace(
        " C  ", " C3 ")
    link = "LINK         C   GLY A  65                 N1  CRO A  66     1555   1555  1.30\n"
    for more in ("", link):
        path = _write(tmp_path, modres, more, _residue("GLY", 65, 0.0), cro,
                      _residue("GLY", 67, 7.6), TER)
        decision = _decided(path)["CRO"]
        assert decision.action is Action.STOP and "part of the chain" in decision.reason


@pytest.mark.parametrize("name", ["SEP", "CRO"])
def test_one_written_at_the_file_s_end_is_still_the_chain_s(tmp_path, name) -> None:
    path = _write(tmp_path, _residue("GLY", 1, 0.0), _residue("GLY", 3, 7.6), TER,
                  _residue(name, 2, 3.8), TER)
    decided = _decided(path)
    assert count_structure(path)["ligand_resnames"] == []
    if name == "SEP":
        assert decided == {}
    else:
        assert decided["CRO"].action is Action.STOP


def test_the_repair_refuses_one_written_away_from_its_chain(tmp_path) -> None:
    app = pytest.importorskip("openmm.app")
    from fastmdxplora.refusals import StudyError
    from fastmdxplora.setup.pdbfix import _refuse_one_written_away_from_its_chain

    class Fixer:
        def __init__(self, *parts):
            read = app.PDBFile(str(_write(tmp_path, *parts)))
            self.topology, self.positions = read.topology, read.positions

    first, sep, last = _residue("GLY", 1, 0.0), _residue("SEP", 2, 3.8), _residue("GLY", 3, 7.6)
    _refuse_one_written_away_from_its_chain(Fixer(first, sep, last, TER))
    _refuse_one_written_away_from_its_chain(Fixer(first, last, TER, _residue("BEN", 9, 40.0)))
    with pytest.raises(StudyError, match="another part of the file") as refused:
        _refuse_one_written_away_from_its_chain(Fixer(first, last, TER, sep))
    assert refused.value.refusal.code == "setup.structure.residue_out_of_place"
    assert "SEP A:2" in str(refused.value)


def test_a_covalent_inhibitor_with_no_link_record_is_said_to_be_bonded(tmp_path) -> None:
    cysteine = _residue("CYS", 2, 3.8, extra=(("CB", 1.2, 2.3, "C"), ("SG", 1.2, 4.1, "S")))
    path = _write(tmp_path, _residue("GLY", 1, 0.0), cysteine, _residue("GLY", 3, 7.6), TER,
                  "HETATM  900  C1  INH A 401       5.000   5.900   0.000  1.00  0.00           C\n"
                  "HETATM  901  C2  INH A 401       5.000   7.400   0.000  1.00  0.00           C\n")
    decision = _decided(path)["INH"]
    assert decision.action is Action.STOP and "bonded to CYS A2" in decision.reason


def test_a_bad_contact_is_no_bond() -> None:
    """1AKE's Ap5A has an oxygen 2.00 A from an arginine's nitrogen, and a
    second location that lies over another arginine's."""
    import gzip
    import tempfile

    held = Path(__file__).parent / "data" / "assemblies" / "1AKE.pdb.gz"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "1AKE.pdb"
        path.write_bytes(gzip.decompress(held.read_bytes()))
        assert _decided(path)["AP5"].action is Action.SIMULATE


def test_locations_never_there_together_are_no_bond(tmp_path) -> None:
    """A partly occupied fragment, there only where the serine's oxygen is at
    B, stands where A was."""
    def line(serial, name, alt, res, number, x, y, element):
        return (f"HETATM{serial:5d}  {name:<3s}{alt}{res} A{number:4d}    {x:8.3f}{y:8.3f}"
                f"{0.0:8.3f}  0.50  0.00          {element:>2s}\n")
    serine = _residue("SER", 2, 3.8, extra=(("CB", 1.2, 2.3, "C"),))
    oxygens = (line(90, "OG", "A", "SER", 2, 5.0, 3.7, "O")
               + line(91, "OG", "B", "SER", 2, 6.4, 2.6, "O"))
    fragment = (line(92, "C1", "B", "FRG", 401, 5.0, 5.0, "C")
                + line(93, "C2", "B", "FRG", 401, 5.0, 6.5, "C"))
    path = _write(tmp_path, _residue("GLY", 1, 0.0), serine, oxygens, _residue("GLY", 3, 7.6),
                  TER, fragment)
    assert "bonded" not in _decided(path)["FRG"].reason
    # The same with the fragment always there is a bond.
    path = _write(tmp_path, _residue("GLY", 1, 0.0), serine, oxygens, _residue("GLY", 3, 7.6),
                  TER, fragment.replace("BFRG", " FRG"))
    assert "bonded to SER A2" in _decided(path)["FRG"].reason


def test_a_molecule_lying_over_a_residue_is_not_bonded_to_it(tmp_path) -> None:
    ring = ("HETATM  900  C1  BNZ A 401       5.000   0.900   0.000  1.00  0.00           C\n"
            "HETATM  901  C2  BNZ A 401       5.000   2.300   0.000  1.00  0.00           C\n")
    path = _write(tmp_path, _residue("GLY", 1, 0.0), _residue("GLY", 2, 3.8), TER, ring)
    assert _decided(path)["BNZ"].action is Action.SIMULATE


def test_an_additive_in_close_contact_is_still_an_additive(tmp_path) -> None:
    path = _write(tmp_path, CHAIN, TER,
                  "HETATM  900  C1  GOL A 401       0.000  -1.600   0.000  1.00  0.00           C\n")
    assert _decided(path)["GOL"].action is Action.DISCARD


@pytest.mark.parametrize("number, extra, ligand", [
    (301, (), True), (12, (), False), (2, (), True), (5, ACID, True)])
def test_what_number_and_acid_say_of_an_unbonded_one(tmp_path, number, extra, ligand) -> None:
    """No TER: far past the chain, just past it, at a number it already has,
    and within it with an acid's two oxygens."""
    chain = _residue("GLY", 1, 0.0) + _residue("GLY", 2, 3.8) + _residue("GLY", 9, 60.0)
    path = _write(tmp_path, chain, _residue("MLY", number, 30.0, extra=extra))
    assert ("MLY" in _decided(path)) is ligand


def test_a_peptide_s_end_groups_are_one_molecule_with_it(tmp_path) -> None:
    protein = "".join(_residue("GLY", i, 3.8 * i) for i in range(1, 14))
    peptide = "".join(
        _residue(name, i, 3.8 * i, "C").replace("   0.000  1.00", "  30.000  1.00")
        for i, name in enumerate(("02J", "ALA", "VAL", "010"), 1))
    path = _write(tmp_path, protein, TER, peptide.replace("HETATM", "ATOM  "), TER)
    decided = _decided(path)
    for name in ("02J", "010"):
        assert decided[name].action is Action.STOP
        assert "With ALA, VAL of chain C it is one molecule" in decided[name].reason
    counted = count_structure(path)
    assert counted["bonded_resnames"] == ["010", "02J"]
    assert not [a for a in advise(counted, {}) if a.setting == "ligand"]


def test_a_bound_peptide_of_d_amino_acids_is_prepared_as_a_chain_and_named(tmp_path) -> None:
    pair = _residue("DAL", 1, 40.0, "C") + _residue("DGL", 2, 43.8, "C")
    path = _write(tmp_path, CHAIN, TER, pair, TER)
    assert decide(path) == []
    assert count_structure(path)["ligand_resnames"] == ["DAL", "DGL"]
    # Alone it is what is studied.
    path = _write(tmp_path, pair, TER)
    assert decide(path) == [] and count_structure(path)["ligand_resnames"] == []


def test_two_phosphoserines_side_by_side_in_a_gap_are_the_chain_s(tmp_path) -> None:
    path = _write(tmp_path, _residue("GLY", 1, 0.0), _residue("SEP", 5, 40.0),
                  _residue("SEP", 6, 43.8), _residue("GLY", 20, 80.0), TER)
    assert decide(path) == [] and count_structure(path)["ligand_resnames"] == []


def test_two_readings_of_one_residue_do_not_bond(tmp_path) -> None:
    """A serine and what it is modified to, both at number 2."""
    path = _write(tmp_path, _residue("GLY", 1, 0.0), _residue("SER", 2, 3.8),
                  _residue("SEP", 2, 3.8), _residue("GLY", 3, 7.6), TER)
    assert decide(path) == []


def test_the_refusal_says_one_thing(tmp_path) -> None:
    from fastmdxplora.refusals import StudyError
    from fastmdxplora.setup.heterogens import resolve

    path = _write(tmp_path, _residue("GLY", 65, 0.0), _residue("CRO", 66, 3.8),
                  _residue("GLY", 67, 7.6), TER)
    with pytest.raises(StudyError) as refused:
        resolve(path)
    assert refused.value.refusal.code == "setup.structure.residue_unreplaceable"
    assert "--setup-ligand" not in str(refused.value)
    from fastmdxplora.remedies import remedy_for

    assert "keep_heterogens" in remedy_for(refused.value.refusal).fix


def test_the_estimate_and_the_picture_read_it_the_same(tmp_path) -> None:
    from fastmdxplora.structure_info import part_of_a_chain

    path = _write(tmp_path, _residue("GLY", 65, 0.0), _residue("CRO", 66, 3.8),
                  _residue("GLY", 67, 7.6), _residue("NH2", 68, 11.4), TER,
                  _residue("BEN", 301, 40.0))
    inside = part_of_a_chain(path.read_text().splitlines())
    assert ("A", "CRO", "66") in inside and ("A", "BEN", "301") not in inside
    from fastmdxplora.gui.by_residue import residue_runs
    from fastmdxplora.setup.estimate import estimate_system

    assert estimate_system(path, {}).ligands == ["BEN"]
    assert {run[3] for run in residue_runs(path.read_text().splitlines())} > {"CRO", "BEN"}


def test_many_large_molecules_are_read_in_time(tmp_path) -> None:
    import time

    rows = "".join(
        f"HETATM{i % 100000:5d}  C{i % 100:<2d} LIP B{1 + i // 4000:4d}    "
        f"{(i % 200) * 1.5:8.3f}{(i // 200 % 200) * 1.5:8.3f}{(i // 40000) * 1.5:8.3f}"
        "  1.00  0.00           C\n" for i in range(40_000))
    path = _write(tmp_path, CHAIN, TER, rows)
    began = time.process_time()
    count_structure(path)
    assert time.process_time() - began < 10


def test_an_amide_cap_and_a_nucleic_acid_are_no_ligands(tmp_path) -> None:
    path = _write(tmp_path, _residue("GLY", 1, 0.0), _residue("NH2", 2, 3.8), TER,
                  _residue("DA", 1, 50.0, "B"), _residue("DG", 2, 53.8, "B"), TER)
    assert decide(path) == []
    counted = count_structure(path)
    assert counted["ligand_resnames"] == [] and counted["protein_residues"] == 2


def test_a_ligand_beside_the_chain_is_as_it_was(tmp_path) -> None:
    path = _write(tmp_path, _residue("GLY", 1, 0.0), _residue("GLY", 2, 3.8), TER,
                  _residue("BEN", 301, 9.0))
    assert _decided(path)["BEN"].action is Action.SIMULATE
    assert ligand_atom_counts(path) == {"BEN": 4}


def test_what_is_filtered_beside_an_ion_follows_the_same_reading(tmp_path) -> None:
    from fastmdxplora.setup.pipeline import _retain_in_structure

    zinc = ("HETATM  900 ZN    ZN A 400      30.000   0.000   0.000  1.00  0.00          ZN\n")
    path = _write(tmp_path, _residue("GLY", 1, 0.0), _residue("SEP", 2, 3.8),
                  _residue("GLY", 3, 7.6), TER, _residue("SAH", 301, 40.0), zinc)
    ions = [d for d in decide(path) if d.resname == "ZN"]
    held = _retain_in_structure(path, tmp_path, ions).read_text()
    assert "SEP" in held and "ZN" in held and "SAH" not in held
