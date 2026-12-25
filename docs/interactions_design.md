# Protein-ligand interactions: implementation

*How FastMDXplora's interaction analysis is built, why it is built that way,
and what it was checked against. For what it computes and how to use it, see
[Protein-ligand interactions](interactions.md).*

---

## What the analysis answers

Counting contacts says how much of a protein a ligand touches. It does not say
what holds it there, and those are different questions. A salt bridge that a
charge change would destroy and a hydrophobic packing that tolerates one are
both "a contact"; only one of them tells a medicinal chemist what to do next.

FastMDXplora types the interaction: hydrogen bonds, hydrophobic contacts, salt
bridges, π-stacking, π-cation, halogen bonds, metal coordination and water
bridges.

---

## Why FastMDXplora implements this rather than depending on PLIP or ProLIF

Both tools do this well and neither is a dependency, for reasons specific to
each. They also stand in different relations to what is below: ProLIF was run
against this implementation and its results are recorded here; PLIP supplies
criteria and was not run.

**ProLIF requires MDAnalysis.** That is a second trajectory library beside
MDTraj, with its own file handling, its own selection language and its own
release cadence. Two trajectory libraries in one package means two ways for a
file to load differently, and a user's selection string meaning one thing in
one analysis and another elsewhere.

**PLIP re-protonates every frame with OpenBabel.** That is not deterministic
between runs, and it discards the protonation FastMDXplora's setup phase
determined at the simulated pH, which is the protonation the trajectory was
actually generated under. A tool that re-decides it per frame is answering a
different question from the one the simulation asked.

That is also why PLIP does not appear in the checking below. Its published
criteria are adopted and cited throughout (the hydrophobic threshold, the
π-stacking and π-cation geometry, metal coordination, the water bridge) but a
non-deterministic re-protonation cannot serve as a reference for a
trajectory whose protonation was fixed at setup. Citing a tool's criteria and
running it are different claims, and only the first is made here.

---

## What FastMDXplora knows that a general tool has to infer

The advantage is not the geometry: the criteria are published and anyone can
implement them. It is that FastMDXplora ran the simulation, so it knows things
a tool handed a trajectory has to guess:

| | A general tool | FastMDXplora |
|---|---|---|
| **Protonation** | inferred from the structure, per frame | decided in the setup phase, at the simulated pH, recorded |
| **Ligand chemistry** | perceived from coordinates | resolved from the SDF setup wrote, or the Chemical Component Dictionary |
| **Bond orders** | perceived, which can move a hydrogen | known where the ligand was parameterised |
| **Formal charges** | inferred, often ambiguous | taken from the parameterisation |
| **Which residue is the ligand** | told, or guessed | known |

A wrong bond order moves a hydrogen, and a moved hydrogen invents or destroys
a hydrogen bond. Being able to skip that inference is the substantive
advantage, and it is why the resolution route is recorded with every result:
an interaction computed from perceived chemistry is a weaker claim than one
computed from chemistry that was known, and a reader should be able to tell
which they have.

---

## When the trajectory came from somewhere else

FastMDXplora also analyses trajectories it did not produce, where none of the
above holds. Three routes are tried in order, and which one succeeded is
recorded in `options.json`:

1. an SDF supplied with `ligand_chemistry`
2. the run's own `setup/ligands/<resname>.sdf`, if setup produced it
3. inference from the coordinates, with RDKit

Route 3 is the general tool's only route. It is available and it is labelled.

**Charge is refused rather than guessed.** Perceiving a formal charge from
coordinates is ambiguous more often than not: for guanidinium both +1 and −1
balance, and for a phenol both 0 and −2 do. Where the charge was not
determined, salt bridges and π-cation interactions (which are claims about
charge) are not reported, and the reason is recorded. The rest continues: a
ligand whose charge is unknown still has hydrogen bonds.

**A topology without bonds is refused outright**, for the reason and with the
message given in [Protein-ligand interactions](interactions.md#some-interactions-are-refused).
What belongs here is why that refusal is the right behaviour rather than a
gap.

Returning a number here would mean answering a question the input cannot
support: without bonds there is no chemistry to type atoms by, so every
interaction the result named would rest on a guess the caller could not see.

---

## The criteria, and where they come from

| Interaction | Criterion | Source |
|---|---|---|
| Hydrogen bond | D···A < 3.5 Å, D-H···A > 120° | A common heavy-atom criterion, with ProLIF's distance |
| Hydrophobic | C···C < 4.0 Å, both bonded only to C or H | PLIP (Adasme et al. 2021) |
| Salt bridge | charged group centres < 4.5 Å | ProLIF (Bouysset & Fiorucci 2021) |
| π-stacking | ring centres < 5.5 Å, planes within 30° of parallel or perpendicular, offset < 2.0 Å | PLIP |
| π-cation | charge to ring centre < 6.0 Å, offset < 2.0 Å | PLIP |
| Halogen bond | X···A < 3.5 Å, C-X···A 130 to 180°, X···A-R 80 to 140° | ProLIF |
| Metal coordination | metal to donor < 3.0 Å | PLIP |
| Water bridge | one water 2.5 to 4.1 Å from each side, angle at the water 71 to 140° | PLIP |

Every threshold is a parameter of its rule in
`fastmdxplora.analysis.interactions`, because the published values disagree and
the disagreement is real rather than a rounding difference; the analysis runs
them at these defaults.

**Where the tools disagree, the choice and its reason are recorded.** Three
cases:

*Hydrogen bond geometry.* PLIP allows 4.1 Å and 100°; ProLIF needs 3.5 Å and
130°. FastMDXplora takes 3.5 Å and 120°, stricter than PLIP, because a force
field positions its hydrogens and a criterion written for structures with
inferred hydrogens does not need to be as forgiving. PLIP's values are
reached by calling the rule functions directly; they are not options of
`pl_interactions`, which refuses them as `analysis.option.inapplicable`.

*Fluorine as a halogen-bond donor.* PLIP counts it; ProLIF does not.
Politzer and co-workers attribute fluorine's failure to halogen bond to its
electronegativity and sp hybridisation neutralising the σ-hole, and organic
fluorine bound to carbon is unlikely to participate. FastMDXplora excludes it
by default; the halogen rule's `include_fluorine` matches PLIP, called directly
as the thresholds are.

*Which atoms are hydrophobic.* FastMDXplora takes PLIP's: every carbon bonded
only to carbon or hydrogen. ProLIF's pattern (2.2.1) differs both ways:

| Atom | Here | ProLIF 2.2.1 |
|---|---|---|
| Methyl on carbon (Ala CB; Val CG1, CG2; Leu CD1, CD2; Ile CG2, CD1; Thr CG2) | yes | no |
| CH2 in any ring (Pro CB, CG; cyclohexane; tetralin) | yes | no |
| Terminal =CH2 or alkyne CH; =CH- in a ring that is not aromatic | yes | no |
| Any other carbon bonded only to C or H (chain CH2, CH, aromatic) | yes | yes |
| Carbon bonded to S, P, Cl, Br or I and not to N, O or F, unless a methyl, or a CH2 or =CH- in a ring that is not aromatic (Met CG, Cys CB, thiophene C2, chlorobenzene C1) | no | yes |
| Thioether, thiocarbonyl or aromatic sulfur (Met SD), or a disulfide's within one residue (not Cys SG: ProLIF splits a protein between residues); bromine; iodine | no | yes |

---

## Geometry worth stating

**Charged groups, not atoms.** A carboxylate's charge sits across both
oxygens and a guanidinium's across all three nitrogens, so the centre is the
group's, not any one atom's. An early version included the carboxylate carbon
and put the centre in the wrong place.

**Histidine's charge is the one setup decided.** It titrates near
physiological pH, and its protonation was decided in the setup phase, so it is
read from the hydrogens the prepared system gives it: a cation only with both
HD1 and HE2 (where it carries no hydrogens, a name that states it: HIP, HSP,
HISH or HSH). Contradicting that decision
downstream would be worse than reading it.

**Ring planes are fitted, not taken from three atoms.** A ring puckers, and
three atoms of a puckered ring give a normal that swings with which three were
chosen. FastMDXplora fits the plane by SVD.

**Torsional wrap.** π-stacking angles are folded into 0 to 90°, because a normal
has no preferred direction and 170° between normals is the same arrangement as
10°.

**Tryptophan offers both its rings.** They are fused, but a partner sits over
one or the other, and the centre of the pair is over neither.

---

## Occupancy carries its observation

A contact present in 3 frames of 500 and one present in 450 are both
"present". Worse, two contacts can share a fraction and differ entirely in
what supports it: one present in 450 consecutive frames formed once and
stayed; one present in 450 alternating frames formed and broke 450 times. Both
are fifty per cent, and only the second has an error bar worth printing.

So each interaction is reported with its occupancy, the number of separate
times it formed, and a standard error that counts the **correlation between
frames**, `sqrt(p(1 - p) g / N)` with `g` the statistical inefficiency of the
present-or-absent series: using the frame count alone gives a number several
times too small, because consecutive frames are correlated.

Transitions between binding modes are counted always and given as
probabilities only where enough were observed. A matrix from three switches is
arithmetic, not kinetics.

---

## What checking against the other tools found

**ProLIF initially returned nothing**, because the Universe carried no bonds:
the same defect FastMDXplora had just been taught to refuse. After
`guess_bonds()`, the hydrogen-bond partners were identical: TRP6, LEU7, SER13,
SER14.

**On that system the hydrogen-bond counts agreed once the settings were
matched**: 130° in ProLIF against 120° here, and counting per residue pair
rather than per atom pair. FastMDXplora counts unreduced because reduction is
a decision the reader should make. They need not agree on another system,
because some acceptors differ. Among them, a thioether sulfur (Met SD), a nitro
oxygen, an ester's single-bonded oxygen and the imine nitrogen of a neutral
amidine accept here and not in ProLIF 2.2.1, and a fluorine alone on its carbon
accepts there and not here.

**Hydrophobic contacts do not agree, at any distance.** The two take different
atoms (the table above). A contact made through a methyl group is counted here
and not by ProLIF. In the 2.6.1 benchmark, both at 4.0 Å and per residue,
benzene in T4 lysozyme L99A touches ALA99 in 99.5% of frames here and in none
by ProLIF; the other way, it touches MET102 in 0.4% here and in 14.6% by
ProLIF. To compare the two, use the per-residue table
(`pl_interactions_by_residue.dat`) and say which atoms each took, or give
ProLIF these atoms:

```python
prolif.Fingerprint(["Hydrophobic"], parameters={"Hydrophobic": {
    "distance": 4.0, "hydrophobic": "[#6;+0;!$([#6]~[!#6;!#1])]"}})
```

**MDTraj's `baker_hubbard` agrees** on the protein-internal hydrogen bonds,
which is the expected result since the `hbonds` analysis uses the same criterion.

---

## References

- Baker, E. N.; Hubbard, R. E. *Hydrogen bonding in globular proteins.* Prog.
  Biophys. Mol. Biol. **1984**, 44, 97-179.
- Adasme, M. F. et al. *PLIP 2021: expanding the scope of the protein-ligand
  interaction profiler.* Nucleic Acids Res. **2021**, 49, W530-W534.
- Bouysset, C.; Fiorucci, S. *ProLIF: a library to encode molecular
  interactions as fingerprints.* J. Cheminform. **2021**, 13, 72.
- Politzer, P.; Murray, J. S.; Clark, T. *Halogen bonding: an electrostatically
  driven highly directional noncovalent interaction.* Phys. Chem. Chem. Phys.
  **2010**, 12, 7748-7757.
- McGibbon, R. T. et al. *MDTraj: a modern open library for the analysis of
  molecular dynamics trajectories.* Biophys. J. **2015**, 109, 1528-1532.
