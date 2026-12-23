# V3 arm 1: TIP3P density

## Question

Does a constant-pressure run of TIP3P water reproduce the model's density at
the electrostatics treatment the run uses?

## Design

- TIP3P water only, no ions: the earlier run's water box
  (`structures/water_box.pdb`), given as the structure with its water kept;
  setup then solvates it again with 1.5 nm of padding in a cubic cell, as
  the earlier run's setup did, so the system holds more water than the
  file. `save_selection: all`. The molecule count after setup is recorded
  and reported. (Amended before any run: this said setup would leave the
  count unchanged, which it does not.)
- PME with the dispersion correction (the defaults), 1.0 nm cutoff.
- 298 K, 1.0 bar, Monte Carlo barostat every 25 steps, 2 fs.
- Minimisation, 0.5 ns NVT, 1 ns NPT, then 5 ns NPT production.
- `setup.random_seed: 1`, `simulation.random_seed: 1`.
- Configs: `configs/V3-1-prepare.yml` and `configs/V3-1-run.yml`.

## Reference

The grand-canonical Monte Carlo value for TIP3P with Ewald summation and
analytic long-range corrections, 0.9839 +/- 0.0002 g/cm3 at 300 K, corrected to
298 K with the slope of its own 300 to 325 K interval, -9.3e-4 g/cm3/K:
**0.9858 g/cm3**. The reference is the saturated liquid; at 1 bar the
difference is about 4e-5 g/cm3 and is stated, not corrected.

## Statistic and threshold

The mean density over every production frame, with the standard error the run
reports from its statistical inefficiency.

**Pass: |mean - 0.9858| <= 0.005 g/cm3.** Unchanged from the earlier protocol.

## Reported either way

The mean, its standard error, the deviation, the reference's own uncertainty
(0.0002 g/cm3) and that of the slope correction, and the 0.011 g/cm3 spread
between published values for this model under different conventions. The
check is approximate at that level, and the paper says so.

## Earlier result

Mean 0.98595 +/- 0.00006 g/cm3, deviation 1.9e-4 g/cm3. The paper names the
release that ran it.
