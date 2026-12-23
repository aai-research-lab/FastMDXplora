# Membrane proteins

A membrane protein simulated in water is not the protein: the hydrophobic belt
that sits in the bilayer is exposed to solvent and the helices splay. So it is
built as a membrane system, in a lipid bilayer OpenMM packs around it, with no
external packing tool.

```yaml
systems:
  - system: 1AFO
setup:
  membrane: POPC
  membrane_orient: true
simulation:
  temperature_K: 310
```

or on the command line:

```bash
fastmdx explore --system 1AFO \
  --setup-membrane POPC --setup-membrane-orient \
  --simulate-temperature-K 310 \
  --output runs/glycophorin
```

That is a membrane protein from a PDB identifier to a finished report. What
happens in between, and what to check afterwards, is below.

---

## Choosing the lipid, and the temperature

OpenMM builds the membrane as a bilayer of one of seven lipids.

| Lipid | Chains | Main transition | Use |
|---|---|---|---|
| `POPC` | 16:0 / 18:1 | 271 K (−2 °C) | The default for most work; fluid at any usual temperature |
| `DOPC` | 18:1 / 18:1 | about 256 K (−17 °C) | Fluid, slightly thicker than POPC |
| `DLPC` | 12:0 / 12:0 | 271 K (−2 °C) | A thin bilayer |
| `DMPC` | 14:0 / 14:0 | 297 K (24 °C) | Thin; fluid only above about 303 K |
| `POPE` | 16:0 / 18:1 | 298 K (25 °C) | Bacterial inner membranes; fluid above about 304 K |
| `DLPE` | 12:0 / 12:0 | 303 K (30 °C) | Thin, ethanolamine head group |
| `DPPC` | 16:0 / 16:0 | 314 K (41 °C) | The classic model bilayer; fluid only above about 320 K |

Transition temperatures are those of Koynova and Caffrey (1998) for the
phosphatidylcholines and Silvius (1982) for the ethanolamines. **Below its
main transition a bilayer's equilibrium is the gel phase**, which a simulation
reaches, if at all, over far longer than a run, and which force fields
reproduce less well than the fluid. The area per lipid and thickness then
describe neither phase. DPPC at the default 300 K is the case. FastMDXplora
says so before the run starts, and says so again within 6 K above the
transition, where the bilayer is fluid but its area changes steeply with
temperature.

OpenMM's DPPC patch is packed at 0.50 nm² per lipid and 4.3 nm thick,
closer to the gel than to the fluid at 50 °C (0.631 nm²; Kučerka, Nieh and
Katsaras 2011). Above 41 °C it expands during equilibration, and the
`area_per_lipid` series shows it doing so.

---

## Placing the protein

OpenMM builds the bilayer in the xy plane and takes the protein's frame as it
is. A structure straight from the PDB is in no such frame: crystallographic
axes have no relation to a membrane normal, and 1AFO's NMR frame has its
helices lying in the plane the membrane is about to occupy. Embedding it
anyway packs lipids around a protein lying flat in them, the run completes,
and every number describes a structure nobody would recognise.

So the protein is placed first, and the bilayer is built at z = 0 around it.
Which frame is used follows the settings:

| The study gives | The protein is placed |
|---|---|
| An **OPM file** | In OPM's frame, as published. Recognised by its membrane markers, which are removed before the build; nothing to set |
| `membrane_orient: true` | Rotated onto the fitted membrane normal and centred on the fitted bilayer |
| `membrane_orientation_checked: true` | In its own orientation, with the centre fitted along z |
| `membrane_orientation_checked: true` and `membrane_center_z_nm` | In its own orientation, with the centre where you say |
| None of these | In its own orientation if that is already within 20° of the fitted normal; otherwise refused, with the tilt stated |

How it was placed is recorded in the setup manifest under `bilayer`
(`placed_by`, the fitted hydrophobic thickness, the tilt of the input, the
rotation and the shift), and the methods paragraph states it.

### The fit

The membrane normal, centre and hydrophobic thickness are fitted from where
the protein's **lipid-facing** surface is apolar, in the manner of OPM's PPM
method: the slab that buries the most apolar surface, less the polar and
charged surface it would bury too, is where the bilayer's core goes. Only the
surface a lipid can reach counts, so the charged lining of a porin's pore
does not pull the slab away from its outer belt.

It was checked against OPM's orientations for 65 membrane proteins, from
three and two random starting frames each (170 fits): helical bundles, GPCRs
with a fusion partner or a G protein, whose longest axis is not the normal,
β-barrels, and trimeric porins. The fitted normal came within 21° of OPM's
every time, within 15° for all but two fits, and within 3 to 4° at the median.
The centre was within 0.1 nm of OPM's at the median, and the thickness 0.2 nm
thicker. Twenty-five of the proteins were held out of every choice made in
building the fit.

The fit cannot tell which way **up** a protein sits: a bilayer of one lipid is
the same on both sides, so it does not matter to the build. It matters for an
asymmetric membrane, which OpenMM does not build.

### What is refused

- **A structure that is not a membrane protein** (`setup.membrane.no_belt`).
  Every one of the 65 membrane proteins buries at least 18.5 nm² of net apolar
  surface in its best slab, and no soluble protein reached more than 5.4.
  Below 10 the structure is refused. A membrane protein whose transmembrane
  part is missing from the model reads this way too, so check `chains`.
- **A structure on its side** (`setup.membrane.orientation_unchecked`), when
  neither setting says what to do with it. The message gives the tilt and the
  three ways on.
- **Copies of one chain that would not have the same side up.** In one
  membrane the symmetry relating two copies turns the normal onto itself, as
  a porin trimer's three-fold does. Two copies from a crystal's asymmetric
  unit, packed head to tail, are related by a two-fold across it instead, and
  one of them would be embedded upside down. The message names the chains
  and the angle; simulate one copy with `chains`.

---

## The build

`addMembrane` tiles a pre-equilibrated patch of about 6 nm, so the box is a
whole number of patches across and rectangular (`box_shape` does not apply).
Lipids overlapping the protein are removed equally from both leaflets, water
and ions are added above and below, and a short relaxation lets the lipids
close around the protein. The setup manifest records how many lipids were
built, how many in each leaflet, the box, and its area per lipid before the
protein's share is taken out.

OpenMM removes only the lipids that overlap the protein shrunk to half its
width, then grows it back by position over the relaxation. For a compact
protein the lipids are pushed aside. For a hollow one, a porin's barrels,
lipids are left where the pores will be, and the growing wall has to cut
through them: 2POR's packings ran away to NaN on exactly those lipids, and
the one that packed held lipids in its pores. So before the packing the
protein's pores are mapped: slices 0.6 nm thick across the lipids' z range,
laid twice half a slice apart, each protein heavy atom covering a 0.2 nm
disk on a 0.1 nm grid, and every region the disks enclose on all sides, of
at least 1.5 nm², is a pore. A groove between subunits is open to the
bilayer and is not one; a space between subunits that they enclose is, as
2POR's trimer centre is in its outer leaflet, where the three lumens join
round it. A lipid OpenMM would leave in place with a heavy atom in a pore
is removed from its patch. As many lipids are removed from the other
leaflet so the leaflets stay equal, the farthest from the protein and at
least 3 nm apart, so no part of the far bilayer is thinned.

Once the bilayer is packed, water is added only to the pores a removed
lipid was in: the connected regions of the map, joined across slices, that
held a heavy atom of one. Of those, a region is filled only where it is
lined as water's are: at least 20% of the side-chain heavy atoms within
0.4 nm of it are N or O. A porin's lumen is lined 27 to 31% so, and
bacteriorhodopsin's central cavity, which natively holds lipids, 4 to 11%;
a region lined below that is left without water, and the manifest counts
it as `pore_regions_left_dry`. The water is OpenMM's `addSolvent` run on a
copy, of which only the waters whose oxygen lies in a region to fill are
retained. No ions are added, so the salt is diluted by the water added:
0.9% for 2POR.

The manifest records `pore_lipids_removed` per leaflet (upper, lower),
`pore_balancing_lipids_removed` and `pore_waters_added`, and the methods
section says so where any were removed. A protein with no lipid in a pore
is packed from OpenMM's own patch, exactly as before, and no pore of it is
filled.

The patch is tiled as `addMembrane` tiles it (OpenMM 8.2 to 8.6.1 compute the
tiling the same way) and given a unit cell of the whole tiling, so OpenMM
tiles it once. Before it is used, OpenMM's own `addMembrane` is run on it
and on the lipid's name, as far as its relaxation and with no force field,
about 13 s for 2POR: the box and water must be the same, the patch's
lipids where OpenMM's own tiling puts them, exactly the removed lipids
missing, none left in a pore, and the leaflets equal. The check stops
OpenMM by standing in for the `Context` it makes, so it is not run where
`addMembrane` no longer names `Context`, and it gives up after 120 s.
Where any of that fails, the bilayer is packed from OpenMM's patch as it
is, with the lipids in the pores; the log says why, the manifest records
how many were left as `pore_lipids_left_in`, and the methods section says
they were left there.

### The barostat

An ordinary barostat scales x, y and z together, which squeezes a bilayer
that should be free to change thickness independently of its area. The run
completes and is wrong. FastMDXplora uses `MonteCarloMembraneBarostat` with x
and y coupled, z free, and no surface tension, chosen from the topology rather
than from a setting, and recorded in the simulation manifest. A system is a
bilayer when it holds at least 20 lipids: a residue name alone is not enough,
because `POP` is also pyrophosphate in the PDB, and an enzyme with one bound
is not a membrane.

### Equilibration

A bilayer's area per lipid relaxes over nanoseconds at constant pressure,
where water's density takes picoseconds, and the lipids have just been packed
around a protein. Give NPT a few nanoseconds (`npt_duration_ns`), with the
protein restrained (`restrain: "protein and not element H"`), and read the
`area_per_lipid` series before trusting anything after it. FastMDXplora warns
when NPT is shorter than 1 ns.

---

## Checking the bilayer

Three analyses characterise the bilayer itself, and run automatically wherever
there is one. Each has an experimental value and each moves when a force
field, a temperature or a barostat is wrong, so they are what a membrane run
is checked against before anything about the protein in it is believed.

| Analysis | What it computes |
|---|---|
| `area_per_lipid` | The box's area in xy, less the protein's cross section in the hydrophobic core, per lipid of one leaflet, and each leaflet's own beside it. nm², per frame |
| `bilayer_thickness` | The distance between the two leaflets' phosphate planes, D_PP. nm, per frame. Beside it, the mass density profile of the lipid heads, lipid chains, water, protein and ions along the normal |
| `lipid_order` | The deuterium order parameter S_CD of every acyl-chain carbon, by chain. −S_CD is plotted |

Both per-frame quantities carry the mean after equilibration, its error, and the
number of independent samples behind it, as every time series does.

**For a channel, a fourth is worth naming.** `pore_profile` measures the
radius of the way through the protein along the bilayer's normal, as HOLE
does, and its narrowest radius per frame. It does not run by default, since
whether a protein is a channel is not in its frames: add it to
`analysis.include`. See [The pore](analyses.md#the-pore).

**The bilayer centre is found across the periodic boundary**, as the middle of
the lipid slab, and each head is assigned to a leaflet by which side of it it
is on, every frame. Lipids whose heads do not form two layers normal to z are
refused rather than analysed along the wrong axis.

**The protein's cross section** is the area inside the outline a methylene
group traces round the protein's van der Waals discs, in five planes across
the hydrophobic core, averaged. Every protein correction to an area per lipid
is a convention, because lipids next to a protein do not pack as those in bulk
do; the findings give the protein's share of the box, so it is clear how much
the value depends on it.

**Each leaflet has its own area per lipid.** The area per lipid is the area
shared among the lipids of one leaflet, `2 A / (N_upper + N_lower)` with `A`
the box's area less the protein's. Beside it, `area_per_lipid.dat` gives each
leaflet's, `A / N_upper` and `A / N_lower`, counted every frame, and the
findings give their means. They are equal in a symmetric bilayer. In an
asymmetric one the leaflets share one area, so the leaflet with fewer lipids
has more area per lipid, and the bilayer's value is neither leaflet's: compare
each leaflet's with experiment on its own lipid. The file's columns are the
upper leaflet's, the lower leaflet's and the bilayer's, in that order.

**The mass density profile** is written beside the thickness
(`density_profile.dat` and `density_profile.png`): the density of each part of
the system in g/cm³, in 0.1 nm slabs along z, centred on the bilayer centre in
every frame and averaged over the frames analysed. The lipids are split into
their hydrocarbon chains (carbons bonded only to carbon and hydrogen, and
their hydrogens) and their heads (everything else, the ester carbonyls
included); protein is anything else of more than one atom, and ions single
atoms. Each row carries the slab's width inside the box, so the density times
the width, summed and multiplied by the box's area, is the component's mass.
The heads' peaks are the phosphate planes D_PP is taken between; where water
falls to half its bulk density on each side is the usual water boundary of the
bilayer.

**The chains are found from the bonds**, not from atom names, so any force
field's naming works: a chain starts at a carbonyl bonded to an ester oxygen,
is sn-2 when the glycerol carbon it is attached to carries one hydrogen and
sn-1 when it carries two, and runs to its end. S_CD is averaged over each
lipid's hydrogens and frames, then over lipids, with the standard error taken
across lipids. It needs the hydrogens.

### What to compare with

Compare at the temperature of the measurement; area and thickness both change
by several percent over ten degrees. Kučerka, Nieh and Katsaras (2011) give
areas and thicknesses for the phosphatidylcholines as a function of
temperature from joint X-ray and neutron scattering: 0.643 nm² for POPC at
30 °C, and 0.631 nm² for DPPC at 50 °C, for example. D_PP from a simulation
is close to the head-to-head thickness D_HH that X-ray scattering reports,
and not the same quantity.

---

## Mixed and asymmetric bilayers

```yaml
setup:
  membrane_composition: {POPC: 7, CHL1: 3}      # both leaflets
  # or
  membrane_composition:
    upper: {POPC: 7, CHL1: 3}
    lower: {POPE: 6, POPS: 2, CHL1: 2}
```

OpenMM builds a bilayer of one lipid from patches it ships, and of anything
else from a patch it is given. Here the patch is built by PACKMOL-Memgen
(Schott-Verdugo and Gohlke, 2019) from the composition, 5 nm square, with
CHARMM's lipid names (CHL1 is cholesterol), which both CHARMM36 and AMBER
Lipid17 have templates for; it is then tiled round the protein, the lipids
it overlaps removed and the rest relaxed, exactly as for one lipid. The
protein is placed for the thickness of the upper leaflet's commonest lipid
where OpenMM knows it, and POPC's otherwise. The lipids the patch holds (the
whole numbers nearest the ratio) are recorded under `bilayer.mixture`.

- **It is not equilibrated.** PACKMOL places lipids without overlaps and
  nothing more, and the relaxation after tiling is short. Run a longer
  equilibration, and watch area per lipid and thickness settle, before
  measuring anything that depends on them.
- **Tiling repeats the patch**, so lipids do not mix beyond its width until
  they diffuse.
- **A patch takes minutes to build** (about ten for 5 nm on a laptop's CPU)
  and is kept by its composition under the user's FastMDXplora directory, so
  a study run again, or another with the same membrane, reuses it.
- **Lipids in the protein's pores are not looked for.** They are removed only
  from a bilayer of one lipid. For a mixture the log says so and the manifest
  records `pore_lipids_checked: false`; look at a porin's or a channel's
  packed system before running it.

It needs AmberTools, which carries PACKMOL-Memgen. A whole setup has been
run with POPC and cholesterol 7:3 round tri-alanine; it has not yet been
run round a real membrane protein.

## What is not built

- **Mixtures, cholesterol and asymmetric bilayers** are built now (see
  below), but not equilibrated: a mixed bilayer needs a longer equilibration
  than a pure one. A membrane built elsewhere (CHARMM-GUI, for instance)
  can also be analysed: the three bilayer analyses read every lipid name
  OpenMM has a template for, CHARMM36's (about 300, from DSPE to the
  cardiolipins, ceramides and phytosterols) and AMBER Lipid17's and
  Lipid21's, which make each chain a residue of its own, and count a sterol
  as a lipid. A lipid under a name none of them uses is counted as protein,
  and the findings say so when a residue read as protein has a phosphorus
  among the lipid heads.
- **Four-site water.** OpenMM's patches carry three-site water, and AMBER
  Lipid17 and CHARMM36 lipids were developed with TIP3P; a force field given
  with TIP4P-Ew or OPC is refused with a membrane rather than failing inside
  the packing.
- **A peripheral protein resting on a bilayer.** The fit looks for a
  transmembrane belt, and a protein with none is refused rather than pushed
  into the membrane.
- **Native lipids in a protein's cavity.** Some proteins hold lipids in an
  enclosed central cavity: bacteriorhodopsin's trimer, or an ATP synthase's
  c-ring. `addMembrane` cannot place them correctly. A lipid it would leave
  with a heavy atom in such a cavity, of at least 1.5 nm², is removed with
  the pore lipids, and the cavity is filled with water only where its
  lining is polar enough (above). Bacteriorhodopsin's central cavity is
  not: with POPE one lipid touching its edge is removed, and the cavity is
  left without water. Built alone in POPC, bacteriorhodopsin's trimer
  (1C3W) and a c15 ring (2WIE) lose none: OpenMM's own removal already
  clears a cavity at the centre of the protein's box. Lipids that belong in
  a cavity have to be modelled into the structure some other way.
- **What was counted.** With POPC, none of KcsA (1BL8), rhodopsin (1U19),
  the beta2 receptor (2RH1), 6B73, OmpA (1BXW), bacteriorhodopsin's trimer
  (1C3W), aquaporin-1's tetramer (1J4N), MscL (2OAR), alpha-hemolysin
  (7AHL), a c15 ring (2WIE) or GLIC (4HFI) loses a lipid. With the other
  lipids, a lipid with an atom in a cavity is removed, with one more from
  the other leaflet: aquaporin-1 loses 8 with DLPC and 1 with DPPC, and
  its vestibules take water; MscL loses 1 with POPE, DLPE, DOPC or DPPC,
  and its pore, lined as water's is, is filled (about 230 waters around the
  protein alone); bacteriorhodopsin's trimer loses 1 with POPE, and its
  cavity is left dry. The rest lose none with any of OpenMM's seven lipids.
  A centred pore such as MscL's in POPC, or alpha-hemolysin's, loses no
  lipid and is left without water in the bilayer, as before.

---

## References

- Lomize, Pogozheva, Joo, Mosberg and Lomize. OPM database and PPM web server.
  *Nucleic Acids Res.* 40, D370 (2012).
- Wolf, Hoefling, Aponte-Santamaría, Grubmüller and Groenhof. g_membed.
  *J. Comput. Chem.* 31, 2169 (2010). The method `addMembrane` follows.
- Koynova and Caffrey. Phases and phase transitions of the
  phosphatidylcholines. *Biochim. Biophys. Acta* 1376, 91 (1998).
- Silvius. Thermotropic phase transitions of pure lipids in model membranes
  and their modifications by membrane proteins. In *Lipid-Protein
  Interactions*, vol. 2, ed. Jost and Griffith, 239 (Wiley, 1982).
- Kučerka, Nieh and Katsaras. Fluid phase lipid areas and bilayer thicknesses
  of commonly used phosphatidylcholines as a function of temperature.
  *Biochim. Biophys. Acta* 1808, 2761 (2011).
