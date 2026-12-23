# V3-2r: replicas of the alanine dipeptide metadynamics

Registered 2026-12-22, after V3 arm 2 was judged and before any of the runs
below. V3 arm 2 and its verdict are not changed.

## Question

V3 arm 2 compared one metadynamics run, which has no error of its own, with an
unbiased reference. Do runs of the same metadynamics from other seeds agree
with that reference, and how far apart are they?

## Design

- **New runs:** four, `simulation.random_seed` 2, 3, 4 and 5, 100 ns each,
  `setup_from` V3 arm 2's preparation (`runs/v3-2-prepared`, whose
  `setup/system.xml` has SHA-256
  `e20b716880cbe43a11fddb5ce83edd312abb31790fb2471eaef7661606be4efc`). Every
  other setting is that of `configs/V3-2-metadynamics.yml`. All start from that
  one prepared system, so their spread is that between seeds and does not hold
  that between preparations.
  Config: `configs/V3-2r-metadynamics.yml`.
- **Reference:** V3 arm 2's five unbiased runs, not run again.
- **Where:** FastMDXplora 2.6.1, the same container image, on one of the
  cluster's L40S GPUs, as for V3 arm 2. The four runs share the GPU.
- **Time of registration:** the time GitHub received the push of the commit
  that adds this file, on the branch that is then merged to `main` by fast
  forward, so the commit keeps its hash. The README names the push to `main`;
  this file is an exception to that.

## Statistics

Basins, free energies, the reference and which basins it determines are those
of `V3-2-alanine-dipeptide.md`, from the functions of `scripts/v3_basins.py`.
`scripts/v3_replicas.py` computes, for each basin:

- **dG_new:** the mean over the four new runs, with their standard deviation
  SD_new and SE_new = SD_new/2;
- **the difference:** dG_new - dG_ref, with its error
  sqrt(SE_new^2 + SE_ref^2) and a 95% interval on Welch's degrees of freedom.

The run with seed 1 is left out of the test, since its result was known when
this was written. The mean, SD and SE over all five runs are reported beside it.

## Threshold

1.0 kJ/mol is V3 arm 2's tolerance for these two basins, kept unchanged and
chosen here knowing that seed 1 meets it.

For alpha-R and beta, the two basins the reference determined:

1. **The mean:** |dG_new - dG_ref| <= 1.0 kJ/mol.
2. **Each run:** every one of the four is within 1.0 kJ/mol of dG_ref.

The experiment passes if both hold for both basins. The second implies the
first, so the second decides; the first is reported on its own so that a fail
shows whether the mean or only single runs lie outside. alpha-L/C7ax, which the
reference did not determine, is reported and is neither a pass nor a fail.

All four runs are used. A run that fails to finish is run again from its start
with the same seed, in a new output folder, and this is said (2.6.1 does not
resume metadynamics). A run that finished is not run again. No run is left out
for its result or because its surface is refused. A run that finished with no
surface at all makes the experiment a fail: the script then stops, names that
run and gives no numbers, and the verdict is recorded as fail by this rule.

## Reported either way

Each run's three free energies and whether its surface was accepted; SD_new;
the 95% interval of each difference, which is not part of the threshold: one
that excludes zero is evidence of an offset beyond the runs' scatter, and one
that holds zero does not show there is none; and seed 1's values.

## Already known

Seed 1, against the reference (kJ/mol above PPII): alpha-R 1.291 against
1.667 +- 0.054; beta 3.329 against 3.538 +- 0.017; alpha-L/C7ax 7.090 against
8.045 +- 1.106, not determined.

## Correction, before any run

As first pushed (commit `00d6f1e2`), this file placed the runs on the lab
Workstation's RTX 4090. They were moved to the cluster's L40S, the GPU model of
seed 1 and the reference, before any of them started. Nothing else changed.
No run starts before the push of this correction.
