# V5r: single-run standard errors against ten replicas

## Question

Does the standard error one run reports for a mean predict the spread of that
mean across replicas that differ only in the integrator seed?

## Design

- Trypsin with charged benzamidine, 3PTB with its structural Ca2+, `setup_from`
  C2r's first charged preparation (`c2r-charged-p1`), so the replicas share one
  prepared system, with C2r's 2.0 nm padding where the earlier runs had
  1.0 nm (see the README).
- One campaign sweeping `simulation.random_seed` over 101 to 110: 0.5 ns NVT,
  1 ns NPT, 20 ns production, a frame every 10 ps.
- Config: `configs/V5r-calibration.yml`.
- A run that fails to complete is rerun with the same seed, not dropped.

## Observables

- C-alpha RMSD and radius of gyration: the single-run error is
  sigma/sqrt(n/g) from `python -m fastmdxplora.validation.replica_calibration`,
  its `own_start` comparison: one estimator applied to every run's series from
  its own equilibrated start, whether or not the run chose to state its error.
  The `recorded` comparison, of the errors the runs stated, is reported beside
  it.
- The Ser190 hydrogen bond and the Val213 hydrophobic contact: the per-pair
  occupancy and error from `pl_interactions.dat`, by
  `scripts/calibrate_pairs.py` with the same formulas, given
  `--pair hydrogen_bond:SER190:OG:*` and `--pair hydrophobic:VAL213:*:*`. The
  pair counted is the matching one with the highest occupancy averaged over
  the ten runs, a choice made on occupancy, which the verdict does not test;
  the script prints it. Benzamidine's two amidine nitrogens are equivalent, so
  a run in which the ligand turns over can move a contact from one label to
  the other; the occupancy of the equivalent pair is reported beside it. The
  script takes the members as `replica_calibration` does and stops unless
  there are ten. It also applies the thresholds below to RMSD and Rg.
  2.6.x counts hydrogen bonds by a stricter rule than 2.5.7, so the Ser190
  numbers are not expected to repeat.

## Statistics

For each observable, over the R runs that give a measurement (runs the module
marks `not_a_measurement` are left out, and R is reported):

- **the ratio:** the SD of the means over the mean single-run error, with its
  95% chi-square interval on R - 1 degrees of freedom;
- **the variance ratio:** the SD of the means squared over the mean of the
  single-run variances, with its 95% chi-square interval;
- **the combined mean's error:** SD/sqrt(R).

## Thresholds

1. **Factor of two:** the ratio lies between 0.5 and 2.
2. **Variance ratio:** its 95% interval contains 1.

An observable is calibrated only if both hold. The chi-square interval treats
the mean single-run variance as known; with errors from 20 ns runs it is not,
so the interval is conditional on it and criterion 2 can reject a little too
readily. The paper says so. At R = 10, criterion 2 holds
only for a ratio between about 0.55 and 1.45, so it is the stricter one; both
are registered because the earlier protocol set the first. A variance-ratio
interval wholly above 1 means the run's errors were stated too small.

## Reported either way

Both statistics with intervals, the combined mean's error, R, how many runs
withheld an error and why (a withheld RMSD or Rg error enters at its computed
value in `own_start`), and each run's NVT, NPT and production lengths from its record, with
"not recorded" where a length is missing.

## Earlier result

2.5.7, reported as single-run error over SD (the reciprocal of the ratio
above): RMSD 0.10, Rg 0.10, Ser190 3.06, Val213 0.34. All four missed the
factor of two.
