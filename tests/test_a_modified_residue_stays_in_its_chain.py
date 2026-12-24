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
        f"HETATM{serial + k:>5}  {atom:<3} {name} {chain}{number:>4}    "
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
