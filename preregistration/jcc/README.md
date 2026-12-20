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
  hash. A committer date alone is set by the client and is not used. No run
  named in a file starts before that push. The registrations reached `main`
  as commit `f52aa4ddbcf467e383f4a8311518725d5404ed8c`, and the annotated tag
  `prereg-jcc-1`, made after that push, points at it. This sentence was added
  after, and changes nothing that was registered.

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

`configs/` holds every Config, each checked by the 2.6.1 loader. Those of V3
arm 1, V3 arm 2, C3 and the benchmark's unbound control keep the earlier
runs' settings, from their `resolved_config.yml`, and change only what the
registrations change: the release, the seeds, the stage lengths, and a
preparation split from its runs.

## Inputs

Every structure is a file under `structures/` (beside the Configs where the
runs are made), not a PDB ID, so a run on the cluster, which cannot fetch,
reads the same bytes as one on the Workstation. These are the files the
earlier runs read:

| File | SHA-256 |
|---|---|
| `3PTB.pdb` | `288f7954d4d013fa8eab3808e1037e2958e2dcd12c9eca65a3f1014404a9f9a2` |
| `181L.pdb` | `77018feaaa65bb22dea47c784e8c059b0ccc09cd6dc7442b79cce83f3170985f` |
| `1UBQ.pdb` | `d4a6812d8951cf6594e6a0763f089e35f5a80b62acb3c117b2c5565228a7b161` |
| `water_box.pdb` | `a2a4b3d3d9a4f4ebff750b4c862be3eac113499e5d404789d770738df77d347d` |
| `alanine-dipeptide.pdb` | `7dcd2ab660f70a0bfa5b1ebb2cb25390ff20bd4ede08bf4fe657023528b62718` |
| `BNZ_ideal.sdf` | `d7f5068484a28f7cabc64fa3dc63bab3d2f5510adf6c181e6c091ec66678a97d` |

Setup records the SHA-256 of the structure it read, so each run can be
checked against this table. The two benzamidine files are made by
`scripts/make_benzamidine_arms.py`; their hashes are recorded when they are
made, before any run.

V2 and V4-b stay withdrawn. C1 and C1i are not rerun.
