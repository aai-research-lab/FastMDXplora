# The cross-tool benchmark, on the 2.6.1 runs

## Question

Do independently written tools, reading the same frames, reproduce
FastMDXplora's observables and interaction occupancies?

## Trajectories

1. Trypsin with charged benzamidine: C2r, `c2r-charged-p1`, seed 11.
2. T4 lysozyme L99A with benzene, bound: C3, L99A, seed 31.
3. T4 lysozyme L99A with benzene, deliberately unbound: the same chemistry
   file with `ligand_pose: file`, which takes the file's own coordinates.
   Setup must record a closest benzene-protein distance of at least 1.0 nm
   (the earlier control started at 1.64 nm), or the run does not start;
   20 ns, `setup.random_seed: 1`, `simulation.random_seed: 41`, solvent
   padding 2.6.1's 2.0 nm where the earlier control had 1.0 nm (see the
   README).
   Configs: `configs/benchmark-unbound-prepare.yml` and
   `configs/benchmark-unbound-run.yml`. The one run added for the
   benchmark.

## Tools and commands

MDAnalysis 2.10.0 and ProLIF 2.2.1, installed at exactly those versions, with
the versions read back from the environment and reported. From 2.6.1:

    python -m fastmdxplora.validation.cross_tool observables <run>
    python -m fastmdxplora.validation.cross_tool interactions <run> --both
    python -m fastmdxplora.validation.cross_tool negative <control run>

In both parameter sets the ligand is moved into the protein's minimum-image
copy before the independent tool reads a frame, and an interaction family this
framework does not measure is withdrawn rather than counted as zero. The
harmonised set adds a 0.40 nm hydrophobic contact and a 0.45 nm ionic
distance on the independent side.

## Thresholds

1. **Per-frame observables** (C-alpha RMSD, Rg over the selection in each
   run's `options.json`): maximum absolute difference <= 1e-3 nm.
2. **Harmonised interaction occupancy:** every row within 5 percentage points.
3. **Negative control:** no cavity residue (Ala99, Met102, Val111, Leu118)
   above 5% occupancy in either tool.

All three unchanged from the earlier protocol. A row above 5 pp is a miss of
threshold 2 whatever its mechanism.

## Known in advance

- The independent RMSD selects `name CA`, which also matches the trypsin
  Ca2+. If threshold 1 fails for trypsin, the RMSD is recomputed on protein
  C-alpha atoms on both sides and both results are reported; the failure
  stands as a failure of the command as written.
- At 2.5.7 the control's Rg differed in 150 frames by up to 0.028 nm, because
  the periodic copy chosen for a distant benzene is not always the nearest.
  Threshold 1 applies to the control as to the others; if this recurs it is
  reported as a miss with that mechanism. That count came from a 1.0 nm box
  and is not expected to carry over to the 2.0 nm one.
- Benzene can enter the L99A cavity. If it does in the control, threshold 3
  fails and the paper says the control did not stay unbound.

## How a divergence is read

A difference under matched criteria is a defect to explain. A difference
traced to the tools' published criteria, such as atom typing, is reported as a
finding with its mechanism named and the rule quoted from ProLIF 2.2.1's
source.

## Reported either way

Every per-frame maximum, every row's occupancy in both tools at both parameter
sets, the frames where the ligand sits in another periodic copy, the six CSVs
and the healed trajectories.

## Earlier result

2.5.4 runs, 2.5.7 analysis: RMSD within 6.1e-4 nm; Rg within 5.8e-7 nm for
the bound ligands, with 150 control frames differing by up to 0.028 nm; the
text reports harmonised rows above 5 pp as 4 in trypsin and 13 in T4, where
its tables show 5 and 12 (to be corrected in the paper); neither tool recorded
any interaction at a cavity residue in the control.
