"""The two charged ends of a protein's chain, which no salt bridge was looked for with."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

md = pytest.importorskip("mdtraj")

from fastmdxplora.analysis.interactions import protein_charged_groups  # noqa: E402

FIRST = {"N": (0.0, 0.0, 0.0), "CA": (1.46, 0.0, 0.0), "C": (2.0, 1.4, 0.0), "O": (1.2, 2.3, 0.0)}


def _chain(names: list[str], *, first=(), last=(), numbers=None, chain="A", serial=1, shift=0.0):
    """A chain of glycines or prolines with the hydrogens named, as a PDB."""
    lines = []
    for i, name in enumerate(names):
        atoms = dict(FIRST)
        if name == "PRO":
            atoms.update(CB=(2.2, -1.2, 0.2), CG=(1.2, -2.2, 0.2), CD=(0.0, -1.4, 0.2))
        for k, h in enumerate(first if i == 0 else ("H",) if first or last else ()):
            atoms[h] = (-0.4, 0.5 * k - 0.5, 0.8)
        for extra in last if i == len(names) - 1 else ():
            atoms[extra] = (3.9, 1.0, 0.1) if extra.startswith("H") else (3.2, 1.7, 0.1)
        for atom, (x, y, z) in atoms.items():
            element = "H" if atom.startswith("H") else atom[0]
            number = (numbers or range(1, 99))[i]
            lines.append(f"ATOM  {serial:5d} {atom:<4s} {name:3s} {chain}{number:4d}    "
                         f"{x + 3.4 * i:8.3f}{y + shift:8.3f}{z:8.3f}  1.00  0.00          "
                         f"{element:>2s}")
            serial += 1
    return "\n".join(lines) + "\nTER\n"


def _topology(text: str):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "chain.pdb"
        path.write_text(text + "END\n", encoding="utf-8")
        return md.load_pdb(str(path)).topology


def _groups(text: str) -> tuple[list, list]:
    topology = _topology(text)
    from fastmdxplora.analysis.connectivity import complete_protein_bonds

    complete_protein_bonds(topology)
    positive, negative = protein_charged_groups(topology, range(topology.n_atoms))
    return tuple([[str(topology.atom(i)) for i in group] for group in groups]
                 for groups in (positive, negative))


@pytest.mark.parametrize("names, first, last, positive, negative", [
    (["GLY"] * 3, ("H1", "H2", "H3"), ("OXT",), [["GLY1-N"]], [["GLY3-O", "GLY3-OXT"]]),
    # An amine, and an acid.
    (["GLY"] * 3, ("H1", "H2"), ("OXT", "HXT"), [], []),
    (["PRO", "GLY"], ("H2", "H3"), ("OXT",), [["PRO1-N"]], [["GLY2-O", "GLY2-OXT"]]),
    (["GLY"] * 3, ("H1", "H2"), ("OXT", "HO"), [], []),
    (["GLY"] * 3, ("H1", "H2"), ("OXT", "HT2"), [], []),
    # Written without its hydrogens.
    (["GLY"] * 3, (), ("OXT",), [["GLY1-N"]], [["GLY3-O", "GLY3-OXT"]]),
])
def test_a_chain_s_ends_are_charged_by_what_they_carry(names, first, last, positive,
                                                       negative) -> None:
    if not first:
        text = "".join(line + "\n" for line in _chain(names, last=last).splitlines()
                       if not line.endswith(" H"))
    else:
        text = _chain(names, first=first, last=last)
    assert _groups(text) == (positive, negative)


def test_a_chain_cut_with_no_last_oxygen_has_no_charge_there() -> None:
    positive, negative = _groups(_chain(["GLY"] * 3, first=("H1", "H2", "H3")))
    assert positive == [["GLY1-N"]] and negative == []


def test_each_chain_has_its_own() -> None:
    text = (_chain(["GLY"] * 2, first=("H1", "H2", "H3"), last=("OXT",))
            + _chain(["GLY"] * 2, first=("H1", "H2", "H3"), last=("OXT",), chain="B", serial=50,
                     shift=20.0))
    positive, negative = _groups(text)
    assert len(positive) == len(negative) == 2


def test_only_the_atoms_selected_make_a_group() -> None:
    topology = _topology(_chain(["GLY"] * 3, first=("H1", "H2", "H3"), last=("OXT",)))
    middle = [atom.index for atom in topology.atoms if atom.residue.index == 1]
    assert protein_charged_groups(topology, middle) == ([], [])
    cut = [atom.index for atom in topology.atoms if atom.name not in ("OXT", "N")]
    assert protein_charged_groups(topology, cut) == ([], [])


def test_a_cap_and_a_break_have_no_end_of_their_own() -> None:
    capped = _chain(["GLY"] * 2).splitlines()
    text = "".join(line + "\n" for line in capped if not line.endswith(" H"))
    cap = ("HETATM  900  C   ACE A   0      -0.800  -1.000   0.000  1.00  0.00           C\n"
           "HETATM  901  O   ACE A   0      -0.300  -2.100   0.000  1.00  0.00           O\n"
           "HETATM  902  CH3 ACE A   0      -2.300  -0.900   0.000  1.00  0.00           C\n")
    assert _groups(cap + text) == ([], [])
    # Over a break, MDTraj bonds the two sides: the three hydrogens tell.
    broken = _topology(_chain(["GLY"] * 3, first=("H1", "H2", "H3"), numbers=[1, 9, 10]))
    second = list(broken.residues)[1]
    top = broken.copy()
    n = next(atom for atom in list(top.residues)[1].atoms if atom.name == "N")
    for _ in range(2):
        top.add_bond(n, top.add_atom("H9", md.element.hydrogen, n.residue))
    assert second.resSeq == 9
    positive, _negative = protein_charged_groups(top, range(top.n_atoms))
    assert [n.index] in positive


def test_the_contacts_between_chains_name_the_end() -> None:
    from fastmdxplora.gui.chain_contacts import _charge_said

    topology = _topology(_chain(["GLY"] * 2, first=("H1", "H2", "H3"), last=("OXT",)))
    first, last = topology.atom(0), next(a for a in topology.atoms if a.name == "OXT")
    assert _charge_said(first, "+") == "GLY first N+" and _charge_said(last, "−") == "GLY last COO−"


def test_the_viewer_finds_a_first_proline_s_bridge(tmp_path) -> None:
    """MDTraj leaves its two hydrogens out of the bonds it makes by name."""
    from fastmdxplora.gui.chain_contacts import _computed
    from fastmdxplora.gui.trajectory_frames import FRAMES_FILE, FRAMES_TOPOLOGY

    one = _chain(["PRO", "GLY"], first=("H2", "H3"), last=("OXT",))
    # The other chain's last carboxylate 3 A from this one's first nitrogen.
    other = _chain(["GLY"] * 2, first=("H1", "H2", "H3"), last=("OXT",), chain="B", serial=60)
    moved = []
    for line in other.splitlines():
        if line.startswith("ATOM"):
            line = (f"{line[:30]}{float(line[30:38]) - 8.6:8.3f}{float(line[38:46]) - 2.0:8.3f}"
                    f"{float(line[46:54]):8.3f}{line[54:]}")
        moved.append(line)
    path = tmp_path / FRAMES_TOPOLOGY
    path.write_text(one + "\n".join(moved) + "\nEND\n", encoding="utf-8")
    md.load_pdb(str(path)).save_dcd(str(tmp_path / FRAMES_FILE))
    said = [c["atoms_said"] for c in _computed(tmp_path)["contacts"] if c["kind"] == "salt_bridge"]
    assert said == ["PRO first N+ GLY last COO\u2212"]
