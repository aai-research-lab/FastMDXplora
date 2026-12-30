"""A made-up protein with the hydrogen of each backbone nitrogen, for what counts
hydrogen bonds: without one there is nothing to count, and that is refused."""

from __future__ import annotations

import mdtraj as md
import numpy as np


def with_amide_hydrogens(frames: md.Trajectory) -> md.Trajectory:
    """``frames`` with an H 0.1 nm from every protein N, after it, bonded to it."""
    made, places, atoms = md.Topology(), [], {}
    for chain in frames.topology.chains:
        into = made.add_chain()
        for residue in chain.residues:
            new = made.add_residue(residue.name, into, residue.resSeq)
            for atom in residue.atoms:
                atoms[atom.index] = made.add_atom(atom.name, atom.element, new)
                places.append(frames.xyz[:, atom.index])
                if residue.is_protein and atom.name == "N":
                    made.add_bond(atoms[atom.index],
                                  made.add_atom("H", md.element.hydrogen, new))
                    places.append(frames.xyz[:, atom.index] + np.array([0, 0, 0.1]))
    for one, other in frames.topology.bonds:
        made.add_bond(atoms[one.index], atoms[other.index])
    return md.Trajectory(np.stack(places, axis=1), made, time=frames.time,
                         unitcell_lengths=frames.unitcell_lengths,
                         unitcell_angles=frames.unitcell_angles)
