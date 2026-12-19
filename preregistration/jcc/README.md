# Registrations for the J. Comput. Chem. reruns

Each file here registers one experiment of the FastMDXplora paper before the
run that tests it. A registration states the design, the statistic, the
threshold and the result that would count against the claim. Nothing in it is
changed after its run starts; a correction is a new commit that says what
changed and why, and the paper reports both.

## What is fixed for every experiment

- **Release:** FastMDXplora 2.6.1, tag `v2.6.1`, commit
  `66944a27f159b62be24b29943a4b3c581bef6258`, archived as
  [10.5281/zenodo.24327464](https://doi.org/10.5281/zenodo.24327464).
- **Container:** `ghcr.io/aai-research-lab/fastmdxplora:2.6.1`, run by digest,
  `sha256:fcf5239da8e70cef6a01471b1968909afac0c5fd1fd774d77198d34ff3ed9bf6`.
  The image file pulled by that digest has SHA-256
  `081b6b0e480126b9a27dcee3916f897b50d385d71ed170fb3fdebaedbbc8523f`
  (Apptainer 1.6.1). V7's conda environment is the one exception, by design.
  A run whose Manifest names another version is not a run of these
  registrations.
- **Where each step runs:** every preparation (`include_phase: [setup]`)
  runs on the lab Workstation, which can fetch structures and chemistry
  files. Every simulation runs from a prepared system through `setup_from`,
  which prepares nothing and fetches nothing, on the CSUDH cluster's NVIDIA
  L40S GPUs under Slurm, one GPU per run. All of an experiment's simulations
  run on the L40S, so no result rests on which GPU model ran it. V7 is the
  exception, by design. Each run's Manifest records the node and GPU.
- **Seeds:** every preparation sets `setup.random_seed` and every run sets
  `simulation.random_seed`; a run through `setup_from` takes its preparation's.
  The values are in each file.
- **Configs:** each experiment's Config is committed under `configs/` beside
  these files before its run starts. A run's `resolved_config.yml` must agree
  with that Config on every setting the Config names.
- **Time of registration:** the time GitHub received the push that put the
  file on `main`, as the repository's activity log shows it, with the commit
  hash and the tag `prereg-jcc-1`. A committer date alone is set by the
  client and is not used. No run named in a file starts before that push.

## What is already known

Most of these experiments ran before, on releases up to 2.5.7, and their
results are public. The exceptions are the unbiased alanine dipeptide
reference, V7, and C2r's design with three preparations. These registrations
are therefore not blind to earlier outcomes. They keep the thresholds the
earlier protocols set and state every earlier number they rest on.

New here, set knowing the earlier results: all of V3 arm 2's statistic and
threshold; V5r's variance-ratio criterion; C2r's test on preparations and the
rule that withdraws the episode claim; C3's 0.5 nm criterion; V7's three
criteria. The paper says which numbers moved between releases and why.

## The files

| File | Experiment |
|---|---|
| `V3-1-tip3p-density.md` | TIP3P density at 298 K and 1 bar |
| `V3-2-alanine-dipeptide.md` | Metadynamics basins against an unbiased reference |
| `V4a-ubiquitin-bfactors.md` | RMSF against crystallographic B-factors (1UBQ) |
| `V5r-calibration.md` | Single-run standard errors against ten replicas |
| `V6-guardrail-corpus.md` | The labelled corpus, as a regression set |
| `V7-environments.md` | One Config in several environments |
| `C2r-protonation.md` | Charged and neutral benzamidine, by preparation |
| `C3-cavity-series.md` | T4 lysozyme L99A, L99A/M102Q and wild type |
| `benchmark-cross-tool.md` | Re-analysis with MDAnalysis and ProLIF |

`V6-corpus-changes.md` lists what changed in the corpus since 2.5.7.

## Scripts and Configs

`scripts/` holds what turns each experiment's runs into its registered
verdict:

| Script | Experiment |
|---|---|
| `v3_basins.py` | V3 arm 2 |
| `report_v4a.py` | V4-a, beside `../check_v4.py` |
| `calibrate_pairs.py` | V5r |
| `episode_sensitivity.py`, `c2r_test.py` | C2r |
| `make_benzamidine_arms.py` | C2r, V5r, V7: the two chemistry files |

`configs/` holds the Configs written so far, each checked by the 2.6.1
loader. Those of V3 arm 1, the V3 arm 2 preparation and metadynamics run, C3 and the
benchmark's unbound control (each a preparation and a run) are made from the
earlier runs' resolved Configs
and committed here before their runs; for those, the time of registration
of the Config is its own push.

V2 and V4-b stay withdrawn. C1 and C1i are not rerun.
