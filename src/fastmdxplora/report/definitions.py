"""What the numbers of a report are defined by, for its Methods.

A mean RMSD or surface area is a number and its definition: the atoms, the
frame fitted onto, the probe, the criterion. Read from what each analysis
recorded, so a changed option is in the paragraph and not only in a list.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from fastmdxplora import record_access
from fastmdxplora.refusals import OutsideWorkspace

__all__ = ["definitions_said", "ions_said", "references_said", "water_named"]

CONTACTS = "Best et al., Proc. Natl. Acad. Sci. USA 2013, 110, 17874"

_CHARMM_WATER = "CHARMM-modified TIP3P (Lennard-Jones terms on its hydrogens too)"

#: The water each file holds, where the record's word for it can be another's:
#: the box is filled with TIP3P's geometry for TIP3P-FB and for CHARMM's water,
#: and `water_model: tip3p` is what is written of all three.
_WATER_OF = {"tip3pfb.xml": "TIP3P-FB", "tip4pfb.xml": "TIP4P-FB", "opc.xml": "OPC",
             "opc3.xml": "OPC3", "spce.xml": "SPC/E", "tip4pew.xml": "TIP4P-Ew"}

#: What a file stands for, and where it was published.
_PAPERS = (
    (("amber14-all.xml", "amber14/protein.ff14SB.xml"), "ff14SB",
     "Maier et al., J. Chem. Theory Comput. 2015, 11, 3696"),
    (("amber19-all.xml", "amber19/protein.ff19SB.xml"), "ff19SB",
     "Tian et al., J. Chem. Theory Comput. 2020, 16, 528"),
    (("amberfb15.xml",), "AMBER-FB15", "Wang et al., J. Phys. Chem. B 2017, 121, 4023"),
    (("amber99sbildn.xml",), "ff99SB-ILDN", "Lindorff-Larsen et al., Proteins 2010, 78, 1950"),
    (("charmm36_2024.xml",), "CHARMM36m", "Huang et al., Nat. Methods 2017, 14, 71"),
    (("charmm36.xml",), "CHARMM36", "Best et al., J. Chem. Theory Comput. 2012, 8, 3257"),
    (("tip3p.xml", "amber14/tip3p.xml", "amber19/tip3p.xml"), "TIP3P",
     "Jorgensen et al., J. Chem. Phys. 1983, 79, 926"),
    (("tip3pfb.xml", "amber14/tip3pfb.xml", "amber19/tip3pfb.xml"), "TIP3P-FB",
     "Wang et al., J. Phys. Chem. Lett. 2014, 5, 1885"),
)


def ordinal(number: int) -> str:
    """1st, 2nd, 3rd, 4th, 11th, 21st."""
    end = "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number:,}{end}"


def water_named(files: Any) -> str | None:
    """The water model a force field's own files give, where they decide it;
    None where the record's word for it stands."""
    for name in map(str, files or []):
        folder, _, file = name.rpartition("/")
        if folder in ("charmm36", "charmm36_2024") and file == "water.xml":
            return _CHARMM_WATER
        if folder in ("", "amber14", "amber19", "charmm36", "charmm36_2024") \
                and file in _WATER_OF:
            return _WATER_OF[file]
    return None


def ions_said(prepared_in: Path | None, positive: Any, negative: Any) -> str:
    """How many of each ion the solvated system holds, those of the structure
    among them; empty where its topology is not there."""
    if prepared_in is None:
        return ""
    names = [(str(ion), str(ion).rstrip("+-0123456789").upper()) for ion in (positive, negative)]
    charmm = {"SOD": "NA", "CLA": "CL", "POT": "K", "CES": "CS", "LIT": "LI"}
    counted = dict.fromkeys((name for _ion, name in names), 0)
    try:
        lines = record_access.read_text(Path(prepared_in) / "topology.pdb",
                                        encoding="utf-8").splitlines()
    except (OSError, ValueError, OutsideWorkspace):
        return ""
    for line in lines:
        if line.startswith(("ATOM  ", "HETATM")):
            residue = line[17:20].strip().upper()
            ion = charmm.get(residue, residue)
            if ion in counted and line[12:16].strip().upper() == residue:
                counted[ion] += 1
    held = [f"{counted[name]:,} {ion}" for ion, name in names if counted[name]]
    return (" and ".join(held) + (" ion" if sum(counted.values()) == 1 else " ions")
            if held else "")


# ---- each analysis ---------------------------------------------------------


def _frame(ref: Any) -> str:
    """The frame fitted onto, counted as a reader counts."""
    ref = int(ref or 0)
    return ("the first frame analysed" if ref == 0 else
            "the last frame analysed" if ref == -1 else
            "the second-to-last frame analysed" if ref == -2 else
            f"frame {ref + 1:,} of those analysed" if ref > 0 else
            f"the {ordinal(-ref)} frame from the end of those analysed")


def _rmsd(over: str, o: dict[str, Any], _found: dict[str, Any]) -> str:
    return (f"RMSD was taken over {over} from {_frame(o.get('ref'))}, "
            + ("after fitting each frame onto it by the same atoms"
               if o["align"] else "with no fit"))


def _rmsf(over: str, o: dict[str, Any], found: dict[str, Any]) -> str:
    frames = found.get("frames")
    frames = frames if isinstance(frames, dict) else {}
    used, given, first = (frames.get(key) for key in (
        "n_frames_analysed", "n_frames_given", "first_frame"))
    of = ""
    if all(isinstance(value, int) for value in (used, given, first)) and used != given:
        of = (f", over the {used:,} of the {given:,} frames analysed from the {ordinal(first + 1)} on"
              + (", where the RMSD equilibrates" if frames.get("start") == "equilibrated" else ""))
    return (f"RMSF was taken over {over} about their mean positions{of}, each frame fitted onto "
            f"{_frame(o.get('ref'))}"
            + (", and given for each residue as the mass-weighted root mean square of its atoms'"
               # Only where the record says so: earlier versions averaged otherwise.
               if "m_i MSF_i" in str(o.get("per_residue_average"))
               and not found.get("per_residue_weights") else ""))


def _rg(over: str, o: dict[str, Any], _found: dict[str, Any]) -> str:
    return (f"the radius of gyration was taken over {over}"
            + ("" if "mass_weighted" not in o else ", weighted by mass" if o["mass_weighted"]
               else ", each atom counted alike")
            + (", and for each chain by itself" if o.get("by_chain") else ""))


def _sasa(over: str, o: dict[str, Any], _found: dict[str, Any]) -> str:
    beside = (f", with the ligand {o['ligand_resname']} there to cover it,"
              if o.get("with_ligand") and o.get("ligand_resname") else "")
    return (f"solvent-accessible surface area was computed over {over}{beside} by the "
            f"Shrake-Rupley method, with MDTraj's atomic radii, a probe of {float(o['probe_radius']):g} nm and "
            f"{int(o['n_sphere_points'])} points to an atom's sphere")


def _hbonds(over: str, o: dict[str, Any], _found: dict[str, Any]) -> str:
    times, often = o.get("count_multiplier", 1), o.get("candidate_freq") or 0
    baker = "Baker" in str(o["criterion"])
    if not baker and "exclude_water" not in o:
        times = 1               # Recorded by an earlier version, and not applied.
    water = over == "every atom" or over == "`all`" or (
        "water" in over and "not water" not in over)
    return (f"hydrogen bonds were counted within {over} by the criterion "
            f"{str(o['criterion']).replace(' A,', ' Å,').replace(' deg', '°')}"
            + (", only those whose donor or acceptor is a side-chain atom"
               if o.get("sidechain_only") else "")
            + (f", only those present in more than {100 * float(often):g}% of the frames"
               if often and baker else "")
            + ("" if not water or "exclude_water" not in o else
               ", bonds with water left out" if o["exclude_water"] else
               ", bonds with water included")
            + (f", the count multiplied by {times:g}" if times != 1 else ""))


def _qvalue(over: str, o: dict[str, Any], _found: dict[str, Any]) -> str:
    pairs = ("two heavy atoms" if o["scheme"] == "heavy-atom-pairs"
             else "two residues whose closest heavy atoms are")
    return (f"the fraction of native contacts Q ({CONTACTS}) was taken over {over}, a native "
            f"contact being {pairs} within {float(o['cutoff']):g} nm in "
            f"{_frame(o.get('ref'))} and at least {int(o['min_seq_separation'])} residues apart in the "
            f"structure's order, "
            f"with β = {float(o['beta']):g} nm⁻¹ and λ = {float(o['lambda_factor']):g}")


def _ligand_rmsd(over: str, o: dict[str, Any], found: dict[str, Any]) -> str:
    symmetry = found.get("symmetry")
    symmetry = symmetry if isinstance(symmetry, dict) else {}
    # Where the ligand's site was looked at, it was followed across the box.
    across = ", the ligand followed across the periodic box" if "site" in found else ""
    # A version with no such option measured every atom.
    atoms = "heavy atoms" if o.get("include_hydrogens") is False else "atoms"
    return (f"the RMSD of the ligand {o['ligand_resname']} was taken over its {atoms} from "
            f"{_frame(o.get('ref'))}, after fitting `{o['align_selection']}`{across}"
            + (", at the relabelling of a symmetric ligand that fits best"
               + (" of those tried" if symmetry.get("capped") else "")
               if symmetry.get("applied") else ", its atoms as labelled"))


_SAID: dict[str, Callable[[str, dict[str, Any], dict[str, Any]], str]] = {
    "rmsd": _rmsd, "rmsf": _rmsf, "rg": _rg, "sasa": _sasa, "hbonds": _hbonds,
    "qvalue": _qvalue, "ligand_rmsd": _ligand_rmsd}


def _asked(project_root: Any, name: str) -> dict[str, Any]:
    """An analysis's options as the study's own config gives them."""
    import yaml

    try:
        config = yaml.safe_load(record_access.read_text(
            Path(project_root) / "resolved_config.yml", encoding="utf-8"))
        options = config["analysis"]["options"][name]
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError, OutsideWorkspace):
        return {}
    return dict(options) if isinstance(options, dict) else {}


def definitions_said(project_root: Any) -> str:
    """One sentence for each analysis whose definition is known here."""
    said = []
    for name, sentence in _SAID.items():
        try:
            held = json.loads(record_access.read_text(
                Path(project_root) / "analysis" / name / "options.json", encoding="utf-8"))
            over = f"`{held['selection']}`" if held.get("selection") else "every atom"
            options = dict(held["options"])
            if name == "hbonds":
                # Not recorded by earlier versions, and the count turns on them.
                options = {**_asked(project_root, name), **options}
            found = held.get("findings")
            text = sentence(over, options, found if isinstance(found, dict) else {})
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OutsideWorkspace):
            continue
        said.append(text[0].upper() + text[1:] + ".")
    return " ".join(said)


# ---- what to cite ----------------------------------------------------------


def references_said(files: Any, ligand: Any, method: Any, integrator: Any,
                    versions: dict[str, Any]) -> str:
    """The papers of the models used, where they are known here; ``versions``
    are the libraries the run recorded, none where it recorded none."""
    named = {str(name) for name in files or []}
    cited = [f"{label} ({paper})" for of, label, paper in _PAPERS if named & set(of)]
    if str(ligand).lower().startswith("openff-2"):
        cited.append("OpenFF Sage (Boothroyd et al., J. Chem. Theory Comput. 2023, 19, 3251)")
    if str(method) == "PME":
        cited.append("the smooth particle mesh Ewald method (Essmann et al., J. Chem. Phys. "
                     "1995, 103, 8577)")
    if str(integrator).lower() == "langevin_middle":
        cited.append("the Langevin middle scheme (Zhang et al., J. Phys. Chem. A 2019, 123, 6056)")
    if str(versions.get("OpenMM") or "").startswith("8."):
        cited.append("OpenMM (Eastman et al., J. Phys. Chem. B 2024, 128, 109)")
    if versions.get("MDTraj"):
        cited.append("MDTraj (McGibbon et al., Biophys. J. 2015, 109, 1528)")
    if not cited:
        return ""
    return ("**To cite, among others.** " + (cited[0] if len(cited) == 1 else
                                             "; ".join(cited[:-1]) + "; and " + cited[-1]) + ".")
