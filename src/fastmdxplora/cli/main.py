"""``fastmdx`` command-line entry point.

Subcommands
-----------

  explore / xplore   Run the full pipeline (setup → simulation → analysis → report)
  setup              Run only the setup phase
  simulate           Run only the simulation phase
  analyze            Run only the analysis phase
  report             Run only the report phase
  info               Print environment and component info
  remote             Inspect other machines, reached over SSH

Each per-phase subcommand exposes the phase's own options (e.g.
``--ph`` for setup, ``--duration-ns`` for simulate). The ``explore``
subcommand additionally exposes those same options under per-phase
prefixes (``--setup-ph``, ``--simulate-duration-ns``) so a user can drive
the full pipeline from a single invocation.

Global flags:

  --version, -V
  --cite                 Print the citation and exit
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from contextlib import contextmanager
from typing import Any, Sequence

from fastmdxplora import (
    __author__,
    __citation__,
    __doi__,
    __expansion__,
    __version__,
)
from fastmdxplora.utils.logging import get_logger

logger = get_logger("cli")


# ---------------------------------------------------------------------------
# Phase-option definitions
# ---------------------------------------------------------------------------
# Each entry: (cli_flag_suffix, kwarg_name, argparse-kwargs)
#
# The cli_flag_suffix is appended to "--" for the per-phase subcommands
# (e.g. setup's ``--ph``) and to "--<prefix>-" for the `explore`
# subcommand (e.g. ``--setup-ph``).
#
# The kwarg_name is what gets passed to the phase's run() function.

_SETUP_OPTIONS: list[tuple[str, str, dict[str, Any]]] = [
    ("ph", "ph", {"type": float, "help": "pH for hydrogen placement."}),
    ("protonation-margin", "protonation_margin", {"type": float, "metavar": "UNITS",
        "help": "How close a ligand's pKa may come to the pH before setup "
                "stops rather than choose a charge state. Narrow it only for "
                "a ligand whose protonation you already know."}),
    ("heterogens", "heterogens", {"type": str, "help": "How to treat non-standard residues: auto decides per "
                "component and stops where the structure does not determine "
                "what to simulate; drop removes them all; keep retains them."}),
    ("keep-heterogens", "keep_heterogens", {"action": "store_true", "default": None,
        "help": "Retain non-standard residues. Same as --setup-heterogens keep."}),
    ("keep-water", "keep_water", {"action": "store_true", "default": None,
        "help": "Retain crystallographic waters."}),
    ("fixed-pdb", "fixed_pdb", {"type": str, "metavar": "PATH",
        "help": "Use an already-fixed PDB and skip PDBFixer."}),
    ("forcefield", "forcefield", {"help": "Named force field, resolved to the right XMLs and water "
                "model. 'amber-openff' is the one that takes a ligand."}),
    ("force-field", "force_field", {"nargs": "+", "metavar": "XML",
        "help": "Raw OpenMM XML(s), overriding --forcefield (power users)."}),
    ("ligand", "ligand", {"nargs": "+", "metavar": "FILE",
        "help": "Ligand SDF/MOL2 file(s) (needs --setup-forcefield amber-openff)."}),
    ("ligand-forcefield", "ligand_forcefield", {"type": str, "metavar": "NAME",
        "help": "OpenFF small-molecule force field (e.g. openff-2.2.1)."}),
    ("ligand-name", "ligand_name", {"type": str, "metavar": "NAME",
        "help": "Residue/molecule name for the ligand."}),
    ("ligand-pose", "ligand_pose", {"choices": ["auto", "structure", "file"],
        "help": "Where the ligand starts: the structure's residue of its name "
                "(auto, structure) or its file's own coordinates (file)."}),
    ("ligand-net-charge", "ligand_net_charge", {"type": int, "metavar": "INT",
        "help": "Ligand formal net charge (default: inferred from SDF)."}),
    ("no-ligand-clash-check", "check_ligand_clashes", {"action": "store_false",
        "default": None,
        "help": "Skip the ligand-protein clash check at setup."}),
    ("ligand-clash-threshold-nm", "ligand_clash_threshold_nm", {"type": float,
        "metavar": "NM",
        "help": "Min ligand-protein contact distance in nm."}),
    ("water-model", "water_model", {"type": str, "metavar": "NAME",
        "help": "Water model for Modeller (e.g. 'tip3p', 'tip4pew')."}),
    ("solvent-padding-nm", "solvent_padding_nm", {"type": float,
        "help": "Min distance between solute and box wall in nm."}),
    ("box-shape", "box_shape", {"help": "Periodic box geometry."}),
    ("nonbonded-method", "nonbonded_method", {"help": "Nonbonded method."}),
    ("ion-positive", "ion_positive", {"type": str, "metavar": "ION",
        "help": "Counter-ion cation."}),
    ("ion-negative", "ion_negative", {"type": str, "metavar": "ION",
        "help": "Counter-ion anion."}),
    ("ion-concentration-M", "ion_concentration_M", {"type": float,
        "help": "Target ionic strength in M."}),
    ("temperature-K", "temperature_K", {"type": float,
        "help": "Initial velocity temperature in K."}),
]

_SIMULATION_OPTIONS: list[tuple[str, str, dict[str, Any]]] = [
    ("duration-ns", "duration_ns", {"type": float,
        "help": ("Production length in ns (standard MD convention; equilibration is "
                 "independent). 0 equilibrates and stops, with no production.")}),
    ("nvt-duration-ns", "nvt_duration_ns", {"type": float,
        "help": "NVT equilibration in ns (default: fixed 500 ps regardless of production length)."}),
    ("npt-duration-ns", "npt_duration_ns", {"type": float,
        "help": "NPT equilibration in ns (default: fixed 1 ns regardless of production length)."}),
    ("nvt-steps", "nvt_steps", {"type": int,
        "help": "NVT step count (overrides --nvt-duration-ns)."}),
    ("npt-steps", "npt_steps", {"type": int,
        "help": "NPT step count (overrides --npt-duration-ns)."}),
    ("production-steps", "production_steps", {"type": int,
        "help": "Production step count (overrides --duration-ns)."}),
    ("timestep-fs", "timestep_fs", {"type": float,
        "help": "Integrator timestep in fs."}),
    ("integrator", "integrator", {"help": "Integrator."}),
    ("temperature-K", "temperature_K", {"type": float,
        "help": "Production temperature in K."}),
    ("pressure-bar", "pressure_bar", {"type": float,
        "help": "Barostat pressure in bar, OpenMM-native."}),
    ("pressure-atm", "pressure_atm", {"type": float,
        "help": "Barostat pressure in atm (converted to bar)."}),
    ("friction-per-ps", "friction_per_ps", {"type": float,
        "help": "Langevin friction in 1/ps."}),
    ("platform", "platform", {"help": "OpenMM compute platform. 'auto' tries CUDA, then OpenCL, "
                "then CPU."}),
    ("precision", "precision", {"help": "GPU precision."}),
    ("device-index", "device_index", {"type": str, "metavar": "IDX",
        "help": "GPU device index for multi-GPU machines (e.g. '0' or '0,1')."}),
    ("checkpoint-interval-steps", "checkpoint_interval_steps", {"type": int,
        "help": "Checkpoint (.chk) interval in steps; 0 disables."}),
    ("telemetry-interval", "telemetry_interval", {"type": int,
        "help": "Minimum step interval for live telemetry updates."}),
    ("trajectory-interval-steps", "trajectory_interval_steps", {"type": int,
        "help": "Trajectory (.dcd) frame interval in steps (default: adaptive, ~2000 frames)."}),
    ("random-seed", "random_seed", {"type": int,
        "help": "Integrator random seed (default: not set)."}),
    ("plumed-script", "plumed_script", {"type": str, "metavar": "PATH",
        "help": "Enable PLUMED enhanced sampling with this script (path to a "
                ".dat file or inline text). Requires openmm-plumed."}),
    ("no-minimize", "minimize", {"action": "store_false", "default": None,
        "help": "Skip the energy minimization stage."}),
]

_ANALYSIS_OPTIONS: list[tuple[str, str, dict[str, Any]]] = [
    ("trajectory", "trajectory", {"type": str, "metavar": "PATH",
        "help": "Trajectory file (default: simulation/production.dcd)."}),
    ("topology", "topology", {"type": str, "metavar": "PATH",
        "help": "Topology file (default: simulation/topology.pdb)."}),
    ("saving-interval-ps", "saving_interval_ps", {"type": float, "metavar": "PS",
        "help": "Simulated time between two frames of a --trajectory of your own, in ps, "
                "for a file that does not give it (DCD)."}),
    ("ligand-resname", "ligand_resname", {"type": str, "metavar": "NAME",
        "help": "Residue name of the ligand in a --trajectory of your own, for the "
                "analyses of a ligand and for --scope (default: the ligand setup placed)."}),
    ("analyses", "include", {"nargs": "+", "metavar": "NAME",
        "help": "Subset of analyses to run (e.g. rmsd rmsf rg). Default: all."}),
    ("exclude-analyses", "exclude", {"nargs": "+", "metavar": "NAME",
        "help": "Analyses to skip. Mutually exclusive with --analyses."}),
    ("selection", "selection", {"type": str, "metavar": "EXPR",
        "help": "Default MDTraj atom selection (e.g. 'name CA'). Overrides --scope."}),
    ("scope", "scope", {"help": "Atom scope for analyses. 'solute' is protein plus ligand."}),
    ("stride", "stride", {"type": int,
        "help": "Frame stride for trajectory loading (default 1)."}),
    ("first", "first", {"type": int,
        "help": "First frame to include, counted from 0 among "
                "the frames --stride leaves (default 0)."}),
    ("last", "last", {"type": int,
        "help": "Last frame index (exclusive). Default: full trajectory."}),
    ("dimred-methods", "dimred_methods", {"nargs": "+", "choices": ["pca", "tsne", "umap"],
        "metavar": "METHOD",
        "help": "Dimensionality-reduction methods (e.g. pca)."}),
    ("dimred-components", "dimred_components", {"type": int, "metavar": "N",
        "help": "Number of dimensionality-reduction components (default 2)."}),
    ("cluster-methods", "cluster_methods", {"nargs": "+",
        "choices": ["kmeans", "hierarchical", "dbscan"], "metavar": "METHOD",
        "help": "Clustering methods (e.g. hierarchical)."}),
    ("cluster-n-clusters", "cluster_n_clusters", {"type": int, "metavar": "N",
        "help": "Number of clusters for k-means/hierarchical clustering."}),
    ("cluster-features", "cluster_features", {"choices": ["rmsd", "coordinates"],
        "help": "What clustering compares frames in: rmsd superposes every "
                "pair optimally; coordinates superposes each onto the first "
                "and compares directly."}),
    ("cluster-linkage", "cluster_linkage",
        {"choices": ["ward", "complete", "average", "single"],
         "help": "Hierarchical clustering linkage method."}),
]

_REPORT_OPTIONS: list[tuple[str, str, dict[str, Any]]] = [
    ("title", "title", {"type": str, "metavar": "STR",
        "help": "Report title (default auto-generated from system name)."}),
    ("author", "author", {"type": str, "metavar": "NAME",
        "help": "Author name for the report metadata."}),
    ("no-document", "document", {"action": "store_false", "default": None,
        "help": "Skip the Markdown document."}),
    ("no-slides", "slides", {"action": "store_false", "default": None,
        "help": "Skip the PPTX slide deck."}),
    ("no-bundle", "bundle", {"action": "store_false", "default": None,
        "help": "Skip the project_bundle.zip artifact."}),
    ("no-methods", "include_methods", {"action": "store_false", "default": None,
        "help": "Skip the Methods section in the document."}),
    ("no-reproducibility", "include_reproducibility", {"action": "store_false", "default": None,
        "help": "Skip the Reproducibility section."}),
]


#: Settings the schema declares that deliberately get no flag of their own.
#: Each is reachable, by a flag with a different name or through a structured
#: block a command line cannot express, and the reason is recorded so this
#: does not become a place to hide a setting nobody wired up.
_NO_FLAG_OF_ITS_OWN: dict[str, str] = {
    # A mapping, and a list of blocks, were withheld as things a flag cannot
    # carry. A flag reads a mapping as YAML now, and each item of a list the
    # same way, so `--analyze-options '{cluster: {n_clusters: 5}}'` and
    # `--report-region-highlights '{label: helix, start: 3, end: 7}'` carry
    # them; the config file is still the readable place for either.
    # Named differently on the command line, for the reason given.
    "plumed": "reached by --simulate-plumed-script, which takes a path",
    "force_field": "reached by --setup-forcefield, which resolves a name",
    # Already flags on the dashboard command, without a phase prefix, because
    # that is where somebody sets them.
    "dashboard_ligand_resname": "reached by --dashboard-ligand-resname",
    "dashboard_binding_pocket_cutoff_A":
        "reached by --dashboard-binding-pocket-cutoff-A",
    "dashboard_max_playback_frames":
        "reached by --dashboard-max-playback-frames",
}


class _PercentSafeHelp(argparse.RawDescriptionHelpFormatter):
    """Render help without treating a literal percent as a format spec.

    argparse expands help strings with `%`, so `71% of a cube` in box_shape
    read as a `% o` octal conversion and raised at print_help() time while the
    parser still built. Escaping in the schema is wrong: config/generate.py
    and gui/schema_payload.py print the same text verbatim and would show
    `71%%`, and the interface-parity test requires the stored help to equal
    the schema's byte for byte. So the doubling happens here, at render, and
    nowhere earlier.
    """

    def _get_help_string(self, action):
        return (super()._get_help_string(action) or "").replace("%", "%%")


def _schema_for(phase: str):
    """The schema a CLI verb (or block name) refers to, or None.

    Three functions used to write `PHASE_SCHEMAS.get(_SCHEMA_KEY.get(...))`
    separately, which made `execution` invisible to the flag generator, the
    default reader and the choice reader in the same stroke -- it is a
    top-level block and not a phase, so it is in `all_schemas()` and not in
    `PHASE_SCHEMAS`. One lookup, and adding a block to `all_schemas()` is
    enough to reach all three.
    """
    from fastmdxplora.config.schema import all_schemas

    return all_schemas().get(_SCHEMA_KEY.get(phase, phase))


def _generated_options(phase: str, written: list[tuple]) -> list[tuple]:
    """A flag for every setting the schema declares.

    The flags were listed by hand beside a schema declaring the same settings,
    and the list drifted: twenty-four settings had no flag at all, and of the
    sixty that did, fifty-three carried help text that had fallen behind the
    schema's. Keeping the wording was the argument for the table, and the
    wording was the thing that had rotted -- ``--setup-ph`` said "pH for
    hydrogen placement" where the schema explains that it sets protonation
    states.

    So everything derivable is derived: the help, the type, the accepted
    values, whether it takes a list. What remains in the table is what cannot
    be: a flag deliberately named something other than its setting, and a
    convenience flag that has no setting of its own.
    """
    group = _schema_for(phase)
    if group is None:
        return written

    # The wording comes from the schema even where the table supplied some.
    # Fifty-three of its sixty entries had help that had fallen behind the
    # declaration, which is what a second copy of a sentence does. What the
    # table keeps is the flag name and the argparse mechanics -- how the value
    # is spelled on the command line, not what it means.
    refreshed: list[tuple] = []
    for flag, dest, options in written:
        field = group.get(dest)
        if field is not None and field.help:
            options = dict(options)
            if options.get("action") == "store_false":
                options["help"] = (
                    f"Do not: {field.help[0].lower()}{field.help[1:]}")
            else:
                options["help"] = field.help
        refreshed.append((flag, dest, options))
    written = refreshed

    already = {dest for _flag, dest, _kw in written}
    generated: list[tuple] = []
    for field in group.fields:
        if field.name in already or field.name in _NO_FLAG_OF_ITS_OWN:
            continue
        flag = field.name.replace("_", "-")
        help_text = field.help or f"Set {field.name}."

        if field.type is bool:
            # Both directions, because a setting defaulting to true needs a
            # way off and one defaulting to false needs a way on -- and which
            # it is can change without the flag having to.
            generated.append((flag, field.name, {
                "action": "store_true", "default": None, "help": help_text}))
            generated.append((f"no-{flag}", field.name, {
                "action": "store_false", "default": None,
                "help": f"Do not: {help_text[0].lower()}{help_text[1:]}"}))
            continue

        options: dict[str, Any] = {"help": help_text}
        if field.choices:
            options["choices"] = list(field.choices)
        if field.type is list:
            options["nargs"] = "+"
            options["metavar"] = "VALUE"
            # Each item as the config file would read it, so `--execution-devices
            # 0 1` is a list of numbers and `--setup-chains A B` of names. Read
            # as text before, so the devices arrived as the strings "0" and "1".
            options["type"] = item
        else:
            options["type"] = _parser_for(field.type)
            options["metavar"] = _METAVAR.get(options["type"], "VALUE")
        generated.append((flag, field.name, options))
    return list(written) + generated


from fastmdxplora.refusals import CodedError  # noqa: E402


def number(text: str) -> int | float:
    """A setting the schema lets be whole or not: whole where it is written
    whole. Read as text before, so `--setup-temperature-K 310` reached the
    study as the string "310"."""
    try:
        return int(text)
    except ValueError:
        return float(text)


class NotTheTypeItTakes(CodedError, argparse.ArgumentTypeError):
    """A flag's value that is not the type its setting takes. argparse reports
    it as the flag's error; the code says which refusal it is."""

    default_code = "config.option.wrong_type"


def item(text: str) -> Any:
    """One item of a list setting, read as the config file reads a value."""
    import yaml

    try:
        return yaml.safe_load(text)
    except yaml.YAMLError:
        return text


def mapping(text: str) -> dict[str, Any]:
    """A block of settings, written as a YAML mapping. Read as text before, so
    a block could not be given on the command line at all: what arrived was a
    string, and the validator named its characters as unknown settings."""
    import yaml

    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise NotTheTypeItTakes(
            f"not a mapping: {str(exc).splitlines()[0]}") from exc
    if not isinstance(value, dict):
        raise NotTheTypeItTakes(
            "expects a mapping of settings, as in "
            "'{collective_variable: distance, from: 0.3, to: 1.5}'")
    return value


def _parser_for(kind: Any) -> Any:
    """How the command line reads a value, from the type the schema declares."""
    if kind in (int, float, str):
        return kind
    if kind is dict:
        return mapping
    if isinstance(kind, tuple) and set(kind) <= {int, float}:
        return number
    return str


#: What to call the value in help, by how it is read. Cosmetic, and derived
#: rather than written per flag so a new setting does not need a decision.
_METAVAR = {int: "N", float: "X", str: "TEXT", number: "X", mapping: "YAML"}


# Map: phase -> (options-list, explore-prefix)
_PHASE_SPEC = {
    "setup":      (_SETUP_OPTIONS,      "setup"),
    "simulate":   (_SIMULATION_OPTIONS, "simulate"),
    "analyze":    (_ANALYSIS_OPTIONS,   "analyze"),
    "report":     (_REPORT_OPTIONS,     "report"),
}

# Phase-name aliases used when forwarding options to the orchestrator's
# `options=` dict. CLI says "simulate" / "analyze" but the orchestrator
# uses "simulation" / "analysis".
_PHASE_TO_ORCH = {
    "setup":    "setup",
    "simulate": "simulation",
    "analyze":  "analysis",
    "report":   "report",
}


#: The CLI names a phase for the verb, the schema for the noun.
_SCHEMA_KEY = {
    "setup": "setup", "simulate": "simulation",
    "analyze": "analysis", "report": "report",
}


# Filled in once the schema key is known: the hand-written flags above, plus
# one for every setting they do not cover. Done here rather than in the
# literal because the mapping from a CLI verb to a schema block is declared
# below it.
for _phase in list(_PHASE_SPEC):
    _table, _prefix = _PHASE_SPEC[_phase]
    _PHASE_SPEC[_phase] = (_generated_options(_phase, _table), _prefix)

#: `execution` is not a phase -- it has no subcommand and does not appear in
#: a plan -- so it is not in `_PHASE_SPEC`. It is still a block of the config
#: with four settings, and it had no flag and no form control: writing a file
#: was the only way to reach `mode`, `workers`, `devices` or
#: `continue_on_error`, against a README that says no interface is a subset
#: of another. Generated the same way, attached to the commands that schedule
#: more than one run.
_EXECUTION_OPTIONS = _generated_options("execution", [])


def _schema_defaults(phase: str) -> dict[str, Any]:
    """Every default for a phase, read from the one place they are declared."""
    group = _schema_for(phase)
    if group is None:
        return {}
    return {field.name: field.default for field in group.fields}


def _schema_choices(phase: str) -> dict[str, tuple[str, ...]]:
    """Every accepted-value list for a phase, from the schema that declares it."""
    group = _schema_for(phase)
    if group is None:
        return {}
    return {f.name: f.choices for f in group.fields if f.choices}


def _with_default(help_text: str, kwarg: str, defaults: dict[str, Any]) -> str:
    """Append the schema's default to a help string.

    Written out by hand, a default drifts: the help said pH 7.0 after it had
    moved to 7.4, and named charmm36 after the force field became auto. Someone
    reading --help has no way to tell and no reason to doubt it. So the value
    is taken from the schema, which is where it is decided.
    """
    if kwarg not in defaults:
        return help_text
    default = defaults[kwarg]
    if default is None or isinstance(default, bool):
        # A flag's default is carried by whether passing it turns something on.
        return help_text
    return f"{help_text} Default: {default}.".strip()


def _attach_phase_options(
    parser: argparse.ArgumentParser,
    options: list[tuple[str, str, dict[str, Any]]],
    *,
    prefix: str = "",
    dest_prefix: str = "",
    group_title: str = "options",
    phase: str = "",
) -> None:
    """Attach a phase's options to a parser under an argparse group.

    Parameters
    ----------
    parser : argparse.ArgumentParser
    options : list
        The per-phase option tuples (cli_suffix, kwarg, argparse_kwargs).
    prefix : str
        Prepended to the CLI flag with a dash (e.g. ``prefix="simulate"``
        → ``--simulate-duration-ns``). Empty for per-phase subcommands.
    dest_prefix : str
        Prepended to ``argparse.dest`` to avoid name collisions in
        ``explore``. Same convention as ``prefix`` but with underscores.
    group_title : str
        Title for the argument group (shown in --help).
    """
    # One group per set of related settings, so `--help` reads as sections
    # rather than as thirty-seven flags in declaration order. The grouping is
    # the schema's, which is where the browser gets it too -- two views of one
    # list, rather than two lists that agree until one is edited.
    from fastmdxplora.config.schema import SETTING_GROUPS

    schema_key = _SCHEMA_KEY.get(phase, phase)
    titles = {name: title
              for title, _why, names in SETTING_GROUPS.get(schema_key, ())
              for name in names}
    order = [title for title, _why, _names in SETTING_GROUPS.get(schema_key, ())]
    groups: dict[str, Any] = {}

    def _group_for(kwarg: str):
        """The argument group a setting belongs in, made when first needed."""
        title = titles.get(kwarg)
        if title is None:
            # A convenience flag with no setting of its own -- there is
            # nothing in the schema to have grouped it by.
            stem = (group_title or "").removesuffix(" options")
            heading = f"{stem}: other" if stem else "other"
            return groups.setdefault(heading, parser.add_argument_group(heading))
        # "simulate options" reads badly in front of a group name, and the
        # word carries nothing: every flag is an option.
        stem = (group_title or "").removesuffix(" options")
        heading = f"{stem}: {title.lower()}" if stem else title
        if title not in groups:
            groups[title] = parser.add_argument_group(heading)
        return groups[title]

    defaults = _schema_defaults(phase)
    choices = _schema_choices(phase)
    for cli_suffix, kwarg, argparse_kwargs in sorted(
        options, key=lambda o: (order.index(titles[o[1]])
                                if o[1] in titles else len(order))
    ):
        group = _group_for(kwarg)
        if prefix:
            flag = f"--{prefix}-{cli_suffix}"
            dest = f"{dest_prefix}__{kwarg}"
        else:
            flag = f"--{cli_suffix}"
            dest = kwarg
        argparse_kwargs = dict(argparse_kwargs)
        argparse_kwargs["help"] = _with_default(
            argparse_kwargs.get("help", ""), kwarg, defaults)
        # The accepted values come from the schema too. They were written out
        # here as well, and in the browser, and beside the code that validates
        # them -- four copies of one list, agreeing by nobody having touched
        # them.
        allowed = choices.get(kwarg)
        if allowed and "choices" not in argparse_kwargs:
            argparse_kwargs["choices"] = list(allowed)
        group.add_argument(flag, dest=dest, **argparse_kwargs)


def _harvest_phase_options(
    args: argparse.Namespace,
    options: list[tuple[str, str, dict[str, Any]]],
    *,
    dest_prefix: str = "",
) -> dict[str, Any]:
    """Pull phase options out of parsed args, dropping None values.

    Returns a kwargs-shaped dict ready to splat into the phase's run().
    None values are dropped so the phase falls back to its own DEFAULTS
    table — important because argparse uses None for unset args even
    when the phase's own default is something else.
    """
    out: dict[str, Any] = {}
    for _cli_suffix, kwarg, _ in options:
        dest = f"{dest_prefix}__{kwarg}" if dest_prefix else kwarg
        val = getattr(args, dest, None)
        if val is not None:
            out[kwarg] = val
    return out


#: Flags whose name does not become the option name by dropping the analysis
#: prefix. --analyze-dimred-components reads better than
#: --analyze-dimred-n-components, but the option is n_components, and stripping
#: the prefix produced "components", which no analysis has ever accepted. The
#: flag was therefore ignored in silence.
_OPTION_KEY_OVERRIDES = {
    ("dimred", "dimred_components"): "n_components",
}


def _option_key(analysis: str, flag_key: str) -> str:
    """The option name a CLI flag stands for."""
    override = _OPTION_KEY_OVERRIDES.get((analysis, flag_key))
    if override is not None:
        return override
    return flag_key[len(analysis) + 1:] if flag_key.startswith(f"{analysis}_") else flag_key


def _normalize_analysis_options(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Move CLI analysis-method flags into the nested ``options`` mapping.

    The analysis orchestrator accepts method-specific settings under
    ``options`` (for example ``options.cluster.n_clusters``), while argparse
    naturally harvests flat flags. Keeping this conversion at the CLI
    boundary makes the same options work for both ``analyze`` and prefixed
    ``explore`` flags without changing the Python API.
    """
    out = dict(kwargs)
    nested = {
        "dimred": {
            key: out.pop(key)
            for key in ("dimred_methods", "dimred_components")
            if key in out
        },
        "cluster": {
            key: out.pop(key)
            for key in ("cluster_methods", "cluster_n_clusters",
                        "cluster_linkage", "cluster_features")
            if key in out
        },
    }
    options = dict(out.get("options") or {})
    for name, values in nested.items():
        if values:
            current = dict(options.get(name) or {})
            current.update(
                {_option_key(name, key): value for key, value in values.items()}
            )
            options[name] = current
    if options:
        out["options"] = options
    elif "options" in out:
        out.pop("options")
    return out


# ---------------------------------------------------------------------------
# Parser construction
# ---------------------------------------------------------------------------
def _study_level_args(p: argparse.ArgumentParser) -> None:
    """The three study-level settings the config file carries and the study
    records: how it was written, by which AI model, and its budget. On
    `explore` only: a single-phase command attaches that phase's own
    `agent` field without a prefix, so `--agent` there means the phase's.
    Generated from the schema, as the phase settings are."""
    from fastmdxplora.config.loader import STUDY_LEVEL_KEYS
    from fastmdxplora.config.schema import TOP_LEVEL

    study = p.add_argument_group("study")
    for name in STUDY_LEVEL_KEYS:
        field = TOP_LEVEL.get(name)
        options: dict[str, Any] = {"dest": name, "default": None, "help": field.help}
        if field.choices:
            options["choices"] = list(field.choices)
        options["type"] = _parser_for(field.type)
        options["metavar"] = _METAVAR.get(options["type"], "VALUE")
        study.add_argument("--" + name.replace("_", "-"), **options)


def _common_input_args(p: argparse.ArgumentParser) -> None:
    """Arguments shared by all subcommands that accept a system input.

    The ``system`` flag accepts three forms: ``-s`` (GNU short option),
    ``-system`` (single-dash long, the GROMACS / AMBER / NAMD convention
    MD researchers expect), and ``--system`` (GNU double-dash long). All
    three are equivalent.

    The system value is auto-classified downstream: a path ending in
    ``.pdb`` / ``.cif`` is loaded from disk, a 4-character alphanumeric
    string is fetched from RCSB as a PDB ID, and a longer alphabetic
    string is treated as a one-letter sequence. There is therefore no
    separate ``--pdb-id`` flag — ``--system 1L2Y`` does the right thing.
    """
    src = p.add_argument_group("input")
    src.add_argument(
        "-s", "-system", "--system",
        dest="system",
        metavar="SYSTEM",
        help=(
            "System input: a PDB/CIF file path, a 4-character PDB ID "
            "(e.g. 1L2Y, fetched from RCSB), or a one-letter sequence. "
            "May instead be supplied via --config."
        ),
    )
    src.add_argument(
        "-c", "-config", "--config",
        dest="config",
        metavar="FILE",
        help=(
            "YAML config file capturing the whole run (system, output, "
            "phase selection, per-phase options). Command-line flags "
            "override values in the file. See `fastmdx config`."
        ),
    )
    src.add_argument(
        "--output",
        dest="output_dir",
        metavar="DIR",
        help=(
            "Output directory for project artifacts "
            "(default: ./fastmdxplora_<system>_study_<UTC-timestamp>)."
        ),
    )
    src.add_argument(
        "--verbose",
        action="store_true",
        help="Also stream debug logging to the terminal.",
    )
    # Top-level rather than per-phase, so it is written here rather than
    # generated from the schema alongside the phase settings.
    src.add_argument(
        "--no-explain",
        dest="explain",
        action="store_false",
        default=True,
        help=(
            "Do not say why each step happens. Explanations are on, because "
            "a pipeline that runs silently teaches nothing; turn them off "
            "once the steps are familiar."
        ),
    )
    src.add_argument(
        "--no-defaults",
        dest="no_defaults",
        action="store_true",
        help=(
            "Run without your defaults: the nearest fastmdx-defaults.yml in "
            "the study's folder or a folder above it, which otherwise fills "
            "what the config leaves unset."
        ),
    )
    dash = p.add_argument_group("dashboard")
    dash.add_argument(
        "--dashboard",
        "--live-dashboard",
        dest="dashboard",
        action="store_true",
        default=False,
        help=(
            "Open the local GUI for this output folder before "
            "the workflow starts. Implies live telemetry when simulation runs."
        ),
    )
    dash.add_argument(
        "--dashboard-host",
        default="127.0.0.1",
        help="Dashboard bind address (default: 127.0.0.1).",
    )
    dash.add_argument(
        "--dashboard-port",
        type=int,
        default=8765,
        help="Dashboard port (default: 8765; next free port is used if busy).",
    )
    dash.add_argument(
        "--dashboard-stop-on-complete",
        action="store_true",
        default=False,
        help="Stop the dashboard automatically when the command completes.",
    )
    dash.add_argument(
        "--dashboard-refresh-seconds",
        type=float,
        default=None,
        metavar="SECONDS",
        help="Browser-side telemetry polling interval in seconds (default 3).",
    )
    dash.add_argument(
        "--dashboard-frame-interval",
        type=int,
        default=None,
        metavar="STEPS",
        help="Override simulation telemetry interval used by the live dashboard. "
             "Honored when the workflow is creating a telemetry writer; existing "
             "runs keep their stored value.",
    )
    dash.add_argument(
        "--dashboard-ligand-resname",
        type=str,
        default=None,
        metavar="RESNAME",
        help="Force a ligand residue name for the dashboard ligand tools pane. "
             "Auto-detection is used when omitted.",
    )
    dash.add_argument(
        "--dashboard-binding-pocket-cutoff-A",
        type=float,
        default=None,
        metavar="ANGSTROM",
        help="Default binding-pocket cutoff for the molecular viewer (default 5.0).",
    )
    dash.add_argument(
        "--dashboard-max-playback-frames",
        type=int,
        default=None,
        metavar="FRAMES",
        help="Maximum number of frames of the trajectory the molecular viewer "
             "is sent (default 2000; a system over 5,000 atoms is sent fewer, "
             "ten million atoms times frames at most).",
    )
    dash.add_argument(
        "--dashboard-open-browser",
        action="store_true",
        default=False,
        help="Attempt to open the dashboard URL in the local browser. "
             "Disabled by default for headless / no-display environments.",
    )


def _overwrite_args(p: argparse.ArgumentParser) -> None:
    """How a command runs into a folder that holds what it would write.

    Refused without one of these, and only then: a phase writes freely
    into a new folder, or into a study whose phases before it have run.
    With either, what the phases write and what they leave stale after
    them (a report from the analyses before) is cleared first
    (`fastmdxplora.replaced`).
    """
    group = p.add_mutually_exclusive_group()
    group.add_argument(
        "--force-overwrite",
        "--force",
        dest="force",
        action="store_true",
        help=(
            "Run phases whose output the --output folder already holds: that "
            "output, and the output after it that it was written from, is "
            "removed first. Without this or --rerun such a run is refused."
        ),
    )
    group.add_argument(
        "--rerun",
        dest="rerun",
        action="store_true",
        help=(
            "As --force-overwrite, keeping what it replaces in the study's "
            "previous/<phase> (in place of what was kept there before) "
            "rather than removing it; an analysis only where it finished, "
            "one that did not being removed with previous/ left as it is."
        ),
    )


class _Accumulate(argparse.Action):
    """Add to what is there rather than replacing it.

    With `nargs="+"` argparse replaces on a second use, so `--include
    analysis --include report` runs report alone -- half the request dropped,
    and nothing said. Both spellings work now: repeated flags and a single
    flag with several values mean the same thing, which is what somebody
    typing either of them intends.
    """

    def __call__(self, parser, namespace, values, option_string=None):
        current = list(getattr(namespace, self.dest, None) or [])
        for value in values if isinstance(values, list) else [values]:
            if value not in current:
                current.append(value)
        setattr(namespace, self.dest, current)


#: The file `fastmdx config` writes when not told where.
_CONFIG_FILE = "fastmdxplora.yml"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fastmdx",
        description=(
            f"FastMDXplora: {__expansion__}\n\n"
            "Project-level orchestrator for end-to-end molecular dynamics "
            "studies: setup → simulate → analyze → report."
        ),
        formatter_class=_PercentSafeHelp,
        epilog=(
            "Examples:\n"
            "  fastmdx explore -system protein.pdb\n"
            "  fastmdx xplore --system 1L2Y --simulate-duration-ns 50.0\n"
            "\n"
            "One study, a phase at a time, in one folder:\n"
            "  fastmdx setup -system protein.pdb --ph 6.5 --output run_001\n"
            "  fastmdx simulate --output run_001 --duration-ns 100.0\n"
            "  fastmdx analyze --output run_001 --analyses rmsd rmsf rg\n"
            "  fastmdx report --output run_001 --no-slides\n"
            "\n"
            f"Citation: {__citation__}\n"
        ),
    )
    parser.add_argument(
        "--version",
        "-V",
        action="version",
        version=f"fastmdx {__version__} (FastMDXplora)",
    )
    parser.add_argument(
        "--cite",
        action="store_true",
        help="Print the citation and exit.",
    )

    sub = parser.add_subparsers(
        dest="command",
        metavar="<command>",
        title="commands",
    )

    # ---------- explore / xplore: full pipeline with prefixed flags ----------
    for verb in ("explore", "xplore"):
        ep = sub.add_parser(
            verb,
            help=(
                "Run the full pipeline (setup → simulate → analyze → report)."
                if verb == "explore"
                else "Alias of `explore` (matches the X branding)."
            ),
            description=(
                "Run the full FastMDXplora pipeline end-to-end on the given "
                "system. Use --include-phase or --exclude-phase to run a subset "
                "of phases. "
                "Each phase's flags are available under a per-phase prefix "
                "(--setup-*, --simulate-*, --analyze-*, --report-*)."
            ),
            formatter_class=_PercentSafeHelp,
        )
        _common_input_args(ep)
        _study_level_args(ep)
        ep.add_argument(
            "--sweep", action="append", dest="sweep", metavar="AXIS=VALUES",
            help=(
                "Run the study once for every value of a setting: "
                "--sweep simulation.temperature_K=300,310,320. Give it once "
                "per axis; the runs are every combination. Where a value "
                "holds a comma, write the list in brackets: "
                "--sweep 'setup.ligand=[\"a.sdf\", \"b.sdf\"]'."
            ),
        )
        _overwrite_args(ep)
        ep.add_argument(
            "--rerun-window",
            dest="rerun_windows",
            nargs="+",
            type=int,
            action=_Accumulate,
            metavar="N",
            help=(
                "For an umbrella study that has run: run these windows again "
                "in place, with whatever the config now gives them, keep every "
                "other window, and recombine the free energy. The earlier runs "
                "are moved to superseded/."
            ),
        )
        ep.add_argument(
            "--rerun-force-constant",
            dest="rerun_force_constant",
            type=float,
            metavar="K",
            help=(
                "With --rerun-window: hold the windows named at this force "
                "constant, in kJ/mol per unit of the collective variable "
                "squared (nm^2 for a distance, rad^2 for an angle). Every "
                "other window keeps the one it ran with."
            ),
        )
        # The setting is `include_phase`, so the flag is too. `--include`
        # and `--exclude` still work: they are what every script and every
        # set of notes already says, and breaking them to rename a flag
        # would cost more than the confusion it removes.
        ep.add_argument(
            "--include-phase", "--include",
            dest="include",
            nargs="+",
            action=_Accumulate,
            metavar="PHASE",
            help="Subset of phases to run: setup, simulation, analysis, report.",
        )
        ep.add_argument(
            "--exclude-phase", "--exclude",
            dest="exclude",
            nargs="+",
            action=_Accumulate,
            metavar="PHASE",
            help="Phases to skip (mutually exclusive with --include-phase).",
        )
        ep.add_argument(
            "--no-report",
            action="store_true",
            help="Skip the report phase even if it would otherwise run.",
        )
        ep.add_argument(
            "--dry-run",
            action="store_true",
            help="Print the plan (runs, systems, swept values, output dirs, "
                 "phases) without running anything.",
        )

        # The execution block: how the runs a plan produces are scheduled.
        # Prefixed like the phases, because `--mode` and `--workers` on their
        # own say nothing about which part of the study they belong to.
        _attach_phase_options(
            ep, _EXECUTION_OPTIONS,
            prefix="execution",
            dest_prefix="execution",
            group_title="execution options",
            phase="execution",
        )

        # Per-phase options under per-phase prefix
        for phase, (opts, prefix) in _PHASE_SPEC.items():
            _attach_phase_options(
                ep, opts,
                prefix=prefix,
                dest_prefix=phase,
                group_title=f"{phase} options",
                phase=phase,
            )

    # ---------- per-phase subcommands: phase-specific flags only ----------
    # Each is `explore --include-phase <phase>` with that phase's flags
    # unprefixed, and runs through it (`_cmd_phase`).
    for phase, (opts, _) in _PHASE_SPEC.items():
        pp = sub.add_parser(
            phase,
            help=f"Run only the {phase} phase.",
            description=(
                f"Run only the {phase} phase of the FastMDXplora pipeline: "
                f"`fastmdx explore --include-phase {_PHASE_TO_ORCH[phase]}`, "
                "with this phase's flags unprefixed. Given an --output folder "
                "that holds a study and no system or config, it runs on that "
                "study, from the settings the study recorded."),
            formatter_class=_PercentSafeHelp,
        )
        _common_input_args(pp)
        _overwrite_args(pp)
        _attach_phase_options(pp, opts, group_title=f"{phase} options",
                              phase=phase)
        if phase == "report":
            _share_args(pp)

    info = sub.add_parser(
        "info",
        help="Print FastMDXplora environment information.",
        description=(
            "Print the installed FastMDXplora version, the detected backends "
            "for each phase, and the citation."
        ),
    )
    info.add_argument(
        "--json",
        action="store_true",
        help=("Print the same information as JSON, for a program to read. "
              "This is how `fastmdx remote` learns what a machine has."),
    )

    sel = sub.add_parser(
        "select",
        help="Show which atoms and residues a selection matches.",
        description=(
            "Resolve a selection against a structure and print what it "
            "matches, before a run uses it. A selection that matches the "
            "wrong atoms is not an error and nothing downstream can detect "
            "it, so the way to know is to look."
        ),
    )
    sel.add_argument("expression",
                     help="The selection, e.g. 'resSeq 189 to 195 and name CA'.")
    sel.add_argument("--structure", "--topology", "-s", dest="structure",
                     required=True,
                     help="A PDB, CIF or trajectory topology to resolve against.")
    sel.add_argument("--limit", type=int, default=40,
                     help="How many atoms to list (default 40). 0 lists all.")
    sel.add_argument("--atoms", action="store_true",
                     help="List every matching atom rather than the residues.")

    dif = sub.add_parser(
        "diff",
        help="Show the settings two studies or Configs differ in.",
        description=(
            "Compare two Configs, or the folders two studies were written to, "
            "setting by setting. A phase setting either leaves out is taken at "
            "its default, so a short Config and the full one it resolves to "
            "compare as the same study. Exits 1 where they differ in what they "
            "asked for, 0 where they do not."
        ),
    )
    dif.add_argument("first", metavar="FIRST", help="A Config file or a study folder.")
    dif.add_argument("second", metavar="SECOND", help="A Config file or a study folder.")
    dif.add_argument("--json", action="store_true", help="Print the differences as JSON.")

    scn = sub.add_parser(
        "scene",
        help="Write a view of a study as a scene file (MolViewSpec).",
        description=(
            "Write a view of a study as a MolViewSpec scene (.mvsx): the atoms "
            "shown, at a frame where one is asked, with the study's secondary "
            "structure, colours and selections, opened as it is in any viewer "
            "built on Mol*, such as molstar.org. The scene is written in the "
            "study's scenes folder, and copied where --output says."
        ),
    )
    scn.add_argument("study", metavar="STUDY", help="The study's folder.")
    scn.add_argument("--view", default=None, metavar="NAME",
                     help="A view saved with the study in the GUI (its camera, frame, "
                          "representation, colouring and parts shown).")
    scn.add_argument("--frame", type=int, default=None, metavar="N",
                     help="The frame of the trajectory as the GUI plays it, from 0 "
                          "(default: the view's, else the structure).")
    scn.add_argument("--name", default=None, help="The scene's name (default: the view's, "
                                                  "else 'scene').")
    scn.add_argument("--output", "-o", default=None, metavar="FILE",
                     help="Also copy the scene to this file.")
    scn.add_argument("--no-selections", action="store_true",
                     help="Leave out the selections named in the GUI.")

    mov = sub.add_parser(
        "movie",
        help="Make a movie of a study's frames, as the GUI's Viewer makes one.",
        description=(
            "Make a movie of a study's frames without opening the GUI: the "
            "Viewer renders each frame in a browser with no window (Playwright's "
            "Chromium, or Chrome or Edge), as a view saved with the study shows "
            "it, and ffmpeg on this computer encodes the movie into the study's "
            "movies folder (MP4, or WebM where ffmpeg has no H.264 encoder)."
        ),
    )
    mov.add_argument("study", metavar="STUDY", help="The study's folder.")
    mov.add_argument("--view", default=None, metavar="NAME",
                     help="A view saved with the study in the GUI (default: the Viewer as "
                          "it opens).")
    mov.add_argument("--representation", default=None,
                     choices=["cartoon", "backbone", "sticks", "ballAndStick", "lines",
                              "surface", "spacefill"], help="How the protein is represented.")
    mov.add_argument("--colour", "--color", default=None, metavar="COLOUR",
                     help="chain, spectrum, residue, element, secondary_structure, "
                          "monochrome, or a per-residue result as result:<analysis>.")
    mov.add_argument("--superposed", default=None, choices=["none", "backbone", "pocket"],
                     help="Fit the frames on this.")
    mov.add_argument("--from", dest="first", type=int, default=None, metavar="N",
                     help="The first frame, from 0 (default 0).")
    mov.add_argument("--to", dest="last", type=int, default=None, metavar="N",
                     help="The last frame (default the last); before --from, the movie "
                          "plays backwards.")
    mov.add_argument("--every", type=int, default=1, metavar="N",
                     help="Every Nth frame (default 1).")
    mov.add_argument("--between", type=int, default=0, choices=[0, 1, 3, 7],
                     help="Frames put in between each two, each atom moved in a straight "
                          "line: smoother, not more simulation (default 0).")
    mov.add_argument("--fps", type=int, default=24, choices=[10, 15, 24, 25, 30, 60],
                     help="Frames a second (default 24).")
    mov.add_argument("--size", default="1920x1080",
                     choices=["1280x720", "1920x1080", "3840x2160"],
                     help="Width x height in pixels (default 1920x1080).")
    mov.add_argument("--turn", action="store_true",
                     help="Turn the camera once about the screen's vertical over the movie.")
    mov.add_argument("--no-time", action="store_true",
                     help="Leave out each frame's simulated time.")
    mov.add_argument("--name", default="movie", help="The movie's name (default 'movie').")

    gui = sub.add_parser(
        "gui",
        help="Open the FastMDXplora graphical interface in a browser.",
        description=(
            "Serve the local FastMDXplora GUI: build and save a study "
            "configuration, launch a run locally, watch live telemetry, view "
            "the structure and trajectory, and browse results. Binds to "
            "127.0.0.1 by default."
        ),
    )
    gui.add_argument(
        "--output",
        default=None,
        metavar="DIR",
        help=(
            "Output directory to open. Defaults to the current directory, "
            "which is the right choice when you are designing a new study."
        ),
    )
    gui.add_argument("--demo", nargs="?", const=".", default=None, metavar="DIR",
                     help="Copy the demo study, trypsin with benzamidine (3PTB), "
                          "finished, into DIR (default: the current folder) and "
                          "open it. Fetched the first time (about 11 MB) and saved "
                          "in the cache, once it is published; it is not yet "
                          "for 2.6.2.")
    gui.add_argument("--open", default=None, metavar="SOURCE",
                     help="Open a shared study: its DOI (10.5281/zenodo.N), its Zenodo "
                          "address, or the archive's file. Every file is checked against "
                          "its SHA-256 before it opens. See docs/sharing.md.")
    gui.add_argument("--open-into", default=None, metavar="DIR",
                     help="With --open: the folder the study is unpacked into (default: "
                          "the current folder).")
    gui.add_argument("--open-most-gb", type=float, default=None, metavar="GB",
                     help="With --open: the largest archive downloaded and opened "
                          "(default: 2).")
    gui.add_argument("--host", default="127.0.0.1",
                     help="Bind address (default: 127.0.0.1).")
    gui.add_argument("--port", type=int, default=8765,
                     help="Port to serve on (default: 8765).")
    gui.add_argument("--no-browser", action="store_true",
                     help="Do not open a browser window automatically.")
    gui.add_argument("--ligand-resname", type=str, default=None, metavar="RESNAME",
                     help="Force a ligand residue name for the ligand tools.")
    gui.add_argument("--binding-pocket-cutoff-A", type=float, default=None,
                     metavar="ANGSTROM",
                     help="Binding-pocket cutoff used by the viewer.")
    gui.add_argument("--accent", default=None, type=str.lower,
                     choices=("cyan", "blue", "violet", "magenta", "graphite"),
                     help="The interface's accent for everyone it serves, and for "
                          "the reports of the studies it starts on this machine "
                          "(default: FASTMDX_ACCENT if set, else cyan). A "
                          "person's own choice, in the settings, comes first.")
    hosted = gui.add_argument_group(
        "serving it to someone else",
        "For a service that runs the GUI for other people, behind a proxy "
        "that signs them in. The proxy adds a secret to every request, read "
        "here from FASTMDX_PROXY_SECRET; requests without it are refused. "
        "See docs/hosting.md.")
    hosted.add_argument("--hosted", action="store_true",
                        help="Serve through a signing-in proxy: answer only "
                             "requests carrying its secret, under the names "
                             "given with --allowed-host, inside --workspace.")
    hosted.add_argument("--workspace", default=None, metavar="DIR",
                        help="With --hosted: the one folder the GUI reads and "
                             "writes. New studies go here, and nothing outside "
                             "it is opened. Default: the current directory.")
    hosted.add_argument("--allowed-host", action="append", default=[],
                        metavar="NAME",
                        help="With --hosted: a name the proxy serves this GUI "
                             "under, such as app.example.org. Repeat for more.")
    hosted.add_argument("--account-url", default="", metavar="PATH",
                        help="With --hosted: the service's own page for the "
                             "person, linked from the sidebar, as a path on "
                             "the same site, such as /account/.")
    hosted.add_argument("--product-name", default="", metavar="NAME",
                        help="With --hosted: the service's name, shown at the "
                             "top of the sidebar and in the window's title in "
                             "place of FastMDXplora's.")
    hosted.add_argument("--product-tagline", default="", metavar="TEXT",
                        help="With --hosted: the line under the service's "
                             "name. Default: none with --product-name, "
                             "FastMDXplora's own without.")
    hosted.add_argument("--product-logo", default="", metavar="FILE",
                        help="With --hosted: the service's logo (PNG, JPEG, GIF, "
                             "WebP, ICO or SVG, at most 256 KiB), shown as the "
                             "tab's icon and the avatar in place of the lab's.")
    hosted.add_argument("--runs-url", default="", metavar="PATH",
                        help="With --hosted: the service's page that runs a "
                             "study on its compute, as a path on the same "
                             "site, such as /runs. The builder then offers "
                             "Run on a GPU, which saves the config in the "
                             "workspace and opens that page with it.")
    hosted.add_argument("--memory-dir", default="", metavar="DIR",
                        help="With --hosted: the folder the Agent's memory of "
                             "this GUI's person is kept in (or "
                             "FASTMDX_MEMORY_DIR). Learning from chats starts "
                             "off there, until the person turns it on. Without "
                             "this or --memory-store, the Agent keeps no memory.")
    hosted.add_argument("--memory-store", default="", metavar="NAME",
                        help="With --hosted: a memory store an installed package "
                             "offers (entry points in fastmdxplora.memory_stores), "
                             "in place of --memory-dir (or FASTMDX_MEMORY_STORE).")


    resume = sub.add_parser(
        "resume",
        help="Carry a study that stopped part-way on to the end of its plan.",
        description=(
            "Read how far a study got and do what is left: nothing if it "
            "finished; the analyses and report if production did; the rest "
            "of production from its last sealed checkpoint if production "
            "had begun; the whole study again if it had not. A study that "
            "stopped with a refusal is not run again, since that was its "
            "answer. Running this twice does the work once, so a service "
            "can run it every time a job restarts. A job restarted on "
            "another node or in another container finds the study's "
            "process recorded there, which cannot be asked from here: it "
            "is refused until that record has been quiet for an hour, or "
            "run with --taken-over once that process has ended."
        ),
    )
    resume.add_argument("study", metavar="STUDY",
                        help="The study folder, as given to --output when it ran.")
    resume.add_argument("--taken-over", action="store_true",
                        help="Carry on a study whose process was recorded on another "
                             "machine or container, which cannot be asked from here, "
                             "without waiting for its records to be quiet for an hour: "
                             "for when you know that process has ended. A process on "
                             "this machine still refuses it. The GUI never runs this.")
    resume.add_argument("--json", action="store_true",
                        help="Print the outcome as one line of JSON, for a program to read.")

    # ---------- mcp: the same, for an AI app --------------------------------
    mc = sub.add_parser(
        "mcp",
        help="Serve FastMDXplora to an AI app over the Model Context Protocol.",
        description=(
            "Let an AI app that speaks MCP (an AI chat app, an AI coding tool, "
            "an AI agent your lab builds) design, check, run and read studies in one "
            "workspace folder. The AI app starts this command itself and talks "
            "to it over standard input and output; it is not run by hand. The "
            "AI app's model writes a study's config and the validator judges "
            "it; the optional ask_agent tool has the FastMDXplora Agent write "
            "it instead, with the AI app's model where the AI app lends it, "
            "and otherwise the AI model `fastmdx agent model` chose, on your "
            "own API key. A study runs only from a config the validator "
            "accepted and whose plan was checked, with your go-ahead where "
            "your AI app can ask for it, and its own approval of the call "
            "where it cannot."
        ),
    )
    mc.add_argument("--workspace", default=None, metavar="DIR",
                    help="The one folder the AI app's tools read and write: "
                         "studies are written here, and nothing outside it is "
                         "opened. Default: the current directory.")
    mc.add_argument("--read-only", action="store_true",
                    help="Offer no tool that starts or stops a study: the "
                         "AI app can still write and check configs, and "
                         "read studies, but runs nothing.")

    # ---------- agent: write a study from a sentence ------------------------
    ag = sub.add_parser(
        "agent",
        help="Write a study from a sentence, using an AI model you choose.",
        description=(
            "Describe a study in plain language and get a config. The "
            "config goes through the same validation as one written by "
            "hand, so a refusal here is the refusal you would have got "
            "anyway -- the agent cannot ask for something the software "
            "will not do. Run `fastmdx agent model` once to choose an AI model; "
            "nothing else in FastMDXplora needs one."
        ),
        formatter_class=_PercentSafeHelp,
    )
    ag.add_argument(
        "request",
        nargs="?",
        metavar="REQUEST",
        help=(
            "What the study should do, in plain language. The word `model` "
            "shows the AI model in use and chooses one instead; the word "
            "`memory` lists what the Agent remembers of you. With none, "
            "opens the agent panel."
        ),
    )
    remembered = ag.add_argument_group(
        "what the Agent remembers of you (`fastmdx agent memory`)",
        "Short lines about you and how you work, told to the Agent with each "
        "message, kept in agent_memory.md in your settings folder. Open that "
        "file in any editor, or use these. See docs/agent.md.")
    remembered.add_argument("--add", dest="memory_add", metavar="TEXT", default=None,
                            help="Add a line, such as \"You are new to molecular dynamics.\"")
    remembered.add_argument("--forget", dest="memory_forget", metavar="N", default=None,
                            help="Remove line N, as the list numbers it.")
    remembered.add_argument("--change", dest="memory_change", nargs=2, metavar=("N", "TEXT"),
                            default=None, help="Put new words in line N.")
    remembered.add_argument("--undo", dest="memory_undo", action="store_true",
                            help="Undo the last change not undone yet.")
    remembered.add_argument("--clear", dest="memory_clear", action="store_true",
                            help="Remove every line, told or not, asked first; your own "
                                 "notes in the file stay.")
    remembered.add_argument("--yes", dest="memory_yes", action="store_true",
                            help="With --clear: do not ask (for a script).")
    switch = remembered.add_mutually_exclusive_group()
    switch.add_argument("--on", dest="memory_use", action="store_const", const=True,
                        default=None, help="Tell the Agent the memory (the default).")
    switch.add_argument("--off", dest="memory_use", action="store_const", const=False,
                        help="Tell the Agent nothing of it; the lines stay.")
    remembered.add_argument("--learn-from-chats", dest="memory_learn", choices=("on", "off"),
                            default=None,
                            help="Whether the Agent adds to it from what you write to it.")
    ag.add_argument(
        "-f", "-file", "--file",
        dest="request_file",
        metavar="FILE",
        help=(
            "Read the request from a file instead. For anything longer "
            "than a shell quote comfortably holds."
        ),
    )
    ag.add_argument(
        "-o", "--output",
        dest="agent_output",
        metavar="FILE",
        help=(
            "Write the config here instead of printing it. The config is "
            "printed either way; this also saves it."
        ),
    )
    ag.add_argument(
        "--phases",
        metavar="PHASES",
        default="setup,simulation",
        help=(
            "Which phases to describe to the AI model (default: "
            "setup,simulation). Fewer is a cheaper call and a smaller "
            "space to go wrong in."
        ),
    )
    mode = ag.add_mutually_exclusive_group()
    mode.add_argument(
        "--assisted",
        dest="agent_mode",
        action="store_const",
        const="assisted",
        help=(
            "Seeker (built-in, assisted): draft the study and stop, so you "
            "see it before it runs. The default, and the only one that needs "
            "no further decision."
        ),
    )
    mode.add_argument(
        "--autonomous",
        dest="agent_mode",
        action="store_const",
        const="autonomous",
        help=(
            "Ranger (built-in, autonomous): draft the study and run it "
            "without showing it to you first. Refused without a cost "
            "estimate: approving five days is a decision, approving an "
            "unknown duration is not."
        ),
    )
    mode.add_argument(
        "--unvalidated",
        dest="agent_mode",
        action="store_const",
        const="unvalidated",
        help=(
            "Outside the schema, not one of the modes: work outside this "
            "schema, so nothing checks the result and every file says so. "
            "Specified and not yet built."
        ),
    )
    ag.set_defaults(agent_mode="assisted")
    ag.add_argument(
        "--budget-hours",
        type=float,
        metavar="HOURS",
        help=(
            "The most GPU time an unattended study may spend. Required by "
            "--autonomous, which runs without showing you the config: a "
            "budget is the only thing left that can stop it. Checked after "
            "setup, which is when the solvated particle count -- and so "
            "the cost -- is first known."
        ),
    )
    ag.add_argument("--host", default="127.0.0.1",
                    help=("Bind address for the panel (default: 127.0.0.1). "
                          "Anything else disables the endpoints that read "
                          "the filesystem or spend an API key; every bind "
                          "answers only the printed address, which carries "
                          "the launch's key."))
    ag.add_argument("--port", type=int, default=8765,
                    help="Port to serve the panel on (default: 8765).")
    ag.add_argument("--no-browser", action="store_true",
                    help="Serve the panel without opening a browser.")
    ag.add_argument(
        "--attempts",
        type=int,
        metavar="N",
        default=None,
        help=(
            "How many attempts it gets in all, the first included, before "
            "giving up (default: 3, as in the browser and from Python). "
            "Each attempt is checked before anything runs, "
            "so they cost seconds rather than GPU time. Three is measured "
            "rather than guessed: claude-sonnet-4-6 took at most two on "
            "the evaluation set with the schema's help text, and at most "
            "three without it."
        ),
    )

    # ---------- remote: other machines, reached over SSH --------------------
    rm = sub.add_parser(
        "remote",
        help="Inspect other machines, reached over SSH, to run studies on.",
        description=(
            "Machines a study can run on, reached with your own ssh and "
            "~/.ssh/config, and the studies sent to them. With no arguments, "
            "lists the machines and jobs as last recorded, without "
            "connecting. With --machine alone, inspects the machine, "
            "records it, and says whether it is ready or how FastMDXplora "
            "would be installed there; inspecting changes nothing. A "
            "study's Config never names a machine: the records are kept "
            "with your other settings, not in any study."
        ),
        formatter_class=_PercentSafeHelp,
    )
    rm.add_argument(
        "--machine",
        metavar="NAME",
        help=("The machine: an alias from ~/.ssh/config, or user@host. "
              "Inspects it and records what it has."),
    )
    actions = rm.add_subparsers(dest="remote_action", metavar="<action>",
                                title="actions")

    def _on_machine(action: argparse.ArgumentParser) -> None:
        # Its own dest: a subparser's default would otherwise overwrite a
        # --machine given before the action word.
        action.add_argument(
            "--machine", dest="action_machine", metavar="NAME",
            help=("The machine. May be left out when only one has been "
                  "inspected."))

    install = actions.add_parser(
        "install",
        help="Install FastMDXplora on a machine, after you confirm the plan.",
        description=(
            "Inspect the machine again, show the install plan `--machine` "
            "prints, and run it once you answer yes. Nothing runs without "
            "that answer, and there is no flag to skip it. Everything goes "
            "inside your own account."),
    )
    _on_machine(install)

    send = actions.add_parser(
        "send",
        help="Run a study's Config on a machine.",
        description=(
            "Check the Config here, copy it and the files it names to the "
            "machine, and start `fastmdx explore` there in the installation "
            "that holds this computer's code. Only files in the Config's own "
            "folder travel, and a prepared study named by setup_from or "
            "resume_from beside it. Refused if the machine is not ready, or "
            "if no GPU of a workstation has the memory the study needs free. "
            "The job runs on without this terminal."),
        formatter_class=_PercentSafeHelp,
    )
    send.add_argument("-c", "-config", "--config", dest="config",
                      metavar="FILE", required=True,
                      help="The study's YAML Config.")
    _on_machine(send)
    send.add_argument("--output", dest="output_dir", metavar="DIR",
                      help=("Where fetch puts the run on this computer. Its "
                            "folder name is the job's name on both "
                            "computers. Default: the Config's `output`, "
                            "else a new study folder here."))
    send.add_argument("--dry-run", action="store_true",
                      help="Check and show what would be sent, and send nothing.")
    send.add_argument("--force-overwrite", dest="force", action="store_true",
                      help="Replace a job of the same name, here and there.")
    send.add_argument("--partition", metavar="NAME", default="",
                      help="SLURM partition. Ignored on a workstation.")
    send.add_argument("--time", dest="time_limit", metavar="LIMIT", default="",
                      help=("SLURM time limit, as sbatch reads it "
                            "(e.g. 24:00:00). Ignored on a workstation."))

    status = actions.add_parser(
        "status", help="How the jobs sent from here are doing.",
        description="Ask each job's machine how it is doing.")
    status.add_argument("job", nargs="?", metavar="JOB",
                        help="One job. Default: every job not yet finished.")

    fetch = actions.add_parser(
        "fetch", help="Bring a job's results back.",
        description=("Copy a job's run folder back to this computer, leaving "
                     "trajectories and checkpoints on the machine unless "
                     "asked for."))
    fetch.add_argument("job", metavar="JOB")
    fetch.add_argument("--with-trajectory", action="store_true",
                       help="Bring trajectories and checkpoints as well.")

    cancel = actions.add_parser(
        "cancel", help="Stop a job. Its folder on the machine stays.",
        description="Stop a running or waiting job.")
    cancel.add_argument("job", metavar="JOB")

    forget = actions.add_parser(
        "forget",
        help="Remove a machine's record. Nothing on the machine is touched.",
        description=("Remove the record of a machine from this computer. "
                     "Nothing on the machine itself is changed or deleted."),
    )
    forget.add_argument("forget_name", metavar="NAME",
                        help="The machine to forget.")

    cf = sub.add_parser(
        "config",
        help="Write a commented YAML config template to edit.",
        description=(
            "Write a FastMDXplora config template: by default every setting, "
            "its default and its help as a comment. Edit it and run it with "
            "`fastmdx explore --config <file>`."
        ),
    )
    cf.add_argument(
        "-f", "--file",
        dest="config_file",
        metavar="FILE",
        default=_CONFIG_FILE,
        help=f"Where to write the template (default: {_CONFIG_FILE}).",
    )
    cf.add_argument(
        "--minimal",
        action="store_true",
        help="Write a short starter template with only the essentials.",
    )
    cf.add_argument(
        "--force-overwrite",
        "--force",
        dest="force",
        action="store_true",
        help="Overwrite the file if it already exists.",
    )

    return parser


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------
def _infer_system_from_output(output_dir: str | None) -> str | None:
    """Best-effort system inference for report/analyze reruns on existing output."""
    if not output_dir:
        return None

    import json

    root = Path(output_dir)
    manifest = root / "manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    system = data.get("system")
    if system:
        return str(system)

    # The topology beside the trajectory where one was written: with
    # `save_selection` leaving the solvent out by default, the prepared
    # system's topology describes more atoms than the trajectory holds.
    _saved = root / "simulation" / "trajectory_topology.pdb"
    topology = (_saved if _saved.is_file()
                else root / "simulation" / "topology.pdb")
    if topology.exists():
        return str(topology)
    return None


def _no_systems_in(config: dict[str, Any], path: Any) -> str:
    """What to say about a config with no `systems:` list.

    `system:` at the top level is the natural thing to write for one
    structure, and it was answered with "explore requires a system", which
    reads as though the file had not been read. Its value is shown in the
    shape the key wants.
    """
    where = f" in {path}" if path else ""
    given = config.get("system")
    if given is None:
        return (f"fastmdx: the config{where} has no `systems:` list, so there "
                "is no structure to run. Add one, or pass -s/--system PATH.")
    return (f"fastmdx: the config{where} has a top-level `system:`; the key is "
            "`systems:`, a list, so that one file can hold several:\n\n"
            f"  systems:\n    - system: {given}\n")


#: What each phase run alone reads of its study, and what wrote it.
_PHASE_READS = {
    "simulate": ("the system the study's setup prepared", "`fastmdx setup`"),
    "analyze": ("the study's trajectory", "`fastmdx simulate`"),
    "report": ("the study's analyses", "`fastmdx analyze`"),
}


def _nothing_to_run_on(args: argparse.Namespace) -> str:
    """What to say to a command given no structure and no study, by the
    command typed: `fastmdx simulate` was told that explore requires a
    system, and not that its study is named with --output."""
    command = getattr(args, "command", None) or "explore"
    folder = getattr(args, "output_dir", None)
    empty = ("" if not folder else
             f" The folder {folder} holds no study that names its structure."
             if Path(folder).expanduser().is_dir() else f" There is no folder {folder}.")
    if command in _PHASE_READS:
        other = (" A trajectory of your own is given with --trajectory and --topology."
                 if command == "analyze" else "")
        reads, wrote = _PHASE_READS[command]
        return (f"fastmdx {command}: no study to {command}.{empty} This reads {reads}: "
                f"give --output the folder {wrote} or `fastmdx explore` wrote it "
                f"in.{other}")
    if command == "setup":
        return ("fastmdx setup: no structure to set up. Pass -s/--system with a "
                "structure file or a PDB ID, or a --config file with a `systems:` list.")
    return (f"fastmdx: {command} requires a system.{empty} Pass -s/--system PATH, a "
            "--config file with a `systems:` list, --output naming a study "
            "to run phases of again, or `simulation.resume_from` naming a "
            "study to carry on from.")


def _flags_meant(parser: argparse.ArgumentParser, command: str | None,
                 extra: list[str]) -> str:
    """What the flags a command does not know are called where they are
    known. A phase's flags carry its name on `explore` and none on the
    phase's own command, so one learned on either is refused on the other."""
    commands = next(action.choices for action in parser._actions
                    if isinstance(action, argparse._SubParsersAction))
    known = {name: set(sub._option_string_actions) for name, sub in commands.items()}
    if command not in known:
        return ""
    said = []
    for given in extra:
        flag = given.split("=", 1)[0]
        if not flag.startswith("--"):
            continue
        bare = flag[2:]
        if command in _PHASE_SPEC:
            phase = next((phase for phase in _PHASE_SPEC if bare.startswith(f"{phase}-")), None)
            if phase is None:
                # Another phase's own flag, as `--ph` given to simulate.
                others = [f"`fastmdx {phase}`" for phase in _PHASE_SPEC
                          if f"--{phase}-{bare}" in known["explore"]]
                if others:
                    said.append(f"{flag} is a flag of {' and '.join(others)}.")
                continue
            own = f"--{bare[len(phase) + 1:]}"
            if flag not in known["explore"] or own not in known[phase]:
                continue
            said.append(f"{flag} is explore's name for it; `fastmdx {phase}` calls it {own}."
                        if phase == command else
                        f"{flag} is a setting of {phase}: `fastmdx {phase}` calls it {own}.")
        else:
            meant = [f"--{phase}-{bare}" for phase in _PHASE_SPEC
                     if f"--{phase}-{bare}" in known[command]]
            if meant:
                said.append(f"On `fastmdx {command}`, {flag} is {' or '.join(meant)}.")
    return "".join(f"\n{line}" for line in dict.fromkeys(said))


def _sweep_from_flags(given: list[str]) -> dict[str, list[Any]]:
    """`--sweep AXIS=VALUES`, once per axis, as the config's `sweep` block.

    VALUES is a comma-separated list, or a bracketed one where a value holds
    a comma. Each value is read the way the config file reads it, so 300 is
    a number and true is a truth value, and the axes are checked by the same
    rule the file's are.
    """
    from fastmdxplora.batch.sweep import SweepError, normalize_sweep, values_from_text

    axes: dict[str, list[Any]] = {}
    for item in given:
        axis, sep, values = item.partition("=")
        if not sep or not axis.strip() or not values.strip():
            raise SystemExit(
                "fastmdx: --sweep takes AXIS=VALUES, as in "
                f"--sweep simulation.temperature_K=300,310; got {item!r}.")
        try:
            axes[axis.strip()] = values_from_text(values)
        except SweepError as exc:
            raise SystemExit(f"fastmdx: {exc}") from exc
    try:
        return normalize_sweep(axes)
    except SweepError as exc:
        raise SystemExit(f"fastmdx: {exc}") from exc


def _flags_over_each_system(config: dict[str, Any], phase: str,
                            given: dict[str, Any]) -> None:
    """Take from each system's own block what a flag was typed for, under
    either of its names: a system's value is laid over the study's, so a flag
    laid over the study alone was dropped without a word."""
    from fastmdxplora.config.loader import every_word_for

    alike = {"include": {"include", "exclude"}, "exclude": {"include", "exclude"}}
    entries = config.get("systems")
    for entry in entries if isinstance(entries, list) else []:
        block = entry.get(phase) if isinstance(entry, dict) else None
        if not isinstance(block, dict):
            continue
        window = "umbrella" in block
        whose = entry.get("id") or entry.get("system")
        for key, value in given.items():
            if value is None or key == "umbrella":
                continue
            if key == "options":
                _options_over_its_own(block.get(key), value, whose)
                continue
            if key == "plumed_script":
                if value and block.pop("plumed", None) is not None:
                    print(f"  {whose}: the flag's PLUMED script ({value}) replaces its "
                          "own plumed block", file=sys.stderr)
                continue
            names = alike[key] if phase == "analysis" and key in alike else (
                every_word_for(phase, key))
            for name in sorted(names):
                held = block.pop(name, None)
                if held is not None and held != value and not window:
                    print(f"  {whose}: the flag's {key} ({value}) replaces its own "
                          f"{name} ({held})", file=sys.stderr)


def _options_over_its_own(own: Any, given: Any, whose: Any) -> None:
    """Lay the flag's options of each analysis over a system's own."""
    if not isinstance(own, dict) or not isinstance(given, dict):
        return
    for analysis, options in given.items():
        if not isinstance(options, dict):
            continue
        held = own.get(analysis) if isinstance(own.get(analysis), dict) else {}
        for name, value in options.items():
            if held.get(name) is not None and held[name] != value:
                print(f"  {whose}: the flag's {analysis} {name} ({value}) replaces its "
                      f"own ({held[name]})", file=sys.stderr)
        own[analysis] = {**held, **options}


def _build_explore_config(args: argparse.Namespace) -> dict[str, Any]:
    """Assemble the config dict that drives an `explore` run.

    Two sources, in priority order (flags win):
      1. A ``--config`` YAML file (if given).
      2. Command-line flags: ``-s/--system`` builds a one-element
         ``systems`` list; per-phase prefixed flags become phase blocks.

    The result always has a ``systems`` list, so it flows through
    BatchExplorer like any other config (a single system is a batch of
    one, written with the flat output layout).
    """
    from fastmdxplora.config import load_config_file
    from fastmdxplora.config.loader import every_word_for, refuse_what_has_no_shape
    from fastmdxplora.config.recorded import RECORDED as RECORDED_CONFIG
    from fastmdxplora.config.recorded import laid_over

    # Start from the file, if any; else, given no system, from the study
    # the --output folder holds, as it recorded itself.
    recorded = None
    if getattr(args, "config", None):
        config = load_config_file(args.config)
        refuse_what_has_no_shape(config)  # Before the flags are laid over it.
        # A study's own record, given back as a config: its header says to
        # run it that way. A setting an older release accepted and no run
        # used is taken out of it here as it is when the study is resumed,
        # rather than refusing the file the study itself wrote.
        if Path(args.config).name == RECORDED_CONFIG:
            from fastmdxplora.config.before_run import phases_planned
            from fastmdxplora.config.recorded import drop_what_no_run_used

            # Simulating from the record is carrying the study on, not
            # reading it: a value this release refuses is refused, as the
            # resume refuses it, rather than taken out and the default used.
            planned = phases_planned(
                {"include_phase": args.include} if args.include else
                {"exclude_phase": args.exclude} if args.exclude else config)
            drop_what_no_run_used(config, Path(args.config).parent,
                                  carrying_on="simulation" in planned,
                                  analysing="analysis" in planned,
                                  asked=_analyses_asked(args))
        its_output = config.get("output")
    else:
        recorded = _the_study_s_config(args)
        config = recorded or {}

    # The execution block, on the same terms: what the flag says beats what
    # the file says, and an unset flag leaves the file alone.
    scheduling = _harvest_phase_options(
        args, _EXECUTION_OPTIONS, dest_prefix="execution")
    if scheduling:
        block = dict(config.get("execution") or {})
        block.update(scheduling)
        config["execution"] = block

    # Harvest per-phase option flags and merge them on top (flags win).
    for phase, (opts, _prefix) in _PHASE_SPEC.items():
        harvested = _harvest_phase_options(args, opts, dest_prefix=phase)
        if phase == "analyze":
            harvested = _normalize_analysis_options(harvested)
        if harvested:
            orch_phase = _PHASE_TO_ORCH[phase]
            # Typed, `--setup-forcefield auto` is a choice, where a record's
            # `auto` is the default it writes: it replaces the file's list.
            typed = {name for key, value in harvested.items() if value is not None
                     for name in every_word_for(orch_phase, key) if name not in harvested}
            config[orch_phase] = laid_over(
                {key: value for key, value in (config.get(orch_phase) or {}).items()
                 if key not in typed}, harvested, orch_phase)
            _flags_over_each_system(config, orch_phase, harvested)

    # The flat --simulate-plumed-script flag maps to the nested `plumed` dict.
    sim_block = config.get("simulation")
    if isinstance(sim_block, dict) and "plumed_script" in sim_block:
        script = sim_block.pop("plumed_script")
        if script:
            sim_block["plumed"] = {"enabled": True, "script": script}

    # -s/--system builds (or replaces) a one-element systems list.
    if args.system:
        from fastmdxplora.naming import default_system_id

        config["systems"] = [{"id": default_system_id(0), "system": args.system}]
    if getattr(args, "sweep", None):
        config["sweep"] = {**(config.get("sweep") or {}), **_sweep_from_flags(args.sweep)}

    # Top-level scalars from flags.
    if args.output_dir:
        config["output"] = args.output_dir
    if getattr(args, "verbose", False):
        config["verbose"] = True
    from fastmdxplora.config.loader import STUDY_LEVEL_KEYS

    for name in STUDY_LEVEL_KEYS:
        if getattr(args, name, None) is not None:
            config[name] = getattr(args, name)

    # The presenter exists before the arguments are read, so it is told
    # afterwards. A config file's `explain` is honoured where the flag was
    # not given.
    from fastmdxplora.utils.presenter import set_explain

    wanted = getattr(args, "explain", True)
    if wanted and config.get("explain") is False:
        wanted = False
    set_explain(wanted)
    # And into the study, as --verbose goes: the flag was acted on and then
    # dropped, so a command written with --no-explain built a config that
    # explained, and the resolved config recorded that it did.
    if not wanted:
        config["explain"] = False
    # The phases named replace those the file or the study gave, whichever
    # way it gave them: the two together are refused.
    if args.include:
        config["include_phase"] = args.include
        config.pop("exclude_phase", None)
    if args.exclude:
        config["exclude_phase"] = args.exclude
        config.pop("include_phase", None)
    if getattr(args, "config", None):
        from fastmdxplora.config.recorded import (
            leave_what_it_will_simulate,
            read_the_study_it_records,
        )

        leave_what_it_will_simulate(config, source=args.config, output=its_output)
        read_the_study_it_records(config, source=args.config)
    # An analysis of a trajectory from elsewhere names its topology, which
    # is the system; asked for it as well, the command was refused.
    given = config.get("analysis")
    topology = given.get("topology") if isinstance(given, dict) else None
    if not config.get("systems") and topology:
        from fastmdxplora.naming import default_system_id

        config["systems"] = [{"id": default_system_id(0), "system": str(topology)}]

    # Windows run again at a force constant of their own: the config's list
    # of constants with those windows changed, so the study records what
    # each window ran with and the next recombination reads the same.
    held = getattr(args, "rerun_force_constant", None)
    if held is not None:
        if not getattr(args, "rerun_windows", None):
            from fastmdxplora.refusals import StudyError

            raise StudyError(
                "--rerun-force-constant holds the windows --rerun-window names; "
                "name them with --rerun-window.",
                code="config.option.missing_companion")
        from fastmdxplora.simulation.umbrella import windows_held_at

        config = windows_held_at(config, args.rerun_windows, held)

    # Your defaults fill what a new study leaves unset. Not a study's own
    # record: it holds every value it ran with, and a phase run again runs
    # with those.
    if recorded is None:
        config = _with_your_defaults(config, args)
    return config


def _with_your_defaults(config: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    """The config with the nearest fastmdx-defaults.yml filling what it
    leaves unset, said on the terminal setting by setting. Looked for from
    the study's folder up, else from the config file's, else from here."""
    from fastmdxplora.config.defaults_file import (
        defaults_for,
        refused_with,
        run_in_a_study,
        with_defaults,
    )
    from fastmdxplora.config.recorded import RECORDED

    output = config.get("output") or getattr(args, "output_dir", None)
    if output:
        start = Path(str(output)).expanduser()
    elif getattr(args, "config", None):
        start = Path(args.config).expanduser().resolve().parent
    else:
        start = Path.cwd()
    defaults = None if getattr(args, "no_defaults", False) else defaults_for(start)
    windows = bool(getattr(args, "rerun_windows", None))
    kept: list[str] = []
    before: list[str] = []
    if output and (start / RECORDED).is_file():
        # A study that has run: what is run again takes them, as a new study
        # does; what is not keeps what it ran with.
        config, defaults, kept, before = run_in_a_study(
            config, defaults, start, windows_only=windows)
    filled_config, filled = with_defaults(config, defaults)
    refusal = refused_with(config, filled_config, defaults)
    if refusal is not None:
        raise type(refusal)(f"{refusal} --no-defaults runs without them.",
                            code=refusal.code, **refusal.refusal.details)
    if filled:
        values = dict(defaults.settings())
        print(f"Your defaults ({defaults.path}) fill what the config leaves unset: "
              + ", ".join(f"{name} {values[name]}" for name in filled)
              + ". --no-defaults runs without them.")
    if kept:
        print(("Run again as the windows kept ran: " if windows
               else "Not run again, so kept as it ran: ")
              + "; ".join(kept) + ".")
    if before:
        print(f"The study ran before with {', '.join(before)}.")
    return filled_config


def _analyses_asked(args: argparse.Namespace) -> dict[str, Any]:
    """The analyses the flags name, or leave out, in place of the study's."""
    return {key: given for key in ("include", "exclude")
            if (given := getattr(args, f"analyze__{key}", None))}


def _the_study_s_config(args: argparse.Namespace) -> dict[str, Any] | None:
    """The config of the study the --output folder holds, where no system is
    given: the one it recorded, or, for a study that recorded none, the
    system its records name. None for a new folder or one given a system."""
    output = getattr(args, "output_dir", None)
    if getattr(args, "system", None) or not output:
        return None
    from fastmdxplora.config.recorded import RECORDED, study_config

    study = Path(output).expanduser()
    if (study / RECORDED).is_file():
        from fastmdxplora.config import ConfigError
        from fastmdxplora.config.loader import validate_config

        try:
            config = study_config(study, getattr(args, "include", None),
                                  asked=_analyses_asked(args))
        except ConfigError as exc:
            raise ConfigError(
                f"the settings {study / RECORDED} recorded cannot be run "
                f"again as they are: {exc}",
                code=exc.code, **exc.refusal.details) from exc
        if config is not None:
            # Said as the record's, not as something typed: a record an
            # older release wrote, or one edited by hand, is fixed there.
            try:
                validate_config(config, as_record=True)
            except ConfigError as exc:
                raise ConfigError(
                    f"the settings {study / RECORDED} recorded cannot be used: {exc} "
                    "Correct the record, or give the settings with -c FILE.",
                    code=exc.code, **exc.refusal.details) from exc
            # What the study runs, to put back once some of it ran again.
            args.study_phases = (config.get("include_phase"),
                                 config.get("exclude_phase"))
            print(f"  From the study's record: {study / RECORDED}")
            return config
    inferred = _infer_system_from_output(output)
    from fastmdxplora.naming import default_system_id

    return ({"systems": [{"id": default_system_id(0), "system": inferred}]}
            if inferred else None)


def _dashboard_requested(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "dashboard", False))


def _enable_dashboard_telemetry(
    config: dict[str, Any], args: argparse.Namespace | None = None
) -> None:
    simulation = dict(config.get("simulation", {}))
    simulation["live_telemetry"] = True
    if args is not None and getattr(args, "dashboard_frame_interval", None) is not None:
        simulation["telemetry_interval"] = int(args.dashboard_frame_interval)
    config["simulation"] = simulation


def _resolve_dashboard_output_dir(args: argparse.Namespace, config: dict[str, Any] | None = None) -> Path:
    raw_output = getattr(args, "output_dir", None)
    if not raw_output and config:
        raw_output = config.get("output")
    if not raw_output:
        from fastmdxplora.naming import default_output_name, system_of

        raw_output = default_output_name(system_of(config))
    return Path(raw_output).expanduser().resolve()


def _start_dashboard_for_command(args: argparse.Namespace, output_dir: Path):
    # The orchestrator uses this process-local marker to publish setup,
    # analysis, and report phase transitions to the same live timeline as
    # the OpenMM simulation sub-stages.
    os.environ["FASTMDX_DASHBOARD_ACTIVE"] = "1"
    os.environ["FASTMDX_DASHBOARD_OUTPUT"] = str(output_dir)

    from fastmdxplora.gui.server import (
        DashboardConfig,
        start_dashboard_session,
    )

    config = DashboardConfig(
        ligand_resname=getattr(args, "dashboard_ligand_resname", None),
        binding_pocket_cutoff_A=float(
            getattr(args, "dashboard_binding_pocket_cutoff_A", 5.0) or 5.0
        ),
        max_browser_frames=int(
            getattr(args, "dashboard_max_playback_frames", 2000) or 2000
        ),
        refresh_seconds=float(
            getattr(args, "dashboard_refresh_seconds", 3.0) or 3.0
        ),
    )
    session = start_dashboard_session(
        output=output_dir,
        host=args.dashboard_host,
        port=args.dashboard_port,
        config=config,
    )
    # The address to open, with this launch's key: said once, here (to a
    # terminal; a job's output file names where it is saved instead).
    from fastmdxplora.gui.launch_key import address_said

    print("FastMDXplora GUI running at: "
          f"{address_said(session.url, session.keyed_url, session.key, sys.stdout)}")
    if session.port_was_changed:
        print(
            f"Requested port {session.requested_port} was busy, "
            f"so FastMDXplora used {session.port}."
        )
    if args.dashboard_host == "0.0.0.0":
        print(
            "Warning: dashboard is bound to 0.0.0.0 and may be visible on your network."
        )
        print("Use --dashboard-host 127.0.0.1 for local-only access.")
    print(f"Watching output folder: {output_dir}")
    print("Open the address with the key in your browser to monitor the run.")
    if args.dashboard_stop_on_complete:
        print("The GUI stops automatically when the exploration completes.")
    else:
        print("Press Ctrl+C to stop the GUI after the exploration completes.")
    # Written out now: to a job's output file the address waited in the
    # buffer behind the whole run.
    from fastmdxplora.gui.server import _said

    _said("")
    return session


def _said_stopped_when_asked(study: Any, stop: BaseException | None = None) -> int:
    """A command's work stopped by a KeyboardInterrupt (a Ctrl-C, or a
    further stop once its study heard one), said as `fastmdx resume` says it:
    once, where the study's summary has not said what carries it on
    (`runner._ITS_STOP_SAID`). A further stop said it again after the
    round's own sentence."""
    from fastmdxplora.simulation import runner

    if isinstance(stop, runner.StoppedAgain) and runner._ITS_STOP_SAID:
        return 130
    print(f"fastmdx: stopped when asked; `fastmdx resume {study}` carries it on.",
          file=sys.stderr)
    return 130


def _run_again(args: argparse.Namespace,
               output: Path | None = None) -> tuple[str, tuple[str, ...]]:
    """What runs a study with a budget again, its setup first: the
    person's own command line (`_COMMAND_LINE`), whole, with
    `--force-overwrite` added where none of `--force-overwrite`, `--force`
    and `--rerun` is there, and `--output` naming the study's folder
    (``output``) where the line names none, as a clause
    of a sentence and as the arguments after `fastmdx`. Built from `-c`
    and `--output` alone, it dropped `--budget-hours` and the rest, and ran
    another study, unpriced. With no `--output`, it ran in a new folder
    named for the time where nothing named one, and a study moved since
    could not be told from the one it names (`remedies._why_not_run_into`),
    its folder given by its config. Where there is no command line (called from
    Python), no command: the study is said to be run again from its setup."""
    import shlex

    from fastmdxplora.agent.staged import AGAIN

    line = list(_COMMAND_LINE)
    if not line:
        return AGAIN, ()
    if not any(word in ("--force-overwrite", "--force", "--rerun") for word in line):
        line.append("--force-overwrite")
    from fastmdxplora.remedies import _output_named

    if output is not None and _output_named(tuple(line)) is None:
        line += ["--output", str(output)]
    return (f"`{shlex.join(['fastmdx', *line])}` runs the study again, its setup first",
            tuple(line))


def _said_stopped_before_its_simulation(args: argparse.Namespace,
                                        output: Path | None = None) -> int:
    """A study with a budget stopped before its simulation began (setup's
    study, its pricing): only its setup is recorded, and `fastmdx resume`
    ran nothing and read it finished. Running it again carries it on."""
    print("fastmdx: stopped when asked, before its simulation began; "
          f"{_run_again(args, output)[0]}.", file=sys.stderr)
    return 130


def _what_ended_the_job() -> str | None:
    """The signal that asked the whole command to end while its study ran:
    a SIGTERM, or a SIGINT where no terminal is there to give another. None
    for a Ctrl-C at a terminal and for the GUI's Stop, which stop the study
    and leave its GUI to look at it."""
    import signal

    from fastmdxplora.simulation import runner

    if signal.SIGTERM in runner._stop_signals_heard:
        return "SIGTERM"
    if signal.SIGINT in runner._stop_signals_heard and not any(
            _is_a_terminal(stream) for stream in (sys.stdin, sys.stdout, sys.stderr)):
        return "SIGINT"
    return None


def _is_a_terminal(stream: Any) -> bool:
    try:
        return bool(stream is not None and stream.isatty())
    except (AttributeError, ValueError, OSError):
        return False


#: SIGTERM's and SIGHUP's handlers before a command's GUI (`main` puts them back).
_HANDLERS_BEFORE_ITS_GUI: dict[int, Any] = {}


def _no_key_left_by_a_signal() -> None:
    """A SIGTERM or SIGHUP nothing else handles (before and after the study's
    own listening; a closed terminal at any time) ends the command by the
    signal, as with no handler, but with the GUI's key file removed first (and
    once the main thread is back from a long call, as any handler here)."""
    import signal
    import threading

    from fastmdxplora.gui.launch_key import remove_as_the_process_ends

    if threading.current_thread() is not threading.main_thread():
        return

    def end(number: int, _frame: Any) -> None:
        remove_as_the_process_ends()
        signal.signal(number, signal.SIG_DFL)
        os.kill(os.getpid(), number)

    for name in ("SIGTERM", "SIGHUP"):
        number = getattr(signal, name, None)
        # One ignored (`nohup`), or handled by a caller, stays so.
        if number is None or signal.getsignal(number) is not signal.SIG_DFL:
            continue
        try:
            _HANDLERS_BEFORE_ITS_GUI[number] = signal.signal(number, end)
        except (OSError, ValueError):  # pragma: no cover - a platform without it
            continue


def _finish_dashboard_for_command(session, args: argparse.Namespace, rc: int = 0) -> None:
    if session is None:
        return
    if args.dashboard_stop_on_complete:
        session.stop()
        return
    ended_by = _what_ended_the_job()
    if ended_by:
        # The study heard the job's end and stopped: the GUI went on to wait
        # for a Ctrl-C no one was there to press, until the job was killed.
        from fastmdxplora.gui.server import _said as said

        session.stop()
        said(f"\nGUI stopped ({ended_by}){', as its study was' if rc == 130 else ''}.")
        return
    from fastmdxplora.gui.launch_key import address_said_again
    from fastmdxplora.gui.server import (
        _said,
        _said_stopped_by_a_signal,
        _stopping_on_hangup_and_terminate,
    )

    # A Ctrl-C ends the wait, whatever the study left it as; a job's end
    # (SIGTERM) or a closed terminal stops it too, its key file removed.
    # Taken before anything is said, so a stop at any moment of it is too.
    _listening_as_the_command_began()
    restore = _stopping_on_hangup_and_terminate()
    try:
        # Said as it ended: "complete" followed a study stopped or failed.
        ended = {0: "complete", 130: "stopped"}.get(rc, "ended with an error")
        # Not with its key: that was said as the GUI started, once.
        _said(f"\nExploration {ended}. The GUI is still running at: "
              f"{address_said_again(session.url, getattr(session, 'key', None))}")
        _said("Press Ctrl+C to stop the GUI.")
        session.wait_forever()
    except KeyboardInterrupt:
        _said("\nGUI stopped.")
    except SystemExit as stop:
        _said_stopped_by_a_signal(stop)
        raise
    finally:
        session.stop()
        restore()


def _nothing_to_resume_from(config: dict[str, Any], *, dry_run: bool = False) -> str | None:
    """What `simulation.resume_from` names, for the study or one of its
    systems, where it is not there and the run would simulate from it; else
    None. Beside a `systems:` list it was found only once each system had
    been prepared. A record's analysis run again reads no checkpoint. A dry
    run may name a checkpoint file that a run before it has yet to write."""
    from fastmdxplora.config.before_run import phases_planned

    if "simulation" not in phases_planned(config):
        return None
    entries = config.get("systems")
    for holder in (config, *(entries if isinstance(entries, list) else ())):
        block = holder.get("simulation") if isinstance(holder, dict) else None
        named = block.get("resume_from") if isinstance(block, dict) else None
        if not named or Path(str(named)).expanduser().exists():
            continue
        if not (dry_run and Path(str(named)).suffix):
            return str(named)
    return None


def _cmd_explore(args: argparse.Namespace) -> int:
    from fastmdxplora import FastMDXplora

    if args.include and args.exclude:
        print("fastmdx: --include-phase and --exclude-phase are mutually "
                  "exclusive.", file=sys.stderr)
        return 2

    config = _build_explore_config(args)

    # `simulation.resume_from` naming a STUDY DIRECTORY is a continuation of
    # that study: its next segment, the join, and the analyses over the
    # joined trajectory. Naming a checkpoint file is the raw mechanism and
    # runs as an ordinary simulation, which is what a segmented campaign
    # wants. The study being continued supplies the systems and the phases,
    # which is why the usual "explore requires a system" check comes after
    # this rather than before it.
    from fastmdxplora.simulation.resume import study_to_continue

    resume_from = study_to_continue(config)
    if resume_from is not None and getattr(args, "dry_run", False):
        # Said as an extension: it was refused for naming no system.
        [planned] = FastMDXplora(config_data=config).explore(dry_run=True)
        if planned.status == "error":
            print(f"fastmdx: {planned.message}", file=sys.stderr)
            return 1
        print(planned.message)
        return 0
    if resume_from is not None:
        from fastmdxplora.simulation.extending import extend_as_configured

        try:
            with _then_quiet_once_stopped():
                answer = extend_as_configured(resume_from, config)
        except KeyboardInterrupt as stop:
            # Between its studies (the join): said as `fastmdx resume` says
            # it; before, a traceback, the process ended by the signal.
            return _said_stopped_when_asked(resume_from, stop)
        if not answer.get("ok"):
            print(f"fastmdx: {answer.get('error')}", file=sys.stderr)
            return 1
        joined = answer.get("joined") or {}
        print(f"Ran {Path(answer['segment']).name} and joined segments "
              f"{joined.get('segments') or '?'}.")
        failed: list[str] = []
        if answer.get("analysed"):
            print(f"Analyses and report rerun over {answer['trajectory']}.")
            failed = _say_analyses_that_failed(resume_from)
        if answer.get("free_energy_owed"):
            print(answer["free_energy_owed"])
        # As a study run whole: one it asked for that failed is no success.
        return 1 if _asked_for_that_failed(resume_from, failed) else 0

    named = _nothing_to_resume_from(config, dry_run=getattr(args, "dry_run", False))
    if named is not None:
        print(f"fastmdx: `simulation.resume_from` names {named}, which is not there.",
              file=sys.stderr)
        return 2
    if not config.get("systems"):
        if "system" in config or getattr(args, "config", None):
            print(_no_systems_in(config, getattr(args, "config", None)),
                  file=sys.stderr)
            return 2
        print(_nothing_to_run_on(args), file=sys.stderr)
        return 2

    # What can be found wrong without building anything, refused before
    # anything is written, a dry run and a run alike: a system setup could
    # not read, and a selection MDTraj could not parse. Both were found only
    # when setup or an analysis reached them. The paths are read from here,
    # where the run starts.
    from fastmdxplora.config.before_run import refuse_what_can_be_seen

    refuse_what_can_be_seen(config, base=Path.cwd(),
                            source=Path(args.config) if getattr(args, "config", None) else None)

    # --no-report removes report from the plan via exclude (unless the user
    # already constrained phases with include).
    if getattr(args, "no_report", False) and not config.get("include_phase"):
        existing = config.get("exclude_phase") or []
        if "report" not in existing:
            config["exclude_phase"] = [*existing, "report"]

    if _dashboard_requested(args):
        _enable_dashboard_telemetry(config, args)
    dashboard_output_dir: Path | None = None
    if _dashboard_requested(args):
        dashboard_output_dir = _resolve_dashboard_output_dir(args, config)
        config["output"] = str(dashboard_output_dir)

    # A study carrying a budget runs in stages: setup, then a price, then
    # the rest only if it fits. That is what `fastmdx agent --autonomous`
    # does in-process; a config the GUI hands to `explore --config` had no
    # way to ask for it until the budget became a config key. One reader
    # for the ceiling, whichever door the study came through.
    budget = config.get("budget_hours")
    if budget is not None and not getattr(args, "dry_run", False):
        from fastmdxplora.naming import default_output_name, system_of

        output = Path(config.get("output") or args.output_dir
                      or default_output_name(system_of(config)))
        held = _refused_as_held(args, config)
        if held is not None:
            return held
        removed = _removed_before_its_price(args, output)
        if removed is not None:
            return removed
        return _explore_with_a_budget(args, config, float(budget), output)

    held = _refused_as_held(args, config)
    if held is not None:
        return held
    fmdx = FastMDXplora(
        config_data=config,
        output_dir=args.output_dir,
        verbose=args.verbose,
    )
    session = None
    if _dashboard_requested(args) and not getattr(args, "dry_run", False):
        _no_key_left_by_a_signal()
        session = _start_dashboard_for_command(args, dashboard_output_dir)
    try:
        with _then_quiet_once_stopped():
            results = fmdx.explore(
                dry_run=getattr(args, "dry_run", False),
                force=getattr(args, "force", False),
                **({"keep_previous": True} if getattr(args, "rerun", False) else {}),
                # Passed only when given, so an explore that takes no such
                # argument is called as it always was.
                **({"rerun_windows": args.rerun_windows}
                   if getattr(args, "rerun_windows", None) else {}),
            )
    except KeyboardInterrupt as stop:
        if session is not None:
            session.stop()
        from fastmdxplora.simulation import runner

        if isinstance(stop, runner.StoppedAgain):
            # A further stop once its study heard one: said, as `resume` says it.
            return _said_stopped_when_asked(fmdx.output_dir, stop)
        return 130
    except Exception:
        if session is not None:
            session.stop()
        raise

    # Dry run: the plan was printed; nothing executed. What the GUI's Check
    # it says is worth knowing is said here too.
    if getattr(args, "dry_run", False):
        knowing = _worth_knowing(config)
        if knowing:
            print()
            print("Worth knowing before it runs:")
            for line in knowing:
                print(f"  {line}")
        return 0

    # Some of a study's phases ran again, or the next of them: its
    # record runs it whole.
    kept = getattr(args, "study_phases", None)
    if kept is not None and config.get("include_phase") != kept[0]:
        from fastmdxplora.config.before_run import phases_planned
        from fastmdxplora.config.recorded import keep_the_study_s_phases, with_the_phases_run

        keep_the_study_s_phases(Path(fmdx.output_dir),
                                *with_the_phases_run(*kept, phases_planned(config)))

    # Single run -> flat layout; point at the project manifest.
    rc, ended = _the_study_s_exit(results, fmdx.output_dir, args)
    failed = _analyses_asked_for_that_failed(config, results)
    if failed and kept is not None and not _analyses_asked(args):
        # The study's record names its whole plan: what 2.6.2 planned by itself
        # and this version leaves out was counted as asked for, exit 1.
        failed = _asked_for_that_failed(fmdx.output_dir, failed)
        if not failed:
            _say_analyses_that_failed(fmdx.output_dir)
    if failed:
        # The analysis phase finishes when one of its analyses fails, and
        # the run did, with exit 0: a study whose RMSD selection could not be
        # parsed said "analysis complete" and succeeded with no RMSD in it.
        _say_failed(failed)
        rc = rc or 1
    if len(results) == 1:
        if rc and not results[0].phases and results[0].message:
            # Stopped before any phase ran, which no phase has said.
            said = results[0].message
            prefix = f"{results[0].error_type}: "
            print(f"fastmdx: {said.removeprefix(prefix)}", file=sys.stderr)
        if rc:
            # A study of several says this in its own summary.
            from fastmdxplora.batch.explorer import _what_would_fix_it

            fixes = _what_would_fix_it(fmdx.output_dir)
            if fixes:
                print()
                print("\n".join(fixes))
        print()
        print(f"Project output: {fmdx.output_dir}")
        print(f"Manifest:       {fmdx.output_dir / 'manifest.json'}")
        if ended is not None:
            # Last, as a study of several says it in its summary: the run
            # ended well and its rule's round did not.
            print(ended.said)
            print(ended.carry_on)
    else:
        _say_runs_read_from_elsewhere(fmdx.output_dir)
    _finish_dashboard_for_command(session, args, rc)
    return rc


def _say_runs_read_from_elsewhere(study: Path) -> None:
    """The runs of a study of several analysed from another trajectory than
    their own, which each said in its own log only."""
    from fastmdxplora.analysis.analyze import frames_from_elsewhere

    runs = [run.name for run in sorted((Path(study) / "runs").glob("*"))
            if frames_from_elsewhere(run)]
    if runs:
        print(f"Not analysed from their own trajectories: {', '.join(runs)}. "
              "Each run's log says which was read, and how to go back.")


def _explore_with_a_budget(args: argparse.Namespace, config: dict[str, Any], budget: float,
                           output: Path) -> int:
    """`fastmdx explore` of a study with a budget: setup, its price, then the
    rest only if it fits (`agent.run_in_stages`), its exit code."""
    from fastmdxplora.agent import run_in_stages
    from fastmdxplora.agent.staged import StagedRun

    staged = StagedRun(output_dir=output)
    try:
        with _then_quiet_once_stopped():
            said, argv = _run_again(args, output)
            staged = run_in_stages(config, output, budget_hours=budget,
                                   staged=staged,
                                   force=bool(getattr(args, "force", False)),
                                   keep_previous=bool(getattr(args, "rerun", False)),
                                   again=said, again_argv=argv)
    except KeyboardInterrupt as stop:
        # Said as `fastmdx resume` says it once the simulation began;
        # before, a traceback, the process ended by the signal.
        if not staged.simulating:
            return _said_stopped_before_its_simulation(args, output)
        return _said_stopped_when_asked(output, stop)
    if getattr(staged, "stopped", False):
        # Stopped in setup's study (a SIGTERM, the GUI's Stop): it was
        # refused for want of a particle count, or priced and run on.
        return _said_stopped_before_its_simulation(args, output)
    for note in staged.notes:
        print(f"  {note}")
    if staged.refusal is not None:
        print(f"\n  \u2717 {staged.refusal.message}")
        if staged.setup_done:
            print("\nSetup's output is kept, so a shorter study can reuse it.")
        return 2
    # Its study stopped when asked exits 130, as without a budget (0).
    results = getattr(staged, "results", None)
    rc = _the_study_s_exit(results, output, args)[0] if results else 0
    failed = _analyses_asked_for_that_failed(config, _runs_in(output))
    if failed:
        _say_failed(failed)
        return rc or 1
    return rc


def _the_study_s_exit(results: list[Any], output_dir: Path,
                      args: argparse.Namespace) -> tuple[int, Any]:
    """The exit code of a study that ran, from its runs' results and its
    rule's round (`stopping.round_ended`), with that round's end."""
    from fastmdxplora.simulation.stopping import round_ended

    rc = 0 if all(r.status == "ok" for r in results) else 1
    if rc and _stopped_when_asked(results):
        # Stopped when asked (Ctrl+C, SIGTERM, the GUI's Stop): the study
        # wrote where it stopped and what carries it on, and the shell is
        # told it was interrupted. A SIGTERM or the GUI's Stop exited 1.
        rc = 130
    # Every run ended well and the rule's round did not: the study failed
    # (or was stopped), as its batch manifest and every page say it.
    ended = round_ended(output_dir)
    if ended is not None:
        from fastmdxplora.batch.explorer import (CUT_IN_THE_ROUNDS, STOPPED_ERROR_TYPE,
                                                 STOPPED_IN_THE_ROUNDS, _was_stopped)

        erred = [r for r in results if r.status == "error" and not _was_stopped(r)
                 and getattr(r, "error_type", None) not in (
                     STOPPED_ERROR_TYPE, STOPPED_IN_THE_ROUNDS, CUT_IN_THE_ROUNDS)]
        if getattr(args, "rerun", False):
            # Its phases run again carry no round on: its code is what they
            # did (1 a run's own error, 130 stopped here, 0 each ended
            # well), whatever its round left the study as; that round is
            # said after it.
            rc = 1 if erred else 130 if (rc == 130 or any(
                _was_stopped(r) for r in results)) else 0
        else:
            # The study's state decides, as every page reads it: a round
            # stopped when asked exits 130, as a study stopped at the
            # terminal does, whatever its runs stopped in the round are
            # recorded as; 1 is for a run's own error or a failed round.
            rc = 130 if ended.state == "stopped" and not erred else 1
    return rc, ended


def _removed_before_its_price(args: argparse.Namespace, output: Path) -> int | None:
    """2, said, where `--force-overwrite` or `--rerun` with a budget would
    remove (or move to `previous/`) what follows setup before the study is
    priced: setup runs again first, and a study refused by its price, or
    stopped in it, was left with its production gone; else None."""
    flag = ("--force-overwrite" if getattr(args, "force", False)
            else "--rerun" if getattr(args, "rerun", False) else None)
    if flag is None:
        return None
    runs = _runs_in(output) if output.is_dir() else []
    found = [str(run.output_dir / phase) for run in runs
             for phase in ("simulation", "analysis", "report")
             if (run.output_dir / phase).is_dir() and any((run.output_dir / phase).iterdir())]
    for shared in ("comparison", "joined"):
        if (output / shared).is_dir() and any((output / shared).iterdir()):
            found.append(str(output / shared))
    if not found:
        return None
    listed = "\n  ".join(found[:10] + ([f"and {len(found) - 10} more"] if len(found) > 10 else []))
    print(f"fastmdx: {flag} with `budget_hours` runs setup again before the study is "
          "priced, and that would take what follows setup out of the study first, "
          f"whatever the price:\n  {listed}\nNothing was changed. Remove them first if "
          "they are to go, or give the study another --output.", file=sys.stderr)
    return 2


def _refused_as_held(args: argparse.Namespace, config: dict[str, Any]) -> int | None:
    """1, said, where `--force-overwrite` or `--rerun` would run phases over a
    study held by another process or going on another machine; else None."""
    if not (getattr(args, "force", False) or getattr(args, "rerun", False)) or getattr(
            args, "dry_run", False):
        return None
    # Its phases run again over a study held by another process, or
    # going on another machine, would write into it and take its process
    # records: refused before anything is written, as a resume is.
    from fastmdxplora.batch.explorer import campaign_of
    from fastmdxplora.simulation.resume import _held_elsewhere, _still_running

    where = config.get("output") or args.output_dir
    if where and Path(where).expanduser().is_dir():
        root = Path(where).expanduser().resolve()
        study = campaign_of(root) or root
        # Refused before anything is written, every case: its run (or its
        # study's) going on this machine said in the phases' own words
        # (`orchestrator`), a study held by another process here or
        # going on another machine as a resume's refusal says it.
        if _still_running(root) or _still_running(study):
            # Its study named where the study is the one going.
            going = root if _still_running(root) else study
            print(f"fastmdx: {going} is still running. Run its phases again once it has "
                  "stopped.", file=sys.stderr)
            return 1
        held = _held_elsewhere(study)
        if held:
            from fastmdxplora.again import refused_again

            print("fastmdx: " + refused_again(held), file=sys.stderr)
            return 1
    return None


def _worth_knowing(config: dict[str, Any]) -> list[str]:
    """What the GUI's Check it says is worth knowing about a config, each
    with what to do about it, read from the same function."""
    from fastmdxplora.advisories import advise_study
    from fastmdxplora.config.before_run import phases_planned
    from fastmdxplora.config.schema import SETUP, SIMULATION

    planned = phases_planned(config)
    if not {"setup", "simulation"} & set(planned):
        return []  # Its analysis or report again: what it ran with has run.
    simulated = "simulation" in planned
    if not simulated:
        config = {**{key: value for key, value in config.items() if key != "simulation"},
                  "systems": [{key: value for key, value in one.items() if key != "simulation"}
                              if isinstance(one, dict) else one
                              for one in config.get("systems") or []]}
    try:
        found = advise_study(config)
    except Exception:  # noqa: BLE001 - advice, never a verdict
        return []
    said: list[str] = []
    for advisory in found:
        if (not simulated and SETUP.get(advisory.setting) is None
                and SIMULATION.get(advisory.setting) is not None):
            continue
        said.append(" ".join(str(part).strip() for part in
                             (f"({advisory.setting})", advisory.summary, advisory.remedy)
                             if part))
    return said


def _say_failed(failed: list[str]) -> None:
    """Say the analyses the study asked for that failed."""
    print("fastmdx: " + ("an analysis" if len(failed) == 1 else
                         f"{len(failed)} analyses")
          + " the study asked for failed: " + "; ".join(failed) + ".",
          file=sys.stderr)


def _runs_in(output: Path) -> list[Any]:
    """The runs of a study written to ``output``, as results carry them for
    :func:`_analyses_asked_for_that_failed`: one flat run, or each under
    `runs/`."""
    from types import SimpleNamespace

    runs = sorted(p for p in (output / "runs").glob("*") if p.is_dir()) \
        if (output / "runs").is_dir() else []
    folders = runs or [output]
    return [SimpleNamespace(output_dir=folder, run_id=folder.name) for folder in folders]


#: What an analysis says when the run is too short for it (its refusal,
#: `analysis.sampling.too_few_frames`, reaches its row as words only).
_TOO_FEW_FRAMES = re.compile(
    r"\bframes?\b.*\b(at least|needed|needs|required|only)\b"
    r"|\b(at least|needs|only)\b.*\bframes?\b", re.IGNORECASE | re.DOTALL)


def _analyses_asked_for_that_failed(config: dict[str, Any], results: list[Any], *,
                                    several: bool | None = None) -> list[str]:
    """Each analysis the study asked for that ran and failed, with why.

    Asked for: named in `analysis.include` or given options in
    `analysis.options`, in the study's own block or a system entry's. An
    analysis of the default plan is said in its own row and is not a failure
    of the run, and neither is one the run was too short for (too few frames
    to cluster): the run did what it was asked, and a longer one would have
    it.
    """
    import json

    named: set[str] = set()
    holders = [config] + [e for e in config.get("systems") or [] if isinstance(e, dict)]
    for holder in holders:
        analysis = holder.get("analysis")
        if isinstance(analysis, dict):
            named |= {str(n) for n in (analysis.get("include") or [])}
            named |= {str(n) for n in (analysis.get("options") or {})}

    failed: list[str] = []
    for run in results:
        folder = getattr(run, "output_dir", None)
        if folder is None:
            continue
        try:
            record = json.loads((Path(folder) / "analysis" / "analysis_manifest.json")
                                .read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for name, result in (record.get("results") or {}).items():
            if not isinstance(result, dict) or result.get("status") != "error":
                continue
            if name not in named:
                continue
            why = str(result.get("message") or "").removeprefix(f"{name}: ").strip()
            if _TOO_FEW_FRAMES.search(why):
                continue
            where = (f" in {run.run_id}"
                     if (len(results) > 1 if several is None else several) else "")
            failed.append(f"{name}{where} ({why})" if why else f"{name}{where}")
    return failed


def _analyses_that_failed(study: str | Path) -> list[str]:
    """Each analysis of a study that failed, with why, but one the run was
    too short for. A study's record names its whole plan, so which of them it
    was asked for is not known from there."""
    from fastmdxplora.analysis.orchestrator import available_analyses

    return _analyses_asked_for_that_failed(
        {"analysis": {"include": list(available_analyses())}},
        _runs_in(Path(study).expanduser()))


def _asked_for_that_failed(study: str | Path, failed: list[str]) -> list[str]:
    """Those of the analyses of ``study`` that ``failed`` that it asked for, as `_analyses_asked_for_that_failed` counts them of a study run
    whole. A run's record lists every analysis of its plan: where that is
    the plan of a run that names none (`default_plan`), only what is beside
    it, or has options, was asked for."""
    import json

    import yaml

    if not failed:
        return []
    asked: list[str] = []
    runs = _runs_in(Path(study).expanduser())
    for run in runs:
        try:
            block = yaml.safe_load((run.output_dir / "resolved_config.yml").read_text(
                encoding="utf-8")).get("analysis") or {}
            named = {str(name) for name in block.get("include") or []}
            left_out = {str(name) for name in block.get("exclude") or []}
            options = {name: given for name, given in (block.get("options") or {}).items() if given}
            made = json.loads((run.output_dir / "analysis" / "analysis_manifest.json").read_text(
                encoding="utf-8"))
            default = {str(name) for name in made.get("default_plan") or named}
            # Of an older version's default plan, where this one leaves it out.
            older = {str(name) for name in made.get("default_left_out") or []}
        except (OSError, ValueError, AttributeError, TypeError, yaml.YAMLError):
            continue
        # The study's free energy is there only once every window has run.
        if default - left_out - {"pmf"} <= named:
            named -= default | older
        # Made of every run with a box, whatever is named.
        named.discard("image_check")
        asked += _analyses_asked_for_that_failed(
            {"analysis": {"include": sorted(named), "options": options}}, [run],
            several=len(runs) > 1)
    return asked


def _carried_nothing_on(answer: dict[str, Any]) -> bool:
    """Whether a resume found nothing to run: a study that had finished, or
    one of several whose runs each had, with no rule extending them."""
    return answer.get("did") == "nothing" or answer.get("ran") is False


def _say_analyses_that_failed(study: str | Path) -> list[str]:
    """Say, and return, the analyses of ``study`` that failed."""
    failed = _analyses_that_failed(study)
    if failed:
        print(f"fastmdx: {len(failed)} of its analyses failed: "
              + "; ".join(failed) + ".", file=sys.stderr)
    return failed


def _stopped_by_ctrl_c(results: list[Any]) -> bool:
    """Whether a study ended because Ctrl+C asked it to stop."""
    from fastmdxplora.simulation.runner import STOPPED_CODE

    for run in results:
        for phase in getattr(run, "phases", None) or []:
            refusal = getattr(phase, "refusal", None) or {}
            details = refusal.get("details") or {}
            # Raised with `details=` the particulars sit one level down.
            details = details.get("details", details)
            if refusal.get("code") == STOPPED_CODE and details.get("signal") == "SIGINT":
                return True
    return False


def _stopped_when_asked(results: list[Any]) -> bool:
    """Whether a study ended because it was asked to stop (Ctrl+C, SIGTERM,
    the GUI's Stop): a run of it stopped, and none ended in an error of its
    own (that is the exit code of an error, 1)."""
    from fastmdxplora.batch.explorer import ended_by_a_stop_asked

    return ended_by_a_stop_asked(results)


def _share_args(parser: argparse.ArgumentParser) -> None:
    """`fastmdx report --share`: the study packed as one file another
    FastMDXplora opens (docs/sharing.md)."""
    share = parser.add_argument_group(
        "sharing the study",
        "Pack the finished study in --output as one zip, an RO-Crate another "
        "FastMDXplora opens with `fastmdx gui --open`. The report is not written "
        "again. See docs/sharing.md.")
    share.add_argument("--share", default=None, metavar="FILE",
                       help="Write the study, as its pages show it, to FILE.")
    share.add_argument("--share-all", action="store_true",
                       help="With --share: every file of the study, not only what its "
                            "pages read.")
    share.add_argument("--share-license", default=None, metavar="ID",
                       help="With --share: the licence it is shared under, as an SPDX "
                            "identifier (default CC-BY-4.0).")
    share.add_argument("--share-author", action="append", default=[], metavar="NAME",
                       help="With --share: an author, given once for each; NAME;ORCID "
                            "adds an ORCID. Default: the report's --author.")
    share.add_argument("--share-to", default=None, choices=("zenodo", "zenodo-sandbox"),
                       help="With --share: also make a draft of it on Zenodo (or Zenodo's "
                            "sandbox), with the token in ZENODO_TOKEN (ZENODO_SANDBOX_TOKEN); "
                            "you read the draft and publish it.")


def _cmd_share(args: argparse.Namespace) -> int:
    """`fastmdx report --output STUDY --share FILE`."""
    import re

    from fastmdxplora.refusals import CodedError
    from fastmdxplora.sharing.pack import DEFAULT_LICENSE, share_study

    if not getattr(args, "output_dir", None):
        print("fastmdx report: --share packs the study in --output; name it.",
              file=sys.stderr)
        return 2
    if not str(args.share).lower().endswith(".zip"):
        print("fastmdx report: --share writes a zip; give its name ending in .zip.",
              file=sys.stderr)
        return 2
    authors = []
    for given in args.share_author or ([args.author] if getattr(args, "author", None) else []):
        name, _, orcid = str(given).partition(";")
        orcid = orcid.strip().removeprefix("https://orcid.org/")
        if orcid and not re.fullmatch(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]", orcid):
            print(f"fastmdx report: {orcid!r} is not an ORCID iD "
                  "(four groups of four digits, the last may be X).", file=sys.stderr)
            return 2
        authors.append((name.strip(), orcid))
    if not authors:
        print("fastmdx report: --share needs an author: --share-author NAME, given once "
              "for each.", file=sys.stderr)
        return 2
    licence = args.share_license or DEFAULT_LICENSE

    def pack(identifier: str = "") -> dict:
        return share_study(args.output_dir, args.share, everything=args.share_all,
                           license_id=licence, authors=authors, identifier=identifier,
                           said=print)

    try:
        if args.share_to:
            from fastmdxplora.sharing.pack import finished_manifest
            from fastmdxplora.sharing.zenodo import draft

            study = Path(args.output_dir).expanduser()
            # Refused before a draft is made for a study that cannot be shared.
            manifest = finished_manifest(study)
            draft(study, Path(args.share).expanduser(), site=args.share_to, pack=pack,
                  authors=authors, license_id=licence,
                  system=str(manifest.get("system") or ""), said=print)
        else:
            pack()
    except CodedError as exc:
        print(f"fastmdx report: {exc}", file=sys.stderr)
        return 2
    return 0


def _cmd_phase(phase: str, args: argparse.Namespace) -> int:
    """`fastmdx <phase>`: `fastmdx explore --include-phase <phase>`, run
    through it. The phase's flags are its own unprefixed; they are read as
    explore's prefixed ones, so a phase run alone and in a whole study is
    one code path with one set of rules: the study a folder holds read from
    its record, a folder that holds the phase's output written into only
    with --force-overwrite or --rerun."""
    if phase == "report" and getattr(args, "share", None):
        return _cmd_share(args)
    explored = _build_parser().parse_args(["explore"])
    opts, _ = _PHASE_SPEC[phase]
    # The phase's own flags are read as explore's prefixed ones below, never
    # as explore's of the same name: analyze's `--exclude-analyses` (its
    # setting `exclude`) was copied onto explore's `--exclude-phase` and
    # refused as given with the phases to run.
    own = {kwarg for _suffix, kwarg, _ in opts}
    for name, value in vars(args).items():
        if hasattr(explored, name) and name not in ("command", "agent") and name not in own:
            setattr(explored, name, value)
    for _suffix, kwarg, _ in opts:
        setattr(explored, f"{phase}__{kwarg}", getattr(args, kwarg, None))
    explored.command = phase
    explored.include = [_PHASE_TO_ORCH[phase]]
    return _cmd_explore(explored)


#: What each phase reaches for, and where to get it. Grouped because a
#: missing backend matters only for what it is needed for: a trajectory
#: analysis does not care that OpenMM is absent, and saying so unqualified
#: reads as a broken install.
_BACKENDS: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    ("to run a simulation", (
        ("OpenMM", "openmm", "conda install -c conda-forge openmm"),
        ("PDBFixer", "pdbfixer", "conda install -c conda-forge pdbfixer"),
    )),
    ("to prepare a ligand", (
        # openff-toolkit has no PyPI distribution, so no pip command reaches
        # it whatever extra is named. Saying "pip install the ligand extra"
        # here sent people to something that could not work.
        ("OpenFF toolkit", "openff.toolkit",
         "conda install -c conda-forge openff-toolkit"),
        ("OpenMM force fields", "openmmforcefields",
         "conda install -c conda-forge openmmforcefields"),
        ("RDKit", "rdkit", "conda install -c conda-forge rdkit"),
        ("PROPKA", "propka", "conda install -c conda-forge propka"),
        # A capability rather than a module, answered by _CAPABILITIES. The
        # toolkit loads without anything to compute a ligand's AM1-BCC
        # charges, and conda-forge's openff-toolkit does not bring
        # AmberTools, so the row above being installed says nothing here.
        ("AM1-BCC charges", "am1bcc",
         "conda install -c conda-forge ambertools"),
    )),
    ("to write the report as a PDF", (
        ("WeasyPrint", "weasyprint", "conda install -c conda-forge weasyprint"),
    )),
    ("to make a movie in the GUI", (
        # A program rather than a module, answered by _CAPABILITIES: the
        # ffmpeg the GUI would run, found as it finds it.
        ("ffmpeg", "ffmpeg", "conda install -c conda-forge ffmpeg"),
    )),
    ("for optional extras", (
        ("UMAP", "umap", "conda install -c conda-forge umap-learn"),
        ("PLUMED", "openmmplumed", "conda install -c conda-forge openmm-plumed"),
    )),
)

#: Rows of ``_BACKENDS`` that importing cannot answer, each with the function
#: that can: it returns what provides the capability, or None where nothing
#: does. Setup asks the same function before it prepares a ligand, so the two
#: cannot disagree.
_CAPABILITIES: dict[str, tuple[str, str]] = {
    "am1bcc": ("fastmdxplora.setup.ligand", "am1bcc_provider"),
    "ffmpeg": ("fastmdxplora.movies", "find_ffmpeg"),
}


def _probe_backends(import_names: tuple[str, ...]) -> dict[str, tuple[str, str]]:
    """Whether each backend will load, tested in a process of its own.

    Importing is the only honest test -- a package can be installed and still
    fail to load -- but the failure is not always quiet or catchable. Importing
    WeasyPrint without Pango raises from the dynamic loader, and prints five
    lines about its installation guide on the way. Redirecting Python's stderr
    did not stop them, and neither did redirecting the file descriptor: the
    first attempt at this passed its test only because the test faked the
    message with a print, which is the assumption being checked rather than
    the behaviour.

    A subprocess ends the argument. Its output is captured whatever writes it
    and however far down, and a backend that fails hard cannot take this
    command with it. One process probes them all, so the cost is a single
    interpreter start rather than one per backend.

    It reports as it goes: each name before it is imported, each answer
    after. A backend that ends the interpreter -- a C extension built against
    the wrong ABI segfaults on import -- is then known by name, reported as
    broken with how the interpreter ended, and the names after it are probed
    in a fresh process. The whole answer used to be written once at the end,
    so a crash lost it, and the fallback then imported every backend in this
    process: the one that had just killed an interpreter killed the command,
    silently, with its own exit code. A hang is treated the same way.
    Checking in this process is kept for when no subprocess can be started at
    all, which is what it was written for.
    """
    import json
    import subprocess
    import sys
    import tempfile

    script = (
        "import json, sys\n"
        "checks = json.loads(sys.argv[3])\n"
        "with open(sys.argv[2], 'a', encoding='utf-8') as out:\n"
        "    for name in json.loads(sys.argv[1]):\n"
        "        out.write(json.dumps({'trying': name}) + '\\n')\n"
        "        out.flush()\n"
        "        try:\n"
        "            if name in checks:\n"
        "                module, function = checks[name]\n"
        "                got = getattr(__import__(module, fromlist=[function]), function)()\n"
        "                row = [name, 'installed' if got else 'missing', str(got or '')]\n"
        "            else:\n"
        "                __import__(name)\n"
        "                row = [name, 'installed', '']\n"
        "        except ImportError:\n"
        "            row = [name, 'missing', '']\n"
        "        except BaseException as exc:\n"
        "            row = [name, 'broken', str(exc).split(':')[0][:60]]\n"
        "        out.write(json.dumps({'result': row}) + '\\n')\n"
        "        out.flush()\n"
    )
    timeout_s = 120
    found: dict[str, tuple[str, str]] = {}
    remaining = list(import_names)
    detail = ""
    try:
        with tempfile.TemporaryDirectory() as work:
            for attempt in range(len(import_names) + 1):
                if not remaining:
                    break
                answer = Path(work) / f"backends-{attempt}.jsonl"
                try:
                    finished = subprocess.run(
                        [sys.executable, "-c", script, json.dumps(remaining), str(answer),
                         json.dumps(_CAPABILITIES)],
                        capture_output=True, text=True, timeout=timeout_s, check=False,
                    )
                    ended = _how_the_probe_ended(finished.returncode)
                except subprocess.TimeoutExpired:
                    ended = f"did not finish loading within {timeout_s} s"
                trying = None
                lines = answer.read_text(encoding="utf-8").splitlines() if answer.is_file() else []
                for line in lines:
                    record = json.loads(line)
                    if "trying" in record:
                        trying = record["trying"]
                    else:
                        name, state, why = record["result"]
                        found[name] = (state, why)
                        trying = None
                if trying is None:
                    break
                found[trying] = ("broken", ended)
                remaining = [name for name in remaining if name not in found]
        if found or not import_names:
            # Anything a finished process never reached was not reached
            # because an earlier backend ended it past recovery; say so
            # rather than leave a gap the caller would read as a KeyError.
            return {name: found.get(name, ("broken", "not reached by the check"))
                    for name in import_names}
        detail = "the check answered nothing"
    except Exception as exc:  # noqa: BLE001
        detail = f"{type(exc).__name__}: {exc}"[:80]
    print(f"  (checked in this process: {detail})")
    checked: dict[str, tuple[str, str]] = {}
    for name in import_names:
        try:
            if name in _CAPABILITIES:
                module, function = _CAPABILITIES[name]
                got = getattr(__import__(module, fromlist=[function]), function)()
                checked[name] = ("installed" if got else "missing", str(got or ""))
                continue
            __import__(name)
            checked[name] = ("installed", "")
        except ImportError:
            checked[name] = ("missing", "")
        except BaseException as exc:  # noqa: BLE001 - any load failure counts
            checked[name] = ("broken", str(exc).split(":")[0][:60])
    return checked


def _how_the_probe_ended(returncode: int) -> str:
    """What a probe that stopped mid-import said on the way out."""
    if returncode < 0:
        import signal

        try:
            name = signal.Signals(-returncode).name
        except ValueError:
            name = f"signal {-returncode}"
        return f"crashed the interpreter on import ({name})"
    return f"ended the interpreter on import (exit code {returncode})"


#: What a phase cannot run without, and what it does less of without the rest.
#: Named by the group in ``_BACKENDS`` that already says what those packages
#: are for, so a backend added to a group is one the phases needing that group
#: are reported as needing.
#:
#: The distinction matters: setup prepares a protein with OpenMM and PDBFixer
#: alone, and only a *ligand* needs the chemistry stack. Reporting setup as
#: unavailable there would send somebody installing four packages for a run
#: that would have worked.
_PHASE_NEEDS: dict[str, tuple[tuple[str, ...], tuple[tuple[str, str], ...]]] = {
    "setup": (("to run a simulation",),
              (("to prepare a ligand", "proteins only"),)),
    "simulation": (("to run a simulation",), ()),
    # Analysis runs on a PyPI install alone, which is what the PyPI package is
    # for. The report does too; the PDF is one format of several.
    "analysis": ((), ()),
    "report": ((), (("to write the report as a PDF", "no PDF"),)),
}


def _backends_in(group_names: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """The (display name, import name) of every backend in those groups."""
    by_group = {group: backends for group, backends in _BACKENDS}
    return tuple(
        (display, import_name)
        for group in group_names
        for display, import_name, _hint in by_group.get(group, ())
    )


def _phase_status(phase: str, probed: dict[str, tuple[str, str]]) -> str:
    """Whether the phase will run here, and what it will not do if it does."""
    required, conditional = _PHASE_NEEDS[phase]

    def absent(groups: tuple[str, ...]) -> list[str]:
        # "installed" is the word the probe uses; comparing against any other
        # reports every backend missing, which is the same contradiction
        # pointing the other way.
        return [display for display, import_name in _backends_in(groups)
                if probed[import_name][0] != "installed"]

    missing = absent(required)
    if missing:
        return "needs " + ", ".join(missing)
    limits = [note for group, note in conditional if absent((group,))]
    return "ready" + (f" ({', '.join(limits)})" if limits else "")


def _cmd_scene(args: argparse.Namespace) -> int:
    """A view of a study written as a MolViewSpec scene."""
    import shutil

    from fastmdxplora.gui.saved_views import views_of
    from fastmdxplora.gui.viewer_selections import selections_of
    from fastmdxplora.scenes import write_scene

    study = Path(args.study)
    if not study.is_dir():
        print(f"fastmdx: {study} is not a study's folder.", file=sys.stderr)
        return 2
    view: dict = {}
    if args.view:
        found = [v for v in views_of(study)["views"] if v["name"] == args.view]
        if not found:
            names = ", ".join(v["name"] for v in views_of(study)["views"]) or "none"
            print(f"fastmdx: no view named {args.view!r} (saved: {names}).", file=sys.stderr)
            return 2
        view = {k: v for k, v in found[0].items() if k != "name"}
    if args.frame is not None:
        view["frame"] = args.frame
    name = args.name or args.view or "scene"
    said = write_scene(study, name, view,
                       selections=None if args.no_selections
                       else selections_of(study)["selections"])
    if not said.get("ok"):
        print(f"fastmdx: {said.get('reason')}", file=sys.stderr)
        return 1
    print(f"Wrote {said['path']}" + (f" (frame {said['frame']})" if said.get("frame") is not None
                                     else " (the structure)"))
    for note in said.get("notes") or []:
        print(f"  {note}")
    if args.output:
        shutil.copyfile(said["path"], args.output)
        print(f"Copied to {args.output}")
    return 0


def _cmd_movie(args: argparse.Namespace) -> int:
    """A movie of a study's frames, rendered by its Viewer."""
    from fastmdxplora.movie_maker import make_movie

    changes = {key: getattr(args, key) for key in ("representation", "colour", "superposed")
               if getattr(args, key) is not None}
    made = make_movie(args.study, name=args.name, view=args.view, changes=changes or None,
                      first=args.first, last=args.last, every=args.every,
                      between=args.between, fps=args.fps, size=args.size, turn=args.turn,
                      time=not args.no_time, said=lambda text: print(text, flush=True))
    if not made.get("ok"):
        print(f"fastmdx: {made.get('reason')}", file=sys.stderr)
        return 1
    print(f"Made {made['path']}: {made['frames']} frames, {made['seconds']} s, "
          f"{made['width']} x {made['height']}, {made['format'].upper()} ({made['codec']}), "
          f"{made['bytes'] / 1e6:.1f} MB"
          + (f", {made['between']} frame{'s' if made['between'] > 1 else ''} in between "
             "each two played, interpolated"
             if made.get("between") else "") + ".")
    print(f"  Rendered by the Viewer in {made['browser']}; encoded as {made['encoder']}.")
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    """The settings two studies or Configs differ in."""
    import json as _json

    from fastmdxplora.config.diff import config_of, differences

    first, first_file = config_of(args.first)
    second, second_file = config_of(args.second)
    found = differences(first, second)
    asked = [d for d in found if not d.where_only]
    if args.json:
        print(_json.dumps({"first": str(first_file), "second": str(second_file),
                           "differences": [d.as_record() | {"where_only": d.where_only}
                                           for d in found]},
                          indent=2, default=str))
        return 1 if asked else 0

    def said(value: object) -> str:
        from fastmdxplora.config.diff import ABSENT

        return "(not set)" if value is ABSENT else _json.dumps(value, default=str)

    print(f"{args.first} ({first_file.name}) against {args.second} ({second_file.name})")
    if (first_file.name == "resolved_config.yml") != (second_file.name == "resolved_config.yml"):
        print("  One is a study and one a Config: what the software resolved when the study "
              "ran (force field files, the water model) shows as a difference too.")
    if not asked:
        print("  They ask for the same study.")
    else:
        width = min(44, max(len(d.setting) for d in asked))
        print(f"  {len(asked)} setting{'s' if len(asked) != 1 else ''} differ:")
        for d in asked:
            print(f"    {d.setting:<{width}}  {said(d.first)}  ->  {said(d.second)}")
    where = [d.setting for d in found if d.where_only]
    if where:
        print(f"  Written differently only in: {', '.join(where)}")
    return 1 if asked else 0


def _cmd_select(args: argparse.Namespace) -> int:
    """Show what a selection matches, before a run depends on it.

    A selection that matches no atoms is refused when a study starts. A
    selection that matches the *wrong* atoms is not an error and cannot be
    made one -- `resid 189` and `resSeq 189` are both valid, both non-empty,
    and name different residues in any structure that is not numbered from
    one without gaps. This prints what the expression actually resolves to.
    """
    import mdtraj as md

    structure = Path(args.structure)
    if not structure.is_file():
        print(f"fastmdx: no such structure: {structure}", file=sys.stderr)
        return 2

    try:
        topology = md.load(str(structure)).topology
    except Exception as exc:  # mdtraj raises a variety of types
        print(f"fastmdx: could not read {structure}: {exc}", file=sys.stderr)
        return 2

    try:
        indices = topology.select(args.expression)
    except Exception as exc:
        print(f"fastmdx: {args.expression!r} is not a valid selection: {exc}",
              file=sys.stderr)
        return 2

    print(f"{args.expression!r} against {structure.name}")
    print(f"  {len(indices)} of {topology.n_atoms} atoms")
    from fastmdxplora.ligand_detection import misread_said

    misread = misread_said(args.expression)
    if misread:
        print(f"  {misread}")

    if len(indices) == 0:
        # Said here rather than left for the reader to infer, because an
        # empty match is the one case where the next step is obvious.
        print()
        if misread:
            return 1
        print("  Nothing matched. If you are naming residues from a paper, a")
        print("  figure or a PDB entry, the number in them is `resSeq`;")
        print("  `resid` counts residues from zero in file order.")
        return 1

    residues = []
    for index in indices:
        residue = topology.atom(int(index)).residue
        if not residues or residues[-1] is not residue:
            if residue not in residues:
                residues.append(residue)

    limit = None if args.limit == 0 else max(1, int(args.limit))
    if args.atoms:
        shown = [f"{topology.atom(int(i))}" for i in indices]
        label = "atoms"
    else:
        shown = [f"{r.name}{r.resSeq}" for r in residues]
        label = f"{len(residues)} residues"
    print(f"  {label}: ", end="")
    if limit is not None and len(shown) > limit:
        print(", ".join(shown[:limit]) + f", ... ({len(shown) - limit} more)")
    else:
        print(", ".join(shown))
    return 0


def _info_record() -> dict[str, Any]:
    """What `fastmdx info` reports, as data.

    One collection behind both forms, so the text a person reads and the
    JSON a program reads cannot disagree about what is installed.
    """
    import platform

    from fastmdxplora.provenance import source_provenance

    # A phase is not available because its module imports. It said so anyway:
    # a pip install reported setup and simulation "available" three lines
    # above OpenMM and PDBFixer "missing", which is the same screen
    # contradicting itself -- and the same defect this command was fixed for
    # one block down.
    probed = _probe_backends(tuple(
        import_name
        for _group, backends in _BACKENDS
        for _display, import_name, _hint in backends
    ))
    phases: dict[str, str] = {}
    for name in ("setup", "simulation", "analysis", "report"):
        try:
            module = __import__(f"fastmdxplora.{name}", fromlist=["run"])
            status = ("missing run()"
                      if not callable(getattr(module, "run", None))
                      else _phase_status(name, probed))
        except Exception as exc:  # noqa: BLE001
            status = f"import error: {exc}"
        phases[name] = status
    backends: dict[str, dict[str, str]] = {}
    for group, members in _BACKENDS:
        for display_name, import_name, install_hint in members:
            state, detail = probed[import_name]
            backends[import_name] = {
                "name": display_name, "needed": group, "state": state,
                "detail": detail, "install": install_hint,
            }
    return {
        "version": __version__,
        "source": source_provenance(),
        "python": platform.python_version(),
        "platform": _platform_record(),
        "phases": phases,
        "backends": backends,
    }


def _platform_record() -> dict[str, Any]:
    """The operating system, and whether FastMDXplora supports it.

    Linux and macOS. Windows is not supported, because AmberTools, which
    gives every ligand its charges, has no Windows build. Nothing refuses to
    run there; this is where it is said.
    """
    import platform

    system = platform.system()
    return {
        "name": {"Darwin": "macOS"}.get(system, system),
        "machine": platform.machine(),
        "supported": sys.platform != "win32",
    }


def _cmd_info(args: argparse.Namespace | None = None) -> int:
    record = _info_record()
    if getattr(args, "json", False):
        import json

        print(json.dumps(record, indent=2))
        return 0
    print("FastMDXplora")
    print(f"  version: {__version__}")
    print(f"  Authors: {__author__}")
    print(f"  DOI:     {__doi__}")
    shown = record["platform"]
    print(f"  Platform: {shown['name']} {shown['machine']}".rstrip())
    if not shown["supported"]:
        print("  Windows is not supported. FastMDXplora supports Linux and macOS.")
    print()
    print("Molecular Dynamics Phases:")
    for name, status in record["phases"].items():
        print(f"  {name:<11} {status}")
    print()
    # Everything a phase reaches for at runtime, grouped by what it is for.
    # This listed two of six, so a PyPI install reported both of them present
    # and said nothing about the toolkit a protein-ligand setup needs -- which
    # is the one question this command exists to answer.
    print("Backends:")
    for group, backends in _BACKENDS:
        print(f"  {group}")
        for display_name, import_name, _hint in backends:
            entry = record["backends"][import_name]
            remedy = {
                "missing": entry["install"],
                "broken": f"installed but will not load ({entry['detail']})",
            }.get(entry["state"], entry["detail"])
            print(f"    {display_name:<22} {entry['state']:<10} {remedy}".rstrip())
    print()
    print(f"Citation: {__citation__}")
    return 0


def _remote_machine(args: argparse.Namespace) -> str:
    """The machine an action is about: named, or the only one there is."""
    from fastmdxplora.remote import machine_names
    from fastmdxplora.remote.machines import UnknownMachine

    named = getattr(args, "action_machine", None) or args.machine
    if named:
        return named
    known = machine_names()
    if len(known) == 1:
        return known[0]
    raise UnknownMachine(
        "Name the machine with --machine"
        + (f": {', '.join(known)} have been inspected." if known
           else ". None has been inspected yet: `fastmdx remote --machine <alias>`."),
        given="", permitted=known)


def _cmd_remote(args: argparse.Namespace) -> int:
    """`fastmdx remote`: machines, and the studies sent to them."""
    from fastmdxplora.remote import (
        forget_machine,
        inspect_machine,
        load_machine,
        machine_names,
        machines_dir,
        readiness,
        this_code,
    )
    from fastmdxplora.remote.describe import (
        describe_machine,
        describe_plan,
        describe_unloadable,
        overview,
        plan_for,
    )

    action = args.remote_action
    if action == "forget":
        forget_machine(args.forget_name)
        print(f"  \u2713 Forgot {args.forget_name}. Nothing on the machine "
              "was changed.")
        return 0
    if action == "install":
        return _remote_install(_remote_machine(args))
    if action == "send":
        return _remote_send(args, _remote_machine(args))
    if action in ("status", "fetch", "cancel"):
        return _remote_job(args)

    if args.machine:
        code = this_code()
        print(f"Inspecting {args.machine} over ssh...")
        machine = inspect_machine(args.machine, code=code)
        print()
        for line in describe_machine(machine, code):
            print(line)
        print()
        verdict = readiness(machine, code)
        if verdict.ready:
            print(f"  \u2713 Ready: {verdict.summary}.")
        else:
            print(f"  \u2717 Not ready: {verdict.summary}.")
            print()
            # An installation that holds the code and cannot load something
            # needs that something, not a second installation beside it;
            # plan_for makes that choice, and says it first.
            plan = plan_for(machine, code)
            for line in describe_unloadable(machine, verdict)[:-1]:
                print(line)
            for line in describe_plan(plan, machine.name):
                print(line)
            if plan.possible:
                print("Or have FastMDXplora run them, after you confirm:")
                print(f"  fastmdx remote install --machine {machine.name}")
        print()
        print(f"Recorded in {machines_dir() / (machine.name + '.json')}")
        return 0

    from fastmdxplora.remote.jobs import job_names, load_job
    from fastmdxplora.remote.send import job_line

    # A record that cannot be read is said, and the others are still listed.
    from fastmdxplora.remote.describe import overview as said_of

    machines, unread, code = [], [], this_code()
    for name in machine_names():
        try:
            machine = load_machine(name)
            said_of([machine], code)  # read as the listing reads it
            machines.append(machine)
        except (ValueError, TypeError, AttributeError, KeyError) as exc:
            unread.append(f"The record for {name!r} could not be read ({exc}). "
                          f"Inspect the machine again to rewrite it.")
    for line in overview(machines, code):
        print(line)
    jobs = []
    for name in job_names():
        try:
            jobs.append(load_job(name))
        except ValueError as exc:
            unread.append(str(exc))
    if jobs:
        print()
        print("Jobs (as last checked; `fastmdx remote status` asks again)")
        for job in jobs:
            print(job_line(job))
    for said in unread:
        print(f"  ! {said}")
    return 0


def _remote_install(name: str) -> int:
    from fastmdxplora.remote.describe import describe_plan
    from fastmdxplora.remote.installer import ask_a_person, install

    def confirm(plan) -> bool:
        print()
        for line in describe_plan(plan, name)[:-3]:
            print(line)
        return ask_a_person(plan)

    print(f"Inspecting {name} over ssh...")
    outcome = install(name, confirm=confirm)
    if outcome.ran == 0 and outcome.verdict is not None and outcome.verdict.ready:
        print(f"  \u2713 Already ready: {outcome.verdict.summary}.")
        return 0
    if outcome.failed_step:
        print(f"\n  \u2717 Stopped at: {outcome.failed_step}")
        print("  Steps before it were left as they are. See the output above.")
        return 1
    verdict = outcome.verdict
    if verdict is not None and verdict.ready:
        print(f"\n  \u2713 Ready: {verdict.summary}.")
        return 0
    print(f"\n  \u2717 Installed, and still not ready: "
          f"{verdict.summary if verdict else 'not re-inspected'}.")
    return 1


def _remote_send(args: argparse.Namespace, name: str) -> int:
    from fastmdxplora.remote.send import describe_sending, prepare, send

    print(f"Checking the Config, and {name} over ssh...")
    sending = prepare(args.config, name, output=args.output_dir,
                      force=args.force, partition=args.partition,
                      time_limit=args.time_limit)
    print()
    for line in describe_sending(sending):
        print(line)
    if args.dry_run:
        print("\nDry run: nothing was sent.")
        return 0
    job = send(sending)
    print(f"\n  \u2713 Started {job.name} on {job.machine} "
          f"({'SLURM job' if job.scheduler == 'slurm' else 'process'} {job.handle}).")
    print(f"  fastmdx remote status {job.name}")
    print(f"  fastmdx remote fetch {job.name}")
    return 0


def _remote_job(args: argparse.Namespace) -> int:
    from fastmdxplora.remote.jobs import FINISHED, job_names, load_job
    from fastmdxplora.remote.send import (
        LEFT_STOPPING_S,
        cancel,
        fetch,
        job_line,
        left_stop_done,
        status,
    )

    action = args.remote_action
    if action == "status":
        unread = []

        def going(name: str) -> bool:
            try:
                return load_job(name).state not in FINISHED
            except ValueError as exc:
                unread.append(str(exc))
                return False

        names = [args.job] if args.job else [n for n in job_names() if going(n)]
        for said in unread:
            print(f"  ! {said}")
        if not names:
            print("No jobs still running. `fastmdx remote` lists them all.")
            return 0
        for job_name in names:
            job = status(job_name)
            print(job_line(job))
            for line in job.extra.get("log_tail", [])[-4:]:
                print(f"      {line}")
        return 0
    if action == "cancel":
        import time

        asked_at = time.time()
        job = cancel(args.job)
        done = left_stop_done(job, asked_at)
        what = ("what its run left going" if job.state != "abandoned"
                else "what its run still had going")
        said = {
            "none": f"  {job.name} had ended ({job.state}); nothing of its run still works "
                    f"on {job.machine}, so nothing was stopped.",
            "stopping": f"  {job.name}: {what} on {job.machine} was asked to stop within "
                        f"the last {LEFT_STOPPING_S // 60} minutes, and stops at its next "
                        "frame; nothing more was sent.",
            "now": f"  \u2713 {job.name}: {what} on {job.machine} was stopped at once, "
                   "without a checkpoint.",
            "sent": f"  \u2713 {job.name} had ended ({job.state}); {what} on {job.machine} "
                    "was asked to stop, and stops at its next frame."
            if job.state != "abandoned" else "",
        }.get(done, "")
        if said:
            print(said + f" Its folder there is left at {job.remote_dir}.")
            return 0
        if job.state != "abandoned":
            print(f"  {job.name} had ended already ({job.state}"
                  + (f", {job.detail}" if job.detail else "")
                  + "); nothing was stopped.")
            return 0
        print(f"  \u2713 {job.name}: {job.state}. Its folder on {job.machine} "
              f"is left at {job.remote_dir}.")
        return 0
    job, warnings = fetch(args.job, with_trajectory=args.with_trajectory)
    print(f"  \u2713 Fetched {job.name} to {job.local_output}")
    for warning in warnings:
        print(f"  {warning}")
    print(f"  Open it with: fastmdx gui --output {job.local_output}")
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    from fastmdxplora.config import generate_template

    out_path = Path(args.config_file)
    if out_path.exists() and not args.force:
        print(
            f"fastmdx: {out_path} already exists. Use --force-overwrite, "
            f"or -f to choose a different file.",
            file=sys.stderr,
        )
        return 2

    text = generate_template(minimal=args.minimal)
    try:
        out_path.write_text(text, encoding="utf-8")
    except OSError as exc:
        # A folder that is not there, one that cannot be written, a name
        # that is a folder: said in one line, as a file that exists is.
        print(
            f"fastmdx: cannot write {out_path}: {exc.strerror or type(exc).__name__}. "
            f"Choose a file in a folder that exists with -f.",
            file=sys.stderr,
        )
        return 2
    kind = "minimal" if args.minimal else "comprehensive"
    print(f"Wrote {kind} config template to {out_path}")
    print(f"Edit it, then run:  fastmdx explore --config {out_path}")
    # Said here, since the template shows FastMDXplora's own defaults and the
    # run fills yours where the config leaves a setting unset.
    from fastmdxplora.config.defaults_file import defaults_for
    from fastmdxplora.config.loader import ConfigError

    try:
        defaults = defaults_for(out_path.expanduser().resolve().parent)
    except ConfigError as exc:
        print(f"Your defaults cannot be used: {exc}")
        return 0
    if defaults is not None and defaults.values:
        print(f"Your defaults ({defaults.path}) fill what it leaves unset when it runs: "
              + ", ".join(f"{name} {value}" for name, value in defaults.settings()) + ".")
    return 0


def _cmd_gui(args: argparse.Namespace, *, panel: str = "") -> int:
    """Serve the full GUI: study builder, exploration, telemetry, and viewer.

    `panel` names where to land. `fastmdx agent` with no request passes
    "agent" and gets the same server on the same port, opened at that
    section -- a note in the URL fragment the page reads on load, not a
    second application. Two commands that started two browsers would be two
    things to learn for one thing to use.
    """
    from fastmdxplora.gui.server import DashboardConfig, serve_dashboard

    from fastmdxplora.gui.accents import ACCENT_ENV, ACCENTS

    if getattr(args, "accent", None):
        # For the page, and for the runs it starts, whose reports take it.
        os.environ[ACCENT_ENV] = args.accent
    if getattr(args, "open", None):
        if getattr(args, "hosted", False) or getattr(args, "output", None) \
                or getattr(args, "demo", None) is not None:
            print("fastmdx gui: --open opens a shared study; it does not go with "
                  "--output, --demo or --hosted.", file=sys.stderr)
            return 2
        from fastmdxplora.refusals import CodedError
        from fastmdxplora.sharing.opening import MOST_BYTES, open_shared

        most = (int(args.open_most_gb * 1024 ** 3) if args.open_most_gb else MOST_BYTES)
        try:
            opened = open_shared(args.open, into=args.open_into, workspace=Path.cwd(),
                                 most_bytes=most, said=print)
        except CodedError as exc:
            print(f"fastmdx gui: {exc}", file=sys.stderr)
            return 2
        args.output = str(opened)
    if getattr(args, "demo", None) is not None:
        if getattr(args, "hosted", False) or getattr(args, "output", None):
            print("fastmdx gui: --demo opens the demo study; it does not go with "
                  "--output or --hosted.", file=sys.stderr)
            return 2
        from fastmdxplora.demo import DemoMissing, copy_demo

        try:
            from fastmdxplora.demo import fetch_demo, packaged

            if packaged() is None:
                fetch_demo(said=print)
            copied = copy_demo(args.demo)
        except DemoMissing as exc:
            print(f"fastmdx gui: {exc}", file=sys.stderr)
            return 2
        except OSError as exc:
            print(f"fastmdx gui: the demo study could not be copied: {exc}", file=sys.stderr)
            return 2
        print(f"The demo study is in {copied}.")
        args.output = str(copied)
    # Without --output there is no run to watch: the working directory is
    # merely where the command was typed. Treating it as an active run made
    # the GUI open on the overview of that run -- an overview of nothing.
    watching_a_run = bool(getattr(args, "output", None))
    output = Path(args.output) if watching_a_run else Path.cwd()
    if watching_a_run:
        from fastmdxplora.gui.browse import holds_no_study

        if holds_no_study(output.expanduser().resolve()):
            # A folder of other things named by mistake: opened as a study it
            # showed an overview of nothing and listed its files as a run's.
            print(f"{output} holds no FastMDXplora study; the GUI opens with no "
                  "study, and lists any studies inside it under All studies.")
            watching_a_run = False
    hosting = None
    if getattr(args, "hosted", False):
        from fastmdxplora.gui.hosting import Hosting, HostingError

        try:
            hosting = Hosting.from_environment(
                args.workspace or Path.cwd(), args.allowed_host,
                getattr(args, "account_url", ""), getattr(args, "runs_url", ""),
                getattr(args, "product_name", ""), getattr(args, "product_tagline", ""),
                getattr(args, "product_logo", ""),
                memory_dir=getattr(args, "memory_dir", ""),
                memory_store=getattr(args, "memory_store", ""))
        except HostingError as exc:
            print(f"fastmdx gui: {exc}", file=sys.stderr)
            return 2
        # The workspace is where the person starts, with no study open, and
        # there is no browser on this machine to open.
        output = hosting.workspace
        watching_a_run = False
        args.no_browser = True
    elif (getattr(args, "workspace", None) or getattr(args, "allowed_host", None)
          or getattr(args, "account_url", None) or getattr(args, "runs_url", None)
          or getattr(args, "product_name", None) or getattr(args, "product_tagline", None)
          or getattr(args, "product_logo", None) or getattr(args, "memory_dir", None)
          or getattr(args, "memory_store", None)):
        print("fastmdx gui: --workspace, --allowed-host, --account-url, --product-name, "
              "--product-tagline, --product-logo, --memory-dir, --memory-store and "
              "--runs-url apply only with --hosted.",
              file=sys.stderr)
        return 2
    # Said once the command is accepted, as the page opens in Cyan for it.
    if os.environ.get(ACCENT_ENV, "").strip().lower() not in ("", *ACCENTS):
        print(f"fastmdx: {ACCENT_ENV}={os.environ[ACCENT_ENV]!r} is not one of "
              f"{', '.join(ACCENTS)}; the accent is cyan.", file=sys.stderr)
    config = DashboardConfig(
        ligand_resname=getattr(args, "ligand_resname", None),
        binding_pocket_cutoff_A=float(
            getattr(args, "binding_pocket_cutoff_A", 5.0) or 5.0
        ),
    )
    # Open the browser only once the server answers. It was opened first,
    # and on a completed-run folder -- more to read before the first
    # response -- the browser reached the port before it was listening and
    # showed "unable to connect" until a refresh. A short poll closes the
    # race; the browser still opens best-effort.
    on_ready = None
    if not getattr(args, "no_browser", False):
        from fastmdxplora.gui.launch_key import open_in_browser

        fragment = f"#{panel}" if panel else ""

        def on_ready(url: str) -> None:
            # `url` carries the key: opened through a private page, never
            # on the browser's command line.
            try:
                open_in_browser(f"{url}{fragment}")
            except Exception:  # noqa: BLE001 - best effort, and said
                print("The browser was not opened: open the address said above.",
                      file=sys.stderr)

    serve_dashboard(
        output=output,
        host=args.host,
        port=args.port,
        config=config,
        home_mode=not watching_a_run,
        on_ready=on_ready,
        hosting=hosting,
    )
    return 0


def _stdout_on_stderr():
    """A context in which whatever is written to stdout goes to stderr:
    Python's prints, the console log's lines (its handler holds the stream
    it was given), and what the C libraries write to the descriptor
    (MDTraj's DCD plugin). Sending ``sys.stdout`` alone left these on
    stdout before a resume's JSON."""
    import contextlib

    from fastmdxplora.utils.native_output import _flush_all

    @contextlib.contextmanager
    def redirected():
        _flush_all()
        try:
            saved = os.dup(1)
        except OSError:
            saved = None
        if saved is not None:
            try:
                os.dup2(2, 1)
            except OSError:
                os.close(saved)
                saved = None
        try:
            with contextlib.redirect_stdout(sys.stderr):
                yield
        finally:
            # Flushed while still sent on, then stdout put back.
            _flush_all()
            if saved is not None:
                try:
                    os.dup2(saved, 1)
                finally:
                    os.close(saved)

    return redirected()


def _cmd_resume(args: argparse.Namespace) -> int:
    """`fastmdx resume STUDY`: carry a stopped study on to its end."""
    import json

    from fastmdxplora.simulation.resume import resume_study

    # Asked for only where the person gave it (`--taken-over`).
    taken = {"taken_over": True} if getattr(args, "taken_over", False) else {}
    try:
        with _then_quiet_once_stopped():
            if getattr(args, "json", False):
                # What the runs print goes to stderr, so the answer on stdout
                # is the one line of JSON a program reads; it followed every
                # phase's progress there, and no JSON reader read it.
                with _stdout_on_stderr():
                    answer = resume_study(args.study, **taken)
            else:
                answer = resume_study(args.study, **taken)
    except KeyboardInterrupt as stop:
        # A Ctrl+C obeyed at once: said as the study then stands, never a
        # traceback; one heard after its last record was written leaves it
        # finished, and is not a stop.
        try:
            from fastmdxplora.gui.workspace import study_state

            finished = study_state(args.study) == "completed"
        except Exception:  # noqa: BLE001 - said as a stop
            finished = False
        if finished:
            print("fastmdx: the study had finished when the stop was heard; nothing is "
                  "left to carry on.", file=sys.stderr)
            return 0
        return _said_stopped_when_asked(args.study, stop)
    failed: list[str] = []
    if getattr(args, "json", False):
        if answer.get("ok") and not _carried_nothing_on(answer):
            failed = _analyses_that_failed(answer.get("study") or args.study)
            if failed:
                answer["analyses_failed"] = failed
        if not answer.get("ok"):
            from fastmdxplora.remedies import remedies_of

            try:
                answer["remedies"] = [remedy.as_record() for remedy in
                                      remedies_of(answer.get("study") or args.study)]
            except Exception:  # noqa: BLE001 - advice, never the outcome
                answer["remedies"] = []
        print(json.dumps(answer, default=str))
    elif answer.get("ok"):
        said = {
            "nothing": "Nothing to do: the study finished.",
            "analysed": "Production was complete; the analyses and report were run.",
            "reported": "Production was complete; its report was written.",
            "continued": "Production was carried on from its last checkpoint, "
                         "joined, and analysed.",
            "restarted": "Production had not begun, so the study was run from its start.",
            "runs": "Every run of the study was carried on or run, and the "
                    "study's comparison across them rebuilt.",
            "judged": "Nothing was simulated: its stopping rule was applied to its "
                      "production as it stands.",
            "records": "Nothing was simulated: the run's records were finished, and it "
                       "reads completed.",
        }
        if answer.get("did") == "reported":
            # What was reported over, and the command that chose it.
            print(answer.get("detail") or said["reported"])
        else:
            print(said.get(answer.get("did"), "Done."))
        if not _carried_nothing_on(answer):
            failed = _say_analyses_that_failed(answer.get("study") or args.study)
        if answer.get("free_energy_owed"):
            print(answer["free_energy_owed"])
        if answer.get("rule_said"):
            # What its rule decided, last of what was done.
            print(f"Its stopping rule: {answer['rule_said']}")
        saved = [str(phase) for phase in answer.get("saved_in_previous") or []]
        if saved:
            # What was saved, by name: the report too only where it was there.
            print(f"Its {' and '.join(saved)} from before "
                  f"{'are' if len(saved) > 1 else 'is'} saved in "
                  f"{' and '.join(f'previous/{phase}' for phase in saved)}.")
        if "production_done_ns" in answer:
            from fastmdxplora.simulation.lengths import FROM_CLOCK
            from fastmdxplora.simulation.sampling_ask import length_said

            ns = answer.get("production_done_ns")
            if ns is not None and answer.get("production_done_source") == FROM_CLOCK:
                from fastmdxplora.report.methods import _ps_said

                # As the methods say a clock.
                print(f"The study's production is now {_ps_said(ns * 1000.0)} "
                      "by the integrator's own clock.")
            elif ns is not None:
                print(f"The study's production is now {length_said(ns)}.")
            else:
                print("The study's production is "
                      + str(answer.get("production_done_source") or "not recorded") + ".")
    else:
        if not answer.get("said_above"):
            # A study of several says its round's end last in its summary.
            print(f"fastmdx: {answer.get('error')}", file=sys.stderr)
        from fastmdxplora.batch.explorer import _what_would_fix_it

        # A round not carried on is fixed as its sentence says: a run's own
        # remedy (`fastmdx resume` for its owed analyses) said otherwise.
        fixes = ([] if answer.get("round_ended")
                 else _what_would_fix_it(answer.get("study") or args.study,
                                         said=str(answer.get("error") or "")))
        if fixes:
            print("\n".join(fixes), file=sys.stderr)
    if answer.get("ok"):
        # Carried on to its end, and an analysis it asked for failed: as a
        # study run whole exits.
        return 1 if _asked_for_that_failed(answer.get("study") or args.study, failed) else 0
    # A stop asked (the round stopped when asked, or the resume itself), as
    # `fastmdx explore` says it: interrupted; a resume a run refused ran
    # nothing, and was not stopped; a round that failed is not a stop, nor
    # a run ended in an error of its own (a worker killed), as `fastmdx
    # explore` counts it.
    state = (answer.get("round_ended") or {}).get("state")
    return (130 if (state == "stopped" or (answer.get("stopped") and state is None))
            and not answer.get("refused") and not answer.get("erred") else 1)


def _cmd_mcp(args: argparse.Namespace) -> int:
    """`fastmdx mcp`: serve an AI app on standard input and output."""
    from fastmdxplora.mcp import serve_stdio
    from fastmdxplora.refusals import StudyError

    try:
        return serve_stdio(args.workspace or Path.cwd(), runs=not args.read_only)
    except StudyError as exc:
        print(f"fastmdx: {exc}", file=sys.stderr)
        return 2


def _startup_dashboard_details(argv: Sequence[str]) -> tuple[str, bool]:
    """Resolve the GUI address shown by the startup wordmark."""
    host = "127.0.0.1"
    port = "8765"
    enabled = (
        "gui" in argv
        or "--dashboard" in argv
        or "--live-dashboard" in argv
        or os.getenv("FASTMDX_DASHBOARD_ACTIVE") == "1"
    )

    for index, token in enumerate(argv):
        if token in {"--dashboard-host", "--host"} and index + 1 < len(argv):
            host = str(argv[index + 1])
        elif token.startswith("--dashboard-host=") or token.startswith("--host="):
            host = token.split("=", 1)[1]

        if token in {"--dashboard-port", "--port"} and index + 1 < len(argv):
            port = str(argv[index + 1])
        elif token.startswith("--dashboard-port=") or token.startswith("--port="):
            port = token.split("=", 1)[1]

    if host in {"0.0.0.0", "::", "[::]"}:
        host = "127.0.0.1"

    url = os.getenv("FASTMDX_DASHBOARD_URL") or f"http://{host}:{port}"
    return url, enabled


def _cmd_dashboard_home() -> int:
    """Start the dashboard home screen for an empty CLI invocation.

    `fastmdx` alone opens the GUI on the folder it was typed in, as
    `fastmdx gui` does: with no study open, the folder its workspace. It
    opened that folder as the study, so a repository checkout was shown as
    a study with no live record and its files listed as the run's."""
    from fastmdxplora.gui.server import serve_dashboard

    serve_dashboard(
        output=Path.cwd(),
        host="127.0.0.1",
        port=8765,
        home_mode=True,
    )
    return 0


def _learn_from(request: str, complete: Any, memory: Any) -> None:
    """After a reply: the request read for the memory, where the person lets
    it learn from chats, and each change said."""
    from fastmdxplora.agent.memory import from_a_chat, worth_reading

    if memory is None or not (memory.use and memory.from_chats) or memory.unreadable \
            or not worth_reading(request):
        return
    try:
        made = from_a_chat(request, complete)
    except Exception:  # noqa: BLE001 - the memory never fails a reply given
        return
    for done in made:
        print(f"  {done.said()} (`fastmdx agent memory` to see or change it)")


def _agent_memory(args: Any) -> int:
    """`fastmdx agent memory`: what the Agent remembers of the person, and
    changing it."""
    from fastmdxplora.agent import memory as kept

    if args.memory_clear and not args.memory_yes and not sys.stdin.isatty():
        # Checked before anything changes, so a command is done whole or not
        # at all.
        print("--clear asks first, in a terminal; from a script, add --yes.")
        return 2
    lines = kept.load_memory().lines

    def numbered(given: Any) -> str | None:
        # The number as the list showed it, checked before anything changes.
        text = str(given).strip()
        at = int(text) if text.isdigit() else 0
        if not 1 <= at <= len(lines):
            print(f"Give a line's number as `fastmdx agent memory` lists it: 1 to "
                  f"{len(lines)}." if lines else "The memory holds no line to change.")
            return None
        return lines[at - 1].id

    forgetting = changing = None
    if args.memory_forget is not None:
        forgetting = numbered(args.memory_forget)
        if forgetting is None:
            return 2
    if args.memory_change is not None:
        changing = numbered(args.memory_change[0])
        if changing is None:
            return 2
    try:
        if args.memory_undo:
            last = next((c for c in reversed(kept.load_memory().changes) if not c.undone), None)
            if last is None:
                print("There is no change to undo.")
                return 2
            done = kept.undo(last.id)
            print(f"Undone: {done.said()}")
        if args.memory_add is not None:
            print(kept.remember(args.memory_add).said())
        if changing is not None:
            print(kept.change(changing, args.memory_change[1]).said())
        if forgetting is not None:
            print(kept.forget(forgetting).said())
        if args.memory_clear:
            memory = kept.load_memory()
            count = len(memory.lines) + len(memory.not_told)
            if not count:
                print("The memory holds nothing to clear.")
            elif not args.memory_yes and input(
                    f"Forget all {count} lines, told or not? [y/N] ").strip().lower() \
                    not in ("y", "yes"):
                print("Nothing forgotten.")
                return 1
            else:
                print(f"Forgot {kept.forget_all()} lines.")
        if args.memory_use is not None or args.memory_learn is not None:
            kept.set_switches(
                use=args.memory_use,
                from_chats=None if args.memory_learn is None else args.memory_learn == "on")
    except kept.MemoryRefused as exc:
        print(str(exc))
        return 2
    except OSError as exc:
        print(f"The memory could not be written: {exc}")
        return 1
    memory = kept.load_memory()
    print(f"What the Agent remembers of you ({memory.where}):")
    if memory.unreadable:
        print(f"  It could not be read ({memory.unreadable}); nothing is changed until it "
              "can be.")
    heading = ""
    for n, line in enumerate(memory.lines, 1):
        if line.heading != heading:
            heading = line.heading
            if heading:
                print(f"  {heading}")
        came = "from a chat" if line.source == "chat" else "yours"
        when = line.updated or line.added
        print(f"  {n}. {line.text} ({came}{', ' + when[:10] if when else ''})")
    if not memory.lines:
        print("  Nothing yet.")
    for item in memory.not_told:
        print(f"  Not told: {kept.masked(item.text)} ({item.why})")
    learns = "yes" if memory.use and memory.from_chats else \
        "no (the memory is off)" if memory.from_chats else "no"
    print(f"Told to the Agent: {'yes' if memory.use else 'no'}. Learns from chats: {learns}.")
    if memory.changes and not memory.unreadable:
        print("`fastmdx agent memory --undo` undoes the last change.")
    return 0


def _run_agent(args: Any) -> int:
    """`fastmdx agent` -- choose an AI model, or write a study from a sentence."""
    from pathlib import Path as _Path

    from fastmdxplora.agent import (
        completion_for, describe_choice, propose_config,
    )
    from fastmdxplora.refusals import StudyError, refusal_of

    request = args.request

    if request == "model":
        return _choose_model()
    for name, default in (("memory_add", None), ("memory_forget", None),
                          ("memory_change", None), ("memory_undo", False),
                          ("memory_clear", False), ("memory_yes", False),
                          ("memory_use", None), ("memory_learn", None)):
        # Arguments built by hand (a caller of `_run_agent`) carry none.
        if not hasattr(args, name):
            setattr(args, name, default)
    memory_flags = [flag for flag, given in (
        ("--add", args.memory_add is not None), ("--forget", args.memory_forget is not None),
        ("--change", args.memory_change is not None), ("--undo", args.memory_undo),
        ("--clear", args.memory_clear), ("--yes", args.memory_yes),
        ("--on/--off", args.memory_use is not None),
        ("--learn-from-chats", args.memory_learn is not None)) if given]
    if request == "memory":
        return _agent_memory(args)
    if memory_flags:
        print(f"{', '.join(memory_flags)} go with `fastmdx agent memory`.")
        return 2
    if request == "set":
        # The old name chose an AI model too. It stops rather than writes a
        # study from the word "set", and says where the choosing went.
        print("`fastmdx agent set` is now `fastmdx agent model`.")
        return 2

    if args.request_file:
        try:
            request = _Path(args.request_file).read_text(encoding="utf-8").strip()
        except OSError as exc:
            print(f"Could not read {args.request_file}: {exc}")
            return 1

    if not request:
        # No request is an invitation to converse, and conversing wants a
        # window. The same server `fastmdx gui` starts, landing on the
        # agent panel.
        print(describe_choice())
        print("\nOpening the agent panel. Ctrl-C to stop the server.")
        gui_args = argparse.Namespace(
            output=getattr(args, "agent_output", None),
            host=args.host,
            port=args.port,
            no_browser=args.no_browser,
            ligand_resname=None,
            binding_pocket_cutoff_A=5.0,
        )
        # Through the module attribute rather than the local name, so a
        # test can substitute it. `_cmd_gui` serves until interrupted, and
        # a test that called it for real would hang rather than fail.
        import sys as _sys

        return _sys.modules[__name__]._cmd_gui(gui_args, panel="agent")

    try:
        complete = completion_for()
    except StudyError as exc:
        print(refusal_of(exc).message)
        return 1

    if args.agent_mode == "unvalidated":
        # The mode itself -- an agent writing code outside the schema --
        # is still to come. What exists now is the marking that makes it
        # safe to offer, so the config records it and every figure from an
        # unchecked phase carries it. Writing a config in this mode is
        # therefore honest: it says what the study will be, and the
        # marking will hold whatever produces the output.
        print(
            "Writing a config marked `unvalidated`. Work in this mode goes "
            "outside the schema, so nothing checks the method and every "
            "figure from an unchecked phase is stamped. The agent cannot "
            "yet write code itself; the mode is recorded, and the marking "
            "holds for anything run under it."
        )

    from fastmdxplora.agent.propose import DEFAULT_ATTEMPTS

    from fastmdxplora.agent.tools import Toolbox
    from fastmdxplora.workspace_studies import folder_of_studies

    # Your defaults, from where the config will be written (or here): the
    # Agent is told them, and the config it writes has them filled in.
    from fastmdxplora.config.defaults_file import defaults_for
    from fastmdxplora.config.loader import ConfigError

    try:
        defaults = defaults_for(_Path(args.agent_output).expanduser().resolve().parent
                                if args.agent_output else _Path.cwd())
    except ConfigError as exc:
        print(str(exc))
        return 1
    # What the Agent remembers of the person, as the GUI's Agent is told it.
    from fastmdxplora.agent.memory import load_memory

    try:
        memory = load_memory()
    except Exception:  # noqa: BLE001 - the memory never stops a request
        memory = None
    # Not "Writing a config": the reply may be an answer, a question or an
    # action, and which is known only once it comes.
    # Said as the Agent: its AI model is named only by `fastmdx agent model`.
    print("Thinking...")
    try:
        proposal = propose_config(
            request, complete,
            phases=[p.strip() for p in args.phases.split(",") if p.strip()],
            max_cycles=(DEFAULT_ATTEMPTS if args.attempts is None
                        else int(args.attempts)),
            tools=Toolbox(workspace=folder_of_studies(_Path.cwd())), defaults=defaults,
            memory=memory)
    except StudyError as exc:
        print(refusal_of(exc).message)
        return 1
    code = _said_reply(args, proposal)
    # After the reply is said, and only from words typed: a request read
    # from a file is a file, which the memory never reads.
    if not args.request_file:
        _learn_from(request, complete, memory)
    return code


def _said_reply(args: Any, proposal: Any) -> int:
    """The Agent's reply, said; the command's exit code."""
    from pathlib import Path as _Path

    # What it looked at with the software's own tools, in the page's words,
    # and what each found.
    for look in proposal.looks:
        record = look.as_record()
        print(f"  {record['label']}: {record['found']}")

    # The corrections, shown rather than hidden. They are the only visible
    # sign that anything checked the config, and the count is worth seeing.
    for attempt in proposal.attempts:
        if attempt.refusal is not None:
            print(f"  ✗ {_in_plain_text(attempt.refusal.message)}")
    # What the AI model's calls cost, where the provider said.
    if proposal.usage:
        from fastmdxplora.agent.turns import Usage

        print(f"  Used: {Usage(**proposal.usage).said()}")

    if proposal.answer:
        # A question was asked rather than a study: the answer is the reply.
        print(f"\n{_in_plain_text(proposal.answer)}")
        return 0
    if proposal.action:
        # The command line writes studies; it carries out nothing it is told.
        print(f"\n  The Agent read this as an instruction ({proposal.action}). The "
              "command line writes a config; run, stop and the rest are done in "
              "`fastmdx gui` or with their own commands.")
        return 2
    if proposal.question:
        # Not a failure. The request is short of something only the person
        # can supply -- a structure, most often -- and guessing one would
        # produce a study of the wrong molecule that validates perfectly.
        print(f"\n  ? {_in_plain_text(proposal.question)}")
        for choice in proposal.choices:
            print(f"      - {_in_plain_text(str(choice))}")
        print("\nAdd that to the request and try again.")
        return 2
    if not proposal.accepted:
        print(f"\nGave up after {proposal.cycles} attempt"
              f"{'' if proposal.cycles == 1 else 's'}. The last refusal is above.")
        return 1

    import yaml

    config = dict(proposal.config)
    config["agent"] = args.agent_mode
    # And which AI model, not only that one was used. `agent: assisted` says an
    # AI model was involved; this says which, so the record identifies the
    # software rather than the category.
    from fastmdxplora.agent import load_choice

    chosen = load_choice()
    if chosen is not None:
        config["agent_model"] = f"{chosen.provider}/{chosen.model}"
    text = yaml.safe_dump(config, sort_keys=False)
    # As the page says it, so the two read alike.
    print("  ✓ Accepted first time.\n" if proposal.cycles == 1
          else f"  ✓ Accepted after {proposal.cycles} attempts.\n")
    if proposal.note:
        print(f"  {_in_plain_text(proposal.note)}\n")
    print(text)
    if args.agent_mode == "autonomous":
        if args.budget_hours is None:
            print(
                "\n`--autonomous` runs the study without showing it to "
                "you, so a budget is the only thing left that can stop "
                "it. Give one with --budget-hours."
            )
            return 1
        return _run_staged(args, config)

    if args.agent_output:
        _Path(args.agent_output).write_text(text, encoding="utf-8")
        print(f"Written to {args.agent_output}")
        print(f"Run it with: fastmdx explore -config {args.agent_output}")
    else:
        print("Save it with -o FILE, then run "
              "`fastmdx explore -config FILE`.")
    return 0



_EMPHASIS = re.compile(
    r"(?<![\w*])\*\*(?=\S)(.+?)(?<=\S)\*\*(?![\w*])"
    r"|(?<![\w_])__(?=\S)(.+?)(?<=\S)__(?![\w_])"
    r"|(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])")
_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_CODE = re.compile(r"(`+)[^`\n]*?\1")


def _in_plain_text(text: str) -> str:
    """A reply written for the page, as a terminal shows it: emphasis
    without its asterisks, a link as its words and address. Code in
    backticks is kept as written, since it is what to type (`*.pdb`,
    `src/__init__.py`), and so is a name with underscores in it. Nothing in
    it moves the terminal."""
    from fastmdxplora.agent.turns import _plain as shown

    text = shown(text or "")
    out, at = [], 0
    for code in _CODE.finditer(text):
        out.append(_plain(text[at:code.start()]))
        out.append(code.group(0))
        at = code.end()
    out.append(_plain(text[at:]))
    return "".join(out)


def _plain(text: str) -> str:
    text = _LINK.sub(lambda m: f"{m.group(1)} ({m.group(2)})", text)
    return _EMPHASIS.sub(lambda m: next(g for g in m.groups() if g is not None), text)


def _run_staged(args: Any, config: dict) -> int:
    """`--autonomous`: setup, price it, then the rest if it fits."""
    from pathlib import Path as _Path

    from fastmdxplora.agent import run_in_stages

    from fastmdxplora.naming import default_output_name

    output = _Path(args.agent_output or default_output_name())
    print(f"\nRunning setup, which determines the particle count "
          f"({output})...")
    staged = run_in_stages(config, output,
                           budget_hours=float(args.budget_hours))

    if getattr(staged, "stopped", False):
        print("\n  \u2717 Stopped when asked in setup: nothing was priced or run.")
        return 130
    for note in staged.notes:
        print(f"  {note}")

    if staged.refusal is not None:
        print(f"\n  ✗ {staged.refusal.message}")
        if staged.setup_done:
            print("\nSetup's output is kept, so a shorter study can reuse "
                  "it with `setup_from`.")
        return 1

    # Its study stopped when asked, or a run of it failed: said so, never
    # "Ran within the budget" and 0.
    results = getattr(staged, "results", None)
    rc = _the_study_s_exit(results, output, args)[0] if results else 0
    if rc:
        print("\n  \u2717 " + (f"Stopped when asked; `fastmdx resume {output}` carries it on."
                              if rc == 130 else "A run of the study failed."))
        return rc
    print("\n  ✓ Ran within the budget.")
    return 0


def _more_was_pasted() -> bool:
    """Whether the terminal holds more words than the line just read, which
    are then thrown away: a paste of several lines arrives at once, or over
    a slow connection nearly so. A blank line after it is nothing more."""
    try:
        import select
        import termios
    except ImportError:  # pragma: no cover - Windows
        return False
    try:
        terminal = sys.stdin.fileno()
        before = termios.tcgetattr(terminal)
    except (OSError, ValueError, AttributeError, termios.error):
        return False  # not a terminal
    # A last line without its end is only seen letter by letter.
    each = [*before[:3], before[3] & ~termios.ICANON, *before[4:]]
    more = b""
    try:
        termios.tcsetattr(terminal, termios.TCSANOW, each)
        while select.select([terminal], [], [], 0.3)[0]:
            read = os.read(terminal, 4096)
            if not read:
                break
            more += read
    except (OSError, termios.error):
        pass
    finally:
        termios.tcsetattr(terminal, termios.TCSANOW, before)
    return bool(more.strip())


def _choose_model() -> int:
    """`fastmdx agent model` -- pick a provider and, optionally, store a key."""
    from fastmdxplora.agent import (
        PROVIDERS, ModelChoice, describe_choice, load_choice, save_choice,
    )
    from fastmdxplora.agent.models import (
        default_model, environment_key, list_models, none_suggested, reads_newest,
        save_cache_for, stored_key,
    )
    from fastmdxplora.credentials import is_a_key, sendable, shown_address, usable_address
    from fastmdxplora.refusals import StudyError

    # What is in use first, so a look at the choice is not a change to it:
    # nothing is saved unless an AI model is picked below.
    if load_choice() is None:
        print("No AI model chosen yet.\n")
    else:
        print("In use: " + describe_choice() + "\n")
    names = list(PROVIDERS)
    print("AI model:")
    for index, name in enumerate(names, 1):
        print(f"  [{index}] {PROVIDERS[name]['label']}")
    try:
        picked = names[int(input("> ").strip()) - 1]
    except (ValueError, IndexError, EOFError, KeyboardInterrupt):
        print("Nothing chosen.")
        return 1

    base_url = ""
    if picked == "compatible":
        print("\nAnything speaking the OpenAI chat shape. For example:")
        for label, url, model in PROVIDERS[picked].get("examples", ()):
            print(f"  {label:<16} {url:<34} AI model: {model}")
        base_url = input("\nBase URL: ").strip()
        if not base_url:
            print("A base URL is needed for an OpenAI-compatible server.")
            return 1
        try:
            base_url = usable_address(base_url)
        except StudyError as exc:
            print(f"{exc} Nothing is saved.")
            return 1

    # The key before the AI model, so the provider's own list can be read
    # with it: a name written in goes stale (`gpt-5` was shut down).
    env_name = str(PROVIDERS[picked]["env"])
    saved_key = stored_key(ModelChoice(picked, "", base_url))
    if saved_key:
        print(f"API key (leave blank to use the one saved, or type - to remove it; "
              f"{env_name} in the environment is used first when set):")
    else:
        none = "if the server asks for none, or " if picked == "compatible" else ""
        print(f"API key (leave blank {none}to read {env_name} from the environment "
              "instead):")
    typed = input("> ")
    if _more_was_pasted():
        # Its first line would be saved as the key, over a good one, and its
        # second taken for the AI model's name.
        print("The key was pasted on more than one line, so only part of it was read. "
              "Nothing is saved. Paste it again on one line.")
        return 1
    try:
        key = sendable(typed, named="the key given")
    except StudyError as exc:
        print(f"{exc} Nothing is saved.")
        return 1
    removing = key == "-"
    if removing:
        key = ""

    # The newest of the default's family the provider offers, asked with
    # that key; none where it cannot be asked, and the name is typed.
    offered: tuple = ()
    # A key being removed is not asked with: with none given, the list
    # would be read with the saved one.
    if reads_newest(picked) and not (removing and saved_key
                                     and not environment_key(picked)):
        try:
            offered = list_models(ModelChoice(picked, "", base_url), key=key)
        except Exception:  # noqa: BLE001 - a name can still be typed
            offered = ()
    suggested = default_model(picked, offered)
    if not suggested and reads_newest(picked):
        print(none_suggested(picked, offered,
                             key_known=bool(key or (saved_key and not removing)
                                            or environment_key(picked))))
    prompt = (f"AI model [{suggested}]: " if suggested else "AI model: ")
    model = input(prompt).strip() or suggested
    if not model:
        print("An AI model name is needed.")
        return 1
    if is_a_key(model, key):
        print("What was given as the AI model's name looks like a key. Nothing is saved.")
        return 1

    cache = "auto"
    if picked == "anthropic":
        print("Keep the instructions in Anthropic's cache for [auto]: auto (an hour on "
              "the Agent page, five minutes here), 1h or 5m. An hour costs twice the "
              "input price to write instead of 1.25 times, and a reply after a pause "
              "still reads them at a tenth.")
        cache = input("> ").strip().lower() or "auto"
        if cache not in ("auto", "1h", "5m"):
            print(f"{cache!r} is not auto, 1h or 5m.")
            return 1

    # One choice is saved at a time: another provider's key saved before
    # goes with it, and is said to.
    before = load_choice()
    replaced = (before is not None and (before.provider, before.base_url) != (picked, base_url)
                and stored_key(before))
    where = save_choice(ModelChoice(picked, model, base_url), key=key,
                        remove_key=removing)
    save_cache_for(cache)
    print(f"\n  ✓ Saved to {where}")
    in_env = bool(environment_key(picked))
    first = (f" {env_name} in the environment is used first while it is set."
             if in_env else "")
    if key:
        print("  ✓ Key saved there, readable only by you. It is never written into "
              f"a study.{first}")
    elif saved_key and removing:
        print("  ✓ The key saved before is removed."
              + (f" {env_name} in the environment is used." if in_env else ""))
    elif saved_key and in_env:
        print(f"  ✓ The key saved before stays saved.{first}")
    elif saved_key:
        print("  ✓ The key saved before is used.")
    elif in_env:
        print(f"  ✓ No key saved; {env_name} in the environment is used.")
    if replaced:
        whose = (f"key saved before for {shown_address(before.base_url)}" if before.base_url
                 else f"{PROVIDERS[before.provider]['label']} key saved before")
        print(f"  ✓ The {whose} is removed: one choice and its key are saved at a time.")
    if picked == "compatible" and not key and not in_env and (removing or not saved_key):
        print("  No key saved: the server is asked without one. If it wants one, run "
              "`fastmdx agent model` again and give it.")
    elif not key and not in_env and (removing or not saved_key):
        print(f"  No key saved, and {env_name} is not set: set it, or run "
              "`fastmdx agent model` again with a key, before asking the Agent.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """The command, with a stop after its study's listener has ended (its
    summary said, the command's last lines) taken as the stop under way
    (`runner._quiet_once_stopped`): a fourth SIGTERM there ended the
    process (143), and a Ctrl-C by the signal, the study stopped and
    recorded. Anything that waits for the person after the study (its GUI,
    `--dashboard`) puts the command's handlers back first
    (`_listening_as_the_command_began`). Run as the console script (no
    ``argv``) the process then ends, and they are left as they are: put
    back, a stop in its shutdown (some 600 ms) still ended it by the signal.
    Called in a process that goes on (a notebook, a test), they are put
    back as it returns."""
    import signal

    from fastmdxplora.simulation import runner

    before = {}
    for number in (signal.SIGINT, signal.SIGTERM):
        try:
            before[number] = signal.getsignal(number)
        except (ValueError, OSError):  # pragma: no cover - a platform without it
            continue
    given = list(sys.argv[1:] if argv is None else argv)
    # Only a command that runs a study and then ends: not the GUI, the
    # Agent or a server, which go on after a study they ran.
    runner._QUIET_ONCE_STOPPED = bool(
        next((word for word in given if not word.startswith("-")), None)
        in ("explore", "xplore", "resume"))
    runner._A_STUDY_HEARD_A_STOP = runner._ITS_STOP_SAID = False
    runner._stop_signals_heard.clear()
    _COMMAND_S_HANDLERS.clear()
    _COMMAND_S_HANDLERS.update(before)
    _COMMAND_LINE[:] = given
    try:
        return _main(argv)
    finally:
        if argv is not None:
            _listening_as_the_command_began()
            for number, handler in _HANDLERS_BEFORE_ITS_GUI.items():
                signal.signal(number, handler)
        _HANDLERS_BEFORE_ITS_GUI.clear()
        runner._A_STUDY_HEARD_A_STOP = runner._ITS_STOP_SAID = False
        runner._stop_signals_heard.clear()
        _COMMAND_S_HANDLERS.clear()
        _COMMAND_LINE.clear()


@contextmanager
def _then_quiet_once_stopped():
    """The command's work (its studies and what runs between them), then
    quiet where one of them heard a stop (`runner._quiet_if_a_study_heard_a_stop`)."""
    from fastmdxplora.simulation import runner

    try:
        yield
    finally:
        runner._quiet_if_a_study_heard_a_stop()


#: SIGINT's and SIGTERM's handlers as the command began (`main`).
_COMMAND_S_HANDLERS: dict[int, Any] = {}
#: The command's own line, as given after `fastmdx` (`main`).
_COMMAND_LINE: list[str] = []


def _listening_as_the_command_began() -> None:
    """The command's own SIGINT and SIGTERM handlers put back, where a
    stopped study left them ignored (`runner._quiet_once_stopped`), and no
    later study leaves them so: before anything that waits for a Ctrl-C
    (`explore --dashboard` waited for ever, Ctrl-C and SIGTERM ignored)."""
    import signal

    from fastmdxplora.simulation import runner

    runner._QUIET_ONCE_STOPPED = False
    for number, handler in _COMMAND_S_HANDLERS.items():
        try:
            if (signal.getsignal(number) in (signal.SIG_IGN, runner._stopped_when_asked_again)
                    and handler is not None):
                signal.signal(number, handler)
        except (ValueError, OSError, TypeError):  # pragma: no cover
            pass


def _main(argv: Sequence[str] | None = None) -> int:
    # Ensure the CLI can emit its Unicode output (box-drawing banner, "→",
    # "—") regardless of the platform's locale. On machines whose default
    # stdio encoding is ASCII, printing these would otherwise raise
    # UnicodeEncodeError. reconfigure() is available on Python 3.7+ text
    # streams; guard for unusual stream types.
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass

    # Initialize console logging on every CLI invocation. setup_console() is
    # idempotent (no duplicate handlers) and honors FASTMDX_LOG_STYLE /
    # FASTMDX_LOGLEVEL / NO_COLOR.
    from fastmdxplora.utils.logging import own_the_console, setup_console

    setup_console()
    # The CLI owns the terminal, so records are printed once by FastMDXplora's handler
    # rather than also by whatever the root logger has. This used to happen
    # inside setup_console, which meant the library path did it too and
    # cut a caller's logging off from FastMDXplora for the rest of the session.
    own_the_console()

    raw_argv = list(sys.argv[1:] if argv is None else argv)

    # Show the FastMDXplora identity as soon as the CLI starts. Keep version
    # and citation output machine-friendly; help and an empty invocation are
    # intentionally branded.
    # Nor for `mcp`, whose standard output is the protocol's alone.
    if (not any(flag in raw_argv for flag in ("--version", "-V", "--cite", "--json"))
            and raw_argv[:1] != ["mcp"]):
        from fastmdxplora.utils.presenter import get_presenter

        dashboard_url, dashboard_enabled = _startup_dashboard_details(raw_argv)
        get_presenter().welcome(
            dashboard_url=dashboard_url,
            dashboard_enabled=dashboard_enabled,
        )

    if raw_argv[:1] == ["init-config"]:
        # The old name wrote a template too. It stops rather than guesses
        # what its -o meant now, and says where the command went.
        print("fastmdx: `fastmdx init-config` is now `fastmdx config` "
              "(`-o FILE` is now `-f FILE`).", file=sys.stderr)
        return 2

    parser = _build_parser()
    args, extra = parser.parse_known_args(raw_argv)
    if extra:
        parser.error(f"unrecognized arguments: {' '.join(extra)}"
                     + _flags_meant(parser, args.command, extra))

    # Short-circuit cheap flags first so a missing chemistry backend never
    # *blocks* `--cite`, `--version`, or `--help`. These flags are how
    # users diagnose the install gap, so guarding them would defeat their
    # purpose.
    if args.cite:
        print(__citation__)
        return 0
    if args.command is None:
        return _cmd_dashboard_home()

    # No chemistry preflight here, deliberately. Setup and simulation handle
    # missing optional dependencies by recording the skipped work in their
    # manifests, and aborting here would prevent setup-only and config-only
    # workflows -- and stop the test matrix exercising that fallback at all.
    #
    # Two functions used to sit further down this file implementing the other
    # policy, `_needs_chemistry` and `_missing_chemistry_backends`. They had
    # no caller once this decision was taken, `_needs_chemistry` referenced a
    # `_CHEMISTRY_PHASES` that was never defined -- so calling it raised
    # NameError -- and `tests/conftest.py` carried an autouse fixture
    # neutralising the second of them for all 3,171 tests. All three are
    # removed. The decision is here, in one place, and nothing half-implements
    # its opposite. If the fail-fast policy is wanted instead, it is a change
    # to this comment and a call on the next line, not a resurrection.

    if args.command == "agent":
        return _run_agent(args)

    if args.command == "config":
        return _cmd_config(args)
    if args.command == "gui":
        return _cmd_gui(args)
    if args.command == "resume":
        return _cmd_resume(args)
    if args.command == "mcp":
        return _cmd_mcp(args)

    # Commands that build an orchestrator can hit config-file errors;
    # surface those cleanly rather than as a traceback.
    from fastmdxplora.config import ConfigError

    try:
        if args.command in ("explore", "xplore"):
            return _cmd_explore(args)
        if args.command in ("setup", "simulate", "analyze", "report"):
            return _cmd_phase(args.command, args)
        if args.command == "info":
            return _cmd_info(args)
        if args.command == "select":
            return _cmd_select(args)
        if args.command == "diff":
            return _cmd_diff(args)
        if args.command == "scene":
            return _cmd_scene(args)
        if args.command == "movie":
            return _cmd_movie(args)
        if args.command == "remote":
            return _cmd_remote(args)
    except ConfigError as exc:
        print(f"fastmdx: config error: {exc}", file=sys.stderr)
        return 2
    except (RuntimeError, ValueError) as exc:
        # A study that stops before it starts says so once. These carry a
        # written explanation -- a selection matching no atoms, a system that
        # could not be prepared -- and the stack behind them names batch and
        # setup internals, which is forty lines telling the reader nothing
        # they can act on. The traceback is still available by raising the
        # logging level; what a user needs is the sentence.
        print(f"fastmdx: {exc}", file=sys.stderr)
        logger.debug("stopping after %s", type(exc).__name__, exc_info=True)
        return 1
    except FileExistsError as exc:
        # Refusing to overwrite a previous run is a decision, not a crash:
        # said plainly, with what to do about it, and no traceback.
        print(f"fastmdx: {exc}", file=sys.stderr)
        return 2

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
