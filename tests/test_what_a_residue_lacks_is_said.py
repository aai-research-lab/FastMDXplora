"""A residue the force field describes and the structure holds otherwise is
said so, with how it differs, and nothing that is not at fault is named."""

from __future__ import annotations

import time

import numpy as np
import pytest

from fastmdxplora.setup.prepare import _explain_unparameterized

app = pytest.importorskip("openmm.app")

GLYCINES = ("GLY", "ALA", "GLY", "ALA", "GLY")


def _peptide(names=GLYCINES, *, hydrogens=True):
    """A straight chain, built atom by atom and given its hydrogens."""
    top, at = app.Topology(), []
    chain, before = top.addChain("A"), None
    element = app.element
    for i, name in enumerate(names):
        residue = top.addResidue(name, chain, str(i + 1))
        atoms = {}
        rows = [("N", element.nitrogen, 0.0, 0.0), ("CA", element.carbon, 0.12, 0.08),
                ("C", element.carbon, 0.24, 0.0), ("O", element.oxygen, 0.24, -0.12)]
        if name in ("ALA", "SER"):
            rows.append(("CB", element.carbon, 0.12, 0.23))
        if name == "SER":
            rows.append(("OG", element.oxygen, 0.12, 0.37))
        if i == len(names) - 1:
            rows.append(("OXT", element.oxygen, 0.35, 0.07))
        for atom, kind, x, y in rows:
            atoms[atom] = top.addAtom(atom, kind, residue)
            at.append((0.37 * i + x, y, 0.0))
        for one, two in (("N", "CA"), ("CA", "C"), ("C", "O"), ("CA", "CB"), ("CB", "OG"),
                         ("C", "OXT")):
            if one in atoms and two in atoms:
                top.addBond(atoms[one], atoms[two])
        if before is not None:
            top.addBond(before, atoms["N"])
        before = atoms["C"]
    modeller = app.Modeller(top, np.array(at) * app.modeller.nanometer)
    if hydrogens:
        modeller.addHydrogens()
    return modeller


def _said(modeller, *files) -> str:
    ff = app.ForceField(*files)
    with pytest.raises(ValueError) as raised:
        ff.createSystem(modeller.topology)
    return str(_explain_unparameterized(raised.value, ff, modeller.topology))


def _without(modeller, residue: int, count: int = 99) -> None:
    held = [a for a in list(modeller.topology.residues())[residue].atoms()
            if a.element is app.element.hydrogen]
    modeller.delete(held[:count])


def _atom(modeller, residue: int, name: str):
    return next(a for a in list(modeller.topology.residues())[residue].atoms() if a.name == name)


def _unbond(modeller, one, two) -> None:
    top = modeller.topology
    top._bonds = [b for b in top.bonds() if {b[0], b[1]} != {one, two}]


def _named(said: str) -> int:
    return said.split("\n\n")[0].count("(chain")


BOTH = pytest.mark.parametrize("files", [("charmm36.xml",), ("amber14-all.xml",)])


@BOTH
def test_missing_hydrogens_are_named_and_the_chain_s_ends_are_not(files) -> None:
    peptide = _peptide()
    app.ForceField(*files).createSystem(peptide.topology)
    _without(peptide, 1)
    said = _said(peptide, *files)
    assert "ALA (chain A, residue 2) holds no hydrogens." in said
    assert "no parameters" not in said and "`setup.fixed_pdb`" in said
    assert "CONECT" not in said and _named(said) == 1


@BOTH
def test_one_hydrogen_gone_is_said_of_the_residue_it_stopped_at(files) -> None:
    peptide = _peptide()
    _without(peptide, 1, 1)
    said = _said(peptide, *files)
    assert "ALA (chain A, residue 2) holds 4 hydrogens, and its atoms and bonds are not" in said
    assert _named(said) == 1
    # CHARMM's file has an oxazole that OpenMM finds nearer than alanine.
    assert "OXAZ" not in said
    if files[0].startswith("amber"):
        assert "(OpenMM: the set of heavy atoms matches ALA, but the residue is missing 1 H" in said


def test_a_cap_held_in_its_residue_is_not_unknown_under_charmm() -> None:
    """CHARMM's patch CT2 adds a nitrogen to the last residue."""
    peptide = _peptide()
    last = _atom(peptide, 4, "OXT")
    last.name, last.element = "NT", app.element.nitrogen
    top = peptide.topology
    chosen = list(top.residues())[4]
    at = {}
    new = app.Topology()
    chain = new.addChain("A")
    for residue in top.residues():
        made = new.addResidue(residue.name, chain, residue.id)
        for atom in residue.atoms():
            at[atom] = new.addAtom(atom.name, atom.element, made)
        if residue is chosen:
            extra = [new.addAtom(n, app.element.hydrogen, made) for n in ("HT1", "HT2")]
    for one, two in top.bonds():
        new.addBond(at[one], at[two])
    for one in extra:
        new.addBond(at[last], one)
    zeros = np.zeros((new.getNumAtoms(), 3)) * app.modeller.nanometer
    capped = app.Modeller(new, zeros)
    app.ForceField("charmm36.xml").createSystem(capped.topology)
    _without(capped, 1)
    said = _said(capped, "charmm36.xml")
    assert "ALA (chain A, residue 2) holds no hydrogens" in said and _named(said) == 1
    assert "no parameters" not in said


def test_many_residues_at_fault_are_counted_and_do_not_take_long() -> None:
    top = app.Topology()
    chain = top.addChain("W")
    for i in range(20_000):
        top.addAtom("O", app.element.oxygen, top.addResidue("HOH", chain, str(i)))
    ff = app.ForceField("amber14/tip3p.xml")
    raised = ValueError("No template found for residue 0 (HOH).  Why.")
    began = time.process_time()
    assert _explain_unparameterized(raised, ff, top) is not None
    assert time.process_time() - began < 8


@BOTH
def test_a_missing_bond_is_named(files) -> None:
    peptide = _peptide()
    _unbond(peptide, _atom(peptide, 1, "C"), _atom(peptide, 2, "N"))
    said = _said(peptide, *files)
    assert "ALA (chain A, residue 2) is not bonded to the next residue of its chain" in said
    assert "GLY (chain A, residue 3) is not bonded to the previous residue of its chain" in said
    assert _named(said) == 2


@BOTH
def test_a_missing_atom_and_a_missing_end_are_named(files) -> None:
    peptide = _peptide()
    peptide.delete([_atom(peptide, 3, "CB"), _atom(peptide, 4, "OXT")])
    said = _said(peptide, *files)
    assert "ALA (chain A, residue 4) lacks its atom CB" in said
    assert ("GLY (chain A, residue 5) is the last of its chain and lacks the second oxygen "
            "of its end, OXT") in said
    assert _named(said) == 2


def test_a_sound_second_segment_of_a_chain_is_not_named() -> None:
    """CHARMM patches its ends too, wherever they stand in the chain."""
    first, second = _peptide(), _peptide()
    top = app.Topology()
    chain = top.addChain("A")
    at = {}
    for part, one in enumerate((first, second)):
        for residue in one.topology.residues():
            new = top.addResidue(residue.name, chain, str(int(residue.id) + 10 * part))
            for atom in residue.atoms():
                at[atom] = top.addAtom(atom.name, atom.element, new)
        for bond in one.topology.bonds():
            top.addBond(at[bond[0]], at[bond[1]])
    where = list(first.positions.value_in_unit(app.modeller.nanometer)) * 2
    both = app.Modeller(top, np.array(where) * app.modeller.nanometer)
    app.ForceField("charmm36.xml").createSystem(both.topology)
    _without(both, 1)
    said = _said(both, "charmm36.xml")
    assert "ALA (chain A, residue 2) holds no hydrogens" in said and _named(said) == 1


@BOTH
def test_a_residue_the_force_field_does_not_have_has_no_parameters(files) -> None:
    peptide = _peptide()
    list(peptide.topology.residues())[2].name = "XYZ"
    _without(peptide, 2)
    said = _said(peptide, *files)
    assert said.startswith("The force field has no parameters for XYZ (chain A, residue 3")
    assert "GLY (chain" not in said


@pytest.mark.parametrize("name", ["A", "L", "U", "ME", "CL"])
def test_a_ligand_that_bears_the_name_of_another_thing_has_no_parameters(name) -> None:
    top = app.Topology()
    residue = top.addResidue(name, top.addChain("L"), "1")
    atoms = [top.addAtom(f"X{i}", kind, residue) for i, kind in enumerate(
        [app.element.carbon] * 4 + [app.element.nitrogen, app.element.oxygen])]
    for one, two in zip(atoms, atoms[1:]):
        top.addBond(one, two)
    ff = app.ForceField("amber14-all.xml", "amber14/tip3pfb.xml")
    with pytest.raises(ValueError) as raised:
        ff.createSystem(top)
    said = str(_explain_unparameterized(raised.value, ff, top))
    assert f"no parameters for {name} (chain L" in said and "--setup-ligand" in said


def test_a_ligand_its_generator_describes_is_not_named() -> None:
    peptide = _peptide()
    _without(peptide, 1)
    top = peptide.topology
    top.addAtom("X", app.element.xenon, top.addResidue("LIG", top.addChain("B"), "9"))
    ff = app.ForceField("amber14-all.xml")
    ff.registerTemplateGenerator(lambda _ff, _residue: False)
    with pytest.raises(ValueError) as raised:
        ff.createSystem(top)
    said = str(_explain_unparameterized(raised.value, ff, top))
    assert "ALA (chain A, residue 2)" in said and "LIG" not in said


def _phosphoserine(hydrogens: int):
    """A serine of the chain made the phosphoserine, bonds and all."""
    peptide = _peptide(("GLY", "SER", "GLY", "ALA", "GLY"))
    top, element = peptide.topology, app.element
    serine = list(top.residues())[1]
    oxygen, hydrogen = _atom(peptide, 1, "OG"), _atom(peptide, 1, "HG")
    where = {a: p for a, p in zip(top.atoms(), peptide.positions)}
    new = app.Topology()
    chain, at, places = new.addChain("A"), {}, []
    for residue in top.residues():
        made = new.addResidue("SEP" if residue is serine else residue.name, chain, residue.id)
        for atom in residue.atoms():
            if atom is not hydrogen:
                at[atom] = new.addAtom(atom.name, atom.element, made)
                places.append(where[atom])
        if residue is serine:
            phosphorus = new.addAtom("P", element.phosphorus, made)
            rest = [new.addAtom(f"O{i}P", element.oxygen, made) for i in (1, 2, 3)]
            extra = [new.addAtom(f"HOP{i}", element.hydrogen, made)
                     for i in (3, 2)[:hydrogens]]
            places += [where[oxygen]] * (4 + len(extra))
    for one, two in top.bonds():
        if hydrogen not in (one, two):
            new.addBond(at[one], at[two])
    new.addBond(at[oxygen], phosphorus)
    for one in rest:
        new.addBond(phosphorus, one)
    for oxygen, one in zip(rest[::-1], extra):
        new.addBond(oxygen, one)
    return app.Modeller(new, app.modeller.unit.Quantity(
        [p.value_in_unit(app.modeller.nanometer) for p in places], app.modeller.nanometer))


C36 = "charmm36_2024.xml"


def _as_if_stopped(ff, modeller) -> str:
    """What is said where OpenMM stopped at the first residue it lists: it
    tries every patch on a phosphoserine first, for minutes."""
    first = ff.getUnmatchedResidues(modeller.topology)[0]
    raised = ValueError(f"No template found for residue {first.index} ({first.name}).  Why.")
    return str(_explain_unparameterized(raised, ff, modeller.topology))


@pytest.mark.parametrize("hydrogens", [0, 1])
def test_a_phosphoserine_of_either_charge_is_not_blamed_for_another(hydrogens) -> None:
    try:
        ff = app.ForceField(C36)
    except ValueError:
        pytest.skip("OpenMM before 8.3 has no such file")
    whole = _phosphoserine(hydrogens)
    system = ff.createSystem(whole.topology)
    charge = sum(system.getForce(i).getParticleParameters(a)[0]._value
                 for i in range(system.getNumForces())
                 if type(system.getForce(i)).__name__ == "NonbondedForce"
                 for a in range(system.getNumParticles()))
    assert round(charge) == -2 + hydrogens
    _without(whole, 3)
    said = _as_if_stopped(ff, whole)
    assert "ALA (chain A, residue 4) holds no hydrogens" in said and "SEP (" not in said
    # Its own bonds, and then its hydrogens, are what is asked for.
    bare = _phosphoserine(hydrogens)
    top = bare.topology
    sep = list(top.residues())[1]
    top._bonds = [b for b in top.bonds() if sep not in (b[0].residue, b[1].residue)]
    said = _as_if_stopped(ff, bare)
    assert "SEP (chain A, residue 2) has no bonds between its own atoms and is not" in said
    assert "GLY (chain A, residue 1) is not bonded to the next residue of its chain" in said
    assert "holds no hydrogens" not in said
    assert "CONECT records for the bonds of SEP" in said
    lacking = _phosphoserine(hydrogens)
    _without(lacking, 1)
    said = _as_if_stopped(ff, lacking)
    assert "SEP (chain A, residue 2) holds no hydrogens" in said and _named(said) == 1
    assert "with none it is -2, as it mostly is at pH 7.4, and with one -1" in said


def test_a_phosphoserine_as_the_dictionary_has_it_is_said_to_be_uncharged() -> None:
    """Two hydrogens on the phosphate, as a repair adds them. OpenMM stops at
    the first of the chain, and lists its two ends beside it."""
    try:
        ff = app.ForceField(C36)
    except ValueError:
        pytest.skip("OpenMM before 8.3 has no such file")
    said = _as_if_stopped(ff, _phosphoserine(2))
    assert "SEP (chain A, residue 2) holds two hydrogens on its phosphate" in said
    assert _named(said) == 1 and "with none it is -2" in said


def test_the_fix_block_gives_the_step() -> None:
    from fastmdxplora.refusals import refusal_of
    from fastmdxplora.remedies import remedy_for

    peptide = _peptide()
    _without(peptide, 1)
    ff = app.ForceField("amber14-all.xml")
    with pytest.raises(ValueError) as raised:
        ff.createSystem(peptide.topology)
    refused = _explain_unparameterized(raised.value, ff, peptide.topology)
    found = remedy_for(refusal_of(refused))
    assert "setup.fixed_pdb" in found.fix and "suggests nothing" not in found.fix
