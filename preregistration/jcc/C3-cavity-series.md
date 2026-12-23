# C3: T4 lysozyme L99A, L99A/M102Q and wild type with benzene

## Question

Given one Config naming three systems and three seeds, does the framework
separate the wild type, which lacks the cavity, from the two cavity variants?

## Design

- 181L (L99A with benzene). Three systems from that one deposition by the
  framework's mutation machinery: L99A as deposited; L99A/M102Q
  (`mutations: [M102Q]`); and `mutations: [A99L]`, called the wild type, or
  the pseudo-wild type if 181L carries the cysteine-free background, which
  the setup-only check reads from residues 54 and 97. Benzene
  from its chemistry file, pose from the structure; pH 7.0, 0.15 M NaCl,
  2.0 nm padding, a rhombic dodecahedron, as in the earlier runs.
- **Step 1, setup only**, `setup.random_seed: 1` for each system.
  Config: `configs/C3-setup.yml`. Each prepared ligand goes through
  `check_ligand_mappings`.
- **Step 2**, `setup_from` each prepared system: seeds 31, 32 and 33, 0.5 ns
  NVT, 1 ns NPT, 30 ns production. Config: `configs/C3-runs.yml`, which gives
  each system its own `simulation.setup_from` naming that system's member of
  step 1. A system refused in step 1 has nothing to run.

## Predictions

1. **The wild type is refused at setup**, before any dynamics, with a clash
   between benzene and the rebuilt protein named by atom pair and distance.
   2.6.1's refusal (`setup.ligand.clash`) states the number of heavy-atom
   pairs closer than 0.15 nm and the closest distance, not the pair; the
   setup-only check names the closest pair by atom from setup's own files
   (`setup/prepared.pdb`, `setup/input.pdb`) and requires its distance to
   agree with the refusal's within 0.002 nm. (Amended before any run: step 1
   is where this prediction is tested.)

   Since 2.6.0 the repair that builds Leu99 keeps a supplied ligand in
   place, unless an ion is kept beside the ligand; then the protein and
   those ions are repaired without it, as in the earlier runs. The wild
   type's setup record says which (`parameters._retained_pdb`). With the
   benzene present, the repair's separation of built atoms that overlap
   another atom can move Leu99 away from it. The earlier refusal was at
   0.146 nm against the 0.15 nm threshold, a margin of 0.004 nm, so this
   change can decide the outcome. (Amended before any run.)
2. **The benzene stays in the cavity** in all six L99A and L99A/M102Q runs:
   in at least 95% of the frames of the last 15 ns, the ligand RMSD in
   `ligand_rmsd.dat` (from production frame 0, after a protein C-alpha fit,
   symmetry-corrected) is below 0.5 nm. The earlier 0.27 nm was measured from
   the deposited pose, so the two numbers are not the same quantity. A count of frames rather than a mean,
   so an exit and a return cannot average out. The cavity is about 0.7 nm
   across and a ligand that leaves it moves by more than 1 nm; the cutoff was
   set knowing the earlier values near 0.27 nm.

If the wild type is not refused, prediction 1 has failed: a Config for its
three seeds, the same settings as `C3-runs.yml`, is committed before they run,
and the paper reports what they show.
Config: `configs/C3-wildtype-runs.yml`. A wild-type run that fails is
reported as it failed, with its error; it is not prepared or run again with
other settings.

Step 1 (12-20, 2.6.1): the wild type was not refused, so prediction 1 has
failed. Its closest heavy-atom pair, named from setup's files, is benzene C3
to Leu99 CD2 at 0.1506 nm; the benzene was present during the repair, and
181L's two chloride ions were discarded. Its three seeds run as above.

## Reporting rule

No ranking between L99A and L99A/M102Q is claimed. A 30 ns bound-state run
measures how a ligand sits in a pocket it occupies, not the binding free
energy the two variants differ in.

## Reported either way

The wild type's setup message and distance; per seed and variant the ligand
RMSD, the cavity residue occupancies (Ala99, residue 102, Val87, Val111,
Leu118) and their between-seed spread.

## Earlier result

From a release before 2.5.7, each seed prepared separately: the wild type
refused at setup in all three seeds (closest pair 0.146 nm); ligand RMSD
0.271 +/- 0.008 nm (L99A) and 0.277 +/- 0.003 nm (M102Q).
