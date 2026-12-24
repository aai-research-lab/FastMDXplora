"""What an Agent's answer drew on, as the study recorded it.

An answer about a finished study quotes numbers the analyses wrote, and a
reader had no way to check one short of finding the figure and reading its
caption. The analyses an answer names are listed under it, each with the mean
its analysis recorded and a link to its figure on the Analysis page, so the
number in the prose can be read against the record and the figure behind it.

Found by what the answer says, not by what the model claims to have used: an
analysis is cited when the answer names it and the study holds it. The value
shown is the record's, whatever the answer said.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

__all__ = ["cited_findings", "numbers_of_its_own"]

#: How an answer may name each analysis, beside its folder's own name. Words
#: a person would use; none so common that ordinary prose names it by
#: accident ("thickness" alone, "contacts" alone and "Q" are left out).
NAMES: dict[str, tuple[str, ...]] = {
    "rmsd": ("RMSD", "root-mean-square deviation", "root mean square deviation"),
    "rmsf": ("RMSF", "root-mean-square fluctuation", "root mean square fluctuation"),
    "rg": ("Rg", "R_g", "radius of gyration"),
    "hbonds": ("hydrogen bonds", "hydrogen bond", "H-bonds", "H-bond"),
    "ss": ("secondary structure", "DSSP"),
    "sasa": ("SASA", "solvent-accessible surface", "solvent accessible surface"),
    "dihedrals": ("dihedrals", "Ramachandran"),
    "qvalue": ("Q-value", "Q value", "fraction of native contacts", "native contacts"),
    "cluster": ("clusters", "clustering"),
    "dimred": ("PCA", "principal component", "dimensionality reduction"),
    "ligand_rmsd": ("ligand RMSD", "ligand pose RMSD"),
    "ligand_rmsf": ("ligand RMSF",),
    "end_to_end": ("end-to-end distance", "end to end distance"),
    "pair_distance": ("pair distance", "centre-of-mass distance",
                      "center-of-mass distance", "closest approach"),
    "area_per_lipid": ("area per lipid", "APL"),
    "bilayer_thickness": ("bilayer thickness", "D_PP"),
    "lipid_order": ("order parameter", "order parameters", "S_CD"),
    "moments_of_inertia": ("moment of inertia", "moments of inertia"),
    "coordination_number": ("coordination number",),
    "rdf": ("RDF", "radial distribution"),
}

#: What each is called on its chip; otherwise its Analysis page heading.
LABELS: dict[str, str] = {
    "rg": "Rg", "hbonds": "Hydrogen bonds", "sasa": "SASA", "qvalue": "Q",
    "ss": "Secondary structure", "end_to_end": "End-to-end distance",
    "pair_distance": "Pair distance", "area_per_lipid": "Area per lipid",
    "bilayer_thickness": "Bilayer thickness", "lipid_order": "Order parameters",
    "moments_of_inertia": "Moments of inertia", "rdf": "RDF",
    "coordination_number": "Coordination number",
}

#: At most this many under one answer; an answer naming more is a survey,
#: and the Analysis page is the list.
MOST = 8

_FOLDER = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


#: A number as an answer writes one: with its unit against it ("300K") or
#: apart, and not the digits of a name (1L2Y, CHARMM36, TIP3P, C-7).
_NUMBER = re.compile(
    r"(?<![\w.])(?<![A-Za-z]-)[-+\u2212]?(\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE]([-+]?\d{1,3}))?"
    r"(?=(?:K|ns|ps|fs|us|ms|nm|mM|M|bar|atm|kJ|kcal|kDa|Da|g|mL|x|h|min|s)?(?![\w]))")
#: What is no claim about the study: code, an address, a list's own numbers.
_NOT_READ = re.compile(r"```.*?```|`[^`]*`|https?://\S+|^[ \t]*\d+[.)]\s", re.S | re.M)


#: As much of a text as is read for its numbers.
MOST_READ = 200_000


def _numbers(text: str) -> list[tuple[float, int]]:
    """Each number of ``text``, unsigned, and the decimals it is given to."""
    found = []
    for match in _NUMBER.finditer(text):
        digits, power = match.group(1).replace(",", ""), int(match.group(2) or 0)
        if abs(power) <= 30 and len(digits) <= 30:
            found.append((float(digits) * 10.0 ** power,
                          min(12, len(digits.partition(".")[2]) - power)))
    return found


def numbers_of_its_own(answer: str, *told: Any) -> str:
    """Whether an answer that cites no record holds numbers that nothing it
    was ``told`` holds: "all" of its numbers, "some", or "" for none.
    What it was told is the message and those before it, the run as it
    stands, the config and what it looked up. A number it was not stood on
    the page like one read from the study. One it was told is the same
    rounded, or in a unit a thousand times larger or smaller, or as a
    percentage."""
    asked = set(_numbers(_NOT_READ.sub(" ", answer or "")[:MOST_READ]))
    if not asked:
        return ""
    given = {value * by for text in told if text
             for value, _ in _numbers(str(text)[:MOST_READ]) for by in (1.0, 1e3, 1e-3, 100.0)}
    by_decimals = {places: {round(one, places) for one in given}
                   for places in {decimals for _, decimals in asked}}
    own = sum(round(value, places) not in by_decimals[places] for value, places in asked)
    return "all" if own == len(asked) else "some" if own else ""


def cited_findings(answer: str, root: Any) -> list[dict[str, Any]]:
    """The analyses ``answer`` names that the study at ``root`` holds, in
    the order the answer first names them.

    Each is ``{"analysis", "label", "value", "withheld", "noted"}``:
    ``value`` is the recorded mean as its caption gives it ("0.0130 ± 0.0021
    nm"), plain, or empty for an analysis with no mean (a per-residue
    profile, a map); ``withheld`` is the analysis's reason where its mean is
    not a measurement; ``noted`` is the mean's image note alone
    (`image_note.said_short`), empty where it has none. The chip says the
    value, its verdict, then the note on a line of its own: the note inside
    the value put "not determined" after it, read as of the image.
    """
    if not answer or not root:
        return []
    analysis = Path(root) / "analysis"
    if not analysis.is_dir():
        return []
    held = {folder.name: folder for folder in analysis.iterdir()
            if folder.is_dir() and _FOLDER.match(folder.name) and _has_a_result(folder)}
    if not held:
        return []

    # Longest names first, each blanked once found, so "ligand RMSD" is the
    # ligand's and does not also cite the protein's RMSD; "the RMSD" said
    # elsewhere in the same answer still does.
    text = answer
    found: dict[str, int] = {}
    candidates = sorted(
        ((name, spoken) for name in held
         for spoken in (*NAMES.get(name, ()), name, name.replace("_", " "))),
        key=lambda pair: -len(pair[1]))
    for name, spoken in candidates:
        pattern = re.compile(r"(?<![\w-])" + re.escape(spoken) + r"(?![\w-])",
                             0 if _is_an_acronym(spoken) else re.IGNORECASE)
        for match in pattern.finditer(text):
            found[name] = min(found.get(name, match.start()), match.start())
        text = pattern.sub(lambda m: " " * len(m.group(0)), text)

    cites = []
    for name in sorted(found, key=found.__getitem__)[:MOST]:
        mean = _recorded_mean(held[name])
        value, noted = _value(name, mean), _noted(mean, name)
        cites.append({"analysis": name, "label": _label(name), "value": value,
                      "withheld": _withheld(mean), "noted": noted})
    return cites


def _is_an_acronym(spoken: str) -> bool:
    """RMSD, Rg, APL: matched as written, so "rg" in a path is not Rg."""
    return len(spoken) <= 5 and spoken[:1].isupper() and " " not in spoken


def _has_a_result(folder: Path) -> bool:
    return (folder / "options.json").is_file() or any(folder.glob("*.png"))


def _recorded_mean(folder: Path) -> dict[str, Any] | None:
    try:
        record = json.loads((folder / "options.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    found = (record.get("findings") or {}).get("mean") if isinstance(record, dict) else None
    return found if isinstance(found, dict) else None


def _label(name: str) -> str:
    from fastmdxplora.gui.report_dashboard import ANALYSIS_SECTION_BY_FOLDER

    return LABELS.get(name) or ANALYSIS_SECTION_BY_FOLDER.get(name) or name.replace("_", " ")


def _value(name: str, mean: dict[str, Any] | None) -> str:
    """The recorded mean, to the precision its error allows, with its unit."""
    from fastmdxplora.gui.report_dashboard import (
        _finite,
        _format_metric_value,
        _with_its_error,
        unit_of,
    )

    from fastmdxplora.statistics import withheld_reason

    if mean is None:
        return ""
    value = mean.get("mean")
    withheld = withheld_reason(mean)
    if not _finite(value):
        return "no mean" if withheld else ""
    unit = unit_of(name, mean)
    unit = f" {unit}" if unit else ""
    error = mean.get("standard_error")
    # No error where the mean is withheld, by its record or by this
    # version's count of one an earlier version judged: the chip gave
    # "0.0078 \u00b1 0.0010 nm" beside a tile saying it was not determined.
    if _finite(error) and error > 0 and not withheld:
        return f"{_with_its_error(value, error)}{unit}"
    if withheld:
        # To four figures, as the tile and the table give a mean not
        # determined: the chip said 0.0078 beside the tile's 0.007766.
        from fastmdxplora.statistics import four_figures

        return f"{four_figures(value)}{unit}"
    return f"{_format_metric_value(value)}{unit}"


def _noted(mean: dict[str, Any] | None, name: str = "") -> str:
    """The mean's image note in a line (:func:`fastmdxplora.image_note.said_short`),
    and what its joined run's drift test could miss
    (:func:`fastmdxplora.statistics.drift_unseen_said`), as every page says
    them."""
    from fastmdxplora.gui.report_dashboard import unit_of
    from fastmdxplora.image_note import note_of, said_short
    from fastmdxplora.statistics import drift_unseen_said

    # In the unit the chip's value is given in, recorded or known for its name.
    unit = (unit_of(name, mean) or None) if isinstance(mean, dict) else None
    short, unseen = said_short(note_of(mean)), drift_unseen_said(mean, unit)
    return f"{short}. {unseen}" if short and unseen else short or unseen


def _withheld(mean: dict[str, Any] | None) -> str:
    """Why the mean is not determined, as every page reads it
    (:func:`fastmdxplora.statistics.withheld_reason`); empty where it is."""
    from fastmdxplora.statistics import withheld_reason

    return withheld_reason(mean) or ""
