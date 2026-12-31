# The FastMDXplora Config

A FastMDXplora Config is the whole description of a study: the system, how it
is prepared, how it is simulated, how it is analysed, and how it is written up.
Capture that and the four phases run themselves.

It is written as YAML, which is the format rather than the thing. The same Config
drives the [GUI](gui.md), the [CLI](cli.md) and the [API](api.md), and each of
them can write one, as can the [Agent](agent.md).

```bash
fastmdx config -f study.yml      # a commented template with every setting
fastmdx explore --config study.yml
```

---

## The shape of it

```yaml
output: runs/study                # where everything goes

systems:                          # one or more; always a list
  - system: 1UBQ
    id: wild_type                 # optional; s1, s2… if omitted

include_phase: [setup, simulation, analysis, report]   # which phases

setup:
  ph: 7.4
  forcefield: amber-openff

simulation:
  duration_ns: 100
  temperature_K: 310

analysis:
  include: [rmsd, rmsf, rg, ss]

report:
  author: A. Researcher
```

**Every block is optional.** `systems:` is the only key a run requires, and a
single system still goes in the list. What you leave out takes its default.

The smallest useful Config is four lines:

```yaml
systems:
  - system: 1UBQ
output: runs/ubiquitin
```

---

## The sixteen top-level keys

Nothing else is accepted at the top level; an unknown key is refused with the
nearest match.

### The study

| Key | Type | What it is |
|---|---|---|
| `systems` | list | **Required.** One entry per system. See below |
| `output` | str | Where everything goes. Defaults to `./fastmdxplora_<system>_study_<UTC timestamp>` |
| `include_phase` | list | Which phases to run: `setup`, `simulation`, `analysis`, `report`. Written earlier as `include`, still read; `resolved_config.yml` writes `include_phase` |
| `exclude_phase` | list | Which phases to skip. Mutually exclusive with `include_phase`. Written earlier as `exclude`, still read |

### The phases

| Key | What it holds |
|---|---|
| `setup` | 48 settings: structure, ligand, membrane, solvent, force field, forces |
| `simulation` | 45 settings: length, conditions, integrator, platform, enhanced sampling |
| `analysis` | 16 settings: which analyses, over which atoms, over which frames |
| `report` | 11 settings: title, formats, highlighted regions |

Every setting in each is in the [Config reference](config_reference.md).

### Campaigns

| Key | Type | What it is |
|---|---|---|
| `sweep` | mapping | Vary one or more settings across a cross-product of runs |
| `execution` | mapping | How the runs are scheduled: `mode`, `workers`, `devices`, `continue_on_error` |

### Everything else

| Key | Type | Default | What it is |
|---|---|---|---|
| `explain` | bool | `true` | Say why each step is happening, as it happens |
| `verbose` | bool | `false` | Stream debug logging to the terminal |
| `agent` | str | none | Records that the [Agent](agent.md) wrote this study: `assisted`, `autonomous` or `unvalidated` |
| `agent_model` | str | none | Which AI model wrote it, as `provider/model` |
| `budget_hours` | float | none | A ceiling on GPU hours for the whole study, every run of it. Checked after setup, where the solvated particle count and so the cost are first known, and the study refuses rather than overrunning it. Required by `--autonomous` |
| `decisions` | mapping | none | Why a setting has its value, keyed by the setting's dotted name: `why`, and optionally `source` and `alternatives` |

`agent` and `agent_model` are provenance, not behaviour. They are described in
[The FastMDXplora Agent](agent.md).

`decisions` is a record too: no run reads it. Each entry says why one setting
has the value it has, who or what decided it, and what was set aside:

```yaml
setup:
  ph: 7.0
decisions:
  setup.ph:
    why: the assay buffer is pH 7.0
    source: person        # or agent, or a reference such as a DOI
    alternatives: [7.4]
```

A name that is not a setting is refused, as a misspelled setting is, and so
is an entry without a `why`. The resolved config every run writes carries the
block, and the report gives each reason beside its value, under **Why these
settings** in the methods. The Config Builder writes it from **Why this
value?** under a changed setting; on the command line it is `--decisions`
with the same mapping as YAML or JSON.

---

## Your defaults: `fastmdx-defaults.yml`

FastMDXplora's own defaults (300 K, a 2 fs timestep, pH 7.4) are written in
the schema. A lab has its usual choices too: its assays run at 310 K, it
prepares at pH 7.0, it always uses one force field. Written once in a file
called `fastmdx-defaults.yml` in the folder your studies are saved in, they
fill what a new study leaves unset:

```yaml
# fastmdx-defaults.yml, beside your studies
simulation:
  temperature_K: 310
setup:
  ph: 7.0
decisions:
  simulation.temperature_K:
    why: Our assays run at body temperature.
```

The starting velocities follow: `setup.temperature_K` left unset is each
run's `simulation.temperature_K`, whether that comes from the study, these
defaults, a system entry or a sweep value, and the run's
`resolved_config.yml` says which. A `setup.temperature_K` the study sets
stands.

The file holds the blocks that say how a study is simulated (`setup`,
`simulation`, `analysis`, `report`, `execution`), each setting checked as
a Config's is, and a `why` for any of them. A folder's defaults say how
studies are run, never what is simulated or which study's files are read:
`systems`, `output`, `sweep` and the study's own keys are refused in it,
and so are the settings of one study, since every new study made in the
folder would take them: the study it continues or is prepared from
(`simulation.resume_from`, `resume_unsealed`, `extra_ns`, `setup_from`,
`prepared_from`), the files it analyses and the time
between their frames (`analysis.trajectory`,
`analysis.topology`, `saving_interval_ps`), its structure, ligand, mutations, chains and model
(`setup.fixed_pdb`, `ligand`, `mutations`, `chains`, `model`), where its
starting coordinates come from (`setup.ligand_pose`), and every setting
that names one structure's parts: a ligand's charge and name
(`setup.ligand_net_charge`, `ligand_name`, `ligand_resname`,
`analysis.ligand_resname`,
`simulation.dashboard_ligand_resname`), residues by their numbers
(`setup.residue_states`, `report.region_highlights`), the chain mutated
(`setup.mutation_chain`), the bilayer's place in the structure's frame
(`setup.membrane_center_z_nm`), a structure oriented by hand
(`setup.membrane_orientation_checked`, which turns off the membrane's
stops for a tilted structure and one with no apolar belt), a restraint of
kind distance, angle or torsion in `simulation.restrain`, which names
particular atoms, and one study's title (`report.title`). So are the
biasing blocks (`simulation.umbrella`, `steered`, `metadynamics`,
`plumed`), which bias one study's system along variables chosen for it,
and the analyses' options of one structure in `analysis.options`: the
atoms a distance is measured between (`pair_distance.selection_a`,
`pair_distance.selection_b`), the ligand of any analysis
(`ligand_resname`), its charge and chemistry
(`pl_interactions.ligand_net_charge`, `pl_interactions.ligand_chemistry`),
one protein's measured order parameters and the residues left out of
their comparison (`order_parameters.reference`,
`order_parameters.reference_exclude`), one structure's deposited file
(`bfactor_comparison.structure`) and one study's state record
(`thermodynamics.state_csv`). Position restraints on a selection, and the
selections every structure has (`protein`, `name CA`, `water and name O`,
as `rdf`, `coordination_number` and the ligand analyses' `protein_selection`
take them), are a lab's.

**Which file.** The nearest `fastmdx-defaults.yml` in the study's folder or
a folder above it, as git finds its repository, stopping at your home
folder. A study written to `~/lab/studies/trpcage` reads
`~/lab/studies/fastmdx-defaults.yml`, or `~/lab/fastmdx-defaults.yml`
where there is none closer.

**What it fills, and what it leaves.**

- Only a setting the Config does not give. A value the Config gives is the
  study's, `null` included (FastMDXplora's default, chosen).
- Not a setting the study sweeps: the sweep gives it.
- Not a study that continues another (`simulation.resume_from`): it keeps
  that study's settings. A study prepared from another
  (`simulation.setup_from`) keeps that one's `setup`.
- Not a study run again from its own record (`--output` with no Config):
  the record holds every value it ran with.
- In a study that has run, given a Config again: a phase run again takes
  them, as in a new study, and the terminal says what it ran with before
  where that was another value. A phase not run again is recorded as it ran,
  whatever this file or the Config says now, and the terminal says where
  they differ.
- Not another value for some of an umbrella study's windows
  (`--rerun-window`): what the Config leaves unset is what the windows kept
  ran with, with `--no-defaults` too.
- Not one of two settings that answer one question where the Config gives
  the other: the file's `analysis.include` is not filled beside the
  study's `analysis.exclude`.

**Each value it fills is said.** The terminal names each one as the run
starts. The study's `decisions` records it with `source:
fastmdx-defaults.yml` and the file's `why` (or "Your usual value, from
fastmdx-defaults.yml."), so the report's **Why these settings** says
which values were your lab's. The resolved config records the value itself,
so the study runs the same again without the file.

**Everywhere a study starts.** `fastmdx explore` and the phase commands,
the GUI's Run (which runs `fastmdx explore`), the Config Builder (which
marks such a field **Your default**), the Agent (which is told them, cites
them, and has them filled in what it writes) and an AI app (`check_study`
and `save_study` fill them). `fastmdx config` names them under the template
it writes, since the template shows FastMDXplora's own. A file that is
there and wrong is said and the study does not start; it is never passed
over. A Config the validator accepts that your defaults would make it
refuse is refused with the file named, before anything runs.

To run one study without them, `fastmdx explore --no-defaults`.

---

## `systems`

Always a list, even for one system. Each entry:

```yaml
systems:
  - system: 1UBQ              # required: a PDB/CIF path, or a 4-character PDB ID
    id: wild_type             # optional: names the run directory and the report label
  - system: mutant.pdb
    id: L50A
    simulation:               # optional: overrides the top-level block, this system only
      temperature_K: 320
```

`system` accepts a path to a `.pdb`/`.cif` file, or a four-character PDB
identifier fetched from RCSB. The form is detected, so there is no separate
setting for an identifier.

`id` names the run: it becomes the run's directory under `runs/` and its label
in the comparison report. Without one the systems are `s1`, `s2` and so on,
which is harder to read six months later. Two systems cannot share an `id`.

A phase block inside an entry overrides the top-level one **for that system
only**, which is how you vary a single setting across a campaign. It is checked
as a top-level block is: a misspelt setting, or a value outside what the
setting can be, is refused naming the entry.

An entry holds `system`, `id` and a block for any phase (`setup`,
`simulation`, `analysis`, `report`), and nothing else: another key, `name:` for
one, is refused, as it would otherwise be read by nothing. The run's name is
its `id`.

---

## `sweep`

A mapping of dotted `phase.setting` to a list of values. Every combination is
run.

```yaml
systems:
  - system: 1UBQ
sweep:
  simulation.temperature_K: [300, 310, 320]
  setup.ion_concentration_M: [0.15, 0.30]
```

That is six runs: systems outermost, sweep axes inner. Settings merge lowest
to highest: the top-level block, then the per-system block, then the sweep
value. A setting with two names (`pressure_bar` and `pressure_atm`,
`production_steps` and `duration_ns`, `forcefield` and `force_field`) is one
setting: the value given nearest the run replaces the others under either name.
`forcefield: auto` and `keep_heterogens: false`, the defaults every saved study
writes, replace nothing; to drop a system's heterogens where the study keeps
them, give `heterogens: drop`.

Each swept value is checked as the setting it sets is, and the sweep is
refused where a run would not read it:

- a value given twice on one axis, which would make two runs of one setting;
- an axis a system entry also sets, whose value the sweep would replace for
  every run of that system;
- an axis whose other spelling the study also gives (`pressure_atm` beside
  `pressure_bar`, `duration_ns` beside `production_steps`), of which a run
  reads only one.

For repeated runs of one setting, sweep `simulation.random_seed`.

**From the command line**, `--sweep AXIS=VALUES` gives one axis (once per
axis: `--sweep simulation.temperature_K=300,310,320`); a real campaign still
reads best in a file.

---

## `execution`

```yaml
execution:
  mode: parallel          # or sequential, the default
  workers: 2              # how many runs at once
  devices: [0, 1]         # GPU indices; one run pinned per device, round-robin
  continue_on_error: true
```

Two defaults are inferred rather than written, and both are worth knowing:

**Asking for `workers` or `devices` is asking for `parallel`.** Setting
`workers: 3` and nothing else schedules three at a time. (`workers: 3` with an
explicit `mode: sequential` still runs sequentially: the explicit setting
wins.)

**`continue_on_error` defaults to `true` for a campaign and `false` for an
umbrella study.** A campaign should carry on when one system fails, because the
others are still results. A free energy cannot be computed at all if a window
is missing, so continuing there spends hours producing runs that will be thrown
away.

Parallelism is process-based and always local to one machine. There is no
multi-node dispatch; see [Running FastMDXplora elsewhere](clusters.md).

---

## Per-analysis settings

An analysis's own settings go in a block under its name, inside
`analysis.options`:

```yaml
analysis:
  include: [hbonds, cluster, sasa]
  options:
    hbonds:
      distance_cutoff: 0.30
      angle_cutoff: 150.0
    cluster:
      methods: [kmeans, hierarchical]
      n_clusters: 8
      random_state: 7
    sasa:
      mode: average_residue
```

What each analysis accepts is in [The FastMDXplora analyses](analyses.md), and
the GUI shows it beside each analysis. A misspelled option is refused rather
than ignored.

Clustering clusters at most 5,000 frames, every k-th past them
(`cluster: {max_frames: 5000}`, `null` for every frame), and checks its
frame-by-frame matrix against this machine's memory before it makes it;
where it is refused, `cluster: {stride: 4}` clusters every fourth frame (the
refusal names the stride that fits). The whole
matrix is written only with `cluster: {save_full_matrix: true}`. See
[Conformations](analyses.md#conformations).

---

## A residue's protonation, set by hand

Setup chooses each residue's protonation from its usual pKa at `setup.ph`, and a
histidine's tautomer from its hydrogen bonds. For a residue where that is
known to be wrong (a catalytic histidine, a metal ligand, an aspartate buried
in a pocket), name it by chain and number, as the structure numbers it:

```yaml
setup:
  residue_states:
    A:57: HIP     # both nitrogens protonated, charged
    A:102: ASH    # neutral
```

| residue | states |
|---|---|
| HIS | `HID` (hydrogen on ND1), `HIE` (on NE2), `HIP` (both) |
| ASP | `ASH` (neutral), `ASP` |
| GLU | `GLH` (neutral), `GLU` |
| LYS | `LYN` (neutral), `LYS` |

A residue the structure does not hold, or a state it cannot take, stops setup
before anything is built. What was set is in `setup/setup_parameters.json`'s
notes, and said by the Agent's plan.

---

## Validation

Every Config is validated before anything reaches a GPU, whether it was
written by hand, by the GUI, by the CLI, by the API or by the
[Agent](agent.md). There is one validator and no way around it: there is no
`--skip-validation`, no `--no-validate`, and no setting that turns it off.

Validation checks, in this order: that every top-level key is known; that
`include` and `exclude` are not both given; that `systems` is present; that
`sweep` and `execution` are well formed; and then, per phase block, that every
setting is known, of the right type, one of its permitted values, and within
its bounds.

A refusal names the setting, what you gave, and (where the schema can say so
without guessing at your chemistry) what it will accept:

```
Unknown setup option 'pH' (did you mean 'ph'?). Valid options: agent, box_shape, …
setup option 'ph' should be number, got str ('high').
setup option 'ph' is 25, above the largest value it can have (14.0).
execution option 'mode' does not accept 'turbo'. Accepted values: sequential, parallel.
```

Coming from GROMACS, AMBER, NAMD or OpenMM, you can type the name you know: it
is refused, and the refusal gives the setting meant and its unit where that
differs.

| You wrote | The setting | Its unit |
|---|---|---|
| `dt`, `stepSize` | `simulation.timestep_fs` | fs, not ps: 0.002 ps is 2 |
| `nsteps` | `simulation.production_steps` | steps, or give `duration_ns` |
| `ref_t`, `temp0` | `simulation.temperature_K` | K |
| `gamma_ln`, `langevinDamping` | `simulation.friction_per_ps` | 1/ps |
| `cut`, `cutoff`, `rcoulomb`, `rvdw` | `setup.nonbonded_cutoff_nm` | nm: 9 Å is 0.9 |
| `nstxout`, `ntwx`, `dcdfreq` | `simulation.trajectory_interval_steps` | steps |

Nothing is converted for you: write the setting named, in its own unit.

`fastmdx` exits **2** on a Config error. See
[FastMDXplora refusals](refusals.md) for what each code means and how to read
one from a program.

### Numeric settings have bounds, not just types

`choices` refuses a name the software does not know; bounds refuse a value the
quantity cannot be.

```
pH 25             REFUSED   above the largest value it can have (14.0)
salt 150 M        REFUSED   pure water is about 55 M
salt 4 M          accepted  saturated NaCl is near 6
timestep 10 fs    accepted  unstable, and not impossible
```

The line is between a fact and a view. A pH of 25 is not a strict reading of
pH, it is not a pH. A 10 fs timestep is unstable for almost every system and
somebody's coarse-grained run may want it, so it has no ceiling here, and the
runner already refuses an integration that blows up, which is where a judgement
about stability belongs.

The salt ceiling is the one that would have caught somebody: writing `150` when
the field is molar and the sentence said millimolar is a thousandfold error
that parsed, ran, and produced an ordinary-looking trajectory.

### Checking a Config without running it

```bash
fastmdx explore --config study.yml --dry-run
```

Validates the syntax and every setting, prints the plan, and stops. It creates
no output directory at all.

The GUI does the same from **A config I already have → Check it**, and will
also open the file for editing without rewriting it.

---

## Two spellings, one setting

A few settings have an older name that is still accepted:

| Setting | Also accepted | Which wins if both are given |
|---|---|---|
| `simulation.setup_from` | `prepared_from` | `prepared_from` |
| `setup.ligand_name` | `ligand_resname` | `ligand_name` |
| `analysis.select_atoms` | `selection` | `selection` |
| `umbrella.centres` | `centers` | `centres` |
| `umbrella.selection_a` / `_b` | `select_atoms_a` / `_b` | `selection_a` / `_b` |

**They are resolved when the Config is read, not where it is used.** After
loading, a block given either name carries both, with the same value, so no
part of a run can disagree with another about what it says. Where both are
given with different values, the winner is the one in the third column: the
longer-established spelling in each pair. Give one, not both.

This is how compatibility is handled: there is no `version:` key in a Config,
no migration step, and no upgrade path to run. A Config written for an older
FastMDXplora either validates or names the setting that changed.

---

## Where the settings come from

There is no list of options to keep in step with the software, because the
options **are** the software's declaration. One file gives the command line its
flags, the Config file its keys, the GUI its form fields, and the Agent its
description of what it may write.

Four generated views of the same declaration:

```bash
fastmdx config -f study.yml   # every setting, with its help as a comment
fastmdx explore --help             # the same settings, as flags
fastmdx gui                        # the same settings, as a form
```

```python
from fastmdxplora.config.describe import describe_schema
print(describe_schema())          # the same settings, as prose for an AI model
```

The template is the most useful of the four when writing a Config: it carries
every key at its default with a sentence about what it does. Its phase headers
are commented out, so the file is valid as written and defaults apply until you
opt in.

```bash
fastmdx config -f study.yml --minimal     # a short starter instead
```

`config` refuses to overwrite an existing file; pass `--force-overwrite` if
you mean to.

---

## Reproducing a run

Every run writes `resolved_config.yml` into its output directory: a valid
Config that reproduces the study:

```bash
fastmdx explore --config runs/original/resolved_config.yml --output runs/repeat
```

It is the Config file you gave, **plus any command-line flags or API arguments
folded in**, with `systems` canonicalised to a list and the alias spellings
resolved. So a run started as

```bash
fastmdx explore --config study.yml --setup-ph 6.0
```

leaves a `resolved_config.yml` saying `ph: 6.0`, not the `7.0` the file said.

**It carries every setting the run used, defaults included.** That is what the
file is for: a study you can repeat from what the run left behind rather than
from what somebody remembers typing. Every phase gets a block whether or not
you touched it, and every option in that block is named: 120 settings for a
study that set two. The block is exactly the dictionary the phase was handed,
not a reconstruction of it.

**And it carries what the run decided for itself.** Plenty of settings have no
value until the run works one out: `simulation.duration_ns: 50` is not a number
of steps until a timestep says so, and `setup.forcefield: auto` is not a force
field until a registry says which. Each phase records the answers it reached,
and the resolved config writes them down:

```yaml
simulation:
  duration_ns: 50           # what you asked for
  production_steps: 25000000  # what that came to, at this timestep
  trajectory_interval_steps: 12500
  pressure_bar: 1.2159      # a 1.2 atm run, in the unit the barostat used
setup:
  forcefield: auto
  force_field: [amber14-all.xml, amber14/tip3p.xml]   # what `auto` chose
  water_model: tip3p
  nonbonded_cutoff_nm: 1.0  # the force field's own, as nothing was stated
  use_switching_function: false   # AMBER is not switched
analysis:
  include: [rmsd, rmsf, rg, cluster]   # the plan the run resolved, every name written (abridged here)
```

Both halves are saved, and they agree. Where a derived value and its source sit
together, the derived one wins on replay (`production_steps` over the
`duration_ns` it came from) so you get the same run either way. **That is only
safe because the number written is the run's own answer.** A step count that was
merely the schema default, written beside a duration you chose, would override
that duration and silently shorten the study. So only a recorded resolution is
allowed to do this; anything else stays `null`, which is what the Config reader
takes as "decide this again".

```{note}
**What `null` means, and why nothing is left open.** A setting written as `null`
is one you did not ask for: no membrane, no ligand, no mutation, no particular
chain. `null` is the value, not a question the file failed to answer.

The one setting the run derives without recording is `report.title`, which falls
back to `FastMDXplora Study: <system>`. That is a heading on the report, not a
property of the study: replay it on any version and you get the same
trajectory, the same analyses and the same numbers, under a title that may
be worded differently. It is in the first group, not a gap in the second.

The test for whether a derived value has to be written down is whether losing it
changes the science. `analysis.include` decides which analyses run;
`simulation.production_steps` decides how long. Both are recorded, above. A
title decides what the first line says.
```

The phases' own records go further than a config can, and are still worth
reading for what a study actually *did* rather than what it set out to do:
the atom count after solvation, the platform, the frames written, the
per-analysis findings: `setup/setup_parameters.json`,
`simulation/simulation_parameters.json`, `analysis/analysis_manifest.json`,
`analysis/<name>/options.json`. See
[The FastMDXplora Manifest](manifest.md).

A record can also say another value than the study ran with (`analyze -c` or
`report -c` in FastMDXplora 2.6.1 could write it so). Reading it, the terminal
warns: "The record STUDY/resolved_config.yml says ... where it ran with ...
It is carried on as it ran." The values that ran are the ones used, and
`fastmdx report --output STUDY --rerun` puts the record right.

### What "reproduces" means

Re-running `resolved_config.yml` prepares the **same** system. Setup places
the hydrogens it adds and the ions it swaps for water at random, and the
hydrogens set the solute's extent, so the box and its water follow: unseeded,
one decapeptide came out at 4,265 to 4,556 atoms in six preparations. Setup
therefore seeds those choices with `setup.random_seed`, draws a seed where none
is given, and records it, so the resolved config carries it and the
preparation repeats: the same atoms, at the same positions. A bilayer is
packed by a short simulation OpenMM runs itself, and setup seeds it from the
same stream; the seed it was packed with is recorded in `setup_parameters.json`
(`bilayer.packing_seed`), and a packing that runs away to a NaN is tried again with
the next seed, up to three times. Setup's minimisations run on one CPU thread
for this, since several threads add forces in whatever order they finish.

The dynamics repeat only with a fixed integrator seed, on the same platform:

```yaml
simulation:
  random_seed: 42
```

The seed gives the integrator's random numbers, the starting velocities and,
at constant pressure, the barostat's volume moves, which get a seed of their own
worked out from it (and from the checkpoint, for a run that starts from one)
and recorded as `resolved.barostat_seed` in
`simulation/simulation_parameters.json`. Runs with different seeds therefore
differ in their volume moves too.

The report's methods section states both seeds; an integrator seed left unset
is what makes the dynamics irreproducible. To use the prepared files themselves
rather than prepare them again, point at the finished setup:

```yaml
simulation:
  setup_from: runs/original/setup
```

---

## See also

- **[Config reference](config_reference.md)**, every setting, by phase
- **[Selections in a Config](selections.md)**: the four places a Config names atoms
- **[Studies beyond a box of water](studies.md)**: restraints, membranes, enhanced sampling
- **[Worked examples](examples.md)**: complete Configs to copy
- **[The FastMDXplora Manifest](manifest.md)**: what the run records back
