# Protein-ligand interactions

Counting contacts tells you how much of a protein a ligand touches. It does
not tell you what is holding it there, and those are different questions. A
salt bridge that a charge change would destroy and a hydrophobic packing that
tolerates one are both "a contact"; only one of them tells a medicinal chemist
what to do next.

The `pl_interactions` analysis answers the second question. It runs
automatically whenever a ligand is present.

```bash
fastmdx explore --system 181L --setup-forcefield amber-openff \
  --output runs/lysozyme
```

## What it computes

Eight interaction types, each with its criterion and where it comes from. The
hydrogen bond's is a common convention rather than one paper's.

| Interaction | Criterion | Source |
|---|---|---|
| Hydrogen bond | D···A < 3.5 Å, D-H···A > 120° | A common heavy-atom criterion, with ProLIF's distance |
| Hydrophobic | C···C < 4.0 Å, both bonded only to carbon or hydrogen | PLIP |
| Salt bridge | opposite charged groups < 4.5 Å, centre to centre | ProLIF's distance, which it measures from atom to atom |
| π-stacking | ring centres < 5.5 Å, planes within 30° of parallel or perpendicular, offset < 2.0 Å | PLIP |
| π-cation | charge to ring centre < 6.0 Å, offset < 2.0 Å | PLIP |
| Halogen bond | X···A < 3.5 Å, C-X···A between 130° and 180°, X···A-R between 80° and 140° for a heavy atom R bonded to the acceptor | ProLIF |
| Metal coordination | metal to donor < 3.0 Å; the metal is the ligand or any single-atom metal residue in the system | PLIP |
| Water bridge | one water 2.5 to 4.1 Å from an acceptor on one side and from a donor on the other, the donor's D-H···O above 100°, the angle at the water between the acceptor and the donor's H 71 to 140° | PLIP |

A hydrogen bond is reported in the direction it was found, as
`hydrogen_bond_ligand_donor` or `hydrogen_bond_protein_donor` in the `kind`
column, so a ligand O-H donating to a serine and the serine's O-H donating
back are two rows with their own occupancies rather than one. The `kinds`
setting still names the rule `hydrogen_bond`, which finds both.

An acceptor is an atom with a lone pair free to take the bond: every oxygen;
a nitrogen with one or two neighbours, or an amine nitrogen whose neighbours
are all sp3 carbons; a sulphur with at most two heavy neighbours and no
hydrogen (Met SD, a disulfide or thiolate Cys SG). An ammonium or other
four-bonded nitrogen, a charged protein group, the backbone N, Asn ND2,
Gln NE2, Trp NE1, the arginine nitrogens and amide, aniline and pyrrole
nitrogens are not acceptors. The halogen bond takes its acceptors from the
same rule.

Every threshold is a parameter of its rule in
`fastmdxplora.analysis.interactions`, because the published values disagree
and the disagreement is a real one rather than a rounding difference; the
analysis runs them at these defaults. PLIP allows a
hydrogen bond at 4.1 Å and 100°; ProLIF needs 3.5 Å and 130°; here it is 3.5 Å and 120°.
This is not the criterion of the `hbonds` analysis, which is Baker and
Hubbard's 2.5 Å from the hydrogen to the acceptor, nor of `pl_hbonds`, which is
Wernet and Nilsson's angle-dependent distance, and the three do not count the
same bonds: an O-H···O 3.3 Å apart at 180° is a hydrogen bond here and not in
`pl_hbonds`. Each analysis names its criterion in `options.json`
(`hydrogen_bond_criterion` here, `criterion` in the other two) and on its axis.
The stricter values are the default here, because a force field positions its
hydrogens and a criterion written for structures with inferred hydrogens does
not need to be as forgiving. PLIP's values are reached by calling the rule
functions directly (`hydrogen_bonds(..., distance_nm=0.41, angle_deg=100.0)`):
they are not options of `pl_interactions`, which refuses them as
`analysis.option.inapplicable`.

Where the tools disagree about chemistry rather than geometry, the choice and
its reason are recorded. PLIP counts fluorine as a halogen
bond donor; ProLIF does not. Organic fluorine bound to carbon has a negative
σ-hole and does not halogen bond, so it is excluded by default; the halogen rule's
`include_fluorine` matches PLIP for anyone comparing, called directly as the
thresholds are.

## The chemistry comes first

Whether a nitrogen donates, whether a ring is aromatic, whether a group is
charged: these are chemistry, not coordinates, and a trajectory carries only
coordinates. The chemistry is resolved before any geometry is computed, by the
first of these that works:

1. an SDF you supply with `ligand_chemistry`
2. the file setup prepared the ligand from, as `setup/setup_parameters.json`
   records it (`ligand_poses`): the one it fetched from the Chemical Component
   Dictionary and protonated for the pH, or the one you gave it, whatever its
   name, which is used with the protonation it has. Several ligands, and several
   copies of one, are each read from their own file. A MOL2 is read from the SDF setup saves of
   the molecule it simulated
3. inference from the coordinates with RDKit

A file is used only where its atoms are this ligand's: its graph of elements
and bonds must match the topology's, and the match decides which file atom is
which trajectory atom, so a file listing the hydrogens in another order is read
correctly. Where the topology carries no bonds for the ligand the elements must
agree atom by atom in order. A file that fails is not used, and the next route
is tried.

The protein's charges are read the same way, from what the topology says
rather than from a residue name. OpenMM and PDBFixer name every protonation
variant by its parent, so a histidine with both HD1 and HE2 is written HIS and
a neutral lysine LYS. A histidine is a cation only with both HD1 and HE2, an
aspartate or glutamate an anion only without a hydrogen on its carboxylate,
a lysine a cation only with HZ1, HZ2 and HZ3, and an arginine a cation unless
a guanidinium hydrogen is missing. A residue carrying no hydrogens at all
falls back to its name. The two ends of a chain are charged groups as well: the
first nitrogen with three hydrogens (two on a proline), the last carboxylate with
none. A chain that is capped, or cut with no last oxygen, has no charge there;
without hydrogens, the first nitrogen in the file is taken for the chain's first.

Which route succeeded is recorded in `options.json` and stated in the report,
because an interaction computed from inferred bond orders is a weaker claim
than one computed from chemistry that was resolved. A wrong bond order moves a
hydrogen, and a moved hydrogen invents or destroys a hydrogen bond.

## Some interactions are refused

**A charged group carries a net charge.** A ligand's group is charged only
where its atoms' formal charges sum to its sign, so cyanoguanidine (the
cimetidine core) is not a cation for matching the guanidine pattern. A formal
charge on one atom bonded to an atom of the opposite charge is a way of
writing a neutral group, so a nitro group or an N-oxide forms no salt bridge.

**Salt bridges and π-cation interactions are claims about charge.** A ligand's
charge inferred from coordinates is ambiguous more often than not: for
guanidinium both +1 and −1 balance, and for a phenol both 0 and −2 do. Where
the charge was not determined, those two are not reported and the reason is
recorded. The rest of the analysis continues: a ligand whose charge is
unknown still has hydrogen bonds.

**A topology without bonds is refused outright.** Hydrogen bonds cannot be
found without knowing which hydrogen belongs to which donor, and a trajectory
loaded from a bare DCD may carry no bonds at all. The analysis stops with the
count of orphan hydrogens and what to do about it, rather than reporting the
zero bonds it would otherwise find. This defect was present in version 1, in
PLIP, and in ProLIF: all three return an answer where the honest response is
that the question cannot be answered from what was given.

## Occupancy carries its observation

A contact present in 3 frames of 500 and one present in 450 are both
"present". Reporting both as an occupancy hides that the first rests on three
observations.

Worse, two contacts can share a fraction and differ entirely in what supports
it. A contact present in 450 consecutive frames formed once and stayed. One
present in 450 alternating frames formed and broke 450 times. Both are fifty
per cent; only the second has an error bar worth printing.

So each interaction is reported with:

- **occupancy**: the fraction of frames it was present
- **episodes**: how many separate times it formed
- **standard error**: `sqrt(p(1 − p) g / N)` for occupancy `p` over `N`
  frames, with `g` the statistical inefficiency of the present-or-absent
  series: consecutive frames are correlated, and using the frame count alone
  gives a number several times too small. Left empty where the contact formed
  fewer than 10 times, or where a correlated presence (`g` of 2 or more) holds
  fewer than 25 independent samples
- **well sampled**: whether it formed at least 5 times, enough to read the
  fraction. An error asks for 10, so a contact formed 5 to 9 times is well
  sampled and has no error

The figure plots thinly observed contacts as hollow markers rather than
footnoting them, because an occupancy resting on one observation should not look
like one resting on four hundred. A bar whose error is withheld is pale for the
same reason, in the written figure and in the GUI: a missing error bar reads
as a small one, and these are not small. A contact formed 5 to 9 times is well
sampled, so its bar is filled rather than hatched, and pale, because its error
is withheld. A thinly observed bar usually has no error either, so it is pale
too, and the notes under the figure count the two apart. The figure in the
GUI marks a thinly observed bar with a dashed outline rather than hatching,
and says so.

## Binding modes and transitions

A binding mode is the set of interactions present in a frame; frames sharing a
set are in the same mode, and the modes are what a ligand moves between.
Interactions below `minimum_occupancy` are dropped before grouping, because
otherwise a single fleeting contact splits one arrangement into two.

Transitions between modes are **counted always**. A mode has probabilities, from
one saved frame to the next, only where it was left ten times or more: to stay,
to each mode it went to ten times or more, and to all the others together (`elsewhere`). A
chance read from ten changes is good to about a third, one read from one change
to nothing. They depend on the interval between the frames, and a contact that
flickers about its cutoff makes changes that are not independent.

## What a run looks like

T4 lysozyme L99A with benzene bound (PDB 181L) is the standard test case for a
purely hydrophobic binding site. A short run of it finds hydrophobic contacts
and nothing else (benzene has no donors, no acceptors, no charge and no
halogens) with the highest occupancy on ALA99, which is the mutation that
creates the cavity (columns abridged):

```
kind,ligand_atom,protein_atom,occupancy,episodes,well_sampled,residue
hydrophobic,2640,1568,0.94,5,True,ALA99
hydrophobic,2639,1568,0.92,7,True,ALA99
hydrophobic,2639,1743,0.90,7,True,VAL111
hydrophobic,2637,1385,0.81,13,True,VAL87
```

## Settings

| Setting | Default | What it does |
|---|---|---|
| `kinds` | all eight | Which interactions to look for |
| `ligand_chemistry` | none | An SDF stating the ligand's chemistry |
| `ligand_net_charge` | none | The ligand's charge, where you know it |
| `protein_selection` | `protein` | The other side: a chain, a domain, or `nucleic` for a nucleic-acid receptor |
| `minimum_occupancy` | 0.1 | How often an interaction must appear to count towards a binding mode |
| `periodic` | true | Compute across the periodic boundary where the trajectory carries a cell |

## Why not PLIP or ProLIF

Neither is a dependency, and the two stand in different relations to this
implementation: one supplied criteria, the other supplied results.

**PLIP is where several of the criteria come from.** The 4.0 Å hydrophobic
contact, π-stacking, π-cation, metal coordination and the water bridge are
PLIP's published definitions, cited in the table above and in each rule's
docstring. PLIP itself is not run, not as a dependency and not as a check.
It re-protonates every frame with OpenBabel, which is not deterministic
between runs and discards the protonation that setup determined at the simulated
pH. A tool that re-decides the protonation per frame is answering a different
question from the one the simulation asked, and that disqualifies it as a
reference for the same reason it disqualifies it as a dependency.

**ProLIF was run against this implementation.** It is not a dependency because
it requires MDAnalysis: a second trajectory library beside MDTraj, with its own
file handling and its own selection language.

What the checking found is recorded in [Protein-ligand interactions: implementation](interactions_design.md). Against
ProLIF the hydrogen bonds agreed on the system checked, once the angle and the
counting were matched; the two take some different acceptors. **Hydrophobic
contacts do not agree**, at any distance: the two take different atoms, and an
occupancy can be near 100% here and 0 there. MDTraj's `baker_hubbard` agrees
with the `hbonds` analysis on the protein-internal hydrogen bonds.
