"""What is worth knowing before a run starts, rather than after.

A run says a great deal about what it is doing: which heterogens it discarded,
that a force field wants hard truncation, that a metal in a site will not be
held there by charge alone. All of it is true and all of it arrives once the
run has begun -- by which point the person who would have changed something
has stopped watching, and on a cluster has gone home.

Most of it is decidable earlier. A structure and a set of settings are enough
to say that this protein has a zinc in a site and these parameters will not
hold it, or that this cutoff wants a bigger box than this padding will make.
Said while somebody is still choosing, the same sentence changes what they do
instead of explaining what already happened.

This is deliberately not a validator. A validator answers "will this run", and
these all describe things that run perfectly well and produce a result worth
doubting. Nothing here refuses anything.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, replace
from typing import Any

#: Metals that sit in a protein site rather than in the solvent. The same list
#: the setup phase warns on, imported rather than repeated: two lists of what
#: counts as a structural metal would drift, and the drift would show as a
#: warning at config time that the run does not repeat, or the reverse.
from fastmdxplora.setup.prepare import STRUCTURAL_METALS

#: Force fields developed with hard truncation, where a switching function
#: moves a run away from the parameterisation rather than towards it.
_NO_SWITCH = ("amber",)


@dataclass(frozen=True)
class Advisory:
    """Something worth knowing, and what to do about it.

    ``setting`` names the field this is about, so an interface can show it
    beside the control rather than in a list somewhere else -- which is the
    whole point of saying it early.
    """

    setting: str
    summary: str
    detail: str
    remedy: str
    #: `unit` for a value that reads as one in another unit.
    about: str = ""

    def as_text(self) -> str:
        return f"{self.summary} {self.detail} {self.remedy}"


def advise(structure: dict[str, Any] | None,
           settings: dict[str, Any] | None = None) -> list[Advisory]:
    """Everything worth saying about this structure and these settings.

    ``structure`` is the report from :func:`gui.structure_info.count_structure`
    or anything shaped like it; ``settings`` is a config's ``setup`` and
    ``simulation`` blocks flattened together. Both may be absent, and what can
    be said falls back to what is known.
    """
    structure = structure or {}
    settings = settings or {}
    found: list[Advisory] = []

    for check in (_a_temperature_in_celsius, _a_cutoff_in_angstrom, _a_padding_in_angstrom,
                  _a_timestep_in_picoseconds, _an_ensemble, _a_metal_in_a_site, _a_box_too_small_for_the_cutoff,
                  _a_switch_the_force_field_does_not_want,
                  _a_ligand_with_no_chemistry, _a_density_never_equilibrated,
                  _a_bilayer_near_or_below_its_transition,
                  _a_bilayer_barely_equilibrated, _a_timestep_too_long,
                  _frames_that_leave_steps_unsaved):
        said = check(structure, settings)
        if said is not None:
            found.append(said)
    return found


def advise_study(config: dict[str, Any],
                 structure: dict[str, Any] | None = None) -> list[Advisory]:
    """What is worth knowing of every run a study makes, once each: a
    system's own block and each value of a sweep read as its run is given
    them. The study's block alone was read, and nothing was said of the 5 fs
    one system gave itself. What is true of some runs only names them.

    ``structure`` is the first system's; of the others' nothing is said that
    needs it."""
    from fastmdxplora.batch.sweep import runs_as_given

    runs = runs_as_given(config)
    first = runs[0][0]
    found: dict[tuple[str, str, str], tuple[Advisory, list[str]]] = {}
    for system, options in runs:
        settings = {**(options.get("setup") or {}), **(options.get("simulation") or {})}
        for one in advise(structure if system == first else None, settings):
            found.setdefault((one.setting, one.summary, one.remedy), (one, []))[1].append(system)
    every = Counter(system for system, _ in runs)
    out = []
    for one, systems in found.values():
        told = Counter(systems)
        if told == every:
            who = ""
        elif all(told[name] == every[name] for name in told):
            who = f"{', '.join(told)}: "
        else:
            who = f"{len(systems)} of the {len(runs)} runs: "
        out.append(replace(one, summary=who + one.summary) if who else one)
    return out


#: Below this (K) a temperature is worth a word: nothing in water is simulated
#: so cold, and 0 to 100 reads as degrees Celsius.
COLD_K = 260.0
#: Past these (nm) a length is worth one: 0.8 to 1.2 is a usual cutoff and 1 to
#: 1.5 a usual padding, so 8 or 10 is one in angstrom.
LONG_CUTOFF_NM = 2.0
LONG_PADDING_NM = 4.0


def _number_given(settings: dict[str, Any], name: str) -> float | None:
    value = settings.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _a_temperature_in_celsius(structure: dict[str, Any],
                              settings: dict[str, Any]) -> Advisory | None:
    """25 passed for a temperature with nothing said, and ran at 25 K."""
    given = _number_given(settings, "temperature_K")
    if given is None or not 0 < given < COLD_K:
        return None
    # 0 to 100 °C is what water is liquid at, and what a person writes.
    remedy = (f"For {given:g} °C, set {given + 273.15:g}." if given <= 100 else
              "For a protein in water, 300 to 310 is usual.")
    return Advisory(
        setting="temperature_K",
        summary=f"{given:g} K is {given - 273.15:.0f} °C.",
        detail=("The temperature is in kelvin. Real water is frozen there, and force fields and "
                "water models were made for room temperature and above."),
        remedy=remedy, about="unit")


def _in_angstrom(settings: dict[str, Any], name: str, longest: float, what: str,
                 usual: str) -> Advisory | None:
    given = _number_given(settings, name)
    if given is None or given <= longest:
        return None
    return Advisory(
        setting=name,
        summary=f"{what} of {given:g} nm is {10 * given:g} Å.",
        detail=(f"Lengths here are in nm, and {usual} is usual. One so long makes the box, and "
                "the time each step takes, many times larger."),
        remedy=(f"For {given:g} Å, set {given / 10:g}. " if given >= 5 else "")
        + "Keep it if it is meant.", about="unit")


def _a_cutoff_in_angstrom(structure: dict[str, Any],
                          settings: dict[str, Any]) -> Advisory | None:
    """10 passed for a cutoff, and made 2.1 million particles of a peptide."""
    if str(settings.get("nonbonded_method") or "").lower() == "nocutoff":
        return None
    return _in_angstrom(settings, "nonbonded_cutoff_nm", LONG_CUTOFF_NM, "A cutoff", "0.9 to 1.2")


def _a_padding_in_angstrom(structure: dict[str, Any],
                           settings: dict[str, Any]) -> Advisory | None:
    return _in_angstrom(settings, "solvent_padding_nm", LONG_PADDING_NM,
                        "A padding of water", "1 to 1.5")


def _a_timestep_in_picoseconds(structure: dict[str, Any],
                               settings: dict[str, Any]) -> Advisory | None:
    """0.002, a timestep as other engines take it, in ps."""
    given = _number_given(settings, "timestep_fs")
    if given is None or not 0 < given < 0.1:
        return None
    return Advisory(
        setting="timestep_fs",
        summary=(f"A timestep of {given:g} fs is {2 / given:,.0f} times shorter than the usual "
                 "2 fs."),
        detail=("Timesteps here are in fs, and one so short takes as many times the steps for "
                "the same length."),
        # 0.05 ps is 50 fs, which nothing survives.
        remedy=(f"For {given:g} ps, set {1000 * given:g}." if 1000 * given <= 5 else
                "Keep it if it is meant."), about="unit")


def _an_ensemble(structure: dict[str, Any], settings: dict[str, Any]) -> Advisory | None:
    """An NMR ensemble: one model is prepared, and the rest are starts."""
    try:
        models = int(structure.get("models") or 1)
    except (TypeError, ValueError):
        return None
    if models < 2 or settings.get("model") is not None:
        return None
    return Advisory(
        setting="model",
        summary=f"This structure holds {models} models.",
        detail=("Setup prepares the first. The others are the same molecule in "
                "other conformations the data allow."),
        remedy=("Name one with `setup.model`, or sweep it for replicas that start "
                "from different structures of the ensemble: the independent starts "
                "a stopping rule asks for."))


def _a_metal_in_a_site(structure: dict[str, Any],
                       settings: dict[str, Any]) -> Advisory | None:
    """A zinc held by histidines will leave, and nothing else will say so."""
    names = {str(n).upper() for n in structure.get("ion_resnames", [])}
    if not names:
        # `count_structure` reports a count without names on some paths, and
        # a count alone cannot tell a structural metal from added salt.
        return None
    structural = sorted(names & STRUCTURAL_METALS)
    if not structural:
        return None
    return Advisory(
        setting="forcefield",
        summary=f"This structure holds {', '.join(structural)}.",
        detail=(
            "A force field holds a metal in place with charge and "
            "Lennard-Jones terms alone. That is enough for a carboxylate "
            "cage and often not for one held by histidines: it can drift out "
            "of its site over a run while the fold stays intact and the RMSD "
            "stays flat, so nothing else reports it."),
        remedy=(
            "If the site is what the study is about, restrain the metal to "
            "its ligands or use a bonded or dummy-atom model, and check the "
            "coordination at the end against the structure it started from."),
    )


def _sphere_setup_keeps(structure: dict[str, Any], settings: dict[str, Any]) -> float | None:
    """The diameter of the sphere, in nm, about the atoms setup would keep of
    the structure's file under these settings; None with no file to read."""
    path = structure.get("path")
    if not path:
        return None
    from fastmdxplora.setup.estimate import estimate_system

    try:
        return 2.0 * estimate_system(path, settings).radius_nm
    except Exception:  # noqa: BLE001 - advice: what cannot be estimated is not judged by it
        return None


def _a_box_too_small_for_the_cutoff(structure: dict[str, Any],
                                    settings: dict[str, Any]) -> Advisory | None:
    """A cutoff longer than half the box means a particle sees its own image.

    Said here in nanometres of padding, because that is the setting somebody
    is looking at. The run computes the box exactly and grows it where it can;
    this is the arithmetic that decides whether it will have to.
    """
    padding = settings.get("solvent_padding_nm")
    cutoff = settings.get("nonbonded_cutoff_nm")
    if cutoff is None:
        # Not stated: the force field's own, as setup will use it.
        from fastmdxplora.setup.forcefields import FALLBACK_CUTOFF_NM, _REGISTRY

        if settings.get("force_field"):
            # An explicit list, read as setup reads it.
            from fastmdxplora.setup.forcefields import nonbonded_scheme

            cutoff = nonbonded_scheme(list(settings["force_field"]), cutoff_nm=None,
                                      use_switching_function=None,
                                      switch_distance_nm=None)[0]
        else:
            choice = _REGISTRY.get(str(settings.get("forcefield") or "auto").lower())
            if choice is None and str(settings.get("forcefield") or "auto").lower() == "auto":
                from fastmdxplora.setup.forcefields import AUTO_FORCEFIELD

                choice = _REGISTRY.get(AUTO_FORCEFIELD)
            cutoff = choice.nonbonded[0] if choice is not None else FALLBACK_CUTOFF_NM
    extents = structure.get("extents_angstrom")
    if (_a_cutoff_in_angstrom(structure, settings) or _a_padding_in_angstrom(
            structure, settings)):
        return None  # Its words would have the box made for it.
    if padding is None or not extents or settings.get("membrane"):
        # A bilayer's box is rectangular and made of whole patches about
        # 6 nm across, so the dodecahedron's arithmetic does not apply.
        return None

    # The box as OpenMM sizes it: the solute's bounding sphere plus the
    # padding, or twice the padding for a solute smaller than that, times the
    # shape's narrowest width per unit size. A capped alanine, 0.9 nm across
    # at 1.2 nm of padding, is a dodecahedron 1.70 nm at its narrowest, as
    # measured. The sphere is of what setup keeps of the file. The longest
    # side stands in for it only where the file is not there to be read: the
    # sphere is wider (0.6 nm for a 20-residue peptide 2.1 nm long), so a box
    # setup built was said to be refused; and a crystal's water, which setup
    # drops, made the side longer, so one too small went unsaid.
    from fastmdxplora.setup.prepare import (
        NARROWEST_WIDTH_PER_SIZE,
        NPT_CONTRACTION_MARGIN,
        padding_that_reaches,
        sized_by_the_padding,
    )

    shape = str(settings.get("box_shape") or "dodecahedron").lower()
    factor = NARROWEST_WIDTH_PER_SIZE.get(shape, 1.0)
    across_nm = _sphere_setup_keeps(structure, settings)
    if across_nm is None:
        across_nm = max(float(x) for x in extents) / 10.0
    if across_nm <= 0.0:
        # No coordinates were read of it (an mmCIF file): nothing to judge.
        return None
    padding = float(padding)
    across = factor * max(across_nm + padding, 2.0 * padding)
    wanted = 2.0 * float(cutoff) * NPT_CONTRACTION_MARGIN
    if across >= wanted:
        return None
    grown = padding_that_reaches(smallest_nm=across, padding_nm=padding,
                                 nonbonded_cutoff_nm=float(cutoff), box_shape=shape)
    grows = (sized_by_the_padding(grown_nm=grown, nonbonded_cutoff_nm=float(cutoff),
                                  box_shape=shape)
             or grown - padding <= 0.5)
    # Up, for the figure said: set as advised, one rounded down warned again.
    grown = math.ceil(grown * 100.0 - 1e-9) / 100.0
    return Advisory(
        setting="solvent_padding_nm",
        summary=(
            f"{padding:g} nm of padding on a solute {across_nm:.1f} nm across "
            f"makes a {shape} about {across:.2f} nm at its narrowest."),
        detail=(
            f"A {cutoff:g} nm cutoff needs the box's narrowest width to be more "
            "than twice that, with room for the barostat to shrink it, or a "
            "particle interacts with its own periodic image. Padding is the "
            "least distance between the solute and that image, not the "
            "distance to the box's wall."),
        remedy=(
            f"Setup will grow the padding to about {grown:.2f} nm by itself, "
            "and say so; set that here to have the config say what runs."
            if grows else
            f"Setup will refuse this: raise the padding to about {grown:.2f} nm, "
            "use a cube, or lower the cutoff to something the force field "
            "still supports."),
    )


def _a_switch_the_force_field_does_not_want(
        structure: dict[str, Any], settings: dict[str, Any]) -> Advisory | None:
    """AMBER is fitted with hard truncation; switching it is not a refinement."""
    forcefield = str(settings.get("forcefield") or "").lower()
    switching = settings.get("use_switching_function")
    if switching is not True or not forcefield:
        return None
    if not any(forcefield.startswith(name) for name in _NO_SWITCH):
        return None
    return Advisory(
        setting="use_switching_function",
        summary=f"{forcefield} is developed with hard truncation.",
        detail=(
            "Its Lennard-Jones parameters were fitted against a cutoff with "
            "no switching function, and the effects of that truncation are "
            "compensated in the rest of them."),
        remedy=(
            "Leave the switch off for this force field. Switching is what "
            "CHARMM wants, at 1.2 nm from 1.0, and it is not a general "
            "improvement."),
    )


def _a_ligand_with_no_chemistry(structure: dict[str, Any],
                                settings: dict[str, Any]) -> Advisory | None:
    """A local structure carries no bond orders, and a ligand needs them.

    Not said of a structure given by PDB identifier, whose ligands' chemistry
    setup fetches from the entry, nor of one setup prepared. It was said of
    both: every caller hands over the file the identifier was fetched into,
    and the check for an identifier read the path, so 181L's benzene was
    said to have no chemistry and the Agent asked for a file it did not need.
    """
    # One bonded to the protein is not asked for: setup refuses it as what it is.
    bonded = set(structure.get("bonded_resnames") or ())
    ligands = [name for name in structure.get("ligand_resnames") or [] if name not in bonded]
    if not ligands or settings.get("ligand"):
        return None
    if structure.get("entry") or structure.get("prepared"):
        return None
    path = str(structure.get("path") or "")
    if not path or len(path.strip()) == 4:
        # Given by identifier, so the chemistry can be looked up.
        return None
    return Advisory(
        setting="ligand",
        summary=(f"{ligands[0]} looks like a ligand and has no chemistry." if len(ligands) == 1
                 else f"{', '.join(ligands)} look like ligands and have no chemistry."),
        detail=(
            "A PDB carries coordinates and element names. Bond orders, "
            "formal charges and aromaticity -- which a force field needs -- "
            "are not in it, and the entry that would settle them is "
            "reachable only for a structure given by identifier."),
        remedy=(
            "Supply the chemistry as an SDF or MOL2 (`setup.ligand`), with the "
            "residue name the structure gives it (`setup.ligand_name`). The "
            "file's coordinates do not matter then: the ligand is placed "
            "where this structure has it. Its protonation does."),
    )


def _a_density_never_equilibrated(structure: dict[str, Any],
                                  settings: dict[str, Any]) -> Advisory | None:
    """Without a barostat the box keeps whatever density solvation made.

    Asks the ensemble as well as the stage length. They were the same
    question while `npt_steps > 0` decided both, and separating them left
    this one behind: a resumed segment with `ensemble: npt` and no
    equilibration gets its barostat, and this still advised that the box
    was stuck at whatever solvation produced.

    Found by a rehearsal on ubiquitin, after the same mistake had already
    been fixed in the runner -- this advisory fires before the simulation
    phase starts, from a different module, so fixing one did not fix the
    other. Two places asking the same outdated question.
    """
    from fastmdxplora.simulation.ensembles import resolve_ensemble

    npt = settings.get("npt_steps")
    if npt is None or int(npt) > 0:
        return None
    if settings.get("resume_from"):
        # A continuation's box is its checkpoint's, which the run before it
        # may have equilibrated, and an NPT stage on it is refused.
        return None
    if resolve_ensemble(settings) == "npt":
        # A barostat acts during production, so the density is equilibrated
        # even though no stage is labelled NPT.
        return None
    return Advisory(
        setting="npt_steps",
        summary="With no NPT stage the box keeps the density solvation gave it.",
        detail=(
            "Solvation leaves a gap around the solute, and in a small box "
            "that gap is a large share of the volume: a solute at 1.0 to 1.2 "
            "nm of padding packs near 0.90 g/mL against water's 1.0. Only a "
            "barostat closes it."),
        remedy=(
            "Give npt_steps a value unless the run is deliberately at fixed "
            "volume. The run reports the density it ended up at either way."),
    )


#: How close above a lipid's main transition a bilayer is still worth a word:
#: fluid, but where the transition a force field reproduces only roughly is a
#: few kelvin away.
NEAR_TRANSITION_K = 6.0


def _a_bilayer_near_or_below_its_transition(
        structure: dict[str, Any], settings: dict[str, Any]) -> Advisory | None:
    """A bilayer below its main transition belongs in the gel phase.

    Below the lipid's main transition the equilibrium is the gel, which a
    simulation reaches, if at all, over far longer than a run, and which
    force fields reproduce less well than the fluid. The area per lipid and
    thickness then describe neither phase. DPPC at the default 300 K is the
    case (41 C transition).
    """
    lipid = str(settings.get("membrane") or "").upper()
    if not lipid:
        return None
    from fastmdxplora.setup.membrane import MAIN_TRANSITION_K

    transition = MAIN_TRANSITION_K.get(lipid)
    if transition is None:
        return None
    temperature = float(settings.get("temperature_K") or 300.0)
    if temperature >= transition + NEAR_TRANSITION_K:
        return None
    celsius = transition - 273.15
    if temperature < transition:
        return Advisory(
            setting="temperature_K",
            summary=(f"{lipid} is below its main transition at {temperature:g} K "
                     f"({transition:g} K, {celsius:.0f} °C)."),
            detail=(
                "Its equilibrium there is the gel phase, which a simulation "
                "reaches, if at all, over far longer than a run, and which "
                "force fields reproduce less well than the fluid: the area "
                "per lipid and thickness describe neither phase."),
            remedy=(
                f"Simulate above {transition + NEAR_TRANSITION_K:g} K, or choose "
                "a lipid that is fluid at this temperature (POPC or DOPC)."),
        )
    return Advisory(
        setting="temperature_K",
        summary=(f"{lipid} at {temperature:g} K is {temperature - transition:.0f} K "
                 f"above its main transition ({transition:g} K)."),
        detail=(
            "The bilayer is fluid, but near a transition a force field "
            "reproduces only roughly, where its area and thickness change "
            "steeply with temperature."),
        remedy=(
            f"Simulate at {transition + NEAR_TRANSITION_K:g} K or above for a "
            "bilayer clear of it, or keep this temperature deliberately."),
    )


#: NPT equilibration under which a bilayer's area has not equilibrated: its area
#: per lipid relaxes over nanoseconds, where water's density takes
#: picoseconds.
BILAYER_NPT_NS = 1.0


def _a_bilayer_barely_equilibrated(
        structure: dict[str, Any], settings: dict[str, Any]) -> Advisory | None:
    """A bilayer's area relaxes over nanoseconds at constant pressure."""
    if not settings.get("membrane"):
        return None
    if settings.get("resume_from"):
        # A piece that carries on from a checkpoint has no equilibration of
        # its own, and an NPT stage on it is refused.
        return None
    timestep = float(settings.get("timestep_fs") or 2.0)
    if settings.get("npt_steps") is not None:
        npt_ns = int(settings["npt_steps"]) * timestep / 1e6
    elif settings.get("npt_duration_ns") is not None:
        npt_ns = float(settings["npt_duration_ns"])
    else:
        npt_ns = 1.0  # the default NPT stage
    if npt_ns >= BILAYER_NPT_NS:
        return None
    return Advisory(
        setting="npt_duration_ns",
        summary=f"{npt_ns:g} ns of NPT equilibration is short for a bilayer.",
        detail=(
            "A bilayer's area per lipid relaxes over nanoseconds at constant "
            "pressure, where water's density takes picoseconds, so production "
            "will begin while the membrane is still equilibrating."),
        remedy=(
            "Give NPT equilibration a few nanoseconds (npt_duration_ns), or "
            "read the area per lipid the membrane analysis reports and "
            "discard the stretch before it levels off."),
    )


def of_a_bilayer_that_ran(lipid: Any, temperature_K: Any, npt_ns: Any,
                          produced: bool = True) -> list[str]:
    """What the two advisories on a bilayer come to for a study that has run,
    said in its report: whoever reads it was not at the terminal. ``npt_ns``
    is the length its record gives, None where it gives none."""
    if not lipid:
        return []
    said = []
    if isinstance(temperature_K, (int, float)):
        gel = _a_bilayer_near_or_below_its_transition(
            {}, {"membrane": lipid, "temperature_K": temperature_K})
        if gel is not None:
            said.append(f"{gel.summary} {gel.detail}")
    # A millionth of 1 ns short is a whole number of steps of 3 fs.
    if isinstance(npt_ns, (int, float)) and npt_ns < BILAYER_NPT_NS - 1e-3:
        said.append(
            f"{npt_ns:g} ns of NPT equilibration is short for a bilayer, whose area per lipid "
            "relaxes over nanoseconds at constant pressure."
            + (" Production began while the membrane was still equilibrating: leave the "
               "stretch before the area per lipid levels off out of every average."
               if produced else ""))
    return said


#: The longest timestep usually stable, by what holds the fastest motions:
#: nothing (1 fs), bonds to hydrogen constrained (2 fs), and hydrogen mass
#: repartitioned as well (4 fs).
STABLE_TIMESTEP_FS = {"none": 1.0, "constrained": 2.0, "repartitioned": 4.0}


def _a_timestep_too_long(structure: dict[str, Any],
                         settings: dict[str, Any]) -> Advisory | None:
    """A timestep longer than its constraints allow passes every check and
    blows up in equilibration: 10 fs was run as "Checks pass" and failed in
    NVT with NaN coordinates."""
    if str(settings.get("integrator") or "").startswith("variable"):
        return None   # it chooses its own step
    try:
        step = float(settings.get("timestep_fs") or 2.0)
    except (TypeError, ValueError):
        return None
    constraints = str(settings.get("constraints") or "HBonds")
    try:
        heavy = float(settings.get("hydrogen_mass_amu") or 0.0) >= 2.5
    except (TypeError, ValueError):
        heavy = False
    if constraints.lower() == "none":
        held, limit = "nothing constrained", STABLE_TIMESTEP_FS["none"]
    elif heavy:
        held, limit = ("bonds to hydrogen constrained and hydrogen mass repartitioned",
                       STABLE_TIMESTEP_FS["repartitioned"])
    else:
        held, limit = (f"bonds constrained (`setup.constraints`: {constraints}) and "
                       "hydrogens at their own mass", STABLE_TIMESTEP_FS["constrained"])
    if step <= limit:
        return None
    remedy = f"Use {limit:g} fs"
    if not heavy and constraints.lower() != "none":
        remedy += (", or repartition hydrogen mass (`setup.hydrogen_mass_amu: 4`) "
                   "for up to 4 fs")
    elif constraints.lower() == "none":
        remedy += ", or constrain bonds to hydrogen (`setup.constraints: HBonds`) for 2 fs"
    return Advisory(
        setting="timestep_fs",
        summary=f"A {step:g} fs timestep is longer than the {limit:g} fs usually stable here.",
        detail=(f"With {held}, the fastest motions left are resolved in too few "
                "steps, and such a run usually blows up, often in equilibration."),
        remedy=remedy + ".")


def _frames_that_leave_steps_unsaved(structure: dict[str, Any],
                                     settings: dict[str, Any]) -> Advisory | None:
    """A trajectory interval that does not divide production writes a frame
    each interval and none for the steps after the last: 500 steps at an
    interval of 300 wrote one frame and left 200 steps unsaved, which no
    check said."""
    interval = settings.get("trajectory_interval_steps")
    if isinstance(interval, bool) or not isinstance(interval, int) or interval < 1:
        return None
    from fastmdxplora.simulation.lengths import DEFAULT_TIMESTEP_FS
    from fastmdxplora.simulation.runner import plan_stages

    try:
        production = plan_stages(
            duration_ns=settings.get("duration_ns"),
            timestep_fs=settings.get("timestep_fs") or DEFAULT_TIMESTEP_FS,
            nvt_steps=None, npt_steps=None,
            production_steps=settings.get("production_steps"),
        )["production_steps"]
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if production < interval or production % interval == 0:
        return None  # longer than production is refused; a divisor is whole
    frames = production // interval
    unsaved = production - frames * interval
    # The divisor of production nearest the interval asked for, over 1.
    divisors = {d for i in range(1, int(production ** 0.5) + 1)
                if production % i == 0 for d in (i, production // i)} - {1}
    fitting = min(divisors, key=lambda d: (abs(d - interval), d), default=None)
    such_as = f", such as {fitting:,}," if fitting and fitting != production else ""
    return Advisory(
        setting="trajectory_interval_steps",
        summary=(f"An interval of {interval:,} steps does not divide the "
                 f"{production:,} steps of production."),
        detail=(f"{frames:,} frame{'' if frames == 1 else 's'} will be written, "
                f"and the last {unsaved:,} steps of production are in none of them."),
        remedy=(f"Give an interval that divides {production:,}{such_as} to keep "
                "the end of the run."))
