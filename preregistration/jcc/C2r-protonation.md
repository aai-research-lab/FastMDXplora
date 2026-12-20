# C2r: charged and neutral benzamidine in trypsin, by preparation

## Question

Does the protonation state of benzamidine change how it binds trypsin, judged
across independent preparations rather than across seeds of one?

## Design

- 3PTB with its structural Ca2+, pH 7.4, the pose from the structure.
- Two arms differing in the chemistry file only: `BEN_amidinium.sdf` (+1) and
  `BEN_neutral.sdf` (0), made by `scripts/make_benzamidine_arms.py`.
- **Three preparations per arm**, `setup.random_seed` 1, 2 and 3, as
  `c2r-<arm>-p1` to `p3`. They share the deposited heavy atoms; the seed sets
  where hydrogens and ions are placed and the starting velocities. They
  therefore measure how much the choices setup randomises move the result,
  not independent structures, and the paper says so. Each preparation's
  `setup/solvated.pdb` must differ in SHA-256 from the other two of its arm;
  a preparation that matches another is replaced by one with seed 4, then 5.
  The hashes and atom counts are reported. The arms are not paired by seed.
- Before any run, `check_ligand_mappings` on each preparation must return
  `verified` or `agrees` for the ligand; any other status stops that arm.
- **Two seeds per preparation**, `simulation.random_seed` 11 and 12, through
  `setup_from`: 0.5 ns NVT, 1 ns NPT, 100 ns production, a frame every 10 ps
  (5,000 steps). 12 runs, 1.2 us. Configs: `configs/C2r-*.yml`.
- Solvent padding 2.0 nm, 2.6.1's default, stated in each preparation's
  Config; the earlier 2.5.7 runs had 1.0 nm (see the README).

## Definitions

- **Contact at a residue:** a hydrogen bond, in either direction, between the
  ligand and any atom of the residue, by `pl_interactions`' rule (donor to
  acceptor 0.35 nm, angle 120 degrees). The same rule applies to both arms; a
  salt bridge needs a charged ligand, so it cannot be compared across them and
  is reported separately.
- **Episode:** a maximal run of consecutive saved frames with the contact.
- **Dwell time:** frames with the contact x the saving interval / episodes,
  the mean time a contact lasts once formed. It is set by how often the
  contact breaks; occupancy depends also on how often it forms. A run whose
  contact never breaks has a dwell time cut off by the run's length, which
  understates it.
- **Memoryless reference:** a contact present in independent frames at the
  same occupancy p would last interval / (1 - p). The ratio of the dwell time
  to it is reported beside each dwell time, without a threshold, so a reader
  can see how much of a long dwell time occupancy alone would give.
- 2.6.x counts hydrogen bonds by a stricter rule than 2.5.7, so the earlier
  numbers are a direction, not values to repeat.

## The unit

The preparation: each observable's value is the mean over its two seeds, so
each arm gives three values.

## Predictions, charged against neutral

| | Observable | Predicted |
|---|---|---|
| P1 (primary) | Asp189 contact occupancy | charged higher |
| P2 | Asp189 dwell time | charged longer |
| P3 | Ligand heavy-atom RMSD from the deposited pose, protein C-alpha fit, symmetry-equivalent atoms matched | charged lower |
| P4 | Protein-ligand hydrogen bonds per frame, by `pl_hbonds` (Wernet-Nilsson) | charged more |
| P5 | Gly219 dwell time | charged longer |

All five are computed by `scripts/c2r_test.py` from the runs and from A9's
table, after it checks the design: twelve runs, three preparations of two runs
in each arm. P3 is measured against the deposited pose, held in each preparation's
`solvated.pdb`, rather than against the first production frame, because a
ligand that shifts during equilibration has already moved by frame 0.

Contacts per frame and Ser190 are reported with no prediction; at 2.5.7 the
first did not separate the arms and the second overlapped.

## Test

A prediction is **supported** when all three charged values lie beyond all
three neutral ones in the predicted direction; a tie counts as overlap. With
three against three this is the exact one-sided permutation test at
p = 1/20, the smallest p this design can give. Each prediction is reported on
its own and no joint claim is made: across five, the chance that at least one
is supported by chance alone is about 0.23.

Beside each, the paper gives the difference of the arm means over
preparations, with its standard error from the preparations' spread, without
a threshold.

## The episode claim

The claim: at Asp189 and at Gly219 a charged ligand's contact, once formed,
holds longer than a neutral one's, however reasonably the episodes are
counted. A9 recounts every run with `scripts/episode_sensitivity.py`, which
reruns the interaction rules with the cutoff moved: 36 settings, three
cutoffs (each rule's default and 0.05 nm either side) x four strides (1, 2,
5, 10) x three join rules (none, breaks of one frame, of two).

- **A setting separates** a residue when the three charged preparations'
  dwell times all lie above the three neutral ones. A charged preparation
  with no episode fails the setting. A setting at which a neutral preparation
  never forms the contact has no neutral dwell time: it is listed and left
  out.
- **The claim stands for a residue** only if every setting left in separates
  and at least one is left.
- **It is withdrawn for that residue** if any one setting fails that.
- **It is not made at all** if the default setting does not reproduce every
  run's own table, or if the recount's settings are not the 36 registered.

The paper states the smallest ratio of the shortest charged to the longest
neutral dwell time over the settings where both exist, the episode counts and
the memoryless ratios, with no threshold on any.

## Reported either way

Per run and per preparation: the five observables, episode counts, salt
bridges, contacts per frame, Ser190,
the atom pairs behind each Asp189 contact, the errors each run withheld and
why, how many of the Ca2+ site's four crystallographic oxygens (Glu70 OE1,
Asn72 O, Val75 O, Glu80 OE2) stay within 0.30 nm (from `c2r_test.py`), and
the prepared atom counts and hashes.

## Earlier result

2.5.7, three seeds from one preparation per arm: Asp189 occupancy 99.85 to
100.0% against 17 to 46%, in 1 to 4 episodes against 139 to 361; Gly219
episodes 17 to 39 against 183 to 272; ligand RMSD 0.059 to 0.100 nm against
0.131 to 0.381 nm; hydrogen bonds 2.8 to 3.6 against 1.0 to 1.5 per frame.
