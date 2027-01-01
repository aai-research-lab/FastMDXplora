"""Metadynamics without writing PLUMED input.

PLUMED can express almost any enhanced-sampling scheme, and the cost of that
is a language to learn before running the commonest one. Most metadynamics on
a protein-ligand system biases one of a handful of things: how far the ligand
has moved from its pose, how far apart two groups are, a torsion, or how
compact the protein is. Those do not need a language.

So this generates the input for them, and the PLUMED integration that already
exists runs it. Anything more elaborate is still written by hand and passed
through as before -- this is a shorter path to the common case, not a
replacement for the general one.

**What a collective variable commits you to.** Metadynamics fills the free
energy landscape along whatever you bias, and reports a free energy as a
function of it. If the variable does not distinguish the states that matter --
if two genuinely different arrangements have the same value -- the surface
converges and describes something that is not the system. This is the failure
mode of the method, it does not announce itself, and no amount of running
longer fixes it. Each variable below says what it separates and what it does
not.

**And a run that has not converged has no free energy.** The bias is still
growing, so the surface is still moving, and reading a barrier off it is
reading the current state of the filling rather than the landscape. What can
be checked -- whether the hills have stopped growing, whether the run has
revisited the states it left -- is reported rather than assumed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any, Iterable
from fastmdxplora.ligand_detection import misread_said, resname_selection
from fastmdxplora.protein_names import BY_ITS_ATOMS, NOT_PROTEIN, PROTEIN_VARIANTS
from fastmdxplora.refusals import StudyError

__all__ = [
    "COLLECTIVE_VARIABLES",
    "MetadynamicsPlan",
    "MetadynamicsPair",
    "plan_pair_from_config",
    "build_plumed_script_pair",
    "Walls",
    "Funnel",
    "build_plumed_script",
    "plan_from_config",
]


#: What each variable separates, and what it does not. Written out because
#: choosing one is the decision the method turns on, and a name alone does not
#: carry it.
COLLECTIVE_VARIABLES: dict[str, str] = {
    "ligand_rmsd": (
        "how far the ligand has moved from its starting pose. Separates bound "
        "from unbound and one pose from another. Does not separate two "
        "unbound arrangements at the same distance, so the unbound basin is "
        "one broad well rather than the many states it really is."
    ),
    "ligand_distance": (
        "the distance from the ligand's centre to the binding site's. "
        "Separates depth of binding along one direction. Does not distinguish "
        "leaving by one route from leaving by another, which matters when the "
        "question is how a ligand escapes rather than how tightly it is held."
    ),
    "torsion": (
        "a single dihedral. Separates rotameric states cleanly. Does not "
        "separate anything coupled to that bond, so it suits a question about "
        "one torsion and misleads about a conformational change involving "
        "several."
    ),
    "radius_of_gyration": (
        "how compact the protein is. Separates folded from extended. Does not "
        "separate a correctly folded structure from a compact wrong one, "
        "which is the classic way a folding free energy surface comes out "
        "converged and wrong."
    ),
    "coordination": (
        "how many contacts there are between two groups, counted through a "
        "switching function rather than a hard cutoff. Separates bound from "
        "unbound more robustly than a distance does, because it does not "
        "break when a ligand rotates or when one contact is exchanged for "
        "another. Does not separate one close contact from several distant "
        "ones -- a single atom at 3 Angstroms and three at 5 can give the "
        "same number, which is the price of the robustness."
    ),
    "membrane_depth": (
        "how far a molecule sits from the middle of a bilayer, along the "
        "membrane normal. The coordinate for a permeation free energy, for "
        "where a drug partitions, and for how deeply a peptide inserts. Does "
        "not separate the two leaflets -- a molecule two nanometres above "
        "the centre and one two below have the same depth unless the sign is "
        "kept, and it does not distinguish sitting among the headgroups from "
        "passing through them."
    ),
    "angle": (
        "the angle at three atoms or three groups. Separates a hinge opening "
        "from a hinge closed, and an orientation from its opposite. Does not "
        "separate the two ways of reaching the same angle, since an angle "
        "has no sign -- a torsion does, and is the right variable where "
        "which way round matters."
    ),
    "q": (
        "the fraction of the reference structure's native contacts that are "
        "still formed, in the sense of Best, Hummer & Eaton (PNAS 2013). The "
        "standard folding coordinate: it separates folded from unfolded "
        "through hundreds of contacts at once rather than one distance, so "
        "it does not mistake a compact wrong structure for the native one "
        "the way a radius of gyration does. Does not separate two structures "
        "that keep the same contacts in different arrangements, and says "
        "nothing about anything the reference does not contain -- a contact "
        "formed only in the unfolded state is invisible to it, because S is "
        "fixed by the reference and never grows."
    ),
    "distance": (
        "the distance between two atom selections, by their centres. The "
        "general case of the ligand distance above. Does not separate two "
        "arrangements that happen to put the centres the same distance "
        "apart, which a pair of large groups often will."
    ),
}

#: Well-tempered metadynamics by default. Plain metadynamics keeps depositing
#: at full height forever, so the bias never converges and the surface never
#: converges; well-tempered shrinks the hills as a region fills, which is what
#: makes the free energy recoverable at all.
DEFAULT_BIAS_FACTOR = 10.0

#: How often to deposit, in steps. Too frequent and the hills correlate and
#: the error is underestimated; too rare and it takes forever.
DEFAULT_PACE_STEPS = 500

#: Hill height in kJ/mol. The convention is a value small compared with the
#: barriers being crossed.
DEFAULT_HEIGHT_KJMOL = 1.2


@dataclass(frozen=True)
class Walls:
    """Limits beyond which the run is pushed back.

    A metadynamics run on a ligand's distance from its site will, given time,
    push the ligand out into bulk solvent -- where the landscape is flat and
    unbounded, so the bias fills a basin that is effectively infinite and the
    run never returns to the question. An upper wall stops that: past it the
    ligand is pushed back, the unbound basin has a finite volume, and the
    binding free energy computed from the surface means something.

    Without a wall, a ligand-distance run is not wrong so much as unfinishable.
    """

    upper: float | None = None
    lower: float | None = None
    #: How hard the wall pushes, in kJ/mol per unit of the variable squared.
    kappa: float = 1000.0

    def as_record(self) -> dict[str, Any]:
        return {"upper": self.upper, "lower": self.lower, "kappa": self.kappa}


@dataclass(frozen=True)
class Funnel:
    """A cone over the binding site widening into a cylinder in the solvent.

    A flat upper wall bounds how far a ligand goes and not where it goes, so
    the run still explores a whole shell of unbound positions at that
    distance. A funnel bounds both: near the site it is narrow, following the
    exit path, and further out it opens into a cylinder of fixed radius. The
    unbound state is then a well-defined volume, which is what makes the
    absolute binding free energy recoverable -- and it is what funnel
    metadynamics is for.

    The axis has to be given: it is the direction the ligand leaves by, from
    the site out into solvent, and nothing here can work that out. A funnel
    pointed the wrong way blocks the exit instead of following it.

    Parameters follow the usual convention -- the cone half-angle, the
    distance at which the cone becomes a cylinder, and the cylinder's radius.
    """

    axis_selection: str
    alpha_rad: float = 0.55
    switch_distance_nm: float = 1.5
    cylinder_radius_nm: float = 0.1
    kappa: float = 15000.0

    def as_record(self) -> dict[str, Any]:
        return {
            "axis_selection": self.axis_selection,
            "alpha_rad": self.alpha_rad,
            "switch_distance_nm": self.switch_distance_nm,
            "cylinder_radius_nm": self.cylinder_radius_nm,
            "kappa": self.kappa,
        }


@dataclass(frozen=True)
class MetadynamicsPlan:
    """A metadynamics run, described in terms of what it biases."""

    collective_variable: str
    #: Atom selections the variable needs, already resolved to indices.
    atoms: dict[str, list[int]]
    sigma: float
    height_kjmol: float = DEFAULT_HEIGHT_KJMOL
    pace_steps: int = DEFAULT_PACE_STEPS
    bias_factor: float = DEFAULT_BIAS_FACTOR
    temperature_K: float = 300.0
    walls: Walls | None = None
    funnel: Funnel | None = None
    #: Where a contact stops counting, in nm, for `coordination`. The
    #: switching function is smooth rather than a step, so this is the
    #: half-way point rather than a cutoff. 0.3 nm counts a hydrogen bond or
    #: a close contact; 0.5 counts a coordination shell.
    coordination_r0: float = 0.3
    #: Q's contact criteria, carried so the record says what was biased.
    #: These are the paper's values; `q_lambda` is how far a contact may
    #: stretch, as a multiple of the distance it had natively, before it
    #: stops counting.
    q_cutoff: float = 0.45
    q_beta: float = 50.0
    q_lambda: float = 1.8
    q_min_seq_separation: int = 4

    def as_record(self) -> dict[str, Any]:
        return {
            "collective_variable": self.collective_variable,
            "what_it_separates": COLLECTIVE_VARIABLES.get(
                self.collective_variable, ""),
            "sigma": self.sigma,
            "height_kjmol": self.height_kjmol,
            "pace_steps": self.pace_steps,
            "bias_factor": self.bias_factor,
            "well_tempered": self.bias_factor > 1.0,
            "n_atoms_biased": {k: len(v) for k, v in self.atoms.items()},
            **({"q_criteria": {
                "cutoff_nm": self.q_cutoff,
                "beta_per_nm": self.q_beta,
                "lambda": self.q_lambda,
                "min_seq_separation": self.q_min_seq_separation,
                "contact_count": "stated in the generated PLUMED input, "
                                 "which is kept beside the run",
            }} if self.collective_variable == "q" else {}),
            "walls": self.walls.as_record() if self.walls else None,
            "funnel": self.funnel.as_record() if self.funnel else None,
        }


def _plumed_list(indices: list[int]) -> str:
    """Atom indices as PLUMED writes them.

    PLUMED numbers atoms from one; everything else here numbers from zero.
    Getting this wrong biases the atom next door, which is a mistake that
    produces a plausible surface for the wrong coordinate.
    """
    return ",".join(str(int(i) + 1) for i in indices)


#: Everything a prepared system contains that is not a candidate ligand:
#: the standard residues, the solvent, the ions and the lipids.
_NOT_A_LIGAND = frozenset({
    "ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS", "ILE",
    "LEU", "LYS", "MET", "PHE", "PRO", "SER", "THR", "TRP", "TYR", "VAL",
    "HID", "HIE", "HIP", "CYX", "ASH", "GLH", "LYN", "ACE", "NME", "NMA",
    "A", "C", "G", "U", "T", "DA", "DC", "DG", "DT",
    "HOH", "WAT", "TIP", "TIP3", "SOL", "H2O",
    "NA", "CL", "K", "MG", "CA", "ZN", "FE", "MN",
    "POP", "POPC", "POPE", "DLPC", "DLPE", "DMPC", "DOPC", "DPPC",
}) | PROTEIN_VARIANTS | NOT_PROTEIN | {"CYM", "HSE"}


def detect_ligand(topology: Any) -> str | None:
    """The ligand's residue name, worked out from the system.

    A prepared system contains the protein, the solvent, the ions, possibly
    lipids, and the thing that was parameterised as a ligand. Where exactly
    one residue is none of the former, it is the latter -- and that is a
    deduction rather than a guess.

    Returns ``None`` where there is no candidate or more than one, because
    "which of these two is the ligand" is a question the topology cannot
    answer and the caller should.
    """
    import mdtraj as md

    mdtop = (topology if isinstance(topology, md.Topology)
             else md.Topology.from_openmm(topology))
    # A strand's nucleotides; one alone can be a ligand (DAN, the sialidase's).
    strands = {i for chain in mdtop.chains for one, other in pairwise(chain.residues)
               if one.is_nucleic and other.is_nucleic for i in (one.index, other.index)}
    candidates = {r.name.upper() for r in mdtop.residues
                  if r.name.upper() not in _NOT_A_LIGAND
                  # CHARMM's sodium, potassium and chloride; a chlorophyll is
                  # CLA too, of many atoms.
                  and not (r.n_atoms == 1 and r.name.upper() in ("SOD", "POT", "CLA"))
                  # A name that a ligand has too, on a residue of the chain.
                  and not (r.index in strands or (r.name in BY_ITS_ATOMS and r.is_protein))}
    return next(iter(candidates)) if len(candidates) == 1 else None


#: What names a collective variable and the atoms it is measured on. Shared:
#: metadynamics, steering and umbrella sampling all resolve a variable the
#: same way, so a study biasing a ligand's depth in a bilayer names the
#: bilayer the same way whichever method is doing the biasing.
COLLECTIVE_VARIABLE_KEYS: frozenset[str] = frozenset({
    "collective_variable", "selection", "site_selection", "bilayer_selection",
    "axis_selection", "ligand_resname",
    # The setup block's word for the same string. Accepted by the reader
    # since both spellings became one concept, and it has to be accepted
    # here too -- a validator that refuses what the reader understands is
    # the same defect as a reader that refuses what the user meant, and it
    # is the one the user meets first.
    "ligand_name",
    # The general word for a selection expression, which every other tool
    # has and this one did not. Resolved to whatever the variable calls it.
    "select_atoms", "select_atoms_a", "select_atoms_b",
    # A distance and a coordination are between two groups, so they are named
    # in pairs. Read in a loop rather than one at a time, which is how they
    # went missing from the first version of this list.
    "selection_a", "selection_b",
    # What each variable's own definition takes, read at this level beside
    # the selections: the contact criteria of Q, and the switching distance
    # a coordination number counts within.
    "q_cutoff", "q_beta", "q_lambda", "q_min_seq_separation",
    "coordination_r0",
})

#: What a wall block takes, and what a funnel takes. Checked where they are
#: given: `upper: 2.0` beside the variable rather than inside `walls` was
#: accepted and did nothing, which is the mistake this file is about.
WALL_KEYS: frozenset[str] = frozenset({"upper", "lower", "kappa"})
FUNNEL_KEYS: frozenset[str] = frozenset({
    "axis_selection", "alpha_rad", "switch_distance_nm",
    "cylinder_radius_nm", "kappa",
})

#: What belongs to metadynamics itself: the shape of the hills and the bounds
#: on where the bias may go.
METADYNAMICS_KEYS: frozenset[str] = COLLECTIVE_VARIABLE_KEYS | frozenset({
    "sigma", "height_kjmol", "pace_steps", "bias_factor",
    "walls", "funnel", "unbounded",
    # Two variables under one deposition, each entry shaped like a block of
    # its own. It was read by `plan_pair_from_config` and missing from this
    # list, which only a test of the registered Configs read.
    "variables",
})

#: What a steered pull adds to the variable it pulls on. The deposition
#: settings are not here: a pull lays no hills, so `height_kjmol` in a
#: steered block is a setting that would be read and never used, which is
#: what this list exists to refuse. `sigma` is the one exception, supplied
#: with a default by the planner and carried only so a block written for
#: metadynamics can be pulled on instead without being rewritten.
STEERED_KEYS: frozenset[str] = COLLECTIVE_VARIABLE_KEYS | frozenset({
    "to", "from", "force_constant", "steps", "sigma",
})

#: Deposition belongs to the hills, so it is given once for a block, not
#: inside a `variables` entry: a second entry's own height and pace are read
#: into a plan and never reach PLUMED, which writes one deposition for both.
_DEPOSITION_KEYS: frozenset[str] = frozenset({
    "height_kjmol", "pace_steps", "bias_factor",
})

#: What belongs to one variable of a two-variable block: the variable, the
#: width of its own hills, and its own bounds, which are written per
#: variable (`uwall_cv1: UPPER_WALLS ARG=cv1`). The deposition is one for
#: the block and is read from the first entry, so a second entry's own is
#: accepted by nothing downstream -- see :func:`_accepted_in`. A funnel is
#: not here: it is built around one ligand coordinate and the axis it
#: leaves along, and `plan_pair_from_config` refuses it beside a second
#: biased variable, which is a refusal better met while the file is read.
_IN_A_VARIABLE: frozenset[str] = COLLECTIVE_VARIABLE_KEYS | frozenset({
    "sigma", "walls", "unbounded",
})

#: What a hand-written PLUMED block takes: whether it is on, and the input
#: itself or a path to it. The names the runner writes into its own copy of
#: this block are not here: it builds that copy itself and never reads one
#: from a config, so a person writing `reanchor` here would be setting the
#: runner's own working state.
PLUMED_KEYS: frozenset[str] = frozenset({"enabled", "script"})

#: Names people write for a setting that exists under another: a mistake the
#: edit distance does not catch, and one a run used to accept and ignore.
_MEANT_INSTEAD: dict[str, dict[str, str]] = {
    "metadynamics": {
        "height": "height_kjmol", "hill_height": "height_kjmol",
        "pace": "pace_steps", "stride": "pace_steps",
        "biasfactor": "bias_factor", "gamma": "bias_factor",
        "width": "sigma",
        "cv": "collective_variable", "variable": "collective_variable",
    },
    "steered": {
        "kappa": "force_constant", "k": "force_constant",
        "spring": "force_constant", "at": "to", "target": "to",
        "start": "from",
        "cv": "collective_variable", "variable": "collective_variable",
    },
}

#: The order a reader wants them in: what is biased, how the hills are laid,
#: where the bias may go, and only then the selections.
_BIASING_READING_ORDER: tuple[str, ...] = (
    "collective_variable", "variables", "sigma", "height_kjmol", "pace_steps",
    "bias_factor", "to", "from", "force_constant", "steps",
    "walls", "funnel", "unbounded",
)


#: Settings that exist, but one level down. Named where they belong rather
#: than as a near-miss, because the spelling is right and the place is not.
_BELONGS_INSIDE: dict[str, str] = {
    "upper": "walls", "lower": "walls",
    "alpha_rad": "funnel", "cylinder_radius_nm": "funnel",
    "switch_distance_nm": "funnel",
}


#: What each setting of a biased block must be, where its value decides what
#: the run does rather than only how it is read: the kind of number, the
#: bound, and what the wrong side of the bound would do. PLUMED or Python
#: used to stop at production's start with their own words ("could not
#: convert string to float: 'abc'") naming no setting, or, for a negative
#: height, not stop at all: hills of -2.2 kJ/mol were laid, digging the bias
#: in where the system already was, and the run blew up.
_WHAT_A_VALUE_MUST_BE: dict[str, tuple[str, str, float, str]] = {
    "sigma": ("number", "above", 0.0,
              "the width of the hills, so a width of zero or less is no hill"),
    "height_kjmol": ("number", "above", 0.0,
                     "how much each hill adds: a hill that subtracts digs the "
                     "bias into the state the system is already in, and a "
                     "height of zero lays no bias at all (for an unbiased "
                     "control, leave the block out)"),
    "pace_steps": ("whole number", "at least", 1.0,
                   "how many steps apart the hills are laid"),
    "bias_factor": ("number", "above", 1.0,
                    "the well-tempered factor: the hills shrink as "
                    "exp(-V/kT'), with T' = (factor - 1) T, so near 1 they "
                    "vanish and there is no bias, and below 1 they would "
                    "grow"),
    "force_constant": ("number", "above", 0.0,
                       "how firmly the spring holds, so zero or less is no "
                       "spring"),
    "steps": ("whole number", "at least", 1.0,
              "how many steps the anchor travels over"),
    "to": ("number", "", 0.0, "where the anchor is pulled to"),
    "from": ("number", "", 0.0, "where the anchor starts"),
    "cylinder_radius_nm": ("number", "above", 0.0,
                           "the radius of the funnel's cylinder"),
    "switch_distance_nm": ("number", "above", 0.0,
                           "where the funnel's cone becomes its cylinder"),
    "alpha_rad": ("number", "above", 0.0,
                  "the cone's half-angle, in radians"),
    "kappa": ("number", "above", 0.0,
              "how firmly the wall pushes back"),
    "upper": ("number", "", 0.0, "where the upper wall stands"),
    "lower": ("number", "", 0.0, "where the lower wall stands"),
    "unbounded": ("true or false", "", 0.0,
                  "whether to run without a wall or a funnel"),
    # What each variable's own definition takes. `float()` on text was what
    # used to refuse these, at production's start.
    "q_cutoff": ("number", "above", 0.0,
                 "how close two atoms count as in contact, in nm"),
    "q_beta": ("number", "above", 0.0,
               "how sharply Q's switching function turns over"),
    "q_lambda": ("number", "above", 0.0,
                 "how much a native contact may stretch and still count"),
    "q_min_seq_separation": ("whole number", "at least", 0.0,
                             "how many residues apart two residues must be to "
                             "count as a contact"),
    "coordination_r0": ("number", "above", 0.0,
                        "the distance a coordination number counts within, "
                        "in nm"),
}


def values_no_run_can_use(spec: Any, block: str) -> list[tuple[Any, ...]]:
    """Where a block holds a value this release refuses, each as the path to
    it, for a record being read back. Said rather than raised, so a study
    that already ran is read, reported on and analysed."""
    from fastmdxplora.config.loader import ConfigError

    if not isinstance(spec, dict):
        return []
    found: list[tuple[Any, ...]] = []
    for key in spec:
        try:
            check_biasing_values({key: spec[key]}, block)
        except ConfigError:
            found.append((key,))
        except Exception:  # a record, shaped any way
            return []
    entries = (spec.get("variables") or None) if block == "metadynamics" else None
    for index, entry in enumerate(entries if isinstance(entries, list) else []):
        found.extend(("variables", index, *path)
                     for path in values_no_run_can_use(entry, "variable"))
    for name in ("walls", "funnel"):
        given = spec.get(name)
        if isinstance(given, dict):
            found.extend((name, *path)
                         for path in values_no_run_can_use(given, name))
    return found


def what_the_run_made_of_it(key: Any, value: Any) -> Any:  # noqa: D401
    """What a run did with a value this release refuses, or None where it
    did nothing with it. `pace_steps: 2.7` laid hills every 2 steps."""
    rule = _WHAT_A_VALUE_MUST_BE.get(key) if isinstance(key, str) else None
    if rule is None or rule[0] != "whole number":
        return None
    number = _as_a_number(value)
    if number is None or not math.isfinite(number) or number < rule[2]:
        return None
    if isinstance(value, str) and not _reads_as_an_int(value):
        # `int("5e5")` is what the run does, and it raises there: no run
        # ever read this as a number of steps.
        return None
    return int(number)


def _what_it_is(does: str) -> str:
    """What a setting is, without what the wrong side of its bound would do:
    a width of "abc" is not a width of zero or less."""
    for joint in (", so ", ": at ", ": PLUMED", ", and "):
        if joint in does:
            return does.split(joint)[0]
    return does


def _as_a_number(value: Any) -> float | None:
    """`value` as a number, where the run would read one. YAML gives `1e4`
    and `1.0e4` as text, and the planner's own `float()` reads them, so a
    study that ran is not refused here for how its number is written."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _reads_as_an_int(value: str) -> bool:
    try:
        int(value)
    except (TypeError, ValueError):
        return False
    return True


#: What a reading of a record keeps of a run under, in the block itself.
#: Named here so the key check lets it through; `config.recorded` writes it.
_AS_RECORDED = "_as_recorded"

#: Settings the planner reads as "not given" when they are empty: a wall
#: with only an upper bound, a pull whose start is measured in the
#: structure, a hill width that has its own refusal. Everything else is read
#: with `float(...)`, which an empty value stops.
_EMPTY_IS_NOT_SET: frozenset[str] = frozenset({
    "upper", "lower", "unbounded", "from",
})


def check_biasing_values(spec: Any, block: str, *, where: str = "") -> None:
    """Refuse a value that would stop the run at production's start, or not
    stop it at all. Checked beside the names, while the file is read."""
    from fastmdxplora.config.loader import ConfigError

    if not isinstance(spec, dict):
        return
    for key, value in spec.items():
        rule = _WHAT_A_VALUE_MUST_BE.get(key) if isinstance(key, str) else None
        if rule is None:
            continue
        if value is None:
            # A pull supplies its own `sigma`, but `setdefault` does not
            # replace one given as empty, so only metadynamics reads an
            # empty width as none given (and asks for it by name).
            empty_is_fine = _EMPTY_IS_NOT_SET | (
                {"sigma"} if block in ("metadynamics", "variable",
                                       "later_variable") else set())
            if key in empty_is_fine:
                # Read as not given, and the planner has an answer for that:
                # a wall with one bound, a start measured in the structure.
                continue
            if key == "to":
                raise ConfigError(
                    f"'{where}to' is empty, and a pull needs the value of "
                    "the collective variable to pull towards. Without it "
                    "there is no destination and nothing to steer.",
                    code="config.option.missing_companion",
                    option=f"{where}to")
            raise ConfigError(
                f"'{where}{key}' is empty. Leave it out to take the "
                f"method's own value, or give one: it is {rule[3]}.",
                code="config.option.wrong_type", option=f"{where}{key}",
                expected_type=rule[0], found_type="null")
        kind, side, bound, does = rule
        named = f"{where}{key}"
        if kind == "true or false":
            if not isinstance(value, bool):
                quoted = (" Quoted, it is text, and any text is true, so "
                          "`false` in quotes would turn it on."
                          if isinstance(value, str) else "")
                raise ConfigError(
                    f"'{named}' is true or false, written without quotes, "
                    f"and this one is {value!r}.{quoted} It is {does}.",
                    code="config.option.wrong_type", option=named,
                    expected_type="boolean",
                    found_type=type(value).__name__)
            continue
        number = _as_a_number(value)
        if number is None:
            raise ConfigError(
                f"'{named}' is a {kind}, and this one is {value!r}. It is "
                f"{_what_it_is(does)}. Write it as a number.",
                code="config.option.wrong_type", option=named,
                expected_type=kind, found_type=type(value).__name__)
        if not math.isfinite(number):
            raise ConfigError(
                f"'{named}' is {value!r}, which is not a number the run can "
                f"use. It is {does}.",
                code="config.option.out_of_range", option=named, given=value)
        if kind == "whole number" and isinstance(value, str) and not _reads_as_an_int(value):
            # `int("5e5")` is what the run does, and it fails there.
            raise ConfigError(
                f"'{named}' is written as {value!r}: write it in full, "
                f"{int(number)}. It is {does}.",
                code="config.option.wrong_type", option=named,
                expected_type="whole number", found_type="string")
        if kind == "whole number" and number != int(number):
            raise ConfigError(
                f"'{named}' is a number of steps, and {value!r} is not whole: "
                f"{int(number)} would run and {value!r} would be recorded. It "
                f"is {does}.",
                code="config.option.wrong_type", option=named,
                expected_type="whole number",
                found_type=type(value).__name__)
        if not side:
            continue
        past = number <= bound if side == "above" else number < bound
        if past:
            raise ConfigError(
                f"'{named}' is {value!r}, and it must be {side} "
                f"{bound:g}. It is {does}.",
                code="config.option.out_of_range", option=named, given=value)


def _check_a_hand_written_script(spec: dict[str, Any], where: str) -> None:
    """A `plumed` block that says it is on and gives nothing to run.

    `enabled: true` with no `script`, and `enabled: 'no'` (text, which is
    true), both ran an unbiased study and recorded a biased one.
    """
    from fastmdxplora.config.loader import ConfigError

    enabled = spec.get("enabled")
    if enabled is not None and not isinstance(enabled, bool):
        raise ConfigError(
            f"'{where}enabled' is true or false, and this one is "
            f"{enabled!r}. Quoted, it is text, and any text is true: the run "
            "would be biased by whatever `script` holds, or by nothing.",
            code="config.option.wrong_type", option=f"{where}enabled",
            expected_type="boolean", found_type=type(enabled).__name__)
    script = spec.get("script")
    if script is not None and not isinstance(script, str):
        raise ConfigError(
            f"'{where}script' is the PLUMED input itself or the path of a "
            f".dat file, and this one is {type(script).__name__}.",
            code="config.option.wrong_type", option=f"{where}script",
            expected_type="string", found_type=type(script).__name__)
    if script is not None and not str(script).strip():
        raise ConfigError(
            f"'{where}script' is empty, so there is nothing for PLUMED to "
            "run.",
            code="config.option.missing_companion", option=f"{where}script")
    if enabled and script is None:
        raise ConfigError(
            f"'{where}enabled' is true and no `script` is given, so the run "
            "would be unbiased and recorded as biased. Give the PLUMED input "
            "as `script`, or the path of a .dat file.",
            code="config.option.missing_companion", option=f"{where}script")
    if script is not None and enabled is None:
        # `enabled: false` beside a script is a choice, and a block being
        # written in the Builder is turned on by its first text: only a
        # block that says nothing either way is refused.
        raise ConfigError(
            f"'{where}script' is given and '{where}enabled' is not said, so "
            "the script would not be run and the record would hold it as "
            "though it had been. Say `enabled: true` to run it, or "
            "`enabled: false` to keep it and not run it.",
            code="config.option.missing_companion", option=f"{where}enabled")


def _accepted_in(spec: dict[str, Any], block: str) -> frozenset[str]:
    """What this block takes, which depends on what it is: a two-variable
    block carries the deposition and its variables, and nothing else."""
    if block == "variable":
        # One deposition is written for both variables, from the first
        # entry: height and pace given there are used, and the same words in
        # the second entry would be read into a plan and never written.
        return frozenset(_IN_A_VARIABLE | _DEPOSITION_KEYS)
    if block == "later_variable":
        return _IN_A_VARIABLE
    if block == "plumed":
        return PLUMED_KEYS
    if block == "metadynamics":
        # Two variables under one deposition: the variables carry their own
        # widths and bounds, and what is left at this level is the hills.
        # An empty or absent `variables` is one variable, as the runner
        # reads it, so the whole list is what the block takes.
        return (frozenset(_DEPOSITION_KEYS | {"variables"})
                if spec.get("variables") else METADYNAMICS_KEYS)
    return STEERED_KEYS


def _given_twice_to_a_pair(spec: dict[str, Any]) -> list[Any]:
    """Deposition settings a two-variable block gives at the top level and
    in its first variable as well. The first variable's is what PLUMED is
    given, so the one at the top is read and never used."""
    entries = spec.get("variables") or None
    first = entries[0] if isinstance(entries, list) and entries else None
    if not isinstance(first, dict):
        return []
    return sorted(key for key in _DEPOSITION_KEYS
                  if key in spec and key in first)


def settings_no_method_has(spec: Any, block: str) -> list[tuple[Any, ...]]:
    """Where a block holds a setting the method does not have, each as the
    path to it: ``("height",)``, ``("walls", "kappaa")``,
    ``("variables", 1, "height_kjmol")``.

    One list for the whole block, so a caller taking these out of a record
    takes out the settings themselves rather than whatever contains them,
    and a caller naming them in a report names the one that is wrong.
    """
    if not isinstance(spec, dict):
        return []
    found: list[tuple[Any, ...]] = []
    accepted = _accepted_in(spec, block)
    found.extend((key,) for key in _unknown_in(spec, accepted))
    if block == "plumed":
        return found
    if block == "metadynamics":
        found.extend((key,) for key in _given_twice_to_a_pair(spec))
    entries = (spec.get("variables") or None) if block == "metadynamics" else None
    for index, entry in enumerate(entries if isinstance(entries, list) else []):
        found.extend(
            ("variables", index, *path)
            for path in settings_no_method_has(
                entry, "variable" if index == 0 else "later_variable"))
    for name, inside in (("walls", WALL_KEYS), ("funnel", FUNNEL_KEYS)):
        given = spec.get(name)
        if isinstance(given, dict):
            found.extend((name, key) for key in _unknown_in(given, inside))
    return found


def _unknown_in(spec: dict[str, Any], accepted: "frozenset[str]") -> list[Any]:
    """The keys of `spec` the list does not hold, in a settled order.

    Sorted by how they read, because a record can hold a key that is not a
    string -- YAML reads `1:` as an integer -- and sorting a mixture of
    those raises where the config was meant to be refused. A name beginning
    with an underscore is the pipeline's own, as it is everywhere else in a
    record (`_ligand_protonation`, `_repair_built`): what a run wrote about
    itself, not a setting a person gave.
    """
    return sorted((key for key in spec
                   if key not in accepted and key != _AS_RECORDED),
                  key=str)


def check_biasing_keys(spec: Any, block: str, *, where: str | None = None) -> None:
    """Refuse a setting a biasing block does not have.

    `height: 2.0` was accepted, ignored, and then written into
    `simulation_parameters.json`, `resolved_config.yml` and the report as
    though it had been used, while PLUMED was given the default 1.2. A paper
    written from that report states numbers no run ever simulated. The
    umbrella block has refused this since its own typo was found
    (:func:`fastmdxplora.simulation.umbrella.check_umbrella_keys`); these two
    did not.
    """
    from fastmdxplora.config.loader import ConfigError, _suggest

    if not isinstance(spec, dict):
        return
    said = where if where is not None else (
        f"{block}." if block in ("metadynamics", "steered", "plumed") else "")
    accepted = _accepted_in(spec, block)
    unknown = _unknown_in(spec, accepted)
    meant = _MEANT_INSTEAD.get(
        "steered" if block == "steered" else "metadynamics", {})
    if block == "plumed":
        meant = {"input": "script", "file": "script", "dat": "script",
                 "path": "script", "on": "enabled"}
    if unknown:
        two = block == "metadynamics" and bool(spec.get("variables"))

        def how(key: Any) -> str:
            if key == "funnel" and block in ("variable", "later_variable"):
                return (" (a funnel is built around one ligand coordinate "
                        "and the axis it leaves along; it is not combined "
                        "with a second biased variable)")
            if block == "later_variable" and key in _DEPOSITION_KEYS:
                return (" (one deposition is written for both variables, "
                        "from the first)")
            if two and key == "funnel":
                return (" (a funnel is built around one ligand coordinate "
                        "and the axis it leaves along; it is not combined "
                        "with a second biased variable)")
            if two and key in ("sigma", "walls", "unbounded"):
                return " (each variable keeps its own, inside its entry)"
            if key in meant:
                return f" (did you mean '{meant[key]}'?)"
            if key == "kappa" and block != "steered":
                return (" (it belongs inside 'walls', or inside 'funnel', "
                        "which has one of its own)")
            if key in _BELONGS_INSIDE and block != "steered":
                return f" (it belongs inside '{_BELONGS_INSIDE[key]}')"
            return _suggest(str(key), set(accepted))

        named = ", ".join(f"'{key}'" + how(key) for key in unknown)
        known = [k for k in _BIASING_READING_ORDER if k in accepted]
        in_what = ("a variable of a two-variable metadynamics block"
                   if block in ("variable", "later_variable")
                   else f"the {block} block")
        raise ConfigError(
            f"Unknown setting{'s' if len(unknown) > 1 else ''} in {in_what}: "
            f"{named}. Nothing would use it, and it would be recorded as "
            "though something had. Accepted: "
            + ", ".join(known + sorted(set(accepted) - set(known))) + ".",
            code="simulation.cv.unknown")
    if block == "plumed":
        _check_a_hand_written_script(spec, said)
        return
    twice = _given_twice_to_a_pair(spec) if block == "metadynamics" else []
    if twice:
        raise ConfigError(
            "The metadynamics block gives "
            + ", ".join(f"'{key}'" for key in twice)
            + (" at the top level and in its first variable as well; one "
               "deposition is written for both variables, from the first, "
               "so the one at the top would be read and never used. Give "
               "it in one place."),
            code="config.option.conflicting",
            options=list(twice), context="simulation.metadynamics")
    check_biasing_values(spec, block, where=said)
    entries = (spec.get("variables") or None) if block == "metadynamics" else None
    for index, entry in enumerate(entries if isinstance(entries, list) else []):
        # An entry names one variable, the width of its own hills and its
        # own bounds; the deposition is the block's, read from the first.
        check_biasing_keys(entry, "variable" if index == 0 else "later_variable",
                           where=f"{said}variables[{index}].")
    # And the bounds, whose settings are read only inside them.
    for name, inside in (("walls", WALL_KEYS), ("funnel", FUNNEL_KEYS)):
        given = spec.get(name)
        if given is None:
            continue
        if not isinstance(given, dict):
            raise ConfigError(
                f"The '{name}' block holds its own settings "
                f"({', '.join(sorted(inside))}), and this one is "
                f"{type(given).__name__}. A wall is given as "
                "`walls: {upper: <value>}`, not as a bare value.",
                code="config.option.wrong_type", option=name,
                expected_type="mapping", found_type=type(given).__name__)
        check_biasing_values(given, name, where=f"{said}{name}.")
        strange = _unknown_in(given, inside)
        if strange:
            raise ConfigError(
                f"Unknown setting{'s' if len(strange) > 1 else ''} in the "
                f"{name} block: "
                + ", ".join(f"'{key}'" + _suggest(str(key), set(inside))
                            for key in strange)
                + ". Nothing would use it, and it would be recorded as "
                "though something had. Accepted: " + ", ".join(sorted(inside))
                + ".",
                code="simulation.cv.unknown")
        if name == "walls" and given.get("upper") is None and given.get("lower") is None:
            raise ConfigError(
                f"A '{said}walls' block needs an `upper`, a `lower`, or "
                "both. One with neither is a wall nowhere.",
                code="config.option.missing_companion",
                option=f"{said}walls")
        if name == "walls" and str(spec.get("collective_variable", "")).lower() \
                not in PERIODIC_RANGES:
            # A torsion's walls may wrap: `lower: 2.5, upper: -2.5` holds it
            # near trans, and PLUMED measures the distance to each wall
            # round the circle.
            low, high = given.get("lower"), given.get("upper")
            pair = (_as_a_number(low), _as_a_number(high))
            if None not in pair and pair[0] >= pair[1]:
                raise ConfigError(
                    f"'{said}walls.lower' is {low!r} and "
                    f"'{said}walls.upper' is {high!r}, so the walls leave no "
                    "room between them and the bias has nowhere to go.",
                    code="config.option.conflicting",
                    options=[f"{said}walls.lower", f"{said}walls.upper"])
        if name == "funnel":
            angle = _as_a_number(given.get("alpha_rad"))
            if angle is not None and angle >= math.pi / 2:
                raise ConfigError(
                    f"'{said}funnel.alpha_rad' is {given['alpha_rad']!r}, and "
                    "a cone's half-angle is below pi/2 (1.5708): at pi/2 the "
                    "cone is a half-space and bounds nothing. It is in "
                    "radians, so a value above that is usually degrees "
                    "(0.55 rad is 31.5 degrees).",
                    code="config.option.out_of_range",
                    option=f"{said}funnel.alpha_rad",
                    given=given["alpha_rad"])


#: Variables that take exactly one selection, and what they call it. Where
#: there is only one, `select_atoms` is unambiguous and names it.
_THE_ONE_SELECTION: dict[str, str] = {
    "ligand_distance": "site_selection",
    "membrane_depth": "selection",
    "angle": "selection",
    "torsion": "selection",
    "radius_of_gyration": "selection",
    "q": "selection",
}

#: Variables measured between two groups. `select_atoms` alone cannot say
#: which is which, so these take the suffixed form.
_TWO_GROUPS: frozenset[str] = frozenset({"distance", "coordination"})


def with_general_selection_names(spec: dict[str, Any],
                                 variable: str) -> dict[str, Any]:
    """`select_atoms` translated to whatever this variable calls it.

    Every tool that takes a selection expression has a word for the thing:
    MDAnalysis says ``select_atoms``, MDTraj says ``select``. This package
    had six role-specific spellings and no general one, so a user who knew
    what a selection was still had to look up what it was called here.

    The role names are not going anywhere -- `site_selection` says which
    of two points is being named, which `select_atoms` cannot. This adds
    the general word where it is unambiguous, and refuses it where it is
    not, rather than picking one of two groups and hoping.
    """
    general = spec.get("select_atoms")
    paired = ("select_atoms_a" in spec) or ("select_atoms_b" in spec)
    if general is None and not paired:
        return spec

    resolved = dict(spec)
    for suffixed, role in (("select_atoms_a", "selection_a"),
                           ("select_atoms_b", "selection_b")):
        if resolved.pop(suffixed, None) is not None and role not in spec:
            resolved[role] = spec[suffixed]

    if general is None:
        return resolved
    resolved.pop("select_atoms", None)

    if variable in _TWO_GROUPS:
        raise StudyError(
            f"`{variable}` is defined between two groups, so `select_atoms` "
            "does not say which is which. Name them: `select_atoms_a` and "
            "`select_atoms_b` (or `selection_a` and `selection_b`)."
        , code="simulation.cv.inapplicable_setting")
    role = _THE_ONE_SELECTION.get(variable)
    if role is None:
        raise StudyError(
            f"`{variable}` does not take a selection, so `select_atoms` has "
            "nothing to name here."
        , code="simulation.cv.inapplicable_setting")
    resolved.setdefault(role, general)
    return resolved


def plan_from_config(
    spec: dict[str, Any],
    topology: Any,
    *,
    temperature_K: float = 300.0,
    ligand_resname: str | None = None,
) -> MetadynamicsPlan:
    """Read a metadynamics block and resolve its selections to atoms."""
    import mdtraj as md

    variable = str(spec.get("collective_variable", "")).lower()
    spec = with_general_selection_names(spec, variable)
    if variable not in COLLECTIVE_VARIABLES:
        raise StudyError(
            f"Unknown collective variable {variable!r}. Available: "
            + ", ".join(sorted(COLLECTIVE_VARIABLES))
            + ". Anything else can be biased by writing PLUMED input directly "
            "and passing it as `plumed`."
        , code="simulation.cv.unknown")

    mdtop = (topology if isinstance(topology, md.Topology)
             else md.Topology.from_openmm(topology))

    def select(expression: str, label: str) -> list[int]:
        found = [int(i) for i in mdtop.select(expression)]
        if not found:
            raise StudyError(
                f"The {label} selection {expression!r} matched no atoms, so "
                f"there is nothing to bias. {misread_said(expression)}".rstrip()
            , code="simulation.cv.selection_empty")
        return found

    atoms: dict[str, list[int]] = {}
    if variable in ("ligand_rmsd", "ligand_distance"):
        # `ligand_name` is what the setup block calls this, and a user who
        # named the ligand once should not have to learn a second word for
        # it to bias the thing they named. Both are accepted everywhere.
        resname = (spec.get("ligand_resname") or spec.get("ligand_name")
                   or ligand_resname or detect_ligand(topology))
        if not resname:
            raise StudyError(
                f"{variable} needs a ligand. None was given, and the system "
                "contains either no residue that could be one or more than "
                "one -- which is a question the topology cannot answer. Give "
                "`ligand_resname`."
            , code="simulation.cv.missing_companion")
        atoms["ligand"] = select(resname_selection(resname), "ligand")
        if variable == "ligand_rmsd":
            # As the ligand RMSD analysis has it: fitted on the protein's
            # alpha carbons, measured on the ligand's heavy atoms.
            ligand = atoms["ligand"]
            atoms["ligand"] = [i for i in ligand if mdtop.atom(i).element is None
                               or mdtop.atom(i).element.symbol != "H"] or ligand
            atoms["fit"] = [int(i) for i in mdtop.select("protein and name CA")
                            if int(i) not in set(ligand)]
            if len(atoms["fit"]) < 3:
                raise StudyError(
                    "ligand_rmsd is how far the ligand has moved once the protein "
                    "is fitted onto its starting structure, by its alpha carbons. "
                    f"That needs three, and this system has {len(atoms['fit'])}. "
                    "Bias `ligand_distance`, which needs no fit, or give PLUMED "
                    "input of your own as `plumed`."
                , code="simulation.cv.selection_arity")
        if variable == "ligand_distance":
            site = spec.get("site_selection")
            if not site:
                raise StudyError(
                    "ligand_distance is the distance from the ligand to a site, and "
                    "`site_selection` says where the site is -- the pocket "
                    "residues, usually. Without it there is no second point."
                , code="simulation.cv.missing_companion")
            atoms["site"] = select(str(site), "site")
    elif variable == "distance":
        for name in ("selection_a", "selection_b"):
            expression = spec.get(name)
            if not expression:
                raise StudyError(f"`distance` needs `{name}`.", code="simulation.cv.missing_companion")
            atoms[name] = select(str(expression), name)
    elif variable == "coordination":
        for name in ("selection_a", "selection_b"):
            expression = spec.get(name)
            if not expression:
                raise StudyError(
                    f"`coordination` counts contacts between two groups and "
                    f"needs `{name}`."
                , code="simulation.cv.missing_companion")
            atoms[name] = select(str(expression), name)
    elif variable == "membrane_depth":
        molecule = spec.get("selection") or (
            resname_selection(spec.get("ligand_resname") or ligand_resname)
            if (spec.get("ligand_resname") or ligand_resname) else None)
        if not molecule:
            raise StudyError(
                "`membrane_depth` needs a `selection` for the molecule whose "
                "depth is computed, or a ligand for it to default to."
            , code="simulation.cv.missing_companion")
        atoms["molecule"] = select(str(molecule), "molecule")
        # The bilayer centre is the reference, and it moves: a membrane
        # drifts in the box over a long run, so depth measured against a
        # fixed plane slowly becomes depth against nothing.
        from fastmdxplora.lipids import lipid_selection

        bilayer = spec.get("bilayer_selection") or lipid_selection()
        atoms["bilayer"] = select(str(bilayer), "bilayer")
    elif variable == "angle":
        expression = spec.get("selection")
        if not expression:
            raise StudyError(
                "`angle` needs a `selection` matching exactly three atoms, "
                "which are the angle."
            , code="simulation.cv.missing_companion")
        found = select(str(expression), "angle")
        if len(found) != 3:
            raise StudyError(
                f"An angle is three atoms; {expression!r} matched {len(found)}."
            , code="simulation.cv.selection_arity")
        atoms["angle"] = found
    elif variable == "torsion":
        expression = spec.get("selection")
        if not expression:
            raise StudyError(
                "`torsion` needs a `selection` matching exactly four atoms, "
                "which are the dihedral."
            , code="simulation.cv.missing_companion")
        found = select(str(expression), "torsion")
        if len(found) != 4:
            raise StudyError(
                f"A torsion is four atoms; {expression!r} matched {len(found)}."
            , code="simulation.cv.selection_arity")
        atoms["torsion"] = found
    else:  # radius_of_gyration
        atoms["group"] = select(
            str(spec.get("selection", "protein and name CA")), "group")

    sigma = spec.get("sigma")
    if sigma is None:
        raise StudyError(
            "Metadynamics needs a `sigma`: the width of the hills, in the "
            "units of the variable being biased. It should be roughly the "
            "size of the fluctuations in that variable within a single state "
            "-- around 0.05 nm for a distance or an RMSD, around 0.35 rad for "
            "a torsion. There is no default that is right for an arbitrary "
            "coordinate, and a wrong one either smears the surface flat or "
            "takes forever to fill."
        , code="simulation.cv.missing_companion")

    walls = None
    wall_spec = spec.get("walls")
    if wall_spec:
        walls = Walls(
            upper=(None if wall_spec.get("upper") is None
                   else float(wall_spec["upper"])),
            lower=(None if wall_spec.get("lower") is None
                   else float(wall_spec["lower"])),
            kappa=float(wall_spec.get("kappa", 1000.0)),
        )
        if walls.upper is None and walls.lower is None:
            raise StudyError(
                "A `walls` block needs an `upper`, a `lower`, or both. One "
                "with neither is a wall nowhere."
            , code="simulation.cv.missing_companion")

    funnel = None
    funnel_spec = spec.get("funnel")
    # `is not None`, because an empty block is falsy and would fall straight
    # through to the unbounded check -- answering "you gave no funnel" to
    # somebody who gave one without an axis.
    if funnel_spec is not None:
        if variable != "ligand_distance":
            raise StudyError(
                "A funnel bounds where a ligand goes as it leaves, so it "
                f"applies to ligand_distance and not to {variable}."
            , code="simulation.cv.missing_companion")
        axis = funnel_spec.get("axis_selection")
        if not axis:
            raise StudyError(
                "A funnel needs `axis_selection`: the direction the ligand "
                "leaves by, given as atoms out towards solvent from the site. "
                "Nothing here can work that out, and a funnel pointed the "
                "wrong way blocks the exit instead of following it."
            , code="simulation.cv.missing_companion")
        atoms["funnel_axis"] = select(str(axis), "funnel axis")
        funnel = Funnel(
            axis_selection=str(axis),
            alpha_rad=float(funnel_spec.get("alpha_rad", 0.55)),
            switch_distance_nm=float(
                funnel_spec.get("switch_distance_nm", 1.5)),
            cylinder_radius_nm=float(
                funnel_spec.get("cylinder_radius_nm", 0.1)),
            kappa=float(funnel_spec.get("kappa", 15000.0)),
        )

    # A statement, not a conditional expression: `raise X if cond else None`
    # raises None when the condition is false, which is a TypeError rather
    # than the run proceeding.
    if (variable in ("ligand_distance", "ligand_rmsd")
            and not (walls or funnel)
            and not spec.get("unbounded")):
        raise StudyError(
            f"{variable} without a wall or a funnel will push the ligand out "
            "into bulk solvent, where the landscape is flat and unbounded: "
            "the bias fills a basin that is effectively infinite and the run "
            "never comes back to the question. Give `walls: {upper: <nm>}` to "
            "bound how far it goes, or a `funnel` to bound where it goes as "
            "well -- the second is what makes an absolute binding free energy "
            "recoverable. To proceed without one anyway, say "
            "`unbounded: true`."
        , code="simulation.cv.unbounded")

    if variable == "q":
        atoms["group"] = select(str(spec.get("selection", "protein")), "Q")

    return MetadynamicsPlan(
        collective_variable=variable,
        q_cutoff=float(spec.get("q_cutoff", 0.45)),
        q_beta=float(spec.get("q_beta", 50.0)),
        q_lambda=float(spec.get("q_lambda", 1.8)),
        q_min_seq_separation=int(spec.get("q_min_seq_separation", 4)),
        walls=walls,
        funnel=funnel,
        atoms=atoms,
        sigma=float(sigma),
        height_kjmol=float(spec.get("height_kjmol", DEFAULT_HEIGHT_KJMOL)),
        pace_steps=int(spec.get("pace_steps", DEFAULT_PACE_STEPS)),
        bias_factor=float(spec.get("bias_factor", DEFAULT_BIAS_FACTOR)),
        temperature_K=float(temperature_K),
        coordination_r0=float(spec.get("coordination_r0", 0.3)),
    )


def _q_contact_lines(plan: "MetadynamicsPlan",
                     reference_pdb: str,
                     *, label: str = "cv") -> list[str]:
    """PLUMED for Q, over the same contacts the analysis measures.

    The contact set comes from `analysis.qvalue.native_contact_pairs`, which
    is also what the Q analysis uses. Biasing one set of contacts while
    reporting another would produce a free energy along a coordinate no
    reported number corresponds to, and the disagreement would read as a
    sampling problem rather than a definition problem.

    PLUMED implements this switching function natively as `Q`, citing the
    same paper. Its `R_0` is not a contact distance here: for the Q form it
    only sets where the function is guaranteed to reach one, and PLUMED's
    own documentation says to leave it small, so the value below is a
    tenth of an Angstrom rather than anything physical. `WEIGHT` is 1/|S|
    on every contact, which is what makes the SUM a fraction rather than a
    count.
    """
    import mdtraj as md

    from fastmdxplora.analysis.qvalue import native_contact_pairs

    reference = md.load(reference_pdb)
    pairs, r0 = native_contact_pairs(
        reference,
        ref=0,
        cutoff=plan.q_cutoff,
        min_seq_separation=plan.q_min_seq_separation,
        atom_indices=plan.atoms.get("group"),
    )
    if len(pairs) == 0:
        raise StudyError(
            f"The reference structure {reference_pdb} has no native contacts "
            f"under the criteria in force (cutoff {plan.q_cutoff} nm, "
            f"sequence separation {plan.q_min_seq_separation}), so Q would "
            "be a fraction of nothing. An extended or unfolded reference "
            "does this, and so does a selection that matched one region."
        , code="simulation.reference.unusable")

    weight = 1.0 / len(pairs)
    lines = [
        f"# Q over {len(pairs)} native contacts taken from {reference_pdb}.",
        "# Best, Hummer & Eaton, PNAS 2013, 110, 17874.",
        f"# Native: heavy atoms within {plan.q_cutoff:g} nm there, of residues at least "
        f"{plan.q_min_seq_separation} apart in the structure's order, between chains too.",
        f"{label}: CONTACTMAP ...",
    ]
    for n, ((i, j), d0) in enumerate(zip(pairs, r0), start=1):
        # PLUMED counts atoms from one; mdtraj counts from zero.
        lines.append(
            f"  ATOMS{n}={int(i) + 1},{int(j) + 1} "
            f"SWITCH{n}={{Q R_0=0.01 BETA={plan.q_beta:g} "
            f"LAMBDA={plan.q_lambda:g} REF={d0:.5f}}} "
            f"WEIGHT{n}={weight:.8g}"
        )
    lines.append("  SUM")
    lines.append("...")
    return lines


#: The structure PLUMED reads `ligand_rmsd` against, beside the run.
LIGAND_RMSD_REFERENCE = "ligand_rmsd_reference.pdb"


def references_for(plans: "Iterable[MetadynamicsPlan]", structure: Any,
                   folder: Any) -> dict[str, str]:
    """The reference file of each variable defined against the structure the
    run starts from, by the variable's name; ``folder`` is the run's own."""
    found: dict[str, str] = {}
    for plan in plans:
        if plan.collective_variable == "q":
            found["q"] = str(structure)
        elif plan.collective_variable == "ligand_rmsd":
            found["ligand_rmsd"] = str(write_ligand_rmsd_reference(
                plan, structure, folder))
    return found


def write_ligand_rmsd_reference(plan: "MetadynamicsPlan", structure: Any,
                                folder: Any) -> Path:
    """The atoms `ligand_rmsd` is measured on, as PLUMED reads them.

    PLUMED takes from a reference file which atoms to fit on (occupancy) and
    which to measure (B factor), and wants them in one block. It was handed
    the whole system: it refuses that for its several chains, and would
    otherwise have fitted and measured every atom alike, the water with them.
    """
    fit, ligand = set(plan.atoms["fit"]), set(plan.atoms["ligand"])
    wanted = fit | ligand
    lines: list[str] = []
    index = -1
    with open(structure, encoding="utf-8") as held:
        for line in held:
            if not line.startswith(("ATOM  ", "HETATM")):
                continue
            index += 1
            if index in wanted:
                lines.append(
                    f"ATOM  {_pdb_serial(index + 1)}{line[11:54]}"
                    f"{1.0 if index in fit else 0.0:6.2f}"
                    f"{1.0 if index in ligand else 0.0:6.2f}\n")
    if len(lines) != len(wanted):
        raise StudyError(
            f"{structure} does not hold every atom `ligand_rmsd` is defined on, "
            "so there is no reference to measure it against."
        , code="simulation.reference.unusable")
    path = Path(folder) / LIGAND_RMSD_REFERENCE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines) + "END\n", encoding="utf-8")
    return path


def _pdb_serial(number: int) -> str:
    """An atom's number in a PDB file's five columns, past 99,999 in the
    hybrid-36 form PLUMED reads."""
    if number < 100_000:
        return f"{number:5d}"
    digits = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    value, text = number - 100_000 + 10 * 36 ** 4, ""
    while value:
        value, left = divmod(value, 36)
        text = digits[left] + text
    return text


def _in_one_image(plan: "MetadynamicsPlan", reference_pdb: str) -> list[str]:
    """The PLUMED line that puts the ligand in the protein's periodic copy.

    A barostat moves whole molecules, so the box can part a ligand, or a
    protein's second chain, from the first. PLUMED puts a list of atoms in
    one image each beside the one before; the end of a protein's chain can be
    more than half a box from its ligand, so each piece is placed from the
    placed atom nearest to it in the reference instead.
    """
    import numpy as np

    where: dict[int, Any] = {}
    chain_of: dict[int, str] = {}
    number_of: dict[int, str] = {}
    order = iter(sorted(set(plan.atoms["fit"]) | set(plan.atoms["ligand"])))
    with open(reference_pdb, encoding="utf-8") as held:
        for line in held:
            if line.startswith(("ATOM  ", "HETATM")):
                atom = next(order)
                where[atom] = np.array([float(line[a:a + 8]) for a in (30, 38, 46)])
                chain_of[atom], number_of[atom] = line[21], line[22:27]

    # A new piece wherever the letter changes: past 26 chains they repeat.
    chains: list[list[int]] = []
    for before, atom in zip([None, *plan.atoms["fit"]], plan.atoms["fit"]):
        if before is None or chain_of[before] != chain_of[atom]:
            chains.append([])
        chains[-1].append(atom)
    # Each copy of a ligand by itself: two can be more than half a box apart.
    copies: dict[tuple[str, str], list[int]] = {}
    for atom in plan.atoms["ligand"]:
        copies.setdefault((chain_of[atom], number_of[atom]), []).append(atom)
    placed = list(chains[0])
    entities = [placed[:]]

    def nearest(piece: list[int]) -> tuple[float, int, int]:
        """How far a piece is from what is placed, and the two atoms."""
        here = np.array([where[a] for a in placed])
        apart = np.linalg.norm(
            here[:, None] - np.array([where[a] for a in piece])[None], axis=-1)
        i, k = np.unravel_index(int(np.argmin(apart)), apart.shape)
        return float(apart[i, k]), placed[i], int(k)

    def place(piece: list[int]) -> None:
        _, anchor, k = nearest(piece)
        entities.append([anchor, *piece[k::-1]])
        if piece[k + 1:]:
            entities.append(piece[k:])
        placed.extend(piece)

    for waiting in (chains[1:], list(copies.values())):
        while waiting:
            waiting.sort(key=lambda piece: nearest(piece)[0])
            place(waiting.pop(0))
    return ["WHOLEMOLECULES " + " ".join(
        f"ENTITY{n}={_plumed_list(atoms)}" for n, atoms in enumerate(entities))]


def cv_lines(plan: "MetadynamicsPlan",
             reference_pdb: "str | dict[str, str] | None" = None,
             *, suffix: str = "") -> list[str]:
    """The PLUMED that defines ``cv`` for a plan's collective variable.

    One function, because steered MD needs the same translation and had a
    copy of it -- so a variable added to one arrived in that one only, and
    membrane_depth reached metadynamics while steering fell through to a
    branch expecting a radius of gyration. Both call this now, and a new
    variable reaches every method that biases a coordinate.
    """
    variable = plan.collective_variable
    lines: list[str] = []
    # One file, or each variable's own (:func:`references_for`).
    if isinstance(reference_pdb, dict):
        reference_pdb = reference_pdb.get(variable)

    # Two variables biased in one run each need their own labels, or the
    # second definition of `lig` silently replaces the first and PLUMED
    # biases one coordinate twice. The default suffix is empty, so a
    # single-variable script is unchanged.
    def label(name: str) -> str:
        return f"{name}{suffix}"

    cv = label("cv")
    if variable == "ligand_rmsd":
        if not reference_pdb:
            raise StudyError(
                "ligand_rmsd is computed against a reference structure, and "
                "none was given."
            , code="simulation.reference.unusable")
        # In braces where a space would end the word, for PLUMED.
        named = f"{{{reference_pdb}}}" if " " in str(reference_pdb) else reference_pdb
        lines.extend(_in_one_image(plan, reference_pdb))
        lines.append(f"{cv}: RMSD REFERENCE={named} TYPE=OPTIMAL NOPBC")
    elif variable == "ligand_distance":
        lines.append(f"{label('lig')}: COM "
                     f"ATOMS={_plumed_list(plan.atoms['ligand'])}")
        lines.append(f"{label('site')}: COM "
                     f"ATOMS={_plumed_list(plan.atoms['site'])}")
        lines.append(f"{cv}: DISTANCE "
                     f"ATOMS={label('lig')},{label('site')}")
    elif variable == "distance":
        lines.append(f"{label('a')}: COM "
                     f"ATOMS={_plumed_list(plan.atoms['selection_a'])}")
        lines.append(f"{label('b')}: COM "
                     f"ATOMS={_plumed_list(plan.atoms['selection_b'])}")
        lines.append(f"{cv}: DISTANCE ATOMS={label('a')},{label('b')}")
    elif variable == "coordination":
        lines.append(f"{label('ga')}: GROUP "
                     f"ATOMS={_plumed_list(plan.atoms['selection_a'])}")
        lines.append(f"{label('gb')}: GROUP "
                     f"ATOMS={_plumed_list(plan.atoms['selection_b'])}")
        # A switching function rather than a hard cutoff: a step function has
        # an infinite derivative at the cutoff, and a bias needs a force.
        lines.append(
            f"{cv}: COORDINATION GROUPA={label('ga')} "
            f"GROUPB={label('gb')} "
            f"R_0={plan.coordination_r0:g} NN=6 MM=12")
    elif variable == "membrane_depth":
        lines.append(f"{label('mol')}: COM "
                     f"ATOMS={_plumed_list(plan.atoms['molecule'])}")
        # Against the bilayer's own centre, which moves with it.
        lines.append(f"{label('mem')}: COM "
                     f"ATOMS={_plumed_list(plan.atoms['bilayer'])}")
        lines.append(f"{label('sep')}: DISTANCE "
                     f"ATOMS={label('mem')},{label('mol')} COMPONENTS")
        lines.append(f"{cv}: CUSTOM ARG={label('sep')}.z "
                     "FUNC=z VAR=z PERIODIC=NO")
    elif variable == "q":
        if not reference_pdb:
            raise StudyError(
                "q is the fraction of a reference structure's native "
                "contacts, and no reference structure was given. S is fixed "
                "by that structure, so without one there is no set of "
                "contacts and nothing to bias."
            , code="simulation.cv.missing_companion")
        lines.extend(_q_contact_lines(plan, reference_pdb, label=cv))
    elif variable == "angle":
        lines.append(f"{cv}: ANGLE "
                     f"ATOMS={_plumed_list(plan.atoms['angle'])}")
    elif variable == "torsion":
        lines.append(f"{cv}: TORSION "
                     f"ATOMS={_plumed_list(plan.atoms['torsion'])}")
    else:
        lines.append(f"{cv}: GYRATION "
                     f"ATOMS={_plumed_list(plan.atoms['group'])}")

    return lines


#: The collective variables whose bounds are the variable's own geometry
#: rather than a guess, as ``(GRID_MIN, GRID_MAX, width)``. A PLUMED
#: ``TORSION`` is periodic on [-pi, pi] and cannot leave it.
PERIODIC_RANGES: dict[str, tuple[str, str, float]] = {
    "torsion": ("-pi", "pi", 2.0 * math.pi),
}

#: Variables bounded by their definition, though not periodic. An ``ANGLE``
#: lies in [0, pi]; Q is a weighted mean of switching functions each in
#: (0, 1), with weights summing to one.
DEFINED_RANGES: dict[str, tuple[str, str, float]] = {
    "angle": ("0", "pi", math.pi),
    "q": ("0", "1", 1.0),
}

#: Variables bounded by the periodic cell. PLUMED measures a ``DISTANCE`` by
#: the minimum image, which can be no longer than
#: :func:`longest_minimum_image_nm`; a membrane depth is the z component of
#: one, which in a rectangular cell is at most half its height.
CELL_BOUNDED = frozenset({"distance", "ligand_distance", "membrane_depth"})

#: How much the cell may grow during production beyond the one measured
#: when the bias is attached, after equilibration: a tenth in each length,
#: a third in volume, far past what a liquid at constant pressure does. A
#: box that grows more than that has blown up, and PLUMED stopping the run
#: is then the right answer.
CELL_GROWTH_ALLOWED = 1.10

#: Grid points per sigma. PLUMED's own guidance is a spacing no coarser than
#: half the smallest sigma; five is comfortably inside that and still cheap --
#: a 2-CV torsion grid at sigma 0.35 is 90x90 doubles.
GRID_POINTS_PER_SIGMA = 5

#: The most points a grid may hold, over all its dimensions. PLUMED keeps the
#: bias and its derivative at each, so 2,000,000 is about 50 MB for two
#: variables; a finer one is left to the hill sum rather than filling memory.
GRID_POINTS_ALLOWED = 2_000_000


def longest_minimum_image_nm(box_nm) -> float:
    """The longest distance the minimum image convention can return.

    The minimum image of a separation is its shortest copy, so the longest
    one is the farthest a point can be from every lattice point: the
    farthest vertex of the cell's Voronoi cell (a cube's corner, a rhombic
    dodecahedron's vertex). Found as the vertices of the half-spaces nearer
    the origin than each neighbouring lattice point. Half the longest body
    diagonal bounds it too, but for the dodecahedron a study is built in
    that is half as long again, and the grid would be that much larger.
    """
    import numpy as np
    from scipy.spatial import HalfspaceIntersection

    cell = np.asarray(box_nm, dtype=float)
    shifts = np.array([[i, j, k] for i in (-2, -1, 0, 1, 2)
                       for j in (-2, -1, 0, 1, 2) for k in (-2, -1, 0, 1, 2)
                       if (i, j, k) != (0, 0, 0)], dtype=float)
    images = shifts @ cell
    # x . v <= |v|^2 / 2, as scipy writes a half-space: A x + b <= 0.
    halfspaces = np.hstack([images, -0.5 * np.sum(images * images, axis=1)[:, None]])
    vertices = HalfspaceIntersection(halfspaces, np.zeros(3)).intersections
    return float(np.max(np.linalg.norm(vertices, axis=1)))


def _range_of(plan: "MetadynamicsPlan", box_nm) -> tuple[str, str, float] | None:
    """``(GRID_MIN, GRID_MAX, width)`` for a variable, or None if it has no
    bound the run can know."""
    import numpy as np

    name = plan.collective_variable
    if name in PERIODIC_RANGES:
        return PERIODIC_RANGES[name]
    if name in DEFINED_RANGES:
        return DEFINED_RANGES[name]
    if name == "coordination":
        # Each pair counts at most one, so the sum cannot pass the number
        # of pairs.
        pairs = len(plan.atoms.get("selection_a") or ()) * len(plan.atoms.get("selection_b") or ())
        return ("0", f"{pairs:d}", float(pairs)) if pairs else None
    if name not in CELL_BOUNDED or box_nm is None:
        return None
    if name == "membrane_depth":
        cell = np.asarray(box_nm, dtype=float)
        if not np.allclose(cell - np.diag(np.diag(cell)), 0.0, atol=1e-6):
            return None  # a z component in a sheared cell has no simple bound
        half = 0.5 * float(cell[2][2]) * CELL_GROWTH_ALLOWED
        return (f"{-half:.4f}", f"{half:.4f}", 2.0 * half)
    top = longest_minimum_image_nm(box_nm) * CELL_GROWTH_ALLOWED
    return ("0", f"{top:.4f}", top)


def _grid_keywords(biased: "list[MetadynamicsPlan]", box_nm=None) -> str:
    """``GRID_*`` for a METAD line, when every biased variable has real bounds.

    Without a grid PLUMED evaluates the bias by summing over every hill
    deposited so far, at every step, so the cost per step grows with the
    number of hills and a long run slows without bound. Measured on the
    2-CV torsion run this was found on -- ``PACE=500`` with a 2 fs step,
    so 1,000 hills per nanosecond -- the instantaneous rate fell from 312
    ns/day at 2,000 hills to 272 at 8,000, and ``1/rate = 2.95e-3 +
    9.98e-8 * n_hills`` (R^2 = 0.93) puts 100 ns at about 19 hours where
    the same run on a grid holds its opening rate and takes about 7. The
    displayed estimate does not show this: OpenMM extrapolates the
    cumulative average speed as though it were constant, so it reads low
    all the way and slides upward for the length of the run.

    Only where the bounds are real, because PLUMED stops the run when a
    variable steps outside its grid, and an assumed ceiling would trade a
    slow run for one that dies partway through with a partial HILLS. A
    torsion is periodic; an angle and Q are bounded by definition, and a
    coordination number by its count of pairs. A distance is bounded by the
    periodic cell, since PLUMED measures it by the minimum image, so it is
    gridded once the cell is known (``box_nm``, the cell after
    equilibration, in nm). A ligand RMSD and a radius of gyration have no
    such ceiling. Walls do not make a variable bounded: they are
    restraints, and a soft one is crossed.

    Returns the keywords with a leading space, or an empty string, so the
    caller can concatenate unconditionally.
    """
    ranges = [_range_of(plan, box_nm) for plan in biased]
    if not biased or any(found is None for found in ranges):
        return ""
    mins, maxes, bins = [], [], []
    for plan, (low, high, width) in zip(biased, ranges):
        mins.append(low)
        maxes.append(high)
        # Bins, not spacing: PLUMED derives one from the other, and stating
        # the count keeps the script readable and the test arithmetic exact.
        bins.append(max(
            1, math.ceil(width / (float(plan.sigma) / GRID_POINTS_PER_SIGMA))))
    if math.prod(bin_ + 1 for bin_ in bins) > GRID_POINTS_ALLOWED:
        return ""
    return (f" GRID_MIN={','.join(mins)} GRID_MAX={','.join(maxes)} "
            f"GRID_BIN={','.join(str(bin_) for bin_ in bins)}")


def build_plumed_script(plan: MetadynamicsPlan,
                        reference_pdb: "str | dict[str, str] | None" = None,
                        *, box_nm=None) -> str:
    """The PLUMED input for a plan.

    Written out rather than hidden, because it is the thing that decides what
    the run measures, and somebody checking a result should be able to read
    what was biased without reading this module.
    """
    lines = [
        "# Generated by FastMDXplora from a named collective variable.",
        f"# Biasing: {plan.collective_variable} -- "
        f"{COLLECTIVE_VARIABLES[plan.collective_variable]}",
        "",
    ]

    lines.extend(cv_lines(plan, reference_pdb))
    lines.append("")
    lines.append(
        "metad: METAD ARG=cv "
        f"SIGMA={plan.sigma:g} "
        f"HEIGHT={plan.height_kjmol:g} "
        f"PACE={plan.pace_steps:d} "
        f"BIASFACTOR={plan.bias_factor:g} "
        f"TEMP={plan.temperature_K:g} "
        "FILE=HILLS"
        + _grid_keywords([plan], box_nm)
    )
    if plan.walls:
        lines.append("")
        if plan.walls.upper is not None:
            lines.append(
                f"uwall: UPPER_WALLS ARG=cv AT={plan.walls.upper:g} "
                f"KAPPA={plan.walls.kappa:g}")
        if plan.walls.lower is not None:
            lines.append(
                f"lwall: LOWER_WALLS ARG=cv AT={plan.walls.lower:g} "
                f"KAPPA={plan.walls.kappa:g}")

    if plan.funnel:
        lines.append("")
        lines.append("# Funnel: a cone over the site opening into a cylinder.")
        lines.append("# The ligand's position is split into how far it has")
        lines.append("# gone along the exit axis and how far it is from that")
        lines.append("# axis; the second is bounded by a radius that depends")
        lines.append("# on the first, which is the funnel shape.")
        lines.append(
            f"axpt: COM ATOMS={_plumed_list(plan.atoms['funnel_axis'])}")
        lines.append("axis: DISTANCE ATOMS=site,axpt COMPONENTS")
        lines.append("rel: DISTANCE ATOMS=site,lig COMPONENTS")
        lines.append(
            "proj: CUSTOM ARG=rel.x,rel.y,rel.z,axis.x,axis.y,axis.z "
            "FUNC=(x*a+y*b+z*c)/sqrt(a*a+b*b+c*c) "
            "VAR=x,y,z,a,b,c PERIODIC=NO")
        lines.append(
            "rad: CUSTOM ARG=rel.x,rel.y,rel.z,proj "
            "FUNC=sqrt(max(0,x*x+y*y+z*z-p*p)) VAR=x,y,z,p PERIODIC=NO")
        lines.append(
            f"limit: CUSTOM ARG=proj FUNC=max("
            f"{plan.funnel.cylinder_radius_nm:g},"
            f"{plan.funnel.cylinder_radius_nm:g}+"
            f"({plan.funnel.switch_distance_nm:g}-p)*"
            f"tan({plan.funnel.alpha_rad:g})) VAR=p PERIODIC=NO")
        lines.append("outside: CUSTOM ARG=rad,limit FUNC=r-l VAR=r,l PERIODIC=NO")
        lines.append(
            f"funnel: UPPER_WALLS ARG=outside AT=0 "
            f"KAPPA={plan.funnel.kappa:g}")

    lines.append("")
    # The variable and the bias, every deposition. Without these there is no
    # way to tell afterwards whether the run converged, and a metadynamics run
    # whose convergence cannot be checked has not measured a free energy.
    lines.append(
        f"PRINT ARG=cv,metad.bias STRIDE={plan.pace_steps:d} FILE=COLVAR")
    lines.append(_every_hill_on_disk(plan.pace_steps))
    return "\n".join(lines) + "\n"


def _every_hill_on_disk(pace_steps: int) -> str:
    """The line that has PLUMED write each hill out as it is deposited.

    Last, so it comes after the hill of its step. PLUMED held its last 4 kB,
    some 30 to 45 hills, until the run let go of it, and the surface was
    summed before that; a run that was killed lost them."""
    return f"FLUSH STRIDE={pace_steps:d}"


@dataclass(frozen=True)
class MetadynamicsPair:
    """Two collective variables biased by one deposition.

    Held as two ordinary plans rather than as a plan that grew a second of
    everything. Each variable keeps its own selections, its own sigma and
    its own walls, and the translation to PLUMED is the same function
    called twice with different labels, so a variable added for the
    one-dimensional case arrives here having done nothing.

    The hills are shared: one METAD over both arguments, which is what
    makes the surface two-dimensional rather than two surfaces.
    """

    first: MetadynamicsPlan
    second: MetadynamicsPlan

    @property
    def plans(self) -> tuple[MetadynamicsPlan, MetadynamicsPlan]:
        return (self.first, self.second)

    @property
    def collective_variables(self) -> tuple[str, str]:
        return (self.first.collective_variable,
                self.second.collective_variable)

    def as_record(self) -> dict[str, Any]:
        return {
            "collective_variables": list(self.collective_variables),
            "dimensions": [plan.as_record() for plan in self.plans],
            "height_kjmol": self.first.height_kjmol,
            "pace_steps": self.first.pace_steps,
            "bias_factor": self.first.bias_factor,
            "well_tempered": self.first.bias_factor > 1.0,
            "shared_deposition": (
                "one METAD over both variables, so the hills describe the "
                "surface across them rather than two profiles"),
        }


def plan_pair_from_config(
    spec: dict[str, Any],
    topology: Any,
    *,
    temperature_K: float = 300.0,
    ligand_resname: str | None = None,
) -> MetadynamicsPair:
    """Read a metadynamics block that names two variables.

    The block carries a `variables` list of exactly two entries, each in
    the same shape a one-variable block takes. Deposition settings given at
    the top level apply to both, because they describe the hills and there
    is only one set of those.
    """
    entries = spec.get("variables")
    if not isinstance(entries, list) or len(entries) != 2:
        raise StudyError(
            "A two-variable metadynamics block needs `variables` holding "
            "exactly two entries, each shaped like a one-variable block. "
            f"This one has {0 if entries is None else len(entries)}. "
            "Three or more variables is a study whose surface cannot be "
            "read off a page, and this does not generate it."
        , code="config.option.wrong_type")

    shared = {key: spec[key] for key in
              ("height_kjmol", "pace_steps", "bias_factor")
              if key in spec}

    plans = []
    for entry in entries:
        merged = {**shared, **entry}
        plans.append(plan_from_config(
            merged, topology,
            temperature_K=temperature_K,
            ligand_resname=ligand_resname,
        ))

    for plan in plans:
        if plan.funnel:
            raise StudyError(
                "A funnel restraint is built around one ligand coordinate "
                "and the axis it leaves along, and this generates it as a "
                "wall on that one coordinate. Combining it with a second "
                "biased variable is a study design worth stating "
                "explicitly rather than inferring, so it is refused here: "
                "bias the funnel coordinate alone, or write the PLUMED "
                "input directly."
            , code="simulation.cv.missing_companion")

    return MetadynamicsPair(first=plans[0], second=plans[1])


def build_plumed_script_pair(
    pair: MetadynamicsPair, reference_pdb: "str | dict[str, str] | None" = None, *, box_nm=None
) -> str:
    """The PLUMED input for two variables under one deposition."""
    first, second = pair.plans
    lines = [
        "# Generated by FastMDXplora from two named collective variables.",
        f"# Biasing: {first.collective_variable} -- "
        f"{COLLECTIVE_VARIABLES[first.collective_variable]}",
        f"# Biasing: {second.collective_variable} -- "
        f"{COLLECTIVE_VARIABLES[second.collective_variable]}",
        "",
    ]

    lines.extend(cv_lines(first, reference_pdb, suffix="1"))
    lines.append("")
    lines.extend(cv_lines(second, reference_pdb, suffix="2"))
    lines.append("")
    lines.append(
        "metad: METAD ARG=cv1,cv2 "
        f"SIGMA={first.sigma:g},{second.sigma:g} "
        f"HEIGHT={first.height_kjmol:g} "
        f"PACE={first.pace_steps:d} "
        f"BIASFACTOR={first.bias_factor:g} "
        f"TEMP={first.temperature_K:g} "
        "FILE=HILLS"
        + _grid_keywords([first, second], box_nm)
    )

    for plan, arg in zip(pair.plans, ("cv1", "cv2")):
        if not plan.walls:
            continue
        lines.append("")
        if plan.walls.upper is not None:
            lines.append(
                f"uwall_{arg}: UPPER_WALLS ARG={arg} "
                f"AT={plan.walls.upper:g} KAPPA={plan.walls.kappa:g}")
        if plan.walls.lower is not None:
            lines.append(
                f"lwall_{arg}: LOWER_WALLS ARG={arg} "
                f"AT={plan.walls.lower:g} KAPPA={plan.walls.kappa:g}")

    lines.append("")
    # Both variables and the bias, every deposition. The surface is judged
    # one dimension at a time, and that needs the trajectory of each.
    lines.append(
        "PRINT ARG=cv1,cv2,metad.bias STRIDE="
        f"{first.pace_steps:d} FILE=COLVAR")
    lines.append(_every_hill_on_disk(first.pace_steps))
    lines.append("")
    return "\n".join(lines)
