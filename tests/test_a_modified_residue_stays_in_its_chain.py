"""A modified residue is replaced where it is, not removed as a heterogen.

Setup removed heterogens before it looked for modified residues, and
PDBFixer's removal keeps standard names only. A structure with no ion to
keep lost every selenomethionine: rebuilt from the sequence without its
coordinates, left out at a chain's end, or gone where the file has no
sequence.
"""

from __future__ import annotations

import gzip
import sys
import types
from pathlib import Path

import pytest

app = pytest.importorskip("openmm.app")

from openmm import unit  # noqa: E402

from fastmdxplora.setup import pdbfix  # noqa: E402

ASSEMBLIES = Path(__file__).parent / "data" / "assemblies"
REPLACED = {"MSE": "MET", "SEP": "SER"}


def _backbone(name, number, x, chain="A", serial=1):
    """N, CA and C along x, 0.133 nm from the next residue 0.38 nm on."""
    return "".join(
        f"HETATM{serial + k:>5}  {atom:<3} {name:>3} {chain}{number:>4}    "
        f"{x + at:8.3f}{0.0:8.3f}{0.0:8.3f}  1.00  0.00           {atom[0]}\n"
        for k, (atom, at) in enumerate((("N", 0.0), ("CA", 1.2), ("C", 2.47))))


class _Fixer:
    """PDBFixer's two calls that matter here, over a real topology."""

    def __init__(self, path):
        pdb = app.PDBFile(str(path))
        self.topology, self.positions = pdb.topology, pdb.positions

    def findNonstandardResidues(self):
        self.nonstandardResidues = [(r, REPLACED[r.name]) for r in self.topology.residues()
                                    if r.name in REPLACED]

    def removeHeterogens(self, keepWater=True):  # noqa: N802, N803 - PDBFixer's name
        """As PDBFixer removes them: the standard names stay, and nothing else."""
        keep = {"GLY", "MET", "N", "UNK"} | ({"HOH"} if keepWater else set())
        pdbfix._delete_residues(self, [r for r in self.topology.residues()
                                       if r.name not in keep])

    def names(self):
        return [r.name for r in self.topology.residues()]


@pytest.fixture
def pdbfixer(monkeypatch):
    """PDBFixer's module, and whichever stand-in a test hands the repair."""
    package, module = types.ModuleType("pdbfixer"), types.ModuleType("pdbfixer.pdbfixer")
    module.proteinResidues, module.dnaResidues, module.rnaResidues = ["GLY", "MET"], [], []
    package.pdbfixer = module
    monkeypatch.setitem(sys.modules, "pdbfixer", package)
    monkeypatch.setitem(sys.modules, "pdbfixer.pdbfixer", module)

    def repair(fixer, tmp_path, scheduled=None, **given):
        """`fix_pdb_with_pdbfixer` over ``fixer``, with what it does not do
        itself stubbed: this is about what is removed and replaced."""
        fixer.findMissingResidues = lambda: setattr(
            fixer, "missingResidues", dict(scheduled or {}))
        fixer.findMissingAtoms = lambda: (setattr(fixer, "missingAtoms", {}),
                                          setattr(fixer, "missingTerminals", {}))
        fixer.addMissingAtoms = lambda seed=None: None
        fixer.addMissingHydrogens = lambda pH: None
        fixer.sequences = getattr(fixer, "sequences", [])
        fixer.replaceNonstandardResidues = lambda: fixer.replaced.append(True)
        fixer.replaced = []
        package.PDBFixer = lambda filename: fixer
        source = tmp_path / "given.pdb"
        source.write_text("END\n")
        given.setdefault("built", {})
        pdbfix.fix_pdb_with_pdbfixer(str(source), str(tmp_path / "out.pdb"), ph=7.0, **given)
        return given["built"]

    return repair


CIF = """data_test
loop_
_atom_site.group_PDB
_atom_site.id
_atom_site.type_symbol
_atom_site.label_atom_id
_atom_site.label_comp_id
_atom_site.label_asym_id
_atom_site.label_seq_id
_atom_site.Cartn_x
_atom_site.Cartn_y
_atom_site.Cartn_z
_atom_site.occupancy
_atom_site.B_iso_or_equiv
_atom_site.auth_seq_id
_atom_site.auth_asym_id
_atom_site.pdbx_PDB_model_num
"""


def _cif(tmp_path, residues):
    """The same chain as an mmCIF, which setup reads where a study gives one."""
    rows, serial = [], 1
    for number, (name, x) in enumerate(residues, start=1):
        for atom, at in (("N", 0.0), ("CA", 1.2), ("C", 2.47)):
            rows.append(f"ATOM {serial} {atom[0]} {atom} {name} A {number} "
                        f"{x + at:.3f} 0.000 0.000 1.00 0.00 {number} A 1")
            serial += 1
    path = tmp_path / "in.cif"
    path.write_text(CIF + "\n".join(rows) + "\n")
    return path


def _structure(tmp_path, text):
    path = tmp_path / "in.pdb"
    path.write_text(text + "END\n")
    return _Fixer(path)


def _removed(fixer, sparing=frozenset()):
    modified = pdbfix._modified_in_the_chain(fixer)
    counts = pdbfix._heterogen_residue_counts(fixer.topology, modified)
    pdbfix._remove_heterogens(fixer, keep_water=False, sparing=sparing, modified=modified)
    return counts


def test_it_stays_inside_a_chain_and_at_its_ends(tmp_path, pdbfixer):
    fixer = _structure(tmp_path, "".join(
        _backbone(name, k + 1, 3.8 * k) for k, name in enumerate(("MSE", "GLY", "SEP", "GLY", "MSE"))))
    before = fixer.positions.value_in_unit(unit.nanometer)
    assert _removed(fixer) == {}
    assert fixer.names() == ["MSE", "GLY", "SEP", "GLY", "MSE"]
    assert fixer.positions.value_in_unit(unit.nanometer) == before


def test_one_bound_as_a_ligand_is_still_a_heterogen_and_is_said(tmp_path, pdbfixer):
    """A free phosphoserine or selenomethionine, in the protein's own chain
    as deposits write it, bonded to nothing."""
    fixer = _structure(tmp_path, _backbone("GLY", 1, 0.0) + _backbone("GLY", 2, 3.8)
                       + _backbone("MSE", 301, 30.0) + _backbone("SEP", 302, 60.0)
                       + _backbone("BEN", 303, 90.0))
    assert _removed(fixer, sparing=frozenset({"BEN"})) == {"MSE": 1, "SEP": 1, "BEN": 1}
    assert fixer.names() == ["GLY", "GLY", "BEN"]


@pytest.mark.parametrize("keep", [True, False])
def test_a_structure_whose_heterogens_are_kept_is_repaired(tmp_path, pdbfixer, keep):
    """Setup keeps them for any retained ion (3PTB's calcium), and the repair
    then removes nothing: it read a list it had not made."""
    fixer = _structure(tmp_path, _backbone("GLY", 1, 0.0) + _backbone("MSE", 2, 3.8))
    built = pdbfixer(fixer, tmp_path, keep_heterogens=keep)
    assert fixer.names() == ["GLY", "MSE"]
    assert len(built["replaced"]) == 1


def test_nothing_modified_leaves_the_removal_to_pdbfixer(tmp_path):
    fixer = _structure(tmp_path, _backbone("GLY", 1, 0.0) + _backbone("GLY", 2, 3.8))
    called = []
    fixer.removeHeterogens = lambda keepWater: called.append(keepWater)
    pdbfix._remove_heterogens(fixer, keep_water=True, sparing=frozenset(),
                              modified=pdbfix._modified_in_the_chain(fixer))
    assert called == [True]


@pytest.mark.parametrize("name, standard, said", [
    ("SEP", "SER", "its phosphate is not kept"),
    ("MSE", "MET", "its selenium becomes sulfur"),
    # A MODRES record decides what it is replaced by, and it is not always
    # the usual one.
    ("ORN", "ALA", "its side chain becomes that of ALA"),
    ("DAL", "ALA", "it is named for the L form, at the D coordinates it was deposited at"),
    ("ZZZ", "GLY", "what distinguishes it from GLY is not kept")])
def test_what_a_replacement_costs_is_said_of_the_residue_it_becomes(name, standard, said):
    assert pdbfix._replacement_said(name, standard) == said


def test_a_chain_whose_sequence_matches_nothing_is_said_after_a_removal(
        tmp_path, pdbfixer):
    """Through the repair, with a water to strip: removing anything rebuilds
    the topology, and the residues spared are other objects by then."""
    fixer = _structure(tmp_path, _backbone("MSE", 1, 0.0) + _backbone("GLY", 2, 3.8)
                       + _backbone("HOH", 300, 40.0))
    fixer.sequences = [types.SimpleNamespace(chainId="A", residues=["MET", "GLY", "GLY"])]
    built = pdbfixer(fixer, tmp_path, keep_water=False)
    assert fixer.names() == ["MSE", "GLY"]
    assert built["sequence_not_matched"] == ["A"]
    # Its loop scheduled, there is nothing to say.
    fixer = _structure(tmp_path, _backbone("MSE", 1, 0.0) + _backbone("GLY", 2, 3.8)
                       + _backbone("HOH", 300, 40.0))
    fixer.sequences = [types.SimpleNamespace(chainId="A", residues=["MET", "GLY", "GLY"])]
    built = pdbfixer(fixer, tmp_path, keep_water=False, scheduled={(0, 2): ["GLY"]})
    assert built["sequence_not_matched"] == []


def test_a_chain_whose_sequence_matches_nothing_is_said(tmp_path, pdbfixer):
    """SEQRES naming MET where the coordinates hold MSE: PDBFixer matches
    neither, so its unresolved residues are not built, silently."""
    fixer = _structure(tmp_path, _backbone("MSE", 1, 0.0) + _backbone("GLY", 2, 3.8))
    fixer.sequences = [types.SimpleNamespace(chainId="A", residues=["MET", "GLY", "GLY"])]
    fixer.missingResidues = {}
    modified = pdbfix._modified_in_the_chain(fixer)
    assert pdbfix._chains_not_matched(fixer, modified) == ["A"]
    # Matched, or scheduled, or no modified residue of its own: nothing said.
    fixer.missingResidues = {(0, 2): ["GLY"]}
    assert pdbfix._chains_not_matched(fixer, modified) == []
    fixer.missingResidues = {}
    assert pdbfix._chains_not_matched(fixer, []) == []
    fixer.sequences = [types.SimpleNamespace(chainId="A", residues=["MSE", "GLY"])]
    assert pdbfix._chains_not_matched(fixer, modified) == []


def test_a_site_named_for_the_residue_it_already_is_is_not_replaced(tmp_path, pdbfixer):
    """A MODRES glycosylation site says ASN to ASN."""
    fixer = _structure(tmp_path, _backbone("ASN", 1, 0.0) + _backbone("GLY", 2, 3.8))
    fixer.findNonstandardResidues = lambda: setattr(
        fixer, "nonstandardResidues", [(next(iter(fixer.topology.residues())), "ASN")])
    built = pdbfixer(fixer, tmp_path, keep_heterogens=True)
    assert fixer.replaced == [] and built["replaced"] == []


class TestWhatCannotBeReplaced:
    """A residue bonded into a chain that PDBFixer can neither keep nor
    replace was removed, leaving a hole in the protein with nothing said."""

    def _fixer(self, tmp_path, name="CRO"):
        return _structure(tmp_path, _backbone("GLY", 1, 0.0) + _backbone(name, 2, 3.8)
                          + _backbone("GLY", 3, 7.6))

    def test_one_bonded_through_its_own_atoms_is_found(self, tmp_path, pdbfixer):
        """A chromophore is bonded N1 to C3, not C to N (1EMA), so the
        backbone's names say nothing about it."""
        from fastmdxplora.refusals import StudyError

        chain = (_backbone("GLY", 1, 0.0)
                 + "HETATM   10  N1  CRO A   2       2.600   0.000   0.000"
                   "  1.00  0.00           N\n"
                 + "HETATM   11  C3  CRO A   2       3.900   0.000   0.000"
                   "  1.00  0.00           C\n"
                 + "ATOM     12  N   GLY A   3       5.200   0.000   0.000"
                   "  1.00  0.00           N\n")
        with pytest.raises(StudyError, match="CRO A:2 is bonded into a chain"):
            pdbfixer(_structure(tmp_path, chain), tmp_path)

    def test_it_is_refused_by_name(self, tmp_path, pdbfixer):
        from fastmdxplora.refusals import StudyError

        fixer = self._fixer(tmp_path)
        with pytest.raises(StudyError, match="CRO A:2 is bonded into a chain") as refused:
            pdbfixer(fixer, tmp_path)
        assert refused.value.refusal.code == "setup.structure.residue_unreplaceable"
        assert "keep_heterogens" in str(refused.value)

    @pytest.mark.parametrize("keep", [False, True])
    def test_one_given_as_the_ligand_is_refused(self, tmp_path, pdbfixer, keep):
        """Taken out and put back as a free molecule, it left the chain open."""
        from fastmdxplora.refusals import StudyError

        with pytest.raises(StudyError, match="describes a free molecule") as refused:
            pdbfixer(self._fixer(tmp_path), tmp_path, reinstated=("CRO",),
                     keep_heterogens=keep)
        assert refused.value.refusal.code == "setup.structure.residue_unreplaceable"
        assert "CRO A:2" in str(refused.value)

    def test_nor_one_that_is_replaced_or_standard(self, tmp_path, pdbfixer):
        pdbfixer(self._fixer(tmp_path, "MSE"), tmp_path)
        pdbfixer(self._fixer(tmp_path, "GLY"), tmp_path)

    @pytest.mark.parametrize("name", ["UNK", "N", "ACE"])
    def test_nor_a_residue_the_removal_itself_keeps(self, tmp_path, pdbfixer, name):
        """An unknown residue of a low-resolution model, PDBFixer's `N`, a cap."""
        pdbfixer(self._fixer(tmp_path, name), tmp_path)

    def test_nor_a_nucleic_acid(self, tmp_path):
        """Its chain is bonded through O3' and P, and DA and DI are names
        this module did not list."""
        rows, serial = [], 1
        for number, name in enumerate(("DA", "DI", "DT"), start=1):
            for atom, at in (("P", 0.0), ("O3'", 1.6)):
                rows.append(f"ATOM  {serial:>5}  {atom:<3} {name:>3} A{number:>4}    "
                            f"{6.0 * number + at:8.3f}{0.0:8.3f}{0.0:8.3f}"
                            f"  1.00  0.00           {atom[0]}\n")
                serial += 1
        path = tmp_path / "dna.pdb"
        path.write_text("".join(rows) + "END\n")
        fixer = _Fixer(path)
        assert pdbfix._unreplaceable_in_the_chain(fixer, [], frozenset()) == []

    def test_one_the_study_asks_to_leave_as_it_is(self, tmp_path, pdbfixer):
        """`replace_nonstandard_residues: false` keeps it only where the
        heterogens are kept; otherwise the removal takes it."""
        from fastmdxplora.refusals import StudyError

        with pytest.raises(StudyError, match="says not to put the standard") as refused:
            pdbfixer(self._fixer(tmp_path, "MSE"), tmp_path, replace_nonstandard=False)
        assert "keep_heterogens" in str(refused.value)
        pdbfixer(self._fixer(tmp_path, "MSE"), tmp_path, replace_nonstandard=False,
                 keep_heterogens=True)

    def test_nor_a_glycan_however_many_sugars_it_holds(self, tmp_path):
        """ASN-NAG-NAG-BMA: the middle sugar is bonded on both sides, and the
        run reaches the protein at one end only. Removing a glycan is the
        ordinary choice, already decided and reported by the classifier."""
        def atom(kind, serial, name, res, seq, x, y, element):
            return (f"{kind:<6}{serial:>5}  {name:<3} {res:>3} A{seq:>4}    "
                    f"{x:8.3f}{y:8.3f}{0.0:8.3f}  1.00  0.00           {element}\n")

        path = tmp_path / "glyco.pdb"
        path.write_text(
            atom("ATOM", 1, "N", "ASN", 1, 0.0, 0.0, "N")
            + atom("ATOM", 2, "CA", "ASN", 1, 1.2, 0.0, "C")
            + atom("ATOM", 3, "C", "ASN", 1, 2.47, 0.0, "C")
            + atom("ATOM", 4, "ND2", "ASN", 1, 1.2, 1.5, "N")
            + atom("HETATM", 5, "C1", "NAG", 300, 1.2, 2.9, "C")
            + atom("HETATM", 6, "O4", "NAG", 300, 1.2, 4.3, "O")
            + atom("HETATM", 7, "C1", "NAG", 301, 1.2, 5.7, "C")
            + atom("HETATM", 8, "O4", "NAG", 301, 1.2, 7.1, "O")
            + atom("HETATM", 9, "C1", "BMA", 302, 1.2, 8.5, "C")
            + atom("ATOM", 10, "N", "GLY", 2, 3.8, 0.0, "N")
            + atom("ATOM", 11, "CA", "GLY", 2, 5.0, 0.0, "C")
            + atom("ATOM", 12, "C", "GLY", 2, 6.27, 0.0, "C") + "END\n")
        assert pdbfix._unreplaceable_in_the_chain(_Fixer(path), [], frozenset()) == []

    def test_nor_one_the_classifier_has_explained(self, tmp_path):
        """What `heterogens: auto` decided and reported stands."""
        fixer = self._fixer(tmp_path)
        assert pdbfix._unreplaceable_in_the_chain(
            fixer, [], frozenset(), ("CRO",)) == []

    def test_nor_one_bonded_to_nothing(self, tmp_path, pdbfixer):
        """A buffer molecule in the chain's own file is removed as before."""
        fixer = _structure(tmp_path, _backbone("GLY", 1, 0.0) + _backbone("GLY", 2, 3.8)
                           + _backbone("CRO", 301, 40.0))
        pdbfixer(fixer, tmp_path)
        assert fixer.names() == ["GLY", "GLY"]


class TestAModificationThatCarriesTheChemistry:
    """Replacing a phosphoserine is a question, not a default."""

    def _fixer(self, tmp_path, name="SEP"):
        return _structure(tmp_path, _backbone("GLY", 1, 0.0) + _backbone(name, 2, 3.8))

    @pytest.mark.parametrize("keep", [True, False])
    def test_it_is_refused_where_the_study_did_not_say(self, tmp_path, pdbfixer, keep):
        from fastmdxplora.refusals import StudyError

        with pytest.raises(StudyError, match="its phosphate is not kept") as refused:
            pdbfixer(self._fixer(tmp_path), tmp_path, replace_stated=False,
                     keep_heterogens=keep)
        assert refused.value.refusal.code == "setup.structure.modification_replaced"
        said = str(refused.value)
        assert "replace_nonstandard_residues: true" in said
        assert "replace_nonstandard_residues: false" in said

    def test_a_study_that_says_so_is_not_asked(self, tmp_path, pdbfixer):
        built = pdbfixer(self._fixer(tmp_path), tmp_path, replace_stated=True)
        assert built["replaced"] == ["SEP A:2 to SER (its phosphate is not kept)"]

    @pytest.mark.parametrize("name", ["HIP", "SEC", "NEP"])
    def test_a_name_pdbfixer_does_not_replace_is_not_asked_about(
            self, tmp_path, pdbfixer, name):
        """A protonation variant and the like: nothing replaces them, so
        there is nothing to ask. They reach the removal as before."""
        fixer = self._fixer(tmp_path, name)
        fixer.findNonstandardResidues = lambda: setattr(fixer, "nonstandardResidues", [])
        pdbfixer(fixer, tmp_path, replace_stated=False, keep_heterogens=True)

    def test_a_free_one_kept_beside_an_ion_is_asked_about(self, tmp_path, pdbfixer):
        """Setup keeps the heterogens to hold a coordinated ion, so a free
        phosphoserine is not removed, and would be replaced."""
        from fastmdxplora.refusals import StudyError

        fixer = _structure(tmp_path, _backbone("GLY", 1, 0.0) + _backbone("GLY", 2, 3.8)
                           + _backbone("SEP", 301, 40.0))
        with pytest.raises(StudyError, match="its phosphate is not kept"):
            pdbfixer(fixer, tmp_path, replace_stated=False, keep_heterogens=True)

    def test_a_selenomethionine_is_replaced_without_asking(self, tmp_path, pdbfixer):
        built = pdbfixer(self._fixer(tmp_path, "MSE"), tmp_path, replace_stated=False)
        assert built["replaced"] == ["MSE A:2 to MET (its selenium becomes sulfur)"]

    def test_the_study_s_own_setting_is_what_decides(self):
        """`_repair_arguments` says whether the study chose, not what the
        default is."""
        from fastmdxplora.setup.pipeline import _repair_arguments

        params = {"ph": 7.0, "keep_water": False, "replace_nonstandard_residues": True,
                  "_replace_nonstandard_stated": False}
        assert _repair_arguments(params, "in.pdb")["replace_stated"] is False
        params["_replace_nonstandard_stated"] = True
        assert _repair_arguments(params, "in.pdb")["replace_stated"] is True


def test_an_mmcif_chain_is_read_the_same_way(tmp_path):
    """A study may give its structure as an mmCIF; the chain is the chain."""
    pytest.importorskip("openmm", reason="requires the [md] extra")
    from openmm.app import PDBxFile

    path = _cif(tmp_path, [("MSE", 0.0), ("GLY", 3.8), ("SEP", 7.6)])
    cif = PDBxFile(str(path))
    fixer = types.SimpleNamespace(
        topology=cif.topology, positions=cif.positions,
        findNonstandardResidues=lambda: None,
        nonstandardResidues=[(r, REPLACED[r.name]) for r in cif.topology.residues()
                             if r.name in REPLACED])
    assert [r.name for r in pdbfix._modified_in_the_chain(fixer)] == ["MSE", "SEP"]


@pytest.mark.parametrize("sequence", [True, False])
def test_a_real_structure_keeps_the_place_of_each(tmp_path, sequence):
    """1AKE's chain A with its methionines written as selenomethionine, the
    first residue among them."""
    pytest.importorskip("pdbfixer", reason="requires the [md] extra")

    def chain(line, at):
        return line[at:at + 1] == "A"

    lines, wanted = [], {}
    for line in gzip.decompress((ASSEMBLIES / "1AKE.pdb.gz").read_bytes()).decode().splitlines():
        if line.startswith("SEQRES") and chain(line, 11) and sequence:
            lines.append(line.replace("MET", "MSE"))
        elif line.startswith("ATOM") and chain(line, 21):
            if line[17:20] == "MET":
                atom = line[12:16].strip()
                if atom in ("N", "CA", "C", "O", "CB", "CG"):
                    wanted[(int(line[22:26]), atom)] = line[30:54]
                line = "HETATM" + line[6:17] + "MSE" + line[20:]
                if atom == "SD":
                    line = line[:12] + "SE  " + line[16:76] + "SE" + line[78:]
            lines.append(line)
    source, out = tmp_path / "mse.pdb", tmp_path / "out.pdb"
    source.write_text("\n".join(lines + ["TER", "END"]) + "\n")
    built: dict = {}
    pdbfix.fix_pdb_with_pdbfixer(str(source), str(out), ph=7.0, built=built)

    got = {(int(line[22:26]), line[12:16].strip()): line[30:54]
           for line in out.read_text().splitlines()
           if line.startswith("ATOM") and line[17:20] == "MET"}
    assert (1, "CA") in wanted
    assert set(wanted) <= set(got)
    for key, place in wanted.items():
        assert [float(got[key][k:k + 8]) for k in (0, 8, 16)] == pytest.approx(
            [float(place[k:k + 8]) for k in (0, 8, 16)], abs=0.002), key
    assert len(built["replaced"]) == len({number for number, _ in wanted})
    assert built["residues"] == 0


def test_a_loop_is_built_where_the_sequence_gives_the_standard_name(tmp_path):
    """SEQRES says MET of a residue modelled as MSE. The chain matched
    nowhere, and 49 was bonded to 53 across 4.2 A."""
    pytest.importorskip("pdbfixer", reason="requires the [md] extra")
    lines = []
    for line in gzip.decompress((ASSEMBLIES / "1AKE.pdb.gz").read_bytes()).decode().splitlines():
        if line.startswith("SEQRES") and line[11:12] == "A":
            lines.append(line)
        elif line.startswith("ATOM") and line[21:22] == "A" and not 50 <= int(line[22:26]) <= 52:
            if line[17:20] == "MET" and int(line[22:26]) == 34:
                line = "HETATM" + line[6:17] + "MSE" + line[20:]
                if line[12:16].strip() == "SD":
                    line = line[:12] + "SE  " + line[16:76] + "SE" + line[78:]
            lines.append(line)
    source, out = tmp_path / "mse.pdb", tmp_path / "out.pdb"
    source.write_text("\n".join(lines + ["TER", "END"]) + "\n")
    built: dict = {}
    pdbfix.fix_pdb_with_pdbfixer(str(source), str(out), ph=7.0, built=built)
    assert built["residues"] == 3 and built["sequence_not_matched"] == []
    assert [said.split(" (")[0] for said in built["replaced"]] == ["MSE A:34 to MET"]
    names = [line[17:20] for line in out.read_text().splitlines()
             if line.startswith("ATOM") and line[12:16] == " CA "]
    assert len(names) == 214
