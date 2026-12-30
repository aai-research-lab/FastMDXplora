# FastMDXplora refusals

FastMDXplora refuses a great deal, on purpose. A structure that does not
determine what should be simulated, a ligand whose protonation at the study's
pH is not resolved, a trajectory with too few independent samples to support
the claim being asked of it, each of these stops the run and says why, rather
than producing a number that looks like the others.

**Every refusal carries two things: a sentence for a person, and an identifier
for a program.**

On the command line you see the sentence, without a traceback:

```
fastmdx: Unknown setup option 'pH' (did you mean 'ph'?). Valid options: agent, box_shape, …
```

In a program you get both:

```python
from fastmdxplora.config import validate_config, ConfigError
from fastmdxplora import refusal_of

try:
    validate_config({"setup": {"box_shape": "dodecahedran"}})
except ConfigError as exc:
    refusal = refusal_of(exc)

refusal.code        # 'config.option.not_permitted'
refusal.kind        # 'structural'
refusal.permitted   # ('cube', 'dodecahedron', 'octahedron')
refusal.details     # {'option': 'box_shape', 'given': 'dodecahedran',
                    #  'suggestion': 'dodecahedron', …}
str(exc)            # the sentence, unchanged
```

`refusal_of` is **total**. Anything you hand it comes back as a `Refusal`: an
exception from a dependency, or from a raise site that has not been classified
yet, arrives as `unclassified` carrying its own message. So code written
against refusals works today and gains resolution over time rather than
breaking.

---

## Reading a code

Identifiers are dotted, lowercase and hierarchical: `<phase>.<family>.<what>`.
Match one exactly, or match a family:

```python
if refusal.matches("setup.chemistry"):
    ...          # any chemistry refusal from the setup phase
if refusal.matches("setup"):
    ...          # anything the setup phase refused
```

`matches` respects path segments, so `config.opt` does not match
`config.option.unknown`.

```python
from fastmdxplora.refusals import CODES, codes_under

for code in codes_under("analysis.sampling"):
    print(code.id, "--", code.summary)
```

---

## The four kinds

The kind decides **who can fix it**, which is usually the only thing to branch
on.

| Kind | Means | Remedy |
|---|---|---|
| `structural` | The Config says something the schema does not permit, or omits something it requires | Correct the Config and retry |
| `semantic` | The study is well-formed and the system does not determine what to simulate | A decision about the science |
| `environmental` | A backend is missing, or a service did not answer | The machine, not the study |
| `insufficient` | The study is sound and there is not enough data to answer it | More sampling |

`insufficient` is separated from `semantic` because it is the only one of the
four that **more computing can fix**. A caller that can extend a run should be
able to recognise that without reading prose.

`retryable` is true only where the identical study may succeed unchanged: a
service that did not answer may answer next time, and a run stopped by a
signal is carried on by `fastmdx resume`. A missing package is not retryable:
something has to be installed first, which is a change.

---

## What the software will tell you

This is the rule the design turns on:

> **The validator may say what the schema permits. It may never say what the
> chemistry requires.**

A refusal because `box_shape` was misspelled can safely be answered with the
list of shapes. The schema holds that set, it is complete, and there is no
judgement in it. A refusal because a ligand's pKa sits inside the pH margin
cannot be answered at all: the software does not know the answer, and a
suggestion would be a guess wearing the package's authority.

Each code declares which it is:

| Disclosure | The software will give you |
|---|---|
| `permitted_values` | The complete legal set |
| `field_only` | The name of the offending or missing setting, not a value for it |
| `action` | An exact remedy that is not a scientific judgement: an install command, a path |
| `nothing` | Nothing. The software does not know |

The gate is enforced by the registry rather than by the raise site.
`refusal.permitted` returns `None` for any code whose disclosure is not
`permitted_values`, **even if the raise site passed a set**. A raise site cannot
widen a disclosure by accident.

This is also why the [Agent](agent.md) is not handed the fix for a semantic
refusal: what it is told is exactly what you are told.

---

## Refusals in the Manifest

An errored phase records its refusal in `manifest.json` beside the message, so
a reader opening the run afterwards sees what an in-process caller saw:

```json
{
  "name": "setup",
  "status": "error",
  "message": "LIG carries groups whose protonation depends on pH …",
  "refusal": {
    "code": "setup.chemistry.protonation_undetermined",
    "kind": "semantic",
    "disclosure": "nothing",
    "retryable": false,
    "details": {"resname": "LIG", "ph": 7.4, "margin": 1.0}
  }
}
```

The classification travels with the record. A reader a year from now does not
need this version of this module to know that a refusal was environmental and
worth retrying. See [The FastMDXplora Manifest](manifest.md).

```python
runs[0].phase("setup").refusal["code"]
```

---

## Not enough data is a refusal too

The `analysis.sampling.*` family is the one this software is most distinctive
for. A mean over a trajectory is not determined until two things are known
about it: whether the system had stopped changing by the time averaging
started, and how many independent observations the average rests on.

```python
from fastmdxplora.statistics import summarise, sampling_shortfall
from fastmdxplora import refusal_of

equilibrated, why = summarise(rmsd_series)
if why is not None:
    refusal_of(why).code
    # 'analysis.sampling.correlation_unresolved'
```

`why` is still a plain string and prints as it always did: it is a `str`
subclass carrying the code alongside.

The companion question is how much further the run would have to go:

```python
print(sampling_shortfall(rmsd_series, target_independent=10, frame_interval_ns=0.01))
# 8.7 independent samples of the 10 needed. At one every 54 frames,
# that is 72 further frames, about 720 ps more.
```

Both numbers come from the same statistical inefficiency the refusal used,
estimated from **this** series rather than assumed, so the answer is for this
system rather than for a typical one. Two systems with the same trajectory
length can need very different amounts of further sampling for the same claim,
and the difference is not visible in the length.

Where the frames in hand are too few to resolve the correlation time, the
shortfall is a **lower bound**. It is a planning figure: run at least that much
and analyse again.

See [Reading the results](results.md#how-a-number-tells-you-what-it-is-worth).

---

## What would fix it, and what it costs

A study that stops says why. It also says what would fix it, the command
that runs the fix, and how long that takes at the speed the study itself
ran. The console prints this under **What would fix it** when a study or
`fastmdx resume` stops, the Agent answers from it, and a program reads it:

```python
from fastmdxplora.remedies import remedies_of

for remedy in remedies_of("runs/umbrella"):
    print(remedy.as_text())
# (paths shortened)
# windows 1 and 3: 2 of 4 windows recorded fewer than 200 values after
# equilibration was discarded. Fix: Run them again with 4 ns of production
# each, which should record the 200 values a histogram needs, keeping every
# other window. Run: `fastmdx explore -c study.yml --output runs/umbrella
# --simulate-duration-ns 4 --rerun-window 1 3`. Costs 8 ns of production and
# 400 ps of equilibration across 2 runs; at this study's own speed on CUDA,
# about 7 h one after another.
```

| What stopped it | The fix | The price |
|---|---|---|
| A run stopped by a signal, or runs never started | `fastmdx resume STUDY`, one command for the whole study | What remains of each run's production; a run that never reached production is counted from the top |
| A run that ended without recording its end (its machine restarted, or a scheduler ended it) | `fastmdx resume STUDY`, which the GUI runs only where the run's process was seen to be gone; after a day of silence with no process here to ask, look where it runs first | What remains of its production |
| Umbrella windows that recorded too few values | Those windows again, longer, with `--rerun-window` and the length that gives the thinnest the values it needs | That production for each window named |
| Windows that ran with settings the config no longer gives | Those windows again with `--rerun-window`, or the settings restored | The windows named, or nothing |
| Gaps between windows | A new study with the windows these windows' sampling implies, as a config | Every window of it |
| A window that failed | Its own fix, then it and every window it kept from starting, with `--rerun-window` | Those windows |
| A withheld mean | The study extended in place by what the analyses asked for | That production |
| Any other refusal | What its disclosure allows, below | The study again from the top |

What the fix may say is bounded by the registry, exactly as the refusal is.
A `permitted_values` refusal gives the setting and its values. A
`field_only` one names the setting and leaves the value to you. An `action`
one gives the step, such as the install command. A `nothing` one says the
choice is yours and names where a choice of that kind is recorded
(`setup.ligand`, `setup.ph` or `setup.heterogens` for a ligand's
protonation), and never what it should be.

The price is production and equilibration in nanoseconds, and the wall time
at the speed recorded in the study's own `cost.json`, or in another run of
the same study where the one that stopped recorded no speed. That speed
includes minimisation and equilibration, so the time errs long. Where no
speed was ever recorded, no time is given.

---

## Stability

The identifiers are a **public interface**, versioned with the package.

- Adding a code is a minor change.
- Renaming one goes through `fastmdxplora.refusals.SUPERSEDED`, which
  `resolve()` reads, so a caller written against an old identifier keeps
  working.
- Changing what an existing code *means* is not a minor change and will not be
  done by surprise.

---

## Driving FastMDXplora from a program

Two facts make an automated caller workable, and they are the same two the
[Agent](agent.md) is built on.

**Structural refusals are cheap and complete.** Validation runs before anything
reaches a GPU, so a propose-validate-repair loop costs nothing but time, and
`permitted` plus `suggestion` is usually enough to repair in one pass.

**Semantic refusals are not negotiable by retrying.** A caller that keeps
mutating fields until something validates will eventually produce a Config that
passes and is scientifically wrong, which is the failure this whole mechanism
exists to prevent. Cap the repair attempts, and treat exhausting the cap as a
refusal rather than falling through to whatever last validated.

```python
from fastmdxplora import refusal_of
from fastmdxplora.refusals import StudyError

try:
    runs = study.explore()
except StudyError as exc:
    r = refusal_of(exc)
    if r.kind == "structural" and r.permitted:
        ...          # answerable by reading the Config
    elif r.retryable:
        ...          # a service did not answer, or the run was stopped; try again
    else:
        raise        # a decision, or the machine
```

If you are **adding** a refusal to FastMDXplora rather than handling one, see
[Developing FastMDXplora](developers.md#raising-a-refusal).

---

## Common refusals

A few you are likely to meet, and what each means.

| Code | What to do |
|---|---|
| `config.option.unknown` | A setting name the schema does not have. The message names the nearest match, or the setting a name from another MD program means, with its unit, in the message and the fix (`dt`, `deltaT` or `stepSize` is `simulation.timestep_fs`, in fs; `frictionCoeff` or `gamma_ln` is `friction_per_ps`; `T`, `temp0` or `ref_t` is the thermostat's `simulation.temperature_K`, also when given under `setup` or as a sweep's axis, where `setup.temperature_K` is only the temperature the starting velocities are drawn at; `nsteps`, `nstlim`, `numsteps`, `total_steps` or another plain count of a run's steps is the production run's `production_steps`, not an equilibration's; `production_ns` or `nvt_time` is that stage's `*_duration_ns`; GROMACS, AMBER and NAMD output intervals (`nstxout`, `nstenergy`, `ntwx`, `dcdfreq`, `restartfreq`) are the trajectory, log or checkpoint interval; a setting of the other block is offered where it is set). For a setup or simulation setting, the nearest name is offered only where it measures the same thing in the same unit and is about the same thing; otherwise nothing is offered |
| `config.option.not_permitted` | A value outside a setting's choices. The full legal set is in the message, with the one a misspelling or another name means (`ntp` is `npt`); a value that is another thing (`nve`, `POPG`) is offered none |
| `config.option.out_of_range` | A number the quantity cannot be: a pH of 25, salt at 150 M |
| `config.option.conflicting` | Two settings that cannot both be given: `include_phase` with `exclude_phase`, `forcefield` with `force_field`, `include` with an `include_phase` that says otherwise, a system's own value of a setting the study sweeps, a trajectory interval longer than production, `last` at or before `first`, two systems with one `id` |
| `config.option.missing_companion` | A setting that needs another one. Most often: no `systems:` list |
| `config.option.inapplicable` | A setting given where it means nothing. In `fastmdx-defaults.yml`, a setting of one study: a folder's defaults say how studies are run, never what is simulated or which study's files are read, so the study one continues or is prepared from (`resume_from`, `resume_unsealed`, `extra_ns`, `setup_from`, `prepared_from`), the files it analyses and the time between their frames (`analysis.trajectory`, `analysis.topology`, `saving_interval_ps`), its structure, ligand, mutations, chains and model (`setup.fixed_pdb`, `ligand`, `mutations`, `chains`, `model`), where its starting coordinates come from (`setup.ligand_pose`) and every setting that names one structure's parts (`setup.ligand_net_charge`, `ligand_name`, `ligand_resname`, `residue_states`, `mutation_chain`, `membrane_center_z_nm`, `membrane_orientation_checked`, `simulation.dashboard_ligand_resname`, `report.region_highlights`, a `restrain` block of kind distance, angle or torsion, and the biasing blocks `umbrella`, `steered`, `metadynamics` and `plumed`, which bias one study's system along variables chosen for it), one study's title (`report.title`) and the analyses' options of one structure (`analysis.options` with `pair_distance.selection_a`, `pair_distance.selection_b`, any analysis's `ligand_resname`, `pl_interactions.ligand_net_charge`, `pl_interactions.ligand_chemistry`, `order_parameters.reference`, `order_parameters.reference_exclude`, `bfactor_comparison.structure` or `thermodynamics.state_csv`) go in that study's config |
| `batch.manifest.invalid` | A batch manifest that does not hold a JSON object |
| `batch.sweep.invalid` | A sweep that does not describe a set of runs, such as an axis giving one value twice. The message names the axis |
| `simulation.run.engine_failed` | A step stopped on an error that is not an unstable state, such as a reporter's setting. The error is quoted as OpenMM or Python gave it |
| `setup.structure.undetermined` | The structure does not determine what to simulate. The message names each component and what must be decided |
| `setup.ligand.chemistry_needed` | A local structure holds a ligand, and its chemistry can be looked up only for a PDB identifier. The message gives the files to fetch and the command that takes them, with the residue name. Check the file's protonation |
| `setup.ligand.place_unsaid` | A supplied ligand is named for no residue of the structure, which holds a ligand none is named for. Give it that residue's name (`setup.ligand_name`), or say that its file's coordinates are meant (`setup.ligand_pose: file`) |
| `setup.chemistry.protonation_undetermined` | A ligand's pKa sits inside the pH margin. A decision about the science |
| `setup.ligand.atoms_unmatched` | The structure's residue is not the ligand file's molecule: its heavy atoms do not match the file's by element and bond (however far its bond lengths lie from the file's, which are recorded, not refused). The atoms of each that did not match are named; supply the file of the molecule the structure holds, or `ligand_pose: file` where the file's pose is meant. Also where its bond lengths and carbons' shapes show another molecule ("Its C3-O4 is 1.23 A, a C=O, where the file has C-OH, and its C3 is flat"; a C=C moved: "the double bond lies elsewhere"): check the deposit's geometry and validation report; the message says how to go on |
| `setup.ligand.stereo_mismatch` | The structure holds another stereoisomer of the file's molecule (an enantiomer, a diastereomer, the other of E and Z) in every match its bond lengths allow. The stereocentres and double bonds that differ are named by the structure's atoms, and whether bond lengths took part, with the lengths that did; supply the file of the structure's isomer, or check the deposit, which may carry a chirality error at a named centre. Also where the structure holds a stated centre with no hydrogen or terminal neighbour to lay on the file's side, or a stated double bond, within noise on the other side: placed as deposited, the ligand relaxes to the other isomer |
| `setup.ligand.hydrogens_overlap` | A hydrogen from the ligand file, built on the structure's pose from internal coordinates (the file's X-H length and H-X-Y angles, its rotor turned to its clearest torsion, a planar one only flipped within its plane), still comes within 1.0 Å of an atom three or more bonds away. The atoms are named; supply a file with hydrogens placed on the structure's pose. Bond lengths and angles are recorded, never refused |
| `environment.path.exists` | The output directory already holds results: `--force-overwrite` if you mean to, or another output. Sending to a machine, `--force-overwrite` is itself refused while the job of that name is still waiting or running (here, on another machine, or in a cluster's queue), or while a process works in its folder: wait for it or cancel it, or give another `--output`. See [Remote machines](remote.md#sending-a-study) |
| `environment.demo.absent` | The demo study has not been published for this release, or the folder named holds none |
| `environment.demo.unverified` | What was fetched as the demo study does not hash to the SHA-256 this release records, or is not a demo study; nothing is saved |
| `environment.share.not_finished` | A study asked to be shared is running or stopped short, a run of it did not finish, its prepared system is not found or is another one now, a file of it is a link or cannot be read, something a reader needs is missing (an author, a topology, its resolved Config), it carries another study's share record (a `shared_to.json` copied from another study), or it is being shared already. A study of several runs is shared whole. See [Sharing a study](sharing.md) |
| `environment.share.unscrubbed` | A packed text file still names the study's folder, a home folder or the computer after they were replaced; nothing is written |
| `environment.share.not_a_study` | What was given to open is not a shared FastMDXplora study, or is of a profile version this release does not read |
| `environment.share.unsafe` | A shared study's archive names a path outside itself, a link or a device, or unpacks to more than the limit; nothing is opened |
| `environment.share.too_large` | A shared study's archive is over the download limit; `--open-most-gb` allows more |
| `environment.share.unwritable` | A folder a shared study is written to (`--share`, its `shared_to.json`) or opened into (`--open-into`) cannot be written: no permission, or a disk mounted read-only. The folder (for `shared_to.json`, the file) is named; nothing is written or opened there |
| `environment.share.unverified` | A file of a shared study is missing, not listed, or not the size or SHA-256 its packing list gives, or the archive is not the one Zenodo recorded; nothing is opened |
| `setup.system.mass_not_positive` | The system built gives an atom a mass at or below zero, as a repartitioned hydrogen mass too large for its heavy atom does. The atoms are named; `setup.hydrogen_mass_amu` of 4.032 or less |
| `setup.membrane.no_belt` | A bilayer was asked for and the structure does not look like a membrane protein: no slab buries enough apolar surface. Check `chains`, or give an OPM file |
| `setup.membrane.orientation_unchecked` | A bilayer was asked for and the structure lies at an angle to z. The tilt is stated; `membrane_orient: true` rotates it |
| `setup.membrane.packing_failed` | OpenMM's packing of the bilayer ran away to a NaN in each of three packings, each from its own seed. The seeds are stated; another `setup.random_seed` packs from other random numbers, and a structure not oriented across the slab fails every time |
| `setup.prepared.mismatch` | An umbrella study's shared prepared system was built from another structure or other setup settings. The settings are named; `--force-overwrite` prepares it again |
| `setup.prepared.unverifiable` | A shared prepared system records neither what it was prepared from nor its setup, so it cannot be checked. `--force-overwrite` prepares it again |
| `environment.path.not_found` | A named file is not where the run was started from |
| `environment.path.not_saved` | A record of the study could not be saved: its writer failed, as MDTraj's does on a full disk. The record named is left as it was; make room and ask again |
| `analysis.memory.matrix_too_large` | Clustering's frame-by-frame RMSD matrix, or MDS's in `dimred`, and the copies made of it, would not fit in the memory this process can take: the least of the machine's available memory, its control group's limit less its usage (a SLURM job's, a container's) and its `ulimit -v` or data limit less what it holds (three quarters of it is planned on; under `ulimit -v`, all of the address space left once the libraries are mapped, with what a run maps past them, and each `dimred` method planned on its own, the others still run where one is refused). The frames, the bytes needed and available, and the stride that fits are named: set `stride: k` under `analysis.options.cluster` to cluster every k-th frame, never under the stride `max_frames` chose (for MDS, `analysis: {stride: k}`, or PCA, which makes no matrix). Where the room is under the least a clustering takes, no stride is named. The other analyses still run on every frame |
| `environment.service.unreachable` | An external service did not answer: RCSB, Zenodo, the AI model's provider and others. Where RCSB could not be reached, the message carries the `curl` to run elsewhere; an entry RCSB holds in neither format does not |
| `environment.model.unknown` | The AI model's provider has no AI model of the name chosen for this key: it may have been retired or renamed, or, on a server of one's own, not be loaded. Choose another in the Agent's settings or with `fastmdx agent model` |
| `environment.credentials.refused` | The AI model's provider refused the key: not one it accepts, or one without access to the AI model chosen; or it does not answer from this country, which another key does not change. Give another key, or choose another AI model, in the Agent's settings or with `fastmdx agent model` |
| `environment.credentials.no_credit` | The account the AI model's key belongs to has no credit left, or has reached a spending limit. Asking again does not help, so it is asked once. Add credit or raise the limit with the provider, or give another key or choose another AI model, in the Agent's settings or with `fastmdx agent model` |
| `environment.credentials.malformed` | What was given as a key or token is more than one, or cannot be sent: a line break or a space inside it, quotes around it, "Bearer" or a variable's name before it. The refusal says which and never shows it, and nothing is saved. Give only the key itself, whole and on one line |
| `environment.model.address` | The AI server's address cannot be used: it does not start with `http://` or `https://`, or holds a name and password, a space, or a `?` or `#`: it is not shown, and nothing is saved. Or, when asked, its server sends requests on to another, where the key is not sent. An address looks like `http://localhost:11434/v1` |
| `environment.service.busy` | The GUI was preparing other exact frames and this one waited too long. Retryable: open it again |
| `environment.service.machine_unreachable` | `ssh` could not reach a machine. The message quotes `ssh`'s own reason; try `ssh <name>` in the same terminal |
| `remote.machine.unknown` | A machine that has not been inspected here. `fastmdx remote --machine <name>` first |
| `remote.machine.not_ready` | Nothing on the machine holds this computer's code with its backends loading. `fastmdx remote --machine <name>` says why |
| `remote.machine.no_room` | The study needs more GPU memory than the workstation's GPU has free now, or has at all, for its runs at once; or a GPU the config names is not on the machine; or the GPU planned has gone, or the GPUs did not answer as the send started. The message gives the memory needed, how it was worked out from the runs measured there, and what is free (`need_mb`: the memory that did not fit on the GPU that refused it); send it once a run there has ended, plan the send again, or send it to another machine. See [Remote machines](remote.md#sending-a-study) |
| `remote.send.unconfirmed` | An AI app that cannot ask you was to send a study to another machine; nothing is sent. Send it with `fastmdx remote send`, or from an AI app that asks. See [Running on another machine](mcp.md#running-on-another-machine) |
| `remote.fetch.unconfirmed` | An AI app that cannot ask you was to fetch 100 MB or more; nothing is fetched. Fetch it with `fastmdx remote fetch` |
| `remote.config.read_elsewhere` | In the GUI, **A config I have** names a config by a relative path that its check read from the folder the GUI was started in, and a plan would read another file there, or none, or the folder it was started in is gone; nothing is planned. Give its full path, or, where the file checked is outside the folders the GUI reaches, open the GUI on its folder (`fastmdx gui` there, with no `--output`) or copy it, with the files it names, into a new folder inside the folder the GUI was opened on and give its full path there. See [Remote machines](remote.md#from-the-gui) |
| `remote.input.outside` | A study sent to another machine names a file outside the folder holding its config, or a folder with a link leading out of it, or something in a place keys and credentials are kept (`.ssh`, `.gnupg`, `.aws` and the like, or FastMDXplora's own settings), named or inside a folder that travels; nothing is sent. Copy the file into the study's folder, without the keys. A prepared study named by `setup_from` or `resume_from` may sit beside it. It is given too for a Config, or a results folder, where programs keep settings and keys (a folder directly in your home folder whose name starts with a dot, `AppData`, or `Library` with its `CloudStorage` and `Mobile Documents` aside; the folders the `XDG_` and `APPDATA` variables name; or where a link leads from a dot-named entry in your home folder, a place of keys, `~/.config`, `~/.local/share` or those named folders but `LOCALAPPDATA`), for every send where such a place holds more than 100,000 entries, so where its links lead cannot be told, and for every send where no home folder can be found (set `HOME` and send it again; in the GUI, start the GUI again). In the GUI, it is also given for a Config named by its full path outside the folders the GUI reaches (the message names the ways to send it). See [Remote machines](remote.md#what-travels) and [From the GUI](remote.md#from-the-gui) |
| `remote.job.cancel_not_taken` | The cluster did not take a cancel (its controller did not answer, or refused it), or its queue did not answer about a job last read as failed, so the job may still be going and its record says what was last known. Nothing was stopped; cancel it again in a minute, or with `scancel` there |
| `remote.job.gone` | A job's folder is no longer on its machine (removed there, or the scratch was cleared), so there is nothing to fetch |
| `remote.job.unknown` | No job of that name was sent from this computer, or its record here is not one FastMDXplora wrote (damaged, or written by something else). `fastmdx remote` lists the jobs |
| `remote.job.unusable_name` | A job takes the name of its results folder, and that name has more than letters, digits and `. _ -`, or starts with a dot or a dash. Set `output` in the Config, or give `--output` |
| `remote.job.unfinished` | A job still waiting or running was to be fetched; fetch it once `fastmdx remote status` says it has ended |
| `environment.calibration.absent` | This machine has not been measured: see [Production runs and GPUs](production.md#knowing-how-long-before-committing-the-card) |
| `environment.budget.exhausted` | An [Agent](agent.md) study was priced above its `--budget-hours` |
| `analysis.unknown` | An analysis name that does not exist. The message names the nearest match and the full list |
| `analysis.option.inapplicable` | A per-analysis option that analysis does not take |
| `analysis.data.absent` | The trajectory or prepared system named is not there. Every candidate path is listed |
| `simulation.resume.segment_named_twice` | Two segment folders of one study read as the same number (`segment-1` and `segment-001`). Both are named |
| `simulation.resume.frames_missing` | A piece of a study (its first run or a segment) holds fewer frames than its run recorded: its trajectory was cut short or removed after it ran. The file is named. Put it back whole, or, for a segment, move it and those after it out of the study's folder and resume or extend again, or, for one run of a study of several, move it out of `runs` and resume the study, which runs it again |
| `simulation.resume.ensemble_differs` | A checkpoint written during production at constant pressure was to be carried on with no NPT stage and no `ensemble` stated, which is constant volume. State the ensemble: `npt` to carry the run on as it was |
| `simulation.resume.setting_differs` | A config whose `simulation.resume_from` names a study states a setting (or a system) that is not the study's: a temperature, a timestep, a force field. An extension is more of the same study. Each is named with what the study has. Leave it out to extend the study, or start a new study with it |
| `analysis.data.not_this_system` | The prepared system where a run's record points is not the one it simulated (its `system.xml` differs). Both paths are named |
| `analysis.frame.outside` | A frame opened by its number (from a chart, a saved view or a scene) is past the end of the study's production trajectory |
| `analysis.frame.changed` | A frame was named in a trajectory that has since been extended, joined or written again, so its number may now name other coordinates. Open it again from the study's charts |
| `analysis.sampling.*` | The run is sound and too short. `sampling_shortfall` says by how much |
| `simulation.run.stopped` | The run was asked to stop (SIGTERM or Ctrl-C): in production it ended on a frame, with a checkpoint there; in a parallel study's other phases, where it was; a second Ctrl-C, or one outside production, where it was. Retryable: `fastmdx resume` carries it on |
| `simulation.run.interrupted` | The run ended without recording its end: its process is gone (the machine restarted, or a scheduler or a person ended it), or nothing has been written for a day with no process here to ask. Retryable: `fastmdx resume` carries it on from its last checkpoint, offered to run from the GUI only where its process was seen to be gone |
| `simulation.round.join_failed` | A stopping rule's round extended a run to its end and its join failed: the piece is whole and not joined. Once what the join refused is put right (its own refusal is given above it), `fastmdx resume` joins it again, then runs its analyses and report; not run from the GUI at once, since the same join would fail the same way |
| `simulation.resume.bias_not_carried` | A metadynamics or steered run cannot be split into segments |
