# V7: one Config in several environments

## Question

Does one Config, run in different environments, resolve to the same study,
start from the same input and prepare the same system?

## Design

- 3PTB with charged benzamidine, from the files `structures/3PTB.pdb` (as
  RCSB served it to the Workstation, its SHA-256 recorded in setup's own
  record) and the C2r chemistry file, at the same relative paths in every
  environment, since the cluster cannot fetch; 0.5 ns NVT, 1 ns NPT, 2 ns production,
  `setup.random_seed: 7`, `simulation.random_seed: 7`. Setup runs in each
  environment. Config: `configs/V7-environments.yml`.
- Environments:
  1. the 2.6.1 container by digest, on the HPC cluster (an L40S);
  2. the 2.6.1 container by digest, on the Workstation (an RTX 4090);
  3. a conda-forge environment with `fastmdxplora==2.6.1`, on the Workstation,
     if 2.6.1 is on conda-forge when the runs start; otherwise 1 and 2 only,
     and the paper says so.
- Compared with `compare_environments({environment: run_directory})` from
  `fastmdxplora.validation.environments`.

Every run states `platform: CUDA`. An environment whose CUDA platform does
not load fails, and that is reported; it is not run again on another
platform.

## Thresholds

1. **`resolved_config.yml` identical** apart from keys whose last name is
   output_dir, output, run_id, started_at, finished_at, hostname, platform,
   device_index, precision, threads, version, versions, python or duration_s.
2. **The input structure's SHA-256 identical**, and `not_recorded_for` empty.
3. **The prepared system identical in atom count and composition.**

All three must hold. The 2 ns of dynamics are there so the simulation and
analysis settings are resolved and written, and so compared, in each
environment. Trajectories are not expected to match: the platform and its
builds differ.

## Reported either way

The comparison's output, the largest coordinate difference between the
prepared systems, and the platform and precision each ran on. The observables
are not compared.

## Earlier result

None at an earlier release; this experiment was dropped from the preprint and
is revived here.
