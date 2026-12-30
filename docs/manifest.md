# The FastMDXplora Manifest

A [Config](config.md) says what a study is. The **Manifest** says what
happened.

`manifest.json`, at the root of every run directory, records every phase that
ran, every artifact it produced, every setting it used, and the exact software
stack it ran on. It is what makes a finished run readable by somebody who was
not there: including you, a year later.

```bash
cat runs/study/manifest.json
```

The two records are complements, not duplicates:

| | |
|---|---|
| `resolved_config.yml` | **What was asked for.** A valid Config. Feed it back to `--config` to run the study again |
| `manifest.json` | **What happened.** Which phases ran, what they produced, what refused, and on what |

---

## What is in it

```
{
  "tool": "FastMDXplora",
  "version": "2.5.6",
  "source":      { "commit": "a1b2c3d4e5f6", "dirty": false, "branch": "main" },
  "environment": { "openmm": "8.1.2", "mdtraj": "1.10.0", "rdkit": "2024.03.5",
                   "openmmplumed": null, "python": "3.11.9", "platform": "linux" },
  "doi": "10.1002/jcc.70350",
  "citation": "…",
  "system": "3PTB",
  "output_dir": "/scratch/aaina/runs/trypsin",
  "phases": [ … ],
  "options": { "setup": {"ph": 6.5}, "simulation": {"duration_ns": 100.0} },
  "agent":   { "study": "assisted", "phases": {…}, "checked": {…}, "departures": {…} }
}
```

### Top level

| Key | What it is |
|---|---|
| `tool` | Always `"FastMDXplora"` |
| `version` | The version of the session that wrote the file |
| `source` | Commit, dirty flag and branch, **only for a run from a source checkout**; `null` for an installed copy |
| `environment` | The result-bearing packages that were loaded while the run happened |
| `doi`, `citation` | How to cite the software |
| `system` | The system input, as it was given |
| `output_dir` | Absolute path of the run directory, on the machine it ran on |
| `phases` | One record per phase: see below |
| `options` | The merged per-phase settings the run used |
| `agent` | The [Agent](agent.md) modes, where any were set |
| `versions_seen`, `version_note` | Present only where phases were produced by more than one version |

### A phase record

```json
{
  "name": "setup",
  "status": "ok",
  "output_dir": "/scratch/aaina/runs/trypsin/setup",
  "started_at": "2026-09-15T09:14:02.118374+00:00",
  "finished_at": "2026-09-15T09:16:48.902551+00:00",
  "message": "Phase 'setup' completed.",
  "artifacts": ["input.pdb", "prepared.pdb", "solvated.pdb", "topology.pdb",
                "system.xml", "state.xml", "setup_parameters.json"],
  "produced_by": { "version": "2.5.6", "host": "gpu-node-07",
                   "environment": { "openmm": "8.1.2", "python": "3.11.9" } }
}
```

`status` is `ok`, `skipped` or `error`. An errored phase also carries a
`refusal` object: the same structured record an in-process caller would have
received:

```json
"refusal": {
  "code": "setup.chemistry.protonation_undetermined",
  "kind": "semantic",
  "disclosure": "nothing",
  "retryable": false,
  "details": {"resname": "LIG", "ph": 7.4, "margin": 1.0}
}
```

The classification travels with the record. A reader a year from now does not
need this version of this software to know that a refusal was environmental and
worth retrying. See [FastMDXplora refusals](refusals.md).

`artifacts` are paths relative to that phase's directory.

A simulation phase stopped when asked (`simulation.run.stopped`) is rewritten
`ok` once `fastmdx resume` has carried the run on, with the stop it came back
from beside it, its message and refusal as they were: under `carried_on_from`
where its production was carried on in pieces and joined, and under
`stopped_at_its_end` where the stop landed at the last step of a whole
production (its message then says so). A run stopped at its last step lists
the files it wrote in `artifacts`, and its `simulation_parameters.json` gives
its `n_production_frames` and `duration_ns_actual`, as a run that ended does.
A reader of the Manifest alone reads such a run completed, as it is.

A resume writes what it finished in this order: the run's analyses and report,
then its stopping rule applied (`stopping.json`), then its live status, and
the Manifest's `stopped_at_its_end` last. A resume ended before that last
write leaves the run read stopped, with `fastmdx resume` offered, and that
resume finishes what is left.

A run given `setup_from` records its `setup` as `skipped`, with `taken_from`
naming the prepared system it simulated; a run that simulates nothing (an
analysis or a report written again) records no setup. A study of several runs
writes each run's report again once its rounds end: that `report` record carries
`"written_again": true`, the run's other phases keep their records from before,
and the study's timeline places that report after its last round, not as a step
before it.

---

## Why `environment` is there

The listed packages are read from what was **actually loaded during the run**,
not from what could have been imported.

| Value | Means |
|---|---|
| `"8.1.2"` | Loaded, at that version |
| `"loaded"` | Used, version could not be determined |
| `null` | **This run did not use it** |

Those packages decide numbers. The same study, the same settings and the same
structure produced an interaction table with 292 rows on one machine and 73 on
another; the difference was in the stack, and without this record it could not
have been explained.

`source` exists for the same reason at a finer grain. The version string is
written when the package is installed, so an editable install carries whatever
it was at that moment: a study of ours came back stamped `2.3.0` for a run that
used a feature `2.3.0` did not have. A checkout records its commit and whether
the tree was dirty. An installed copy records nothing under `source`, because
the distribution was built from a tag and the version is the whole answer.

---

## One run, several sessions

A Manifest is **merged, not overwritten**. Running one phase at a time:

```bash
fastmdx setup   --system 3PTB --output runs/trypsin
fastmdx simulate --output runs/trypsin
fastmdx analyze  --output runs/trypsin
```

leaves one `manifest.json` holding all three phases, each recording its own
`produced_by`. Phase records are keyed by name, so a phase run again (with
`--force-overwrite` or `--rerun`) replaces its record in place and keeps the
rest, in first-seen order. A phase it leaves stale (the report, after the
analysis runs again) has its record taken out until it runs again; with
`--rerun` the record is saved beside its output in `previous/<phase>`.

Where phases came from different versions, the top-level `version` is the
session that wrote the file, `versions_seen` lists them all, and a
`version_note` says so. A phase carried over from a Manifest written before
phases recorded `produced_by` gets `{"version": ..., "inferred": true}`: the
version that wrote the Manifest it was in, which produced it or came after the
one that did.

The Manifest is written at the end of a session. A session that crashes partway
through a phase leaves no Manifest for that session, but the phase's own
record (`setup_parameters.json`, `simulation_parameters.json`) *is* written
before the failure is re-raised, deliberately, so the parameters that produced
the failure are not lost with it.

---

## The other records

`manifest.json` is the index. Four other files record what one phase or one
analysis actually did. They answer a different question from
[`resolved_config.yml`](config.md#reproducing-a-run): that file says what the
study **was**, down to every setting; these say what running it **produced**:
the solvated atom count, the platform it landed on, the frames written, the
length actually reached.

| File | What it records |
|---|---|
| `setup/setup_parameters.json` | Every resolved setup parameter, the input structure's provenance, the force field that was chosen, and the solvated atom count |
| `simulation/simulation_parameters.json` | Every resolved simulation parameter, the platform actually used, the pressure used, frames written, and the length actually reached |
| `analysis/analysis_manifest.json` | The plan, the load settings, frame/atom/residue counts, and a result record per analysis |
| `analysis/analysis_manifest.json`: `trajectory_input` | The trajectory whose frames were analysed, as it was given; `trajectory_read_at` is where that file was (empty where several were given), and `analysed_in` the folder the analyses were written to. If `trajectory_read_at` is not in the folder that holds `analysed_in`, the numbers are of frames from elsewhere. Both are the paths when it was analysed, so they still agree in a study moved since. A study's own is `simulation/production.dcd`, or `joined/production.dcd` where pieces were joined |
| `analysis/<name>/options.json` | One analysis's selection, every option, its findings, and **the format of the `.dat` file beside it** |

### `resolved`: the settings a phase worked out

The first three carry a `resolved` block: the settings that phase decided for
itself, under the names a Config uses. It is what
[`resolved_config.yml`](config.md#reproducing-a-run) reads to write down a step
count derived from a duration, or the force field `auto` chose.

```json
"resolved": {
  "nvt_steps": 50000,
  "npt_steps": 50000,
  "production_steps": 25000000,
  "ensemble": "npt",
  "trajectory_interval_steps": 12500,
  "pressure_bar": 1.2159
}
```

`ensemble` is what production ran in, as the runner decided it, and the report
reads it from here: a study that leaves the NPT stage to its default has no
`npt_steps` in `parameters` and runs at constant pressure. `pressure_bar` is
recorded whatever the ensemble, so on its own it says nothing about a barostat.

**Decisions, not outcomes.** A step count worked out from a duration belongs
here; the duration the run actually reached does not, and stays under
`duration_ns_actual` beside it. The difference matters on replay: repeating what
a run set out to do reproduces the study, and repeating what it managed before
being interrupted reproduces the interruption.

It is also kept separate from `parameters` deliberately. `parameters` is what
the phase was handed, and setup's copy carries private keys and a `ligand_name`
that becomes a list where several ligands were found: neither of which is a
Config setting. `resolved` is built from named values rather than by copying and
filtering, so nothing that would break a replay can reach it.

### `stage_lengths`: how long each stage was planned, and from what

The simulation record also carries each stage's length in nanoseconds, under
the settings' names, and where it came from:

```json
"stage_lengths": {
  "timestep_fs": 2.0,
  "nvt_duration_ns": 0.5,
  "npt_duration_ns": 1.0,
  "duration_ns": 20.0,
  "sources": {"nvt_duration_ns": "from steps and timestep",
              "npt_duration_ns": "from steps and timestep",
              "duration_ns": "set"}
}
```

"set" is a length the study gave in ns; "from steps and timestep" is the
run's step count times its timestep, which is how a stage left to its
default is recorded; "not recorded" is a length the record does not hold,
written as `null`, never 0. It is outside `resolved`, so
`resolved_config.yml` does not give a stage's steps and its duration both.
To read any study's lengths, older records included, use
`fastmdxplora.simulation.lengths.recorded_stage_lengths(study)`: each stage
with its source, what production ran and the frames saved (for a study
extended in pieces, summed over them, with the number of pieces), and for
every mean an analysis recorded the frames left after its equilibration
discard (each `{"frames", "unit", "discarded", "kept"}`, `unit` "samples"
for thermodynamics' quantities). A variable-step integrator chose its own
step, so its equilibration stages have no length in time ("not recorded"),
and its production is read from the run's own clock, each piece's summed
("from the run's clock"), as the methods give it, its `steps` then `null`
and the plan beside it as `first_piece_steps` (the first piece's), or as
`planned_steps` (the whole study's, for a study read from its config); where
a length given in ns and the steps the run ran disagree, the steps are what
ran, and said so. A variable-step run's own record gives its production by
its clock too, `duration_ns` "from the run's clock"; its
`duration_ns_actual` is steps times the timestep, not its length.

A piece stopped before its end is read at its last checkpoint, the step in
`checkpoint.chk.json` that the next piece continued from, by the state's
time the checkpoint's record gives (`time_ps`), else its energy log's row at
that step: the log runs on past it, and those steps were run again. Where
neither gives it (a record from before `time_ps`, and no row on that step),
production is "not recorded", naming the piece; where the piece is linked
out of the study, "not read". A last piece that stopped is said as its
production to its last checkpoint. Where a piece's `resolved_config.yml` does
not read as a config (not UTF-8, not a mapping, a length that is not a
number), the summed production is "not recorded", `production_ran_said`
naming the file and why; a variable-step study's is still read by its
pieces' clocks, which no config gives. Where no live status gives the first piece's
platform, the study's `fastmdxplora.log` does ("Selected OpenMM platform"),
`read_from` then naming it; where the live status or log is linked out of
the study, the methods say the first piece's platform is not read.

`simulation/live_status.json` says how one piece stood when it last wrote. In
a study stopped and carried on, the one at its root is its first piece's, and
still says `stopped` (`running`, where the run was killed) once the study has
finished; each `segment-NNN/` has its own. Read how the study ended from its
`manifest.json`.

A study carried on in pieces whose first piece was stopped before writing
its simulation record is read from:

- its `resolved_config.yml`, where that is the study's own: a piece's
  config, put there while the joined trajectory is analysed and left there
  where that analysis is stopped, is told by what it is (`resume_unsealed`
  set, the checkpoint a `segment-NNN.yml` beside it names, or a
  `resume_from` in the study or under a folder of its name), not only by
  the path it names, which is the old one once the study is moved or
  copied. A config whose `resume_from` is another study's checkpoint is
  the study's own, and its zero equilibration is what ran;
- for a stage the config leaves unset, the steps the first piece planned,
  in `simulation/live_status.json` (`nvt_steps_planned`,
  `npt_steps_planned`; not one whose `current_checkpoint_path` is a
  piece's), else as `simulation/simulation.log` says them; a production
  read there is said as the first piece's plan;
- its first piece's record, for the integrator, the timestep, the pressure
  and the run settings every piece runs at (temperature, friction, the
  barostat's interval, the frame interval), then its checkpoint's for the
  timestep;
- the platform and precision, which each piece chose for itself: the first
  piece's from its own live status, else a platform the config names; each
  later piece's from its record, said by its folder. One platform is said
  for the study only where the first piece's is known and every piece's
  agrees; otherwise each piece's, the first piece's said not recorded
  where it is not found.

The methods of a study started from another study's checkpoint say so: by
the folder's name alone, the study the checkpoint's own record names, else
the study folder of `resume_from` where its layout is a study's
(`<study>/simulation/<checkpoint>.chk`), else "another study". Where nothing
ran before production they say production continued from it, with no
minimisation or equilibration; otherwise that the run started from it.

`read_from` names the record each of `integrator`, `timestep_fs`, `nvt`,
`npt`, `production`, `pressure` and `minimize` came from, `null` for one no
record holds, "not read" for a stage whose live status or log is linked out
of the study and nothing else gives it; `settings` maps each run setting
given to the record it came from. A variable-step stage of 0 steps is 0 ns.
A study not carried on in pieces is not read from its config: its simulation
may never have run. A study named through a link is read from the folder the
link leads to, and a record that folder links out is still not read.

**The input structure's checksum lives in `setup/setup_parameters.json`**,
under `input.structure`, not in `manifest.json`:

```json
"input": {
  "system": "3PTB",
  "form": "pdb_id",
  "structure": {
    "form": "pdb_id", "given": "3PTB",
    "sha256": "…", "bytes": 148223,
    "retrieved_at": "2026-09-15T09:14:04+00:00",
    "url": "https://files.rcsb.org/download/3PTB.pdb",
    "entry": "3PTB", "deposited": "1982-07-14"
  }
}
```

A report saying "PDB 3PTB" is checkable against the exact bytes that entered
the run.

`options.json` separates **what was set** from **what was worked out** (the
`options` block and the `findings` block) so a cutoff you chose and a cutoff
read from this run's own first minimum in g(r) are not confusable. Read the
`data_format` field rather than guessing from the `.dat` extension.

### A campaign

A study of more than one run writes a Manifest per run under `runs/<id>/`, plus
two files at the campaign root:

| File | What it records |
|---|---|
| `batch_manifest.json` | The campaign: `n_runs`, the `execution` block, every system, the sweep, and a result record per run; `round_ended` (its `state`, `said` and `command`) where its stopping rule's last round failed, was stopped, or was cut by its process ending; what `fastmdx resume` would run is read when asked (it rests on the study's config and runs as they stand), not saved. A run stopped or cut in a round is recorded with `error_type` `StoppedInTheRounds` or `CutInTheRounds`, fixed as the round says |
| `members.json` | What each member concluded, and whether the spread between members is an error or a result |

An umbrella study also writes `pmf.json`. See
[Reading the results](results.md#comparing-runs).

---

## Reading a Manifest

It is JSON. Most of the time that is all you need:

```python
import json
from pathlib import Path

manifest = json.loads(Path("runs/study/manifest.json").read_text())

manifest["version"]
manifest["environment"]["openmm"]
[(p["name"], p["status"]) for p in manifest["phases"]]

failed = [p for p in manifest["phases"] if p["status"] == "error"]
for p in failed:
    print(p["name"], p["refusal"]["code"], "-", p["message"])
```

There is one helper worth knowing about, because it handles a case a naive
reader gets wrong:

```python
from pathlib import Path
from fastmdxplora.validation.cross_tool import load_manifest, find_artifact

run = Path("runs/study")               # both take a Path, not a string
manifest = load_manifest(run)
traj = find_artifact(run, manifest, "production.dcd")
```

**A Manifest written on a cluster records that machine's absolute paths.**
`find_artifact` re-roots an absolute path under the run directory you actually
have, which is what you want after an `rsync` home. Reading `output_dir`
literally is what fails.

In-process, the same information comes back from `explore()` as
`RunResult`/`PhaseResult` objects: see
[The FastMDXplora API](api.md#what-comes-back).

---

## What a Manifest is not

**It is not a resume point.** Nothing in FastMDXplora reads a Manifest to
continue a run. What resumes is a phase boundary: a finished `setup/` or
`simulation/` in a directory is reused rather than redone, and `--include`
picks up from the phase that stopped. Within the simulation phase,
`simulation.resume_from` takes an OpenMM checkpoint, not a Manifest. See
[Production runs and GPUs](production.md#when-it-stops-early).

**It is not the Config.** `manifest["options"]` holds the merged per-phase
settings, but not `systems`, `output`, `include`/`exclude` or the sweep. To
re-run a study, use `resolved_config.yml`.

**It does not checksum the Config.** The input *structure* is checksummed, in
the setup record above; the Config is not.

---

## Where the Manifest is read

It is not a file that only people open. The Manifest is how parts of
FastMDXplora find things:

- **The report** decides which sections to write, and how to word them, from
  which phases ran.
- **The GUI** reads it to populate the Overview and Report pages for a finished
  run.
- **A campaign's comparison** reads `batch_manifest.json` to build
  `comparison/` and `members.json`.
- **Cross-tool validation** locates a run's trajectory and topology through it,
  because the provenance index is the contract rather than guessed filenames.
- **`project_bundle.zip`** has `manifest.json` and `resolved_config.yml`
  appended to it after the report phase finishes, so it carries the record of
  what produced it. In the bundle, their paths are said as a shared study's
  are: `__FASTMDX_STUDY__` for the study's folder, `__FASTMDX_HOME__` for a
  home folder (and the folder of a system prepared elsewhere),
  `__FASTMDX_HOST__` for the computer. To send a study to somebody else, share
  it ([Sharing a study](sharing.md)).

---

## See also

- **[Reading the results](results.md)**: the run directory, and what each number is worth
- **[The FastMDXplora Config](config.md)**: the other half of the pair
- **[FastMDXplora refusals](refusals.md)**: what a `refusal` block means
