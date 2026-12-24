"""A supplied ligand starts in its site, or where the person says.

Trypsin given benzamidine's ideal file and no `ligand_name` was prepared with
the ligand 2.2 nm from its site and exit 0: the name defaulted to LIG, the
structure's BEN was removed, and the file's own coordinates stood. The
refusal that sends a person to that file gave no name to use either.
"""

from __future__ import annotations

import gzip
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from fastmdxplora.refusals import refusal_of
from fastmdxplora.setup.ligand import LigandError
from fastmdxplora.setup.pipeline import _refuse_a_ligand_with_no_place
from fastmdxplora.setup.pipeline import run as setup_run

DATA = Path(__file__).parent / "data"
BEN = DATA / "ligands_real" / "BEN_ideal.sdf"


@pytest.fixture
def trypsin(tmp_path) -> Path:
    path = tmp_path / "3PTB.pdb"
    path.write_bytes(gzip.decompress((DATA / "assemblies" / "3PTB.pdb.gz").read_bytes()))
    return path


def _setup(system: Path, where: Path, **options):
    where.mkdir()
    orchestrator = MagicMock()
    orchestrator.system = str(system)
    orchestrator._presenter = None
    return setup_run(orchestrator=orchestrator, output_dir=where,
                     forcefield="amber-openff", **options)


def _judged(names, files, system, policy="auto"):
    return _refuse_a_ligand_with_no_place(names, files, system, policy, shown=system.name)


@pytest.mark.parametrize("named, name", [
    ({}, "LIG"), ({"ligand_name": "LIG"}, "LIG"), ({"ligand_name": "XYZ"}, "XYZ"),
    ({"ligand_resname": "XYZ"}, "XYZ"), ({"heterogens": "drop"}, "LIG")])
def test_one_named_for_no_residue_is_refused(tmp_path, trypsin, named, name) -> None:
    pytest.importorskip("rdkit")
    with pytest.raises(LigandError) as caught:
        _setup(trypsin, tmp_path / "o", ligand=str(BEN), **named)
    refusal = refusal_of(caught.value)
    assert refusal.code == "setup.ligand.place_unsaid"
    assert refusal.details["structure_ligands"] == ["BEN"]
    assert refusal.details["option"] == "setup.ligand_name"
    assert f"BEN_ideal.sdf (residue name {name}) has no place in 3PTB.pdb" in refusal.message
    assert "the structure's BEN, whose heavy atoms its file has" in refusal.message
    for way in ("`--ligand-name BEN`", "`--setup-ligand-name BEN`",
                "`setup: {ligand_name: BEN}`", "`--ligand-pose file`",
                "`setup: {ligand_pose: file}`"):
        assert way in refusal.message, way
    assert not (tmp_path / "o" / "prepared.pdb").exists()


def test_what_would_fix_it_gives_the_name_the_structure_has(tmp_path, trypsin) -> None:
    """The card said that the value is yours to choose, beside a refusal that
    gives it."""
    from fastmdxplora.remedies import remedy_for

    pytest.importorskip("rdkit")
    with pytest.raises(LigandError) as caught:
        _setup(trypsin, tmp_path / "o", ligand=str(BEN))
    refusal = refusal_of(caught.value)
    remedy = remedy_for(refusal)
    assert "If it is the structure's BEN, set `setup.ligand_name: BEN`" in remedy.fix
    assert "`setup.ligand_pose: file`" in remedy.fix
    assert remedy.settings == ("setup.ligand_name", "setup.ligand_pose")
    record = refusal.as_dict()
    record["details"]["structure_ligands"] = ["BEN", "HEM", "BEN"]
    # The one the refusal says it may be, and all of them where it says none.
    assert "the structure's BEN, set" in remedy_for(record).fix
    assert "(BEN, HEM)" in remedy_for({**record, "message": "It has no place."}).fix


def test_what_the_refusal_says_to_write_is_a_config_that_reads(tmp_path, trypsin) -> None:
    """The first wording gave a list the schema refuses for several."""
    import re

    import yaml

    from fastmdxplora.config.loader import validate_config

    copies = tmp_path / "BEN.sdf"
    copies.write_bytes(BEN.read_bytes())
    for names, files in ((["LIG"], [BEN]), (["ONE", "TWO"], [BEN, copies])):
        with pytest.raises(LigandError) as caught:
            _judged(names, files, trypsin)
        blocks = re.findall(r"`(setup: \{.*?\})`", str(caught.value))
        assert blocks
        for block in blocks:
            validate_config({"systems": [{"system": "a.pdb"}], **yaml.safe_load(block)})


def test_one_named_or_placed_on_purpose_is_not(trypsin) -> None:
    _judged(["BEN"], [BEN], trypsin)
    _judged(["LIG"], [BEN], trypsin, "file")
    # `structure` refuses it itself, where the pose is taken.
    _judged(["LIG"], [BEN], trypsin, "structure")
    # A second ligand docked beside the structure's own.
    _judged(["BEN", "NEW"], [BEN, BEN], trypsin)


def _with(tmp_path: Path, trypsin: Path, resname: str) -> Path:
    """Trypsin whose benzamidine is called something else."""
    text = trypsin.read_text()
    lines = [line.replace("BEN", resname) if line.startswith("HETATM") else line
             for line in text.splitlines()]
    path = tmp_path / f"{resname}.pdb"
    path.write_text("\n".join(lines) + "\n")
    return path


def test_a_structure_with_no_ligand_takes_the_file_s_pose(tmp_path, trypsin) -> None:
    apo = tmp_path / "apo.pdb"
    apo.write_text("\n".join(line for line in trypsin.read_text().splitlines()
                             if " BEN " not in line) + "\n")
    _judged(["LIG"], [BEN], apo)


@pytest.mark.parametrize("resname", ["GOL", "HEM", "NAG"])
def test_what_is_no_ligand_does_not_stop_a_docked_one(tmp_path, trypsin, resname) -> None:
    """An additive, a haem or a sugar beside a molecule it is not."""
    other = tmp_path / "other.sdf"
    Chem = pytest.importorskip("rdkit.Chem")
    Chem.MolToMolFile(Chem.MolFromSmiles("Cc1ccccc1"), str(other))
    _judged(["LIG"], [other], _with(tmp_path, trypsin, resname))
    # The same component where the file is that molecule.
    with pytest.raises(LigandError, match=resname):
        _judged(["LIG"], [BEN], _with(tmp_path, trypsin, resname))


def test_another_molecule_is_not_called_the_structure_s(tmp_path, trypsin) -> None:
    Chem = pytest.importorskip("rdkit.Chem")
    other = tmp_path / "docked.sdf"
    Chem.MolToMolFile(Chem.MolFromSmiles("Cc1ccccc1"), str(other))
    with pytest.raises(LigandError) as caught:
        _judged(["LIG"], [other], trypsin)
    assert "By its heavy atoms it is not BEN. If it is meant to start" in str(caught.value)
    assert refusal_of(caught.value).details["option"] == "setup.ligand_pose"


def test_several_ligands_are_told_to_name_their_files(tmp_path, trypsin) -> None:
    pytest.importorskip("rdkit")
    hit = tmp_path / "hit1.sdf"
    hit.write_bytes(BEN.read_bytes())
    Chem = pytest.importorskip("rdkit.Chem")
    other = tmp_path / "cpd.sdf"
    Chem.MolToMolFile(Chem.MolFromSmiles("Cc1ccccc1"), str(other))
    with pytest.raises(LigandError) as caught:
        _judged(["CPD", "HIT"], [other, hit], trypsin)
    said = str(caught.value)
    assert "rename hit1.sdf to BEN_hit1.sdf" in said and "rename cpd.sdf" not in said
    assert "take BEN out of the structure file" in said


def _two_copies(tmp_path: Path, trypsin: Path) -> Path:
    lines = trypsin.read_text().splitlines()
    again = [line[:22] + " 999" + line[26:30] + f"{float(line[30:38]) + 40:8.3f}" + line[38:]
             for line in lines if line.startswith("HETATM") and line[17:20] == "BEN"]
    path = tmp_path / "two.pdb"
    path.write_text("\n".join([line for line in lines if not line.startswith("END")]
                              + again) + "\n")
    return path


def test_a_second_copy_is_a_place_too(tmp_path, trypsin) -> None:
    pytest.importorskip("rdkit")
    two = _two_copies(tmp_path, trypsin)
    with pytest.raises(LigandError):
        _judged(["BEN", "HIT"], [BEN, BEN], two)
    with pytest.raises(LigandError, match="2 copies of BEN") as caught:
        _judged(["ONE", "TWO"], [BEN, BEN], two)
    assert "BEN and BEN" not in str(caught.value)
    assert _judged(["BEN", "BEN"], [BEN, BEN], two) is None
    assert "holds 2 copies of BEN, and 1 is supplied" in _judged(["BEN"], [BEN], two)


def test_a_file_that_is_not_there_is_said_by_its_loading(trypsin) -> None:
    assert _judged(["LIG"], ["nowhere.sdf"], trypsin) is None


def test_the_refusal_that_asks_for_the_file_gives_the_whole_command(tmp_path, trypsin) -> None:
    with pytest.raises(Exception) as caught:
        _setup(trypsin, tmp_path / "o")
    refusal = refusal_of(caught.value)
    assert refusal.code == "setup.ligand.chemistry_needed"
    assert "download/BEN_ideal.sdf" in refusal.message
    assert "`--ligand BEN_ideal.sdf --ligand-name BEN`" in refusal.message
    assert "usually the neutral form" in refusal.message and "pH 7.4" in refusal.message


def test_several_copies_are_one_file_each() -> None:
    from types import SimpleNamespace as Of

    from fastmdxplora.setup.pipeline import _as_files

    said = _as_files([Of(resname="ATP", instances=(1, 2)), Of(resname="GNP", instances=(1,))])
    assert "`--ligand ATP_ideal.sdf ATP_ideal.sdf GNP_ideal.sdf`" in said
    assert "`setup: {ligand: [ATP_ideal.sdf, ATP_ideal.sdf, GNP_ideal.sdf]}`" in said
    # A file's first three letters name its ligand: AU_ideal.sdf is "AU_".
    assert "`--ligand AU.sdf GNP_ideal.sdf`" in _as_files(
        [Of(resname="AU", instances=(1,)), Of(resname="GNP", instances=(1,))])


def test_the_pose_has_a_flag_on_both_commands() -> None:
    from fastmdxplora.cli.main import _build_parser

    parser = _build_parser()
    assert parser.parse_args(["setup", "--system", "a.pdb", "--ligand-pose", "file"])
    assert parser.parse_args(["explore", "--system", "a.pdb", "--setup-ligand-pose", "file"])


def test_one_file_is_told_the_name_and_no_more(trypsin) -> None:
    pytest.importorskip("rdkit")
    with pytest.raises(LigandError) as caught:
        _judged(["LIG"], [BEN], trypsin)
    said = str(caught.value)
    assert "give it that name, `--ligand-name BEN`" in said and "no more copies" not in said


def test_no_more_files_are_the_structure_s_than_it_has_copies(tmp_path, trypsin) -> None:
    """Two files of the one BEN were told to be its "2 copies", and both to be
    named for it, which was then refused."""
    pytest.importorskip("rdkit")
    copies = []
    for name in ("one.sdf", "two.sdf"):
        copies.append(tmp_path / name)
        copies[-1].write_bytes(BEN.read_bytes())
    with pytest.raises(LigandError) as caught:
        _judged(["ONE", "TWO"], copies, trypsin)
    said = str(caught.value)
    assert "2 copies of BEN" not in said and "If one.sdf is the structure's BEN" in said
    assert "give that file alone, with `--ligand-name BEN`" in said.replace("\n", " ")
    assert "rename" not in said
    copies.append(tmp_path / "new.mol")
    copies[-1].write_text("")
    with pytest.raises(LigandError) as caught:
        _judged(["ONE", "TWO", "NEW"], copies, trypsin)
    said = str(caught.value)
    assert "rename one.sdf to BEN_one.sdf" in said and "rename two.sdf" not in said
    assert "no more copies of BEN, so leave the other files of it out" in said


def test_a_two_letter_residue_is_a_whole_file_name(tmp_path, trypsin) -> None:
    pytest.importorskip("rdkit")
    from fastmdxplora.setup.prepare import _resolve_ligand_names

    short = tmp_path / "short.pdb"
    short.write_text(trypsin.read_text().replace(" BEN ", "  BN "))
    hit, new = tmp_path / "hit1.sdf", tmp_path / "new.mol"
    hit.write_bytes(BEN.read_bytes())
    new.write_text("")
    with pytest.raises(LigandError) as caught:
        _judged(["HIT", "NEW"], [hit, new], short)
    assert "rename hit1.sdf to BN.sdf" in str(caught.value)
    assert _resolve_ligand_names([tmp_path / "BN.sdf", new], None)[0] == "BN"


def test_two_files_of_one_residue_name_are_both_named(tmp_path, trypsin) -> None:
    """`hit_1.sdf` and `hit_2.sdf` are both HIT: only the second was named."""
    pytest.importorskip("rdkit")
    held = trypsin.read_text().splitlines(keepends=True)
    ben = [line for line in held if line[17:20] == "BEN" and line.startswith("HETATM")]
    trypsin.write_text("".join(
        [line for line in held if not line.startswith(("CONECT", "MASTER", "END"))]
        + [line[:21] + "B" + line[22:] for line in ben] + ["END\n"]))
    copies = [tmp_path / "hit_1.sdf", tmp_path / "hit_2.sdf"]
    for path in copies:
        path.write_bytes(BEN.read_bytes())
    with pytest.raises(LigandError) as caught:
        _judged(["HIT", "HIT"], copies, trypsin)
    said = str(caught.value)
    assert "2 copies of BEN" in said
    assert "rename hit_1.sdf to BEN_hit_1.sdf, rename hit_2.sdf to BEN_hit_2.sdf" in said


def test_two_residues_of_the_same_atoms_each_take_a_file(tmp_path, trypsin) -> None:
    pytest.importorskip("rdkit")
    held = trypsin.read_text().splitlines(keepends=True)
    ben = [line for line in held if line[17:20] == "BEN" and line.startswith("HETATM")]
    trypsin.write_text("".join(
        [line for line in held if not line.startswith(("CONECT", "MASTER", "END"))]
        + [line[:17] + "BEX B" + line[22:] for line in ben] + ["END\n"]))
    copies = [tmp_path / "one.sdf", tmp_path / "two.sdf"]
    for path in copies:
        path.write_bytes(BEN.read_bytes())
    with pytest.raises(LigandError) as caught:
        _judged(["ONE", "TWO"], copies, trypsin)
    said = str(caught.value)
    assert "BEN_one.sdf" in said and "BEX_two.sdf" in said and "leave" not in said
