# Studies beyond a box of water

A soluble protein in water is the default. This page covers the rest: holding
parts of a system still while the solvent equilibrates, putting a protein in a lipid
bilayer, three ways of biasing a run along a coordinate you name, and what the
software says when a run fails.

Each is a setting on the `setup` or `simulation` block of a
[Config](config.md), so each is available from the [GUI](gui.md), the
[CLI](cli.md) and the [API](api.md) without anything further. The three biasing
methods take a **block** of settings rather than one value, so they are
written as a block: in a file, in the GUI's box (one setting per line, exactly
as it appears in a file), or as YAML to `--simulate-umbrella`,
`--simulate-steered` and `--simulate-metadynamics`.

---

## Restraints

A structure that has just been minimised is not at equilibrium. Heating it lets
the solvent find its arrangement, and it also lets the solute move: side chains
relax into the space crystal packing left, a ligand drifts out of the
crystallographic pose, lipids thin around a protein that has not yet found its depth.

The conventional remedy is to hold the solute while the solvent equilibrates
around it, and then let go in stages.

```bash
fastmdx explore --system 181L \
  --simulate-restrain "protein and not element H" \
  --output runs/lysozyme
```

That is the short form and it is what most equilibrations want: position
restraints on the given selection at 1000 kJ/mol/nm², released through 500 and
100 to zero as equilibration proceeds. On a solvated peptide, heavy atoms move
about a sixth as far under restraint as free.

The long form takes a list, and four kinds are available:

```yaml
simulation:
  restrain:
    - kind: position
      selection: "protein and not element H"
      force_constant: 1000.0        # kJ/mol/nm²
    - kind: distance
      selection: "index 412 1055"
      force_constant: 500.0
      target: 0.35                  # nm
    - kind: torsion
      selection: "index 12 13 14 15"
      force_constant: 50.0          # kJ/mol/rad²
  restraint_release: [1000, 500, 100, 0]
```

Position and distance restraints are in kJ/mol/nm²; angle and torsion are in
kJ/mol/rad². The units differ because the coordinate does, and one number for
both is how an angle restraint ends up a thousand times too weak.

Each restraint keeps its own force constant. The ladder in `restraint_release`
is in kJ/mol/nm² and is what a restraint given no force constant runs at (the
short form above); one with its own is stepped down in the same proportions,
so the distance above runs at 500, 250, 50 and 0, and the torsion at 50, 25, 5
and 0.

A distance, angle or torsion with **no `target`** is held where it is in the
prepared structure, the one position restraints hold to (minimisation runs
with the restraints on), and the value it was held at is recorded with the
run. In a periodic box every separation is the nearest image, as the forces
compute it. A target is in nm or radians; one outside what the coordinate can
be (an angle of 109.5, meant in degrees) is refused.

A `restraint_release` other than the default cannot be given with
`restrain_production`: kept through production, the restraints are never
stepped down.
An angle or torsion takes its atoms in the order an `index` selection writes
them ("index 8 6 4" has its apex at atom 6); any other selection is a set and
comes in index order.

### What a restraint is, and is not

Each is a spring rather than a wall, and every kind is written in one form:
E = k x² with **no factor of one half** (the form AMBER and CHARMM use), x
being the departure in nm or radians; a torsion is 2k(1 − cos x), the same
near its target and continuous across π. GROMACS and PLUMED write ½ k x², so
the same spring has twice the k there: GROMACS's usual 1000 kJ/mol/nm² is 500
here. This package's umbrella and steered windows follow PLUMED. A
constrained atom cannot move; a restrained one can, and the restraint says
what it cost.

**They are released before production.** A biased production run samples the
bias, and quantities of flexibility computed from one (RMSF, clustering,
dimensionality reduction) describe the restraint as much as the system.
Keeping them is possible with `restrain_production: true`, which holds them
at their full force constants from the first step to the last (letting go
during equilibration only to take hold again when production starts is the
sudden change the ladder exists to avoid), logs what it costs and records it
with the results, so a reader comparing that trajectory against a free one
can tell which they have. Otherwise production is free whatever the ladder's
last step.

### Two refusals

A selection matching **no atoms** stops the run. A restraint on nothing holds
nothing, and a run that applied it silently would look restrained and not be.

A distance, angle or torsion restraint with **no force constant** stops the
run. There is a conventional value for holding heavy atoms in place and there
is none for a distance, and inventing one would be inventing the strength of a
bias.

---

## Membrane systems

A membrane protein simulated in water is not the protein: the hydrophobic belt
that sits in the bilayer is exposed to solvent and the helices splay. So it has
to be built as a membrane system.

```bash
fastmdx explore --system 1AFO \
  --setup-forcefield amber14 \
  --setup-membrane POPC --setup-membrane-orient \
  --simulate-restrain "protein and not element H" \
  --output runs/glycophorin
```

That is a membrane protein from a PDB identifier to a finished report in one
command. Seven lipids are available (POPC, POPE, DLPC, DLPE, DMPC, DOPC and
DPPC) and OpenMM packs the bilayer, so no external packing tool is needed.

### Placement, the barostat, and checking the bilayer

OpenMM builds the bilayer in the xy plane and takes the protein's frame as it
is, so the protein is placed first: an OPM file keeps OPM's frame, and
`setup.membrane_orient` rotates anything else onto a membrane normal fitted
from where its lipid-facing surface is apolar. The fit was checked against
OPM's orientations for 65 membrane proteins. A structure that is not a
membrane protein, or one lying on its side with nothing said about it, is
refused. The barostat is the membrane one, chosen from the topology, and three
analyses characterise the bilayer itself: area per lipid, thickness and chain
order.

[Membrane proteins](membranes.md) has all of it: which lipid at which
temperature, the four ways a protein is placed, what is refused, how long to
equilibrate, and what to compare the bilayer against.

---

## The collective variables

The `umbrella`, `steered` and `metadynamics` blocks share one
collective-variable layer, so a variable is named the same way whichever method
biases it. **Nine** are available.

Choosing one is the decision every biasing method turns on. Metadynamics fills
the free energy landscape along whatever you bias and reports a free energy as
a function of it. If the variable does not distinguish the states that matter
(if two genuinely different arrangements share a value) the surface converges
and describes something that is not the system. It does not announce itself,
and running longer does not fix it.

So each variable states what it does **not** separate:

| variable | separates | does not separate |
|---|---|---|
| `ligand_rmsd` | bound from unbound, one pose from another | two unbound arrangements at the same distance |
| `ligand_distance` | depth of binding along one direction | leaving by one route from leaving by another |
| `distance` | separation of two groups | arrangements putting the centres equally far apart |
| `coordination` | bound from unbound, without breaking when the ligand rotates | one close contact from several distant ones, which is the price of that robustness |
| `torsion` | rotameric states of one bond | anything coupled to that bond |
| `angle` | a hinge open from a hinge closed | the two ways of reaching the same angle: an angle has no sign, and a torsion does |
| `radius_of_gyration` | folded from extended | a correct fold from a compact wrong one |
| `membrane_depth` | how deeply something sits in a bilayer, against the bilayer's own centre | the two leaflets, unless the sign is kept, or headgroups from passage through them |
| `q` | folded from unfolded, through hundreds of contacts at once rather than one distance | two structures keeping the same contacts in a different arrangement, and anything the reference does not contain |

`coordination` is the second most used variable after `distance`.
`membrane_depth` is defined against the bilayer's own centre rather than a
fixed plane: a membrane drifts, and depth against a fixed plane becomes depth
against nothing. `q` is biased over exactly the contacts the
[`qvalue` analysis](analyses.md) counts, so the coordinate a surface is plotted
along is the one the run reports.

Which selections each variable needs is in
[Selections in a Config](selections.md#what-a-biased-coordinate-is-defined-between).

---

## Metadynamics

PLUMED can express almost any enhanced-sampling scheme, and the cost of that is
a language to learn before running the commonest one. Most metadynamics on a
protein-ligand system biases one of a handful of things, and those do not need
a language:

```yaml
simulation:
  metadynamics:
    collective_variable: ligand_distance
    site_selection: "resid 84 to 121 and name CA"
    sigma: 0.05
    walls:
      upper: 2.5          # nm; see "Bounding where the ligand goes"
```

The block becomes PLUMED input, written to `metadynamics.plumed` beside the
results (with `plumed.dat`, the resolved script actually attached to the run,
next to it) and the existing PLUMED integration runs it. Anything more elaborate is still
written by hand and passed as `plumed`: this is a shorter path to the common
case, not a replacement for the general one.

Runs are **well-tempered by default.** Plain metadynamics deposits at full
height forever, so the bias never converges and no free energy is recoverable.

`sigma` (the hill width) has **no default and is refused if missing.** It
should be about the size of the fluctuations within a single state: around
0.05 nm for a distance or an RMSD, around 0.35 rad for a torsion. There is no
value that is right for an arbitrary coordinate, and a wrong one either smears
the surface flat or never fills it.

The collective variable and the bias are written to `COLVAR` every deposition,
because a run whose convergence cannot be checked has not estimated a free
energy.

**The bias is kept on a grid wherever the variable has a real bound.** Without
one, PLUMED adds up every hill deposited so far at every step, and a long run
slows without end: on one torsion run, the slowing timed over its first
8,000 hills puts 100 ns at about 19 hours, against about 7 on a grid.
A grid only works if the variable can never leave it, since PLUMED stops the
run when it does, so the bound has to be one the variable cannot cross:

| Variable | Grid |
|---|---|
| `torsion` | −π to π, periodic |
| `angle` | 0 to π |
| `q` | 0 to 1 |
| `coordination` | 0 to the number of pairs |
| `distance`, `ligand_distance` | 0 to the longest separation the minimum image allows in the cell (a cube's half diagonal), a tenth larger, set from the cell equilibration leaves |
| `membrane_depth` | ± half the cell's height, a tenth larger, in a rectangular cell |
| `ligand_rmsd`, `radius_of_gyration` | none: nothing bounds them |

A distance is computed by the minimum image, so the periodic cell bounds it,
and the tenth covers any growth of the cell under pressure. A grid that would
need more than two million points is left out. Walls do not count as a bound:
they are restraints, and a soft one is crossed. The grid is in `plumed.dat`.

### Bounding where the ligand goes

A run biasing a ligand's distance will, given time, push the ligand out into
bulk solvent. There the landscape is flat and the accessible volume effectively
infinite, so the bias fills a basin that never fills and the run never comes
back to the question. Such a run is not wrong so much as unfinishable, and
FastMDXplora refuses to start one: `ligand_distance` and `ligand_rmsd` need a
bound, or `unbounded: true` to say you meant it.

**A wall** bounds how far:

```yaml
    walls:
      upper: 2.5           # nm
      kappa: 1000          # kJ/mol/nm², how hard it pushes back
```

**A funnel** bounds *where*, and that is the difference that matters for a
binding free energy. A flat wall still lets the ligand explore a whole shell of
unbound positions at that distance, so the unbound state has no defined volume
and the absolute free energy has no reference. A funnel gives it one: a cone
over the binding site mouth, narrowing into a cylinder out in the solvent.

```yaml
    funnel:
      axis_selection: "resid 210 to 214 and name CA"   # out towards solvent
      alpha_rad: 0.55              # the cone's half-angle
      switch_distance_nm: 1.5      # where the cone becomes a cylinder
      cylinder_radius_nm: 0.1
```

**The axis has to be given.** It is the direction the ligand leaves by, and
nothing here can work that out from the structure: a funnel pointed the wrong
way blocks the exit instead of following it. Pick atoms on the far side of the
exit channel from the site.

The funnel is built from `COM`, `DISTANCE`, `CUSTOM` and `UPPER_WALLS`, so it
needs only a standard PLUMED rather than the optional FUNNEL module. The
generated input is in `metadynamics.plumed`, and reading it is the way to check
the geometry is what you meant.

### Two variables at once

A `variables` list of exactly two entries biases both under one deposition,
which is what makes the result a surface rather than two profiles. Each entry
takes the same keys a single-variable block does:

```yaml
metadynamics:
  variables:
    - collective_variable: torsion
      selection: "index 4 6 8 14"
      sigma: 0.35
    - collective_variable: torsion
      selection: "index 6 8 14 16"
      sigma: 0.35
  height_kjmol: 1.2
  pace_steps: 500
```

Deposition settings given at the top level apply to both, because they describe
the hills and there is only one set of those. Each variable keeps its own
selections, its own `sigma` and its own walls.

**The surface is judged one dimension at a time**, on the free energy along
each variable with the other integrated out. That is the point of doing it that
way: a run can fill a torsion thoroughly while the distance it was also biasing
never left one basin, and a single verdict would either pass it (hiding the
stuck coordinate) or fail it, burying the good one. A refusal names the
dimension it is about.

Periodicity is per variable too. A torsion biased against a distance is
circular in one and not the other, and it is read from each variable's own
definition rather than from a single flag.

### What the analyses do with it

Every analysis still runs on a metadynamics trajectory, and every mean they
report is an average over the flattened ensemble rather than the real one. The
analysis phase corrects the ones a weighted average is meaningful for and
labels the rest: see
[Averages on a biased run](analyses.md#averages-on-a-biased-run).

### What PLUMED is still needed for

This covers well-tempered metadynamics on one or two of the nine variables,
with walls or a funnel. Beyond that, write PLUMED input and pass it as
`plumed`:

- **Three or more collective variables**: a surface across three coordinates
  is not something to read off a page, and this does not generate one.
- **Reweighting to a variable that was not biased**: averages over the biased
  run are corrected automatically, but projecting the free energy onto a
  *different* coordinate is PLUMED's job.
- **Multiple walkers**, path collective variables, and the rest of PLUMED.

The two mechanisms are the same underneath. `plumed` takes the script text
itself (which then travels inside the Config) or a path to a `.dat` file.

---

## Steered molecular dynamics

Some things do not happen on their own within reach of a simulation. Steered MD
attaches a spring to a coordinate and moves the anchor, dragging the system
whether or not it wants to go:

```yaml
simulation:
  steered:
    collective_variable: ligand_distance
    site_selection: "resid 84 to 121 and name CA"
    to: 3.0            # nm, where to pull it
    steps: 5000000     # over which the anchor travels
```

The same nine variables, resolved the same way.

**This gives a pathway and the work done along it, not a free energy.** The
work depends on how fast you pull: drag a ligand out in a nanosecond and most
of the work goes into pushing water aside and straining the protein, not into
breaking the interactions you meant to probe. A single fast pull
overestimates a barrier, sometimes by a great deal. Jarzynski's equality
recovers a free energy from an ensemble of pulls, but the average is dominated
by rare low-work trajectories, so it needs many repeats and converges badly
when the pulling is fast.

FastMDXplora reports the work and the pulling rate, and does not claim a free
energy from a steered run. The rate is said when the pull is prepared
("Steered pull prepared: ... (X per ns)", on the console and in
`fastmdxplora.log`; with `from` left out, from the anchor computed on the
structure the run starts from). `simulation/steered_work.json` records
`pull_rate_per_ns` only where `from` is given, and null where it is left out.

Leave `from`, where the pull starts, out unless you want the pull to start
somewhere else. Left out, it is computed from the
structure the run starts from, and computed again from the equilibrated state
just before production, so the anchor is where the system is when the force is
attached; if the second cannot be computed, the run says so and keeps the
first. A pull that begins somewhere the molecule is not spends its first part
hauling the system to the anchor and reports work that means nothing. A `from`
you give is used as given, and neither value is computed. Left out, it is
refused (`simulation.bias.parameter_missing`) where it cannot be computed: the
variable is not one read from coordinates alone (`distance`,
`ligand_distance`, `radius_of_gyration` and `torsion` are).

To check where a pull started, read `from` in `simulation/steered_work.json`,
the coordinate PLUMED recorded first, and, with `from` left out, the run's
`fastmdxplora.log`, where "Pull re-anchored at ... nm, computed from the
equilibrated state" gives the anchor production started from (or a warning
says it kept the first).

**A pull that seeds umbrella windows in the same Config** (a `steered` block
beside `umbrella`) needs `from` given, for now. Before any window runs, the
study checks the pull against the one prepared system its windows share, from
its topology alone, so a `from` left out there is refused
(`simulation.cv.selection_empty`) once that system is prepared and before
anything is simulated. Prepare it first with `fastmdx explore --config
study.yml --include setup`: it prepares the system, then stops with that
refusal and exit status 1, and the prepared system is saved and reused by the
next run.

Take the value on it: the first value of `pair_distance` over the same two
groups, with `--trajectory` and `--topology` both the prepared
`shared_setup/setup/topology.pdb` under the study's output (`LIG` is
`ligand_name`'s default):

```bash
fastmdx analyze --trajectory runs/study/shared_setup/setup/topology.pdb \
  --topology runs/study/shared_setup/setup/topology.pdb --analyses pair_distance \
  --options '{pair_distance: {selection_a: "resname LIG", selection_b: "resid 84 to 121 and name CA"}}'
```

A `from` given there is used as given and not computed again at production.
Or run the pull as a study of its own, where `from` is computed, with
`simulation.save_selection: all` (a seed is a complete set of positions), and
point the umbrella study at it with both `simulation.setup_from` and
`umbrella.seed_from` (see [Where the windows start](#where-the-windows-start)).

On a correct pull the work profile starts at zero and increases; work that goes
negative early is the anchor being in the wrong place.

**What a pull is genuinely good for is generating starting structures.** Pull
once, take frames along the way, and each is a window for umbrella sampling,
which does give a free energy, from equilibrium sampling at each position
rather than from work done in a hurry.

A run can be steered **or** biased with metadynamics, not both: they are two
ways of moving the same coordinate, and their forces would add.

---

## Umbrella sampling

A free energy along a coordinate, from equilibrium sampling at a series of
positions.

```yaml
systems:
  - system: 181L
simulation:
  duration_ns: 5
  umbrella:
    collective_variable: ligand_distance
    site_selection: "resid 84 to 121 and name CA"
    from: 0.4          # nm
    to: 2.0
    n_windows: 17
    force_constant: 1000
```

**Each window becomes a run.** They are scheduled by the same machinery that
runs a multi-system campaign, so `execution.workers` and `execution.devices`
place them exactly as they would separate systems.

With several cards, `devices: [0, 1]` pins one window per GPU. With one card,
`workers` on its own puts that many windows on it at once, and for umbrella
sampling that is usually worth doing: a window is a small system and one of
them rarely keeps a large GPU busy. Thirty windows of trypsin and benzamidine,
three at a time on one RTX 4090, ran at about 390 ns/day aggregate: a little
over 21 hours for a study that would otherwise have gone one window after
another. How many fit depends on the system and the card, so try two or three
on a short run and read the ns/day the log reports before committing a long
one.

```yaml
execution:
  mode: parallel
  workers: 3            # three windows sharing one GPU
  continue_on_error: false
```

### Overlap is what makes it work

Recombination stitches the windows' histograms together. Where two neighbours
never visit the same value there is nothing to stitch: the free energy on one
side cannot be placed relative to the other, and a curve continued across the gap
is interpolation presented as a result.

So overlap is computed and **a gap is reported rather than bridged**, naming
which windows and by how much. What closes a gap is more windows between them,
or a softer force constant so each wanders further. Sampling for longer does
not.

How much is enough is `minimum_overlap`, three per cent by default. That is
enough to stitch and it is thin: on a real study, pairs sharing seven per cent
passed while a reader might reasonably want fifteen. Raise it where the free
energy matters:

```yaml
    minimum_overlap: 0.15
```

The refusal states the threshold it applied, so a genuine gap can be told from
a strict setting.

The curve's interval comes from resampling each window's sampling, two hundred
times by default, and a binding free energy's with it. That determines an
interval to a few per cent and is the part of recombination that takes time:
on seventeen windows the curve took a twentieth of a second and its interval
fourteen seconds. `bootstrap_resamples` sets the count, fewer for a quick look,
more for a figure, 0 for the curve alone; the count used is in `pmf.json`.
The curve is zeroed at its lowest bin, which noise puts low, so the curve sits
about 0.7 of its error high; a barrier read off it also carries the bins'
width, which puts a narrow one low, so no direction is claimed for a barrier
(below). The interval has no
width at that bin, recorded as `pmf.uncertainty.zeroed_at`; the offset is said
in `pmf.uncertainty.zero` and `summary.barrier_zero`, not corrected, and
`pmf.uncertainty.resamples_left_out` counts the resamples empty there and so
left out of the interval.

```yaml
    bootstrap_resamples: 50
```

`force_constant` therefore has **no default**: it decides how far a window
wanders and so whether neighbours meet. Too stiff and they do not; too soft and
the system escapes towards the nearest minimum.

### When one force constant will not do

A restraint at `k` keeps a window within two sigma of its centre against a
free-energy gradient of `2·sqrt(k·kT)`, and no further. On a coordinate with a
steep stretch (a ligand leaving a salt bridge, a torsion crossing a barrier)
that number decides whether the windows there hold their centres at all:

| k (kJ/mol/nm²) | sigma (nm) | holds against |
| --- | --- | --- |
| 3000 | 0.029 | 173 kJ/mol/nm |
| 6000 | 0.020 | 245 |
| 13000 | 0.014 | 360 |

Raising it everywhere does not work, because sigma falls as `sqrt(kT/k)`: the
windows narrow, the overlap goes with them, and the study refuses for a gap the
stiffening opened. So `force_constant` takes a list as well as a number, one
per window, and `centres` takes the spacing those windows need:

```yaml
  umbrella:
    collective_variable: ligand_distance
    select_atoms: "resSeq 189 to 195 and name CA"
    centres: [0.40, 0.46, 0.51, 0.83, 0.86, 0.89, 0.91, 1.10, 1.16]
    force_constant: [3000, 3000, 3000, 13000, 13000, 13000, 13000, 3000, 3000]
```

Windows held at different constants recombine correctly (each window's bias is
built from its own) so the only thing to get right is the overlap, and half
the spacing buys back what twice the stiffness costs.

**How to know which windows need it, and what to set.** Run the study. A window
that could not be held reports the surface that beat it (it comes
to rest where the restraint's pull matches the free energy's, so its
displacement times its force constant is the gradient there) and the refusal
does that arithmetic for you, per window:

```
  window   held at    sat at    needs k    at spacing
       0    0.8966    0.8276       4286        0.0482
       1    0.9517    0.8319      12944        0.0278
```

Both columns matter. Raising the constant and leaving the windows where they
are trades a refusal for drift for a refusal for a gap the stiffening opened.

One thing to check before believing the numbers: **a window that did not start
at its centre is not reporting a gradient.** If the windows were not seeded from
a pull near their own centres, fix that first. The refusal says so before it
shows the table.

### Sizing a study from a short pilot

The gradient is what fixes both settings, and every window reports the
gradient where it sits. So a handful of windows, run briefly, size the study
that follows: spread six or so over the range and give each a few hundred
picoseconds.

```yaml
simulation:
  production_steps: 150000        # 300 ps a window
  umbrella:
    collective_variable: ligand_distance
    select_atoms: "resSeq 189 to 195 and name CA"
    from: 0.40
    to: 2.00
    n_windows: 6
    force_constant: 3000
```

Every umbrella study writes the design its own windows imply into `pmf.json`
under `next_study`, and prints it when the study refused or when a window
drifted:

```
Next study:     34 windows from these windows' own gradients, 0.4 to 2,
                worst overlap 0.18 predicted
    centres: [
      0.4000, 0.4565, 0.5059, 0.5486, 0.5844, 0.6153, 0.6431, 0.6710, …
    ]
    force_constant: [
      4870, 5530, 7320, 9840, 12750, 16140, 18050, 19960, 20000, 20000, …
    ]
```

Those two lists go into the Config as they are.

**The arithmetic.** A window comes to rest where the restraint's pull matches
the free energy's, so `k` times its displacement is the gradient `G` there. Two
requirements then fix the design together: a window has to stay within half the
distance to its neighbour, which sets the constant from below, and neighbours
have to overlap (`d ≤ 2.5·sigma`) which sets it from above. Asking a window
to use four fifths of the room it is allowed and solving both at once leaves

    d = 2.5 kT / G        k = G² / kT

with `kT = 2.494 kJ/mol` at 300 K. A stretch with a gradient of 223 kJ/mol/nm gets
windows 0.028 nm apart held at 20,000; a flat stretch at 10 gets the
widest spacing the pilot's own softest constant still overlaps at. Neither
setting is ever loosened past what the pilot ran, since a window sitting on its
centre reports nothing and, unbounded, would ask for infinitely wide windows.

Three things worth reading beside the answer, all in `next_study`:

- `predicted` says, for every window it proposes, where that window would come
  to rest, how much of its allowance that uses, and the area it would share
  with its neighbour. The design is checked against the gates it will be judged
  by before it runs.
- `measured_over` is where the readings are. A window on a rising surface comes
  to rest below its centre, so the readings stop short of the far end of the
  range, and the stretch beyond them is held at the last slope read.
- `crossed` names windows that came to rest past one another. That stretch was
  too steep for the pilot's constant to resolve; the design takes the steeper
  reading, and running it again at what it recommends resolves it.

Three hundred picoseconds is enough: a displacement converges like a mean, and
1,500 samples fix the gradient to about 6 kJ/mol/nm.

### What the curve says: W(r), A(r) and the barrier

Along a distance between two centres (`ligand_distance`, `distance`) the
recombination gives the free energy of the distance's distribution,
`A(r) = -kT ln P(r)`, which still holds the room in a shell, `4πr²`: with
nothing interacting it falls as `-2kT ln r`. The curve plotted, and named
on the figure's axis, is the potential of mean force,
`W(r) = A(r) + 2kT ln r`, flat once the two no longer interact, with `kT`
at the study's own `simulation.temperature_K`. `pmf.json` saves both, in
kJ/mol against r in nm: `pmf.free_energy_kjmol` is A(r), zero at its
lowest bin, and `pmf.potential_of_mean_force_kjmol` is W(r), zero at its
lowest bin between the outermost windows' centres; `pmf.curves` says which
is which. Beyond those centres a bin is read from one window's tail, and
the bin at the end of the grid holds the extreme sample and reads low, so
that stretch is plotted faint and dashed and W is not zeroed there: zeroed
at the end bin, a free particle's W sat 2.7 kJ/mol above a dip that read as
a contact well. The binding free energy, its bulk check and the next
study's design read A(r), since the integral is over the distribution and a
window comes to rest against the gradient of A(r). The bound state starts
at W(r)'s minimum, the well: A's minimum sits `2kT ln(r_outer / r_well)`
further out and can be in bulk, and read there a 6 kJ/mol well at 0.45 nm
was integrated out to 1.6 nm and given a binding free energy more negative
than a 12 kJ/mol well's. That minimum is searched between the outermost
windows' centres, as the summary and the figure read W, since a sparse end
bin below the first window can read lower than the well; and an empty bin
in the bound range is judged on W against it. Where that minimum is less
than kT below the bulk reference there is no bound state as this study
defines one, since its bound range ends where W comes back within kT of
bulk, and the binding free energy is refused: a free particle's flat W is
refused so, and a well that shallow does not bind measurably at 1 M. The
rule judges the real curve only; each bootstrap resample follows its
verdict, as it does the bulk's, since resamples refused by their own depth
are the weakest and an interval made without them loses its weak side (a
3 kJ/mol well's [-2.07, -0.35] was cut to [-2.07, -0.81]). `binding`
saves the well's depth (`well_depth_kjmol`) and its error
(`well_depth_error_kjmol`, from the depth's spread over the resamples, or
the bins' standard errors). Where the depth is within its error of kT,
on either side, `well_depth_marginal` is true: a refusal says in its text
that the verdict is marginal and longer sampling could give a number, and
a number given is marked marginal, since longer sampling could find no
bound state. The console and the GUI give a kT refusal whole, its meaning
at 1 M and its marginal sentence with it, and add a line to a marginal
number. The console also says when more than a tenth of the resamples
gave no binding free energy, since its error is then from the rest. The
barrier and the minima in `summary` are read off W(r), as
`summary.read_off` says: read off A(r) a radial curve's highest point is the wall at the first window, and a depth moves with the
range the windows spanned, by `2kT ln(r2 / r1)`. The `.dat` file beside
the figure has both columns. Along any other coordinate there is one curve
and it is read as it is, its `.dat` header giving the coordinate's unit.

**A barrier is a peak** that stands above the lowest point on each side by
at least 2.5 kJ/mol and by its rise's error times a multiplier, and the
peaks are judged as a family. The barrier quoted is the highest peak, so
its noise is that of the largest rise the noise makes anywhere on the
curve: judged one peak at a time against twice its own error, a flat turn
at 90 frames a window quoted a barrier on 20 seeds in 20, and at 300 frames
on 7 in 20. The multiplier is the 95th percentile, over the bootstrap's
resampled curves, of the largest departure of any rise from the curve's
own over that rise's error, so a curve with no barrier quotes one about 5%
of the time (`BARRIER_FALSE_RATE`): on those turns 2 in 100 at 90 frames and
1 in 60 at 300, with the spread widened (`spread_factor`); 10 in 100 and 2
in 60 with blocks of 2g and no widening, as up to 2.6.0, where 72 samples a
window left the bootstrap's errors a little small. A rise's error is its own
spread over the resamples where 20 or more hold both bins, since a
difference carries none of the zero's
noise that each bin's error holds; else the two bins' standard errors
together, with Sidak's multiplier over every pair of bins; with no
bootstrap, the 2.5 kJ/mol alone, and a flat curve's noise can then pass
it. Along a distance the rises are W's and so are the resamples they are
judged against: A's resamples moved onto W bin by bin as the curve was
(`summary.resamples_on`). Judged against A's, every departure carried
`2kT ln(r_i / r_j)`, the multiplier came out at 21 to 26 in place of about
3.8, and an escape barrier 5 kJ/mol above bulk was refused as noise.
`summary.barrier_judged_by` says how the barrier given (or the highest
peak refused) was judged, `summary.barrier_multiplier` the multiplier and
`summary.barrier_error_kjmol` the barrier's error. A peak clearing
2.5 kJ/mol and not its error is refused rather than flagged, since a number
in `barrier_kjmol` is the one quoted: it is listed in
`summary.within_error` with its rise, that rise's error and what it
needed; where no barrier is left `summary.barrier_refused` says why; where
the refused peak is the curve's highest point, `highest_kjmol` is null and
`highest_withheld` says why; and where a lower peak stands,
`summary.barrier_note` says a higher one was refused. The console and the
comparison report give the barrier in one line, or that it was refused and
why, as in `Barrier: 19.9 +/- 0.3 kJ/mol at 3.09 rad, on the free energy,
its error from sampling only (the zero and the bins' width can each move it
by about that much).` The
curve's zero puts a barrier high and a bin's width puts a narrow one low
(a 20 kJ/mol escape barrier at 3000 frames came out 19.43 to 19.87, each
+/- 0.15 to 0.23), so neither direction is claimed. With no bootstrap the
line says the 2.5 kJ/mol margin alone judged it.

**On a full turn the seam is one place.** Windows tiling a torsion's turn
are recombined on a grid from -π to π, so the seam is the edge between the
first and last bins, every bin is as wide, and a barrier at ±π is read
across it, the two end bins being neighbours. A curve given with bins at
both -π and +π reads them as one bin, their mean.

### The sphere a distance coordinate leaves open

A window on a distance holds the ligand at a radius and leaves it free to be
anywhere on the sphere of that radius. That is what the `−2kT ln r` in the bulk
reference is about: the room at radius r is `4πr²`, so a free ligand is more
likely to be found at 2 nm than at 1 nm for no energetic reason at all.

**How the tail is judged to be bulk.** In bulk `A(r) + 2kT ln r` is a constant,
so the outer quarter of the curve is checked for two things: how far each point
of that sum departs from its mean there, and how far the tail tilts across its
length (the least-squares slope against r, times the length). Each is allowed
the larger of 0.6 kJ/mol and a multiple of its own spread over the bootstrap's
resampled curves (saved under `uncertainty` as `resample_curves_kjmol`):
Šidák's bound for the points and a two-sided limit for the tilt, each at a 2.5%
chance, on Student's t with one fewer degrees of freedom than the resamples
(3.37 for 15 points and 2.33 for the tilt with 40 resamples; 3.14 and 2.24 with
very many), so that a tail truly in bulk is refused by its noise alone no more
than about 5% of the time. The spread is read off the resamples rather than off
the curve's error bars, because each error bar holds the noise of the bin the
curve is zeroed at, which every point of the tail shares and which cancels in a
departure, so an allowance made from them is several times too wide. Where a
study has fewer than 20 resamples holding a free energy in every bin of the
tail (`bootstrap_resamples: 0` or a small count, or a record saved before they
were), 0.6 kJ/mol is the whole allowance for each point and the tilt is not
judged. `binding` in `pmf.json` says which was judged in `bulk_judged` and
`bulk_judged_by` (`bulk_allowed_kjmol` at `bulk_worst_at_nm`, `bulk_tilt_kjmol`
against `bulk_tilt_allowed_kjmol`), and a refusal names the point or the tilt
and both numbers.

Two things have to be true for that reference to mean anything, and on a real
site neither is:

- **The sphere has to be open.** A coordinate defined to a group of backbone
  atoms has its origin inside the protein. On trypsin's S1 site, 12% of the
  sphere at 1.0 nm is outside the protein and 50% at 2.0, so the room grows as
  `r^4.3`, not `r²`, and no length of run makes `−2kT ln r` the right shape.
- **The ligand has to visit it.** A sphere of radius 2 nm has 50 nm² of
  surface. A ligand held there crosses a few nm² in ten nanoseconds, so one
  window sees a patch.

`cone` answers both. It puts a flat-bottomed wall on the angle between the
site-to-ligand line and an axis fixed in the protein, so the ligand is confined
to a cap:

```yaml
  umbrella:
    collective_variable: ligand_distance
    ligand_name: BEN
    select_atoms: "resSeq 189 to 195 and name CA"
    centres: [...]
    force_constant: [...]
    cone: auto
    seed_from: runs/earlier-study/seed_pull
```

The cap's area is `Ω r²` with `Ω = 2π(1 − cos θ)`, still exactly proportional
to `r²` (so the reference is right by construction) and at 30° the cap is 7%
of a sphere, which a ligand covers in a fraction of the time.

#### Where the axis and the angle come from

`auto` determines both from the pull that seeds the windows. That pull is the one
continuous trajectory the study has from the site to bulk, and every window
starts on it, so a cone determined there is a cone every window begins inside.

Both numbers are results rather than preferences:

- **The axis** is the direction the ligand leaves by, which is rarely the line
  out of the protein's centre: on trypsin's S1 site the two are 42 to 61° apart.
  It is found by searching four thousand directions for the one that holds the
  path in the smallest cone, *not* by averaging the path: a route that leaves a
  pocket sideways and then swings into bulk has a mean far from both of its
  ends, and on that study the mean gave 107° where the search gave 61°.
- **The group** is the backbone alpha carbons lying opposite that direction,
  within 0.4 to 2.0 nm of the site. Several group sizes are tried and the one that
  holds the path in the smallest angle is kept, so the size is a result too.
- **The half-angle** is computed through that group (frame by frame, exactly
  the angle PLUMED will restrain) at the 98th percentile of the path, widened
  by a fifth.

The result is written to `seeds/cone.json`, which carries what the wall
was sized against: `held_within_deg` is how far the path strays from the axis,
`bound_end_deg` the same for the bound end (the half that decides whether the
wall bites) and `worst_deg` the single worst frame.

`keep` and `margin` adjust the last step, and `axis_selection` names the group
yourself and leaves only the angle to be determined:

```yaml
    cone:
      keep: 98              # percentile of the path the cone must hold
      margin: 1.2           # how much wider than that to open it
      force_constant: 5000  # kJ/mol/rad², the wall
```

A study can also state the angle outright, and then nothing is determined from the pull:

```yaml
    cone:
      half_angle_deg: 30
      axis_selection: protein   # what the cone points away from
```

The axis is the direction from `axis_selection`'s centre to the site, so
"straight out" is away from the protein and the cone turns with the molecule
rather than pointing at a fixed corner of the box.

Two refusals rather than a number that looks like one. A named group sitting
where the ligand goes, instead of behind the site, asks for a cone of most of a
sphere: that is refused, naming the group, rather than clipped to something
shaped like a restraint. So is a pull that leaves in no consistent direction: a
ligand taking several routes out needs a coordinate that follows one of them,
not a wall around all of them.

**The pull itself runs without a cone, on purpose.** The axis and the angle are
*determined from* that pull, so restraining it would mean reading the restraint
rather than the ligand's way out. A wall on an unverified axis would also be a
wall on a ligand already being dragged by a moving anchor, which can force it
along a route it would never take and finish without complaint. The pull's
value here is that it is the one trajectory with nothing telling it which way
to go.

That freedom costs something, and the margin is what pays it. A steered pull is
fast and does not explore angle the way equilibrium sampling does, so it
*under-reports* the spread: on the trypsin study the pull put the bound end
within 55°, and 30 ns of restrained sampling reached 62°. Opening the cone by a
fifth is what covers the difference.

**Every seed is checked against the wall it will run under.** A seed is chosen
for its *distance* from the site and inherits whatever angle that frame
happened to have, so the two have to be reconciled before a window starts. A
window beginning outside its own cone is pushed by the wall from its first
step: it does not crash, no later gate sees it, the window equilibrates somewhere
the seeding did not intend, and a cone excluding where the ligand was is a
cone cutting the state the binding free energy is computed over.

A cone determined from the pull contains the path it came from, so this passes by
construction. It is the other two ways of asking that need it: a
`half_angle_deg` written into a Config can be narrower than the path, and a
hand-named `axis_selection` need not point along the path at all. Either way
the study is refused before it runs, naming the windows and how far outside
they sit.

**Flat-bottomed, not harmonic.** Inside the cone there is no bias at all, so
what happens there is the system's own. A harmonic restraint on the angle would
pull the ligand towards the axis everywhere, including in the bound state.

**What it costs.** The bulk state under a cone is `4π/Ω` smaller than a free
ligand's, while a bound pose that fits inside the cone loses nothing, so a
binding free energy computed this way is too negative by `kT ln(4π/Ω)` until
that is added back. The study records the number: the plan's `cone` block
carries `share_of_a_sphere` and `correction_kjmol`, computed by integrating the
wall's own Boltzmann factor rather than assuming a hard edge, because the wall
is soft and the ligand leans on it.

**What the correction rests on, and how that is checked.** The bulk state gives
up room; the bound state gives up none: *provided the bound pose fits inside
the cone*. A cone too narrow for it has removed part of the population the
binding integral is taken over, and no analytic term puts that back. So every
window writes the wall's bias beside its coordinate, and the binding free
energy is **refused** where the wall carried more than 0.25 kJ/mol in the
windows holding the bound state, naming the number and asking for a wider
angle. The windows of one study share one cone, so a wider angle means every
window runs again, not only those named: `fastmdx explore -c <config>
--force-overwrite` with the new `half_angle_deg` in the config.
`--rerun-window` cannot do it. Every window with frames after equilibration at or inside the cutoff the
integral uses is judged, wherever it was centred (a window held just outside a
steep well is pulled into it), and it is judged on those frames alone: the mean
of the wall's bias over its frames in the bound range, so a window that touched
the cutoff once and met the wall further out is not taken for a wall over the
bound state. A window is judged however few its frames inside, and the count is
recorded. The windows judged are in `cone_wall_judged` (with `frames_inside`
and `frames_unread`) and `cone_wall_windows` up to
`cone_wall_checked_up_to_nm`, those that bit in `cone_wall_bit_in`. An infinite
bias is a wall that bit, saved as `null` with `cone_wall_infinite: true` (and
`infinite` on its window), since `pmf.json` is strict JSON; a window with no
bias read is saved with `bias_kjmol: null` and `read: false`. A refusal saves
how the tail and the wall were judged, as a number does. A frame whose bias is not a number is left out and
counted; a judged window with no bias read on its frames inside (one whose
COLVAR lacks the `cone.bias` column, say) is named in `cone_wall_not_read_in`
and the number is refused, as it is where no window sampled the bound range at
all. Where no window has the column the result says `cone_wall_checked: false`
rather than implying the check passed.

`pmf.json` carries both numbers: `delta_g_before_the_cone_kjmol` is what the
curve says, `delta_g_kjmol` is what it means, and `cone_correction_kjmol` is
the step between them.

**The interval on the binding free energy.** `delta_g_confidence_kjmol` is the
number +/- Student's t at 95% times its standard error
(`delta_g_standard_error_kjmol`, the spread of the binding free energy over the
bootstrap's resamples), on one fewer degrees of freedom than the resamples that
gave a number (`delta_g_resamples`): 2.02 standard errors with 40, 1.97 with
200. `delta_g_confidence_multiplier`, `delta_g_confidence_degrees_of_freedom`,
`delta_g_confidence_level` and `delta_g_confidence_from` say how it was made.
The corrections shift it and do not widen it, as they do the number. The
interval was the resamples' own 2.5th and 97.5th percentiles before, and on
umbrella studies of wells with an exact answer (16 windows from 0.55 to
2.05 nm, 3000 frames each, a 30° cone, the narrow and the broad wells, 40
resamples) those held the exact binding free energy in 931 of 1023 studies
(91.0% +/- 0.9%), while the standard error was right: the number's spread from
study to study was 0.97 and 1.01 times the median standard error. Of 40
values the 97.5th percentile is read between the largest two, about 1.77
standard errors from the middle where 1.96 is meant. On the same studies the
t interval held it in 976 of 1023 (95.4% +/- 0.7%; 357 of 375 on the narrow
well and 619 of 648 on the broad), and in 169 of 180 (93.9% +/- 1.8%) where
more than two resamples gave no number. With 200 resamples it held it in 107
of 115 (93% +/- 2.4%, against 104 for the percentiles), too few studies to
tell from 95%. Those studies' frames were independent, and MD's are not. On
correlated frames a block bootstrap's error runs low: each block misses the
correlation reaching past its ends, and the resamples are centred on the
run's own mean. With blocks of two correlation times, as before, that put
the standard error about 10% low and the interval held the exact answer in
527 of 574 studies of one AR(1) series each (30000 frames at rho 0.9 on a
12 kJ/mol well, 40 resamples, a correlation time of about 19 frames that
the block rule estimated at about 15 to 16): 91.8% +/- 1.1%, with
`correlation_resolved` true in every one. Blocks are now three correlation
times (`BLOCKS_PER_CORRELATION_TIME` in `uncertainty.py`) and the resamples'
spread is widened for both losses (`spread_factor`, saved beside the
band as `pmf.uncertainty.spread_factor`, about 1.1). One factor serves every
window, the largest that the windows long enough to resolve their correlation
time need: a window too short for its blocks is widened at most about 1.2, and
its error is a floor, said as such. On the same series the interval held the
exact answer in 550 of 574 (95.8% +/- 0.8%), and in 232
of 242 at rho 0.98 (95.9% +/- 1.3%; 225 before). On umbrella studies with
correlated frames (the broad well above, each window's 3000 frames an AR(1)
series at rho 0.9) it held it in 547 of 579 (94.5% +/- 0.9%; 508 of 554,
91.7%, before), and the number's spread from study to study was 0.99 times
the median standard error (1.14 before). The tail's check reads the
resampled curves, now as wide as the error, and refused 20 of those 600
studies where it refused 46, though their tails are flat. On independent
frames nothing moved (575 of 599, 576 before). Two cases still read low:
a run of only about 30 correlation times (92.6% to 93.5% on AR(1) series of
a mean, the error read off about ten blocks), and a correlation with a slow
tail beside a fast decay, which the widening, reckoned for one exponential
decay, undoes only in part (92% on 3000 frames with half the correlation at 66
frames, 94.6% on 10000). The percentiles, widened about the resamples' mean by
`spread_factor` as the error is, are saved beside it as
`delta_g_percentile_interval_kjmol`, for comparison, and are not a 95%
interval. Where the resamples give no spread there is no interval:
`delta_g_confidence_kjmol` and `delta_g_standard_error_kjmol` are `null` and
`delta_g_no_interval` says why, as with `bootstrap_resamples: 1` (one resample
has no spread, and its percentiles made an interval of no width) or where every
resample gave the same number (a standard error of rounding counts as none: at
most 1e-12 times the number before the cone and standard-state corrections, the
number the bootstrap resampled, or 1e-12 kJ/mol where that is under 1). With no
bootstrap (`bootstrap_resamples: 0`) there is none either, and
`delta_g_no_interval` says so. `confidence_low` and `confidence_high` in
`derived` are the resamples' percentiles widened by `spread_factor`, before the
cone and standard-state corrections and with no t multiplier, of no width with
one resample; `delta_g_spread_factor` is the factor. An interval whose block
length is a lower bound is still a floor (`delta_g_uncertainty_is_a_floor`),
whatever its multiplier, and the console and the GUI say it as that interval
"or wider (a window is too short for its correlation time)".

**The check that comes with it.** The correction depends on the angle and the
answer must not. Run two cone angles and compare: 20° and 45° differ by
3.8 kJ/mol in the correction, so if the corrected binding free energies agree
the correction is being applied properly, and if they do not, it is not.

### What else a binding free energy rests on

A smooth curve and a tail of the right shape do not make the standard-state
conversion valid. Once the windows have run, the study computes four more
quantities from their trajectories and records them under `binding.reference` in
`pmf.json`:

- **Whether the shell is open where the curve is read as bulk.** In each of
  the outer windows the ligand, in the pose it held, is placed at every point
  of the sphere at its radius (of the cap, under a cone) and counted as free
  where none of its heavy atoms comes within 0.4 nm of anything that is not
  solvent. The reference assumes all of it is open, so a share `f` that is
  not makes the answer too negative by `kT ln(1/f)`. Where that exceeds
  0.6 kJ/mol, the floor of what the tail's shape is allowed, the number is
  **withheld**, with the radius, the share and the cost. On trypsin with
  benzamidine the cap was 18% to 58% open across the outer range, about
  3 kJ/mol; no length of run changes that.
- **Whether the system has a membrane.** Bulk is then a slab of water. Without
  a cone the number is withheld; with one, the cap is computed as above, the
  bilayer counting as something the ligand is not free beside.
- **Whether the pull went through the protein.** Each window between the bound
  state and bulk has its ligand placed, as the window began, in the bound
  state's protein. Where it overlaps backbone in every frame of that state, the
  window is sampling a protein the pull deformed, and a **warning** names it.
- **Whether the ligand's orientation was sampled.** A distance restrains where
  the ligand is and not how it is turned. Where a window's ligand turned too
  slowly for it to see ten independent orientations, a **warning** names the
  window.

Beside the four, a **charged ligand** is said. The free energy is taken in a
periodic box, and nothing corrects it for the ligand's and the receptor's
interaction with each other's images and with the background that neutralises
them. To leading order that shifts the curve by
`k q_L q_R / eps * 2 pi (r_u^2 - r_b^2) / (3 V)` between the bound state and
bulk; the warning gives both charges (read from the prepared system), the
number for this box with water's dielectric constant, and how many ions there
are to screen it. It is an estimate of size and sign, not a correction, and it
shrinks with the box's volume.

The console says the binding free energy, or why it was withheld, its 95%
interval or why there is none, and each warning, below the line naming
`pmf.json`:

```
Binding:        -10.4 +/- 0.3 kJ/mol (standard state, 1 M)
95% interval:   -10.9 to -9.8 kJ/mol
```

The GUI's answer from the records says the same.

### Running windows again in place

A study that refused because a window slid off its centre, or sampled too
little, does not need running again whole. Give that window what it needs in
the Config (a stiffer spring in its place in the `force_constant` list, say),
then name it:

```bash
fastmdx explore --config study.yml --rerun-window 9
```

Window 9 runs again in `runs/window-09`, from the same prepared system and the
same starting structure; every other window is left as it is, and the free energy is
recombined from the whole set. The earlier run of window 9 is moved to
`superseded/`, not deleted. From Python, `explore(rerun_windows=[9])`.

A stiffer spring for the windows named, without writing the list by hand:

```bash
fastmdx explore --config study.yml --rerun-window 9 --rerun-force-constant 6000
```

Window 9 is held at 6,000 kJ/mol per unit of the variable squared (nm² for a
distance, rad² for an angle) and every other window keeps its own. The study's
`resolved_config.yml` records the list, so run later windows again from it
(`--config <study>/resolved_config.yml`): the first Config still gives window
9 its old spring and is refused for it. From Python,
`fastmdxplora.simulation.umbrella.windows_held_at(config, [9], 6000)` gives
the Config.

Before anything moves, the study checks that each kept window has finished
and ran with the centre and spring the Config now gives it, since a window is
unbiased with the spring it is given. The same check stands before every
recombination: a Config edited after its windows ran is refused by name
rather than recombined with the wrong springs.

### One system, many windows

The windows are the same molecule held at different points along the
coordinate, so FastMDXplora prepares it **once** (into `shared_setup/`) and
every window simulates from that.

This matters beyond the minutes saved. Unseeded, setup does not place
hydrogens and ions the same way twice: preparing each window separately gave
each its own system, and a
seven-window study came out with 37,212, 37,254, 37,436 and 37,445 atoms. Four
different systems for one calculation, and the difference between windows is
then partly where the solvent happened to land rather than the restraint.

A sweep over `setup` settings turns the sharing off, because the windows are
being asked to be prepared differently and quietly ignoring that would be worse
than preparing seven times.

A study run again reuses its shared system only when it is the one asked for.
`shared_setup/prepared_for.json` records the structure (by the SHA-256 of its
file, where it is one) and the setup settings it was prepared from; a system
prepared before that record existed is checked against its own
`setup/setup_parameters.json`. Anything different is refused
(`setup.prepared.mismatch`), as is a system with neither record
(`setup.prepared.unverifiable`); `--force-overwrite` prepares it again.

The same setting is available on its own, for a system prepared elsewhere:

```yaml
simulation:
  setup_from: runs/reference
```

It names a run that completed: the `setup` directory holding `system.xml`,
`state.xml` and `topology.pdb`, or a directory with `setup/` or
`shared_setup/setup/` under it.

**Naming one turns preparation off.** Anything taken from the named run (a
frame to start from, or the seeds from a pull run in it) belongs to that
molecule, and preparing a second one gives a second set of atoms. A study that
said `setup_from` and prepared anyway stopped ten seconds later with *"the
prepared system has 36075 particles and the pull's trajectory has 36087"*. A
`setup_from` pointing at no prepared system is refused rather than quietly
prepared around.

**The run records which system it was, not only where.** Its
`simulation_parameters.json` names the prepared system as given, as resolved,
relative to the run, and by the SHA-256 of its `system.xml`. Move or copy the
study with the prepared system beside it and re-analysis and the report still
find it; a different preparation at the old path is refused
(`analysis.data.not_this_system`) rather than read. A campaign's
`batch_manifest.json` lists each member relative to the campaign as well.

### Where the windows start

Windows started from a single structure are strained at the far end of the
range, and the strain relaxes into the sampling as drift. The usual source is a
steered run: pull once, take a frame near each window's centre, and each window
begins near where it will sit. A `steered` block beside `umbrella` needs its
`from` given for now, or the pull can be a study of its own named with
`umbrella.seed_from` (see [Steered molecular dynamics](#steered-molecular-dynamics)).

Each window's start is written to `seeds/window-NN/`: a copy of the prepared
system, the chosen frame as `state.xml`, and `seeded_from.json`, which names the
preparation it was taken from relative to the seed and by the SHA-256 of its
`system.xml`. A window's setup record (force field, box, the ligand's chemistry)
is read through it, so it is found after the study has moved, and a different
preparation in its place is refused.

The first fifth of each window is discarded before recombination, because a
window begins away from where it equilibrates and counting the approach biases the
histogram towards where the run started.

A recombination is only attempted once the histograms have something in them.
Below `minimum_samples` (200 values per window, after equilibration is
discarded) the overlaps are reported as observations and nothing is concluded
from them: an overlap is the area two histograms share, and from tens of points
that number is noise. A smoke test that wants to reach the recombination can
lower the threshold.

A misspelled setting is refused rather than ignored, with the spelling it was
probably meant to be. Accepting `minimum_ovelap` and dropping it would let a
study stitch at the three per cent default while believing otherwise.

**If the windows never reach their centres, the recombination says so** rather
than reporting the gap that leaves. A study seeded from one bound structure came
back with four windows held at 0.3, 0.5, 0.7 and 0.9 nm all sampling below 0.5,
and two more held at 1.1 and 1.3 both equilibrated at 1.19: the restraints had
lost, and the hole between 1.24 and 1.41 was the symptom. The remedy there is
to seed from a steered run or hold harder; a softer force constant, which is
what a genuine gap wants, would make it worse.

A short run puts windows away from their centres too (a restraint needs time
to pull a system to where it is held) so where the sampling is also thin the
two cannot be told apart, and the message says so rather than choosing.

---

## Machine-learned potentials

```yaml
setup:
  ml_potential:
    model: ani2x             # the default
    atoms: resname LIG       # the ligand, unless named
```

The atoms named have their energy within themselves taken from a neural
network trained on quantum chemistry, in place of the force field's bonds,
angles, torsions and nonbonded terms between them; their interactions with
everything else stay the force field's. This is openmm-ml's mixed system,
built by setup once the force field has made the whole system, so
`system.xml` carries it and the run needs nothing else.

A ligand's torsions and internal strain are where a general small-molecule
force field is least reliable, and where a model trained on quantum
chemistry is closer. **ANI-2x** (the default) knows H, C, N, O, F, S and Cl
and neutral molecules only; a group with another element or a net charge is
refused, not extrapolated to. Other models openmm-ml knows
(`mace-off23-small`, `aimnet2`, ...) are taken by name where their packages
are installed. At most 300 atoms: the network is evaluated every step, and
a run is slower than with the force field alone.

Given every atom of alanine dipeptide, the mixed system's energy is ANI-2x's
to 0.01 kJ/mol, and a whole tri-alanine study runs with the peptide under
ANI-2x; it has not yet been compared with a reference calculation on a
protein-ligand complex.

It needs openmm-ml (`conda install -c conda-forge openmm-ml`) and the
model's own package: for ANI, `pip install torchani==2.2.4`, since
conda-forge's TorchANI 2.2 cannot be compiled by PyTorch 2.9.

## Replica exchange

```yaml
simulation:
  duration_ns: 20            # per replica
  ensemble: npt
  replica_exchange:
    method: rest2            # or temperature
    replicas: 8
    max_temperature_K: 450
    solute: protein          # whole molecules for REST2
    exchange_interval_steps: 500
    equilibration_iterations: 50
```

Replica exchange runs copies at a ladder of conditions and attempts swaps
using their reduced potentials. The driver uses
[openmmtools' ReplicaExchangeSampler](https://openmmtools.readthedocs.io/en/stable/api/generated/openmmtools.multistate.ReplicaExchangeSampler.html)
with its `swap-all` scheme: swaps can involve any pair of states.

**REST2** keeps every replica at the requested bath temperature and scales
the solute's charges by `sqrt(s)`, Lennard-Jones well depths by `s`, and
periodic torsions by `s`, where `s = T / T_m`. Solute-solvent nonbonded
interactions then scale by `sqrt(s)` through the combining rules. Bonds
and angles remain unchanged. The tests check the resulting energy's
`a*s + b*sqrt(s) + c` dependence with dispersion correction enabled and
agreement with the original system at `s = 1`. This implementation requires
whole solute molecules and standard AMBER-like forces. Custom nonbonded
terms, existing nonbonded parameter offsets and unsupported force types
are refused. Use temperature exchange for a different force field.

**Temperature exchange** heats the whole system. The replicas span a
geometric ladder from `temperature_K` to `max_temperature_K`, which must
be higher. A solvated system generally needs closer temperature spacing
than a method that scales only the solute. Replica count and ladder spacing
need validation for the system being studied.

The ordinary runner first minimises and equilibrates the system into
`simulation/equilibration/`. The sampler starts from that final state,
minimises its replicas (10 kJ/mol/nm tolerance, at most 1000 iterations)
and runs `equilibration_iterations` exchange intervals
before recording production. NVT production fixes the equilibrated box;
NPT uses an isotropic barostat at the requested pressure. Membrane NPT
exchange is currently refused. The integrator is `langevin_middle`.
Production steps must be a positive multiple of `exchange_interval_steps`;
a zero-length production still runs an ordinary equilibration-only study.

**What the trajectory contains.** `production.dcd` holds the configuration
at state zero after each exchange interval. Consecutive frames may belong
to different replicas. Structure distributions and descriptive averages
can be read from it. Diffusion, Markov models and water residence analysis
are skipped with an explanation, and structural means carry no error bar
from the ordinary continuous-trajectory autocorrelation estimator. Exchange
intervals are sampling intervals, not physical transition times.

**What is recorded.** `replica_exchange.nc` and its checkpoint hold all
replicas and assignments. `replica_exchange.json` records the ladder,
actual ensemble, platform, steps and mixing statistics. `energy.csv`
reports the target state's potential energy (with the pressure-volume term
removed in NPT). `state_final.xml` is the last target-state configuration,
not the equilibration snapshot. These single-state snapshots cannot resume
the full exchange process.

The `replica_mixing` analysis reads neighbour acceptance fractions and
bottom-to-top-to-bottom round trips from the sampler record. Acceptance
below 10% is flagged as a possible ladder gap. No round trip means traversal
of the entire ladder has not been demonstrated; it does not establish that
sampling is identical to a single replica or that no improvement occurred.
Even good mixing alone does not establish convergence of a physical observable.

Replica exchange cannot currently be combined with biases, production
restraints, adaptive stopping, other integrators or single-run checkpoint
resume. A study must run its exchange production in one piece, and each
fresh run needs a new sampler storage file.

Install its optional backend with:

```bash
conda install -c conda-forge 'openmmtools>=0.26' 'pymbar>=4'
```

The small CPU runs are integration checks. Validation on representative
systems and GPUs, including BPTI/6PTI, remains outstanding.

## Alchemical free energy

```yaml
simulation:
  duration_ns: 5             # each state's
  alchemical:
    group: resname LIG       # the ligand, unless named
    restraint:               # for the complex leg
      receptor: protein and name CA and within 1.0 of resname LIG
      radius_nm: 0.5
      force_constant: 1000
```

The group's interactions with everything around it are switched off
through a schedule of states, its charges first and then its Lennard-Jones
interactions, with a soft core so other atoms can pass through it as it
fades. It keeps its Lennard-Jones interactions within itself, but its
charges are turned off among themselves as well, which the exact treatment
of PME used here requires. The states are sampled together by Hamiltonian replica exchange
and the free energy between them is estimated by MBAR, through openmmtools.
The default schedule has sixteen states (charges off in five steps, then
the Lennard-Jones in eleven); `lambda_electrostatics` and `lambda_sterics`
set another, from both 1 to both 0, charges always off before the
Lennard-Jones begins to fade.

The result, `dG_decouple = G(decoupled) - G(coupled)`, is positive where the
group is held. **One run is one leg.** Minus the decoupling from a box of
water is the solvation free energy only of a group with no charges acting
within itself, such as one water molecule; for any other the free energy of
discharging it in vacuum has to be added, which is not computed here. In a
binding free energy that part cancels between the legs. It needs two studies, the ligand in water and the ligand in the complex:

    dG_bind = dG_decouple(water) - dG_decouple(complex) - dG_restraint

The complex leg holds the ligand in its site with a flat-bottomed restraint
on its centre (`restraint`), since a decoupled ligand would otherwise
wander off. `dG_restraint` is the free energy of confining the ligand from
1 M to the restraint's volume, computed by integrating the restraint's
Boltzmann factor, and is recorded with the leg.
`fastmdxplora.simulation.alchemical.binding_free_energy` combines two
legs' `alchemical.json` records.

**Whether to believe it.** `alchemical.json`, and the
`alchemical_free_energy` analysis that reads it, give MBAR's uncertainty and
the overlap between each pair of neighbouring states. Below 0.03, the
estimate between two states rests on almost no shared samples: add a state
there or run longer.

The trajectory written is of whichever replica held the fully coupled
state: the ordinary ensemble, and not one continuous path. The states are
sampled as [replica exchange](#replica-exchange) samples its own, under the
same rules: the ensemble asked for is the one run, a membrane at constant
pressure is refused, analyses of motion over time are skipped, and the run
cannot be combined with a bias, production restraints, adaptive stopping,
another integrator or replica exchange, nor split into segments. It needs
openmmtools and pymbar.

Decoupling one TIP3P water from 2 nm of TIP3P water, through eight states
for 100 ps each, gave +27.6 ± 1.7 kJ/mol (6.6 kcal/mol), every neighbouring
pair overlapping by 0.06 or more, where minus TIP3P's hydration free energy
is about 6.1 to 6.3 kcal/mol. That run took two hours on a laptop's CPU, so
it is not among the automated tests. It has not yet been run on a
protein-ligand complex.

## When a run fails

A simulation that ends with "the coordinates are not finite" has said almost
nothing, and the advice that usually follows (lower the timestep, lower the
temperature, raise the friction) is a list of things that sometimes help,
offered without knowing which applies.

The state at failure says more. Which atoms went non-finite, and what they
belong to, distinguishes:

- **A ligand alone**: its parameters, or a pose that was already clashing. No
  timestep is small enough to fix a wrong parameter, so that advice is not
  given here.
- **Lipids, or protein next to them**: the bilayer packing, which is what
  restrained equilibration exists to survive.
- **Most of the system at once**: an integration failure, which is the case the
  usual advice is actually for.
- **One residue type**: something local: a strained ring, or an atom that
  preparation added in a poor position.

Where the evidence points nowhere, the message says so. That is more useful
than a confident list that happens not to apply.

**Nothing is retried.** A run that exploded because its ligand is wrong will
explode again more slowly at half the timestep, and a rescue that produces a
trajectory from a broken system is worse than a failure: the failure is
visible.

---

## See also

- **[Worked examples](examples.md)**: complete Configs for each of these
- **[Selections in a Config](selections.md)**: what each variable needs named
- **[The FastMDXplora analyses](analyses.md)**: what `pmf`, `metad_surface` and `steered_work` read
- **[Production runs and GPUs](production.md)**: scheduling a study of many windows
