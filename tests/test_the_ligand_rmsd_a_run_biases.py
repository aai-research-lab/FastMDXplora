"""`ligand_rmsd`, biased: the protein fitted, the ligand measured.

PLUMED was handed the whole system as the variable's reference. It takes from
that file which atoms to fit on and which to measure, and refuses one with
more than one chain, so every metadynamics run, pull or window on this
variable stopped when the bias went on. As one chain it would have fitted and
measured every atom of the system alike.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

mdtraj = pytest.importorskip("mdtraj")
app = pytest.importorskip("openmm.app")

from fastmdxplora.simulation.metadynamics import (  # noqa: E402
    _pdb_serial,
    build_plumed_script,
    cv_lines,
    plan_from_config,
    plan_pair_from_config,
    references_for,
)
from fastmdxplora.simulation.steered import build_steered_script, plan_steered  # noqa: E402

BOX = 6.0
RESIDUES = 24            # of each of the protein's two chains
WALL = {"walls": {"upper": 1.0}}


def _system(folder: Path):
    """Two protein chains with a ligand beside the first's start, in water:
    the topology, its coordinates, and where `topology.pdb` was written."""
    rng = np.random.default_rng(3)
    element, top = app.Element.getBySymbol, app.Topology()
    places = []
    for first in ((1.0, 1.0, 1.0), (1.0, 2.0, 1.0)):
        chain = top.addChain()
        for i in range(RESIDUES):
            residue = top.addResidue("ALA", chain)
            at = np.array(first) + [0.19 * i, 0.1 * np.sin(i), 0.1 * np.cos(1.7 * i)]
            for name, symbol, shift in (("N", "N", (-0.12, 0.05, 0)), ("CA", "C", (0, 0, 0)),
                                        ("C", "C", (0.12, 0.08, 0)), ("HA", "H", (0, 0, 0.1))):
                top.addAtom(name, element(symbol), residue)
                places.append(at + shift)
    ligand = top.addResidue("LIG", top.addChain())
    for i, symbol in enumerate("CCONCH"):
        top.addAtom(f"{symbol}{i}", element(symbol), ligand)
        places.append(np.array([0.7, 1.4, 1.1]) + 0.1 * rng.normal(size=3))
    water = top.addChain()
    for _ in range(40):
        top.addAtom("O", element("O"), top.addResidue("HOH", water))
        places.append(rng.uniform(0, BOX, 3))
    positions = np.round(np.array(places), 4)
    path = folder / "setup" / "topology.pdb"
    path.parent.mkdir(parents=True)
    with path.open("w") as out:
        app.PDBFile.writeFile(top, positions * 10, out)
    return top, positions, path


def _plan(top, **more):
    return plan_from_config({"collective_variable": "ligand_rmsd", "sigma": 0.05,
                             **WALL, **more}, top)


def test_the_reference_fits_the_protein_and_measures_the_ligand(tmp_path):
    top, _positions, structure = _system(tmp_path)
    plan = _plan(top)
    atoms = list(top.atoms())
    assert [atoms[i].name for i in plan.atoms["fit"]] == ["CA"] * 2 * RESIDUES
    # Its heavy atoms, as the ligand RMSD analysis measures it.
    assert [atoms[i].element.symbol for i in plan.atoms["ligand"]] == list("CCONC")
    found = references_for([plan], structure, tmp_path / "simulation")
    reference = Path(found["ligand_rmsd"])
    assert reference.parent == tmp_path / "simulation"
    rows = reference.read_text().splitlines()
    assert rows[-1] == "END" and len(rows) == 2 * RESIDUES + 5 + 1
    for row, index in zip(rows, sorted(plan.atoms["fit"] + plan.atoms["ligand"])):
        ligand = index in plan.atoms["ligand"]
        assert int(row[6:11]) == index + 1                  # PLUMED counts from one
        assert row[12:16].strip() == atoms[index].name
        assert (float(row[54:60]), float(row[60:66])) == ((0, 1) if ligand else (1, 0))


def test_every_way_of_biasing_it_reads_that_reference(tmp_path):
    top, _positions, structure = _system(tmp_path)
    plan = _plan(top)
    found = references_for([plan], structure, tmp_path)
    named = f"REFERENCE={found['ligand_rmsd']} "
    assert named in build_plumed_script(plan, found)
    pair = plan_pair_from_config({"variables": [
        {"collective_variable": "ligand_rmsd", "sigma": 0.05, **WALL},
        {"collective_variable": "q", "sigma": 0.05, "selection": "protein"}]}, top)
    both = references_for(pair.plans, structure, tmp_path)
    assert both == {"ligand_rmsd": found["ligand_rmsd"], "q": str(structure)}
    pull = plan_steered({"collective_variable": "ligand_rmsd", "from": 0.0, "to": 1.0}, top)
    assert named in build_steered_script(pull, references_for([pull.cv], structure, tmp_path))
    # A pull along Q was refused for want of the structure its contacts are of.
    q = plan_steered({"collective_variable": "q", "selection": "protein", "q_min_seq_separation": 2,
                      "from": 1.0, "to": 0.5}, top)
    assert "CONTACTMAP" in build_steered_script(q, references_for([q.cv], structure, tmp_path))
    distance = plan_from_config({"collective_variable": "torsion", "sigma": 0.3,
                                 "selection": "index 0 to 3"}, top)
    assert references_for([distance], structure, tmp_path) == {}


def test_a_system_with_nothing_to_fit_is_refused_before_it_runs():
    top = app.Topology()
    chain = top.addChain()
    for name in ("LIG", "ALA"):
        top.addAtom("CA", app.Element.getBySymbol("C"), top.addResidue(name, chain))
    with pytest.raises(ValueError, match="alpha carbons. That needs three, and this system has 1"):
        _plan(top, ligand_resname="LIG")


def test_an_atom_past_the_column_is_numbered_as_plumed_reads_it():
    assert _pdb_serial(7) == "    7" and _pdb_serial(99_999) == "99999"
    assert _pdb_serial(100_000) == "A0000" and _pdb_serial(100_037) == "A0011"


# ---- on PLUMED itself, where it is installed ------------------------------


def _expected(plan, positions, reference):
    """The ligand's RMSD after fitting the protein, worked out apart."""
    fit, ligand = plan.atoms["fit"], plan.atoms["ligand"]
    here, there = positions[fit], reference[fit]
    a, b = here - here.mean(0), there - there.mean(0)
    u, _s, vt = np.linalg.svd(a.T @ b)
    turn = u @ np.diag([1, 1, np.sign(np.linalg.det(u @ vt))]) @ vt
    moved = (positions[ligand] - here.mean(0)) @ turn + there.mean(0)
    return np.sqrt(((moved - reference[ligand]) ** 2).sum(1).mean())


def _on_plumed(top, lines, positions):
    openmm = pytest.importorskip("openmm")
    plumed = pytest.importorskip("openmmplumed")
    system = openmm.System()
    for atom in top.atoms():
        system.addParticle(atom.element.mass)
    system.setDefaultPeriodicBoxVectors([BOX, 0, 0], [0, BOX, 0], [0, 0, BOX])
    cell = openmm.NonbondedForce()
    cell.setNonbondedMethod(cell.CutoffPeriodic)
    for _ in positions:
        cell.addParticle(0, 1, 0)
    system.addForce(cell)
    # The variable as an energy, so its value can be read back.
    system.addForce(plumed.PlumedForce("\n".join([*lines, "BIASVALUE ARG=cv"]) + "\n"))
    context = openmm.Context(system, openmm.VerletIntegrator(0.001),
                             openmm.Platform.getPlatformByName("Reference"))
    context.setPositions(positions)
    return context.getState(getEnergy=True).getPotentialEnergy()._value


def test_plumed_measures_the_ligand_and_nothing_else(tmp_path):
    pytest.importorskip("openmmplumed")
    top, start, structure = _system(tmp_path)
    plan = _plan(top)
    lines = cv_lines(plan, references_for([plan], structure, tmp_path))
    assert _on_plumed(top, lines, start) == pytest.approx(0, abs=1e-3)

    rng = np.random.default_rng(5)
    now = start + 0.03 * rng.normal(size=start.shape)
    ligand = [a.index for a in top.atoms() if a.residue.name == "LIG"]
    now[ligand] += [-0.3, 0.2, 0.4]
    water = [a.index for a in top.atoms() if a.residue.name == "HOH"]
    now[water] = rng.uniform(0, BOX, (len(water), 3))
    # And tumbled as a whole, which is no motion of the ligand's.
    angle = 0.7
    turn = np.array([[np.cos(angle), -np.sin(angle), 0], [np.sin(angle), np.cos(angle), 0],
                     [0, 0, 1]])
    now = now @ turn.T
    expected = _expected(plan, now, start)
    assert 0.45 < expected < 0.7
    assert _on_plumed(top, lines, now) == pytest.approx(expected, abs=2e-3)


def test_a_molecule_in_another_periodic_copy_is_the_same_pose(tmp_path):
    """A barostat puts each molecule back in the box by itself. The protein's
    last alpha carbon is 4.4 nm from its ligand here, past half of the box."""
    pytest.importorskip("openmmplumed")
    top, start, structure = _system(tmp_path)
    plan = _plan(top)
    lines = cv_lines(plan, references_for([plan], structure, tmp_path))
    chains = [[a.index for a in chain.atoms()] for chain in top.chains()][:3]
    ligand = chains[2]
    now = start.copy()
    now[ligand] += [0.1, 0.1, 0.2]
    expected = _expected(plan, now, start)
    for shifts in ([(0, 0, 0)] * 3, [(0, 0, 0), (1, 0, 0), (0, -1, 0)],
                   [(0, 0, 1), (0, -1, 0), (1, 0, 0)]):
        parted = now.copy()
        for atoms, shift in zip(chains, shifts):
            parted[atoms] += BOX * np.array(shift)
        assert _on_plumed(top, lines, parted) == pytest.approx(expected, abs=2e-3)


def test_two_copies_of_a_ligand_are_each_placed_by_the_protein(tmp_path):
    """Past half a box apart, the second was put beside the first in the wrong
    copy of the box, and the structure itself measured 4 nm from itself."""
    pytest.importorskip("openmmplumed")
    top, start, structure = _system(tmp_path)
    # A second one, at the far end of the first chain (4.4 nm on).
    chain = top.addChain()
    ligand = top.addResidue("LIG", chain)
    carbon = app.Element.getBySymbol("C")
    more = np.array([[5.2 + 0.1 * i, 1.4, 1.1 + 0.05 * (i % 2)] for i in range(4)])
    for i in range(4):
        top.addAtom(f"C{i}", carbon, ligand)
    start = np.vstack([start, more])
    with structure.open("w") as out:
        app.PDBFile.writeFile(top, start * 10, out)
    plan = _plan(top)
    lines = cv_lines(plan, references_for([plan], structure, tmp_path))
    assert _on_plumed(top, lines, start) == pytest.approx(0, abs=1e-3)
    now = start.copy()
    now[-4:] += [0.0, 0.2, 0.1]
    expected = _expected(plan, now, start)
    now[-4:] += [-BOX, 0, BOX]
    assert _on_plumed(top, lines, now) == pytest.approx(expected, abs=2e-3)
