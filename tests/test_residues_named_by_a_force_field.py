"""A residue is measured whole whatever force field named it.

MDTraj knows a residue by its name twice: whether it is of a protein, and which
bonds it has. GROMACS's LYSH was left out of the protein; HISH, CYS2, ASH and
the like were in it with no bonds, so their hydrogens gave no hydrogen bond;
CHARMM's calcium, CAL, was counted as protein. None of it with a word.
"""

from __future__ import annotations

from pathlib import Path

import mdtraj as md
import numpy as np
import pytest

from fastmdxplora.analysis.connectivity import (
    complete_protein_bonds, has_polar_hydrogens, split_at_chain_ends)
from fastmdxplora.analysis.loading import load_trajectory
from fastmdxplora.refusals import StudyError


def _peptide(names: list[str], *, chains: int = 1) -> md.Trajectory:
    """A peptide of ``names`` with every atom a template gives and a hydrogen or
    two on the nitrogens, its two chains 3 nm apart."""
    templates = _templates()
    topology, xyz = md.Topology(), []
    for c in range(chains):
        chain = topology.add_chain()
        for i, name in enumerate(names):
            residue = topology.add_residue(name, chain, i + 1)
            atoms = ["N", "H", "CA", "HA", "C", "O", *templates[name[:3]]]
            if i == 0:
                atoms += ["H2", "H3"]
            if i == len(names) - 1:
                atoms += ["OXT"]
            for k, atom in enumerate(atoms):
                topology.add_atom(atom, md.element.get_by_symbol(atom[0]), residue)
                xyz.append([0.38 * i + 0.01 * (k % 3), 0.1 * (k % 5) + 3.0 * c, 0.1 * (k // 5)])
    return md.Trajectory(np.array([xyz], dtype=np.float32), topology)


def _templates() -> dict[str, list[str]]:
    lysine = ["CB", "HB2", "HB3", "CG", "HG2", "HG3", "CD", "HD2", "HD3", "CE", "HE2", "HE3",
              "NZ", "HZ1", "HZ2", "HZ3"]
    return {"GLY": ["HA2"], "LYS": lysine,
            "HIS": ["CB", "HB2", "HB3", "CG", "ND1", "HD1", "CE1", "HE1", "CD2", "HD2",
                    "NE2", "HE2"],
            "CYS": ["CB", "HB2", "HB3", "SG", "HG"],
            "ASP": ["CB", "HB2", "HB3", "CG", "OD1", "OD2", "HD2"]}


def _bonds(topology: md.Topology) -> set[frozenset[str]]:
    return {frozenset((f"{a.residue.resSeq}{a.name}", f"{b.residue.resSeq}{b.name}"))
            for a, b in topology.bonds}


def _saved(tmp_path: Path, frames: md.Trajectory, suffix: str) -> tuple[str, str]:
    top, traj = tmp_path / f"top.{suffix}", tmp_path / "frames.xtc"
    frames.save(str(top))
    md.join([frames, frames]).save_xtc(str(traj))
    return str(traj), str(top)


@pytest.mark.parametrize("name", [
    "LYSH", "LYSN", "HISA", "HISB", "HISD", "HISE", "HISH", "CYSH", "CYS2", "ASPH", "ASPP"])
@pytest.mark.parametrize("suffix", ["gro", "pdb"])
def test_a_residue_has_the_bonds_of_its_own_kind(tmp_path: Path, name: str, suffix: str) -> None:
    frames = _peptide(["GLY", name, "GLY"])
    plain = load_trajectory(*_saved(_made(tmp_path / "plain"),
                                    _peptide(["GLY", name[:3], "GLY"]), suffix))
    named = load_trajectory(*_saved(_made(tmp_path / "named"), frames, suffix))
    assert len(named.topology.select("protein")) == named.n_atoms
    assert _bonds(named.topology) == _bonds(plain.topology)
    assert {i.index for pair in named.topology.bonds for i in pair} == set(range(named.n_atoms))


def _made(folder: Path) -> Path:
    folder.mkdir()
    return folder


@pytest.mark.parametrize(("hydrogen", "heavy"), [
    ("HN", "N"), ("HT1", "N"), ("H", "N"), ("H3", "N"), ("1H", "N"), ("HA", "CA"), ("HA2", "CA"),
    ("HB1", "CB"), ("1HB", "CB"), ("HG11", "CG1"), ("HD1", "ND1"), ("HD2", "CD2"),
    ("HE21", "NE2"), ("HE2", "NE2"), ("HE1", "CE1"), ("HZ3", "NZ"), ("HH12", "NH1"), ("HG", "SG"), ("HH", "OH"), ("HXT", "OXT"), ("HD1", "CD")])
def test_a_hydrogen_is_known_by_its_name(hydrogen: str, heavy: str) -> None:
    from fastmdxplora.analysis.connectivity import _heavy_of

    of = {"ND1": ("ND1", "CD2"), "CD2": ("ND1", "CD2"), "NE2": ("NE2", "CE1"),
          "CE1": ("NE2", "CE1"), "CG1": ("CG1", "CG2"), "NH1": ("NH1", "NH2")}
    atoms = {name: name for name in ("N", "CA", "C", "O", "CB", *of.get(heavy, (heavy,)))}
    assert _heavy_of(hydrogen, atoms) == heavy


def test_a_calcium_of_charmm_is_not_protein() -> None:
    frames = _peptide(["GLY", "GLY"])
    ion = frames.topology.add_residue("CAL", frames.topology.add_chain(), 1)
    frames.topology.add_atom("CAL", md.element.calcium, ion)
    assert len(frames.topology.select("protein")) == frames.n_atoms
    assert len(frames.topology.select("resname CAL")) == 1


def test_two_chains_that_the_file_gives_as_one_are_two(tmp_path: Path) -> None:
    from fastmdxplora.analysis.end_to_end import EndToEndDistance

    two = _peptide(["GLY", "GLY", "GLY"], chains=2)
    one = load_trajectory(*_saved(tmp_path, two, "gro"))
    assert one.topology.n_chains == 1
    assert "1N" not in {name for pair in _bonds(one.topology) if "3C" in pair for name in pair}
    assert split_at_chain_ends(one.topology).n_chains == 2
    measured = EndToEndDistance(output_dir=str(tmp_path / "e")).compute(one)
    assert np.allclose(np.asarray(measured)[0], [0.76, 0.76], atol=0.03)


@pytest.mark.parametrize(("selection", "found"), [
    ("name CA", 2), ("protein and not resSeq 2", 2), ("resSeq 1 or resSeq 5", 2)])
def test_a_selection_that_leaves_residues_out_splits_no_chain(tmp_path: Path, selection, found) -> None:
    """Split once cut out, each residue left out was a chain's end, and by
    ``name CA`` two chains given as one were not seen."""
    from fastmdxplora.analysis.end_to_end import EndToEndDistance

    two = _peptide(["GLY"] * 5, chains=2)
    one = load_trajectory(*_saved(tmp_path, two, "gro"))
    measured = np.asarray(EndToEndDistance(
        output_dir=str(tmp_path / "e"), selection=selection).compute(one))
    assert np.allclose(measured[0], [1.52] * found, atol=0.03)


def test_end_to_end_reads_what_mdtraj_loaded(tmp_path: Path) -> None:
    """From Python, with no loader of ours before it: a residue with no bonds
    was a chain's end."""
    from fastmdxplora.analysis.end_to_end import EndToEndDistance

    _peptide(["GLY", "HISE", "LYSH", "GLY"]).save_gro(str(tmp_path / "a.gro"))
    frames = md.load(str(tmp_path / "a.gro"))
    measured = EndToEndDistance(output_dir=str(tmp_path / "e")).compute(md.join([frames] * 3))
    assert np.allclose(measured, 1.14, atol=0.03)


def test_a_chain_with_its_bonds_is_left_as_it_is() -> None:
    frames = _peptide(["GLY", "ASP", "GLY"])
    frames.topology.create_standard_bonds()
    complete_protein_bonds(frames.topology)
    before = list(frames.topology.bonds)
    assert complete_protein_bonds(frames.topology) == (0, 0)
    assert list(frames.topology.bonds) == before
    assert split_at_chain_ends(frames.topology) is frames.topology


@pytest.mark.parametrize("in_water", [False, True])
def test_no_hydrogens_is_no_count_of_hydrogen_bonds(tmp_path: Path, in_water: bool, caplog) -> None:
    from fastmdxplora.analysis.hbonds import HBonds
    from fastmdxplora.analysis.orchestrator import AnalysisOrchestrator

    whole = _peptide(["GLY", "ASP", "GLY"])
    heavy = whole.atom_slice(whole.topology.select("not element H"))
    if in_water:
        water = heavy.topology.add_residue("HOH", heavy.topology.add_chain(), 1)
        made = [heavy.topology.add_atom(n, md.element.get_by_symbol(n[0]), water)
                for n in ("O", "H1", "H2")]
        for hydrogen in made[1:]:
            heavy.topology.add_bond(made[0], hydrogen)
        heavy = md.Trajectory(np.concatenate(
            [heavy.xyz, np.array([[[0, 0, 5], [0, .1, 5], [.1, 0, 5]]], np.float32)], axis=1),
            heavy.topology)
    with pytest.raises(StudyError, match="has a hydrogen"):
        HBonds(output_dir=str(tmp_path / "h")).compute(heavy)
    assert not has_polar_hydrogens(heavy.topology)
    traj, top = _saved(tmp_path, heavy, "pdb")
    planner = AnalysisOrchestrator(traj, top, output_dir=str(tmp_path / "o"))
    planner.traj = load_trajectory(traj, top)
    caplog.clear()
    assert "hbonds" not in planner._build_plan(None, None)
    assert "hbonds is left out" in caplog.text


def test_what_is_left_out_for_want_of_hydrogens_is_said_once_and_in_the_report(
        tmp_path: Path, caplog) -> None:
    from fastmdxplora.analysis.orchestrator import AnalysisOrchestrator, available_analyses
    from fastmdxplora.report.document import _results_section

    whole = _peptide(["GLY", "ASP", "GLY"])
    heavy = whole.atom_slice(whole.topology.select("not element H"))
    traj, top = _saved(tmp_path, heavy, "pdb")
    for asked, times in ((None, 1), (["rg"], 0)):
        study = tmp_path / f"study{times}"
        caplog.clear()
        left = [n for n in available_analyses() if n not in ("rg", "hbonds")]
        planner = AnalysisOrchestrator(traj, top, output_dir=str(study / "analysis"))
        planner.run(include=asked, exclude=None if asked else left)
        assert caplog.text.count("hbonds is left out") == times
        (study / "report").mkdir()
        assert _results_section(study).count("hbonds is left out") == times
    planner.run(exclude=left)
    planner.run(include=["rg"])
    assert "hbonds is left out" not in _results_section(study)


# --- where one chain ends and the next begins --------------------------------

def _joined(first: list[str], second: list[str], *, names: tuple[str, str] = ("GLY", "GLY"),
            apart: float = 2.0, numbered: int = 1) -> md.Topology:
    """One chain of two residues with the atoms given, C to N ``apart`` nm."""
    topology, xyz = md.Topology(), []
    chain = topology.add_chain()
    for name, atoms, number, x in ((names[0], first, 5, 0.0), (names[1], second, numbered, 1.0)):
        residue = topology.add_residue(name, chain, number)
        for k, atom in enumerate(atoms):
            topology.add_atom(atom, md.element.get_by_symbol(atom.lstrip("123")[0]), residue)
            xyz.append([x, 0.1 * k, 0.0])
    places = np.array(xyz, dtype=np.float32)
    c = next(a.index for a in topology.atoms if a.name == "C")
    n = next(a.index for a in topology.atoms if a.name == "N" and a.residue.index == 1)
    places[n] = places[c] + [apart, 0, 0]
    topology.xyz = places
    return topology


def _is_joined(topology: md.Topology) -> bool:
    return any({a.name, b.name} == {"C", "N"} and a.residue.index != b.residue.index
               for a, b in topology.bonds)


PLAIN = ["N", "H", "CA", "C", "O"]


@pytest.mark.parametrize(("first", "second", "names"), [
    ([*PLAIN, "OXT"], PLAIN, ("GLY", "GLY")),
    (["N", "H", "CA", "C", "OC1", "OC2"], PLAIN, ("GLY", "GLY")),
    (["N", "H", "CA", "C", "O1", "O2"], PLAIN, ("GLY", "GLY")),
    (["N", "H", "CA", "C", "OT1", "OT2"], PLAIN, ("GLY", "GLY")),
    (PLAIN, ["N", "H1", "H2", "H3", "CA", "C", "O"], ("GLY", "GLY")),
    (PLAIN, ["N", "H2", "H3", "CA", "C", "O"], ("GLY", "PRO")),
])
@pytest.mark.parametrize("placed", [True, False])
def test_an_end_is_known_by_its_atoms(first, second, names, placed: bool) -> None:
    topology = _joined(first, second, names=names, numbered=6)
    complete_protein_bonds(topology, topology.xyz if placed else None)
    assert not _is_joined(topology)
    assert split_at_chain_ends(topology).n_chains == 2


def test_the_same_atoms_as_near_as_a_bond_are_bonded() -> None:
    topology = _joined([*PLAIN, "OXT"], PLAIN, apart=0.133, numbered=6)
    complete_protein_bonds(topology, topology.xyz)
    assert _is_joined(topology)


@pytest.mark.parametrize(("apart", "joined"), [(2.0, False), (0.133, True)])
def test_a_chain_numbered_afresh_is_another_where_it_is_far(apart: float, joined: bool) -> None:
    topology = _joined(PLAIN, PLAIN, apart=apart)
    complete_protein_bonds(topology, topology.xyz)
    assert _is_joined(topology) is joined


def test_far_is_measured_across_the_box() -> None:
    topology = _joined(PLAIN, PLAIN, apart=3.0 + 0.133)
    complete_protein_bonds(topology, topology.xyz, np.eye(3) * 3.0)
    assert _is_joined(topology)


@pytest.mark.parametrize("methyl", [("H1", "H2", "H3"), ("HH31", "HH32", "HH33")])
def test_a_methylamide_stays_on_its_chain(methyl: tuple[str, str, str]) -> None:
    """Its methyl's hydrogens are named as a charged amine's."""
    topology = _joined(PLAIN, ["N", "H", "CH3", *methyl], names=("ALA", "NME"), numbered=6)
    complete_protein_bonds(topology)
    assert _is_joined(topology)
    assert split_at_chain_ends(topology).n_chains == 1


def test_a_cap_closes_one_chain_and_opens_another() -> None:
    topology = _joined(["N", "H", "C"], ["CH3", "C", "O", "N"], names=("NME", "ACE"), numbered=6)
    complete_protein_bonds(topology, topology.xyz)
    assert not _is_joined(topology)
    # Named as they are: a methyl CH3 and no N.
    for atom in topology.atoms:
        atom.name = {"C": "CH3", "N": "HH31"}.get(atom.name, atom.name) if (
            atom.residue.name == "NME" or atom.name == "N") else atom.name
    assert split_at_chain_ends(topology).n_chains == 2


def test_a_topology_that_states_its_bonds_is_given_none() -> None:
    """Two rings in one PRMTOP: each closes on itself, not on the other."""
    topology = _joined(PLAIN, PLAIN, numbered=6)
    atoms = list(topology.atoms)
    for start in (0, 5):
        n, h, ca, c, o = atoms[start:start + 5]
        for one, other in ((n, h), (n, ca), (ca, c), (c, o), (c, n)):
            topology.add_bond(one, other)
    assert complete_protein_bonds(topology, topology.xyz) == (0, 0)


# --- names that say two things ------------------------------------------------

def test_an_alanine_cut_to_cal_is_protein() -> None:
    topology = md.Topology()
    chain = topology.add_chain()
    residue = topology.add_residue("CAL", chain, 1)
    for name in ("N", "CA", "C", "O", "CB"):
        topology.add_atom(name, md.element.get_by_symbol(name[0]), residue)
    complete_protein_bonds(topology)
    assert len(topology.select("protein")) == 5
    assert topology.n_bonds == 4


_OWN = {"LSN": "CB CG CD CE NZ", "TYM": "CB CG CD1 CD2 CE1 CE2 CZ OH", "QLN": "CB CG CD OE1 NE2"}


@pytest.mark.parametrize(("name", "called"), [("LSN", "LYS"), ("TYM", "TYR"), ("QLN", "GLN")])
@pytest.mark.parametrize(("atoms", "in_a_chain"), [
    ("N CA C O {own}", True), ("CA", True),
    # A ligand that carries an amino acid, and one that does not.
    ("N CA C O {own} P O1P C1' N9", False), ("N1 C2 C3 O4", False)])
def test_a_name_of_a_residue_and_of_a_ligand_is_read_by_the_atoms(
        name: str, called: str, atoms: str, in_a_chain: bool) -> None:
    from fastmdxplora.ligand_detection import detect_ligands
    from fastmdxplora.protein_names import standard_name
    from fastmdxplora.simulation.metadynamics import detect_ligand

    topology = md.Topology()
    residue = topology.add_residue(name, topology.add_chain(), 1)
    for atom in atoms.format(own=_OWN[name]).split():
        topology.add_atom(atom, md.element.get_by_symbol(atom[0]), residue)
    assert detect_ligand(topology) == (None if in_a_chain else name)
    # Of a chain or not is told there before it is asked (`part_of_a_chain`).
    assert detect_ligands([("A", name, "1")])["resnames"] == [name]
    assert len(topology.select("protein")) == (topology.n_atoms if in_a_chain else 0)
    complete_protein_bonds(topology)
    assert len(topology.select(f"resname {name}")) == topology.n_atoms
    assert standard_name(name) == called
    if in_a_chain:
        assert residue.code == {"LYS": "K", "TYR": "Y", "GLN": "Q"}[called]
        assert topology.n_bonds >= topology.n_atoms - 1


@pytest.mark.parametrize(("atoms", "cap"), [
    (["N", "H", "CH3", "HH31", "HH32", "HH33"], True),
    (["N", "CA", "CB", "SG", "C", "O", "OXT", "C1", "O1"], False)])
def test_nac_is_a_cap_or_a_ligand_by_its_atoms(atoms: list[str], cap: bool) -> None:
    topology = md.Topology()
    residue = topology.add_residue("NAC", topology.add_chain(), 1)
    for name in atoms:
        topology.add_atom(name, md.element.get_by_symbol(name[0]), residue)
    complete_protein_bonds(topology)
    assert bool(len(topology.select("protein"))) is cap


@pytest.mark.parametrize("name", ["NALA", "CLYS", "NHIE", "CGLU"])
def test_a_terminal_residue_of_amber_is_protein(name: str) -> None:
    from fastmdxplora.protein_names import standard_name

    frames = _peptide(["GLY"])
    frames.topology.residue(0).name = name
    assert len(frames.topology.select("protein")) == frames.n_atoms
    assert standard_name(name) == {"NHIE": "HIS"}.get(name, name[1:])


@pytest.mark.parametrize("name", ["LYSH", "HISP", "NLYS", "CARG", "CASP"])
def test_a_name_that_states_a_charge_is_read_where_no_hydrogen_is(name: str) -> None:
    from fastmdxplora.analysis.interactions import _CHARGED_BY_NAME, residues_not_covered

    assert name in _CHARGED_BY_NAME
    topology = md.Topology()
    chain = topology.add_chain()
    for i, other in enumerate((name, "CYS2", "NILE", "CPRO", "SEP")):
        topology.add_atom("CA", md.element.carbon, topology.add_residue(other, chain, i + 1))
    assert residues_not_covered(topology, range(5)) == {"SEP": 1}


def test_an_ion_of_charmm_is_no_ligand_and_a_chlorophyll_is() -> None:
    from fastmdxplora.simulation.metadynamics import detect_ligand

    topology = md.Topology()
    chain = topology.add_chain()
    for i, name in enumerate(("SOD", "CLA", "CAL")):
        topology.add_atom(name, md.element.sodium, topology.add_residue(name, chain, i + 1))
    assert detect_ligand(topology) is None
    green = topology.add_residue("CLA", chain, 9)
    for name in ("MG", "NA"):
        topology.add_atom(name, md.element.magnesium, green)
    assert detect_ligand(topology) == "CLA"


def test_a_run_s_own_atoms_are_known_whatever_they_are_called(tmp_path: Path) -> None:
    from fastmdxplora.analysis.frame_coordinate import _names_the_same

    frames = _peptide(["GLY", "GLY"])
    last = frames.topology.residue(1)
    last.name = "CAL"
    frames.save_pdb(str(tmp_path / "topology.pdb"))
    loaded = load_trajectory(str(tmp_path / "topology.pdb"), str(tmp_path / "topology.pdb"))
    assert {r.name for r in loaded.topology.residues} == {"GLY", "CALA"}
    assert _names_the_same(loaded, tmp_path)


def test_none_of_these_names_is_a_ligand() -> None:
    from fastmdxplora.analysis.interactions import _AROMATIC_RINGS, _CHARGE_FAMILIES
    from fastmdxplora.ligand_detection import detect_ligands
    from fastmdxplora.protein_names import PROTEIN_VARIANTS
    from fastmdxplora.simulation.metadynamics import detect_ligand

    topology = md.Topology()
    chain = topology.add_chain()
    names = sorted(PROTEIN_VARIANTS | {"CAL", "BEN"})
    for i, name in enumerate(names):
        topology.add_atom("CA", md.element.carbon, topology.add_residue(name, chain, i + 1))
    assert detect_ligand(topology) == "BEN"
    found = detect_ligands([("A", name, str(i)) for i, name in enumerate(names)])
    assert "BEN" in str(found) and "LYSH" not in str(found) and "CAL" not in str(found)
    assert {"HISA", "HISB", "NHIE", "CPHE"} <= set(_AROMATIC_RINGS)
    assert _CHARGE_FAMILIES["LYSH"] == "LYS" and _CHARGE_FAMILIES["CASP"] == "ASP"


# --- residues that no template knows, and atoms named otherwise -----------------

@pytest.mark.parametrize("box", [None, 2.0])
def test_a_phosphoserine_is_bonded_by_distance(box: float | None) -> None:
    topology = md.Topology()
    residue = topology.add_residue("SEP", topology.add_chain(), 1)
    places = {"N": (0, 0, 0), "CA": (.146, 0, 0), "C": (.2, .14, 0), "O": (.13, .24, 0),
              "CB": (.2, -.08, .12), "OG": (.34, -.08, .12), "P": (.43, -.08, .25),
              "O1P": (.58, -.08, .22), "HB2": (.165, -.183, .12)}
    for name in places:
        topology.add_atom(name, md.element.get_by_symbol(name[0]), residue)
    xyz = np.array(list(places.values()), dtype=np.float32)
    vectors = None
    if box is not None:
        xyz, vectors = xyz % box, np.eye(3) * box
    complete_protein_bonds(topology, xyz, vectors)
    assert _bonds(topology) == {frozenset((f"1{a}", f"1{b}")) for a, b in (
        ("N", "CA"), ("CA", "C"), ("C", "O"), ("CA", "CB"), ("CB", "OG"), ("OG", "P"),
        ("P", "O1P"), ("CB", "HB2"))}


def _spread(residue_name: str, places: dict[str, tuple[str, float]]) -> md.Topology:
    """Atoms on a line, each at its distance along it."""
    topology = md.Topology()
    residue = topology.add_residue(residue_name, topology.add_chain(), 1)
    for name, (element, _) in places.items():
        topology.add_atom(name, md.element.get_by_symbol(element), residue)
    complete_protein_bonds(topology, np.array([[x, 0, 0] for _, x in places.values()], np.float32))
    return topology


def test_the_longer_bonds_of_sulfur_and_selenium_and_no_hydrogen_bond() -> None:
    cme = _spread("CME", {"CB": ("C", 0), "SG": ("S", .182), "SD": ("S", .389), "HD": ("H", .523)})
    assert _bonds(cme) == {frozenset(p) for p in (("1CB", "1SG"), ("1SG", "1SD"), ("1SD", "1HD"))}
    mse = _spread("MSE", {"CG": ("C", 0), "SE": ("Se", .201)})
    assert mse.n_bonds == 1
    # An amide's hydrogen 0.14 nm from a phosphate's oxygen is N's alone.
    sep = _spread("SEP", {"N": ("N", 0), "H": ("H", .101), "O1P": ("O", .241)})
    assert _bonds(sep) == {frozenset(("1N", "1H"))}


@pytest.mark.parametrize("last", [("OC1", "OC2"), ("O1", "O2"), ("OT1", "OT2")])
def test_an_isoleucine_of_charmm_and_the_last_oxygens(last: tuple[str, str]) -> None:
    topology = md.Topology()
    residue = topology.add_residue("CILE", topology.add_chain(), 1)
    for name in ("N", "CA", "C", *last, "CB", "CG1", "CG2", "CD", "HD1"):
        topology.add_atom(name, md.element.get_by_symbol(name[0]), residue)
    complete_protein_bonds(topology)
    bonds = _bonds(topology)
    assert {frozenset(("1CG1", "1CD")), frozenset(("1CD", "1HD1")), frozenset(("1C", "1O")),
            frozenset(("1C", "1OXT"))} <= bonds  # the O is what DSSP reads


# --- hydrogen bonds with hydrogens on one side ------------------------------------

def _said_in_the_report(findings: dict) -> str:
    from fastmdxplora.report import document

    return " ".join(document._findings_notes(findings))


def _with_a_ligand(protein: str = "H", ligand: str = "H") -> md.Trajectory:
    """A glycine and a hydroxyl, each with its hydrogen or without."""
    topology, xyz = md.Topology(), []
    chain = topology.add_chain()
    residue = topology.add_residue("GLY", chain, 1)
    made = {}
    for name, place in (("N", (0, 0, 0)), ("CA", (.15, 0, 0)), ("C", (.3, 0, 0)),
                        ("O", (.42, 0, 0)), ("H", (-.1, 0, 0))):
        if name != "H" or protein:
            made[name] = topology.add_atom(name, md.element.get_by_symbol(name[0]), residue)
            xyz.append(place)
    other = topology.add_residue("LIG", topology.add_chain(), 1)
    oxygen = topology.add_atom("O1", md.element.oxygen, other)
    xyz.append((.7, 0, 0))
    if ligand:
        topology.add_bond(oxygen, topology.add_atom("H1", md.element.hydrogen, other))
        xyz.append((.6, 0, 0))
    topology.add_bond(made["N"], made["CA"])
    return md.Trajectory(np.array([xyz], dtype=np.float32), topology)


def test_a_count_of_one_side_s_bonds_is_refused_or_said(tmp_path: Path, caplog) -> None:
    from fastmdxplora.analysis.pl_hbonds import ProteinLigandHBonds

    analysis = ProteinLigandHBonds(ligand_resname="LIG", output_dir=str(tmp_path))
    assert int(analysis.compute(_with_a_ligand())["n_hbonds"].iloc[0]) == 1
    with pytest.raises(StudyError, match="of the protein has a hydrogen"):
        analysis.compute(_with_a_ligand(protein=""))
    caplog.clear()
    analysis.compute(_with_a_ligand(ligand=""))
    assert "only those that it accepts" in caplog.text
    assert "only those that it accepts" in _said_in_the_report(analysis.findings)
    analysis.compute(_with_a_ligand())
    assert "only those that it accepts" not in _said_in_the_report(analysis.findings)
    # The oxygen alone has none to give, and the protein has: its count is whole.
    part = ProteinLigandHBonds(ligand_resname="LIG", output_dir=str(tmp_path),
                               protein_selection="protein and name O")
    assert int(part.compute(_with_a_ligand())["n_hbonds"].iloc[0]) == 1


def test_the_plan_asks_the_protein_and_not_its_ligand(tmp_path: Path, caplog) -> None:
    from fastmdxplora.analysis.orchestrator import AnalysisOrchestrator

    traj, top = _saved(tmp_path, _with_a_ligand(protein=""), "pdb")
    planner = AnalysisOrchestrator(traj, top, output_dir=str(tmp_path / "o"))
    planner.traj = _with_a_ligand(protein="")
    assert "hbonds" not in planner._build_plan(None, None)
    assert "no nitrogen or oxygen of the protein has a hydrogen" in caplog.text


def test_counting_leaves_the_chains_as_they_were() -> None:
    from fastmdxplora.analysis.hbonds import HBonds

    topology = _joined(PLAIN, PLAIN)
    frames = md.Trajectory(topology.xyz[None], topology)
    complete_protein_bonds(topology, topology.xyz)
    HBonds().compute(frames)
    assert not _is_joined(frames.topology)


@pytest.mark.parametrize("named, code", [(None, 0), (["rg", "hbonds"], 1)])
def test_analyzed_again_it_fails_only_for_what_was_asked(tmp_path: Path, named, code) -> None:
    """2.6.2 planned hydrogen bonds by itself, and its record names its whole plan:
    analyzed again, as the upgrade page asks, such a study exited 1."""
    import yaml

    from fastmdxplora.cli.main import main

    whole = _peptide(["GLY", "ASP", "GLY"])
    heavy = whole.atom_slice(whole.topology.select("not element H"))
    traj, top = _saved(tmp_path, heavy, "pdb")
    study = tmp_path / "study"
    given = ["--analyses", *named] if named else []
    main(["analyze", "--output", str(study), "--trajectory", str(traj), "--topology", str(top),
          "--saving-interval-ps", "1", *given])
    record = study / "resolved_config.yml"
    config = yaml.safe_load(record.read_text(encoding="utf-8"))
    if "hbonds" not in config["analysis"]["include"]:
        config["analysis"]["include"].append("hbonds")
        record.write_text(yaml.safe_dump(config), encoding="utf-8")
    assert main(["analyze", "--output", str(study), "--rerun"]) == code
