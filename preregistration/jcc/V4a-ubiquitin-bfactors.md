# V4-a: ubiquitin RMSF against crystallographic B-factors

The original was written while its run was at 61.8 of 101.5 ns, before the
analysis existed. The design, statistic and threshold are those of
[`../V4-experimental-anchor.md`](../V4-experimental-anchor.md), registered
2026-09-06, and are not changed here. This file registers the 2.6.1 rerun.

## Design

- 1UBQ, the defaults of 2.6.1, 100 ns of production. Where a 2.6.1 default
  differs from 2.5.7's, the Config and the paper say so: the solvent padding
  is 2.0 nm, where the earlier run had 1.0 nm (see the README).
- `setup.random_seed: 1`, `simulation.random_seed: 1`.
- Configs: `configs/V4a-prepare.yml` (setup), then `configs/V4a-run.yml`
  (`setup_from` that preparation). A run through `setup_from` holds no copy
  of the deposited file, so the run's Config names it for
  `bfactor_comparison`: `runs/v4a-prepared/setup/input.pdb`.
- `bfactor_comparison` computes per-residue C-alpha RMSF over the frames from
  the equilibrated start onward, aligned to frame 0 on `protein and name CA`, against the RMSF implied by the deposited
  B-factors through <u2> = 3B/8pi2. The paper says frame 0 is the reference.

## Statistic and threshold

`../check_v4.py` with no flags: Spearman rho over residues 1 to 72.

**Pass: rho >= 0.60.**

## Further predictions, as registered

1. Direction: mean simulated RMSF over mean implied RMSF, residues 1 to 72,
   is greater than 1.
2. Location: the largest positive deviations fall in loops, near residues
   8 to 11, 30 to 36 and 46 to 48, not in secondary structure.

## Reported either way

`check_v4.py` gives rho and r. The rest comes from `scripts/report_v4a.py`, with
secondary structure from the deposited file's HELIX and SHEET records:
rho, Pearson r, the residue count, unmatched residues, both means and their
ratio, and the eight largest deviations with their secondary structure. If
rho is below 0.60, the paper reports the miss as registered, as it did at
2.5.7.

## Earlier result

2.5.7: rho = 0.541, r = 0.619, ratio of means 1.39; the eight largest
deviations at residues 7 to 10, 35 to 36 and 70 to 71.
