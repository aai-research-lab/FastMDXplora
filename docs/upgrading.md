# From 2.6.1 to 2.6.2

2.6.2 corrects cases where 2.6.1 ran, recorded or reported something other
than what was asked for. No setting's default changed.

```bash
conda update -c conda-forge fastmdxplora
```

or `pip install --upgrade fastmdxplora`.

## If you have results from 2.6.1

Most studies need nothing. A script reads the records of every study in a
folder, changes nothing, and names each study that one of the rows below may
concern, with the row's number:

```bash
curl -O https://raw.githubusercontent.com/aai-research-lab/FastMDXplora/v2.6.2/scripts/check_261.py
python check_261.py "/path/to/my studies"
```

Run it with the Python that has FastMDXplora installed. Every metadynamics and
umbrella study is named (rows 10 and 12): those are analyzed again and nothing
is simulated. The script cannot see rows 17 and 19, nor the bullets under a
table.

### Run the study again

| | Your study | What 2.6.1 did | What to do |
|---|---|---|---|
| 1 | Its structure has a modified residue in a chain: selenomethionine, a phosphorylated or methylated residue | Setup could remove it with the ligands and ions, and leave the chain one residue short, or rebuild it at a guessed place | Prepare and run again. 2.6.2 replaces selenomethionine and methylated lysine where they are and says what is lost. It refuses a phosphorylated residue until you say what to do, and any residue it knows no replacement for |
| 2 | You gave a ligand as a file, without `ligand_name` or with a name the structure does not hold | The deposited ligand was removed and yours started at the coordinates in its file, which may be far from the site | Prepare and run again with the residue's name in `ligand_name` |
| 3 | Metadynamics or a steered pull, with a setting that the block does not have: `height` for `height_kjmol`, `kappa` for `force_constant` | The setting was not used and the default ran, while the record and the report gave your value | `simulation/plumed.dat` says what ran. Quote that, or run again |
| 4 | It names a pressure in atm and another in bar | The pressure in bar ran | Take one of them out, and run again if the pressure matters to your result |
| 5 | Umbrella windows started from a pull, in a study that also names its prepared system (`simulation.setup_from`) | Every window began from the one prepared structure, not from the pull | `fastmdx explore -c STUDY/resolved_config.yml --output STUDY --rerun-window 0 1 2`, with the numbers of all its windows. The pull is not run again |
| 6 | An umbrella study swept over several values | One free energy, from the last value's windows alone | Run each value as a study of its own, or [recombine each from its runs](studies.md#one-free-energy-for-each-value) |
| 7 | `friction_per_ps: 0` | It ran with no thermostat, and the report gave the temperature asked for | Run again with a friction, 1 for most studies |
| 8 | It was started from the checkpoint file of a run at constant pressure (`simulation.resume_from`), without `ensemble` | It went on at constant volume | Run again with `ensemble: npt` |

- **You extended a study and gave another setting with the extension,** a
  temperature for example: it was not used. The extension ran as the study did,
  and its record says so.
- **From Python, you gave `options=` beside a config:** they were not used. 2.6.2
  refuses the two together.

### Analyze the study again

Unless a row says otherwise: `fastmdx analyze --output STUDY --rerun`, then
`fastmdx report --output STUDY --rerun`. Nothing is simulated.

| | Your study | What 2.6.1 did | What changes |
|---|---|---|---|
| 9 | It was run from another study's `resolved_config.yml` | It was simulated, then analyzed from the first study's trajectory | Every analysis. **Name its own trajectory:** `fastmdx analyze --output STUDY --rerun --trajectory STUDY/simulation/production.dcd`. For an extended study, that is `STUDY/joined/production.dcd`. Without it the first study's is read again |
| 10 | Metadynamics | A frame's weight was worked out from an offset read between 200 times, a variable read between the rows PLUMED wrote, and sometimes a hill not yet laid. The free energy surface could be made before the last hills were written | Reweighted averages, most where frames were saved between PLUMED's rows. The surface, by under 0.1 kJ/mol where every hill was there and by several where not. It is made again from `HILLS`, and the report says how far it moved |
| 11 | Umbrella sampling at a temperature given in a system's own block, or by a sweep of one value | The free energy was worked out at the study's temperature, 300 K if none was given | The free energy, its barriers and its differences, about by the ratio of the two temperatures |
| 12 | Any other umbrella sampling | The curve's zero could be taken from an end bin that a single sample filled | The whole curve, by one constant. Barriers, differences along it and binding free energies do not move, nor does the curve plotted along a distance |
| 13 | `coordination_number` with `cutoff: rdf`, or a first peak quoted from `rdf` | The tallest peak was taken for the first shell | The count. One within a cutoff that you gave does not change |
| 14 | An analysis length in ångström: `sasa.probe_radius: 1.4`, `hbonds.distance_cutoff: 3.5` | It was read in nm | Correct it in `STUDY/resolved_config.yml` first: 0.14, and 0.25 from the hydrogen to the acceptor. Until then the analysis is refused |
| 15 | You gave a ligand as a file that is not named for its residue: `hit1.sdf` for `BNH` | The analyses guessed the ligand's bonds and charge from its coordinates, and could leave out its salt bridges. The simulation used your file | `pl_interactions`. The ligand's chemistry is read from the file you gave |

### Write the report again, or only know

| | Your study | What 2.6.1 did | What to do |
|---|---|---|---|
| 16 | You keep a `fastmdx-defaults.yml` | `analyze -c` and `report -c` recorded FastMDXplora's own defaults over yours: a study that ran at 310 K was recorded at 300 K | `fastmdx report --output STUDY --rerun` puts the record right |
| 17 | It was stopped, and not carried on | The report and its Methods gave the length planned as the length run | `fastmdx resume STUDY` carries it on, or write the report again |
| 18 | You sent somebody `report/project_bundle.zip`, or published a data deposit from the Files page | Both named your home folder and your computer, and could hold your tags and your note. The bundle could hold your conversations with the Agent | Write the report again before you send a bundle, and prepare a deposit again before you publish it |
| 19 | Replicas at constant pressure | The barostat's random numbers did not follow the seed, so replicas began with the same volume moves | Nothing. They fell out of step within a few moves in the runs tried. A constant-pressure run repeated in 2.6.2 does not follow the 2.6.1 run step by step |

- **You ran a study again with `--force-overwrite` or `--rerun`, and keep a
  `fastmdx-defaults.yml`:** your defaults were left out of that run. Its record
  says what it ran at.
- **`simulation.random_seed: 0`** gave another run each time. Such a study cannot
  be repeated, though its report says that it can. Its results stand.

**Before you copy a Methods section into a paper,** write the report again. It
now says what biased a run as it ran, which mutations were made, which frames
were analyzed, and which residues and ions were kept.

## What you will notice first

- **The GUI opens from the address it prints,** which carries a key. A bookmark
  of the plain address shows a page that says so.
- **More is refused before a run starts,** with the setting to change: a ligand
  with no chemistry, a setting that a biased run does not have, an analysis
  length in ångström, a pull that could not start an umbrella's windows.
- **`fastmdx resume` and an extension exit 1** where an analysis that the Config
  names failed. They exited 0.
- **An interaction's occupancy** has an error only where the contact was seen to
  form 10 times or more. It was 2.

## Corrected after it

2.6.3 corrects cases that 2.6.2 shares with 2.6.1. Analyze again where one is
yours: `fastmdx analyze --output STUDY --rerun`, then
`fastmdx report --output STUDY --rerun`. The first two cases have to be run again.

**Run again**

- **A study of several runs that was stopped, moved or renamed, and resumed while
  another study stood at its old path:** a run that had not finished could be run in the
  other study's system, with no word. For umbrella windows,
  `fastmdx explore -c STUDY/resolved_config.yml --output STUDY --rerun-window 1 2`, with
  the numbers of the windows run after the move. Where the two systems have different
  numbers of atoms, `fastmdx report --output STUDY --rerun` names them, with this command.
  Make any other such study again.
- **A selection of a bias or a restraint names a residue that starts with a digit,
  without quotes, beside something else** (`name CA or resname 1N1`): the residue was
  left out, and the bias or the restraint acted on the rest alone. Write
  `resname '1N1'`. A bias on a ligand named by `ligand_name` stopped the run instead.

**A study with a ligand**

- **Its ligand's name starts with a digit** (1N1, 7VF): its own analyses failed, and the
  radius of gyration and the other analyses of the solute left it out, with no word.
- **Its ligand has a charged group,** a phosphate or a sulfate above all: the group
  was counted once as a whole and again for each of its charged atoms. A salt bridge
  had two or three rows, and beside an arginine its occupancy could be up to six
  times too high. An amidinium's was hardly changed.
- **The ligand lies near the first or the last residue of a chain:** the charge at a
  chain's end was not looked for in salt bridges and cation-pi contacts.
- **You quoted a probability of going from one binding mode to another:** most rested
  on one change. It is given now only where the mode was left ten times or more.

**Several runs**

- **A sweep with several runs at one value, such as seeds:** the report's sentence
  on the trend compared one run at the lowest value with one at the highest, and the
  pages set one run against another. Without 2.6.3, compare the means of the runs at
  each value by hand.
- **One structure prepared two ways in one study, each run with several seeds:** all
  of the runs were taken for replicas of one another and averaged.

**DNA or RNA**

- **Prepared here, in a box not much larger than the strand:** the strand could be
  torn apart as it was made whole, and its radius of gyration was wrong.
- **From a file of your own whose first and last residues are named DA5 or RA3, or as
  CHARMM names them (ADE):** hydrogen bonds were missed too.

**A trajectory of your own**

- **Two chains with no mark between them, as in every GRO file:** they were read as one
  chain. Where they lay in different copies of the box, the radius of gyration, the RMSD
  and the surface could be of the two apart (1.45 nm for 1.11 in one case). One end-to-end
  distance was given for both.
- **GROMACS or CHARMM named its residues its own way** (LYSH, CYSH, HISA, HISB, ASPP,
  GLUP, LSN): those residues were not counted as protein, so the radius of gyration,
  the surface and the hydrogen bonds left them out. HISD, HISE, HISH, CYS2, ASH and
  GLH were counted, with no bonds, so their hydrogen bonds and torsions were left
  out. Without 2.6.3, give a topology that has the usual names (LYS, CYS, HIS).
- **A GRO file with a ligand that holds chlorine or bromine, or with ions in the
  selection:** the halogens were read as carbon and boron, and sodium as nitrogen.
- **It was written without its hydrogens:** 0 hydrogen bonds was given as a result.
- **It was fitted onto a reference before you gave it:** its chains and its ligand
  could be moved apart by a box that no longer fitted them.
- **Its own times go back or skip,** two runs in one file for example: the errors were
  counted as if it were one even run, with no word. 2.6.3 warns.

**A mean that loses its error.** Where the run was somewhere else until just before
the frames averaged, 2.6.3 gives the mean and no error, and says why. The error given
before was many times too small in runs that change state once or twice.

Everything that changed is in the
[CHANGELOG](https://github.com/aai-research-lab/FastMDXplora/blob/main/CHANGELOG.md).
