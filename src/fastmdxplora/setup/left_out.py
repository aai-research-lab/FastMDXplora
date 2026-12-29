"""Modified residues an earlier setup took out of a chain without a word.

Up to 2.6.1 a residue such as a phosphoserine or a selenomethionine was
removed with the crystallization additives before the step that replaces it
with its standard equivalent. The residues on either side were then bonded to
each other, as OpenMM bonds the neighbours of a chain, or the residue was
built again from the sequence and its coordinates lost. The log listed some
of them among the heterogens removed (not a selenomethionine), and never said
that a chain had lost one. Setup keeps the structure it was given
(``input.pdb``) and the one it prepared (``prepared.pdb``), so a study of any
version can be asked.

Read by where the atoms are, not by names or numbers: a chain can be renamed
and a number repeated, and setup moves no heavy atom it keeps.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: Heavy atoms closer than this (Angstrom) are bonded, as in the repair
#: (`pdbfix._LINKED_NM`).
_LINKED_A = 2.0
#: How far a kept atom can be from where it was given (Angstrom): the last
#: digit of a PDB coordinate, and one more.
_SAME_PLACE_A = 0.02
#: Atoms that make a residue part of a chain, which a sugar at a glycan's end
#: or an additive beside the chain does not have.
_BACKBONES = ({"N", "CA", "C"}, {"P", "O5'", "C1'"}, {"O5'", "C1'", "O3'"})

Place = tuple[float, float, float]


@dataclass
class _Residue:
    name: str
    chain: str
    number: str
    atoms: dict[str, Place] = field(default_factory=dict)


@dataclass(frozen=True)
class LeftOut:
    """A modified residue the prepared system does not hold where it was."""

    name: str
    chain: str
    number: str
    #: Built again from the sequence, at coordinates that are not its own.
    rebuilt: bool
    #: At a chain's end, so that nothing was joined across it.
    at_an_end: bool = False

    def __str__(self) -> str:
        return f"{self.name} {self.chain}:{self.number}" if self.chain else \
            f"{self.name} {self.number}"


def _residues_of(path: Path) -> list[_Residue]:
    """The residues of a PDB file's first model, in order, by their heavy
    atoms; the first of an atom's alternate places."""
    from fastmdxplora import record_access

    found: list[_Residue] = []
    last: tuple[str, str, str] | None = None
    for line in record_access.read_text(path, encoding="utf-8", errors="replace").splitlines():
        if line.startswith("ENDMDL"):
            break
        if not line.startswith(("ATOM  ", "HETATM")):
            continue
        atom, element = line[12:16].strip(), line[76:78].strip().upper()
        if element in ("H", "D") or (not element and atom.lstrip("0123456789")[:1] == "H"):
            continue
        name, chain, number = line[17:20].strip().upper(), line[21:22].strip(), line[22:27].strip()
        if (name, chain, number) != last:
            found.append(_Residue(name, chain, number))
            last = (name, chain, number)
        try:
            at = (float(line[30:38]), float(line[38:46]), float(line[46:54]))
        except ValueError:
            continue
        found[-1].atoms.setdefault(atom, at)
    return [residue for residue in found if residue.atoms]


def _apart(a: Place, b: Place) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def _linked(before: _Residue, after: _Residue) -> bool:
    return any(_apart(a, b) < _LINKED_A
               for a in before.atoms.values() for b in after.atoms.values())


def modified_residues_left_out(setup: Path | str | None) -> list[LeftOut]:
    """The modified residues of the structure's chains that the system in
    ``setup`` does not hold at their place, in the structure's order. Empty
    where either structure is not there to be read. A sound study is never
    told of one, so some are passed over: a D amino acid at a chain's end, and
    a component PDBFixer replaces with nothing where a ligand is described."""
    from fastmdxplora.setup.pdbfix import (
        _UNREMARKABLE_RESIDUES,
        _WHAT_A_REPLACEMENT_LOSES,
        CAPPING_GROUPS,
        _standard_residue_names,
    )

    if setup is None:
        return []
    asked = _what_setup_was_asked(Path(setup))
    if asked.get("fixed_pdb"):
        return []               # the person's own structure, used as given
    try:
        given = _residues_of(Path(setup) / "input.pdb")
        prepared = _residues_of(Path(setup) / "prepared.pdb")
    except (OSError, ValueError):
        return []
    standard = _standard_residue_names()
    ordinary = standard | set(CAPPING_GROUPS) | set(_UNREMARKABLE_RESIDUES) | {"N", "UNK"}

    held: dict[tuple[int, int, int], list[tuple[int, Place]]] = {}
    for index, residue in enumerate(prepared):
        for at in residue.atoms.values():
            held.setdefault(_cell(at), []).append((index, at))

    def where(residue: _Residue) -> int | None:
        """The prepared residue that holds this one's atoms, by place."""
        votes: dict[int, int] = {}
        for at in residue.atoms.values():
            x, y, z = _cell(at)
            for near in ((x + i, y + j, z + k) for i in (-1, 0, 1)
                         for j in (-1, 0, 1) for k in (-1, 0, 1)):
                for index, place in held.get(near, ()):
                    if _apart(at, place) <= _SAME_PLACE_A:
                        votes[index] = votes.get(index, 0) + 1
        best = max(votes, key=votes.__getitem__, default=None)
        return best if best is not None and votes[best] >= min(3, len(residue.atoms)) else None

    sites: dict[tuple[str, str], list[_Residue]] = {}
    for residue in given:
        sites.setdefault((residue.chain, residue.number), []).append(residue)

    found = []
    for i, residue in enumerate(given):
        if residue.name in ordinary or where(residue) is not None:
            continue
        # PDBFixer has a standard residue to put in its place. A component it
        # has none for is the chain's own only between two of its residues: at
        # an end it can be an inhibitor's warhead or a label.
        replaceable = residue.name in _WHAT_A_REPLACEMENT_LOSES
        if not replaceable and asked.get("ligand"):
            continue            # described as the ligand, under any name
        if any(where(other) is not None
               for other in sites[(residue.chain, residue.number)] if other is not residue):
            continue            # one site given as two residues, the other kept
        before, after = _neighbour(given, i, -1, standard), _neighbour(given, i, 1, standard)
        if before is None and after is None:
            continue
        at_an_end = before is None or after is None
        if at_an_end and not (replaceable and any(
                backbone <= set(residue.atoms) for backbone in _BACKBONES)):
            continue
        ends = [where(one) for one in (before, after) if one is not None]
        if not any(end is not None for end in ends):
            continue            # a chain that was not simulated
        found.append(LeftOut(residue.name, residue.chain, residue.number,
                             _built_again(prepared, before and where(before),
                                          after and where(after)), at_an_end))
    if found:
        # One described on its own, as a ligand is (a chromophore given its
        # chemistry), left the repair and came back by name.
        try:
            back = {residue.name for residue in _residues_of(Path(setup) / "topology.pdb")}
        except (OSError, ValueError):
            back = set()
        found = [one for one in found if one.name not in back]
    return found


def _what_setup_was_asked(setup: Path) -> dict[str, Any]:
    from fastmdxplora import record_access

    try:
        record = json.loads(record_access.read_text(
            setup / "setup_parameters.json", encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(record, dict):
        return {}
    inner = record.get("parameters")
    return inner if isinstance(inner, dict) else record


def _cell(at: Place) -> tuple[int, int, int]:
    return (int(at[0] // 1), int(at[1] // 1), int(at[2] // 1))


def _neighbour(given: list[_Residue], i: int, step: int, standard: frozenset[str]
               ) -> _Residue | None:
    """The standard residue the chain carries on to from residue ``i``,
    through any modified ones bonded in between."""
    at = i
    while 0 <= at + step < len(given):
        here, there = given[at], given[at + step]
        if not _linked(here, there):
            return None
        if there.name in standard:
            return there
        at += step
    return None


def _built_again(prepared: list[_Residue], before: int | None, after: int | None) -> bool:
    """Whether the prepared chain holds a residue where this one was."""
    if before is not None and after is not None:
        return after - before > 1
    end, step = (before, 1) if before is not None else (after, -1)
    beside = end + step
    return 0 <= beside < len(prepared) and _linked(prepared[end], prepared[beside])


def left_out_said(left_out: list[LeftOut]) -> str:
    """What the Methods say of them, "" where there are none."""
    parts = []
    inside = [str(one) for one in left_out if not one.rebuilt and not one.at_an_end]
    ends = [str(one) for one in left_out if not one.rebuilt and one.at_an_end]
    built = [str(one) for one in left_out if one.rebuilt]
    if inside:
        parts.append(
            f"The modified residue{_s(inside)} {_named(inside)} of the structure "
            f"{_are(inside)} not in the system simulated: setup removed "
            f"{'them' if len(inside) > 1 else 'it'} from the chain and the residues on "
            "either side were bonded to each other, so the molecule simulated is a deletion "
            f"variant, shorter by {'them' if len(inside) > 1 else 'that residue'}, its "
            "backbone pulled together there.")
    if ends:
        parts.append(
            f"The modified residue{_s(ends)} {_named(ends)} at the chain's end "
            f"{_are(ends)} not in the system simulated: setup removed "
            f"{'them' if len(ends) > 1 else 'it'}, and the chain is shorter there.")
    if built:
        parts.append(
            f"The modified residue{_s(built)} {_named(built)} of the structure "
            f"{'were' if len(built) > 1 else 'was'} removed by setup and "
            f"{'standard residues' if len(built) > 1 else 'a standard residue'} built in "
            f"{'their' if len(built) > 1 else 'its'} place from the sequence, not at the "
            "coordinates the structure gives.")
    return " ".join(parts)


def what_it_means(left_out: list[LeftOut]) -> str:
    """What the results in hand are worth and what mends it, for the person."""
    from fastmdxplora.setup.pdbfix import CHANGES_THE_CHEMISTRY

    parts = []
    if any(not one.rebuilt and not one.at_an_end for one in left_out):
        parts.append("Results near a residue missing inside the chain are not the "
                     "structure's, and its RMSD, radius of gyration and stability are "
                     "another molecule's.")
    if any(not one.rebuilt and one.at_an_end for one in left_out):
        parts.append("One missing at an end often matters little, unless that end is part "
                     "of the question.")
    if any(one.rebuilt for one in left_out):
        parts.append("Where one was built again, compare that region with the structure: "
                     "if they agree, the run can stand"
                     + (" as one of the unmodified molecule"
                        if any(one.rebuilt and one.name in CHANGES_THE_CHEMISTRY
                               for one in left_out) else "") + ".")
    if any(not one.rebuilt for one in left_out):
        parts.append("More production or analysis does not bring a missing residue back: "
                     "prepare the structure again in a new study, which puts the standard "
                     "residue in its place or asks what to do.")
    kept = sorted({one.name for one in left_out} & CHANGES_THE_CHEMISTRY)
    if kept:
        parts.append(f"To simulate {_named(kept)} as {'they are' if len(kept) > 1 else 'it is'}, "
                     "see \"Modified residues\" in docs/studies.md.")
    return " ".join(parts)


def _named(items: list[str]) -> str:
    from fastmdxplora.report.methods import _and

    return _and(items)


def _s(items: list[str]) -> str:
    return "s" if len(items) > 1 else ""


def _are(items: list[str]) -> str:
    return "are" if len(items) > 1 else "is"


def left_out_of(run: Path | str) -> list[LeftOut]:
    """Those of the system ``run`` simulated; [] where that cannot be read."""
    from fastmdxplora.simulation.pipeline import setup_records_of

    try:
        return modified_residues_left_out(setup_records_of(run))
    except Exception:  # noqa: BLE001 - never stops what is asked
        return []


#: Runs and studies already warned of in this process: an extension reads the
#: study before it simulates and again as it is analysed.
_SAID_OF: set[str] = set()


def warn_of_what_was_left_out(study: Path | str, runs: Any = None) -> None:
    """Warn, once, that the study simulated a system without the modified
    residues its structure holds. ``runs`` are the folders of a study of
    several, whose own warnings are in their logs alone."""
    from fastmdxplora.simulation.pipeline import setup_records_of
    from fastmdxplora.utils.logging import get_logger

    key = str(study)
    if runs is None:
        # By the system prepared: an extension's piece simulates its study's.
        try:
            key = str(setup_records_of(study).resolve())  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001 - a warning must never stop a study
            pass
    if key in _SAID_OF:
        return
    _SAID_OF.add(key)
    said: dict[str, list[str]] = {}
    for run in [study] if runs is None else runs:
        found = left_out_of(run)
        if found:
            said.setdefault(f"{left_out_said(found)} {what_it_means(found)}", []).append(
                Path(run).name)
    for text, where in said.items():
        named = "" if runs is None or len(where) == len(list(runs)) else \
            f"{', '.join(where)}: "
        get_logger("setup").warning("%s%s", named, text)
