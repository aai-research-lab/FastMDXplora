"""The paragraph a journal asks for, written from what the run recorded.

A methods section for a molecular dynamics study has to state a specific list
of things: where the coordinates came from, how protonation was decided, which
force field *version*, which water model, the ion concentration, the box, the
ensembles, the integrator and timestep, the thermostat and barostat with their
coupling constants, the cutoffs and how long-range electrostatics were handled,
the constraints, and how long each phase ran. The list is not folklore -- it is
published, in the Journal of Chemical Information and Modeling's *Guidelines
for Reporting Molecular Dynamics Simulations* (Soares et al., 2023) and in
Communications Biology's reliability and reproducibility checklist (2023).

Every one of those values is already recorded here, in
``setup_parameters.json``, ``simulation_parameters.json``, and the config
written beside the results. What was missing was the assembly. Nobody types
this paragraph correctly from memory, which is why the drMD authors reported
difficulty reproducing a published protocol -- not for technical reasons, but
because of "ambiguity in how the protocol was presented".

So this writes it, and where a value was not recorded it says so rather than
filling in what is usual. A methods section that quietly states a default
nobody chose is worse than one with a gap in it: the gap is visible.
"""

from __future__ import annotations

import math
import re
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from fastmdxplora.report.definitions import (
    definitions_said,
    ions_said,
    ordinal,
    references_said,
    water_named,
)

__all__ = ["methods_paragraphs", "missing_from_methods", "CHECKLIST"]

#: What each integrator is called in the literature. The identifiers are FastMDXplora's
#: and a reader looking one up needs the published name.
_INTEGRATOR_NAMES = {
    "langevin_middle": "Langevin middle-scheme",
    "langevin": "Langevin",
    "verlet": "Verlet",
    "brownian": "Brownian",
    "variable_langevin": "variable-timestep Langevin",
    "variable_verlet": "variable-timestep Verlet",
}


#: What a methods section has to state, and where this software keeps it.
#: Written down so the gaps can be reported rather than discovered by a
#: reviewer.
CHECKLIST: tuple[tuple[str, str], ...] = (
    ("starting coordinates", "the structure and its source"),
    ("protonation", "pH and how ionizable groups were assigned"),
    ("missing atoms", "what was rebuilt and how"),
    ("force field", "name and version, for protein and for any ligand"),
    ("water model", "the explicit solvent model"),
    ("box", "shape and how much padding"),
    ("ions", "species and concentration, and whether neutralising"),
    ("system size", "atoms after solvation"),
    ("electrostatics", "method and cutoff"),
    ("constraints", "which bonds, and whether water is rigid"),
    ("minimisation", "algorithm and tolerance"),
    ("ensembles", "what ran under which ensemble, and for how long"),
    ("integrator", "which one, and the timestep"),
    ("thermostat", "temperature and coupling"),
    ("barostat", "pressure and coupling frequency"),
    ("sampling", "how often frames were kept, and how many"),
    ("software", "versions of everything that did the work"),
)


#: How the Methods names each phase in a sentence about its software.
_PHASE_WORDS = {"setup": "system setup", "simulation": "simulation",
                "analysis": "analysis"}


def _made_with_sentence(made_with: list[tuple[str, list[str]]]) -> str:
    """Which FastMDXplora produced which phases, as one sentence.

    A study simulated under one release and analysed under another says so,
    rather than crediting the release that wrote the report with all of it.
    """
    def words(phases: list[str]) -> str:
        named = [_PHASE_WORDS.get(phase, phase) for phase in phases]
        return named[0] if len(named) == 1 else (
            ", ".join(named[:-1]) + " and " + named[-1])

    said = [(version, phases) for version, phases in made_with if phases]
    if not said:
        from fastmdxplora import __version__

        return (f"This report was written with FastMDXplora {__version__}; "
                "the run does not record which version produced it.")
    first_version, first_phases = said[0]
    verb = "was" if len(first_phases) == 1 else "were"
    clauses = [f"{words(first_phases)} {verb} performed with FastMDXplora "
               f"{first_version}"]
    clauses.extend(f"{words(phases)} with FastMDXplora {version}"
                   for version, phases in said[1:])
    if len(clauses) == 1:
        sentence = clauses[0]
    else:
        sentence = ", ".join(clauses[:-1]) + ", and " + clauses[-1]
    return sentence[0].upper() + sentence[1:] + "."


def _file_named(source: Any) -> Any:
    """A structure file by its name, never the path it was read from: the
    path is a folder on one computer (`/tmp/...`, a home folder), which a
    reader cannot open and a Methods section should not publish. The file
    is identified by its digest and the entry its header names."""
    if not isinstance(source, str) or not re.search(r"[\\/]", source):
        return source
    return PureWindowsPath(source).name if "\\" in source else PurePosixPath(source).name


def _restraint_phrase(record: dict[str, Any]) -> str:
    """One restraint as a methods clause: what, toward what, how firmly."""
    kind = record.get("kind")
    selection = record.get("selection")
    k = record.get("force_constant")
    units = str(record.get("units") or "").replace("^2", "²")
    firm = f"k = {float(k):g} {units}" if k is not None else "k not recorded"
    target = record.get("target")
    if kind == "position":
        return (f"atoms matching `{selection}` held at their positions in the "
                f"starting structure, {firm}")
    if target is None:
        toward = "at a target not recorded"
    elif kind == "distance":
        toward = f"at {float(target):.3f} nm"
    else:
        toward = f"at {math.degrees(float(target)):.1f}°"
    what = {"distance": "the distance", "angle": "the angle",
            "torsion": "the dihedral"}.get(str(kind), str(kind))
    return f"{what} between atoms `{selection}` held {toward}, {firm}"


def _get(params: dict[str, Any], *names: str, default: Any = None) -> Any:
    for name in names:
        if name in params and params[name] not in (None, ""):
            return params[name]
    return default


def _nm(value: Any) -> str:
    return f"{float(value):.2f} nm" if value is not None else "not recorded"


def _ps_said(ps: float) -> str:
    """A clock's length with two decimals at every scale, as 3.29 ps is said:
    10.02 ps and 10.02 ns, not "10 ps" and "10 ns", and 0.50 ps below 1 ps.
    Rounded before its unit is chosen, so 999.996 ps is 1.00 ns, not
    "1000.00 ps", and 0.9996 ps is 1.00 ps, not "1 ps"."""
    if round(ps, 2) >= 1000:
        return f"{ps / 1000:.2f} ns"
    if ps > 0 and round(ps, 2) == 0:
        # Too short for two decimals of ps: said in fs.
        return f"{ps * 1000:.2f} fs"
    return f"{ps:.2f} ps"


def _ns_said(ns: float) -> str:
    return f"{ns:.3g} ns" if ns >= 1 else f"{ns * 1000:.3g} ps"


def _unwritten_simulation(root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """The simulation record of a study carried on in pieces whose first
    piece never wrote its own, and where each part came from
    (`lengths.unwritten_record`); empty for any other study, or one whose
    records may not be read here."""
    from fastmdxplora.refusals import OutsideWorkspace
    from fastmdxplora.simulation.lengths import unwritten_record

    try:
        return unwritten_record(root)
    except (OSError, ValueError, OutsideWorkspace):
        return {}, {}


def _barostat_of_a_later_piece(record: dict[str, Any], root: Any) -> str | None:
    """Which barostat a study's run used, where the run was stopped before it
    could record it: a later piece's, which couples the same system."""
    import json

    from fastmdxplora import record_access
    from fastmdxplora.refusals import OutsideWorkspace
    from fastmdxplora.simulation.lengths import OWN_RECORD, _segments

    if root is None or "pressure_bar_used" not in record \
            or record["pressure_bar_used"] is not None:
        return None
    for folder in _segments(Path(root)):
        try:
            piece = json.loads(record_access.read_text(folder / OWN_RECORD, encoding="utf-8"))
        except (OSError, ValueError, OutsideWorkspace):
            continue
        if isinstance(piece, dict) and piece.get("barostat"):
            return str(piece["barostat"])
    return None


def stopped_after_ns(record: dict[str, Any], root: Any) -> float | None:
    """The production a run stopped or failed before its end has kept, to its
    last checkpoint, in ns: 0 where it kept none, NaN where a record of the
    study does not read and so it is not known. None for a run that ended,
    and for a study carried on since, whose pieces say it."""
    from fastmdxplora.refusals import OutsideWorkspace
    from fastmdxplora.simulation.lengths import production_clock
    from fastmdxplora.simulation.resume import (
        extended_production,
        production_done_ns,
        production_unreadable,
    )
    from fastmdxplora.simulation.runner import VARIABLE_STEP_INTEGRATORS

    notes = record.get("notes")
    if (root is None or record.get("duration_ns_actual") is not None
            or not any(str(note).startswith(("Simulation failed", "OpenMM unavailable"))
                       for note in (notes if isinstance(notes, list) else []))):
        return None
    root = Path(root)
    try:
        if extended_production(root):
            return None
        if production_unreadable(root):
            return math.nan
        done = production_done_ns(root)
        asked = record.get("parameters")
        asked = asked if isinstance(asked, dict) else record
        if done and str(asked.get("integrator")).lower() in VARIABLE_STEP_INTEGRATORS:
            # Its own clock: steps times the timestep is not its length.
            ps = production_clock(root)["ps"]
            return math.nan if ps is None else ps / 1000
        return done
    except (OSError, ValueError, OutsideWorkspace):
        return math.nan


def production_began(record: dict[str, Any], extended: Any, stopped_after: float | None) -> bool:
    """Whether a run is known to have reached production: it was carried on,
    or it kept some, a run stopped at its very last step included."""
    ran = record.get("duration_ns_actual")
    kept = stopped_after is not None and stopped_after > 0  # Not where not known.
    return bool(extended or kept or (isinstance(ran, (int, float)) and ran > 0))


def _study_named(path: str) -> str | None:
    """The study folder a recorded path names, by its name alone: a
    ``segment-NNN`` stands for the study above it, a checkpoint in a
    study's ``simulation`` folder for that study. Read the same on any
    machine, a Windows path included; None where the name is no study's (a
    home folder, ``~user``, a drive, ``.``)."""
    import re
    from pathlib import PurePosixPath

    parts = list(PurePosixPath(path.replace("\\", "/")).parts)
    if len(parts) >= 2 and parts[-2] == "simulation" and parts[-1].endswith(".chk"):
        parts = parts[:-2]
    if parts and re.fullmatch(r"segment-\d+", parts[-1]):
        parts = parts[:-1]
    name = parts[-1] if parts else ""
    if (name in ("", "/", ".", "..") or name.startswith("~")
            or re.fullmatch(r"[A-Za-z]:/?", name)):
        return None
    return name


def _started_from(record: dict[str, Any]) -> str | None:
    """Where a study's own record or config says it was started from,
    another study's checkpoint, as the methods say it: "the study `X`", by
    the folder's name alone (the path is the machine's), or "another study"
    where the name is not a study's; None where it was not started so.

    One origin, one name: the folder of the checkpoint the run read,
    ``simulation.resume_from``, where its layout is a study's,
    ``<study>/simulation/<checkpoint>.chk`` (or a ``segment-NNN``'s); else
    the study the checkpoint's own record says wrote it (the record's
    ``continues.study``, from the sidecar), which is where the checkpoint
    was written, not where it was read: a study copied from ``csG`` to
    ``csKc`` and continued from the copy started from ``csKc``. Nothing
    outside the study is opened to tell.
    """
    from pathlib import PurePosixPath

    parameters = record.get("parameters") if isinstance(record, dict) else None
    named = parameters.get("resume_from") if isinstance(parameters, dict) else None
    continues = record.get("continues") if isinstance(record, dict) else None
    written_in = (continues["study"] if isinstance(continues, dict)
                  and isinstance(continues.get("study"), str) and continues["study"]
                  else None)
    if not (isinstance(named, str) and named) and written_in is None:
        return None
    name = None
    if isinstance(named, str) and named:
        parts = PurePosixPath(named.replace("\\", "/")).parts
        if len(parts) >= 3 and parts[-2] == "simulation" and parts[-1].endswith(".chk"):
            name = _study_named(named)
    if name is None and written_in is not None:
        name = _study_named(written_in)
    if not name:
        return "another study"
    # A backtick in the name would end the code span early.
    return (f"the study `` {name} ``" if "`" in name else f"the study `{name}`")


def _platforms_said(platforms: dict[str, Any], *, unread: bool = False) -> str:
    """Each piece's platform (``{"the first piece": X or None, "segment-NNN":
    Y, ...}``), the first piece's said not recorded where it is None, or not
    read where its live status or log is linked out of the study
    (``unread``)."""
    unsaid = ("not read, its live status or log being linked out of the study"
              if unread else "not recorded")
    first = platforms.get("the first piece")
    later = [(name, used) for name, used in platforms.items() if name != "the first piece"]
    if first is not None:
        return ("The platform differed between pieces: "
                + ", ".join(f"{used} for {name}" for name, used in platforms.items()) + ".")
    if len({used for _, used in later}) == 1:
        names = [name for name, _ in later]
        numbers = [int(name[8:]) for name in names]
        if len(names) == 1:
            which = names[0]
        elif len(names) == 2:
            which = f"{names[0]} and {names[1]}"
        elif numbers == list(range(numbers[0], numbers[0] + len(numbers))):
            which = f"{names[0]} to {names[-1]}"
        else:
            which = ", ".join(names[:-1]) + " and " + names[-1]
        return (f"Simulations used OpenMM on the {later[0][1]} platform for {which}; the "
                f"first piece's platform is {unsaid}.")
    return (f"The first piece's platform is {unsaid}; "
            + ", ".join(f"{name} ran on {used}" if index == 0 else f"{name} on {used}"
                        for index, (name, used) in enumerate(later)) + ".")


def _equilibrated_for_none(record: dict[str, Any]) -> bool:
    """Whether a record gives both equilibration stages as 0: known, not
    merely unsaid."""
    from fastmdxplora.simulation.lengths import stage_lengths

    lengths = stage_lengths(record)
    return all(lengths[stage]["steps"] == 0 for stage in ("nvt", "npt"))


def _stopped_before_its_record(root: Any) -> bool:
    """Whether a study's simulation ran and stopped before writing its
    record: a checkpoint's record or an energy log, and no record."""
    from fastmdxplora import record_access

    if root is None:
        return False
    folder = Path(root) / "simulation"
    return not record_access.is_file(folder / "simulation_parameters.json") and any(
        record_access.is_file(folder / name)
        for name in ("checkpoint.chk.json", "energy.csv", "equilibration_energy.csv"))


def _steps_to_ns(steps: Any, timestep_fs: Any) -> str:
    """Steps are what somebody sets; nanoseconds are what a reader needs."""
    try:
        ns = int(steps) * float(timestep_fs) / 1e6
    except (TypeError, ValueError):
        return "not recorded"
    if ns >= 1:
        return f"{ns:.3g} ns"
    return f"{ns * 1000:.3g} ps"


def length_of_ns(ns: float) -> str:
    return f"{ns:.3g} ns" if ns >= 0.9995 else f"{ns * 1000:.3g} ps"


def missing_from_methods(setup: dict[str, Any], sim: dict[str, Any]) -> list[str]:
    """Checklist items this run cannot supply.

    Reported rather than glossed. A reviewer will ask; better that the report
    asks first.

    Reads the same flattened view the prose does. Checking the raw manifests
    while the prose read the resolved ones had the report say "with the tip3p
    water model" and "does not supply water model" in adjacent paragraphs,
    which is worse than either alone: a reader cannot tell which to believe.
    """
    setup = _flatten(setup)
    sim = _flatten(sim)

    gaps = []
    if not setup:
        gaps.append("system preparation (setup did not run, or recorded nothing)")
    if not sim:
        gaps.append("simulation protocol (simulation did not run, or recorded nothing)")

    resolved = setup.get("resolved_forcefield")
    resolved = resolved if isinstance(resolved, dict) else {}
    if setup and not (water_named(resolved.get("xmls") or []) or resolved.get("water_name")
                      or resolved.get("water_model") or _get(setup, "water_model")):
        gaps.append("water model")
    if setup and _get(setup, "n_atoms_solvated", "solvated_atoms",
                      "n_atoms", "atom_count") is None:
        gaps.append("system size after solvation")
    if sim and _get(sim, "integrator") is None:
        gaps.append("integrator")
    if sim and _get(sim, "pressure_bar_used", "pressure_bar") is None:
        gaps.append("pressure, for the constant-pressure stages")
    return gaps


#: How each placement reads in a methods section.
_PLACED_BY = {
    "OPM frame": "in the orientation and position published by the OPM database",
    "fitted orientation and centre": (
        "on the membrane normal and centre fitted to its apolar lipid-facing "
        "surface"),
    "structure's own orientation; centre fitted along z": (
        "in its own orientation, at the membrane centre fitted to its apolar "
        "lipid-facing surface"),
    "stated orientation; centre fitted along z": (
        "in the orientation supplied, at the membrane centre fitted to its "
        "apolar lipid-facing surface"),
    "stated orientation and centre": "in the orientation and position supplied",
}


#: The lipid force field each file OpenMM ships carries, by the name its
#: developers publish it under.
_LIPID_FORCE_FIELDS = {
    "amber14-all.xml": "AMBER Lipid17",
    "amber14/lipid17.xml": "AMBER Lipid17",
    "charmm36.xml": "CHARMM36",
}


def _lipid_parameters_clause(source: Any) -> str:
    """Which force field described the lipids, where it was recorded."""
    if not source:
        return ""
    named = _LIPID_FORCE_FIELDS.get(str(source))
    return (f", described by {named} ({source})" if named
            else f", described by {source}")


def _pore_sentence(bilayer: dict[str, Any]) -> str:
    """What was done about lipids in the protein's pores, where anything was:
    removed before packing and the pores filled with water, or left there
    where the patch without them could not be used."""
    def total(name: str) -> int:
        value = bilayer.get(name) or []
        if isinstance(value, (list, tuple)):
            return sum(int(n) for n in value)
        return int(value)

    removed = total("pore_lipids_removed")
    left = total("pore_lipids_left_in")
    if removed:
        balancing = total("pore_balancing_lipids_removed")
        waters = total("pore_waters_added")
        return (" Before packing, "
                + ("the one lipid that would have started inside the protein's "
                   "pores was removed" if removed == 1 else
                   f"the {removed} lipids that would have started inside the "
                   "protein's pores were removed")
                + (f", with {balancing} more removed from the other leaflet far "
                   "from the protein so that the leaflets stayed equal"
                   if balancing else "")
                + (", and the pores were then filled with "
                   + ("one water" if waters == 1 else f"{waters} waters")
                   if waters else "")
                + ".")
    if left == 1:
        return (" One lipid that started inside the protein's pores was left "
                "there, as OpenMM packed it.")
    if left:
        return (f" The {left} lipids that started inside the protein's pores were "
                "left there, as OpenMM packed them.")
    return ""


def _bilayer_sentence(bilayer: dict[str, Any], padding: Any, positive: str,
                      negative: str, concentration: Any) -> str:
    """The protein embedded in its bilayer, as a sentence: how it was placed,
    the fitted hydrophobic thickness, which lipid, how many and per leaflet,
    and the water and ions around it."""
    lipid = bilayer.get("lipid") or "lipid"
    count = bilayer.get("lipids")
    leaflets = bilayer.get("lipids_per_leaflet") or []
    placed = _PLACED_BY.get(str(bilayer.get("placed_by")),
                            str(bilayer.get("placed_by") or "as given"))
    published = bilayer.get("opm_hydrophobic_thickness_nm")
    thickness = bilayer.get("hydrophobic_thickness_nm")
    if bilayer.get("placed_by") == "OPM frame" and published:
        said = f" (hydrophobic thickness {float(published):.1f} nm in OPM)"
    elif thickness:
        said = f" (fitted hydrophobic thickness {float(thickness):.1f} nm)"
    else:
        said = ""
    text = (f"The protein was placed {placed}" + said
            + f" and embedded in a {lipid} bilayer"
            + (f" of {count} lipids ({leaflets[0]} and {leaflets[1]} per leaflet)"
               if count and len(leaflets) == 2 else "")
            + _lipid_parameters_clause(bilayer.get("lipid_parameters"))
            + " built with OpenMM's Modeller, in a rectangular box")
    if padding is not None:
        text += f" with at least {_nm(padding)} of padding"
    if concentration is not None:
        text += f", and {positive}/{negative} ions at {concentration} M"
    return text + "." + _pore_sentence(bilayer)


def _flatten(manifest: dict[str, Any]) -> dict[str, Any]:
    """One mapping from a manifest that nests.

    ``setup_parameters.json`` holds what was asked for under ``parameters``
    and what the run worked out beside it: the system under ``input``, the
    force field it resolved to under ``resolved_forcefield``. Reading only
    ``parameters`` gave a methods section saying the force field was
    "amber-openff" -- the name of a choice rather than the thing chosen --
    and no water model at all, because the resolution is where that lives.
    """
    flat = dict(manifest.get("parameters") or {})
    # A setting left unset is answered by what the run recorded deciding,
    # under the same name: `resolved` is written in the config's own terms.
    # Without it a study given a duration has no production length here,
    # and so no sentence saying what ensemble production ran in.
    resolved = manifest.get("resolved")
    for name, value in (resolved if isinstance(resolved, dict) else {}).items():
        if flat.get(name) is None:
            flat[name] = value
    # A seed of 0 is not a seed: OpenMM reads it as a request to choose one,
    # so the run drew one and recorded it, and that is the seed to say.
    if isinstance(resolved, dict) and resolved.get("random_seed") is not None \
            and flat.get("random_seed") in (0, None):
        flat["_random_seed_drawn_for_zero"] = flat.get("random_seed") == 0
        flat["random_seed"] = resolved["random_seed"]
    for key, value in manifest.items():
        if key == "parameters":
            continue
        if isinstance(value, dict):
            for inner, inner_value in value.items():
                # An inner name wins only where the outer did not supply one:
                # `parameters` is what somebody set, and stands.
                flat.setdefault(inner, inner_value)
            flat.setdefault(key, value)
        else:
            flat.setdefault(key, value)
    return flat


#: Monatomic ions and water by name, for a reader who does not know the PDB's
#: component codes ("CA" reads as C-alpha, "NA" as not applicable).
_ION_NAMED = {
    "NA": "sodium", "K": "potassium", "LI": "lithium", "RB": "rubidium",
    "CS": "caesium", "MG": "magnesium", "CA": "calcium", "SR": "strontium",
    "BA": "barium", "ZN": "zinc", "MN": "manganese", "FE": "iron",
    "FE2": "iron(II)", "CO": "cobalt", "NI": "nickel", "CU": "copper",
    "CU1": "copper(I)", "CD": "cadmium", "HG": "mercury", "CL": "chloride",
    "BR": "bromide", "IOD": "iodide", "F": "fluoride",
}


def _series(items: list[str]) -> str:
    """Items that may hold an "and" of their own, joined so a descriptor at
    an item's end is not read across the others: semicolons for three or
    more; for two, in their order, ", and" where either has its own "and"
    (moved first, a group's trailing "coordinated by the protein" read on
    into the ligand after it)."""
    if len(items) > 2:
        return "; ".join(items[:-1]) + "; and " + items[-1]
    if len(items) == 2:
        first, second = items
        return first + (", and " if " and " in first or " and " in second else " and ") \
            + second
    return items[0] if items else ""


def _count_said(count: int) -> str:
    """A count as a methods section writes it: in words up to ten."""
    words = ("zero", "one", "two", "three", "four", "five", "six", "seven",
             "eight", "nine", "ten")
    return words[count] if 0 <= count <= 10 else f"{count:,}"


def _and(items: list[str]) -> str:
    return (" and ".join([", ".join(items[:-1]), items[-1]])
            if len(items) > 1 else items[0])


def _component_said(decision: dict[str, Any]) -> str:
    """A component as a reader names it: water and ions by name and count,
    anything else by its PDB component code."""
    from fastmdxplora.setup.heterogens import WATER_NAMES

    code = str(decision["component"]).upper()
    copies = decision.get("copies")
    count = len(copies) if isinstance(copies, list) and copies else None
    if code in WATER_NAMES:
        return ("a crystallographic water molecule" if count == 1
                else f"{_count_said(count)} crystallographic water molecules" if count
                else "crystallographic water")
    if code in _ION_NAMED:
        ion = _ION_NAMED[code]
        return (f"a {ion} ion ({code})" if count == 1
                else f"{_count_said(count)} {ion} ions ({code})" if count
                else f"{ion} ions ({code})")
    return code


def _coordinated_by(reason: str) -> str:
    """Whom an ion is coordinated by, as setup's reason says: the protein
    only where it says so (an Mg held by a nucleotide is named in a LINK
    record to that ligand)."""
    text = reason.lower()
    if "by the protein" in text:
        return "coordinated by the protein"
    if "link record to " in text:
        partner = reason[text.index("link record to ") + len("link record to "):]
        partner = partner.split(")")[0].split(";")[0].strip()
        named = [p.strip() for p in partner.split(",") if p.strip()]
        if named and "?" not in named:
            # Standard residues are the protein's: "by GNP, SER and THR"
            # read as three components side by side.
            residues = {"ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS",
                        "ILE", "LEU", "LYS", "MET", "PHE", "PRO", "SER", "THR", "TRP",
                        "TYR", "VAL", "HID", "HIE", "HIP", "CYX", "ASH", "GLH", "LYN"}
            protein = [n for n in named if n.split()[0].upper() in residues]
            others = [n for n in named if n not in protein]
            parts = others + ([f"protein residue{'s' if len(protein) > 1 else ''} "
                               f"{_and(protein)}"] if protein else [])
            if not protein:
                return f"coordinated by {_and(others)}"
            return "coordinated by " + " and ".join(
                ([", ".join(others)] if others else []) + parts[len(others):])
    return "coordinated in the structure"


def _heterogens_said(decisions: list[dict[str, Any]]) -> str:
    """What was kept and removed of the structure's non-polymer components,
    grouped by why, from ``heterogen_decisions``."""
    from fastmdxplora.setup.heterogens import WATER_NAMES

    def kind(decision: dict[str, Any]) -> str:
        reason = str(decision.get("reason") or "")
        lowered = reason.lower()
        if str(decision["component"]).upper() in WATER_NAMES:
            return "water"
        if "not coordinated" in lowered:
            return "uncoordinated"
        if "coordinated" in lowered:
            return _coordinated_by(reason)
        if "additive" in lowered:
            return "additive"
        if "glycan" in lowered:
            return "glycan"
        if "ligand" in lowered:
            return "ligand"
        return "other"

    order = ("ligand",)
    kept: dict[str, list[str]] = {}
    removed: dict[str, list[str]] = {}
    codes = False
    for decision in decisions:
        action = str(decision.get("action", "")).lower()
        target = kept if action == "simulate" else removed if action == "discard" else None
        if target is None:
            continue
        group = kind(decision)
        said = _component_said(decision)
        code = str(decision["component"]).upper()
        if said == code:
            codes = True
            copies = decision.get("copies")
            if group == "ligand" and isinstance(copies, list) and len(copies) > 1:
                said = f"{code} ({_count_said(len(copies))} copies)"
        if group == "glycan":
            # The site up to its own note: "ASN A314 (bonded by distance,
            # 2.45 A; ...)" stopped at the decimal point.
            where = str(decision.get("reason") or "").split("attached to", 1)
            if len(where) > 1:
                site = where[1].split(" (")[0].split(". ")[0].strip().rstrip(".")
                sites = [x.strip() for x in site.split(",") if x.strip()]
                said += f" (on {_and(sites)})" if sites else ""
        if said not in target.setdefault(group, []):
            target[group].append(said)

    def group_said(group: str, names: list[str]) -> str:
        several = len(names) > 1
        listed = _and(names)
        if group == "ligand":
            # One ligand in several copies is "two copies of the ligand X"
            # (a singular subject with a plural count read "the ligand X (2
            # copies) were"); several are named with their copies after.
            if not several and names[0].endswith(" copies)"):
                code, count = names[0][:-len(" copies)")].split(" (")
                return f"{count} copies of the ligand {code}"
            return f"the ligand{'s' if several else ''} {listed}"
        if group == "additive":
            return f"the crystallization additive{'s' if several else ''} {listed}"
        if group == "glycan":
            return f"the glycan residue{'s' if several else ''} {listed}"
        if group == "uncoordinated":
            return f"{listed} not coordinated by the protein"
        if group.startswith("coordinated"):
            return f"{listed} {group}"
        return listed

    def sentence(groups: dict[str, list[str]], verb: str) -> str:
        keys = sorted(groups, key=lambda g: (g not in order, list(groups).index(g)))
        items = [group_said(g, groups[g]) for g in keys]
        names = [n for g in keys for n in groups[g]]
        plural = (" copies ", " copies) ", " ions ", " molecules")
        single = len(names) == 1 and not any(word in f" {names[0]} " for word in plural)
        # Groups apart by semicolons, the names within each by "and" ("by
        # the protein and the ligand" read as one coordination).
        joined = _series(items)
        return f"{joined} {'was' if single else 'were'} {verb}"

    parts = []
    if kept:
        parts.append(sentence(kept, "kept"))
    if removed:
        parts.append(sentence(removed, "removed"))
    if not parts:
        return ""
    text = "Of the non-polymer components in the structure, " + parts[0] + "."
    if len(parts) > 1:
        # Never opening a sentence with a figure.
        second = parts[1]
        if not second[0].isdigit():
            text += " " + second[0].upper() + second[1:] + "."
        elif ";" not in parts[0] and ";" not in second:
            text = text[:-1] + "; " + second + "."
        elif second.endswith(" were removed"):
            text += " Removed were " + second[:-len(" were removed")] + "."
        else:
            text += " The component " + second + "."
    return (text + (" Components not named in words are given by their PDB "
                    "Chemical Component Dictionary codes." if codes else "")
            + " Each decision, with its reason, is recorded in `setup_parameters.json`.")


def _header_said(project_root: Any) -> str:
    """What the structure is, by the header of the file setup kept: a report
    named the file and its digest and never the molecule."""
    from fastmdxplora.provenance import header_says
    from fastmdxplora.simulation.pipeline import setup_records_of

    try:
        folder = setup_records_of(project_root)
        found = (header_says(folder / "input.pdb", folder / "prepared.pdb")
                 if folder is not None else {})
    except Exception:  # noqa: BLE001 - the Methods stand without it
        return ""
    molecules = found.get("molecules") or []
    if not molecules:
        return ""
    # The header's own capitals: "HIV-1 PROTEASE" in small letters is wrong.
    # As code, since a nucleic acid's name is full of asterisks.
    named = ["`" + m["name"].replace("`", "'") + "`" + (f" from {m['organism']}" if m.get("organism") else "")
             for m in molecules[:4]]
    more = len(molecules) - len(named)
    if more:
        named.append(f"{_count_said(more)} more")
    resolution = found.get("resolution_A")
    return (f"The structure's header names the chain{'s' if len(molecules) > 1 else ''} "
            f"used here {_and(named)}"
            + (f", at {resolution:.2f} \u00c5 resolution" if resolution else "") + ".")


def _left_out_said(project_root: Any) -> str:
    """The modified residues an earlier setup took out of a chain, read from
    the structures it kept: no record of it named them."""
    from fastmdxplora.setup.left_out import left_out_of, left_out_said

    return left_out_said(left_out_of(project_root))


def _said_or(otherwise: Any, sentence: Any, *arguments: Any) -> Any:
    """``sentence(*arguments)``, or ``otherwise`` where the record it reads is
    not in the form setup writes: a report is written of a damaged record
    without what the damage hides."""
    try:
        return sentence(*arguments)
    except (TypeError, ValueError, KeyError, AttributeError, IndexError, ArithmeticError):
        return otherwise


def _repair_said(built: Any, ph: Any) -> str:
    """What PDBFixer built, from setup's record of it; a study from before
    that record says only that anything missing was."""
    if not isinstance(built, dict) or "heavy_atoms" not in built:
        return ("Any missing heavy atoms were built and hydrogens added with "
                f"PDBFixer at pH {ph}.")
    atoms, where, whole = (int(built.get(key) or 0)
                           for key in ("heavy_atoms", "in_residues", "residues"))
    parts = []
    if whole:
        parts.append(f"{_count_said(whole)} residue{'s' if whole != 1 else ''} absent "
                     "from the coordinates")
    if atoms:
        parts.append(f"{_count_said(atoms)} heavy atom{'s' if atoms != 1 else ''} missing "
                     f"from {_count_said(where)} residue{'s' if where != 1 else ''}")
    left = int(built.get("ends_not_built") or 0)
    # Not first in a sentence: a count over ten is a figure.
    ends = (f" At chain ends, {_count_said(left)} residue{'s' if left != 1 else ''} of the "
            f"sequence absent from the coordinates {'were' if left != 1 else 'was'} "
            "not built." if left else "")
    replaced = [str(r) for r in built.get("replaced") or []]
    text = (f"Modified residues were replaced by their standard equivalents, with what "
            f"each change costs: {'; '.join(replaced)}. " if replaced else "")
    unmatched = [str(c) for c in built.get("sequence_not_matched") or []]
    if unmatched:
        text += (f"The sequence declared for chain{'s' if len(unmatched) > 1 else ''} "
                 f"{_and(unmatched)} does not match the residues modelled there, so "
                 "nothing unresolved was built in "
                 f"{'them' if len(unmatched) > 1 else 'it'}. ")
    if not parts:
        return text + ("No heavy atoms were missing from the protein residues present; "
                       f"hydrogens were added with PDBFixer at pH {ph}.{ends}")
    return text + (f"PDBFixer built {' and '.join(parts)}, and added hydrogens at "
                   f"pH {ph}.{ends}")


def _charge_said(charge: int) -> str:
    return f"{charge:+d}" if charge else "0"


def _ligand_charges_said(poses: Any, names: list[str], stated: Any
                         ) -> tuple[dict[str, str], str]:
    """Each ligand's net charge, and how the partial charges were made, from
    the record of each ligand placed; the charge the study stated where the
    record is from before it was kept there."""
    poses = [p for p in poses if isinstance(p, dict)] if isinstance(poses, list) else []
    net: dict[str, list[int]] = {}
    for pose in poses:
        charge = pose.get("net_charge")
        if isinstance(charge, int) and not isinstance(charge, bool):
            found = net.setdefault(str(pose.get("name")).strip().upper(), [])
            if charge not in found:
                found.append(charge)
    if not net:
        names = [name.strip().upper() for name in names]
        # One charge stated for copies of one ligand is each copy's.
        listed = stated if isinstance(stated, (list, tuple)) else \
            [stated] * (len(names) if len(set(names)) == 1 else 1)
        if len(listed) == len(names):
            for name, charge in zip(names, listed):
                if isinstance(charge, int) and not isinstance(charge, bool) \
                        and charge not in net.setdefault(name, []):
                    net[name].append(charge)
    said = {name: " and ".join(_charge_said(c) for c in charges)
            for name, charges in net.items() if charges}
    made: dict[str, list[str]] = {}
    for pose in poses:
        charges = pose.get("partial_charges") or {}
        method, by = charges.get("method"), charges.get("by")
        text = ("the partial charges given in the supplied file"
                if method == "given in the file"
                else f"{method} partial charges" + (f" computed by {by}" if by else "")
                if method else "")
        if str(pose.get("name")) not in made.setdefault(text, []):
            made[text].append(str(pose.get("name")))
    if len(made) == 1:
        return said, next(iter(made))
    # Made differently, or not known of one: each said with its ligand.
    return said, " and ".join(f"{text} for {_and(who)}" for text, who in made.items() if text)


def _ligand_poses_said(poses: Any) -> list[str]:
    """Where each ligand started, from the record of its placement."""
    placed: dict[tuple[str, str], list[str]] = {}
    for pose in poses if isinstance(poses, list) else []:
        if not isinstance(pose, dict) or not pose.get("pose"):
            continue
        name = str(pose.get("name") or "the ligand")
        if pose["pose"] == "structure":
            residue = pose.get("residue") if isinstance(pose.get("residue"), dict) else {}
            where = "".join((str(residue.get("chain") or ""), ":" if residue.get("chain") else "",
                             str(residue.get("resseq") if residue.get("resseq") is not None
                                 else "")))
            placed.setdefault((name, "structure"), []).append(where)
        else:
            away = pose.get("from_the_structure_s_residue_nm")
            placed.setdefault((name, "file"), []).append(
                f"{float(away):.2f} nm from the centre of the structure's own {name}"
                if isinstance(away, (int, float)) else "")
    said = []
    for (name, source), where in placed.items():
        where = [w for w in where if w]
        if source == "structure":
            said.append(f"{name} started where the structure places it"
                        + (f" (residue{'s' if len(where) > 1 else ''} {_and(where)}, by its "
                           "heavy atoms)" if where else "") + ".")
        else:
            said.append(f"{name} started at the coordinates of its supplied file"
                        + (f", {_and(where)}" if where else "") + ".")
    return said


def _metal_sites_said(sites: Any) -> str:
    """How the metals in protein sites were held, and the crystal water at
    them that was removed."""
    if not isinstance(sites, dict):
        return ""
    text = ("Metal ions in protein sites were described by charge and Lennard-Jones "
            "terms alone, with no bonds to the residues that coordinate them.")
    waters = [w for w in sites.get("crystal_waters_removed") or [] if isinstance(w, dict)]
    if waters:
        from fastmdxplora.setup.heterogens import COORDINATION_CUTOFF_A

        listed = _and([f"{_count_said(int(w['waters']))} at {w['metal']}" for w in waters])
        text += (f" Crystallographic water within {COORDINATION_CUTOFF_A:g} \u00c5 of a metal "
                 f"in the structure was not kept ({listed}).")
    return text


def _ligand_protonation_said(records: list[Any]) -> list[str]:
    """How each ligand component's protonation was decided, from setup's
    record of each copy (:func:`fastmdxplora.setup.pipeline._auto_ligands`)."""
    from fastmdxplora.setup.protonation import PROPKA_GROUP_TO_LABEL

    def group_named(code: Any) -> str:
        # PROPKA's class codes (OCO, N33) are its own; a reader is given the
        # chemistry they stand for.
        labels = PROPKA_GROUP_TO_LABEL.get(str(code).strip().upper())
        if not labels:
            return str(code)
        if labels[0] == "carboxylic acid":
            return "carboxyl"
        # A class with several kinds (NAR: imidazole, tetrazole, any
        # aromatic nitrogen) is said as its widest, not its first.
        return labels[-1] if len(labels) > 1 else labels[0]

    margins: set[float] = set()
    by_name: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        if isinstance(record, dict) and record.get("resname"):
            by_name.setdefault(str(record["resname"]), []).append(record)
    said = []
    for name, copies in by_name.items():
        computed = [c for c in copies if c.get("computed")]
        if not computed:
            said.append(f"{name} has no ionizable group, so its protonation "
                        "does not depend on pH.")
            continue
        several = len(computed) > 1

        def copy_said(copy: dict[str, Any]) -> str:
            values: dict[str, list[str]] = {}
            for group in copy.get("groups") or []:
                if isinstance(group, dict) and isinstance(group.get("pka"), (int, float)):
                    values.setdefault(group_named(group.get("group")), []).append(
                        f"{float(group['pka']):.1f}")
            parts = [f"{label}, pKa " + (" and ".join([", ".join(found[:-1]), found[-1]])
                                         if len(found) > 1 else found[0])
                     for label, found in values.items()]
            return " and ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 \
                else (parts[0] if parts else "")

        if several:
            detail = "; ".join(
                f"chain {c.get('chain')} residue {c.get('resseq')}: {copy_said(c)}"
                for c in computed if copy_said(c))
        else:
            detail = copy_said(computed[0])
        ph = computed[0].get("ph")
        at = f" at pH {float(ph)}" if isinstance(ph, (int, float)) else ""
        margin = computed[0].get("margin")
        if isinstance(margin, (int, float)):
            margins.add(float(margin))
        said.append(
            f"The protonation of {name}{at} was assigned from pKa values computed "
            "with PROPKA for the protein-bound ligand"
            + (f" ({detail})" if detail else "") + ".")
    # Said once for every ligand whose pKa was computed.
    if len(margins) == 1:
        margin = margins.pop()
        said.append(
            f"Every pKa lay at least {margin:g} pH unit{'' if margin == 1 else 's'} "
            "from the pH; a group closer to it would not have been assigned "
            "automatically." if margin > 0 else
            "No minimum separation between a pKa and the pH was required.")
    return said


def _bias_said(project_root: Any, sim: dict[str, Any], timestep: Any,
               plumed: str | None, ran_ns: Any = None) -> list[str]:
    """What the bias was, from the PLUMED input that ran (`report/biasing.py`)."""
    from fastmdxplora.report import biasing
    from fastmdxplora.report.reweighted import load_reweighted

    block = next((name for name in ("metadynamics", "umbrella", "steered") if _get(sim, name)),
                 None)
    supplied = _get(sim, "plumed")
    if block is None and not (isinstance(supplied, dict) and supplied.get("enabled")):
        return []
    simulation = None if project_root is None else Path(project_root) / "simulation"
    bias = biasing.bias_of(simulation)
    if bias is None:
        return ["The PLUMED input that ran (`simulation/plumed.dat`) is not in the study, so "
                "the variable and the bias are not described here."]
    if block is None:
        return [biasing.supplied_said(bias, plumed=plumed)]
    if block == "metadynamics":
        said = [biasing.metadynamics_said(bias, timestep_fs=timestep, plumed=plumed),
                biasing.surface_said(simulation),
                biasing.reweighting_said(load_reweighted(Path(project_root)), bias)]
    elif block == "umbrella":
        said = [biasing.window_said(bias, plumed=plumed)]
    else:
        said = [biasing.pull_said(bias, timestep_fs=timestep, plumed=plumed,
                                  ran_ns=ran_ns)]
    if said[0] is None:
        said[0] = ("The variable and the bias are in the PLUMED input that ran, "
                   "`simulation/plumed.dat`.")
    return [text for text in said if text]


def _mutations_said(setup: dict[str, Any]) -> str:
    """The point mutations made, which the source of the coordinates does not
    have. From the repair's record; a study from before it kept them says the
    ones it asked for, which the repair makes or stops on."""
    from fastmdxplora.setup.pdbfix import parse_mutation

    if _get(setup, "fixed_pdb"):
        return ""                       # used as given: nothing was mutated here
    built = _get(setup, "_repair_built")
    made = built.get("mutated") if isinstance(built, dict) else None
    if isinstance(made, dict):
        asked, chain = made.get("applied") or [], made.get("chain")
    else:
        asked, chain = _get(setup, "mutations") or [], _get(setup, "mutation_chain")
    changes = []
    for text in [asked] if isinstance(asked, str) else asked:
        try:
            original, number, replacement = parse_mutation(str(text))
            changes.append(f"{original} {number} to {replacement}")
        except (ValueError, TypeError):
            changes.append(str(text))
    if not changes:
        return ""
    several = len(changes) > 1
    return (f"The protein was then mutated in {f'chain {chain}' if chain else 'its first chain'}: "
            f"{_and(changes)}. The new side chain{'s were' if several else ' was'} placed "
            "geometrically by PDBFixer, not modelled, so "
            f"{'their starting conformations rest' if several else 'its starting conformation rests'}"
            " on the minimization and equilibration.")


def _frames_said(project_root: Any, record: dict[str, Any], extended: Any) -> str:
    """Which of the frames written the analyses read, where not all of them.
    ``first`` and ``last`` count among the frames ``stride`` leaves."""
    import json

    from fastmdxplora import record_access
    from fastmdxplora.refusals import OutsideWorkspace

    if project_root is None:
        return ""
    try:
        manifest = json.loads(record_access.read_text(
            Path(project_root) / "analysis" / "analysis_manifest.json", encoding="utf-8"))
        asked = manifest.get("load_kwargs") or {}
        read = int(manifest["n_frames"])
        stride, first = int(asked.get("stride") or 1), int(asked.get("first") or 0)
        last = asked.get("last")
        # Past the end, it is the end.
        last = None if last is None else min(int(last), first + read)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OutsideWorkspace):
        return ""
    clock = manifest.get("clock") if isinstance(manifest.get("clock"), dict) else {}
    given = ""
    if clock.get("from") == "file" and clock.get("interval_ps"):
        mostly = " mostly" if manifest.get("uneven_clock") else ""
        given = (f"The frames written are{mostly} {float(clock['interval_ps']):g} ps apart by the "
                 "trajectory file's own clock.")
    if clock.get("from") == "given" and asked.get("saving_interval_ps"):
        each = float(asked["saving_interval_ps"])
        given = (f"The time between the frames written, {each:g} ps, was given with the "
                 "trajectory, whose file does not hold it")
        given += f"; the {read:,} frames analysed span {_ps_said((read - 1) * stride * each)}." \
            if read > 1 else "."
    if stride <= 1 and not first and last is None:
        return given
    files = manifest.get("trajectory_input")
    one = not isinstance(files, list) or len(files) == 1
    name = str(files[0] if isinstance(files, list) and files else files)
    written = record.get("n_production_frames")
    own = (one and not extended and isinstance(written, int)
           and PurePosixPath(name.replace("\\", "/")).parts[-2:] == ("simulation", "production.dcd"))
    span = ""
    if first or last is not None:
        span = (f"the {ordinal(first + 1)} to the "
                + ("last" if last is None else ordinal(int(last))))
    said = "Of the frames written, "
    if stride > 1:
        said += (f"every {ordinal(stride)} was "
                 + (f"taken, and of those {span} were analysed" if span else "analysed")
                 + ("" if one else f", counted in each of the {len(files)} trajectory files"))
    else:
        said += f"{span} were analysed"
    said += f": {read:,} frame{'' if read == 1 else 's'}"
    said += f" of {written:,}" if own else ""
    if first and one:
        said += f", beginning at frame {first * stride + 1:,} as written"
        try:
            if clock.get("from") == "file":
                said += f" ({_ps_said(float(clock['first_frame_ps']))} by the file's own clock)"
            else:
                each = float(asked["saving_interval_ps"])
                at = _ps_said((first * stride + 1) * each)
                said += f" ({at}, counting the first as {each:g} ps)" if given else (
                    f" ({at} into production)")
        except (KeyError, TypeError, ValueError):
            pass
    return f"{said}. {given}".rstrip()


def _ligand_force_field(setup: dict[str, Any]) -> Any:
    """What a ligand was parameterized with: as built, then as asked for, and
    the protein force field's own pairing only where neither is recorded."""
    resolved = setup.get("resolved_forcefield")
    resolved = resolved if isinstance(resolved, dict) else {}
    built = resolved.get("ligand")
    return ((built.get("small_molecule_forcefield") if isinstance(built, dict) else None)
            or _get(setup, "ligand_forcefield") or resolved.get("small_molecule_forcefield"))


def _a_box(shape: Any) -> str:
    """The box's shape with its article ("a octahedron box")."""
    return f"{'an' if str(shape)[:1].lower() in 'aeiou' else 'a'} {shape}"


def _prepared_in(project_root: Any) -> Path | None:
    """Where the system simulated was prepared, where its records may be read."""
    from fastmdxplora.refusals import OutsideWorkspace
    from fastmdxplora.simulation.pipeline import setup_records_of

    try:
        return setup_records_of(project_root)
    except (OSError, ValueError, OutsideWorkspace):
        return None


def _in_equal_parts(sim: dict[str, Any], steps: int) -> bool:
    """Whether a restraint's steps lasted equally long. They are applied where
    the run pauses to write its state, so an equilibration of few pauses
    misses some."""
    try:
        length = int(_get(sim, "nvt_steps") or 0) + int(_get(sim, "npt_steps") or 0)
        pause = int(_get(sim, "telemetry_interval", default=1000))
    except (TypeError, ValueError):
        return False
    return steps > 1 and length >= 20 * steps * max(pause, 1)


def _minimized_said(sim: dict[str, Any]) -> str:
    """The minimization, its algorithm and where it stops."""
    tolerance = _get(sim, "minimize_tolerance_kjmol_per_nm")
    most = _get(sim, "minimize_max_iterations")
    text = "The system was energy-minimized before dynamics"
    if tolerance is None:
        return text + "."
    text += (" with OpenMM's L-BFGS minimizer, until the root mean square of the "
             f"force components fell to {float(tolerance):g} kJ/mol/nm")
    if most:
        text += (f" or for {int(most):,} iterations, whichever came first (which it was is "
                 "not recorded)")
    return text + "."


def methods_paragraphs(
    project_root: Path,
    setup: dict[str, Any],
    sim: dict[str, Any],
    *,
    system_name: str | None = None,
    versions: dict[str, str] | None = None,
    made_with: list[tuple[str, list[str]]] | None = None,
    tools_recorded: bool = True,
    extended: tuple[float, int] | None = None,
    means: dict[str, dict[str, Any]] | None = None,
    stopping: dict[str, Any] | None = None,
    written: dict[str, Any] | None = None,
    conversations: int = 0,
) -> str:
    """The methods text, as prose rather than a list of settings.

    A list of settings is what the software knows; a methods section is what a
    reader needs, and they are not the same document. The list is still
    written elsewhere in the report -- this is the part somebody pastes into a
    manuscript.

    ``extended`` is the production of a study extended in pieces and how
    many (:func:`fastmdxplora.simulation.resume.extended_production`): the
    simulation record is the first piece's, and a methods section reading
    it alone gives that piece's length for the whole study.

    ``means`` are the analyses' mean records by name (``findings.mean`` in
    each ``analysis/<name>/options.json``) and ``stopping`` the record of a
    study run until it knew (``stopping.json``); from them the Analysis
    paragraph says how each mean and error was determined, and why the
    production is as long as it is.

    ``written`` is the manifest's record of how the study was written
    (``agent``: the mode of the study and of each phase, and the AI model) and
    ``conversations`` how many of the Agent's conversations are kept with
    it; from them a paragraph discloses the use of an AI model.
    """
    from fastmdxplora.simulation.ensembles import (
        NPT,
        pressure_held,
        recorded_ensemble,
        started_from_its_checkpoint_s_velocities,
    )

    parts: list[str] = []
    versions = versions or {}
    if not sim and project_root is not None:
        # A study whose first piece was stopped before writing its record,
        # then carried on in pieces: what it ran is in its config. It said
        # "simulation did not run, or recorded nothing" of a study that ran.
        sim, unwritten_from = _unwritten_simulation(Path(project_root))
    else:
        unwritten_from = {}
    record = sim if isinstance(sim, dict) else {}
    # From the whole record, before it is flattened: the runner's own answer
    # where it gave one, and its resolver over what it recorded where not.
    production_ensemble = recorded_ensemble(sim)
    bilayer = setup.get("bilayer") if isinstance(setup.get("bilayer"), dict) else None
    barostat_kind = record.get("barostat") or _barostat_of_a_later_piece(
        record, project_root)
    setup = _flatten(setup)
    sim = _flatten(sim)

    # A study carried on, or one that kept some production, held its pressure.
    stopped_after = stopped_after_ns(record, project_root)
    held_at = pressure_held(record, production_began=production_began(
        record, extended, stopped_after))
    if held_at is not None:
        sim["pressure_bar_used"] = held_at

    # ---- system preparation -------------------------------------------
    if setup:
        source = system_name or _get(setup, "system", default="the input structure")
        # Setup records what the input was; guessing from the length of the
        # string calls any four-character filename a deposited structure, and
        # a methods section saying coordinates came from the Protein Data Bank
        # when they came off a disk is a false statement about provenance.
        recorded = setup.get("input")
        form = recorded.get("form") if isinstance(recorded, dict) else None
        if form is None:
            form = "pdb_id" if isinstance(source, str) and len(source) == 4 else None
        origin = (
            f"the Protein Data Bank entry {source}"
            if form == "pdb_id"
            else f"`{_file_named(source)}`"
        )

        # Setup now records what the structure was, and this sentence is the
        # reason it is worth recording: a methods section saying coordinates
        # came from `prepped.pdb` states a filename on somebody's laptop.
        # Where the file's own header names the entry it began as, that is
        # the checkable version of the same sentence.
        structure = (recorded or {}).get("structure") if isinstance(recorded, dict) else None
        structure = structure if isinstance(structure, dict) else {}
        entry = structure.get("entry")
        when = str(structure.get("retrieved_at") or "")[:10]

        if form == "pdb_id" and when:
            # Deposited entries are revised, so the identifier alone does not
            # say which coordinates were used.
            origin += f", retrieved {when}"
        elif form != "pdb_id" and entry:
            # Attributed to the header, not asserted: a prepared structure
            # keeps the header of the entry it began as, which is what makes
            # this useful and also what stops it being a claim of identity.
            deposited = structure.get("deposited")
            origin += (
                f", whose header identifies it as Protein Data Bank entry "
                f"{entry}"
            )
            origin += f" (deposited {deposited})" if deposited else ""

        preparation = [
            f"Starting coordinates were taken from {origin}."
        ]
        header = _header_said(project_root)
        if header:
            preparation.append(header)
        digest = structure.get("sha256")
        if digest:
            preparation.append(
                f"The file itself is recorded in the setup manifest by its "
                f"SHA-256 digest ({digest[:12]}), which identifies it "
                f"independently of the path it was read from."
            )
        mutated = _said_or("", _mutations_said, setup)
        if mutated:
            preparation.append(mutated)
        left_out = _left_out_said(project_root)
        if left_out:
            preparation.append(left_out)
        ph = _get(setup, "ph")
        fixed = _get(setup, "fixed_pdb")
        if fixed:
            # PDBFixer is skipped for a prepared structure: its hydrogens,
            # and so its protonation, are the file's.
            preparation.append(
                f"The prepared structure `{_file_named(fixed)}` was supplied and "
                "used as given, with its own hydrogens and protonation states; "
                "it was not repaired or reprotonated before solvation.")
        elif ph is not None:
            # How the states were chosen, not only that a pH was given:
            # OpenMM's fixed per-residue thresholds (Modeller.addHydrogens,
            # its hydrogens.xml), no computed pKa, which a reader should not
            # take for a calculation on the protein.
            states = _get(setup, "residue_states")
            by_hand = ""
            if isinstance(states, dict) and states:
                # As setup reads them (chain, number, insertion code).
                try:
                    from fastmdxplora.setup.pdbfix import parse_residue_states

                    read = [(f"{c}:{n}{i}", v) for (c, n, i), v
                            in parse_residue_states(states).items()]
                except Exception:  # noqa: BLE001 - said as written
                    read = [(str(k).strip(), str(v).strip().upper())
                            for k, v in states.items()]
                listed = [f"{key} ({value})" for key, value in read]
                named = (" and ".join([", ".join(listed[:-1]), listed[-1]])
                         if len(listed) > 1 else listed[0])
                by_hand = (f" The protonation state{'s' if len(listed) > 1 else ''} "
                           f"of residue{'s' if len(listed) > 1 else ''} {named} "
                           f"{'were' if len(listed) > 1 else 'was'} set by hand "
                           "(chain:residue number in the input structure).")
            repaired = _said_or(_repair_said(None, ph), _repair_said,
                                _get(setup, "_repair_built"), ph)
            kept = (" Hydrogens present in the input structure were retained "
                    "except in residues that were mutated, replaced by a "
                    "standard equivalent or set by hand, so any other residue "
                    "already carrying a proton kept it regardless of the "
                    "thresholds below; above pH 6.5, existing ring hydrogens "
                    "set each histidine's form (HID, HIE, or HIP if both were "
                    "present)."
                    if _get(setup, "_input_hydrogens") else "")
            preparation.append(
                f"{repaired}{by_hand}{kept} "
                + ("The other protein protonation states were" if by_hand or kept
                   else "Protein protonation states were")
                + " assigned from fixed per-residue thresholds rather than "
                "computed pKa values: Asp and Glu deprotonated above pH 4.4, "
                "Lys protonated at or below pH 10.0, Cys protonated at or below pH 8.5 "
                "except where disulfide-bonded (CYX), Arg always protonated and "
                "Tyr always neutral; histidines were doubly protonated (HIP) at "
                "or below pH 6.5 and neutral above it, as "
                "HIE where only an Nε2-H could donate a hydrogen bond and as HID "
                "otherwise. Uncapped chain termini were charged (NH3+, COO-)."
            )
        # Unset in the record: nothing said, as before.
        heterogens = str(_get(setup, "heterogens") or "").strip().lower()
        if _get(setup, "keep_heterogens"):
            # As setup reads it: `keep_heterogens` is the `keep` policy, the
            # record writing `heterogens: auto` beside it.
            heterogens = "keep"
        decisions = [d for d in _get(setup, "heterogen_decisions") or []
                     if isinstance(d, dict) and d.get("component")]
        supplied = bool(_get(setup, "ligand")) and not any(
            str(d.get("action", "")).lower() == "simulate"
            and "ligand" in str(d.get("reason") or "").lower() for d in decisions)
        water_kept = bool(_get(setup, "keep_water"))
        if fixed:
            # The prepared structure is used as given: whatever was decided
            # of the input's components is not what was simulated from it.
            pass
        elif heterogens == "auto" and supplied:
            # Beside a supplied ligand only ions are decided; PDBFixer removes
            # every other component, water too unless asked to keep it.
            ions = [d for d in decisions if str(d.get("action", "")).lower() == "simulate"]
            preparation.append(
                ("In addition to the supplied ligand, "
                 + _series([f"{_component_said(d)} {_coordinated_by(str(d.get('reason') or ''))}"
                            for d in ions])
                 + (" was" if len(ions) == 1 and _component_said(ions[0]).startswith("a ")
                    else " were") + " kept. All" if ions else "In addition to the supplied ligand, all")
                + " other non-standard residues"
                + (" were removed, crystallographic water retained on request."
                   if water_kept else ", crystallographic water included, were removed."))
        elif heterogens == "auto" and decisions:
            # Said from what was decided of each component: a fixed text for
            # the policy said water was removed where it was kept, never
            # named a kept ion, and said ligands were kept beside a supplied
            # one, where only ions are decided.
            preparation.append(_heterogens_said(decisions))
        elif heterogens == "auto" and "heterogen_decisions" in setup:
            # Water and ions are always decided, so an empty record is a
            # structure with nothing beside its polymer.
            preparation.append("The structure held no non-polymer components.")
        elif heterogens == "auto":
            # A record from before decisions were kept: the policy, as a
            # policy.
            preparation.append(
                "Non-standard residues were decided per component by what each "
                "is: a molecule of interest kept and prepared, solvent and "
                "crystallization additives removed, and an ion kept where the "
                "protein coordinates it.")
        elif heterogens in ("drop", "keep"):
            preparation.append(
                "All non-standard residues in the structure were "
                + ("removed" + (" other than the supplied ligand" if _get(setup, "ligand")
                                else "")
                   + (", crystallographic water retained on request" if water_kept else "")
                   if heterogens == "drop" else "retained") + ".")

        metals = _said_or("", _metal_sites_said, _get(setup, "metal_sites"))
        if metals:
            preparation.append(metals)

        resolved = setup.get("resolved_forcefield")
        resolved = resolved if isinstance(resolved, dict) else {}
        # The XML files are what was actually used; the name is FastMDXplora's label for
        # a choice, and a reader cannot look up "amber-openff".
        xmls = resolved.get("xmls")
        force_field = (
            ", ".join(str(x) for x in xmls) if xmls
            else _get(setup, "forcefield", "force_field")
        )
        water = (water_named(xmls) or resolved.get("water_name")
                 or resolved.get("water_model") or _get(setup, "water_model"))
        ligand_ff = _ligand_force_field(setup)
        # Whether a ligand was *parameterised*, not whether one could have
        # been. `ligand_name` defaults to LIG -- a naming convention for a
        # ligand if there is one -- and the small-molecule force field is a
        # property of the protein force field, present whether or not it was
        # used. Testing those two put "The ligand LIG was parameterized with
        # openff-2.2.1" into the methods section of every run, including a
        # tri-alanine in water with no ligand in it. A methods section is the
        # part of a report that gets published.
        parameterised = _get(setup, "ligand")
        ligand_name = _get(setup, "ligand_name", "ligand")

        parameterisation = []
        if force_field:
            parameterisation.append(
                f"The protein was described by the {force_field} force field"
                + (f" with the {water} water model" if water else "")
                + "."
            )
            # Which release a file is, where its name does not say: OpenMM's
            # `charmm36.xml` is an older CHARMM36 (its sources are
            # toppar_c36_aug15, its protein par_all36_prot), before CHARMM36m's
            # protein corrections, and "CHARMM36" alone reads as the current one.
            if xmls and any(str(x) == "charmm36.xml" for x in xmls):
                parameterisation.append(
                    "`charmm36.xml` is OpenMM's port of an older CHARMM36 "
                    "release (toppar_c36_aug15), without the CHARMM36m protein "
                    "parameters.")
        if parameterised and ligand_name and ligand_ff:
            several = (isinstance(ligand_name, (list, tuple))
                       and len(set(map(str, ligand_name))) > 1)
            if isinstance(ligand_name, (list, tuple)):
                # One name per component, not per copy.
                names = list(dict.fromkeys(str(n) for n in ligand_name))
                ligand_said = (" and ".join([", ".join(names[:-1]), names[-1]])
                               if len(names) > 1 else names[0])
            else:
                names = [str(ligand_name)]
                ligand_said = str(ligand_name)
            net, how = _said_or(
                ({}, ""), _ligand_charges_said, _get(setup, "ligand_poses"),
                [str(n) for n in ligand_name] if isinstance(ligand_name, (list, tuple))
                else names, _get(setup, "ligand_net_charge"))
            if several and net:
                ligand_said = _and([f"{n} (net charge {net[n.upper()]})" if n.upper() in net else n
                                    for n in names])
            parameterisation.append(
                f"The ligand{'s' if several else ''} {ligand_said} "
                f"{'were' if several else 'was'} parameterized with {ligand_ff}"
                + (f" at a net charge of {net[names[0].upper()]}"
                   if not several and names[0].upper() in net
                   else "")
                + (f", with {how}" if how else "")
                + "."
            )
            parameterisation.extend(
                _said_or([], _ligand_poses_said, _get(setup, "ligand_poses")))
            protonation = _get(setup, "_ligand_protonation")
            # Found in the structure by setup (decided "simulate"), so its
            # pKa was computed in the complex, by a version that may not have
            # recorded it; beside a supplied ligand only ions are decided.
            # Only the ligands parameterised: kept ions (coordinated by the
            # protein, decided "simulate" beside a supplied ligand too) and
            # kept water are not ligands whose pKa was computed.
            ligands = {str(n).upper() for n in (
                ligand_name if isinstance(ligand_name, (list, tuple)) else [ligand_name])}
            found = [str(d.get("component")) for d in
                     _get(setup, "heterogen_decisions", "_heterogen_decisions") or []
                     if isinstance(d, dict) and str(d.get("action", "")).lower() == "simulate"
                     and str(d.get("component", "")).upper() in ligands]
            if isinstance(protonation, list) and protonation:
                # Said from what setup recorded of each component, not from
                # the pH: a ligand file supplied as it is, or one with no
                # ionizable group, had no pKa computed.
                parameterisation.extend(_ligand_protonation_said(protonation))
            elif found:
                parameterisation.append(
                    f"The protonation of {' and '.join(dict.fromkeys(found))} was "
                    "assigned from pKa values computed with PROPKA for any "
                    "ionizable group of the ligand bound in the protein (the "
                    "values were not recorded).")
            else:
                parameterisation.append(
                    ("Their protonation was taken as given in the supplied "
                     "files; no pKa was computed for them." if several else
                     "Its protonation was taken as given in the supplied file; "
                     "no pKa was computed for it."))

        padding = _get(setup, "solvent_padding_nm")
        box = _get(setup, "box_shape")
        concentration = _get(setup, "ion_concentration_M")
        positive = _get(setup, "ion_positive", default="Na+")
        negative = _get(setup, "ion_negative", default="Cl-")
        atoms = _get(setup, "n_atoms_solvated", "solvated_atoms",
                     "n_atoms", "atom_count")

        solvation = []
        if bilayer:
            solvation.append(_bilayer_sentence(bilayer, padding, positive,
                                               negative, concentration))
        elif padding is not None:
            # What the padding measures, since the word does not say: OpenMM
            # sizes a box as the solute's bounding sphere plus the padding,
            # so it is the least distance to the nearest periodic image. A
            # reader used to padding measured to the box's wall would read
            # the box as twice as large as it was.
            resolved = setup.get("resolved") if isinstance(setup.get("resolved"), dict) else {}
            grown = resolved.get("solvent_padding_nm")
            was_grown = isinstance(grown, (int, float)) and grown != padding
            used = grown if was_grown else padding
            solvation.append(
                f"The complex was solvated in {_a_box(box or 'cubic')} box sized to "
                f"leave at least {_nm(used)} between the solute and its nearest "
                f"periodic image"
                + (f" (grown from the {_nm(padding)} asked for, so that the box "
                   f"is at least twice the cutoff across)" if was_grown else "")
                + (f", with {positive}/{negative} ions at {concentration} M"
                   if concentration is not None else "")
                + "."
            )
        if (bilayer or padding is not None) and _get(setup, "neutralize") is False:
            solvation.append("No ions were added to neutralize the solute's "
                             "net charge (`neutralize: false`).")
        if atoms:
            ions = _said_or("", ions_said, _prepared_in(project_root), positive, negative)
            solvation.append(f"The solvated system contained {int(atoms):,} atoms"
                             + (f", {ions} among them." if ions else "."))
        # Read from what the phase used: `random_seed` here is the setting,
        # and it is absent where a seed was drawn.
        seed = _get(setup, "_random_seed")
        if seed is not None:
            # The one thing a reader needs to repeat the preparation rather
            # than make an equivalent one: hydrogens and ions are placed at
            # random, and so is a bilayer's packing. A bilayer prepared
            # before its packing was seeded records no packing seed.
            packed = bilayer.get("packing_seed") if bilayer else None
            if bilayer and packed is not None:
                solvation.append(
                    f"Hydrogens, ions and the bilayer's packing were placed with "
                    f"random seed {int(seed)} (`setup.random_seed`; the packing "
                    f"with seed {int(packed)} taken from it), which reproduces "
                    "the solvated system.")
            else:
                solvation.append(
                    f"Hydrogens and ions were placed with random seed {int(seed)} "
                    "(`setup.random_seed`)"
                    + (", which reproduces the solvated system except the bilayer's "
                       "packing" if bilayer else ", which reproduces the solvated system")
                    + ".")

        method = _get(setup, "nonbonded_method", default="PME")
        cutoff = _get(setup, "nonbonded_cutoff_nm")
        constraints = _get(setup, "constraints")
        rigid = _get(setup, "rigid_water")
        interactions = []
        if cutoff is not None:
            interactions.append(
                f"Long-range electrostatics were treated with {method} and a "
                f"real-space cutoff of {_nm(cutoff)}."
            )
            # The Lennard-Jones treatment, which is what differs between a
            # CHARMM36 run (switched from 1.0 nm, no tail correction) and an
            # AMBER one (truncated, with it), and was not said at all.
            switching = _get(setup, "use_switching_function")
            switch_at = _get(setup, "switch_distance_nm")
            # The tail correction is applied under periodic boundaries alone,
            # and with no cutoff there is nothing to switch or correct.
            periodic = str(method) in ("CutoffPeriodic", "PME", "Ewald")
            tail = _get(setup, "dispersion_correction") if periodic else None
            if str(method) != "NoCutoff" and (switching is not None or tail is not None):
                lj = f"Lennard-Jones interactions were cut off at {_nm(cutoff)}"
                if switching is True and switch_at is not None:
                    lj += f", switched from {_nm(switch_at)} (OpenMM's potential switch)"
                elif switching is True:
                    lj += ", with a switching function"
                elif switching is False:
                    lj += " with no switching function"
                if tail is True:
                    lj += ", with the isotropic long-range dispersion correction"
                elif tail is False:
                    lj += ", with no long-range dispersion correction"
                interactions.append(lj + ".")
        if constraints:
            interactions.append(
                f"Bonds were constrained with `{constraints}`"
                + (", and water was held rigid" if rigid else "")
                + "."
            )
        # What lets a run take 4 fs steps, and changes its kinetics: without
        # it the protocol read as an unstable one and could not be repeated.
        heavy = _get(setup, "hydrogen_mass_amu")
        if heavy is not None:
            interactions.append(
                f"Hydrogen masses were repartitioned to {float(heavy):g} amu, the "
                "mass added to each taken from the heavy atom it is bonded to"
                + (", except in rigid water." if rigid else "."))

        block = " ".join(preparation + parameterisation + solvation + interactions)
        parts.append("**System preparation.** " + block)

    # ---- simulation protocol ------------------------------------------
    if stopped_after == 0:
        # Its settings read as what was done, and it did none of it to an end.
        parts.append("**Simulation protocol.** The simulation stopped before its end and "
                     "kept no production, so no protocol is given as run. What it was "
                     "asked for is in `resolved_config.yml`.")
    elif sim:
        timestep = _get(sim, "timestep_fs")
        integrator = _get(sim, "integrator")
        # A Verlet run has no thermostat, so it had neither a temperature it
        # was held at nor a friction; a record from before such runs were
        # refused is described as what it was.
        # So is one at a friction of 0, which holds none either.
        from fastmdxplora.simulation.ensembles import (
            WITHOUT_A_THERMOSTAT,
            holds_no_temperature,
        )

        unthermostatted = holds_no_temperature(
            integrator, _get(sim, "friction_per_ps"))
        undamped = (unthermostatted
                    and str(integrator).lower() not in WITHOUT_A_THERMOSTAT)
        integrator = _INTEGRATOR_NAMES.get(str(integrator).lower(), integrator)
        temperature = _get(sim, "temperature_K")
        friction = None if unthermostatted else _get(sim, "friction_per_ps")
        # What ran, then what was asked for. Unset means one bar, and the
        # runner is the only place that knew.
        pressure = _get(sim, "pressure_bar_used", "pressure_bar")
        barostat_every = _get(sim, "barostat_frequency")
        npt = _get(sim, "npt_steps")
        production = _get(sim, "production_steps")
        interval = _get(sim, "trajectory_interval_steps")
        # What ran, not what was asked for: "auto" is a request, and a
        # methods section saying a run used the auto platform says nothing.
        platform = _get(sim, "platform_used")
        if platform in (None, "auto"):
            platform = _get(sim, "platform")
            if platform == "auto":
                platform = None
        # Precision is a setting of the GPU platforms only (the runner sets it
        # there and nowhere else), so a run on the CPU is not said to have used
        # the precision it asked for.
        from fastmdxplora.simulation.runner import PRECISION_PLATFORMS

        precision = _get(sim, "precision") if platform in PRECISION_PLATFORMS else None
        seed = _get(sim, "random_seed")

        protocol = []
        started_from = _started_from(record)
        if started_from is not None:
            # A study started from another study's checkpoint, named by its
            # folder alone: a private path is not a methods section's. A
            # checkpoint written before production is minimised and
            # equilibrated from, so production continued only where
            # nothing ran before it.
            if _get(sim, "minimize", default=True) is False and _equilibrated_for_none(record):
                protocol.append(f"Production continued from the checkpoint of {started_from}; "
                                "no minimisation or equilibration was run.")
            else:
                protocol.append(f"The run started from the checkpoint of {started_from}.")
        if _get(sim, "minimize", default=True):
            protocol.append(_said_or("The system was energy-minimized before dynamics.",
                                     _minimized_said, sim))
            if temperature is not None and not holds_no_temperature(
                    _get(sim, "integrator"), _get(sim, "friction_per_ps")):
                protocol.append(f"Velocities were then assigned at random for {temperature} K.")

        # What was held while the solvent equilibrated. A restrained equilibration
        # is part of a protocol, and a reader cannot repeat one that held the
        # protein at a thousand kilojoules and released it in four steps
        # unless the paragraph says so.
        held = _get(sim, "restrain")
        each = _get(sim, "restraints_resolved")
        if held:
            release = _get(sim, "restraint_release") or [1000.0, 500.0, 100.0, 0.0]
            steps = ", ".join(f"{float(k):g}" for k in release)
            kept = _get(sim, "restrain_production", default=False)
            parts_of_it = (f", each for one of {len(release)} equal parts of the equilibration"
                           if _in_equal_parts(sim, len(release)) else
                           ", each applied where the run paused, so that in an equilibration this "
                           "short some may have been missed" if each else "")
            if isinstance(each, list) and each:
                # What each held, toward what and how firmly, in the form the
                # energy was written in: another program's k for the same
                # spring is often twice this one.
                protocol.append(
                    "Restraints were applied as E = k x² (no factor of one "
                    "half; a torsion as 2k(1 − cos x)): "
                    + "; ".join(_restraint_phrase(r) for r in each) + "."
                    + ("" if kept else
                       f" During equilibration each was stepped down in the "
                       f"proportions of {steps} kJ/mol/nm²{parts_of_it}.")
                )
            elif isinstance(held, str):
                protocol.append(
                    f"Atoms matching `{held}` were restrained to "
                    f"their starting positions during equilibration (E = k d², "
                    f"no factor of one half), with the force constant stepped "
                    f"through {steps} kJ/mol/nm² as equilibration proceeded."
                )
            else:
                protocol.append(
                    "Restraints were applied during equilibration, stepped "
                    f"through {steps} kJ/mol/nm²; the record does not say "
                    "what each held.")
            if kept:
                protocol.append(
                    "**The restraints were retained during production**, so "
                    "the trajectory is biased: flexibility analyses run "
                    "on it describe the restraint as well as the "
                    "system."
                )
            else:
                protocol.append(
                    "They were released before production, which ran "
                    "unrestrained."
                )
        # A biased production run, and what can be recovered from it.
        #
        # The restraint case above says this well and the three enhanced
        # sampling methods said nothing at all -- the cases where biasing is
        # the entire point of the run. Ten analyses of the trajectory were
        # reported beside the free energy with no distinction between them,
        # and a reader would take a mean RMSD over a metadynamics run as a
        # measurement of the system.
        #
        # The three are not alike, and one caveat covering all of them would
        # be wrong about two. Metadynamics deposits a known bias on a known
        # coordinate, so the unbiased ensemble is recoverable by weighting
        # each frame by exp(V/RT). An umbrella window is a separate biased
        # simulation whose analyses describe a peptide held where it was put;
        # what combines them is the free energy, not an average over windows.
        # A steered pull is not an equilibrium ensemble at all, so no
        # weighting exists.
        for block, paragraph in (
            ("metadynamics",
             "Production was biased by metadynamics, so the trajectory is not "
             "a Boltzmann ensemble: the bias pushes the system out of the "
             "states it fills, so once it has built up a deep state is visited "
             "less often than at equilibrium, and barriers and shallow states "
             "more. The free energy surface accounts for this. Trajectory "
             "analyses reported alongside it do not unless they say they "
             "were reweighted, and the weights are recoverable from the "
             "deposited bias."),
            ("umbrella",
             "This run is one window of an umbrella study, held at its own "
             "position on the coordinate by a harmonic restraint. Its "
             "trajectory analyses describe a system held there and do not "
             "describe the unrestrained system; they are also not "
             "comparable between windows, which differ because the "
             "restraints differ. What combines the windows is the potential "
             "of mean force, computed from their overlapping distributions "
             "-- not an average of any quantity across them."),
            ("steered",
             "Production was a steered pull, which is not an equilibrium "
             "ensemble: a moving restraint pulled the system along the "
             "coordinate rather than letting it sample it. Trajectory analyses describe the pulling, "
             "and no reweighting recovers an equilibrium average from a "
             "single non-equilibrium trajectory. The work is reported as a "
             "pathway rather than a free energy for the same reason."),
        ):
            if _get(sim, block) and production != 0:
                protocol.append(paragraph)
        from fastmdxplora.simulation.runner import VARIABLE_STEP_INTEGRATORS

        if production != 0:
            protocol += _said_or(
                ["What biased production is in `simulation/plumed.dat`, the PLUMED input that ran."],
                _bias_said, project_root, sim,
                # Steps times it are not a time where the integrator chose its own.
                None if str(_get(sim, "integrator")).lower() in VARIABLE_STEP_INTEGRATORS
                else timestep, versions.get("PLUMED"),
                stopped_after if stopped_after is not None else record.get("duration_ns_actual"))

        # A variable-step integrator chose its own step, so a stage's steps
        # times the timestep is not its length: the stages are said in steps,
        # and production at the run's own clock. Said as 4 ps where its clock
        # read 3.28 ps, the methods disagreed with the run by a fifth.
        own_step = str(_get(sim, "integrator")).lower() in VARIABLE_STEP_INTEGRATORS

        def length_of(steps: Any) -> str:
            if own_step:
                try:
                    return f"{int(steps):,} steps"
                except (TypeError, ValueError):
                    return "not recorded"
            return _steps_to_ns(steps, timestep)

        # Each stage's length as `recorded_stage_lengths` reads it, so the
        # paragraph and the reader are one derivation: a record without its
        # plan left the equilibration out of the paragraph, unsaid.
        from fastmdxplora.simulation.lengths import stage_lengths

        # The flattened view as the settings, so a caller handing the
        # settings without their `parameters` block is read the same.
        lengths = stage_lengths({"parameters": sim,
                                 "resolved": record.get("resolved") or {}})
        if npt is None:
            npt = lengths["npt"]["steps"]

        def stage_said(stage: str) -> tuple[float, str] | None:
            entry = lengths[stage]
            if own_step:
                steps = entry["steps"] if entry["steps"] is not None else _get(
                    sim, f"{stage}_steps")
                return None if steps is None else (steps, length_of(steps))
            return None if entry["ns"] is None else (entry["ns"], _ns_said(entry["ns"]))

        stages, unrecorded = [], []
        for stage, name in (("nvt", "NVT"), ("npt", "NPT")):
            said_stage = stage_said(stage)
            if said_stage is None:
                unrecorded.append(name)
            elif said_stage[0]:
                stages.append(f"{said_stage[1]} in the {name} ensemble")
        if stages:
            protocol.append("Equilibration comprised " + " followed by ".join(stages) + ".")
        if unrecorded:
            from fastmdxplora.simulation.lengths import NOT_READ

            unread = all(unwritten_from.get(name.lower()) == NOT_READ for name in unrecorded)
            protocol.append(
                f"The {'lengths' if len(unrecorded) > 1 else 'length'} of the "
                f"{' and '.join(unrecorded)} equilibration "
                + ("stages are" if len(unrecorded) > 1 else "stage is")
                + (" not read, the first piece's live status and log being linked out of "
                   "the study." if unread else " not recorded."))
        production_said = stage_said("production")
        if own_step and lengths["production"]["steps"] is not None:
            production = lengths["production"]["steps"]
        elif production is None and production_said is not None:
            production = lengths["production"]["steps"]
        # By the run's own clock, each piece's summed for a study carried on
        # in pieces: steps times the timestep said 6 ps of an extended run
        # whose pieces' clocks read 3.28 and 1.67. Read whether or not the
        # steps are, as `recorded_stage_lengths` reads it.
        from fastmdxplora.simulation.lengths import last_piece_stopped, production_clock

        clock = production_clock(project_root) if own_step else None
        if own_step and (production or clock["ps"] is not None or clock["pieces"] > 1):
            pieces = clock["pieces"]
            in_pieces = (", each piece continuing from the checkpoint of the one before"
                         if pieces > 1 else "")
            stopped = (("; the last piece to its last checkpoint" if pieces > 1
                        else "; to its last checkpoint") if clock["stopped"] else "")
            if clock["ps"] is not None:
                detail = (f", summed over {pieces} pieces" if pieces > 1
                          else f", {length_of(production)}"
                          if production and not clock["stopped"] else "")
                sentence = (f"Production dynamics were run for {_ps_said(clock['ps'])} "
                            f"(the length by the integrator's own clock{detail}{stopped}) "
                            f"in the {production_ensemble.upper()} ensemble{in_pieces}.")
            elif pieces > 1:
                sentence = (f"Production ran in the {production_ensemble.upper()} ensemble"
                            f", in {pieces} pieces each continuing from the checkpoint of "
                            "the one before; its length in time is "
                            + ("not read, a piece's records being linked out of the study."
                               if clock["source"] == "not read" else "not recorded."))
            else:
                sentence = (f"Production dynamics were run for {length_of(production)} "
                            "(its length in time not recorded) in the "
                            f"{production_ensemble.upper()} ensemble.")
            # Said only where a stage was given in steps.
            protocol.append(sentence + (" The integrator chose its own step, so the "
                                        "equilibration is given in steps." if stages else ""))
        elif extended and production != 0:
            # Summed over the pieces, whatever the first piece's record
            # holds: a study read from its pieces may have no plan at all.
            total, pieces = extended
            length = length_of_ns(total)
            protocol.append(
                f"Production dynamics were run for {length} in the "
                f"{production_ensemble.upper()} ensemble, in {pieces} pieces, "
                "each continuing from the checkpoint of the one before"
                + (", the last to its last checkpoint" if last_piece_stopped(project_root)
                   else "") + "."
            )
        elif stopped_after is not None:
            planned = (production_said[1] if production_said
                       else _steps_to_ns(production, timestep))
            in_ensemble = f"in the {production_ensemble.upper()} ensemble"
            protocol.append(
                f"How long production ran {in_ensemble} is not known, a record of the "
                "study not being read."
                if math.isnan(stopped_after) else
                f"Production dynamics were stopped before their end: "
                f"{length_of_ns(stopped_after)} of the {planned} planned {in_ensemble} "
                "was run, to the last checkpoint.")
        elif production or (production is None and production_said and production_said[0]):
            protocol.append(
                f"Production dynamics were run for "
                f"{production_said[1] if production_said else _steps_to_ns(production, timestep)}"
                f" in the {production_ensemble.upper()} ensemble."
            )
        elif production == 0 or (production_said and production_said[0] == 0):
            protocol.append("No production was run: the study equilibrated only.")
        else:
            protocol.append("The length of production is not recorded.")
        if integrator and timestep:
            protocol.append(
                f"Equations of motion were integrated with the {integrator} "
                + ("integrator" if own_step else f"integrator and a {timestep} fs timestep")
                # Each clause only where the value is there. A methods
                # section reading "a friction coefficient of None" is worse
                # than one that omits it: the reader cannot tell whether the
                # run had no friction or the software lost the number.
                + (", at a friction coefficient of 0 ps⁻¹ and so with no thermostat"
                   if undamped else ", with no thermostat" if unthermostatted
                   else f", at {temperature} K" if temperature is not None else "")
                + (f" with a friction coefficient of {friction} ps⁻¹"
                   if friction is not None else "")
                + "."
            )
            if unthermostatted:
                # The ensembles named above are what the stages were called,
                # not what they sampled.
                protocol.append(
                    "With no thermostat, no stage was held at a temperature: "
                    "those named NVT ran at constant energy, and where a "
                    "barostat acted (those named NPT) it did so over "
                    "unthermostatted dynamics, which sample no defined "
                    "ensemble."
                )
        # The runner records a pressure whatever the ensemble, and a barostat
        # acts only where there is one: through production at constant
        # pressure, or through the NPT stage before constant-volume
        # production. Stated without saying which, it reads as production's.
        barostat = (f", with the barostat applied every {barostat_every} steps"
                    if barostat_every else "")
        if barostat_kind == "membrane":
            # A bilayer's area and thickness move separately; an isotropic
            # barostat would couple them and squeeze it.
            barostat += (" (a membrane barostat: x and y coupled, z "
                         "independent, zero surface tension)")
        if pressure is not None and production_ensemble == NPT and production != 0:
            protocol.append(f"Pressure was maintained at {pressure} bar{barostat}.")
        elif pressure is not None and npt:
            protocol.append(
                f"Pressure was maintained at {pressure} bar during NPT "
                f"equilibration{barostat}.")
            if production and production_ensemble != NPT:
                # Which volume constant-volume production held: the box as
                # the NPT stage left it, not an average over that stage.
                protocol.append(
                    "Production at constant volume kept the box the NPT stage "
                    "ended with (its final instantaneous dimensions, not an "
                    "average over the stage).")
        if interval and timestep and production != 0:
            protocol.append(
                f"Coordinates were written every "
                f"{length_of(interval)}."
            )
        platforms = record.get("platforms")
        if isinstance(platforms, dict) and platforms:
            # Each piece chose its own: one platform said of the study would
            # be one piece's hardware, and a segment's is never said as the
            # first piece's.
            from fastmdxplora.simulation.lengths import NOT_READ

            protocol.append(_platforms_said(
                platforms, unread=record.get("first_piece_platform") == NOT_READ))
        elif platform:
            protocol.append(
                f"Simulations used OpenMM on the {platform} platform"
                + (f" in {precision} precision" if precision else "")
                + "."
            )
        # A seed is what makes a run repeatable, and its absence is what makes
        # one irreproducible -- so either is worth stating.
        protocol.append(
            (f"The random seed was {seed}"
             + (", drawn by the run because the study asked for 0, which "
                "OpenMM reads as a request to choose a seed rather than as "
                "one"
                if _get(sim, "_random_seed_drawn_for_zero") else "")
             + "."
             if seed is not None
             else "No random seed was fixed; the starting velocities are the "
                  "checkpoint's." if started_from_its_checkpoint_s_velocities(record)
             else "No random seed was fixed, so velocities differ between "
                  "runs.")
        )
        volume_seed = _get(sim, "barostat_seed")
        if volume_seed is not None:
            protocol.append(
                f"The barostat's volume moves had a seed of their own, {volume_seed}"
                + (", chosen by the run" if seed is None
                   else ", worked out from the random seed and "
                        "the checkpoint the run started from"
                   if started_from is not None
                   else ", worked out from the random seed")
                + ("; each later piece had another."
                   if extended and extended[1] > 1 and production_ensemble == NPT
                   else "."))
        parts.append("**Simulation protocol.** " + " ".join(protocol))

    # ---- analysis -----------------------------------------------------
    from fastmdxplora.report.reweighted import biased_by

    analysis = _analysis_paragraph(means or {}, stopping,
                                   biased=project_root is not None
                                   and biased_by(project_root) in ("metadynamics", "steered"),
                                   axes=_campaign_axes(project_root, means or {}, stopping))
    frames = _said_or("", _frames_said, project_root, record, extended)
    defined = definitions_said(project_root)
    if frames or defined or analysis:
        parts.append("**Analysis.** " + " ".join(filter(None, [frames, defined, analysis])))

    # ---- an AI model ---------------------------------------------------
    label, disclosed = _model_paragraph(written, conversations)
    if disclosed:
        parts.append(f"**{label}.** " + disclosed)

    # ---- software -----------------------------------------------------
    if versions or made_with is not None:
        # FastMDXplora did the work -- setup, simulation and analysis -- and
        # the libraries it calls are the record of what it stood on. The
        # two are not the same kind of thing and were listed as one.
        ours = versions.get("FastMDXplora")
        tools = {k: v for k, v in versions.items() if k != "FastMDXplora"}
        if made_with is not None:
            parts.append("**Software.** " + _made_with_sentence(made_with))
        elif ours:
            parts.append(
                "**Software.** System setup, simulation and analysis were "
                f"performed with FastMDXplora {ours}."
            )
        if tools:
            named = ", ".join(f"{name} {version}" for name, version in
                              sorted(tools.items(), key=lambda kv: kv[0].lower()))
            sentence = f"**Tools.** FastMDXplora uses {named}."
            if not tools_recorded:
                sentence += (
                    " The run did not record its libraries, so these are the "
                    "versions installed where this report was written.")
            parts.append(sentence)

    if sim and stopped_after != 0:
        used = _get(setup, "resolved_forcefield")
        used = used if isinstance(used, dict) else {}
        cited = references_said(used.get("xmls"), _ligand_force_field(setup)
                                if _get(setup, "ligand") else None,
                                _get(setup, "nonbonded_method"), _get(sim, "integrator"),
                                versions if tools_recorded else {})
        if cited:
            parts.append(cited)

    gaps = missing_from_methods(setup, sim)
    if stopped_after == 0:
        # No protocol is given as run, so no part of one is missing.
        gaps = [gap for gap in gaps
                if gap != "integrator" and not gap.startswith("pressure")]
    if not sim and _stopped_before_its_record(project_root):
        # It ran, and stopped before writing what it ran: not "did not run".
        gaps = [("simulation protocol (the simulation stopped before writing its "
                 "record, and has not been carried on)") if gap.startswith(
                     "simulation protocol") else gap for gap in gaps]
    if gaps:
        parts.append(
            "**Not recorded.** This run does not supply "
            + "; ".join(gaps)
            + ". A methods section stating a default nobody chose is worse "
            "than one with a visible gap, so these are left for you to fill "
            "in or to note as unrecorded."
        )

    return "\n\n".join(parts)


def _listed(names: list[str]) -> str:
    names = [f"`{name}`" for name in names]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _estimator_sentences(means: dict[str, dict[str, Any]]) -> list[str]:
    """How the means and their errors were determined.

    Said from the records rather than from the release writing the report:
    a record carrying its degrees of freedom was written by the estimator
    described here, and one without them by an earlier one, whose details
    differ. The constants are read from the module that applies them, so
    this cannot describe a threshold the estimator no longer uses.
    """
    from fastmdxplora.statistics import (EQUILIBRATION_TOLERANCE,
                                         ARRIVED_WITHIN, MINIMUM_EFFECTIVE_SAMPLES, RESOLVED_SAMPLES,
                                         UNCORRELATED_INEFFICIENCY, WHOLE_RUN_UNLESS_GAIN,
                                         WITHIN_ONE_RUN)

    names = sorted(means)
    said = ((f"Each per-frame quantity ({_listed(names)})" if len(names) > 1
             else f"The per-frame quantity {_listed(names)}")
            + " was averaged over the frames after an equilibration period detected "
            "automatically")
    if not all("degrees_of_freedom" in record for record in means.values()):
        # The sentence on what such an error is holds for these too: it is
        # about reading an error from one run, not about which release read it.
        return [said + " (Chodera, J. Chem. Theory Comput. 2016, 12, 1799), with a "
                "standard error from the statistical inefficiency of the frames kept. "
                "These means were recorded by an earlier release than the estimator "
                "the current documentation describes, whose details differ; analysing "
                "the study again records them by the current one.",
                WITHIN_ONE_RUN]
    gain = {2.0: "doubled", 3.0: "tripled"}.get(
        float(WHOLE_RUN_UNLESS_GAIN), f"multiplied by {WHOLE_RUN_UNLESS_GAIN:g}")
    return [
        said + ", as the latest start that keeps at least "
        f"{100 * (1 - EQUILIBRATION_TOLERANCE):g}% of the most statistically independent "
        "samples any start keeps (after Chodera, J. Chem. Theory Comput. 2016, 12, "
        "1799).",
        "Standard errors account for the correlation between frames through the "
        "statistical inefficiency, the number of frames per independent sample, "
        "estimated from the autocorrelation function summed over Geyer's initial "
        "positive sequence (Stat. Sci. 1992, 7, 473) and corrected for the bias of an "
        "autocorrelation taken about the sample mean.",
        "Where frames were discarded, the error is that of the whole run scaled to "
        f"the frames kept, unless the discard at least {gain} the independent samples.",
        "An error is given only where the frames averaged hold at least "
        f"{MINIMUM_EFFECTIVE_SAMPLES:g} independent samples and span at least "
        f"{RESOLVED_SAMPLES:g} times their own statistical inefficiency.",
        "Frames whose statistical inefficiency, before the correction for the "
        f"sample mean, is under {UNCORRELATED_INEFFICIENCY:g} are exempt from the "
        "second condition; their error is still computed with the corrected "
        "inefficiency.",
        "Nor is one given where the last quarter of the frames discarded lies more than "
        f"{ARRIVED_WITHIN:g} times the error of that difference from the mean: the run was "
        "then somewhere else until just before the frames averaged.",
        WITHIN_ONE_RUN,
    ]


def _discard_sentence(means: dict[str, dict[str, Any]]) -> str:
    """How much was discarded, over what."""
    def whole(value: Any) -> int | None:
        return int(value) if isinstance(value, int) and not isinstance(value, bool) else None

    discards = [whole(r.get("discard")) for r in means.values()]
    frames = {whole(r.get("n_frames")) for r in means.values()}
    if None in discards or len(frames) != 1 or None in frames:
        return ""
    n = frames.pop()
    low, high = min(discards), max(discards)
    if high == 0:
        return f"No equilibration period was detected in the {n:,} frames analysed."
    if low == high:
        return (f"The first {low:,} of the {n:,} frames analysed were discarded as "
                "equilibration" + (" in each." if len(discards) > 1 else "."))
    return (f"The equilibration periods discarded ran from {low:,} to {high:,} of the "
            f"{n:,} frames analysed.")


def _stopping_sentences(stopping: dict[str, Any], units: dict[str, str]) -> list[str]:
    """Why the production is as long as it is, for a study run until it knew."""
    from fastmdxplora.simulation.sampling_ask import length_said
    from fastmdxplora.simulation.stopping import (AGREE_WITHIN, JUDGED_ALONE, ONE_ERROR,
                                                  StopTarget, round_decided, study_ended)

    rounds = [r for r in stopping.get("rounds") or [] if isinstance(r, dict)]
    try:
        targets = [StopTarget(**t) for t in stopping.get("targets") or []]
    except TypeError:
        return []
    if not targets or not rounds:
        return []
    runs = stopping.get("runs") or []
    replicas = len(runs) > 1
    ceiling = stopping.get("max_duration_ns")
    asked = "; ".join(t.said(units.get(t.analysis, "")) for t in targets)
    said = [
        "The production length was not fixed in advance. The study ran in rounds, each "
        "extended by what its analyses said was still needed, until "
        + asked + (" was" if len(targets) == 1 else " were") + " determined"
        + (f" in {len(runs)} replicas that agree within their errors" if replicas else "")
        + (f", with at most {length_said(ceiling)} of production" + (" per run" if replicas else "")
           if isinstance(ceiling, (int, float)) and not isinstance(ceiling, bool) else "")
        + ".",
        "Each error was judged widened by Student's t at its own degrees of freedom, so "
        "that it holds the true mean as often as one standard error of a normal mean "
        f"does ({100 * (2 * ONE_ERROR - 1):.1f}% of the time)"
        + ("; the replicas were pooled weighted by their errors, judged on the larger "
           "of their combined error and the spread of their means, and only once those "
           "means agreed within their errors (Cochran's Q over its degrees of freedom "
           f"at most {AGREE_WITHIN:g})." if replicas else
           f"; a single run's error was accepted only once it rested on "
           f"{JUDGED_ALONE:g} independent samples, and one run cannot show a state it "
           "never left."),
    ]
    last = rounds[-1]
    produced = last.get("production_ns")
    at = (f", at {length_said(produced)} of production" + (" per run" if replicas else "")
          if isinstance(produced, (int, float)) and not isinstance(produced, bool) else "")
    from fastmdxplora.simulation.stopping import rounds_judged

    # Rounds the rule judged: a catch-up is part of the round it carries on.
    judged = rounds_judged(rounds)
    count = f"{judged} round" + ("s" if judged != 1 else "")
    outcome = stopping.get("outcome")
    # What stopped it, as the report's table and the Timeline say it.
    decided = round_decided(last, last=True, record=stopping)
    were = "the runs were" if replicas else "the run was"
    more = last.get("more_ns")
    ended = study_ended(stopping)
    if ended:
        # Resumed after its rounds and ended before its rule was applied
        # again: the study's sentence, and the last round said as its own.
        said.append(f"It ran {count}{at}; " + _last_round_said(decided, were, more, replicas)
                    + ". Resumed, it was " + (
                        "stopped when asked (Ctrl+C or a signal), before its rule was applied "
                        "again." if ended == "asked" else
                        "not judged again: " + _not_applied_why(stopping) + "."))
        return said
    said.append({
        "met": f"It stopped after {count}{at}, with each determined as asked.",
        "ceiling": f"It stopped at the ceiling after {count}{at}, before each was "
                   "determined as asked.",
        "stopped": f"It stopped after {count}{at}" + {
            "no mean": ", because " + decided["said"].removeprefix("stopped: ") + ".",
            "asked": f", when it was asked to stop (Ctrl+C or a signal) while {were} "
                     "extended.",
            "error": ", when an error stopped the extension of "
                     + ("the runs." if replicas else "the run."),
        }.get(decided["stopped_by"], "; what stopped it is not recorded."),
    }.get(outcome, (
        f"Its record does not say it finished: after {count}{at}, the last round asked "
        f"for {length_said(more)} more" + (" per run" if replicas else "") + "."
        if decided["going"] and isinstance(more, (int, float)) else
        f"Its record does not say it finished, after {count}{at}.")))
    return said


def _last_round_said(decided: dict[str, Any], were: str, more: Any, replicas: bool) -> str:
    """A study's last round as its methods say it, from `round_decided`."""
    from fastmdxplora.simulation.sampling_ask import length_said

    if decided["stopped_by"] == "no mean":
        return "the last stopped because " + decided["said"].removeprefix("stopped: ")
    if decided["stopped_by"] == "asked":
        return f"the last was stopped when asked (Ctrl+C or a signal) while {were} extended"
    if decided["stopped_by"] == "error":
        return f"the last was stopped by an error while {were} extended"
    if decided["stopped_by"] == "not recorded":
        return "what stopped the last is not recorded"
    if decided["said"].startswith("extending") and isinstance(more, (int, float)):
        return (f"the last asked for {length_said(more)} more" + (" per run" if replicas else "")
                + ", and the record does not say that finished")
    if decided["said"].startswith("determined"):
        return "the last found each determined as asked"
    if decided["said"].startswith("stopped at the ceiling"):
        return "the last reached the ceiling before each was determined as asked"
    return "the last " + decided["said"]


def _not_applied_why(stopping: dict[str, Any]) -> str:
    """Why `batch.explorer` did not apply a study's rule, from its record."""
    why = str(stopping.get("said") or "").removeprefix("Not applied: ").rstrip(".")
    return why or "why is not recorded"


def _campaign_axes(project_root: Path, means: dict[str, dict[str, Any]],
                   stopping: dict[str, Any] | None) -> set[str] | None:
    """The axes the campaign a run belongs to (`runs/<id>` under it) swept
    its runs over, from its batch manifest, read through `record_access` so
    a read held to the study (`server._confined`) admits it only where it
    is; None where it was not read or the study is no campaign's run.

    Read only where they are said: a mean whose start is shared with its
    replicas (`stopping.share_the_start`). And only where the campaign's
    record of its rule was read for this run (``stopping``, naming it),
    which the report reads only where its ``may_read`` admits the campaign's
    folder (`document._stopping_record_of`): nothing more of a campaign is
    read than the rule that shared the start."""
    import json

    from fastmdxplora import record_access

    root = Path(project_root).absolute()
    if root.parent.name != "runs":
        return None
    if not any(isinstance(record, dict)
               and isinstance(record.get("start_shared_with_replicas"), int)
               for record in means.values()):
        return None
    named = stopping.get("runs") if isinstance(stopping, dict) else None
    if not isinstance(named, list) or root.name not in named:
        return None
    try:
        manifest = json.loads(record_access.read_text(root.parent.parent / "batch_manifest.json",
                                                      encoding="utf-8"))
    except (OSError, ValueError):
        return None
    sweep = manifest.get("sweep") if isinstance(manifest, dict) else None
    return {str(axis) for axis in sweep} if isinstance(sweep, dict) else None


def _shared_start_said(shared: list[int], what: str, axes: set[str] | None) -> str:
    """How a replica's averaging began from the start its replicas share
    (`stopping.share_the_start`), its replicas said as they differ
    (`batch.aggregate.how_replicas_differ`): from one structure by seed,
    where the relaxation they share shows through less noise on their
    average; or from different models of an ensemble, which share no one
    relaxation; neither where the campaign's sweep was not read."""
    from fastmdxplora.batch.aggregate import SEED_AXES, how_replicas_differ

    frames = " or ".join(f"{frame:,}" for frame in shared)
    by_seed = axes is not None and bool(axes) and axes <= SEED_AXES and "setup.model" not in axes
    if by_seed:
        return ("As one of a set of replicas started from one structure, "
                f"{how_replicas_differ(axes, as_participle=True)}, {what} averaged from no "
                f"earlier than frame {frames}, the start detected on the replicas' "
                "frame-by-frame average, where the relaxation they share shows through less "
                "noise than in one run.")
    differ = f" {how_replicas_differ(axes)}" if axes and "setup.model" in axes else ""
    return (f"As one of a set of replicas{differ}, {what} averaged from no earlier than frame "
            f"{frames}, the start detected on the replicas' frame-by-frame average: each run "
            "kept the later of that start and the one detected on its own.")


def _analysis_paragraph(means: dict[str, dict[str, Any]],
                        stopping: dict[str, Any] | None, *,
                        axes: set[str] | None = None, biased: bool = False) -> str:
    """How each mean and its error were determined, and, for a study run
    until it knew, why it ran as long as it did. Empty where nothing
    recorded a mean and the study ran to a fixed length. ``axes`` are
    those the run's campaign swept (`_campaign_axes`), which say how its
    replicas differ."""
    means = {name: record for name, record in means.items()
             if isinstance(record, dict) and record.get("mean") is not None}
    said: list[str] = []
    if means:
        said += _estimator_sentences(means)
        discard = _discard_sentence(means)
        if discard:
            said.append(discard)
        # Not a quantity that never changed: every frame of it is averaged,
        # from the first, whatever start its record names.
        later = {name: record["start_shared_with_replicas"] for name, record in means.items()
                 if isinstance(record.get("start_shared_with_replicas"), int)
                 and record.get("withheld_code") != "analysis.sampling.no_variance"}
        if later:
            what = ("it was" if len(means) == 1 else "each quantity was"
                    if len(later) == len(means) else
                    _listed(sorted(later)) + (" was" if len(later) == 1 else " were each"))
            said.append(_shared_start_said(sorted(set(later.values())), what, axes))
        withheld = sorted(name for name, record in means.items()
                          if record.get("not_a_measurement"))
        if biased:
            said.append("No error is given for an average of the structure over the biased "
                        "frames, which is not one of the system.")
        elif withheld:
            said.append(f"No error is given for {_listed(withheld)}; the report says why"
                        + (" for each." if len(withheld) > 1 else "."))
    if isinstance(stopping, dict):
        units = {name: str(record.get("unit") or "") for name, record in means.items()}
        said += _stopping_sentences(stopping, units)
    return " ".join(said)


#: How each way of writing a study reads in a methods section.
_WRITTEN = {
    None: "written by a person",
    "assisted": "drafted with an AI model and approved by a person before it ran",
    "autonomous": ("drafted by an AI model and run without being shown to a person "
                   "first, within a stated cost ceiling"),
    "unvalidated": ("written outside the configuration schema, so the software's "
                    "validator did not check it"),
}


def _model_paragraph(written: dict[str, Any] | None,
                     conversations: int) -> tuple[str, str]:
    """The use of an AI model, disclosed as journals ask it to be: what
    an AI model wrote, which one, what checked it, and where the conversation
    is kept; with its label. Empty for a study a person wrote, which records
    nothing, and labelled for what it says where a phase went outside the
    schema and no AI model is recorded."""
    label = "Use of an AI model"
    if not isinstance(written, dict):
        return label, ""
    study = written.get("study")
    phases = written.get("phases") if isinstance(written.get("phases"), dict) else {}
    departures = (written.get("departures")
                  if isinstance(written.get("departures"), dict) else {})
    model = written.get("model")
    modes = {study, *phases.values()}
    if not (modes - {None}):
        # An AI model named and no mode set: the record says one was involved
        # and not how, and claiming either would be inventing it.
        return label, (f"The configuration names an AI model, {model}, without "
                       "saying how it was used (`agent` was not set)." if model else "")
    used = bool(model) or bool(modes & {"assisted", "autonomous"})
    said = [f"The study's configuration was {_WRITTEN.get(study, str(study))}."]
    for phase, mode in sorted(departures.items()):
        said.append(f"Its {phase} phase was {_WRITTEN.get(mode, str(mode))}.")
    if model:
        said.append(f"The AI model was recorded as {model}.")
    elif used:
        said.append("Which AI model was not recorded.")
    unchecked = sorted(name for name, ok in (written.get("checked") or {}).items()
                       if ok is False)
    if not unchecked:
        said.append("Every setting was validated by the software before it ran.")
    else:
        said.append("Every setting outside the "
                    + _listed(unchecked).replace("`", "")
                    + (" phase" if len(unchecked) == 1 else " phases")
                    + " was validated by the software before it ran.")
    if conversations:
        said.append("The conversation" + ("s" if conversations > 1 else "")
                    + " with the FastMDXplora Agent about this study "
                    + ("are" if conversations > 1 else "is")
                    + " kept in the study's folder, in `agent/conversations`, and left out of its "
                      "bundle and of a shared copy.")
    return (label if used else "How the configuration was written"), " ".join(said)
