# FastMDXplora Config reference

Every setting a Config accepts, by phase, grouped the way the
[GUI](gui.md) form and `fastmdx explore --help` present them: all three read
from the same declaration, so moving between them is not learning a second
arrangement.

**This page is written by hand and the software is not.** The authoritative
list is always generated:

```bash
fastmdx config -f study.yml   # every setting, with its help, as a template
fastmdx explore --help             # every setting, as a flag
fastmdx gui                        # every setting, as a form
```

For how a Config is put together, see [The FastMDXplora Config](config.md).
For the flag spelling of any setting below, see
[The FastMDXplora CLI](cli.md).

---

## Top level: 9 settings

| Setting | Type | Default | What it does |
|---|---|---|---|
| `output` | str | `./fastmdxplora_<system>_study_<UTC timestamp>` | Where everything goes |
| `include_phase` | list | all four | Phases to run: `setup`, `simulation`, `analysis`, `report`. Written earlier as `include`, still read |
| `exclude_phase` | list | none | Phases to skip. Mutually exclusive with `include_phase`; written earlier as `exclude`, still read |
| `explain` | bool | `true` | Say why each step is happening, as it happens |
| `verbose` | bool | `false` | Stream debug logging to the terminal |
| `agent` | str | none | `assisted`, `autonomous`, `unvalidated`: see [the Agent](agent.md) |
| `agent_model` | str | none | Which AI model wrote it, as `provider/model` |
| `budget_hours` | float | none | A ceiling on GPU hours for the whole study, checked after setup; required for `agent: autonomous` |
| `decisions` | mapping | none | Why a setting has its value, by its dotted name: `why`, and optionally `source` and `alternatives`. A record; no run reads it |

`systems`, `sweep` and `execution` are also top-level; they are described in
[The FastMDXplora Config](config.md).

---

## `setup`: 48 settings

### How this phase was written

| Setting | Type | Default | What it does |
|---|---|---|---|
| `agent` | str | none | This phase's [Agent](agent.md) mode, where it differs from the study's |

### The structure

What is kept, what is repaired, and how it is protonated.

| Setting | Type | Default | What it does |
|---|---|---|---|
| `ph` | float | `7.4` | pH for hydrogen placement, which sets protonation states. Bounds 0 to 14. A protein residue's charge state comes from its residue type's model pKa (PDBFixer), not shifted by its surroundings, and a histidine's tautomer from its hydrogen bonds (set either with `residue_states`); a ligand's from PROPKA, run on the complex |
| `residue_states` | map | none | Protonation states in place of setup's own, by chain and number: `{A:57: HIP}`. HIS takes HID, HIE or HIP; ASP ASH or ASP; GLU GLH or GLU; LYS LYN or LYS |
| `model` | int | none | Which model of a file holding several (an NMR ensemble) to prepare, as the file numbers them; unset, the first. Swept, replicas that start from different structures, which a stopping rule counts as independent starts |
| `protonation_margin` | float | `1.0` | How close a ligand's pKa may come to the pH before setup stops rather than pick a charge state |
| `heterogens` | str | `auto` | `auto` decides per component; `drop` removes them all; `keep` retains them |
| `keep_heterogens` | bool | `false` | Equivalent to `heterogens: keep` |
| `keep_water` | bool | `false` | Retain crystallographic waters |
| `replace_nonstandard_residues` | bool | `true` | Substitute selenomethionine, oxidised cysteine and the like with their standard equivalents |
| `chains` | list | the declared assembly | Chains to simulate, by deposited ID, as `[A, B]`. Unset, the biological assembly the file declares, or every chain where it declares none |
| `build_missing_termini` | bool | `false` | Build unresolved residues past the ends of a chain, not only the gaps between resolved ones |
| `fixed_pdb` | str | repaired here | An already-fixed PDB to use directly, skipping PDBFixer |
| `preparation_audit` | bool | `false` | Save a record of each step of the preparation in `setup/preparation_audit.json`: the structure's SHA-256 and counts after each, and a copy within 16 MB a file and 64 MB in all. It only observes: the system prepared is the same with it and without it |
| `mutations` | list | none | Point substitutions, as `L99A` or `LEU-99-ALA` |
| `mutation_chain` | str | first chain | Which chain the mutations apply to |

A deposited entry is what the experiment produced, not what anyone means to
simulate: hence `chains`. `build_missing_termini` is off because a gap is
pinned at both ends and a terminus is not: what gets built there is a guess
with one end free.

### The ligand

| Setting | Type | Default | What it does |
|---|---|---|---|
| `ligand` | str or list | none | SDF or MOL2 file(s); a file holding several molecules is several ligands. Needs a ligand-capable force field: `auto`, the default, is `amber-openff` |
| `ligand_name` | str | `LIG` | Residue name of the ligand: the structure's own, where it holds the ligand. Several ligands take the first three letters of their files' names |
| `ligand_resname` | str | none | The same setting under the spelling the biasing blocks use. `ligand_name` wins if both |
| `ligand_forcefield` | str | per force field | OpenFF small-molecule force field, e.g. `openff-2.2.1` |
| `ligand_net_charge` | int | from the file | Formal net charge. **Checked against the file, never overriding it** |
| `ligand_pose` | str | `auto` | Where the starting coordinates come from: `auto`, `structure` or `file` |
| `check_ligand_clashes` | bool | `true` | Refuse a pose that severely overlaps the protein |
| `ligand_clash_threshold_nm` | float | `0.15` | What counts as a clash |

`ligand_pose: auto` takes the pose from the structure where it holds a residue
of that name, and from the supplied file where it does not. Where the structure
holds the residue and its atoms cannot be matched to the file's, or holds a
ligand that no supplied one is named for, it refuses rather than start the
ligand away from the site. That is usually right, and [Worked examples](examples.md#a-protein-with-a-ligand) covers the
two cases and how to pin either.

`ligand_pose` accepts any string: the three values above are the ones it acts
on.

### The membrane

| Setting | Type | Default | What it does |
|---|---|---|---|
| `membrane` | str | none | `POPC`, `POPE`, `DLPC`, `DLPE`, `DMPC`, `DOPC` or `DPPC`. The bilayer is built in the xy plane at z = 0 around the placed protein |
| `membrane_orient` | bool | `false` | Rotate the structure onto its fitted membrane normal and centre it on the fitted bilayer |
| `membrane_orientation_checked` | bool | `false` | Keep the structure's orientation; its centre along z is fitted |
| `membrane_center_z_nm` | float | fitted | The bilayer centre along z in the structure's frame, in nm. Needs `membrane_orientation_checked` |

An OPM file is recognised and keeps its own frame, with none of these set.
See [Membrane proteins](membranes.md) for how the protein is placed, what is
refused, and the barostat that is chosen for you.

### Solvent, ions and the box

| Setting | Type | Default | What it does |
|---|---|---|---|
| `water_model` | str | from the force field | e.g. `tip3p`, `tip4pew` |
| `solvent_padding_nm` | float | `2.0` | Least distance from the solute to its nearest periodic image, as OpenMM sizes the box: about 1.0 nm of water between the solute and the box's wall |
| `box_shape` | str | `dodecahedron` | `cube`, `dodecahedron` or `octahedron` |
| `neutralize` | bool | `true` | Add ions to neutralise the net solute charge |
| `ion_positive` | str | `Na+` | Counter-ion cation |
| `ion_negative` | str | `Cl-` | Counter-ion anion |
| `ion_concentration_M` | float | `0.15` | Ionic strength in molar. Bounds 0 to 20 |
| `random_seed` | int | drawn and recorded | Seeds where hydrogens and ions are placed, so the same seed prepares the same system. Unset, one is drawn and written to the resolved config |

A dodecahedron holds the same clearance around the solute in roughly 71% of a
cube's volume, so about a third of the water a cube would need is saved.

### The force field

| Setting | Type | Default | What it does |
|---|---|---|---|
| `forcefield` | str | `auto` | `auto`, `amber-fb15`, `amber-openff`, `amber14`, `charmm36` |
| `force_field` | list | none | Raw OpenMM XML file(s), in place of `forcefield`: give one or the other, or the list the name resolves to beside it (as `resolved_config.yml` records them) |
| `constraints` | str | `HBonds` | `None`, `HBonds`, `AllBonds` or `HAngles` |
| `rigid_water` | bool | `true` | Constrain water bond lengths and angles |
| `hydrogen_mass_amu` | int or float | off | Hydrogen-mass repartitioning, which allows a longer timestep: more than 1.008 and at most 4.032 amu (four times hydrogen's) |
| `temperature_K` | int or float | the run's `simulation.temperature_K` | Temperature for **initial velocity assignment**; unset, the production temperature (`simulation.temperature_K`) |

Only a ligand-capable force field accepts `setup.ligand`; `amber-openff` is the
one to reach for.

`constraints` accepts any string: the four values above are the ones OpenMM
acts on, so check the spelling.

### How forces are computed

Defaults suit a solvated protein. Changing one changes the physics.

| Setting | Type | Default | What it does |
|---|---|---|---|
| `nonbonded_method` | str | `PME` | `NoCutoff`, `CutoffNonPeriodic`, `CutoffPeriodic`, `PME`, `Ewald` |
| `nonbonded_cutoff_nm` | float | the force field's | Real-space cutoff |
| `ewald_error_tolerance` | float | `0.0005` | Ewald/PME error tolerance |
| `use_switching_function` | bool | the force field's | Apply a switching function near the cutoff |
| `switch_distance_nm` | int or float | the force field's, else 0.9 × cutoff | Where the switching function turns on |
| `dispersion_correction` | bool | the force field's | Long-range dispersion (vdW tail) correction: off for CHARMM36, otherwise as its files leave it (on for AMBER, OpenMM's default) |
| `remove_cm_motion` | bool | `true` | Add a centre-of-mass motion remover |

The cutoff and the switch are taken from the force field when you do not set
them, and what you set stands, even where it equals the force field's own. See
[How FastMDXplora works](how_it_works.md#the-nonbonded-cutoff-comes-from-the-force-field).

---

## `simulation`: 45 settings

### How this phase was written

| Setting | Type | Default | What it does |
|---|---|---|---|
| `agent` | str | none | This phase's [Agent](agent.md) mode |

### How long it runs

Production length, and the equilibration before it. **Equilibration is
independent of production length**: a 500 ns production run gets the same
1.5 ns of equilibration as a 2 ns one unless you say otherwise. Each default
is a time, so the number of steps follows the timestep: at 4 fs, 1.5 ns is
375,000 steps, where it is 750,000 at 2 fs.

| Setting | Type | Default | What it does |
|---|---|---|---|
| `duration_ns` | int or float | 2 ns | Production length; 0 equilibrates and stops, and is refused beside analyses named in `analysis.include`, which would have no frames to read (unless a trajectory is given for them) |
| `nvt_duration_ns` | int or float | 500 ps | NVT equilibration |
| `npt_duration_ns` | int or float | 1 ns | NPT equilibration |
| `production_steps` | int | what 2 ns is at the timestep | In place of `duration_ns`; both are refused unless they say the same length |
| `nvt_steps` | int | what 500 ps is at the timestep | In place of `nvt_duration_ns`; both are refused unless they say the same length |
| `npt_steps` | int | what 1 ns is at the timestep | In place of `npt_duration_ns`; both are refused unless they say the same length |
| `ensemble` | str | from `npt_steps` | `npt` or `nvt` production. Set `nvt` to equilibrate at constant pressure and then produce at constant volume, in the box NPT equilibration ended with (its last box, not its mean) |
| `stop_when` | map | none | Run until what the study is for is known, rather than for a fixed length. See below |

`stop_when` states the quantities the study is for, how well each must be determined,
and a ceiling; `duration_ns` is then the first piece:

```yaml
sweep:
  simulation.random_seed: [1, 2, 3]
simulation:
  duration_ns: 5
  stop_when:
    measures:
      - {analysis: rmsd, standard_error: 0.01}   # in the analysis's own unit
      - {analysis: sasa, relative_error: 0.05}   # a fraction of its mean
    max_duration_ns: 50                          # the most any run may reach
    independent_starts: required                 # the default
```

By default the runs must be replicas and must agree with each other. The rule is
the study's: it is written once, in the study's own `simulation` block, and every
run must run the analysis phase and the analyses it judges. See
[Running until it is determined](production.md#running-until-it-is-determined).

### Where it starts

| Setting | Type | Default | What it does |
|---|---|---|---|
| `setup_from` | str | none | A finished study or setup directory to simulate from instead of running setup again |
| `prepared_from` | str | none | The earlier name for `setup_from`, still accepted |
| `resume_from` | str | none | A checkpoint this run continues from, or a study directory to extend in place |
| `extra_ns` | float | none | With `resume_from` naming a study: production to add to what it has |
| `resume_unsealed` | bool | `false` | Accept a checkpoint with no seal beside it |
| `minimize` | bool | `true` | Run energy minimisation before equilibration |
| `minimize_tolerance_kjmol_per_nm` | int or float | `10.0` | Minimisation force tolerance |
| `minimize_max_iterations` | int | `0` | `0` means until convergence |

`setup_from` accepts the study directory (`runs/reference`) and finds the
`setup/` inside, or, for a study itself made with `setup_from`, the prepared
system that study simulated. **Naming one turns preparation off**, because a second
preparation is the same system only with the same settings and
`setup.random_seed`: otherwise it is a second set of atoms, and anything taken
from the named one then belongs to a different molecule.

`resume_from` is only valid for the exact system, platform and precision the
checkpoint was written from; loading refuses rather than proceeding on a
mismatch. Metadynamics and steered runs cannot be split at all: see
[Long runs and segments](production.md#long-runs-and-segments).

Every checkpoint FastMDXplora writes has a sidecar beside it,
`checkpoint.chk.json`: the stage that wrote it, the step, the ensemble, the
temperature, the timestep, the study, and the state's time at the step
(`time_ps`, production's own clock). A study extended in place writes its
next piece's checkpoints every `checkpoint_interval_steps` where the
extension's config sets it beside `extra_ns`, else at the study's interval;
`fastmdx resume` carries a stopped piece on at the interval it asked for. A run resuming from a production
checkpoint must continue it: `minimize: false`, `nvt_steps: 0`,
`npt_steps: 0`, the same timestep, and `ensemble` stated where production
ran at constant pressure (unstated with no NPT stage, it is constant
volume, and that is refused). A plan that would minimise or
equilibrate the checkpoint again is refused, with the reason: it throws the
velocities away and makes the continuation a new run from a snapshot rather
than the same trajectory. A checkpoint with no sidecar, made by hand or
before the sidecar existed, loads as it always did, with a warning.
Checkpoints are written during production only; a run stopped in
equilibration has none to resume from. The Agent's *continue* writes all of
this for you: see [Continuing a study that stopped](agent.md#continuing-a-study-that-stopped).

### Conditions

| Setting | Type | Default | What it does |
|---|---|---|---|
| `temperature_K` | int or float | `300.0` | Production temperature |
| `pressure_bar` | int or float | `1.0` | Monte Carlo barostat pressure (OpenMM-native) |
| `pressure_atm` | int or float | none | The same in atm. Give one: two that differ are refused |
| `friction_per_ps` | int or float | `1.0` | Langevin thermostat friction, above 0: at 0 there is no thermostat, and it is refused |
| `barostat_frequency` | int | `25` | Volume-move attempt interval in steps |

### The integrator

| Setting | Type | Default | What it does |
|---|---|---|---|
| `integrator` | str | `langevin_middle` | `langevin_middle`, `langevin`, `brownian`, `variable_langevin`. `brownian` needs a friction of about 100 per ps at 2 fs and 300 K. `verlet` and `variable_verlet` (no thermostat) are not offered; an older record naming one reads |
| `timestep_fs` | int or float | `2.0` | Integrator timestep |
| `integrator_error_tolerance` | float | `0.001` | The variable-timestep integrator (`variable_langevin`) only |
| `random_seed` | int | a different seed each run | Integrator seed. Fixes the dynamics, not the solvation |

### Enhanced sampling

Each is a **block of settings**, not a value. Each flag takes the block as a
YAML mapping (`--simulate-umbrella '{collective_variable: distance, ...}'`,
and `--umbrella` on `simulate`); a Config is the readable place for one.

| Setting | Type | What it does |
|---|---|---|
| `umbrella` | mapping | A free energy along a coordinate, from equilibrium sampling at a series of positions |
| `steered` | mapping | Pull along a coordinate at constant velocity and record the work |
| `metadynamics` | mapping | Fill the free energy landscape along a named coordinate |
| `plumed` | mapping | `enabled` and `script`: raw PLUMED input, as text or a path |

`plumed` is reached by a path instead: `--simulate-plumed-script PATH` on
`explore`, or `--plumed-script PATH` on `simulate`, sets
`plumed: {enabled: true, script: …}`.

Every key each block takes, with its units and what it must be, is in
[What each biased block takes](studies.md#what-each-biased-block-takes). A
name the block does not have, and a value nothing can use, are both refused
when the config file is read.

### Restraints

| Setting | Type | Default | What it does |
|---|---|---|---|
| `restrain` | str or list | none | What to hold still during equilibration. A selection, or a list of restraint blocks. Each selection is parsed with MDTraj before a run |
| `restraint_release` | list | `[1000, 500, 100, 0]` | Force constants stepped through during equilibration, in kJ/mol/nm² |
| `restrain_production` | bool | `false` | Keep restraints on during production |

`restrain_production` is off because a biased production run samples the bias:
RMSF, clustering and dimensionality reduction would describe the restraint as
much as the system. Turning it on logs what it costs and records it with the
results.

### Where it runs

| Setting | Type | Default | What it does |
|---|---|---|---|
| `platform` | str | `auto` | `auto`, `CUDA`, `OpenCL`, `CPU`, `HIP` |
| `precision` | str | `mixed` | `single`, `mixed`, `double` |
| `device_index` | str | none | GPU index on a multi-GPU machine, e.g. `"0"` or `"0,1"` |

`auto` takes the fastest available and says which it chose. Ask for a platform
by name when you are checking whether the hardware is reachable at all: an
explicit request fails loudly where `auto` falls back.

### What gets written

| Setting | Type | Default | What it does |
|---|---|---|---|
| `trajectory_interval_steps` | int | adaptive, ≈2000 frames | DCD reporter interval |
| `state_interval_steps` | int | `1000` | Energy/state reporter interval |
| `checkpoint_interval_steps` | int | `10000` | Binary checkpoint interval. `0` disables |
| `save_selection` | str | `not water` | Which atoms go into the trajectory |

Water is nine tenths of a solvated system and nine tenths of the file: a 20 ns
run of a small protein is about 740 MB with it and under 80 without. What is
saved comes with `trajectory_topology.pdb` beside it, and the whole system
stays in `setup/`.

Set `save_selection: all` where the solvent is the subject (`water_sites`,
`rdf` and `coordination_number` need it) and for any run whose frames will
seed another study, because a seed is a complete set of positions and a subset
cannot become one.

### Watching it run

Nothing leaves the machine: these are files in the run directory that the
[GUI](gui.md) reads.

| Setting | Type | Default | What it does |
|---|---|---|---|
| `live_telemetry` | bool | `true` | Write `live_status.json`, `live_metrics.csv`, `live_events.log` and live-frame PDBs |
| `telemetry_interval` | int | `1000` | Minimum step interval between telemetry updates |
| `dashboard_ligand_resname` | str | auto-detected | Which residue the viewer treats as the ligand |
| `dashboard_binding_pocket_cutoff_A` | float | `5.0` | How near counts as the pocket |
| `dashboard_max_playback_frames` | int | `2000` | Most frames of the trajectory the viewer is sent (fewer for a system over 5,000 atoms) |

---

## `analysis`: 16 settings

### How this phase was written

| Setting | Type | Default | What it does |
|---|---|---|---|
| `agent` | str | none | This phase's [Agent](agent.md) mode |

### What to analyse

| Setting | Type | Default | What it does |
|---|---|---|---|
| `include` | list | the default plan | Only these analyses |
| `exclude` | list | none | Everything but these. Mutually exclusive with `include`. A system's own `include` or `exclude` replaces the study's, whichever of the two the study gives |
| `options` | mapping | none | Per-analysis settings, keyed by analysis name |

The 31 names `include` and `exclude` accept:

```
rmsd  rmsf  rg  hbonds  ss  sasa  dihedrals  qvalue  cluster  dimred
water_sites  ligand_rmsd  ligand_rmsf  pl_contacts  pl_hbonds  pl_interactions
order_parameters  bfactor_comparison  thermodynamics  rdf  coordination_number
end_to_end  moments_of_inertia  pair_distance  pmf  metad_surface  steered_work
area_per_lipid  bilayer_thickness  lipid_order  image_check
```

Several do not run by default and are gated on what the run contains: a
ligand, water, a periodic box, a bilayer, a biased run. Naming one in `include` runs it
anyway. [The FastMDXplora analyses](analyses.md) has what each computes and
what gates it.

### What to analyse it on

| Setting | Type | Default | What it does |
|---|---|---|---|
| `trajectory` | str | `simulation/production.dcd` | The trajectory to analyse |
| `topology` | str | `simulation/trajectory_topology.pdb`, else `simulation/topology.pdb` | The topology that matches it |
| `saving_interval_ps` | float | from the run's record | For a `trajectory` of your own in a format that does not give it (DCD): simulated time between two of its frames, in ps, counted before `stride`. Without it, figures are plotted against frame number |
| `ligand_resname` | str | the ligand that setup placed | Residue name of the ligand in a `trajectory` of your own, for the analyses of a ligand and for `scope`. Several are given apart by spaces |
| `select_atoms` | str | none | Which atoms. Overrides `scope` |
| `selection` | str | none | The earlier name for `select_atoms`. `selection` wins if both |
| `scope` | str | `solute` | `solute`, `protein`, `ligand`, `all` |

`scope` is shorthand that resolves to a real selection: see
[Selections in a Config](selections.md#what-an-analysis-reads).

### Which frames

| Setting | Type | Default | What it does |
|---|---|---|---|
| `first` | int | `0` | First frame, counted from 0 among those `stride` leaves |
| `last` | int | end | Last frame, exclusive, counted the same way |
| `stride` | int | `1` | Take every *n*th frame |

These choose the frames every analysis reads. `stride` is applied first: with
`stride: 2`, `first: 10` begins at the 21st frame written. Clustering then clusters at
most 5,000 of them, every k-th frame past that, k the least stride that leaves
at most 5,000, the stride recorded with its populations; it is set under
`options`, as `cluster: {max_frames: 5000}` (`null` for every frame) or
`cluster: {stride: k}`. See [Conformations](analyses.md#conformations).

### What the figures look like

| Setting | Type | Default | What it does |
|---|---|---|---|
| `figure_colours` | str | `colour` | `colour`, `greyscale` or `both` |
| `figure_width` | str | `page` | `page` (6.5 in), `single_column` (89 mm) or `double_column` (183 mm) |

`both` writes `<name>_greyscale.png` beside each figure. American spellings of
the values are accepted. `figure_width` plots every figure at the width it will
be printed at, with its type sized for it: 7 to 8 pt at one column, where a
page-width figure scaled down would take its 9 pt ticks to about 5 pt.

---

## `report`: 11 settings

### How this phase was written

| Setting | Type | Default | What it does |
|---|---|---|---|
| `agent` | str | none | This phase's [Agent](agent.md) mode |

### What it says

| Setting | Type | Default | What it does |
|---|---|---|---|
| `title` | str | from the system name | The study's title |
| `author` | str | none | Who it is by |
| `include_methods` | bool | `true` | The methods paragraph |
| `include_reproducibility` | bool | `true` | The reproducibility section |
| `region_highlights` | list | none | Residue ranges to shade on the RMSF trace and colour on the structure |
| `comparison` | bool | `true` | The cross-run comparison, for a study of more than one run |

`region_highlights` entries take `label`, `start`, `end` and an optional
`color`: see
[How FastMDXplora works](how_it_works.md#highlighting-regions-you-care-about).

### What comes out

| Setting | Type | Default | What it does |
|---|---|---|---|
| `document` | bool | `true` | `report.md` |
| `pdf` | bool | `true` | `report.pdf`, from `report.md`. Needs WeasyPrint |
| `slides` | bool | `true` | `slides.pptx`, with `slides_outline.md` as a fallback |
| `bundle` | bool | `true` | `project_bundle.zip` |

`dashboard.html` is written whichever of these are off: it has no setting.

---

## `execution`: 4 settings

| Setting | Type | Default | What it does |
|---|---|---|---|
| `mode` | str | `sequential` | `sequential` or `parallel` |
| `workers` | int | one per device, else CPU count capped at the run count | How many runs at once |
| `devices` | list | none | GPU indices; runs are pinned round-robin |
| `continue_on_error` | bool | `true` (`false` for umbrella) | Carry on when one run fails |

Setting `workers` or `devices` implies `mode: parallel`: see
[The FastMDXplora Config](config.md#execution).
