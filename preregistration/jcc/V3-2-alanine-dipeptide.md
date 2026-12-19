# V3 arm 2: alanine dipeptide, metadynamics against an unbiased reference

## Question

Does a well-tempered metadynamics run on phi and psi recover the relative free
energies of alanine dipeptide's basins in water, judged against unbiased
sampling of the same prepared system?

## Design

- Alanine dipeptide (ACE-ALA-NME) from a PDB file, TIP3P with no added
  salt, as in the earlier run, 2.0 nm padding,
  the automatic force field (`amber-openff`, which for a peptide alone is
  ff14SB with TIP3P), 300 K, 1 bar, 2 fs, prepared once with `setup.random_seed: 1`
  (`configs/V3-2-prepare.yml`).
- **Metadynamics:** one run, `setup_from` that preparation, well-tempered on
  phi and psi through the `metadynamics.variables` block, 100 ns of
  production, the earlier run's hills (height 1.2 kJ/mol every 500 steps,
  width 0.35 rad, bias factor 15),
  `simulation.random_seed: 1`.
  Config: `configs/V3-2-metadynamics.yml`.
- **Reference:** five unbiased runs, `setup_from` the same preparation, 200 ns each, a frame every 1 ps (500 steps), seeds 21 to
  25. Config: `configs/V3-2-reference.yml`. Per-frame phi and psi from
  `dihedrals`.

## Basins

Regions of the (phi, psi) plane in degrees, psi on (-180, 180]:

| Basin | phi | psi |
|---|---|---|
| PPII | -110 < phi < 0 | psi > 50 or psi <= -120 |
| beta | -180 <= phi <= -110 | psi > 50 or psi <= -120 |
| alpha-R | -180 <= phi < 0 | -120 < psi <= 50 |
| alpha-L/C7ax | 0 <= phi < 180 | -90 < psi <= 120 |

The phi boundary between PPII and beta lies midway between the minima the
earlier surface placed at -71 and -148 degrees; the regions were drawn knowing
those positions. Points in no region are left out, and their fraction is
reported, as is the population at phi > 150.

## Statistics

Computed by `scripts/v3_basins.py`. For each basin X, dG_X = -kT ln(P_X / P_PPII):

- **Reference:** P_X is the fraction of frames in X, per run. The estimate is
  the mean over the five runs, with SE_ref = SD/sqrt(5).
- **Metadynamics:** P_X is the sum of exp(-F/kT) over the grid cells whose
  centres lie in X, with F the surface `metad_surface` builds from the hills,
  and the repeated point at +-180 degrees counted once. The plan said a
  reweighted surface; on the biased coordinates themselves the hills give
  the free energy directly, PLUMED having written each well-tempered height
  already scaled by gamma/(gamma - 1). The script reads which axis is phi
  from the run's `plumed.dat`.

## Determined basins

A basin is determined by the reference only if every run enters it at least
10 times, an entry counted from the core of another basin to its own core,
each core being the region shrunk by 10 degrees on every side, and only if
2 x SE_ref <= 2.5 kJ/mol. Otherwise it is reported as not determined.

## Threshold

For each determined basin among alpha-R, beta and alpha-L/C7ax:

**Pass: |dG_metad - dG_ref| <= max(1.0 kJ/mol, 2 x SE_ref).**

The arm passes if every determined basin passes; a basin not determined is
neither a pass nor a fail. The metadynamics run is one realisation with no
standard error of its own, so the tolerance uses SE_ref alone, which is
stricter than combining two errors and a departure from the plan's "two
combined SEs". With five runs, 2 x SE_ref covers about 88% of a t
distribution on 4 degrees of freedom, not 95%; the 1.0 kJ/mol floor is the
working tolerance for most basins. Its convergence band is reported beside
it and is not counted as an error. The test applies whether or not the
surface passes its gates.

## Reported either way

The three differences, each reference run's values and entry counts, and the
2.6.1 verdict on the surface: accepted when `refused` is null, with each gate
(hill widths explored, single minimum, drift, recrossings in each dimension,
hills flattened).

## Earlier result

The 2.5.7 surface alone: alpha-R 2.5, beta 4.0 and alpha-L 7.7 kJ/mol above
PPII. These are minimum-to-minimum differences, not the region integrals
registered here.
